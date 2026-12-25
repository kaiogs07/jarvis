"""Teclado, mouse e área de transferência: uma mão só para todas as ferramentas.

Várias ferramentas digitam e clicam, cada uma na sua thread. Quem vai mexer segura a
TRAVA do começo ao fim da ação; sem isso as teclas de uma caem no meio da outra.

Daqui só saem teclas. A janela que está na frente, a permissão de Acessibilidade do Mac
e a confirmação pendente são conferidas antes, por quem chama.
"""

from __future__ import annotations

import importlib
import os
import threading
import time

from jarvis import plataforma

TRAVA = threading.RLock()

PAUSA = 0.05               # entre um comando e outro de `maos`
ANTES_DE_COLAR = 0.15      # o sistema leva um instante para publicar o texto novo


def preparar():
    """O módulo `maos` pronto para usar, ou None se não há como digitar nem clicar. Chame com a TRAVA na mão."""
    if plataforma.LINUX and os.environ.get("XDG_SESSION_TYPE", "").strip().lower() == "wayland":
        return None        # as teclas só chegariam a programas antigos, sem erro nenhum nos outros
    try:
        maos = importlib.import_module("jarvis.nucleo.maos")
    except (Exception, SystemExit) as erro:      # sem tela, no Linux, nem é erro de importação
        _anotar("teclado e mouse indisponíveis", erro)
        return None
    # Valem para o processo inteiro, e outro módulo pode ter trocado desde a última vez.
    maos.FAILSAFE = True
    maos.PAUSE = PAUSA
    return maos


def atalho(*teclas: str) -> bool:
    """Aperta as teclas juntas e solta. Falso se nada foi enviado. Os nomes são os de `maos`."""
    with TRAVA:
        pg = preparar()
        if pg is None or not teclas:
            return False
        try:
            # Uma tecla que não existe aqui deixaria a combinação pela metade.
            if not all(pg.isValidKey(tecla) for tecla in teclas):
                return False
            # No Mac, há programa que perde a letra que chega colada no Command.
            pg.hotkey(*teclas, **({"interval": PAUSA} if plataforma.MAC else {}))
        except Exception as erro:
            _anotar("atalho não enviado", erro)
            return False
    return True


def colar(texto: str, espera: float = 0.3) -> bool:
    """Escreve `texto` na janela da frente, com acento e quebra de linha, e devolve o que o usuário tinha copiado.

    Falso se nada foi colado. Imagem ou arquivo copiado antes não volta: a biblioteca só lida com texto.
    """
    area = _area()
    if area is None or not texto:
        return False
    with TRAVA:
        if preparar() is None:
            return False
        antigo = ler_area()
        try:
            area.copy(texto)
            time.sleep(ANTES_DE_COLAR)
            colou = atalho("command" if plataforma.MAC else "ctrl", "v")
            if colou:
                time.sleep(espera)
            return colou
        except Exception as erro:
            _anotar("texto não colado", erro)
            return False
        finally:
            # Se já não está lá o que pusemos, o usuário copiou outra coisa, e é a dele que fica.
            if antigo and _mesmo(ler_area(), texto):
                _devolver(area, antigo)


def ler_area() -> str:
    """O texto copiado, ou "" se não há texto ou se não dá para ler."""
    area = _area()
    if area is None:
        return ""
    with TRAVA:
        try:
            return str(area.paste() or "")
        except Exception as erro:
            _anotar("área de transferência não lida", erro)
            return ""


def _area():
    try:
        import pyperclip
        return pyperclip
    except Exception:
        return None


def _devolver(area, antigo: str) -> None:
    try:
        area.copy(antigo)
    except Exception as erro:
        _anotar("área de transferência não devolvida", erro)


def _mesmo(um: str, outro: str) -> bool:
    return um.replace("\r\n", "\n") == outro.replace("\r\n", "\n")


def _anotar(o_que: str, erro: BaseException) -> None:
    """Só o erro técnico, no console. O texto digitado pode ser uma senha e nunca aparece."""
    print(f"[entrada] {o_que}: {type(erro).__name__}: {erro}"[:160])
