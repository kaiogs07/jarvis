"""O Jarvis que veio do instalador: o que é da pessoa mora na conta dela, e nada é escrito na pasta do programa."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis import configuracao, mac, plataforma
from jarvis.nucleo import ferramental


class Lugares(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa = Path(pasta.name).resolve() / "casa"
        self.app = Path(pasta.name).resolve() / "programa" / "app"
        (self.app / "jarvis").mkdir(parents=True)
        (self.app / "jarvis" / "configuracao.py").write_bytes(Path(configuracao.__file__).read_bytes())

    def abrir(self, sistema: str, **ambiente: str):
        ficha = importlib.util.spec_from_file_location("configuracao_de_teste", self.app / "jarvis" / "configuracao.py")
        modulo = importlib.util.module_from_spec(ficha)
        with mock.patch.object(sys, "platform", sistema), mock.patch.object(Path, "home", return_value=self.casa), \
                mock.patch.dict(os.environ, ambiente, clear=True), mock.patch.object(sys, "dont_write_bytecode", True):
            ficha.loader.exec_module(modulo)
        return modulo

    def test_sem_instalador_fica_tudo_junto(self):
        modulo = self.abrir("darwin")
        self.assertFalse(modulo.INSTALADO)
        self.assertEqual((modulo.DADOS, modulo.TRABALHOS, modulo.EXTENSOES),
                         (self.app / "dados", self.app / "trabalhos", self.app / "extensoes"))

    def test_instalado_guarda_na_conta_da_pessoa(self):
        (self.app / "instalado").write_text("1.0.0\n", encoding="utf-8")
        for sistema, ambiente, certo in (
                ("darwin", {}, self.casa / "Library" / "Application Support" / "Jarvis"),
                ("win32", {"LOCALAPPDATA": str(self.casa / "Local")}, self.casa / "Local" / "Jarvis"),
                ("win32", {}, self.casa / "AppData" / "Local" / "Jarvis"),
                ("linux", {}, self.casa / ".local" / "share" / "jarvis")):
            with self.subTest(sistema=sistema, ambiente=ambiente):
                modulo = self.abrir(sistema, **ambiente)
                self.assertEqual((modulo.DADOS, modulo.CHAVES, modulo.EXTENSOES, modulo.TRABALHOS),
                                 (certo, certo / "chaves.json", certo / "extensoes", self.casa / "Jarvis"))
                de_fora = [nome for nome, valor in vars(modulo).items()
                           if isinstance(valor, Path) and "dados" in valor.parts and valor.is_relative_to(self.app)]
                self.assertEqual(de_fora, [])


class PastaDeExtensoes(unittest.TestCase):
    def test_nasce_com_o_modelo_e_respeita_o_que_a_pessoa_mudou(self):
        with tempfile.TemporaryDirectory() as nome:
            pasta, modelo = Path(nome) / "conta" / "extensoes", configuracao.NOSSO / "extensoes" / "_modelo.py"
            ferramental.preparar_pasta(pasta, modelo)
            self.assertEqual((pasta / "_modelo.py").read_bytes(), modelo.read_bytes())
            (pasta / "_modelo.py").write_text("meu", encoding="utf-8")
            ferramental.preparar_pasta(pasta, modelo)
            self.assertEqual((pasta / "_modelo.py").read_text(encoding="utf-8"), "meu")
            (Path(nome) / "arquivo").touch()
            avisos = []
            ferramental.preparar_pasta(Path(nome) / "arquivo" / "extensoes", modelo, avisos.append)
            self.assertEqual(len(avisos), 1)


class PythonDoPrograma(unittest.TestCase):
    def test_windows_com_o_python_inteiro_ou_com_venv(self):
        with tempfile.TemporaryDirectory() as nome, mock.patch.object(plataforma, "WINDOWS", True):
            pasta = Path(nome)
            self.assertEqual(plataforma.python_do_ambiente(pasta), pasta / "Scripts" / "python.exe")
            (pasta / "python.exe").touch()
            self.assertEqual(plataforma.python_do_ambiente(pasta, sem_console=True), pasta / "python.exe")
            (pasta / "pythonw.exe").touch()
            self.assertEqual(plataforma.python_do_ambiente(pasta, sem_console=True), pasta / "pythonw.exe")
            self.assertEqual(plataforma.python_do_ambiente(pasta), pasta / "python.exe")


@unittest.skipUnless(sys.platform == "darwin", "é o .app do Mac")
class NoMac(unittest.TestCase):
    def test_instalado_nao_refaz_o_app(self):
        with mock.patch.multiple(mac, INSTALADO=True, PROGRAMA=Path("/Applications/Jarvis.app/Contents/Resources/app")), \
                mock.patch.object(mac.subprocess, "run") as rodar:
            self.assertEqual(mac.instalar_app(), ["/Applications/Jarvis.app"])
        rodar.assert_not_called()

    def test_o_lancador_acha_o_programa_dentro_do_app(self):
        with tempfile.TemporaryDirectory() as nome:
            conteudo = Path(nome).resolve() / "Com espaço e ção.app" / "Contents"
            app = conteudo / "Resources" / "app"
            (conteudo / "MacOS").mkdir(parents=True)
            (app / ".venv" / "bin").mkdir(parents=True)
            (app / "iniciar.py").touch()
            python = app / ".venv" / "bin" / "python3"
            python.write_text('#!/bin/sh\npwd -P > visto\necho "$1 $PYTHONDONTWRITEBYTECODE" >> visto\nexit 7\n', encoding="utf-8")
            python.chmod(0o755)
            if not mac._compilar_lancador(conteudo / "MacOS" / "Jarvis", embutido=True):
                self.skipTest("sem o clang")
            feito = subprocess.run([conteudo / "MacOS" / "Jarvis"], cwd="/", timeout=20)
            self.assertEqual(feito.returncode, 7)
            self.assertEqual((app / "visto").read_text(encoding="utf-8").splitlines(), [str(app), f"{app / 'iniciar.py'} 1"])


if __name__ == "__main__":
    unittest.main()
