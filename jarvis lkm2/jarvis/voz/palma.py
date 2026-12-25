"""Duas palmas curtas, só com a janela fechada. Sem mandar áudio para a nuvem."""

from __future__ import annotations

import time
from typing import Callable

import numpy as np

# O quadro do microfone tem 64 ms. Olhar o quadro inteiro juntava a palma com o
# eco dela, e a segunda palma só contava se a sala caísse abaixo de um piso fixo
# no intervalo. Aqui o som é fatiado em pedaços de 8 ms e o que vale é o ataque:
# um salto seco sobre o que vinha logo antes.
_FATIA = 128
_TAXA = 16000
# As duas batidas precisam ser fortes, secas, de volume parecido e no ritmo de
# uma palma. Até 01/11/2026 bastava uma passar de 5000 e a outra podia ser um
# estalo de 800 (uma tecla): tecla + batida na mesa abriu a janela sozinha 4 vezes
# (pares 1767+6158, 2241+8364, 4005+10003, 1356+15166 no palma.log).
_FORTE = 8000.0          # cada batida; palma de verdade passa de 20000
_CAUDA = 0.35            # 70-130 ms depois, o som tem de ter caído abaixo disto do pico
_PROPORCAO = 3.0         # a mais forte no máximo 3x a mais fraca
_INTERVALO = (0.15, 0.8)  # segundos entre as duas

# Diagnóstico de calibragem: o que o microfone real entrega. Só grava com
# "diagnostico": {"palma": true} em dados/ajustes.json (lido de novo a cada 30 s).
import json as _json
from jarvis.configuracao import DADOS as _DADOS
_DIARIO = _DADOS / "palma.log"
_LIGADO = [False, -1e9]   # [ligado, quando foi lido]


def _diagnostico_ligado() -> bool:
    agora = time.monotonic()
    if agora - _LIGADO[1] > 30:
        _LIGADO[1] = agora
        try:
            from jarvis.ajustes import diagnostico
            _LIGADO[0] = diagnostico("palma")
        except Exception:
            _LIGADO[0] = False
    return _LIGADO[0]


def _anotar(**dados) -> None:
    if not _diagnostico_ligado():
        return
    try:
        dados["h"] = time.strftime("%H:%M:%S")
        # Sem teto o diário cresce para sempre: passando de 1 MB, o anterior vira .1 e este recomeça.
        if _DIARIO.exists() and _DIARIO.stat().st_size > 1_000_000:
            _DIARIO.replace(_DIARIO.with_suffix(".log.1"))
        with _DIARIO.open("a", encoding="utf-8") as f:
            f.write(_json.dumps(dados) + chr(10))
    except Exception:
        pass


class DetectorPalma:
    def __init__(self, ao_detectar: Callable[[], None]):
        self._ao_detectar = ao_detectar
        self._zerar()

    def _zerar(self) -> None:
        self._base = 120.0
        self._recentes = [0.0] * 4      # picos dos últimos 32 ms
        self._amostras = 0              # relógio em amostras, imune a atraso de callback
        self._ataque = -1.0             # instante do último ataque
        self._candidata = None          # [instante, pico, cauda] à espera de confirmação
        self._primeira = -1.0           # instante da palma que espera o par
        self._pico_primeira = 0.0
        self._espera = 0.0
        self._ultimo_feed = 0.0
        self._resto = np.zeros(0, dtype=np.float32)
        self._diag_t = 0.0
        self._diag_max = 0.0
        self._diag_env = []

    def feed(self, quadro) -> None:
        try:
            x = np.asarray(quadro, dtype=np.float32).reshape(-1)
        except Exception:
            return
        if x.size < 32:
            return
        agora = time.monotonic()
        # O detector só é alimentado com a janela fechada. Voltando de um
        # intervalo, o que ele lembrava já não descreve a sala.
        if agora - self._ultimo_feed > 0.5:
            self._zerar()
        self._ultimo_feed = agora
        if self._resto.size:
            x = np.concatenate([self._resto, x])
        inteiras = x.size // _FATIA
        self._resto = x[inteiras * _FATIA:]
        if not inteiras:
            return
        fatias = np.abs(x[:inteiras * _FATIA]).reshape(inteiras, _FATIA)
        picos = fatias.max(axis=1)
        medias = np.sqrt((fatias * fatias).mean(axis=1))
        for pico, rms in zip(picos.tolist(), medias.tolist()):
            self._amostras += _FATIA
            if self._fatia(pico, rms, self._amostras / _TAXA):
                return

    def _fatia(self, pico: float, rms: float, t: float) -> bool:
        antes = max(self._recentes)
        self._recentes.pop(0)
        self._recentes.append(pico)
        self._diag_max = max(self._diag_max, pico)
        if t - self._diag_t > 10:
            _anotar(ev="vivo", base=round(self._base), max10s=round(self._diag_max))
            self._diag_t = t
            self._diag_max = 0.0
        if self._diag_env and len(self._diag_env) < 40:
            self._diag_env.append(round(pico))
            if len(self._diag_env) == 40:
                _anotar(ev="envelope", picos=self._diag_env)
                self._diag_env = []
        elif not self._diag_env and pico > 600 and pico > antes * 1.5:
            self._diag_env = [round(antes), round(pico)]
        if t < self._espera:
            return False
        cand = self._candidata
        if cand is not None:
            dt = t - cand[0]
            if dt < 0.03:
                cand[1] = max(cand[1], pico)
                return False
            if dt <= 0.13:
                if dt >= 0.07:
                    cand[2] = max(cand[2], pico)
                return False
            self._candidata = None
            seca = cand[2] < cand[1] * _CAUDA
            _anotar(ev="candidata", pico=round(cand[1]), cauda=round(cand[2]), base=round(self._base),
                    aceita=seca and cand[1] >= _FORTE)
            # Palma some em décimos de segundo. Sílaba e música continuam soando.
            if seca and self._palma(cand[0], cand[1]):
                return True
            if not seca:
                # Barulho que continua soando no meio: não é um par de palmas na sala quieta.
                self._primeira = -1.0
        if self._primeira >= 0 and t - self._primeira > _INTERVALO[1]:
            self._primeira = -1.0
        ataque = (
            pico > max(self._base * 5.0, 800.0)
            and pico > antes * 1.8
            and t - self._ataque > 0.15
        )
        if ataque:
            self._ataque = t
            self._candidata = [t, pico, 0.0]
        elif t - self._ataque > 0.2:
            # O silêncio da sala acompanha devagar; a cauda da palma não entra.
            self._base = 0.99 * self._base + 0.01 * min(rms, self._base * 3.0)
        return False

    def _palma(self, t: float, pico: float) -> bool:
        # Medido no microfone real: fala, teclado e o clique de fechar a janela
        # batem em torno de 1000; a palma passa de 20000. Batida fraca não conta
        # nem como primeira: não abre par com um estalo de tecla.
        if pico < _FORTE:
            return False
        if (self._primeira >= 0 and _INTERVALO[0] <= t - self._primeira <= _INTERVALO[1]
                and max(pico, self._pico_primeira) <= _PROPORCAO * min(pico, self._pico_primeira)):
            self._primeira = -1.0
            self._espera = t + 1.2
            _anotar(ev="PAR")
            try:
                self._ao_detectar()
            except Exception:
                pass
            return True
        self._primeira = t
        self._pico_primeira = pico
        return False
