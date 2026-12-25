"""Linhas recentes da conversa, para o painel local."""

from __future__ import annotations

from datetime import datetime

_LINHAS: list[dict] = []
_LIMITE = 200


def anotar(texto: str) -> None:
    linha = (texto or "").strip()
    if not linha:
        return
    _LINHAS.append({"hora": datetime.now().strftime("%H:%M:%S"), "texto": linha[:500]})
    if len(_LINHAS) > _LIMITE:
        del _LINHAS[: len(_LINHAS) - _LIMITE]


def listar() -> list[dict]:
    return list(_LINHAS)
