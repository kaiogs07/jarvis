"""janela_ativa no Linux (X11): a janela em que o usuário estava trabalhando, e uma foto só dela.

Mesma interface do jarvis/janela_ativa.py (iniciar, anotar, ultima, fotografar). No Wayland não há como saber qual é a
janela dos outros: tudo volta vazio, e quem pergunta segue sem essa ajuda.
"""

from __future__ import annotations

import io
import os
import threading
import time

from jarvis import janelas_linux as jl

_LARGURA_MAX = 1920

_ultima: dict = {}
_trava = threading.Lock()
_thread: threading.Thread | None = None


def anotar() -> None:
    janela = jl.da_frente()
    if not janela or janela["pid"] == os.getpid() or not janela["titulo"].strip():
        return
    with _trava:
        _ultima.clear()
        _ultima.update(hwnd=janela["hwnd"], pid=janela["pid"], processo=janela["app"], titulo=janela["titulo"],
                       quando=time.time())


def _vigiar() -> None:
    while True:
        anotar()
        time.sleep(0.5)


def iniciar() -> None:
    global _thread
    if _thread and _thread.is_alive() or not jl.disponivel():
        return
    _thread = threading.Thread(target=_vigiar, daemon=True, name="janela-ativa")
    _thread.start()


def ultima() -> dict:
    """{hwnd, pid, processo, titulo, quando} da última janela de trabalho, ou {} se ainda não houve."""
    with _trava:
        dados = dict(_ultima)
    agora = jl.janela(dados["hwnd"]) if dados else None
    if not agora or agora["pid"] != dados["pid"] or agora["estado"] == "minimizada":
        return {}
    dados["titulo"] = agora["titulo"] or dados["titulo"]
    return dados


def fotografar(qualidade: int = 85) -> tuple[bytes, str, str] | None:
    """(jpeg, mime, rótulo) da janela de trabalho. None quando não há janela anotada ou a foto falhou."""
    janela = ultima()
    foto = jl.imagem(janela["hwnd"]) if janela else None
    if foto is None or max(foto.convert("L").getextrema()) < 8:      # toda preta: o programa não desenha para o X11
        return None
    if foto.width > _LARGURA_MAX:
        foto = foto.resize((_LARGURA_MAX, int(foto.height * _LARGURA_MAX / foto.width)))
    saida = io.BytesIO()
    foto.save(saida, format="JPEG", quality=qualidade)
    rotulo = f"WINDOW THE USER WAS WORKING IN: {janela['processo'] or 'programa'} — {janela['titulo'][:160]}"
    return saida.getvalue(), "image/jpeg", rotulo
