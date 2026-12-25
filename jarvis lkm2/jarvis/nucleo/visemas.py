"""A boca do Jarvis: junta a legenda e o áudio da fala numa agenda de formas, uma a cada 20 ms.

Cada fonte manda no que sabe. A legenda diz quais sons vêm, e só ela revela os lábios fechados
de um "m"; o áudio diz quando há voz e com que força. Sem legenda, a boca segue só o áudio.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from collections import deque
from typing import NamedTuple

import numpy as np

# ── o que se mede no áudio ───────────────────────────────────────────────────────

PASSO = 0.02              # segundos por quadro
_JANELA = 1024
_RMS_MUDO, _RMS_CHEIO = 60.0, 2600.0


def nivel(pcm) -> float:
    """Volume de 0 a 1 de um trecho int16. Vazio ou inválido dá 0."""
    try:
        som = np.asarray(pcm, dtype=np.float64).reshape(-1)
        return float(_volume(som[None, :])[0]) if som.size else 0.0
    except (TypeError, ValueError):
        return 0.0


def _volume(trechos: np.ndarray) -> np.ndarray:
    rms = np.sqrt(np.mean(trechos * trechos, axis=1))
    return np.clip(np.nan_to_num((rms - _RMS_MUDO) / (_RMS_CHEIO - _RMS_MUDO)), 0.0, 1.0)


def analisar(pcm, taxa: int) -> list[tuple[float, float, float]]:
    """(nível, abertura, largura) de cada passo de 20 ms do lote. Lote curto demais ou inválido: lista vazia."""
    try:
        som = np.asarray(pcm, dtype=np.float64).reshape(-1)
        passo = round(taxa * PASSO)
        if som.size < _JANELA or passo < 1:
            return []
    except (TypeError, ValueError):
        return []
    comecos = np.arange(som.size // passo) * passo
    volumes = _volume(som[:comecos.size * passo].reshape(-1, passo))
    # Nos últimos passos a janela recua, em vez de sair do lote: assim todo passo tem quadro.
    janelas = np.lib.stride_tricks.sliding_window_view(som, _JANELA)[np.minimum(comecos, som.size - _JANELA)]
    potencia = np.abs(np.fft.rfft(janelas * np.hanning(_JANELA), axis=1)) ** 2
    hertz = np.fft.rfftfreq(_JANELA, 1 / taxa)

    def forca(de: float, ate: float) -> np.ndarray:
        return np.sqrt(potencia[:, (hertz >= de) & (hertz < ate)].sum(axis=1)) + 1e-9

    grave, aberto, chiado = forca(150, 450), forca(450, 1100), forca(3800, 8000)
    esticado, bico = forca(1700, 3200), forca(600, 1300)
    abertura = aberto / (aberto + 1.5 * grave) * (1 - chiado / (chiado + aberto + grave))
    # Boca escancarada não estica nem faz bico.
    largura = (esticado - bico) / (esticado + bico) * (1 - abertura ** 2)
    return [(v, a, l) if v > 0 else (0.0, 0.0, 0.0)
            for v, a, l in zip(volumes.tolist(), abertura.tolist(), largura.tolist())]


# ── o que se lê na legenda ───────────────────────────────────────────────────────

class _Forma(NamedTuple):
    abertura: float       # 0 fechada, 1 toda aberta
    largura: float        # -1 bico, +1 esticada
    duracao: float        # em vogais


_FECHADA = _Forma(0.0, 0.0, 0.5)
_PAUSA = _Forma(0.05, 0.0, 1.25)
_FORMAS = {
    "a": _Forma(0.92, 0.0, 1.0),
    "e": _Forma(0.52, 0.48, 1.0),
    "i": _Forma(0.20, 0.85, 1.0),
    "o": _Forma(0.55, -0.60, 1.0),
    "u": _Forma(0.18, -0.90, 1.0),
    **dict.fromkeys("mbp", _FECHADA),
    **dict.fromkeys("fv", _Forma(0.02, 0.15, 0.6)),
    **dict.fromkeys("szxj", _Forma(0.15, 0.45, 0.65)),
    **dict.fromkeys("ltdnkr", _Forma(0.30, 0.0, 0.5)),
}

# Letras de fora do português, pela mais próxima. O "k" serve a todo som de garganta.
_PARECIDAS = str.maketrans({"ø": "o", "ł": "l", "ß": "s", "æ": "e", "œ": "e", "ı": "i", "đ": "d", "ð": "d", "þ": "t",
                            "ç": "s", "ъ": "", "ь": "", "ψ": "ps", "ξ": "ks"}
                           | dict(zip("абвгдежзиклмнопрстуфхцчшщыэюяіїєґјљњћђџ",
                                      "abvkdejziklmnoprstufksxxxieuaiiekilnxdx"))
                           | dict(zip("αβγδεζηθικλμνοπρσςτυφχω", "avkdezitiklmnoprsstifko")))
# Ortografia do português: "c" e "g" mudam com a vogal seguinte e o "h" só vale nos pares.
_ORTOGRAFIA = [(re.compile(padrao), som) for padrao, som in (
    ("ch", "x"), ("h", ""), ("[qg]u(?=[ei])", "k"), ("c(?=[eiy])", "s"), ("g(?=[eiy])", "j"), ("[cgq]", "k"),
    ("w", "u"), ("y", "i"))]
_PEDACO = re.compile(r"(?P<pausa>[.,;:!?…\n]+)|(?P<espaco>\s+)|(?P<palavra>[^\W\d_]+)")

_FILA_MAXIMA = 600
_ESPACO = 1 / 3           # quanto um espaço prolonga a forma anterior, em vogais
_LETRAS_CONHECIDAS = 0.55
_VOGAL_CALMA, _VOGAL_CORRIDA = 0.105, 0.045   # segundos
_FILA_CORRIDA = 45        # com tantas formas esperando, a boca anda no ritmo mais rápido
_PESO_DO_TEXTO = 0.75


def _letras_latinas(texto: str) -> str:
    trocado = texto.lower().translate(_PARECIDAS)
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", trocado) if not unicodedata.combining(c))
    # De novo: "й" e "ή" só viram letras da tabela depois de perder o acento.
    return sem_acento.translate(_PARECIDAS)


def _sons(palavra: str) -> str:
    for padrao, som in _ORTOGRAFIA:
        palavra = padrao.sub(som, palavra)
    return palavra


class FluxoDeVisemas:
    def __init__(self):
        self._trava = threading.Lock()
        self._fila: deque[_Forma] = deque(maxlen=_FILA_MAXIMA)
        self._atual: _Forma | None = None
        self._resta = 0.0            # quanto falta da forma atual, em vogais

    @property
    def pendentes(self) -> int:
        return len(self._fila)

    def zerar(self) -> None:
        with self._trava:
            self._fila.clear()
            self._atual = None
            self._resta = 0.0

    def texto(self, trecho: str) -> None:
        latino = _letras_latinas(str(trecho or ""))
        letras = [c for c in latino if c.isalpha()]
        if not letras or sum("a" <= c <= "z" for c in letras) < _LETRAS_CONHECIDAS * len(letras):
            return
        with self._trava:
            colado = True            # a última forma da fila encosta na próxima letra
            for pedaco in _PEDACO.finditer(latino):
                if pedaco["pausa"]:
                    self._por(_PAUSA, colado)
                    colado = True
                elif pedaco["espaco"]:
                    if self._fila and self._fila[-1] is not _PAUSA:
                        ultima = self._fila[-1]
                        self._fila[-1] = ultima._replace(duracao=ultima.duracao + _ESPACO)
                    colado = False
                else:
                    for som in _sons(pedaco["palavra"]):
                        if som in _FORMAS:
                            self._por(_FORMAS[som], colado)
                            colado = True

    def _por(self, forma: _Forma, colado: bool) -> None:
        """Letra dobrada ou da mesma família da anterior é um movimento só."""
        if not (colado and self._fila and self._fila[-1][:2] == forma[:2]):
            self._fila.append(forma)

    def quadros(self, audio, passo: float) -> list[tuple[float, float, float]]:
        with self._trava:
            return [self._quadro(*medida, passo) for medida in audio]

    def _quadro(self, volume: float, abertura: float, largura: float, passo: float) -> tuple[float, float, float]:
        volume = _entre(volume, 0.0, 1.0)
        if not volume:
            return 0.0, 0.0, 0.0
        self._andar(passo)
        abertura, largura = _entre(abertura, 0.0, 1.0), _entre(largura, -1.0, 1.0)
        forma = self._atual
        if forma is None or (forma is _PAUSA and not self._fila):
            return volume, abertura, largura
        abertura = forma.abertura * _PESO_DO_TEXTO + abertura * (1 - _PESO_DO_TEXTO)
        largura = forma.largura * _PESO_DO_TEXTO + largura * (1 - _PESO_DO_TEXTO)
        if forma[:2] == _FECHADA[:2]:
            abertura, largura = 0.0, 0.0
        return volume, abertura, largura

    def _andar(self, passo: float) -> None:
        cheia = min(1.0, len(self._fila) / _FILA_CORRIDA)
        self._resta -= passo / (_VOGAL_CALMA + (_VOGAL_CORRIDA - _VOGAL_CALMA) * cheia)
        while self._resta <= 0 and self._fila:
            self._atual = self._fila.popleft()
            self._resta += self._atual.duracao
        self._resta = max(self._resta, 0.0)


def _entre(valor: float, menor: float, maior: float) -> float:
    return float(min(maior, max(menor, valor)))
