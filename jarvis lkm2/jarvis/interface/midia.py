"""Imagens que a interface web mostra sem sair do esquema jarvis://.

Capas de notícias, quadros da câmera e o QR do acesso remoto chegam ao Python
como bytes. Em vez de mandar base64 pela ponte (pesado e lento a 10 quadros por
segundo), o Python guarda os bytes aqui e manda só o endereço
`jarvis://app/midia/<nome>`; o esquema dos painéis entrega o arquivo.
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict

_LIMITE = 96
_lock = threading.Lock()
_itens: "OrderedDict[str, tuple[bytes, str]]" = OrderedDict()


def _tipo(dados: bytes) -> str:
    if dados[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if dados[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "image/webp"
    if dados[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if dados.lstrip()[:4] in (b"<svg", b"<?xm"):
        return "image/svg+xml"
    return "application/octet-stream"


def guardar(dados: bytes | None, nome: str = "") -> str:
    """Guarda os bytes e devolve o endereço. Sem bytes, devolve ''.

    `nome` fixo (ex.: 'camera') troca o conteúdo no mesmo lugar; o endereço leva
    um contador para o navegador não reaproveitar o quadro anterior do cache.
    """
    if not dados:
        return ""
    dados = bytes(dados)
    chave = nome or hashlib.sha1(dados).hexdigest()[:20]
    with _lock:
        _itens[chave] = (dados, _tipo(dados))
        _itens.move_to_end(chave)
        while len(_itens) > _LIMITE:
            _itens.popitem(last=False)
    if nome:
        guardar.versao = getattr(guardar, "versao", 0) + 1
        return f"jarvis://app/midia/{chave}?v={guardar.versao}"
    return f"jarvis://app/midia/{chave}"


def obter(chave: str) -> tuple[bytes, str] | None:
    chave = chave.split("?", 1)[0].strip("/")
    with _lock:
        return _itens.get(chave)
