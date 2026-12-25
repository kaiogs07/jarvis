"""O que os atalhos de teclado do Carbon pedem: constantes e estruturas, na forma que a Apple as declara."""

from __future__ import annotations

import ctypes

_K_EVENT_CLASS_KEYBOARD = int.from_bytes(b"keyb", "big")
_K_EVENT_HOTKEY_PRESSED = 5
_K_EVENT_PARAM_DIRECT_OBJECT = int.from_bytes(b"----", "big")
_TYPE_EVENT_HOTKEY_ID = int.from_bytes(b"hkid", "big")
_EVENT_NOT_HANDLED = -9874
CONTROL, OPTION, SHIFT, COMMAND = 0x1000, 0x0800, 0x0200, 0x0100


class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


_TRATADOR = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
