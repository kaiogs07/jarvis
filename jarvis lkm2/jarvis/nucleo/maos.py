"""Teclas, cliques e rodinha, falando direto com o sistema: Quartz no Mac, SendInput no Windows, X11 no Linux.

Só envia. Quem confere janela, permissão e confirmação é `entrada` e quem chama. Importar este módulo já
abre a ligação com o sistema e falha quando ela não existe (um Linux sem tela, por exemplo).

Mouse encostado num canto da tela principal é o freio de emergência: a ação seguinte para com FailSafeException.
"""

from __future__ import annotations

import string
import time

from jarvis import plataforma

FAILSAFE = True
PAUSE = 0.05               # descanso depois de cada comando
_PASSO = 0.015             # entre dois pontos de um movimento do mouse


class FailSafeException(Exception):
    """O mouse está num canto da tela."""


# ── nomes das teclas ─────────────────────────────────────────────────────────────

_IGUAIS = {"enter": ("return",), "esc": ("escape",), "pageup": ("pgup",), "pagedown": ("pgdn",)}


def _com_iguais(tabela: dict) -> dict:
    return tabela | {outro: tabela[nome] for nome, outros in _IGUAIS.items() for outro in outros if nome in tabela}


# Códigos do teclado ANSI (Events.h da Apple). A letra é a mesma tecla em qualquer teclado latino comum.
_MAC = _com_iguais({
    **dict(zip("asdfhgzxcv", range(10))), "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17,
    "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29,
    "]": 30, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42,
    ",": 43, "/": 44, "n": 45, "m": 46, ".": 47, "`": 50, " ": 49,
    "enter": 36, "tab": 48, "space": 49, "backspace": 51, "esc": 53, "delete": 117, "del": 117, "help": 114,
    "home": 115, "end": 119, "pageup": 116, "pagedown": 121, "left": 123, "right": 124, "down": 125, "up": 126,
    "command": 55, "shift": 56, "shiftleft": 56, "shiftright": 60, "capslock": 57, "option": 58, "optionleft": 58,
    "optionright": 61, "alt": 58, "altleft": 58, "altright": 61, "ctrl": 59, "ctrlleft": 59, "ctrlright": 62, "fn": 63,
    "volumeup": 72, "volumedown": 73, "volumemute": 74,
    **dict(zip((f"f{n}" for n in range(1, 21)),
               (122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111, 105, 107, 113, 106, 64, 79, 80, 90))),
})
_MAC_COM_SHIFT = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./"))

# Códigos virtuais do Windows (WinUser.h).
_WINDOWS = _com_iguais({
    "backspace": 0x08, "tab": 0x09, "clear": 0x0C, "enter": 0x0D, "shift": 0x10, "ctrl": 0x11, "alt": 0x12,
    "pause": 0x13, "capslock": 0x14, "esc": 0x1B, "space": 0x20, "pageup": 0x21, "pagedown": 0x22, "end": 0x23,
    "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "printscreen": 0x2C, "prtsc": 0x2C,
    "insert": 0x2D, "delete": 0x2E, "del": 0x2E, "win": 0x5B, "winleft": 0x5B, "super": 0x5B, "winright": 0x5C,
    "apps": 0x5D, **{f"num{n}": 0x60 + n for n in range(10)}, "multiply": 0x6A, "add": 0x6B, "subtract": 0x6D,
    "decimal": 0x6E, "divide": 0x6F, **{f"f{n}": 0x6F + n for n in range(1, 25)}, "numlock": 0x90, "scrolllock": 0x91,
    "shiftleft": 0xA0, "shiftright": 0xA1, "ctrlleft": 0xA2, "ctrlright": 0xA3, "altleft": 0xA4, "altright": 0xA5,
    "browserback": 0xA6, "browserforward": 0xA7, "browserrefresh": 0xA8, "volumemute": 0xAD, "volumedown": 0xAE,
    "volumeup": 0xAF, "nexttrack": 0xB0, "prevtrack": 0xB1, "stop": 0xB2, "playpause": 0xB3,
})
# Sem esta marca o Windows as confunde com as do teclado numérico.
_WINDOWS_ESTENDIDAS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D, 0x6F, 0x90,
                       0xA3, 0xA5, *range(0xA6, 0xB4)}

