"""Trilha local, com as músicas da pessoa.

O que estiver em Música/Jarvis toca baixinho enquanto ele trabalha; a faixa que se chamar "briefing" é a do bom dia.
"""

from pathlib import Path

PASTAS_MUSICA = [Path.home() / "Music"]
_DELE = PASTAS_MUSICA[0] / "Jarvis"
_EXTENSOES = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".aac", ".wma"}


def _na_pasta(pasta: Path) -> list[Path]:
    try:
        return sorted(p for p in pasta.iterdir() if p.suffix.lower() in _EXTENSOES and p.name[0] != ".")
    except OSError:
        return []


def do_briefing() -> Path | None:
    return next((p for p in _na_pasta(_DELE) if p.stem.lower() == "briefing"), None)


def do_pensar() -> list[Path]:
    return [p for p in _na_pasta(_DELE) if p.stem.lower() != "briefing"]


def faixas() -> list[Path]:
    vistas, saida = set(), []
    candidatas = _na_pasta(_DELE)
    for pasta in PASTAS_MUSICA:
        if pasta.is_dir():
            candidatas += sorted(p for p in pasta.rglob("*") if p.suffix.lower() in _EXTENSOES and p.name[0] != ".")[:500]
    for p in candidatas:
        if p.is_file() and str(p).lower() not in vistas:
            vistas.add(str(p).lower())
            saida.append(p)
    return saida


def nome(faixa: Path) -> str:
    """'nightcrawler-instrumental-slowed.m4a' -> 'nightcrawler instrumental slowed'."""
    return " ".join(faixa.stem.replace("_", " ").replace("-", " ").split())


def _simples(texto: str) -> str:
    import unicodedata
    texto = unicodedata.normalize("NFKD", str(texto or "").lower())
    return " ".join("".join(c if c.isalnum() else " " for c in texto if not unicodedata.combining(c)).split())


def achar(pedido: str) -> Path | None:
    """A faixa cujo nome tem todas as palavras do pedido; senão, a que tem mais delas."""
    palavras = [p for p in _simples(pedido).split() if p not in {"a", "o", "de", "da", "do", "the", "musica"}]
    if not palavras:
        return None
    pontos = []
    for f in faixas():
        alvo = _simples(nome(f))
        acertos = sum(1 for p in palavras if p in alvo)
        if acertos:
            pontos.append((acertos, -len(alvo), f))
    if not pontos:
        return None
    pontos.sort(reverse=True)
    return pontos[0][2]
