"""Fotos da tela com monitores, mouse e permissão de mentira: nenhuma tela é fotografada."""

import io
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis.ferramentas import captura  # noqa: E402


def monitor(esquerda, topo, largura, altura, **campos):
    return {"left": esquerda, "top": topo, "width": largura, "height": altura, **campos}


CHEIO = monitor(0, 0, 1920, 1080)
AO_LADO = monitor(1920, 0, 1280, 1024)


class Aparelho:
    """O mss: o primeiro da lista é a junção de todos os monitores."""

    def __init__(self, monitores, estragados=()):
        self.monitors, self.estragados, self.fechado = monitores, estragados, False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.fechado = True

    def grab(self, m):
        if m in self.estragados:
            raise RuntimeError("XGetImage() failed")
        tamanho = m["width"], m["height"]
        # Um ponto azul em BGRX, para conferir a ordem das cores.
        return types.SimpleNamespace(size=tamanho, bgra=bytes((255, 0, 0, 0)) * (tamanho[0] * tamanho[1]))


class Base(unittest.TestCase):
    def setUp(self):
        self.monitores, self.estragados, self.mouse = [CHEIO], (), None
        self.sistema(MAC=False)
        for p in (mock.patch.dict(sys.modules, {"mss": types.SimpleNamespace(MSS=self._abrir)}),
                  mock.patch.object(captura, "_mouse", lambda: self.mouse),
                  mock.patch.object(captura, "_ja_pediu_permissao", False)):
            p.start()
            self.addCleanup(p.stop)

    def sistema(self, **constantes):
        p = mock.patch.multiple(captura.plataforma, **constantes)
        p.start()
        self.addCleanup(p.stop)

    def _abrir(self):
        self.aparelho = Aparelho([monitor(0, 0, 9999, 9999), *self.monitores], self.estragados)
        return self.aparelho

    def rotulos(self, qual="all"):
        return [rotulo for _, _, rotulo in captura.telas(qual)]


class Telas(Base):
    def test_um_monitor(self):
        self.mouse = (10, 10)
        (dados, mime, rotulo), = captura.telas()
        imagem = Image.open(io.BytesIO(dados))
        self.assertEqual((imagem.format, imagem.size, mime), ("JPEG", (1280, 720), "image/jpeg"))
        self.assertEqual(rotulo, "MONITOR 1 of 1 (primary, mouse cursor is here)")
        vermelho, _verde, azul = imagem.getpixel((5, 5))
        self.assertGreater(azul, 200)
        self.assertLess(vermelho, 50)
        self.assertTrue(self.aparelho.fechado)

    def test_dois_monitores(self):
        self.monitores, self.mouse = [CHEIO, AO_LADO], (1920, 0)
        self.assertEqual(self.rotulos(), ["MONITOR 1 of 2 (primary)", "MONITOR 2 of 2 (mouse cursor is here)"])
        self.assertEqual(self.rotulos("active"), ["MONITOR 2 of 2 (mouse cursor is here)"])

    def test_sem_a_posicao_do_mouse_ativo_vale_todos(self):
        self.monitores = [CHEIO, AO_LADO]
        self.assertEqual(self.rotulos("active"), ["MONITOR 1 of 2 (primary)", "MONITOR 2 of 2"])

    def test_qual_monitor(self):
        self.monitores = [CHEIO, AO_LADO]
        self.assertEqual(self.rotulos(" 2 "), ["MONITOR 2 of 2"])
        for estranho in ("9", "0", "²", None, "", "  ALL ", "o da esquerda", "9" * 5000):
            self.assertEqual(len(self.rotulos(estranho)), 2, estranho)
        self.assertEqual(self.rotulos(2), ["MONITOR 2 of 2"])

    def test_no_maximo_quatro_mas_o_sexto_pode_ser_pedido(self):
        self.monitores = [monitor(100 * i, 0, 100, 100) for i in range(6)]
        self.assertEqual([r[:14] for r in self.rotulos()], [f"MONITOR {n} of 6" for n in range(1, 5)])
        self.assertEqual(self.rotulos("6"), ["MONITOR 6 of 6"])

    def test_reduz_sem_distorcer_e_nao_amplia(self):
        self.monitores = [monitor(0, 0, 1080, 1920), monitor(1080, 0, 800, 600)]
        tamanhos = [Image.open(io.BytesIO(dados)).size for dados, _, _ in captura.telas()]
        self.assertEqual(tamanhos, [(405, 720), (800, 600)])

    def test_monitor_a_esquerda(self):
        self.monitores, self.mouse = [CHEIO, monitor(-1280, -200, 1280, 1024)], (-0.5, -199.5)
        self.assertEqual(self.rotulos("active"), ["MONITOR 2 of 2 (mouse cursor is here)"])

    def test_borda_de_cima_e_da_esquerda_contam_e_as_outras_nao(self):
        self.monitores = [CHEIO]
        for ponto, dentro in (((0, 0), True), ((1919, 1079), True), ((1920, 5), False), ((5, 1080), False)):
            self.mouse = ponto
            self.assertEqual("mouse" in self.rotulos()[0], dentro, ponto)

    def test_o_principal_e_o_que_a_biblioteca_disser(self):
        self.monitores = [monitor(0, 0, 100, 100, is_primary=False), monitor(100, 0, 100, 100, is_primary=True)]
        self.assertEqual(self.rotulos(), ["MONITOR 1 of 2", "MONITOR 2 of 2 (primary)"])

    def test_sem_monitor_separado_usa_a_juncao(self):
        self.monitores = []
        self.assertEqual(self.rotulos(), ["MONITOR 1 of 1 (primary)"])

    def test_um_que_falha_nao_leva_os_outros(self):
        self.monitores, self.estragados = [CHEIO, AO_LADO], (CHEIO,)
        self.assertEqual(self.rotulos(), ["MONITOR 2 of 2"])

    def test_versao_antiga_da_biblioteca(self):
        with mock.patch.dict(sys.modules, {"mss": types.SimpleNamespace(mss=self._abrir)}):
            self.assertEqual(len(captura.telas()), 1)