# Nomes do X11 (keysymdef.h).
_LINUX = _com_iguais({
    "backspace": 0xFF08, "tab": 0xFF09, "enter": 0xFF0D, "pause": 0xFF13, "scrolllock": 0xFF14, "esc": 0xFF1B,
    "home": 0xFF50, "left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54, "pageup": 0xFF55,
    "pagedown": 0xFF56, "end": 0xFF57, "printscreen": 0xFF61, "prtsc": 0xFF61, "insert": 0xFF63, "apps": 0xFF67,
    "numlock": 0xFF7F, "delete": 0xFFFF, "del": 0xFFFF, "space": 0x20,
    "multiply": 0xFFAA, "add": 0xFFAB, "subtract": 0xFFAD, "decimal": 0xFFAE, "divide": 0xFFAF,
    **{f"num{n}": 0xFFB0 + n for n in range(10)}, **{f"f{n}": 0xFFBD + n for n in range(1, 25)},
    "shift": 0xFFE1, "shiftleft": 0xFFE1, "shiftright": 0xFFE2, "ctrl": 0xFFE3, "ctrlleft": 0xFFE3,
    "ctrlright": 0xFFE4, "capslock": 0xFFE5, "alt": 0xFFE9, "altleft": 0xFFE9, "altright": 0xFFEA,
    "win": 0xFFEB, "winleft": 0xFFEB, "winright": 0xFFEC,
})

_VISIVEIS = set(string.printable.strip())
NOMES = {"mac": set(_MAC) | set(_MAC_COM_SHIFT) | set(string.ascii_uppercase), "windows": set(_WINDOWS) | _VISIVEIS,
         "linux": set(_LINUX) | _VISIVEIS}


# ── cada sistema ─────────────────────────────────────────────────────────────────

