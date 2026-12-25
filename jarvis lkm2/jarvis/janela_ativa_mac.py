"""janela_ativa no Mac: a janela em que o usuário estava trabalhando, e uma foto só dela.

Mesma interface do jarvis/janela_ativa.py (iniciar, ultima, fotografar), com o
que o macOS oferece:

- O app da frente vem do NSWorkspace; a janela dele, da lista do Quartz
  (CGWindowListCopyWindowInfo), que já vem da frente para trás.
- A foto sai por CGWindowListCreateImage só daquela janela, que funciona mesmo
  com outra por cima (como o PrintWindow).

Títulos de janela e fotos precisam da permissão Gravação de Tela (Ajustes do
Sistema › Privacidade e Segurança). Sem ela o macOS entrega a lista sem títulos
e nenhuma imagem: o título vira o nome do app e a foto devolve None.

"hwnd" aqui é o número da janela no Quartz (kCGWindowNumber), para os dados
terem as mesmas chaves do Windows.
"""

from __future__ import annotations

import io
import os
import threading
import time

_LARGURA_MAX = 1920
# Donos de janelas de camada 0 que não são trabalho do usuário.
_IGNORAR_DONOS = {"Window Server", "Dock", "SystemUIServer", "Control Center", "Notification Center",
                  "Central de Controle", "Central de Notificações", "universalAccessAuthWarn",
                  "loginwindow", "screencaptureui", "WindowManager"}
_MENOR = 60   # janelas menores que isso (px) são ícones, balões e afins

_ultima: dict = {}
_trava = threading.Lock()
_thread: threading.Thread | None = None


def _quartz():
    import Quartz
    return Quartz


def pode_gravar_tela() -> bool:
    """Gravação de Tela liberada para este app (sem abrir o pedido)."""
    try:
        return bool(_quartz().CGPreflightScreenCaptureAccess())
    except Exception:
        return False


def pedir_gravacao_de_tela() -> bool:
    """Abre o pedido do macOS (uma vez por app) e devolve se já está liberada."""
    try:
        return bool(_quartz().CGRequestScreenCaptureAccess())
    except Exception:
        return False


def _app_da_frente() -> tuple[int, str]:
    try:
        from AppKit import NSWorkspace
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None:
            return 0, ""
        return int(app.processIdentifier()), str(app.localizedName() or "")
    except Exception:
        return 0, ""


def janelas(pid: int | None = None) -> list[dict]:
    """Janelas normais à vista, da frente para trás: {hwnd, pid, processo, titulo, x, y, largura, altura}.
    Coordenadas em pontos, origem no canto de cima à esquerda da tela principal."""
    Q = _quartz()
    opcoes = Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements
    saida = []
    for w in Q.CGWindowListCopyWindowInfo(opcoes, Q.kCGNullWindowID) or []:
        if int(w.get("kCGWindowLayer", 1)) != 0:
            continue
        dono = str(w.get("kCGWindowOwnerName") or "")
        dono_pid = int(w.get("kCGWindowOwnerPID") or 0)
        if pid is not None and dono_pid != pid:
            continue
        if dono in _IGNORAR_DONOS or float(w.get("kCGWindowAlpha", 1)) <= 0:
            continue
        b = w.get("kCGWindowBounds") or {}
        largura, altura = int(b.get("Width", 0)), int(b.get("Height", 0))
        if largura < _MENOR or altura < _MENOR:
            continue
        saida.append({"hwnd": int(w["kCGWindowNumber"]), "pid": dono_pid, "processo": dono,
                      "titulo": str(w.get("kCGWindowName") or ""),
                      "x": int(b.get("X", 0)), "y": int(b.get("Y", 0)), "largura": largura, "altura": altura})
    return saida


def _info(hwnd: int) -> dict | None:
    """A janela, se ainda está à vista (fechada, minimizada ou em outro Espaço: None)."""
    Q = _quartz()
    lista = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionIncludingWindow, int(hwnd)) or []
    for w in lista:
        if int(w.get("kCGWindowNumber", 0)) == int(hwnd) and w.get("kCGWindowIsOnscreen"):
            return w
    return None


def _da_frente() -> dict | None:
    pid, nome = _app_da_frente()
    if not pid or pid == os.getpid():
        return None
    candidatas = janelas(pid)
    if not candidatas:
        return None
    janela = candidatas[0]
    janela["processo"] = nome or janela["processo"]
    return janela


def _vigiar() -> None:
    while True:
        try:
            janela = _da_frente()
            if janela:
                with _trava:
                    if _ultima.get("hwnd") != janela["hwnd"] or _ultima.get("pid") != janela["pid"]:
                        _ultima.clear()
                        _ultima.update(hwnd=janela["hwnd"], pid=janela["pid"], processo=janela["processo"])
                    _ultima.update(titulo=janela["titulo"] or janela["processo"], quando=time.time())
        except Exception:
            pass
        time.sleep(0.5)


def iniciar() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    if not pode_gravar_tela():
        pedir_gravacao_de_tela()   # o macOS mostra o pedido uma vez; depois é em Ajustes
    _thread = threading.Thread(target=_vigiar, daemon=True, name="janela-ativa")
    _thread.start()


def ultima() -> dict:
    """{hwnd, pid, processo, titulo, quando} da última janela de trabalho, ou {} se ainda não houve."""
    with _trava:
        dados = dict(_ultima)
    if not dados:
        return {}
    info = _info(dados["hwnd"])
    if info is None:
        return {}
    dados["titulo"] = str(info.get("kCGWindowName") or "") or dados.get("titulo", "") or dados.get("processo", "")
    return dados


def _imagem(hwnd: int):
    """A janela inteira como imagem PIL (pixels da tela, Retina inclusive), mesmo coberta."""
    from PIL import Image
    Q = _quartz()
    img = Q.CGWindowListCreateImage(Q.CGRectNull, Q.kCGWindowListOptionIncludingWindow, int(hwnd),
                                    Q.kCGWindowImageBoundsIgnoreFraming | Q.kCGWindowImageBestResolution)
    if img is None:
        return None
    largura, altura = Q.CGImageGetWidth(img), Q.CGImageGetHeight(img)
    if largura <= 1 or altura <= 1:
        return None
    por_linha = Q.CGImageGetBytesPerRow(img)
    dados = Q.CGDataProviderCopyData(Q.CGImageGetDataProvider(img))
    return Image.frombuffer("RGBA", (largura, altura), bytes(dados), "raw", "BGRA", por_linha, 1).convert("RGB")


def fotografar(qualidade: int = 85) -> tuple[bytes, str, str] | None:
    """(jpeg, mime, rótulo) da janela de trabalho. None sem janela anotada ou sem Gravação de Tela."""
    janela = ultima()
    if not janela:
        return None
    try:
        imagem = _imagem(janela["hwnd"])
    except Exception:
        imagem = None
    # Toda preta: sem permissão o macOS pode devolver a moldura vazia.
    if imagem is not None and max(imagem.convert("L").getextrema()) < 8:
        imagem = None
    if imagem is None:
        return None
    if imagem.width > _LARGURA_MAX:
        imagem = imagem.resize((_LARGURA_MAX, int(imagem.height * _LARGURA_MAX / imagem.width)))
    buf = io.BytesIO()
    imagem.save(buf, format="JPEG", quality=qualidade)
    rotulo = f"WINDOW THE USER WAS WORKING IN: {janela.get('processo') or 'programa'} — {janela.get('titulo', '')[:160]}"
    return buf.getvalue(), "image/jpeg", rotulo
