"""As janelas de programa abertas no Windows: título, programa, lugar e se está minimizada.

No Mac quem responde é jarvis/janelas_mac.py.
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

SW_SHOWNORMAL, SW_SHOWMINIMIZED, SW_SHOWMAXIMIZED = 1, 2, 3
_FORA = {"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd", "windows.ui.core.corewindow",
         "xamlexplorerhostislandwindow", "tasklistthumbnailwnd", "multitaskingviewframe"}


class _Lugar(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                ("rcNormalPosition", wintypes.RECT)]


def _user32():
    u = ctypes.windll.user32
    u.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(_Lugar)]
    u.SetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(_Lugar)]
    u.SetWindowPlacement.restype = wintypes.BOOL
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    u.GetWindow.restype = wintypes.HWND
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.IsWindow.argtypes = [wintypes.HWND]
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                               wintypes.UINT]
    return u


def janelas(minimizadas: bool = True) -> list[dict]:
    """As janelas de programa abertas, da que está na frente para a de trás. Fora as do próprio Jarvis."""
    if os.name != "nt":
        return []
    import psutil
    u = _user32()
    nossos = {os.getpid(), os.getppid()}
    achadas: list[dict] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visitar(hwnd, _l):
        if not u.IsWindowVisible(hwnd) or u.GetWindow(hwnd, 4):      # 4 = GW_OWNER: diálogo de outra janela
            return True
        if u.GetWindowLongW(hwnd, -20) & 0x80:                       # WS_EX_TOOLWINDOW
            return True
        oculta = wintypes.DWORD(0)
        try:
            ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(oculta), ctypes.sizeof(oculta))
        except OSError:
            pass
        if oculta.value:
            return True
        texto = ctypes.create_unicode_buffer(512)
        u.GetWindowTextW(hwnd, texto, 512)
        classe = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(hwnd, classe, 256)
        if not texto.value.strip() or classe.value.lower() in _FORA:
            return True
        pid = wintypes.DWORD(0)
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in nossos:
            return True
        lugar = _Lugar()
        lugar.length = ctypes.sizeof(_Lugar)
        if not u.GetWindowPlacement(hwnd, ctypes.byref(lugar)):
            return True
        estado = {SW_SHOWMAXIMIZED: "maximizada", SW_SHOWMINIMIZED: "minimizada"}.get(lugar.showCmd, "normal")
        if estado == "minimizada" and not minimizadas:
            return True
        exe, args = "", []
        try:
            processo = psutil.Process(pid.value)
            exe = processo.exe()
            args = processo.cmdline()[1:]
        except Exception:
            pass
        r = lugar.rcNormalPosition
        achadas.append({"hwnd": int(hwnd), "titulo": texto.value, "classe": classe.value, "pid": int(pid.value),
                        "exe": exe, "args": args, "estado": estado, "rect": [r.left, r.top, r.right, r.bottom]})
        return True

    u.EnumWindows(visitar, 0)
    return achadas
