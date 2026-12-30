"""Metadados e foto publicados pela fonte; rede fora da thread da interface."""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlparse
from urllib.request import Request, urlopen

# Vários portais devolvem 403 para um agente que não parece navegador, e aí a
# matéria ficava sem og:image.
_AGENTE = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
_CACHE = OrderedDict()
_ORIGINAIS = OrderedDict()
_LOCK = threading.Lock()


def endereco(valor: str) -> str:
    valor = str(valor or "").strip()
    p = urlparse(valor)
    return valor if p.scheme in ("http", "https") and p.hostname else ""


def _ascii(url: str) -> str:
    """Endereço com acento derruba o urlopen antes de sair da máquina, e nome
    de arquivo com "ç" ou "ã" é comum em portal brasileiro."""
    return quote(url, safe=":/?#[]@!$&'()*+,;=%~-._")


class Metadados(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.valores = {}

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        a = dict(attrs)
        chave = (a.get("property") or a.get("name") or "").lower()
        if chave and a.get("content"):
            self.valores.setdefault(chave, a["content"])


def _parece_imagem(bruto: bytes) -> bool:
    if bruto.startswith(b"\xff\xd8\xff") or bruto.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if bruto.startswith((b"GIF87a", b"GIF89a")):
        return True
    return len(bruto) >= 12 and bruto.startswith(b"RIFF") and bruto[8:12] == b"WEBP"


def baixar_imagem(url: str, limite: int = 5_000_000) -> bytes:
    if not endereco(url):
        return b""
    teto = max(1, min(int(limite), 5_000_000))
    try:
        pedido = Request(_ascii(url), headers={"User-Agent": _AGENTE, "Accept": "image/webp,image/png,image/jpeg,image/*;q=0.8"})
        with urlopen(pedido, timeout=6) as resp:
            bruto = resp.read(teto + 1)
            if len(bruto) > teto:
                return b""
            # Só o que a tela sabe desenhar. AVIF e SVG chegavam como image/* e
            # viravam um quadro vazio em vez de cair na imagem seguinte.
            return bruto if _parece_imagem(bruto[:16]) else b""
    except Exception:
        return b""


def _original(item: dict) -> str:
    """Google RSS é um redirecionador. Só aceita resolução no site da fonte."""
    url = endereco(item.get("url", ""))
    if urlparse(url).hostname != "news.google.com":
        return url
    with _LOCK:
        if url in _ORIGINAIS:
            return _ORIGINAIS[url]
    host = urlparse(endereco(item.get("fonte_url", ""))).hostname
    direto = _decodificar_google(url)
    dominio = urlparse(direto).hostname or ""
    if direto and dominio != "news.google.com" and (not host or dominio == host or dominio.endswith("." + host)):
        with _LOCK:
            _ORIGINAIS[url] = direto
            while len(_ORIGINAIS) > 40:
                _ORIGINAIS.popitem(last=False)
        return direto
    if not host:
        return url
    try:
        from jarvis.ferramentas.busca import buscar_ddg
        titulo = str(item.get("titulo_original") or item.get("titulo") or "")
        palavras = set(re.findall(r"\w{4,}", titulo.lower()))
        compacto = " ".join(w for w in re.findall(r"\w{4,}", titulo) if w.lower() not in ("pela", "para", "sobre", "usando", "suspeita", "comenta"))
        for consulta in (titulo, " ".join(compacto.split()[:6])):
            for r in buscar_ddg(f'{consulta} site:{host}', limite=3):
                candidato = endereco(r.get("url", ""))
                dominio = urlparse(candidato).hostname or ""
                comuns = palavras.intersection(re.findall(r"\w{4,}", str(r.get("title", "")).lower()))
                if (dominio == host or dominio.endswith("." + host)) and len(comuns) / max(1, len(palavras)) >= .6:
                    with _LOCK:
                        _ORIGINAIS[url] = candidato
                        while len(_ORIGINAIS) > 40:
                            _ORIGINAIS.popitem(last=False)
                    return candidato
    except Exception:
        pass
    return url


def _decodificar_google(url: str) -> str:
    try:
        from googlenewsdecoder import gnewsdecoder
        resultado = gnewsdecoder(url, timeout=4)
        if isinstance(resultado, dict) and resultado.get("success"):
            return endereco(resultado.get("decoded_url", ""))
    except Exception:
        pass
    return ""


def enriquecer(item: dict) -> dict:
    chave = str(item.get("url") or item.get("titulo") or "")
    with _LOCK:
        cached = _CACHE.get(chave)
        validade = 1800 if cached and cached[1].get("imagem_bytes") else 15
        if cached and time.monotonic() - cached[0] < validade:
            dados = dict(item)
            for campo in ("url", "imagem", "imagem_bytes", "resumo", "quando"):
                if cached[1].get(campo):
                    dados[campo] = cached[1][campo]
            dados["fonte"] = dados.get("fonte") or cached[1].get("fonte", "")
            return dados
    dados = dict(item)
    url = _original(dados)
    dados["url"] = url
    dados["fonte"] = dados.get("fonte") or urlparse(url).hostname or ""
    candidatas: list[str] = []
    # Nunca usar a marca do agregador como se fosse a foto da matéria.
    if url and urlparse(url).hostname != "news.google.com":
        try:
            with urlopen(Request(_ascii(url), headers={"User-Agent": _AGENTE, "Accept": "text/html,*/*;q=0.8"}), timeout=6) as resp:
                if "text/html" in str(resp.headers.get("Content-Type", "")):
                    raw = resp.read(1_000_000)
                    parser = Metadados()
                    parser.feed(raw.decode(resp.headers.get_content_charset() or "utf-8", errors="replace"))
                    meta = parser.valores
                    for chave in ("og:image", "og:image:secure_url", "og:image:url", "twitter:image", "twitter:image:src"):
                        foto = endereco(urljoin(resp.geturl(), meta.get(chave) or ""))
                        if foto and foto not in candidatas:
                            candidatas.append(foto)
                    descricao = meta.get("og:description") or meta.get("description")
                    if descricao:
                        dados["resumo"] = descricao[:600]
                    dados["quando"] = dados.get("quando") or meta.get("article:published_time", "")
        except Exception:
            pass
    # A foto da página primeiro; a que veio com o resultado fica de reserva.
    reserva = endereco(dados.get("imagem", ""))
    if reserva and reserva not in candidatas and urlparse(reserva).hostname != "news.google.com":
        candidatas.append(reserva)
    dados["imagem_bytes"] = b""
    for foto in candidatas[:4]:
        bruto = baixar_imagem(foto)
        if bruto:
            dados["imagem"] = foto
            dados["imagem_bytes"] = bruto
            break
    with _LOCK:
        _CACHE[chave] = (time.monotonic(), dados)
        _CACHE.move_to_end(chave)
        while len(_CACHE) > 30:
            _CACHE.popitem(last=False)
    return dados


def de_texto(texto: str, tema: str = "Geral") -> list[dict]:
    """Fallback para ferramentas antigas: conserva os links realmente retornados."""
    itens = []
    atual = None
    for linha in texto.splitlines():
        match = re.match(r"\s*\d+[.)]\s+(.+)", linha)
        if match:
            if atual and atual.get("url"):
                itens.append(atual)
            atual = {"titulo": match.group(1), "tema": tema, "resumo": "", "url": ""}
        elif atual:
            link = re.search(r"https?://[^\s<>\])]+", linha)
            if link:
                atual["url"] = link.group(0)
                atual["fonte"] = urlparse(atual["url"]).hostname
            elif linha.strip():
                atual["resumo"] = (atual["resumo"] + " " + linha.strip()).strip()[:600]
    if atual and atual.get("url"):
        itens.append(atual)
    return itens[:8]
