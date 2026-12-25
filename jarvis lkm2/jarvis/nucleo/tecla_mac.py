"""A combinação de segurar para falar com qualquer programa na frente, no Mac.

O atalho do Carbon (o mesmo do modo reunião, sem pedir permissão de Acessibilidade) avisa também
quando a tecla é solta. Soltar só a ⌃ ou a ⌥ ele não conta, então os modificadores são lidos à parte.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import threading
from collections.abc import Callable

from jarvis.nucleo.carbon_mac import (_EVENT_NOT_HANDLED, _K_EVENT_CLASS_KEYBOARD, _K_EVENT_HOTKEY_PRESSED,
                                      _K_EVENT_PARAM_DIRECT_OBJECT, _TRATADOR, _TYPE_EVENT_HOTKEY_ID, CONTROL,
                                      OPTION, SHIFT, _EventTypeSpec, _HotKeyID)

_SOLTOU = _K_EVENT_HOTKEY_PRESSED + 1
_ASSINATURA = int.from_bytes(b"JVFL", "big")
_PRAZO = 2.0              # segundos para a thread principal atender

# nome: (bit no Carbon, bit no CGEventFlags)
_MODIFICADORES = {"ctrl": (CONTROL, 1 << 18), "alt": (OPTION, 1 << 19), "shift": (SHIFT, 1 << 17)}
_TECLAS = {"space": 0x31, "f8": 0x64, "f9": 0x65, "f10": 0x6D}


def vigiar(combinacao: tuple[str, ...]) -> tuple[Callable[[], bool], Callable[[], None]] | None:
    """(a combinação está apertada?, parar de vigiar). None se o Mac não sabe vigiar essas teclas."""
    from jarvis.aplicativo import na_interface
    modificadores = [t for t in combinacao if t in _MODIFICADORES]
    teclas = [t for t in combinacao if t not in _MODIFICADORES]
    if len(teclas) != 1 or teclas[0] not in _TECLAS:
        return None
    if teclas == ["space"] and not modificadores:
        return None                          # tomaria a barra de espaço de todos os programas
    _modificadores_agora()                   # sem essa leitura não dá para saber que soltaram a ⌃
    atalho = _na_principal(lambda: _Atalho(_TECLAS[teclas[0]], sum(_MODIFICADORES[m][0] for m in modificadores)))
    exigidos = sum(_MODIFICADORES[m][1] for m in modificadores)
    return (lambda: atalho.apertado and _modificadores_agora() & exigidos == exigidos,
            lambda: na_interface(atalho.soltar))


def _modificadores_agora() -> int:
    from Quartz import CGEventSourceFlagsState, kCGEventSourceStateCombinedSessionState
    return int(CGEventSourceFlagsState(kCGEventSourceStateCombinedSessionState))


def _na_principal(criar: Callable[[], _Atalho]) -> _Atalho:
    """Registra na thread principal, que é onde o Carbon entrega o atalho, e espera o resultado."""
    from jarvis.aplicativo import na_interface
    pronto, trava, achado = threading.Event(), threading.Lock(), {}

    def registrar() -> None:
        with trava:
            if "desisti" in achado:
                return
            try:
                if threading.current_thread() is not threading.main_thread():
                    raise RuntimeError("a janela ainda não abriu")
                achado["atalho"] = criar()
            except Exception as exc:
                achado["erro"] = exc
        pronto.set()

    na_interface(registrar)
    if not pronto.wait(_PRAZO):
        with trava:
            if "atalho" not in achado:
                achado["desisti"] = True
    if "atalho" not in achado:
        raise achado.get("erro") or TimeoutError("a janela demorou a responder")
    return achado["atalho"]


class _Atalho:
    def __init__(self, tecla: int, modificadores: int):
        self.apertado = False
        self._registro, self._ouvinte = ctypes.c_void_p(), ctypes.c_void_p()
        self._carbon = carbon = ctypes.CDLL(ctypes.util.find_library("Carbon"))
        carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
        carbon.GetEventKind.argtypes = [ctypes.c_void_p]
        carbon.GetEventKind.restype = ctypes.c_uint32
        carbon.GetEventParameter.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                             ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
        carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, _TRATADOR, ctypes.c_ulong,
                                               ctypes.POINTER(_EventTypeSpec), ctypes.c_void_p, ctypes.c_void_p]
        carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _HotKeyID, ctypes.c_void_p,
                                               ctypes.c_uint32, ctypes.c_void_p]
        carbon.UnregisterEventHotKey.argtypes = carbon.RemoveEventHandler.argtypes = [ctypes.c_void_p]

        self._chamada = _TRATADOR(self._tratar)     # guardada: sem dono, o ctypes solta o ponteiro
        eventos = (_EventTypeSpec * 2)((_K_EVENT_CLASS_KEYBOARD, _K_EVENT_HOTKEY_PRESSED),
                                       (_K_EVENT_CLASS_KEYBOARD, _SOLTOU))
        alvo = carbon.GetApplicationEventTarget()
        erro = (carbon.InstallEventHandler(alvo, self._chamada, 2, eventos, None, ctypes.byref(self._ouvinte))
                or carbon.RegisterEventHotKey(tecla, modificadores, _HotKeyID(_ASSINATURA, 1), alvo, 0,
                                              ctypes.byref(self._registro)))
        if erro:
            self.soltar()
            raise OSError(f"o Mac recusou o atalho ({erro}); outro programa pode estar com ele")

    def _tratar(self, _proximo, evento, _dados) -> int:
        dono = _HotKeyID()
        erro = self._carbon.GetEventParameter(evento, _K_EVENT_PARAM_DIRECT_OBJECT, _TYPE_EVENT_HOTKEY_ID, None,
                                              ctypes.sizeof(dono), None, ctypes.byref(dono))
        if erro or dono.signature != _ASSINATURA:
            return _EVENT_NOT_HANDLED        # é o atalho do modo reunião
        self.apertado = self._carbon.GetEventKind(evento) == _K_EVENT_HOTKEY_PRESSED
        return 0

    def soltar(self) -> None:
        self.apertado = False
        if self._registro:
            self._carbon.UnregisterEventHotKey(self._registro)
        if self._ouvinte:
            self._carbon.RemoveEventHandler(self._ouvinte)
        self._registro, self._ouvinte = ctypes.c_void_p(), ctypes.c_void_p()
