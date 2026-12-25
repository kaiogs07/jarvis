"""Repasse para as estações do HUD Vidro orbital.

O HUD antigo em Qt foi removido. Este módulo ficou porque jarvis/painel/servidor.py e
jarvis/voz/sessao.py ainda chamam jarvis.hud.camada.pedir_estacoes.
"""

from __future__ import annotations


def pedir_estacoes() -> None:
    from jarvis.interface.camada import pedir_estacoes as pedir
    pedir()
