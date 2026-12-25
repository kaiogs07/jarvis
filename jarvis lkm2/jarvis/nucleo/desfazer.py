"""O "desfaz isso": as últimas mudanças reversíveis que o Jarvis fez, só na memória.

Quem muda alguma coisa guarda aqui um rótulo curto, no passado, e uma função que põe
tudo de volta. Essa função devolve uma frase quando conseguiu e levanta erro, com o
motivo em português, quando não conseguiu. Fechar o Jarvis esquece a lista.
"""

from __future__ import annotations

import json
import threading
from typing import Callable

LIMITE = 10
MAX_ROTULO = 120
MAX_MOTIVO = 200

_trava = threading.Lock()
_mudancas: list[tuple[str, Callable[[], str]]] = []


def registrar(rotulo: str, funcao: Callable[[], str]) -> None:
    """Guarda uma mudança que já aconteceu. Nunca levanta erro: o trabalho em si já deu certo."""
    if not callable(funcao):
        return
    texto = " ".join(rotulo.split()) if isinstance(rotulo, str) else ""
    with _trava:
        _mudancas.append((texto[:MAX_ROTULO] or "última mudança", funcao))
        del _mudancas[:max(0, len(_mudancas) - LIMITE)]


def desfazer_ultimo() -> str:
    """Reverte a mudança mais recente. Dando certo ou não, ela sai da lista: cada uma tem uma tentativa só."""
    with _trava:
        ultima = _mudancas.pop() if _mudancas else None
    if ultima is None:
        return _resposta(False, "Não há nada para desfazer. Aqui só entram mudanças de arquivos e de ajustes "
                                "que o próprio Jarvis fez.")
    rotulo, reverter = ultima
    # Fora da trava: a reversão é código de outra ferramenta, demora e pode chamar este módulo.
    try:
        frase = str(reverter() or "").strip()
    except (Exception, SystemExit) as erro:
        motivo = (str(erro).strip() or type(erro).__name__)[:MAX_MOTIVO]
        return _resposta(False, f"Não consegui desfazer ({rotulo}): {motivo}", mudanca=rotulo)
    return _resposta(True, f"Desfeito: {rotulo}." + (f" {frase}" if frase else ""), mudanca=rotulo)


def historico() -> list[str]:
    """Os rótulos do que ainda dá para desfazer, do mais recente para o mais antigo."""
    with _trava:
        return [rotulo for rotulo, _ in reversed(_mudancas)]


def limpar() -> None:
    with _trava:
        _mudancas.clear()


def _resposta(ok: bool, detalhe: str, **campos) -> str:
    return json.dumps({"ok": ok, "detalhe": detalhe, **campos}, ensure_ascii=False)
