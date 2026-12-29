"""O site do Jarvis: o endereço e como falar com ele. Só a chave de ativação identifica a pessoa."""

from __future__ import annotations

import json
import os
import ssl
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

SITE = "https://jarvis.zyronstack.com"
_LIMITE = 512 * 1024


class _SemDesvio(HTTPRedirectHandler):
    def redirect_request(self, *_a, **_k):      # a chave não segue para outro endereço
        return None


def site() -> str:
    """JARVIS_SITE troca o endereço por outro com https, ou por um neste computador."""
    outro = os.environ.get("JARVIS_SITE", "").strip().rstrip("/")
    partes = urlsplit(outro)
    aqui = partes.scheme == "http" and partes.hostname in ("localhost", "127.0.0.1")
    return outro if partes.hostname and (partes.scheme == "https" or aqui) else SITE


def _certificados() -> ssl.SSLContext:
    """Os do computador e os que vêm com o Jarvis: no instalado, o Python pode não achar os do computador."""
    contexto = ssl.create_default_context()
    try:
        import certifi
        contexto.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return contexto


def pedir(rota: str, chave: str, corpo: dict | None = None, espera: float = 12):
    """O JSON que o site respondeu. Levanta HTTPError se ele recusou, OSError ou ValueError se não deu para falar."""
    pedido = Request(f"{site()}/api/jarvis/{rota}", json.dumps(corpo or {}).encode("utf-8"),
                     {"Authorization": f"Bearer {chave}", "Content-Type": "application/json", "User-Agent": "Jarvis"})
    with build_opener(_SemDesvio, HTTPSHandler(context=_certificados())).open(pedido, timeout=espera) as resposta:
        return json.loads(resposta.read(_LIMITE))
