"""A janela em que o usuário estava trabalhando, e uma foto nítida só dela.

Quando ele fala com o Jarvis, a janela da frente pode ser a do próprio Jarvis
(clicou nela, ou ela abriu maximizada). Por isso uma thread anota, a cada meio
segundo, a última janela da frente que não é do Jarvis nem da barra de tarefas.
A foto sai por PrintWindow, que funciona mesmo com outra janela por cima, e é
cortada na borda visível. Uma janela inteira em resolução cheia deixa o texto
legível; a foto do monitor inteiro, reduzida, não deixa.
"""

from __future__ import annotations

import ctypes
import io
import os
import sys
import threading
import time
from ctypes import wintypes

_IGNORAR_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW", "NotifyIconOverflowWindow",
                    "TopLevelWindowForOverflowXamlIsland", "XamlExplorerHostIslandWindow", "Windows.UI.Core.CoreWindow",
                    "ForegroundStaging"}
_LARGURA_MAX = 1920

_ultima: dict = {}
_trava = threading.Lock()
_thread: threading.Thread | None = None

if os.name == "nt":
    _u = ctypes.windll.user32
    _g = ctypes.windll.gdi32
    _u.GetForegroundWindow.restype = wintypes.HWND
    _u.GetWindowDC.restype = wintypes.HDC
    _g.CreateCompatibleDC.restype = wintypes.HDC
    _g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    _g.SelectObject.restype = wintypes.HGDIOBJ