class _Mac:
    def __init__(self):
        import Quartz
        self.q = q = Quartz
        self._marcas = {55: q.kCGEventFlagMaskCommand, 56: q.kCGEventFlagMaskShift, 60: q.kCGEventFlagMaskShift,
                        58: q.kCGEventFlagMaskAlternate, 61: q.kCGEventFlagMaskAlternate,
                        59: q.kCGEventFlagMaskControl, 62: q.kCGEventFlagMaskControl, 63: q.kCGEventFlagMaskSecondaryFn}
        self._seguras: set[int] = set()

    def _codigo(self, tecla: str) -> tuple[int, bool]:
        if tecla in _MAC_COM_SHIFT:
            return _MAC[_MAC_COM_SHIFT[tecla]], True
        return _MAC[tecla if tecla in _MAC else tecla.lower()], len(tecla) == 1 and tecla.isupper()

    def _mandar(self, codigo: int, desce: bool, extra: int = 0, letra: str = "") -> None:
        q = self.q
        evento = q.CGEventCreateKeyboardEvent(None, codigo, desce)
        if evento is None:
            raise OSError("o Mac não criou o evento de teclado")
        if codigo in self._marcas:
            (self._seguras.add if desce else self._seguras.discard)(codigo)
        # As marcas vão em cada evento. Sem elas, a letra colada no Command pode chegar sozinha.
        marcas = q.CGEventGetFlags(evento) | extra
        for segura in self._seguras:
            marcas |= self._marcas[segura]
        q.CGEventSetFlags(evento, marcas)
        if letra:
            q.CGEventKeyboardSetUnicodeString(evento, len(letra.encode("utf-16-le")) // 2, letra)
        q.CGEventPost(q.kCGHIDEventTap, evento)

    def tecla(self, nome: str, desce: bool) -> None:
        codigo, com_shift = self._codigo(nome)
        self._mandar(codigo, desce, self.q.kCGEventFlagMaskShift if com_shift else 0)

    def letra(self, letra: str) -> None:
        if letra in "\r\n\t":
            letra, codigo = "", _MAC["tab" if letra == "\t" else "enter"]
        else:
            simples = letra in _MAC or letra in _MAC_COM_SHIFT or letra in string.ascii_uppercase
            codigo = self._codigo(letra)[0] if simples else 0
        for desce in (True, False):
            self._mandar(codigo, desce, letra=letra)

    def tela(self) -> tuple[int, int]:
        tamanho = self.q.CGDisplayBounds(self.q.CGMainDisplayID()).size
        return int(tamanho.width), int(tamanho.height)

    def lugar(self) -> tuple[int, int]:
        ponto = self.q.CGEventGetLocation(self.q.CGEventCreate(None))
        return int(ponto.x), int(ponto.y)

    def _mouse(self, tipo: int, x: int, y: int, botao: int = 0, vez: int = 0) -> None:
        evento = self.q.CGEventCreateMouseEvent(None, tipo, (x, y), botao)
        self.q.CGEventSetIntegerValueField(evento, self.q.kCGMouseEventClickState, vez)
        self.q.CGEventPost(self.q.kCGHIDEventTap, evento)

    def mover(self, x: int, y: int, arrastando: bool = False) -> None:
        self._mouse(self.q.kCGEventLeftMouseDragged if arrastando else self.q.kCGEventMouseMoved, x, y,
                    vez=int(arrastando))

    def botao(self, qual: str, desce: bool, vez: int = 1, onde: tuple = ()) -> None:
        q, direito = self.q, qual == "right"
        tipo = ((q.kCGEventRightMouseDown if desce else q.kCGEventRightMouseUp) if direito
                else (q.kCGEventLeftMouseDown if desce else q.kCGEventLeftMouseUp))
        self._mouse(tipo, *(onde or self.lugar()), q.kCGMouseButtonRight if direito else q.kCGMouseButtonLeft, vez)

    def rolar(self, quanto: int, de_lado: bool) -> None:
        # Em linhas. No eixo lateral do Mac, positivo é para a esquerda.
        while quanto:
            parte = max(-10, min(10, quanto))
            quanto -= parte
            self.q.CGEventPost(self.q.kCGHIDEventTap, self.q.CGEventCreateScrollWheelEvent(
                None, self.q.kCGScrollEventUnitLine, 2, 0 if de_lado else parte, -parte if de_lado else 0))


class _Windows:
    _SOLTA, _ESTENDIDA, _UNICODE = 0x0002, 0x0001, 0x0004
    _BOTOES = {("left", True): 0x0002, ("left", False): 0x0004, ("right", True): 0x0008, ("right", False): 0x0010}
    _RODA, _RODA_DE_LADO = 0x0800, 0x1000

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        # Tamanhos fixos: é o tamanho destas estruturas que o Windows confere.
        u16, u32, i32, ponteiro = ctypes.c_uint16, ctypes.c_uint32, ctypes.c_int32, ctypes.c_size_t

        class Tecla(ctypes.Structure):
            _fields_ = [("vk", u16), ("scan", u16), ("marcas", u32), ("hora", u32), ("extra", ponteiro)]

        class Mouse(ctypes.Structure):
            _fields_ = [("x", i32), ("y", i32), ("dado", u32), ("marcas", u32), ("hora", u32), ("extra", ponteiro)]

        class Qual(ctypes.Union):
            _fields_ = [("mouse", Mouse), ("tecla", Tecla)]

        class Entrada(ctypes.Structure):
            _fields_ = [("tipo", u32), ("qual", Qual)]

        self.c, self.w, self._Tecla, self._Mouse, self._Entrada = ctypes, w, Tecla, Mouse, Entrada
        # Uma ligação só daqui: em ctypes.windll as assinaturas valem para o app inteiro.
        self.u = u = ctypes.WinDLL("user32", use_last_error=True)
        u.SendInput.argtypes, u.SendInput.restype = (w.UINT, ctypes.POINTER(Entrada), ctypes.c_int), w.UINT
        u.VkKeyScanW.argtypes, u.VkKeyScanW.restype = (w.WCHAR,), ctypes.c_short
        u.MapVirtualKeyW.argtypes, u.MapVirtualKeyW.restype = (w.UINT, w.UINT), w.UINT
        u.GetCursorPos.argtypes, u.SetCursorPos.argtypes = (ctypes.POINTER(w.POINT),), (ctypes.c_int, ctypes.c_int)

    def _mandar(self, tipo: int, **qual) -> None:
        entrada = self._Entrada(tipo=tipo)
        for nome, valor in qual.items():
            setattr(entrada.qual, nome, valor)
        if not self.u.SendInput(1, self.c.byref(entrada), self.c.sizeof(entrada)):
            raise OSError(f"o Windows recusou o comando ({self.c.get_last_error()})")

    def _vk(self, vk: int, desce: bool) -> None:
        marcas = (0 if desce else self._SOLTA) | (self._ESTENDIDA if vk in _WINDOWS_ESTENDIDAS else 0)
        self._mandar(1, tecla=self._Tecla(vk, self.u.MapVirtualKeyW(vk, 0), marcas, 0, 0))

    def _da_letra(self, letra: str) -> tuple[int, int] | None:
        """A tecla e o que segurar com ela (1 shift, 2 ctrl, 4 alt) no teclado em uso, ou None se não há."""
        achado = self.u.VkKeyScanW(letra) if ord(letra) < 0x10000 else -1
        return None if achado == -1 else (achado & 0xFF, achado >> 8 & 7)

    def tecla(self, nome: str, desce: bool) -> None:
        if nome in _WINDOWS:
            self._vk(_WINDOWS[nome], desce)
            return
        achada = self._da_letra(nome)
        if achada is None:
            raise OSError("este teclado não tem essa tecla")
        juntas = [vk for marca, vk in ((1, 0x10), (2, 0x11), (4, 0x12)) if achada[1] & marca]
        for vk in ([*juntas, achada[0]] if desce else [achada[0], *reversed(juntas)]):
            self._vk(vk, desce)

    def letra(self, letra: str) -> None:
        if letra in "\r\n\t" or (letra.isascii() and self._da_letra(letra) and self._da_letra(letra)[1] < 2):
            nome = {"\t": "tab", "\r": "enter", "\n": "enter"}.get(letra, letra)
            self.tecla(nome, True)
            self.tecla(nome, False)
            return
        dados = letra.encode("utf-16-le")
        for desce in (True, False):
            for i in range(0, len(dados), 2):
                self._mandar(1, tecla=self._Tecla(0, int.from_bytes(dados[i:i + 2], "little"),
                                                  self._UNICODE | (0 if desce else self._SOLTA), 0, 0))

    def tela(self) -> tuple[int, int]:
        return self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)

    def lugar(self) -> tuple[int, int]:
        ponto = self.w.POINT()
        self.u.GetCursorPos(self.c.byref(ponto))
        return ponto.x, ponto.y

    def mover(self, x: int, y: int, arrastando: bool = False) -> None:
        self.u.SetCursorPos(x, y)

    def botao(self, qual: str, desce: bool, vez: int = 1, onde: tuple = ()) -> None:
        self._mandar(0, mouse=self._Mouse(0, 0, 0, self._BOTOES[qual, desce], 0, 0))

    def rolar(self, quanto: int, de_lado: bool) -> None:
        marca = self._RODA_DE_LADO if de_lado else self._RODA
        self._mandar(0, mouse=self._Mouse(0, 0, quanto & 0xFFFFFFFF, marca, 0, 0))      # 120 por dente


