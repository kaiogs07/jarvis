"""O lado do Linux que dá para provar em qualquer sistema: as contas de janela, a câmera, o registro e a atualização."""

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from jarvis import atualizacao, camera, camera_linux, janelas_linux


class Camera(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        for numero, indice, nome in ((0, 0, "Webcam HD"), (1, 1, "Webcam HD"), (2, 0, "OBS Virtual Camera"), (10, 0, "Logitech")):
            casa = Path(pasta.name) / f"video{numero}"
            casa.mkdir()
            (casa / "index").write_text(f"{indice}\n")
            (casa / "name").write_text(f"{nome}\n")
        for ajuste in (mock.patch.object(camera_linux, "_PASTA", Path(pasta.name)), mock.patch.object(sys, "platform", "linux")):
            ajuste.start()
            self.addCleanup(ajuste.stop)

    def test_so_o_aparelho_que_manda_imagem(self):
        self.assertEqual(camera_linux.listar(), ["Webcam HD", "OBS Virtual Camera", "Logitech"])

    def test_o_numero_nao_e_a_posicao(self):
        with mock.patch.object(camera, "preferida", lambda: "logitech"):
            self.assertEqual(camera.escolher(), (10, "Logitech"))
        with mock.patch.object(camera, "preferida", lambda: ""):
            self.assertEqual(camera.escolher(), (0, "Webcam HD"))

    def test_abre_pelo_v4l2(self):
        self.assertEqual(camera._backend(types.SimpleNamespace(CAP_V4L2=200, CAP_DSHOW=700, CAP_AVFOUNDATION=1200)), 200)


class Janelas(unittest.TestCase):
    def test_wayland_diz_o_motivo(self):
        for ambiente in ({"XDG_SESSION_TYPE": "wayland"}, {"WAYLAND_DISPLAY": "wayland-0"}):
            with mock.patch.dict("os.environ", ambiente, clear=True):
                self.assertFalse(janelas_linux.disponivel())
                self.assertIn("X11", janelas_linux.motivo())
                self.assertEqual(janelas_linux.janelas(), [])

    def test_no_wayland_nao_ha_foto_preta(self):
        from jarvis.ferramentas import captura
        with mock.patch.multiple(captura.plataforma, LINUX=True, MAC=False, WINDOWS=False), mock.patch.dict("os.environ", {"XDG_SESSION_TYPE": "wayland"}, clear=True):
            with self.assertRaisesRegex(captura.SemTela, "Wayland"):
                captura.telas()
            self.assertIsNone(captura._mouse())

    def test_retangulo_conta_a_moldura_e_tira_a_sombra(self):
        margens = {"_NET_FRAME_EXTENTS": (2, 3, 30, 4)}
        with mock.patch.object(janelas_linux, "_miolo", lambda j: (100, 200, 800, 600)), \
                mock.patch.object(janelas_linux, "_margens", lambda j, nome: margens.get(nome, (0, 0, 0, 0))):
            self.assertEqual(janelas_linux._retangulo(None), [98, 170, 903, 804])
            margens.clear()
            margens["_GTK_FRAME_EXTENTS"] = (26, 26, 23, 29)
            self.assertEqual(janelas_linux._retangulo(None), [126, 223, 874, 771])

    def test_colocar_desfaz_a_mesma_conta(self):
        for margens in ({"_NET_FRAME_EXTENTS": (2, 3, 30, 4)}, {"_GTK_FRAME_EXTENTS": (26, 26, 23, 29)}):
            pedidos = []
            with mock.patch.object(janelas_linux, "_margens", lambda j, nome, m=margens: m.get(nome, (0, 0, 0, 0))), \
                    mock.patch.object(janelas_linux, "_fazer", lambda hwnd, acao: acao(None) or True), \
                    mock.patch.object(janelas_linux, "_pedir", lambda j, nome, *dados: pedidos.append(dados)):
                janelas_linux.colocar(1, [10, 20, 810, 620])
                x, y = (v - 2 ** 32 if v >= 2 ** 31 else v for v in pedidos[0][1:3])     # vão sem sinal no pedido
                largura, altura = pedidos[0][3:]
                with mock.patch.object(janelas_linux, "_miolo", lambda j: (x, y, largura, altura)):
                    self.assertEqual(janelas_linux._retangulo(None), [10, 20, 810, 620])


class Registro(unittest.TestCase):
    def test_so_quem_abre_pelo_menu_grava_em_arquivo(self):
        from jarvis import registro
        for instalado, sistema, terminal, grava in ((True, "linux", False, True), (True, "linux", True, False), (False, "linux", False, False), (True, "win32", False, False)):
            with mock.patch.object(registro, "INSTALADO", instalado), mock.patch.object(registro, "sys", mock.Mock(platform=sistema, stdout=mock.Mock(isatty=lambda t=terminal: t))):
                self.assertEqual(registro._pelo_menu_do_linux(), grava)


class Atualizar(unittest.TestCase):
    def setUp(self):
        ajuste = mock.patch.object(atualizacao.sys, "platform", "linux")
        ajuste.start()
        self.addCleanup(ajuste.stop)

    def _nova(self, **instaladores):
        return atualizacao.Nova("9.0.0", "comum", 10, "", 0, instaladores)

    def test_o_nome_do_instalador(self):
        self.assertEqual(atualizacao._instalador("1.2.3", "linux"), "Jarvis-1.2.3.deb")
        self.assertEqual(atualizacao._instalador("1.2.3", "windows"), "Jarvis-1.2.3-Instalar.exe")
        self.assertEqual(atualizacao._instalador("1.2.3", "mac"), "Jarvis-1.2.3.dmg")

    def test_versao_que_ainda_nao_saiu_para_o_linux(self):
        resposta = mock.MagicMock()
        for instaladores, achou in (({"mac": {}, "windows": {}}, False), ({"mac": {}, "linux": {}}, True)):
            nova = self._nova(**instaladores)
            with mock.patch.object(atualizacao, "_abrir", return_value=resposta), mock.patch.object(atualizacao, "minha", lambda: ("1.0.10", "comum")), \
                    mock.patch.object(atualizacao, "ler_ficha", return_value=nova):
                self.assertEqual(atualizacao.procurar(), nova if achou else None)

    def test_peca_do_linux_mudou_baixa_o_pacote_inteiro(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.object(atualizacao, "PROGRAMA", Path(pasta)), \
                mock.patch.object(atualizacao, "minha", lambda: ("1.0.10", "comum")), mock.patch.object(atualizacao, "_que_nao_abriu", lambda: ""):
            (Path(pasta) / "instalado").write_text("1.0.10\ncomum\ndo-linux\n")
            self.assertFalse(atualizacao._pede_instalador(self._nova(linux={"base": "do-linux"})))
            self.assertTrue(atualizacao._pede_instalador(self._nova(linux={"base": "outra"})))

    def test_sem_a_senha_deixa_o_pacote_a_mao(self):
        with tempfile.TemporaryDirectory() as casa, mock.patch.object(Path, "home", lambda: Path(casa)), \
                mock.patch.object(atualizacao.subprocess, "run", return_value=types.SimpleNamespace(returncode=126)):
            pacote = Path(casa) / "baixados" / "Jarvis-9.0.0.deb"
            pacote.parent.mkdir()
            pacote.write_bytes(b"pacote")
            with self.assertRaisesRegex(atualizacao.Falhou, "Deixei o instalador"):
                atualizacao._abrir_instalador(pacote)
            self.assertEqual((Path(casa) / pacote.name).read_bytes(), b"pacote")


if __name__ == "__main__":
    unittest.main()
