"""Segurar uma combinação de teclas para falar.

O módulo dá o nome da combinação como o usuário a lê e como o Qt a entende (sempre as mesmas teclas
do teclado) e avisa quando ela foi apertada e solta. Onde o sistema não deixa vigiar com outro
programa na frente, quem percebe a tecla é a janela, que chama `segurar`.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

from jarvis import plataforma

_FIRMEZA = 0.06           # segundos com todas apertadas; menos que isso foi um toque sem querer
_RITMO = 1 / 30           # segundos entre duas leituras do teclado

_NO_ROTULO = {"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "space": "Espaço", "capslock": "Caps Lock"}
_NO_ROTULO_DO_MAC = {"ctrl": "⌃", "alt": "⌥", "shift": "⇧"}
_NO_QT = {"capslock": "CapsLock", "insert": "Ins"}

# Códigos do GetAsyncKeyState.
_VK = {"shift": 0x10, "ctrl": 0x11, "alt": 0x12, "capslock": 0x14, "space": 0x20, "insert": 0x2D,
       "f8": 0x77, "f9": 0x78, "f10": 0x79}


def _padrao() -> tuple[str, ...]:
    # No Mac, ⌃Espaço troca o idioma do teclado e ⌘Espaço abre o Spotlight.
    return ("ctrl", "alt", "space") if plataforma.MAC else ("ctrl", "space")


def rotulo(combinacao=None) -> str:
    """O nome que o usuário lê: Ctrl+Espaço, ou ⌃⌥Espaço no Mac."""
    nomes = {**_NO_ROTULO, **_NO_ROTULO_DO_MAC} if plataforma.MAC else _NO_ROTULO
    return ("" if plataforma.MAC else "+").join(nomes.get(t, t.capitalize()) for t in combinacao or _padrao())


def sequencia_qt(combinacao=None) -> str:
    """O texto do QKeySequence para as mesmas teclas do rótulo."""
    # No Mac o Qt chama de Ctrl a tecla Command; a Control de verdade é Meta.
    nomes = {**_NO_QT, "ctrl": "Meta"} if plataforma.MAC else _NO_QT
    return "+".join(nomes.get(t, t.capitalize()) for t in combinacao or _padrao())


def _apertada(codigo: int) -> bool:
    import ctypes
    # O bit baixo guarda toques passados; só o alto diz que a tecla está apertada agora.
    return bool(ctypes.windll.user32.GetAsyncKeyState(codigo) & 0x8000)


def _leitura_global(combinacao: tuple[str, ...]) -> tuple[Callable[[], bool], Callable[[], None]] | None:
    """(a combinação está apertada?, parar de vigiar), ou None onde só dá para ouvir a própria janela."""
    if plataforma.WINDOWS and all(t in _VK for t in combinacao):
        codigos = [_VK[t] for t in combinacao]
        return lambda: all(_apertada(c) for c in codigos), lambda: None
    if plataforma.MAC:
        from jarvis.nucleo import tecla_mac
        return tecla_mac.vigiar(combinacao)
    if plataforma.LINUX:
        from jarvis.nucleo import tecla_linux
        return tecla_linux.vigiar(combinacao)
    return None


class SegurarParaFalar:
    """`ao_mudar(segurada)` é chamado só quando muda, na thread de quem causou a mudança."""

    def __init__(self, ao_mudar, combinacao=None):
        self._ao_mudar = ao_mudar
        self._combinacao = tuple(combinacao or _padrao())
        self._controle = threading.Lock()    # ligar e desligar a vigia
        self._trava = threading.Lock()       # curta: fontes e avisos
        self._fontes = {"teclado": False, "tela": False}
        self._avisos: deque[bool] = deque()
        self._segurada = False
        self._entregando = False
        self._vigia: _Vigia | None = None

    @property
    def segurada(self) -> bool:
        return self._segurada

    @property
    def alcance(self) -> str:
        vigia = self._vigia
        return "global" if vigia is not None and vigia.vigiando else "window"

    @property
    def rotulo(self) -> str:
        return rotulo(self._combinacao)

    def iniciar(self) -> str:
        """Começa a vigiar. "global": vale com qualquer programa na frente; "window": a janela é que avisa."""
        self.parar()
        with self._controle:
            if self._vigia is None:
                try:
                    leitura = _leitura_global(self._combinacao)
                    if leitura:
                        apertadas, soltar = leitura
                        apertadas()          # se o teclado não pode ser lido, melhor saber já
                        self._vigia = _Vigia(apertadas, soltar, lambda valor: self._marcar(teclado=valor))
                        self._vigia.start()
                except Exception as exc:
                    print(f"[Tecla] {self.rotulo} só com a janela na frente: {exc}")
        return self.alcance

    def parar(self) -> None:
        with self._controle:
            vigia, self._vigia = self._vigia, None
            if vigia:
                vigia.encerrar()
        self._marcar(teclado=False, tela=False)

    def segurar(self, valor: bool) -> None:
        """A outra fonte: o atalho da janela ou a pinça na câmera."""
        self._marcar(tela=bool(valor))

    def _marcar(self, **fontes: bool) -> None:
        with self._trava:
            self._fontes.update(fontes)
            agora = any(self._fontes.values())
            if agora != self._segurada:
                self._segurada = agora
                self._avisos.append(agora)
            if self._entregando:
                return                       # outra thread está avisando e leva este junto, na ordem
            self._entregando = True
        while True:
            with self._trava:
                if not self._avisos:
                    self._entregando = False
                    return
                valor = self._avisos.popleft()
            try:
                self._ao_mudar(valor)
            except Exception as exc:
                print(f"[Tecla] erro ao avisar que mudou: {exc}")


class _Vigia(threading.Thread):
    def __init__(self, apertadas: Callable[[], bool], soltar: Callable[[], None], ao_mudar: Callable[[bool], None]):
        super().__init__(name="tecla", daemon=True)
        self._apertadas = apertadas
        self._soltar = soltar
        self._ao_mudar = ao_mudar
        self._fim = threading.Event()

    @property
    def vigiando(self) -> bool:
        return self.is_alive() and not self._fim.is_set()

    def encerrar(self) -> None:
        self._fim.set()
        if threading.current_thread() is not self:
            self.join(1)
        self._soltar()

    def run(self) -> None:
        try:
            self._vigiar()
        except Exception as exc:
            # O microfone não pode ficar aberto por uma vigia que morreu.
            print(f"[Tecla] parei de vigiar o teclado: {exc}")
            self._fim.set()
            self._soltar()
            self._ao_mudar(False)

    def _vigiar(self) -> None:
        valendo, desde = False, None
        while not self._fim.wait(_RITMO):
            if not self._apertadas():
                desde = None
                if valendo:
                    valendo = False
                    self._ao_mudar(False)
            elif not valendo:
                desde = desde or time.monotonic()
                if time.monotonic() - desde >= _FIRMEZA:
                    valendo = True
                    self._ao_mudar(True)
