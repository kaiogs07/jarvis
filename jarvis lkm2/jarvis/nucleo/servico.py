"""De qual serviço do Google é uma chave "AQ.": do Gemini (AI Studio) ou da Vertex (Google Cloud).

Desde maio de 2026 as chaves novas dos dois começam igual, e cada serviço só aceita as suas. O começo não
decide: quem decide é perguntar aos dois, uma vez por chave. A resposta fica guardada, sem a chave junto.
Enquanto não se sabe, a chave é tratada como da Vertex, que era a única a usar esse começo.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jarvis.nucleo import preferencias

GEMINI, VERTEX = "gemini", "vertex"
_CAMPO = "servico_da_chave"
_GUARDADAS = 8
_PRAZO_S = 8
_ESPERA_S = 30            # sem resposta clara, quanto tempo passa até perguntar de novo
_agora = time.monotonic
_trava = threading.Lock()
_sem_resposta: dict[str, float] = {}

# Nenhum dos dois pedidos é cobrado: um lista modelos, o outro só conta palavras.
_LISTAR = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"
_CONTAR = "https://aiplatform.googleapis.com/v1/publishers/google/models/gemini-2.5-flash:countTokens"


def _marca(chave: str) -> str:
    return hashlib.sha256(chave.encode("utf-8", "replace")).hexdigest()[:16]


def _guardados() -> dict:
    valor = preferencias.obter(_CAMPO)
    return valor if isinstance(valor, dict) else {}


def conhecido(chave: str) -> str:
    """GEMINI, VERTEX ou "" se ainda não se sabe. Não usa a internet."""
    chave = str(chave or "").strip()
    if not chave:
        return ""
    if not chave.startswith("AQ."):
        return GEMINI
    valor = _guardados().get(_marca(chave))
    return valor if valor in (GEMINI, VERTEX) else ""


def e_vertex(chave: str) -> bool:
    chave = str(chave or "").strip()
    return chave.startswith("AQ.") and conhecido(chave) != GEMINI


def _aceita(endereco: str, chave: str, corpo: dict | None = None) -> bool | None:
    """Se o serviço reconhece a chave; None quando não deu para saber (sem internet, serviço fora do ar)."""
    pedido = Request(endereco, headers={"x-goog-api-key": chave, "Content-Type": "application/json"},
                     data=json.dumps(corpo).encode("utf-8") if corpo else None)
    try:
        with urlopen(pedido, timeout=_PRAZO_S):
            return True
    except HTTPError as erro:
        with erro:
            # Modelo que saiu do ar e limite de uso só aparecem para quem passou pela porta.
            return True if erro.code in (404, 429) else False if erro.code in (400, 401, 403) else None
    except Exception:
        return None


def _perguntar(chave: str) -> str:
    with ThreadPoolExecutor(2) as dupla:
        gemini = dupla.submit(_aceita, _LISTAR, chave)
        vertex = dupla.submit(_aceita, _CONTAR, chave, {"contents": [{"role": "user", "parts": [{"text": "ok"}]}]})
        gemini, vertex = gemini.result(), vertex.result()
    if vertex:
        return VERTEX
    return GEMINI if gemini and vertex is False else ""


def descobrir(chave: str) -> str:
    """Como `conhecido`, mas pergunta ao Google quando não sabe. Demora: não chamar da janela."""
    chave = str(chave or "").strip()
    sabido = conhecido(chave)
    if sabido or not chave:
        return sabido
    with _trava:
        sabido = conhecido(chave)            # outra thread pode ter perguntado enquanto esta esperava
        marca = _marca(chave)
        if sabido or _agora() < _sem_resposta.get(marca, 0.0):
            return sabido
        achado = _perguntar(chave)
        if not achado:
            _sem_resposta[marca] = _agora() + _ESPERA_S
            return ""
        outros = [(m, s) for m, s in _guardados().items() if m != marca][-(_GUARDADAS - 1):]
        try:
            preferencias.gravar(**{_CAMPO: dict([*outros, (marca, achado)])})
        except Exception as erro:
            print(f"[Chave] não consegui guardar de qual serviço ela é ({type(erro).__name__}).")
            return ""
    print(f"[Chave] a chave AQ. é {'do Gemini' if achado == GEMINI else 'da Vertex'}.")
    return achado