class _Linux:
    def __init__(self):
        from pynput import keyboard, mouse
        from Xlib.display import Display
        self._k, self._m = keyboard, mouse
        self._teclado, self._rato = keyboard.Controller(), mouse.Controller()
        tela = Display().screen()
        self._tela = tela.width_in_pixels, tela.height_in_pixels

    def tecla(self, nome: str, desce: bool) -> None:
        qual = self._k.KeyCode.from_vk(_LINUX[nome]) if nome in _LINUX else self._k.KeyCode.from_char(nome)
        (self._teclado.press if desce else self._teclado.release)(qual)

    def letra(self, letra: str) -> None:
        self._teclado.type("\n" if letra == "\r" else letra)

    def tela(self) -> tuple[int, int]:
        return self._tela

    def lugar(self) -> tuple[int, int]:
        x, y = self._rato.position
        return int(x), int(y)

    def mover(self, x: int, y: int, arrastando: bool = False) -> None:
        self._rato.position = (x, y)

    def botao(self, qual: str, desce: bool, vez: int = 1, onde: tuple = ()) -> None:
        (self._rato.press if desce else self._rato.release)(getattr(self._m.Button, qual))

    def rolar(self, quanto: int, de_lado: bool) -> None:
        self._rato.scroll(quanto if de_lado else 0, 0 if de_lado else quanto)


_sistema = (_Mac if plataforma.MAC else _Windows if plataforma.WINDOWS else _Linux)()
_NOMES_DAQUI = NOMES["mac" if plataforma.MAC else "windows" if plataforma.WINDOWS else "linux"]


