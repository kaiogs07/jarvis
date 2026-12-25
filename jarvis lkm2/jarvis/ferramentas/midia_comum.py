"""O que YouTube, tocador, busca e clima dividem: endereço conferido, navegador, prazo, fala e tela."""

from __future__ import annotations

import re
import threading
import webbrowser
from collections.abc import Callable
from concurrent.futures import Future
from urllib.parse import urlsplit

from jarvis import plataforma

_REDE_FORA = re.compile(r"getaddrinfo|nodename nor servname|name or service not known|name resolution"
                        r"|failed to resolve|network is (?:unreachable|down)|no route to host", re.I)


def anotar(onde: str, erro: BaseException) -> None:
    """Só o tipo do erro: a mensagem pode repetir o que a pessoa procurou ou um endereço com o IP dela."""
    print(f"[{onde}] {type(erro).__name__}")


# ---------------------------------------------------------------- endereços

def endereco_web(valor) -> str:
    """O próprio endereço, se for http ou https com nome de máquina e nada escondido nele; senão, vazio."""
    texto = str(valor or "").strip()
    try:
        partes = urlsplit(texto)
        maquina = partes.hostname
    except ValueError:
        return ""
    if partes.scheme not in ("http", "https") or not maquina:
        return ""
    # Barra invertida ou espaço no nome da máquina: cada programa leria um endereço diferente.
    return texto if texto.isprintable() and not re.search(r"[\s\\]", partes.netloc) else ""


def com_esquema(texto: str) -> str:
    """O link dito sem o começo, como "youtu.be/abc", ganha o https://. Outro texto volta igual."""
    return f"https://{texto}" if re.match(r"(?:[\w-]+\.)+[a-z]{2,}/\S*$", texto, re.I) else texto


def abrir_pagina(endereco: str) -> bool:
    """Abre no navegador padrão e diz se algum dos dois jeitos aceitou."""
    if not endereco_web(endereco):
        return False
    for abrir in (plataforma.abrir, webbrowser.open):
        try:
            if abrir(endereco) is not False:
                return True
        except Exception as erro:
            anotar("navegador", erro)
    return False


def sem_internet(erro: BaseException) -> bool:
    """Se foi a rede que faltou. As bibliotecas embrulham o erro do sistema, mas repetem a frase dele."""
    return bool(_REDE_FORA.search(str(erro)))


# ---------------------------------------------------------------- prazo

def em_outra_thread(trabalho: Callable, nome: str) -> Future:
    entrega: Future = Future()

    def rodar() -> None:
        try:
            entrega.set_result(trabalho())
        except BaseException as erro:
            entrega.set_exception(erro)

    threading.Thread(target=rodar, daemon=True, name=nome).start()
    return entrega


def com_prazo(trabalho: Callable, segundos: float, nome: str):
    """O que o trabalho devolver. Passou do prazo, levanta TimeoutError e o que vier depois é descartado."""
    return em_outra_thread(trabalho, nome).result(timeout=segundos)


# ---------------------------------------------------------------- o que a pessoa vê e ouve

def dizer(player, instrucao: str) -> None:
    """Uma fala no meio do trabalho. Sem voz ligada, não faz nada."""
    falar = getattr(player, "request_say", None)
    if callable(falar):
        try:
            falar(instrucao)
        except Exception as erro:
            anotar("fala", erro)


def mostrar(player, titulo: str, texto: str) -> None:
    painel = getattr(player, "show_content", None)
    if callable(painel):
        try:
            painel(titulo, texto)
        except Exception as erro:
            anotar("tela", erro)


def relogio(segundos: float) -> str:
    """Duração ou posição como se lê num tocador: 4:07, ou 1:04:07 a partir de uma hora."""
    minutos, resto = divmod(int(segundos), 60)
    horas, minutos = divmod(minutos, 60)
    return f"{horas}:{minutos:02d}:{resto:02d}" if horas else f"{minutos}:{resto:02d}"