class SemImagem(Base):
    def motivo(self):
        with self.assertRaises(captura.SemTela) as caso:
            captura.telas()
        return str(caso.exception)

    def test_biblioteca_ausente(self):
        with mock.patch.dict(sys.modules, {"mss": None}):
            self.assertIn("falta", self.motivo())

    def test_sistema_recusa(self):
        self.estragados = (CHEIO,)
        self.assertNotIn("XGetImage", self.motivo())
        with mock.patch.dict(sys.modules, {"mss": types.SimpleNamespace(MSS=mock.Mock(side_effect=OSError("display")))}):
            self.assertIn("não entregou a imagem", self.motivo())

    def test_imagem_que_nao_converte(self):
        with mock.patch.object(Image, "frombytes", side_effect=ValueError("not enough image data")):
            self.assertIn("não entregou a imagem", self.motivo())

    def test_mac_sem_permissao_pede_uma_vez_so(self):
        self.sistema(MAC=True)
        with mock.patch.object(captura.janela_ativa_mac, "pode_gravar_tela", return_value=False), \
                mock.patch.object(captura.janela_ativa_mac, "pedir_gravacao_de_tela") as pedir:
            for _ in range(5):
                self.assertIn("Gravação de Tela", self.motivo())
        pedir.assert_called_once_with()

    def test_mac_com_permissao(self):
        self.sistema(MAC=True)
        with mock.patch.object(captura.janela_ativa_mac, "pode_gravar_tela", return_value=True):
            self.assertEqual(len(captura.telas()), 1)


class Mouse(unittest.TestCase):
    def test_mac(self):
        quartz = types.SimpleNamespace(CGEventCreate=lambda _: "evento",
                                       CGEventGetLocation=lambda _: types.SimpleNamespace(x=-3.5, y=8.0))
        with mock.patch.multiple(captura.plataforma, WINDOWS=False, MAC=True, LINUX=False), \
                mock.patch.dict(sys.modules, {"Quartz": quartz}):
            self.assertEqual(captura._mouse(), (-3.5, 8.0))
        with mock.patch.multiple(captura.plataforma, WINDOWS=False, MAC=True, LINUX=False), \
                mock.patch.dict(sys.modules, {"Quartz": None}):
            self.assertIsNone(captura._mouse())

    def test_windows(self):
        import ctypes

        def posicao(ponteiro):
            ponteiro._obj.x, ponteiro._obj.y = 7, 9
            return 1
        janelas = types.SimpleNamespace(user32=types.SimpleNamespace(GetCursorPos=posicao))
        with mock.patch.multiple(captura.plataforma, WINDOWS=True, MAC=False, LINUX=False), \
                mock.patch.object(ctypes, "windll", janelas, create=True):
            self.assertEqual(captura._mouse(), (7, 9))

    def test_linux_nao_sabe(self):
        with mock.patch.multiple(captura.plataforma, WINDOWS=False, MAC=False, LINUX=True):
            self.assertIsNone(captura._mouse())


if __name__ == "__main__":
    unittest.main()
