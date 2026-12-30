"""Cards de notícias a partir dos feeds escolhidos no painel."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zlib
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus, urlparse
from urllib.request import Request, urlopen

from jarvis.ajustes import FEEDS, carregar
from jarvis.radar import idioma

_BUSCA = ("https://news.google.com/rss/search?q={termo}"
          "&hl=pt-BR&gl=BR&ceid=BR:pt-419")

# Portais que põem no título do feed o nome da seção, e não o deles.
_PORTAIS = {"g1.globo.com": "G1", "olhardigital.com.br": "Olhar Digital"}
_MAXIMO = 2_000_000


def por_tema(limite: int = 2) -> list[dict]:
    feeds = carregar().get("feeds") or FEEDS
    from jarvis.radar.perfil import assuntos
    feeds = list(feeds)
    temas = {str(f.get("tema", "")).lower() for f in feeds}
    for tema in assuntos()[:3]:
        if tema.lower() not in temas:
            feeds.append({"tema": tema, "url": _BUSCA.format(termo=quote_plus(tema))})
    with ThreadPoolExecutor(max_workers=6, thread_name_prefix="radar") as fila:
        saida = [item for itens in fila.map(_do_tema, feeds) for item in itens[:limite]]
    idioma.traduzir(saida)
    from jarvis.radar.perfil import ordenar
    return ordenar(saida)


def _do_tema(feed: dict) -> list[dict]:
    tema = str(feed.get("tema") or "Geral")
    url = str(feed.get("url") or "").strip()
    if not url:
        return []
    itens = _itens(url)
    if not itens and tema != "Geral":       # a fonte não respondeu: o assunto não fica sem notícia
        itens = _itens(_BUSCA.format(termo=quote_plus(tema)))
    for item in itens:
        item["tema"] = tema
    return itens


def buscar(consulta: str, limite: int = 3) -> list[dict]:
    """Notícias de um assunto pedido na hora, com a capa de cada matéria."""
    termo = " ".join((consulta or "").split())
    if not termo:
        return []
    itens = _itens(_BUSCA.format(termo=quote_plus(termo)))[:limite]
    for item in itens:
        item["tema"] = termo
    idioma.traduzir(itens)
    return itens


def _local(tag: str) -> str:
    return tag.split("}")[-1].lower()


def _aberto(bruto: bytes) -> bytes:
    """O G1 manda comprimido mesmo a quem não pediu."""
    return zlib.decompressobj(31).decompress(bruto, _MAXIMO) if bruto.startswith(b"\x1f\x8b") else bruto


def _itens(url: str) -> list[dict]:
    try:
        req = Request(url, headers={"User-Agent": "jarvis-lkm2"})
        with urlopen(req, timeout=5) as resp:
            xml = _aberto(resp.read(_MAXIMO))
        raiz = ET.fromstring(xml)
    except Exception:
        return []
    canal = ""
    for el in raiz.iter():
        if _local(el.tag) == "title" and el.text:
            canal = el.text.strip()
            break
    portal = _PORTAIS.get(urlparse(url).hostname or "", "")
    itens = []
    for bloco in raiz.iter():
        if _local(bloco.tag) not in ("item", "entry"):
            continue
        titulo = ""
        link = ""
        quando = ""
        fonte = portal or canal
        imagem = ""
        html_img = ""
        fonte_url = ""
        resumo = ""
        for filho in bloco.iter():
            nome = _local(filho.tag)
            if nome == "title" and not titulo and filho.text:
                titulo = filho.text.strip()
            elif nome == "link" and not link:
                link = (filho.get("href") or filho.text or "").strip()
            elif nome in ("pubdate", "published", "updated") and not quando and filho.text:
                quando = filho.text.strip()[:120]
            elif nome == "source" and filho.text:
                fonte = filho.text.strip()
                fonte_url = filho.get("url") or ""
            elif nome in ("content", "thumbnail", "enclosure", "image") and not imagem:
                candidato = (filho.get("url") or filho.get("href") or "").strip()
                tipo = (filho.get("type") or "").lower()
                medium = (filho.get("medium") or "").lower()
                if candidato.startswith(("http://", "https://")) and (
                    nome in ("thumbnail", "image") or tipo.startswith("image/") or medium == "image"
                ):
                    imagem = candidato
                elif not html_img and filho.text:
                    achado = re.search(r"""<img[^>]+src=["'](https?://[^"']+)""", filho.text, re.I)
                    if achado:
                        html_img = achado.group(1)
            elif nome in ("description", "summary") and not html_img and (filho.text or ""):
                achado = re.search(r"""<img[^>]+src=["'](https?://[^"']+)""", filho.text or "", re.I)
                if achado:
                    html_img = achado.group(1)
        if not imagem:
            imagem = html_img
        if titulo and titulo != canal:
            itens.append({
                "titulo": titulo,
                "fonte": fonte or canal,
                "quando": quando,
                "fonte_url": fonte_url,
                "resumo": resumo,
                "imagem": imagem,
                "url": link,
            })
        if len(itens) >= 4:
            break
    lingua = idioma.de(" ".join(item["titulo"] for item in itens))      # os títulos juntos dizem mais do que um só
    for item in itens:
        item["lingua"] = lingua
    return itens
