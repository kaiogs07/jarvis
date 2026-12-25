"""Teclado e área de transferência com `maos` e pyperclip falsos: nada é digitado nem copiado de verdade."""

import contextlib
import io
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis.nucleo import entrada  # noqa: E402

CONHECIDAS = {"ctrl", "command", "shift", "enter", "c", "v"}


class Mesa:
    """A área de transferência e o teclado. `ao_colar` roda no momento do atalho de colar."""

    def __init__(self):
        self.area, self.escrito, self.teclas, self.ao_colar = "", [], [], None

    def modulos(self):
        def hotkey(*teclas, interval=0.0):
            self.teclas.append(teclas)
            if self.ao_colar:
                self.ao_colar()
            if teclas[-1] == "v":
                self.escrito.append(self.area)
        teclado = types.SimpleNamespace(FAILSAFE=False, PAUSE=1.0, hotkey=hotkey,
                                        isValidKey=lambda t: t in CONHECIDAS)
        area = types.SimpleNamespace(copy=lambda t: setattr(self, "area", t), paste=lambda: self.area)
        return {"jarvis.nucleo.maos": teclado, "pyperclip": area}


class Entrada(unittest.TestCase):
    def setUp(self):
        self.mesa = Mesa()
        self.modulos = self.mesa.modulos()
        self.esperas = []
        for p in (mock.patch.dict(sys.modules, self.modulos),
                  mock.patch.object(entrada.time, "sleep", self.esperas.append),
                  mock.patch.object(entrada.plataforma, "MAC", True),
                  mock.patch.object(entrada.plataforma, "LINUX", False)):
            p.start()
            self.addCleanup(p.stop)
        self.console = io.StringIO()
        saida = contextlib.redirect_stdout(self.console)
        saida.__enter__()
        self.addCleanup(saida.__exit__, None, None, None)

    def trocar(self, **modulos):
        p = mock.patch.dict(sys.modules, modulos)
        p.start()
        self.addCleanup(p.stop)

    # ---- preparar

    def test_religa_a_trava_de_canto_a_cada_uso(self):
        teclado = self.modulos["jarvis.nucleo.maos"]
        self.assertIs(entrada.preparar(), teclado)
        self.assertEqual((teclado.FAILSAFE, teclado.PAUSE), (True, 0.05))
        teclado.FAILSAFE, teclado.PAUSE = False, 3
        entrada.atalho("ctrl", "c")
        self.assertEqual((teclado.FAILSAFE, teclado.PAUSE), (True, 0.05))

    def test_sem_a_biblioteca(self):
        self.trocar(**{"jarvis.nucleo.maos": None})
        self.assertIsNone(entrada.preparar())
        self.assertFalse(entrada.atalho("ctrl", "c"))
        self.mesa.area = "antigo"
        self.assertFalse(entrada.colar("novo"))
        self.assertEqual(self.mesa.area, "antigo")

    def test_modulo_que_encerra_o_programa_ao_importar(self):
        class Fecha:
            def find_spec(self, nome, caminho=None, alvo=None):
                if nome == "jarvis.nucleo.maos":
                    sys.exit("sem tela")
        with mock.patch.object(sys, "meta_path", [Fecha(), *sys.meta_path]):
            del sys.modules["jarvis.nucleo.maos"]
            self.assertIsNone(entrada.preparar())

    def test_wayland(self):
        with mock.patch.object(entrada.plataforma, "LINUX", True), \
                mock.patch.dict(entrada.os.environ, {"XDG_SESSION_TYPE": "wayland"}):
            self.assertIsNone(entrada.preparar())
            entrada.os.environ["XDG_SESSION_TYPE"] = "x11"
            self.assertIsNotNone(entrada.preparar())

    # ---- atalho

    def test_atalho(self):
        self.assertTrue(entrada.atalho("shift", "enter"))
        self.assertEqual(self.mesa.teclas, [("shift", "enter")])

    def test_tecla_desconhecida_nao_manda_nada(self):
        self.assertFalse(entrada.atalho("ctrl", "xyz"))
        self.assertFalse(entrada.atalho())
        self.assertEqual(self.mesa.teclas, [])

    def test_mouse_no_canto(self):
        self.mesa.ao_colar = mock.Mock(side_effect=RuntimeError("fail-safe"))
        self.assertFalse(entrada.atalho("ctrl", "c"))

    # ---- colar

    def test_cola_e_devolve_o_que_havia(self):
        self.mesa.area = "antigo"
        self.assertTrue(entrada.colar("chego às 10\ne levo o contrato"))
        self.assertEqual(self.mesa.escrito, ["chego às 10\ne levo o contrato"])
        self.assertEqual(self.mesa.area, "antigo")
        self.assertEqual(self.mesa.teclas, [("command", "v")])
        self.assertEqual(self.esperas, [0.15, 0.3])

    def test_ctrl_fora_do_mac_e_espera_pedida(self):
        with mock.patch.object(entrada.plataforma, "MAC", False):
            self.assertTrue(entrada.colar("oi", espera=1.0))
        self.assertEqual((self.mesa.teclas, self.esperas[-1]), ([("ctrl", "v")], 1.0))

    def test_falha_no_meio_devolve_o_que_havia(self):
        self.mesa.area = "antigo"
        self.mesa.ao_colar = mock.Mock(side_effect=RuntimeError("canto"))
        self.assertFalse(entrada.colar("novo"))
        self.assertEqual(self.mesa.area, "antigo")

    def test_o_que_a_pessoa_copiou_no_meio_fica(self):
        self.mesa.area = "antigo"
        self.mesa.ao_colar = lambda: setattr(self.mesa, "area", "da pessoa")
        self.assertTrue(entrada.colar("novo"))
        self.assertEqual(self.mesa.area, "da pessoa")

    def test_sem_texto_antes_fica_o_novo(self):
        self.modulos["pyperclip"].paste = lambda: self.mesa.area or None
        self.assertTrue(entrada.colar("novo"))
        self.assertEqual(self.mesa.area, "novo")

    def test_quebra_de_linha_do_windows_nao_atrapalha_a_devolucao(self):
        self.mesa.area = "antigo"
        self.modulos["pyperclip"].paste = lambda: self.mesa.area.replace("\n", "\r\n")
        entrada.colar("a\nb")
        self.assertEqual(self.mesa.area, "antigo")

    def test_nada_a_colar_ou_sem_area(self):
        self.mesa.area = "antigo"
        self.assertFalse(entrada.colar(""))
        self.trocar(pyperclip=None)
        self.assertFalse(entrada.colar("novo"))
        self.assertEqual((self.mesa.area, self.mesa.teclas), ("antigo", []))

    def test_o_texto_nao_aparece_no_console(self):
        self.mesa.area = "outro segredo"
        self.mesa.ao_colar = mock.Mock(side_effect=RuntimeError("canto"))
        entrada.colar("senha123")
        self.assertIn("canto", self.console.getvalue())
        self.assertNotIn("senha123", self.console.getvalue())
        self.assertNotIn("segredo", self.console.getvalue())

    # ---- ler_area

    def test_ler_area(self):
        self.mesa.area = "olá"
        self.assertEqual(entrada.ler_area(), "olá")
        self.modulos["pyperclip"].paste = lambda: None
        self.assertEqual(entrada.ler_area(), "")
        self.modulos["pyperclip"].paste = mock.Mock(side_effect=RuntimeError("sem xclip"))
        self.assertEqual(entrada.ler_area(), "")
        self.trocar(pyperclip=None)
        self.assertEqual(entrada.ler_area(), "")

    # ---- trava

    def test_uma_ferramenta_por_vez(self):
        fim = threading.Event()
        with entrada.TRAVA:
            self.assertTrue(entrada.atalho("ctrl", "c"))      # reentrante para quem já segura
            t = threading.Thread(target=lambda: (entrada.colar("outra"), fim.set()), daemon=True)
            t.start()
            self.assertFalse(fim.wait(0.05))
            self.assertEqual(len(self.mesa.teclas), 1)
        self.assertTrue(fim.wait(2))
        self.assertEqual(self.mesa.escrito, ["outra"])


if __name__ == "__main__":
    unittest.main()
