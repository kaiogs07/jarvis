"""Vozes sintéticas para os testes de som: vogais de 0,2 s somando harmônicos, sem gravação nenhuma."""

from __future__ import annotations

import numpy as np

# vogal: formantes (centro em Hz, largura em Hz, peso)
FORMANTES = {
    "a": ((700, 130, 1.0), (1200, 150, 0.6), (2500, 250, 0.2)),
    "e": ((480, 100, 1.0), (1900, 200, 0.5), (2600, 250, 0.25)),
    "i": ((300, 80, 1.0), (2300, 200, 0.5), (3000, 300, 0.3)),
    "o": ((480, 100, 1.0), (850, 130, 0.6), (2500, 250, 0.1)),
    "u": ((320, 80, 1.0), (750, 120, 0.4), (2300, 250, 0.08)),
}


def fala(instantes, tom: float, vogais: str, volume: float, escala: float = 1.0) -> np.ndarray:
    """Som em cada instante (segundos). Antes do instante 0 é silêncio."""
    t = np.asarray(instantes, dtype=float)
    harmonicos = np.arange(1, int(7000 / tom) + 1) * tom
    posicao = np.floor(t / 0.2 + 1e-9).astype(int) % len(vogais)
    som = np.zeros(t.size)
    for indice, vogal in enumerate(vogais):
        aqui = (posicao == indice) & (t >= 0)
        if aqui.any():
            forca = 0.01 + sum(p * np.exp(-(((harmonicos - escala * f) / b) ** 2)) for f, b, p in FORMANTES[vogal])
            forca /= np.sqrt((forca ** 2).sum() / 2)
            som[aqui] = np.sin(2 * np.pi * np.outer(t[aqui], harmonicos)) @ forca
    return som * volume


def jarvis(t) -> np.ndarray:
    return fala(t, 120, "aeiouoiea", 2250)


def pessoa_d(t, volume: float = 2250) -> np.ndarray:
    return fala(t, 210, "iaueo", volume, 1.18)


def pessoa_p(t, volume: float = 2250) -> np.ndarray:
    return fala(t, 135, "oaeiu", volume, 1.04)


def int16(som) -> np.ndarray:
    return np.clip(np.rint(som), -32768, 32767).astype(np.int16)