def _texto(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(512)
    _u.GetWindowTextW(wintypes.HWND(hwnd), buf, 512)
    return buf.value


def _classe(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    _u.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
    return buf.value


def _pid(hwnd) -> int:
    pid = wintypes.DWORD()
    _u.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return int(pid.value)


def _processo(pid: int) -> str:
    try:
        import psutil
        return psutil.Process(pid).name()
    except Exception:
        return ""


def _serve(hwnd) -> bool:
    if not hwnd or not _u.IsWindowVisible(wintypes.HWND(hwnd)) or _u.IsIconic(wintypes.HWND(hwnd)):
        return False
    if _pid(hwnd) == os.getpid() or _classe(hwnd) in _IGNORAR_CLASSES:
        return False
    return bool(_texto(hwnd).strip())


def anotar() -> None:
    """Anota já a janela da frente. Quem vai mexer nela chama: em meio segundo ela pode nem estar mais lá."""
    if os.name != "nt":
        return
    try:
        hwnd = _u.GetForegroundWindow()
        if _serve(hwnd):
            pid = _pid(hwnd)
            with _trava:
                if _ultima.get("hwnd") != hwnd or _ultima.get("pid") != pid:
                    _ultima.update(hwnd=hwnd, pid=pid, processo=_processo(pid))
                _ultima.update(titulo=_texto(hwnd), quando=time.time())
    except Exception:
        pass


def _vigiar() -> None:
    while True:
        anotar()
        time.sleep(0.5)


def iniciar() -> None:
    global _thread
    if os.name != "nt" or (_thread and _thread.is_alive()):
        return
    _thread = threading.Thread(target=_vigiar, daemon=True, name="janela-ativa")
    _thread.start()


def ultima() -> dict:
    """{hwnd, pid, processo, titulo, quando} da última janela de trabalho, ou {} se ainda não houve."""
    with _trava:
        dados = dict(_ultima)
    if dados and not _serve(dados.get("hwnd")):
        return {}
    if dados:
        dados["titulo"] = _texto(dados["hwnd"]) or dados.get("titulo", "")
    return dados


def _limites(hwnd) -> tuple[int, int, int, int]:
    """A borda visível (sem a sombra invisível que o Windows 10 e 11 põem em volta)."""
    r = wintypes.RECT()
    try:
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0:
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    _u.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _printwindow(hwnd):
    """A janela inteira como imagem PIL, mesmo coberta. None se o Windows não entregou."""
    from PIL import Image

    r = wintypes.RECT()
    _u.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    largura, altura = r.right - r.left, r.bottom - r.top
    if largura <= 0 or altura <= 0:
        return None, r
    dc = _u.GetWindowDC(wintypes.HWND(hwnd))
    mem = _g.CreateCompatibleDC(wintypes.HDC(dc))
    bmp = _g.CreateCompatibleBitmap(wintypes.HDC(dc), largura, altura)
    antigo = _g.SelectObject(wintypes.HDC(mem), wintypes.HGDIOBJ(bmp))
    try:
        # 2 = PW_RENDERFULLCONTENT: navegadores e apps com aceleração de vídeo saem pretos sem ele.
        if not _u.PrintWindow(wintypes.HWND(hwnd), wintypes.HDC(mem), 2):
            return None, r

        class _BMI(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("a", wintypes.LONG), ("b", wintypes.LONG),
                        ("c", wintypes.DWORD), ("d", wintypes.DWORD)]

        bmi = _BMI(ctypes.sizeof(_BMI), largura, -altura, 1, 32, 0, 0, 0, 0, 0, 0)
        dados = ctypes.create_string_buffer(largura * altura * 4)
        _g.GetDIBits(wintypes.HDC(mem), wintypes.HBITMAP(bmp), 0, altura, dados, ctypes.byref(bmi), 0)
        return Image.frombuffer("RGBA", (largura, altura), dados, "raw", "BGRA", 0, 1).convert("RGB"), r
    finally:
        _g.SelectObject(wintypes.HDC(mem), antigo)
        _g.DeleteObject(wintypes.HGDIOBJ(bmp))
        _g.DeleteDC(wintypes.HDC(mem))
        _u.ReleaseDC(wintypes.HWND(hwnd), wintypes.HDC(dc))


def fotografar(qualidade: int = 85) -> tuple[bytes, str, str] | None:
    """(jpeg, mime, rótulo) da janela de trabalho. None quando não há janela anotada ou a foto falhou."""
    if os.name != "nt":
        return None
    janela = ultima()
    if not janela:
        return None
    hwnd = janela["hwnd"]
    imagem, r = _printwindow(hwnd)
    esquerda, topo, direita, baixo = _limites(hwnd)
    if imagem is not None:
        caixa = (max(0, esquerda - r.left), max(0, topo - r.top),
                 min(imagem.width, direita - r.left), min(imagem.height, baixo - r.top))
        if caixa[2] > caixa[0] and caixa[3] > caixa[1]:
            imagem = imagem.crop(caixa)
        # Foto toda preta: o programa não desenha para o PrintWindow. Cai para a tela, se a janela estiver à vista.
        if max(imagem.convert("L").getextrema()) < 8:
            imagem = None
    if imagem is None:
        try:
            import mss
            from PIL import Image
            with mss.mss() as sct:
                tiro = sct.grab({"left": esquerda, "top": topo, "width": direita - esquerda, "height": baixo - topo})
            imagem = Image.frombytes("RGB", tiro.size, tiro.rgb)
        except Exception:
            return None
    if imagem.width > _LARGURA_MAX:
        imagem = imagem.resize((_LARGURA_MAX, int(imagem.height * _LARGURA_MAX / imagem.width)))
    buf = io.BytesIO()
    imagem.save(buf, format="JPEG", quality=qualidade)
    rotulo = f"WINDOW THE USER WAS WORKING IN: {janela.get('processo') or 'programa'} — {janela.get('titulo', '')[:160]}"
    return buf.getvalue(), "image/jpeg", rotulo


# No Mac, a mesma interface com Quartz e NSWorkspace (jarvis/janela_ativa_mac.py).
if sys.platform == "darwin":
    from jarvis.janela_ativa_mac import fotografar, iniciar, ultima  # noqa: E402,F811
elif os.name != "nt":
    from jarvis.janela_ativa_linux import anotar, fotografar, iniciar, ultima  # noqa: E402,F811
