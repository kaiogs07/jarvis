"""Separa a voz do usuário da voz do próprio Jarvis que volta pelo microfone.

Volume não serve de critério: muda com a caixa, a mesa e a sala. A pergunta é se o bloco do
microfone se explica pelo que acabou de tocar. O bloco é montado de novo com poucas cópias
atrasadas da fala do Jarvis (o som direto e os reflexos mais fortes) e o que não se encaixa em
nenhuma é a sobra: perto de 0 é só eco, perto de 1 não tem nada dele. Quanto de sobra o eco
costuma deixar depende da casa, e isso se aprende ouvindo.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import NamedTuple

import numpy as np

_TAXA = 16_000            # tudo é comparado nesta taxa, a do microfone
_PONTOS = 25_600          # tamanho da transformada: 1,6 s, cabe a memória mais um bloco
_MEMORIA = 1.5            # segundos do que tocou que ainda podem voltar pelo microfone
_BLOCO_MINIMO = 160       # 10 ms; menos que isso não dá para comparar
_BLOCO_MAXIMO = 0.1       # segundos; de um bloco maior vale o fim
_EMENDA = 0.03            # entrega atrasada até aqui ainda soa emendada: a placa tinha som guardado

_CAMINHOS = 4             # som direto e três reflexos
_JA_EXPLICADO = 0.01      # com sobra menor que esta não adianta procurar mais reflexos
_TRECHO_FRACO = 1e-3      # trecho quase mudo se parece com qualquer coisa e não concorre

_AUDIVEL = 0.06
_JARVIS_ALTO = 0.15
_AINDA_SOANDO = 0.25      # segundos

_AMOSTRAS = 60
_AQUECIMENTO = 16
_ECOS_PARA_CALIBRAR = 8
_LIMIAR_MINIMO = 0.15
_LIMIAR_MAXIMO = 0.90     # acima disto nem uma pessoa sozinha passaria
_SOBRA_CONFIAVEL = 0.22

# Quem fala por cima do Jarvis respira, e na pausa o bloco volta a ser só eco. Quase 4 s seguidos de
# "voz" cheia do som dele, sem uma pausa, é a sala que mudou.
_SEGUIDOS_DEMAIS = 60
_AINDA_TEM_JARVIS = 0.5


class _Lote(NamedTuple):
    quando: float         # entrega à placa
    inicio: float         # começo na linha do tempo do que tocou
    fim: float
    taxa: int
    nivel: float
    pcm: np.ndarray


class GuardaDeEco:
    def __init__(self):
        self._trava = threading.Lock()
        self._lotes: deque[_Lote] = deque()
        self._erros: set[str] = set()
        self._esquecer_sala()
        self._seguidos: list[float] = []

    def _esquecer_sala(self) -> None:
        self._sobras: deque[float] = deque(maxlen=_AMOSTRAS)
        self._ecos = 0
        self._limiar = _LIMIAR_MINIMO

    # ── o que tocou ──────────────────────────────────────────────────────────────

    def zerar(self, sala: bool = False) -> None:
        """Esquece o que tocou. O que se sabe da sala fica, a não ser que o aparelho de som tenha trocado."""
        with self._trava:
            self._lotes.clear()
            self._seguidos = []
            if sala:
                self._esquecer_sala()

    def tocou(self, pcm, taxa: int, nivel: float, quando: float | None = None) -> None:
        try:
            som = _mono(pcm)
            quando = time.monotonic() if quando is None else float(quando)
            if not som.size:
                return
            with self._trava:
                anterior = self._lotes[-1] if self._lotes else None
                if anterior and anterior.taxa != taxa:
                    self._lotes.clear()
                    anterior = None
                emendado = anterior is not None and quando <= anterior.fim + _EMENDA
                inicio = anterior.fim if emendado else quando
                self._lotes.append(_Lote(quando, inicio, inicio + som.size / taxa, int(taxa), float(nivel), som))
                while self._lotes[0].fim < quando - _MEMORIA:
                    self._lotes.popleft()
        except Exception as exc:
            self._registrar(exc)

    def _soando(self, quando: float) -> list[_Lote]:
        with self._trava:
            return [l for l in self._lotes
                    if l.quando <= quando and l.fim > quando - _MEMORIA and l.nivel > 0]

    # ── o que o microfone ouviu ──────────────────────────────────────────────────

    def e_voz_do_usuario(self, pcm, taxa: int, nivel: float, quando: float | None = None) -> bool:
        """True só quando há alguém falando no bloco. Na dúvida ou com erro, False."""
        try:
            return self._julgar(_mono(pcm)[-round(_BLOCO_MAXIMO * taxa):], int(taxa), float(nivel),
                                time.monotonic() if quando is None else float(quando))
        except Exception as exc:
            self._registrar(exc)
            return False

    def _julgar(self, bloco: np.ndarray, taxa: int, nivel: float, quando: float) -> bool:
        if bloco.size < _BLOCO_MINIMO:
            return False
        lotes = self._soando(quando)
        if not nivel >= _AUDIVEL:
            # Jarvis alto e microfone calado: é fone de ouvido, ou uma caixa que não chega até aqui.
            if any(l.nivel > _JARVIS_ALTO and l.fim > quando - _AINDA_SOANDO for l in lotes):
                self._aprender(0.0, reconhecido=True)
            return False
        bloco = bloco - bloco.mean()
        if not bloco @ bloco > 0:
            return False
        if not lotes:
            return True
        if taxa != _TAXA:
            bloco = np.fft.irfft(_espectro(bloco, taxa), _PONTOS)[:round(bloco.size * _TAXA / taxa)]
        return self._decidir(_sobra(bloco, _tocado(lotes, quando)))

    def _decidir(self, sobra: float) -> bool:
        if len(self._sobras) < _AQUECIMENTO:
            # Entra tudo, mesmo sobra alta: numa sala ruim o eco é assim, e sem isso nunca se aprenderia.
            self._aprender(sobra)
            return False
        if sobra < self._limiar:
            self._seguidos = []
            self._aprender(sobra, reconhecido=True)
            return False
        self._seguidos.append(sobra)
        if len(self._seguidos) < _SEGUIDOS_DEMAIS:
            return True
        mudou = float(np.median(self._seguidos)) < _AINDA_TEM_JARVIS
        self._seguidos = []
        if mudou:
            with self._trava:
                self._esquecer_sala()
        return not mudou

    # ── a sala ───────────────────────────────────────────────────────────────────

    def _aprender(self, sobra: float, reconhecido: bool = False) -> None:
        with self._trava:
            self._sobras.append(sobra)
            self._ecos += reconhecido
            sobras = list(self._sobras)
        # A folga sobre os piores ecos deixa o corte subir sozinho quando a sala piora.
        piores = float(np.quantile(sobras, 0.95))
        self._limiar = min(_LIMIAR_MAXIMO, max(_LIMIAR_MINIMO, piores * 1.25 + 0.03))

    @property
    def calibrada(self) -> bool:
        return len(self._sobras) >= _AQUECIMENTO and self._ecos >= _ECOS_PARA_CALIBRAR

    @property
    def confiavel(self) -> bool:
        with self._trava:
            sobras = list(self._sobras)
        return not sobras or float(np.median(sobras)) < _SOBRA_CONFIAVEL

    @property
    def limiar(self) -> float:
        return self._limiar

    @property
    def blocos_necessarios(self) -> int:
        return 5 if self.confiavel else 12

    def _registrar(self, exc: Exception) -> None:
        """Uma linha por tipo de erro: calar de vez esconderia uma guarda que nunca funciona."""
        tipo = type(exc).__name__
        if tipo not in self._erros:
            self._erros.add(tipo)
            print(f"[Eco] {tipo}: {exc}")


def _mono(pcm) -> np.ndarray:
    return np.asarray(pcm, dtype=np.float64).reshape(-1)


def _espectro(som: np.ndarray, taxa: int) -> np.ndarray:
    """Espectro do som completado com zeros até 1,6 s. Cortar ou esticar as frequências já troca a taxa para 16 kHz."""
    linhas = np.fft.rfft(som, round(_PONTOS * taxa / _TAXA)) * (_TAXA / taxa)
    certo = np.zeros(_PONTOS // 2 + 1, dtype=complex)
    cabem = min(linhas.size, certo.size)
    certo[:cabem] = linhas[:cabem]
    return certo


def _tocado(lotes: list[_Lote], ate: float) -> np.ndarray:
    """O último 1,5 s da fala do Jarvis, em 16 kHz, com cada lote no seu lugar do tempo."""
    taxa = lotes[-1].taxa
    trecho = np.zeros(round(_MEMORIA * taxa))
    for lote in lotes:
        onde = round((lote.inicio - (ate - _MEMORIA)) * taxa)
        de, para = max(0, onde), min(trecho.size, onde + lote.pcm.size)
        if para > de:
            trecho[de:para] = lote.pcm[de - onde:para - onde]
    return np.fft.irfft(_espectro(trecho, taxa), _PONTOS)[:round(_MEMORIA * _TAXA)]


def _sobra(bloco: np.ndarray, tocado: np.ndarray) -> float:
    """Fração da energia do bloco que nenhuma soma de cópias atrasadas de `tocado` explica."""
    n = bloco.size
    acumulada = np.concatenate(([0.0], np.cumsum(tocado * tocado)))
    energia = acumulada[n:] - acumulada[:-n]
    if not energia.max() > 0:
        return 1.0
    energia[energia < energia.max() * _TRECHO_FRACO] = np.inf
    espectro = np.fft.rfft(tocado, _PONTOS)
    total = float(bloco @ bloco)
    resto, posicoes = bloco, set()
    for _ in range(_CAMINHOS):
        semelhanca = np.fft.irfft(espectro * np.conj(np.fft.rfft(resto, _PONTOS)), _PONTOS)[:energia.size]
        melhor = int(np.argmax(semelhanca * semelhanca / energia))
        # As vizinhas cobrem o atraso que cai entre duas amostras.
        posicoes.update(p for p in (melhor - 1, melhor, melhor + 1) if 0 <= p < energia.size)
        copias = np.stack([tocado[p:p + n] for p in sorted(posicoes)])
        cruzada = copias @ copias.T
        cruzada += np.eye(len(copias)) * np.trace(cruzada) / len(copias) * 1e-4
        resto = bloco - np.linalg.solve(cruzada, copias @ bloco) @ copias
        if resto @ resto < _JA_EXPLICADO * total:
            break
    return min(1.0, float(resto @ resto) / total)