# ── freio de emergência ──────────────────────────────────────────────────────────

def _cantos() -> list[tuple[int, int]]:
    largura, altura = _sistema.tela()
    return [(x, y) for x in (0, largura - 1) for y in (0, altura - 1)]


def __getattr__(nome: str):
    if nome == "FAILSAFE_POINTS":          # calculado na hora: o monitor principal pode ter mudado
        return _cantos()
    raise AttributeError(nome)


def failSafeCheck() -> None:
    if FAILSAFE and position() in _cantos():
        raise FailSafeException("mouse no canto da tela")


# ── o que se pode pedir ──────────────────────────────────────────────────────────

def isValidKey(tecla: str) -> bool:
    return tecla in _NOMES_DAQUI


def hotkey(*teclas: str, interval: float = 0.0) -> None:
    """Desce as teclas na ordem e solta ao contrário. O que desceu sempre sobe, mesmo com erro no meio."""
    failSafeCheck()
    descidas = []
    try:
        for tecla in teclas:
            descidas.append(tecla)
            _sistema.tecla(tecla, True)
            time.sleep(interval)
    finally:
        for tecla in reversed(descidas):
            _soltar(tecla)
            time.sleep(interval)
    time.sleep(PAUSE)


def _soltar(tecla: str) -> None:
    try:
        _sistema.tecla(tecla, False)
    except Exception as erro:              # uma que não solta não pode deixar o Ctrl preso
        print(f"[maos] tecla não solta: {type(erro).__name__}")


def press(tecla: str, presses: int = 1) -> None:
    for _ in range(presses):
        hotkey(tecla)


def write(texto: str, interval: float = 0.0) -> None:
    for letra in texto:
        failSafeCheck()
        _sistema.letra(letra)
        time.sleep(interval)
    time.sleep(PAUSE)


def position() -> tuple[int, int]:
    return _sistema.lugar()


def _ir(x: int, y: int, duracao: float, arrastando: bool = False) -> None:
    x0, y0 = position()
    passos = max(1, round(duracao / _PASSO))
    for passo in range(1, passos + 1):
        _sistema.mover(round(x0 + (x - x0) * passo / passos), round(y0 + (y - y0) * passo / passos), arrastando)
        if passos > 1:
            time.sleep(_PASSO)


def moveTo(x: int, y: int, duration: float = 0.0) -> None:
    failSafeCheck()
    _ir(x, y, duration)
    time.sleep(PAUSE)


def dragTo(x: int, y: int, duration: float = 0.0, button: str = "left") -> None:
    failSafeCheck()
    _sistema.botao(button, True)
    time.sleep(PAUSE)
    _ir(x, y, duration, arrastando=True)
    time.sleep(PAUSE)                      # solto junto com o último passo, há programa que ignora o destino
    _sistema.botao(button, False, onde=(x, y))
    time.sleep(PAUSE)


def _clicar(ponto: tuple[int, ...], botao: str, vezes: int = 1) -> None:
    failSafeCheck()
    if ponto:
        _ir(*ponto, 0.0)
        time.sleep(PAUSE)
    for vez in range(1, vezes + 1):
        _sistema.botao(botao, True, vez, ponto)
        _sistema.botao(botao, False, vez, ponto)
    time.sleep(PAUSE)


def click(*ponto: int) -> None:
    _clicar(ponto, "left")


def doubleClick(*ponto: int) -> None:
    _clicar(ponto, "left", 2)


def rightClick(*ponto: int) -> None:
    _clicar(ponto, "right")


def mouseUp(button: str = "left") -> None:
    failSafeCheck()
    _sistema.botao(button, False)
    time.sleep(PAUSE)


def scroll(quanto: int) -> None:
    """Positivo sobe. A medida é a de cada sistema: linhas no Mac, 120 por dente no Windows, cliques no Linux."""
    failSafeCheck()
    _sistema.rolar(int(quanto), de_lado=False)
    time.sleep(PAUSE)


def hscroll(quanto: int) -> None:
    """Positivo vai para a direita, na mesma medida de `scroll`."""
    failSafeCheck()
    _sistema.rolar(int(quanto), de_lado=True)
    time.sleep(PAUSE)
