"""Transforma uma pergunta em cartão: capa, texto e, se houver, uma série."""

from __future__ import annotations

import re

from jarvis.radar.noticias import buscar, por_tema

_GATILHOS = (
    "notícia", "noticia", "notícias", "noticias", "manchete", "manchetes",
    "jornal", "últimas", "ultimas", "saiu sobre", "o que houve",
)

_RUIDO = (
    "me", "mim", "pra", "para", "quais", "qual", "quero", "ver",
    "mostra", "mostre", "procura", "procure", "pesquisa", "pesquise",
    "busca", "busque", "traz", "traga", "fala", "diz", "sao", "são",
    "sobre", "a", "o", "as", "os", "de", "do", "da", "dos", "das",
    "em", "no", "na", "e", "hoje", "agora",
)


def tem_noticia(texto: str) -> bool:
    """A frase pede notícia? É o que decide se o cartão com capa vale a busca."""
    baixo = (texto or "").lower()
    return any(g in baixo for g in _GATILHOS)


def sintetizar(pergunta: str) -> dict:
    pergunta = (pergunta or "").strip()
    numeros = [float(n.replace(",", ".")) for n in re.findall(r"-?\d+(?:[.,]\d+)?", pergunta)]
    baixo = pergunta.lower()

    if any(g in baixo for g in _GATILHOS):
        achados = buscar(_assunto(pergunta) or "notícias de hoje")
        if achados:
            principal = achados[0]
            outras = [f"· {n['titulo']}" for n in achados[1:3]]
            return {
                "titulo": principal.get("tema") or "Notícias",
                "texto": "\n".join([principal.get("titulo") or "", *outras]).strip(),
                "serie": numeros[:12],
                "imagem": principal.get("imagem") or "",
                "fonte": principal.get("fonte") or "",
                "url": principal.get("url") or "",
            }

    noticias = por_tema(limite=1)
    linhas = [pergunta or "Sem pergunta."]
    if noticias:
        linhas.append("No radar: " + "; ".join(f"{n['tema']}: {n['titulo']}" for n in noticias[:4]))
    else:
        linhas.append("Nenhum feed respondeu agora.")
    return {
        "titulo": "Síntese",
        "texto": "\n".join(linhas),
        "serie": numeros[:12],
        "imagem": "",
        "fonte": "",
        "url": "",
    }


def _assunto(pergunta: str) -> str:
    """Tira o pedido e deixa o assunto, que é o que a busca precisa."""
    palavras = re.findall(r"[\wÀ-ÿ]+", pergunta.lower())
    sobra = [p for p in palavras if p not in _RUIDO and p not in _GATILHOS]
    return " ".join(sobra[:6])
