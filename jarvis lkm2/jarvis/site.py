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


def endereco(variavel: str, padrao: str) -> str:
    """A variável de ambiente troca o endereço por outro com https, ou por um neste computador."""
    outro = os.environ.get(variavel, "").strip().rstrip("/")
    partes = urlsplit(outro)
    aqui = partes.scheme == "http" and partes.hostname in ("localhost", "127.0.0.1")
    return outro if partes.hostname and (partes.scheme == "https" or aqui) else padrao


def site() -> str:
    return endereco("JARVIS_SITE", SITE)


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
    with abrir(rota, chave, corpo, espera) as resposta:
        return json.loads(resposta.read(_LIMITE))


def abrir(rota: str, chave: str, corpo: dict | None = None, espera: float = 12, **cabecalhos: str):
    """A resposta do site, para quem vai ler aos poucos."""
    pedido = Request(f"{site()}/api/jarvis/{rota}", json.dumps(corpo or {}).encode("utf-8"),
                     {"Authorization": f"Bearer {chave}", "Content-Type": "application/json", "User-Agent": "Jarvis", **cabecalhos})
    return build_opener(_SemDesvio, HTTPSHandler(context=_certificados())).open(pedido, timeout=espera)


def abrir_publico(url: str, espera: float = 12, **cabecalhos: str):
    """Um endereço qualquer, sem chave nenhuma: aqui dá para seguir desvios."""
    return build_opener(HTTPSHandler(context=_certificados())).open(Request(url, headers={"User-Agent": "Jarvis", **cabecalhos}), timeout=espera)
