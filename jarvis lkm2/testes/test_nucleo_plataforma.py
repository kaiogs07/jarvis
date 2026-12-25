"""O que jarvis/plataforma.py pergunta ao sistema: mesa, programas e desligar. Nenhum comando roda de verdade."""

import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from jarvis import configuracao, plataforma


def sistema(nome: str):
    return mock.patch.multiple(plataforma, WINDOWS=nome == "windows", MAC=nome == "mac", LINUX=nome == "linux")


class Mesa(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa = Path(pasta.name)
        for troca in (mock.patch.object(Path, "home", return_value=self.casa),
                      mock.patch.dict(os.environ, {}, clear=True)):
            troca.start()
            self.addCleanup(troca.stop)

    def criar(self, *partes: str) -> Path:
        pasta = self.casa.joinpath(*partes)
        pasta.mkdir(parents=True)
        return pasta

    def xdg(self, valor: str) -> None:
        self.criar(".config")
        (self.casa / ".config" / "user-dirs.dirs").write_text(
            f'# gerado pelo sistema\nXDG_DOWNLOAD_DIR="$HOME/Baixados"\nXDG_DESKTOP_DIR="{valor}"\n', encoding="utf-8")

    def test_mac(self):
        mesa = self.criar("Desktop")
        with sistema("mac"):
            self.assertEqual(plataforma.pasta_mesa(), mesa)

    def test_sem_pasta_nenhuma_nao_cria(self):
        with sistema("mac"):
            self.assertEqual(plataforma.pasta_mesa(), self.casa / "Desktop")
        self.assertEqual(list(self.casa.iterdir()), [])

    def test_windows_pelo_registro_ganha_da_desktop_esquecida(self):
        self.criar("Desktop")
        do_onedrive = self.criar("OneDrive", "Área de Trabalho")
        winreg = types.SimpleNamespace(HKEY_CURRENT_USER=1, OpenKey=mock.MagicMock(),
                                       QueryValueEx=lambda _chave, _nome: (str(do_onedrive), 2))
        with sistema("windows"), mock.patch.object(plataforma, "_mesa_pelo_shell", return_value=""), \
                mock.patch.dict(sys.modules, {"winreg": winreg}):
            self.assertEqual(plataforma.pasta_mesa(), do_onedrive)

    def test_windows_pelo_shell_devolve_a_memoria(self):
        import ctypes
        mesa = self.criar("OneDrive", "Desktop")

        def responder(_pasta, _opcoes, _dono, saida):
            saida._obj.value = str(mesa)
            return 0
        falso = mock.Mock()
        falso.shell32.SHGetKnownFolderPath.side_effect = responder
        with sistema("windows"), mock.patch.object(ctypes, "windll", falso, create=True):
            self.assertEqual(plataforma.pasta_mesa(), mesa)
        falso.ole32.CoTaskMemFree.assert_called_once()

    def test_windows_sem_resposta_segue_pelos_nomes_conhecidos(self):
        mesa = self.criar("OneDrive", "Desktop")
        with sistema("windows"), mock.patch.object(plataforma, "_mesa_pelo_shell", return_value=""), \
                mock.patch.object(plataforma, "_mesa_pelo_registro", return_value=str(self.casa / "sumiu")):
            self.assertEqual(plataforma.pasta_mesa(), mesa)

    def test_linux_pela_variavel(self):
        self.criar("Desktop")
        mesa = self.criar("Mesa")
        with sistema("linux"), mock.patch.dict(os.environ, {"XDG_DESKTOP_DIR": str(mesa)}):
            self.assertEqual(plataforma.pasta_mesa(), mesa)

    def test_linux_pelo_arquivo(self):
        self.criar("Desktop")
        mesa = self.criar("Área de Trabalho")
        self.xdg("$HOME/Área de Trabalho")
        with sistema("linux"):
            self.assertEqual(plataforma.pasta_mesa(), mesa)

    def test_linux_sem_mesa_nao_vira_a_pasta_pessoal(self):
        self.criar("Desktop")
        self.xdg("$HOME/")
        with sistema("linux"):
            self.assertEqual(plataforma.pasta_mesa(), self.casa / "Desktop")

    def test_linux_com_pasta_indicada_que_nao_existe(self):
        self.xdg("$HOME/Sumiu")
        with sistema("linux"):
            self.assertEqual(plataforma.pasta_mesa(), self.casa / "Desktop")


class Programas(unittest.TestCase):
    def test_no_path(self):
        with mock.patch.object(plataforma.shutil, "which", return_value="/usr/bin/node"):
            self.assertEqual(plataforma.achar_programa("node"), "/usr/bin/node")

    def test_do_homebrew_fora_do_path(self):
        def which(_nome, path=None):
            return "/opt/homebrew/bin/ffmpeg" if path and "/opt/homebrew/bin" in path.split(":") else None
        with sistema("mac"), mock.patch.object(plataforma.shutil, "which", side_effect=which):
            self.assertEqual(plataforma.achar_programa("ffmpeg"), "/opt/homebrew/bin/ffmpeg")

    def test_nao_achou(self):
        for nome in ("mac", "windows"):
            with sistema(nome), mock.patch.object(plataforma.shutil, "which", return_value=None):
                self.assertEqual(plataforma.achar_programa("nada"), "")

    def test_jogos_existem_fora_do_windows(self):
        for nome in ("mac", "linux"):
            with sistema(nome):
                self.assertTrue(plataforma.tem("jogos"))
                self.assertFalse(plataforma.tem("iriun"))


class Desligar(unittest.TestCase):
    def setUp(self):
        troca = mock.patch.object(plataforma.subprocess, "run", return_value=subprocess.CompletedProcess([], 0))
        self.run = troca.start()
        self.addCleanup(troca.stop)

    def comando(self) -> list[str]:
        self.run.assert_called_once()
        return self.run.call_args.args[0]

    def test_windows_conta_os_segundos(self):
        with sistema("windows"):
            plataforma.desligar_computador(10)
        self.assertEqual(self.comando(), ["shutdown", "/s", "/t", "10"])

    def test_mac_pede_ao_sistema(self):
        with sistema("mac"):
            plataforma.desligar_computador(10)
        self.assertEqual(self.comando()[0], "osascript")

    def test_linux_nunca_pede_senha(self):
        with sistema("linux"):
            plataforma.desligar_computador()
        self.assertEqual(self.comando(), ["systemctl", "poweroff", "--no-ask-password"])

    def test_recusa_vira_frase(self):
        falhas = (subprocess.CompletedProcess([], 1), FileNotFoundError("systemctl"), subprocess.TimeoutExpired("x", 60))
        for nome, palavra in (("windows", "Windows"), ("mac", "Automação"), ("linux", "Linux")):
            for falha in falhas:
                with self.subTest(sistema=nome, falha=type(falha).__name__), sistema(nome):
                    self.run.side_effect = [falha]
                    with self.assertRaisesRegex(RuntimeError, palavra):
                        plataforma.desligar_computador()

    def test_cancelar_so_existe_no_windows(self):
        with sistema("mac"):
            self.assertIs(plataforma.cancelar_desligamento(), False)
        self.run.assert_not_called()
        with sistema("windows"):
            self.assertIs(plataforma.cancelar_desligamento(), True)
            self.assertEqual(self.comando(), ["shutdown", "/a"])
            self.run.return_value = subprocess.CompletedProcess([], 1116)   # não havia contagem
            self.assertIs(plataforma.cancelar_desligamento(), False)


class Caminhos(unittest.TestCase):
    def test_o_que_o_aplicativo_leva_junto_existe(self):
        self.assertTrue(configuracao.ICONE.is_file())
        self.assertTrue(configuracao.ICONE_PNG.is_file())

    def test_nada_do_aplicativo_mora_na_biblioteca_antiga(self):
        for caminho in (configuracao.CHAVES, configuracao.ICONE, configuracao.ICONE_PNG, configuracao.EXTENSOES):
            self.assertTrue(caminho.is_relative_to(configuracao.NOSSO), caminho)
        self.assertFalse(hasattr(configuracao, "PRINCIPAL"))
        self.assertFalse(hasattr(configuracao, "FACE"))


if __name__ == "__main__":
    unittest.main()
