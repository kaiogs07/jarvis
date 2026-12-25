"""Teclas e mouse: o que sairia para cada sistema, sem nada sair de verdade."""

import ctypes
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import plataforma  # noqa: E402

try:
    from jarvis.nucleo import maos
except Exception:              # Linux sem tela
    maos = None


class User32:
    """O SendInput guarda cada comando: ("tecla", código, marcas) ou ("mouse", dado, marcas)."""

    def __init__(self):
        self.saiu, self.aceita, self.lugar = [], 1, (500, 500)
        for nome in ("SendInput", "VkKeyScanW", "MapVirtualKeyW", "GetCursorPos", "SetCursorPos"):
            setattr(self, nome, mock.Mock(side_effect=getattr(self, f"_{nome}")))

    def _SendInput(self, _n, ref, tamanho):
        e = ref._obj
        assert tamanho == ctypes.sizeof(e) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
        if e.tipo:
            t = e.qual.tecla
            self.saiu.append(("tecla", t.vk or chr(t.scan), t.marcas))
        else:
            m = e.qual.mouse
            self.saiu.append(("mouse", ctypes.c_int32(m.dado).value, m.marcas))
        return self.aceita

    def _VkKeyScanW(self, letra):
        if letra == "@":
            return 0x0632                  # AltGr no teclado alemão
        if letra.isascii() and letra.isalnum():
            return ord(letra.upper()) | (0x100 if letra.isupper() else 0)
        return {"!": 0x131, " ": 0x20}.get(letra, -1)

    def _MapVirtualKeyW(self, vk, _tipo):
        return vk & 0x7F

    def _GetCursorPos(self, ref):
        ref._obj.x, ref._obj.y = self.lugar

    def _SetCursorPos(self, x, y):
        self.lugar = (x, y)

    def GetSystemMetrics(self, qual):
        return (1920, 1080)[qual]


@unittest.skipIf(maos is None, "sem tela")
class Base(unittest.TestCase):
    def por(self, *args, **kw):
        p = mock.patch.object(*args, **kw)
        p.start()
        self.addCleanup(p.stop)

    def setUp(self):
        self.esperas = []
        self.por(maos, "time", types.SimpleNamespace(sleep=self.esperas.append))
        self.por(maos, "FAILSAFE", True)


class NoWindows(Base):
    def setUp(self):
        super().setUp()
        self.u = User32()
        self.por(ctypes, "WinDLL", lambda *a, **k: self.u, create=True)
        self.por(ctypes, "get_last_error", lambda: 5, create=True)
        self.por(maos, "_sistema", maos._Windows())
        self.por(maos, "_NOMES_DAQUI", maos.NOMES["windows"])

    def test_atalho(self):
        maos.hotkey("ctrl", "v")
        self.assertEqual(self.u.saiu, [("tecla", 0x11, 0), ("tecla", 0x56, 0), ("tecla", 0x56, 2), ("tecla", 0x11, 2)])

    def test_seta_nao_vira_teclado_numerico(self):
        maos.hotkey("left")
        self.assertEqual(self.u.saiu, [("tecla", 0x25, 1), ("tecla", 0x25, 3)])

    def test_escrever_com_acento_e_fora_do_teclado(self):
        maos.write("aB\n@ç😀")
        self.assertEqual(self.u.saiu, [
            ("tecla", 0x41, 0), ("tecla", 0x41, 2),
            ("tecla", 0x10, 0), ("tecla", 0x42, 0), ("tecla", 0x42, 2), ("tecla", 0x10, 2),
            ("tecla", 0x0D, 0), ("tecla", 0x0D, 2), ("tecla", "@", 4), ("tecla", "@", 6), ("tecla", "ç", 4), ("tecla", "ç", 6),
            ("tecla", "\ud83d", 4), ("tecla", "\ude00", 4), ("tecla", "\ud83d", 6), ("tecla", "\ude00", 6)])

    def test_mouse(self):
        maos.doubleClick(10, 20)
        self.assertEqual(self.u.lugar, (10, 20))
        maos.rightClick()
        maos.scroll(-120)
        maos.hscroll(240)
        self.assertEqual(self.u.saiu, [("mouse", 0, 2), ("mouse", 0, 4)] * 2 + [
            ("mouse", 0, 8), ("mouse", 0, 16), ("mouse", -120, 0x800), ("mouse", 240, 0x1000)])

    def test_arrastar_chega_no_ponto_e_solta(self):
        maos.dragTo(700, 300, duration=0.5)
        self.assertEqual((self.u.lugar, self.u.saiu), ((700, 300), [("mouse", 0, 2), ("mouse", 0, 4)]))
        self.assertGreater(self.u.SetCursorPos.call_count, 20)

    def test_canto_para_tudo(self):
        for canto in ((0, 0), (1919, 0), (0, 1079), (1919, 1079)):
            self.u.lugar = canto
            for acao in (lambda: maos.hotkey("a"), lambda: maos.write("a"), lambda: maos.click(5, 5), maos.mouseUp,
                         lambda: maos.moveTo(5, 5), lambda: maos.dragTo(5, 5), lambda: maos.scroll(1), lambda: maos.hscroll(1)):
                self.assertRaises(maos.FailSafeException, acao)
        self.assertEqual((self.u.saiu, self.u.lugar), ([], (1919, 1079)))
        self.assertIn((1919, 1079), maos.FAILSAFE_POINTS)

    def test_recusado_vira_erro(self):
        self.u.aceita = 0
        self.assertRaises(OSError, maos.hotkey, "a")

    def test_o_que_desceu_sempre_sobe(self):
        with self.assertRaises(OSError):
            maos.hotkey("ctrl", "é")
        self.assertIn(("tecla", 0x11, 2), self.u.saiu)


@unittest.skipUnless(plataforma.MAC, "eventos do Quartz")
class NoMac(Base):
    def setUp(self):
        super().setUp()
        import Quartz as q
        self.q, self.saiu = q, []
        self.por(maos._sistema, "q", mock.MagicMock(wraps=q, **{
            nome: getattr(q, nome) for nome in dir(q) if nome.startswith("kCG") and isinstance(getattr(q, nome), int)}))
        maos._sistema.q.CGEventPost = lambda _onde, evento: self.saiu.append(evento)
        self.por(maos._sistema, "lugar", lambda: (500, 500))

    def campo(self, evento, qual):
        return self.q.CGEventGetIntegerValueField(evento, qual)

    def test_letra_leva_a_marca_do_command(self):
        maos.hotkey("command", "shift", "t")
        q = self.q
        ambas = q.kCGEventFlagMaskCommand | q.kCGEventFlagMaskShift
        marcas = [q.CGEventGetFlags(e) & ambas for e in self.saiu]
        self.assertEqual(marcas, [q.kCGEventFlagMaskCommand, ambas, ambas, ambas, q.kCGEventFlagMaskCommand, 0])
        self.assertEqual([self.campo(e, q.kCGKeyboardEventKeycode) for e in self.saiu], [55, 56, 17, 17, 56, 55])

    def test_escrever_com_acento(self):
        maos.write("Olá 😀")
        letras = [self.q.CGEventKeyboardGetUnicodeString(e, 4, None, None)[1] for e in self.saiu[::2]]
        self.assertEqual("".join(letras), "Olá 😀")

    def test_clique_duplo_no_ponto_pedido(self):
        maos.doubleClick(200, 300)
        cliques = self.saiu[1:]
        self.assertEqual([self.campo(e, self.q.kCGMouseEventClickState) for e in cliques], [1, 1, 2, 2])
        self.assertEqual({(p.x, p.y) for p in map(self.q.CGEventGetLocation, cliques)}, {(200, 300)})

    def test_rodinha(self):
        maos.scroll(-25)
        self.assertEqual([self.campo(e, self.q.kCGScrollWheelEventDeltaAxis1) for e in self.saiu], [-10, -10, -5])
        self.saiu.clear()
        maos.hscroll(3)                    # para a direita é negativo no eixo lateral
        self.assertEqual([self.campo(e, self.q.kCGScrollWheelEventDeltaAxis2) for e in self.saiu], [-3])


class NoLinux(Base):
    def setUp(self):
        super().setUp()
        self.teclado, self.rato = mock.Mock(), mock.Mock(position=(5, 5))
        chave = types.SimpleNamespace(from_vk=lambda v: ("vk", v), from_char=lambda c: ("letra", c))
        k = types.SimpleNamespace(Controller=lambda: self.teclado, KeyCode=chave)
        m = types.SimpleNamespace(Controller=lambda: self.rato, Button=types.SimpleNamespace(left="E", right="D"))
        tela = mock.Mock()
        tela.return_value.screen.return_value = types.SimpleNamespace(width_in_pixels=800, height_in_pixels=600)
        with mock.patch.dict(sys.modules, {"pynput": types.SimpleNamespace(keyboard=k, mouse=m), "Xlib": mock.Mock(),
                                           "Xlib.display": types.SimpleNamespace(Display=tela)}):
            self.por(maos, "_sistema", maos._Linux())

    def test_tudo(self):
        maos.hotkey("ctrl", "s")
        self.assertEqual([c.args[0] for c in self.teclado.press.call_args_list], [("vk", 0xFFE3), ("letra", "s")])
        maos.click(100, 200)
        self.assertEqual(self.rato.position, (100, 200))
        maos.scroll(-3)
        maos.hscroll(2)
        self.assertEqual([c.args for c in self.rato.scroll.call_args_list], [(0, -3), (2, 0)])
        self.rato.position = (799, 599)
        self.assertRaises(maos.FailSafeException, maos.click)


class Nomes(Base):
    def test_o_que_o_app_usa_existe(self):
        for sistema, teclas in maos.NOMES.items():
            comuns = {"enter", "esc", "tab", "space", "backspace", "delete", "home", "end", "pageup", "pagedown", "left",
                      "right", "up", "down", "shift", "ctrl", "alt", "f1", "f12", "a", "+", "command" if sistema == "mac" else "win"}
            self.assertLessEqual(comuns, teclas, sistema)
        self.assertFalse(maos.isValidKey("tecla que não existe"))


if __name__ == "__main__":
    unittest.main()
