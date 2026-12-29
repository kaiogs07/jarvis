"""Atalho na área de trabalho, iniciar com o sistema e ícone (jarvis/interface/sistema.py).

Os três sistemas são simulados: registro, wscript, pywin32 e jarvis.mac são de mentira, e a pasta do
usuário é temporária.
"""

import os
import shlex
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from jarvis import configuracao, plataforma
from jarvis.interface import sistema


class Registro(types.ModuleType):
    """O winreg, com a chave Run guardada num dicionário."""

    HKEY_CURRENT_USER, KEY_READ, KEY_SET_VALUE, REG_SZ = "HKCU", 1, 2, 1

    def __init__(self):
        super().__init__("winreg")
        self.valores, self.abertas = {}, []

    def OpenKey(self, raiz, caminho, _reservado=0, acesso=1):
        self.abertas.append((raiz, caminho, acesso))
        return mock.MagicMock()

    def QueryValueEx(self, _chave, nome):
        if nome not in self.valores:
            raise FileNotFoundError(nome)
        return self.valores[nome], self.REG_SZ

    def SetValueEx(self, _chave, nome, _reservado, _tipo, valor):
        self.valores[nome] = valor

    def DeleteValue(self, _chave, nome):
        del self.valores[nome]


class ComPasta(unittest.TestCase):
    sistema = "LINUX"

    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa = Path(pasta.name) / "Usuário com espaço"
        self.mesa = self.casa / "Desktop"
        self.mesa.mkdir(parents=True)
        self.app = self.casa / "jarvis lkm2"
        for nome in ("WINDOWS", "MAC", "LINUX"):
            self.trocar(plataforma, nome, nome == self.sistema)
        for nome in ("_mesa_pelo_shell", "_mesa_pelo_registro", "_mesa_pelo_xdg"):
            self.trocar(plataforma, nome, lambda: "")
        self.trocar(configuracao, "PROGRAMA", self.app)
        self.trocar(configuracao, "ICONE", self.app / "jarvis.ico")
        self.trocar(configuracao, "ICONE_PNG", self.app / "jarvis.png")
        self.trocar(sys, "executable", str(self.casa / "python.exe"))
        self.trocar(sistema.Path, "home", lambda: self.casa)
        self.gerar = self.trocar(sistema, "gerar_icone", mock.Mock())
        self.rodar = self.trocar(sistema.subprocess, "run", mock.Mock(side_effect=AssertionError("nada roda aqui")))
        ambiente = mock.patch.dict(os.environ)
        ambiente.start()
        self.addCleanup(ambiente.stop)
        os.environ.pop("XDG_DESKTOP_DIR", None)

    def trocar(self, onde, nome, por):
        troca = mock.patch.object(onde, nome, por)
        troca.start()
        self.addCleanup(troca.stop)
        return por


class Linux(ComPasta):
    def campos(self, arquivo: Path) -> dict:
        linhas = arquivo.read_text(encoding="utf-8").splitlines()
        self.assertEqual(linhas[0], "[Desktop Entry]")
        return dict(linha.split("=", 1) for linha in linhas[1:])

    def test_atalho_em_pasta_com_espaco(self):
        criado = Path(sistema.criar_atalho())
        self.assertEqual(criado, self.mesa / "Jarvis.desktop")
        self.assertEqual(criado.stat().st_mode & 0o777, 0o755)
        campos = self.campos(criado)
        self.assertEqual(shlex.split(campos["Exec"]), [str(self.casa / "python.exe"), str(self.app / "iniciar.py")])
        self.assertEqual((campos["Path"], campos["Icon"]), (str(self.app), str(self.app / "jarvis.png")))
        self.gerar.assert_called_once_with()

    def test_caracteres_que_o_exec_interpreta(self):
        for caminho, no_arquivo in (("/a b/c", '"/a b/c"'), ("/50%", '"/50%%"'), ("/$x", '"/\\\\$x"'),
                                    ('/a"b', '"/a\\\\"b"'), ("/a`b", '"/a\\\\`b"'), ("/a\\b", '"/a\\\\\\\\b"')):
            self.assertEqual(sistema._no_exec(caminho), no_arquivo, caminho)

    def test_sem_area_de_trabalho(self):
        self.mesa.rmdir()
        self.assertEqual(sistema.pasta_desktop(), self.mesa)
        with self.assertRaisesRegex(RuntimeError, "Não encontrei a área de trabalho"):
            sistema.criar_atalho()

    def test_iniciar_com_o_sistema(self):
        entrada = self.casa / ".config" / "autostart" / "jarvis.desktop"
        self.assertFalse(sistema.autostart_ligado())
        self.assertTrue(sistema.alternar_autostart("Vega\nExec=mal"))
        self.assertTrue(sistema.autostart_ligado())
        campos = self.campos(entrada)
        self.assertEqual((campos["Name"], campos["X-GNOME-Autostart-enabled"]), ("Vega Exec=mal", "true"))
        self.assertEqual(shlex.split(campos["Exec"])[1], str(self.app / "iniciar.py"))
        self.assertFalse(sistema.alternar_autostart())
        self.assertFalse(entrada.exists())


class Windows(ComPasta):
    sistema = "WINDOWS"

    def setUp(self):
        super().setUp()
        self.registro = Registro()
        modulos = mock.patch.dict(sys.modules, {"winreg": self.registro, "win32com": None, "win32com.client": None})
        modulos.start()
        self.addCleanup(modulos.stop)
        self.roteiro = ""

    def wscript(self, comando, **opcoes):
        """Cria o atalho que o roteiro pede, como o Windows Script Host faria."""
        self.assertEqual(comando[0], "wscript.exe")
        self.assertNotIn("shell", opcoes)
        bruto = Path(comando[-1]).read_bytes()
        self.assertIn(bruto[:2], (b"\xff\xfe", b"\xfe\xff"))
        self.roteiro = bruto.decode("utf-16")
        Path(self.roteiro.split('CreateShortcut("')[1].split('")')[0]).write_text("atalho")

    def com_pythonw(self):
        (self.casa / "pythonw.exe").touch()

    def test_atalho_sem_console(self):
        self.rodar.side_effect = self.wscript
        self.com_pythonw()
        self.assertEqual(sistema.criar_atalho(), str(self.mesa / "Jarvis.lnk"))
        self.assertEqual([p.name for p in self.mesa.iterdir()], ["Jarvis.lnk"])
        self.assertIn(f'sc.TargetPath = "{self.casa / "pythonw.exe"}"', self.roteiro)
        self.assertIn(f'sc.Arguments = """{self.app / "iniciar.py"}"""', self.roteiro)
        self.assertIn(f'sc.WorkingDirectory = "{self.app}"', self.roteiro)
        self.assertFalse(Path(self.rodar.call_args.args[0][-1]).exists())

    def test_sem_pythonw_vale_o_python(self):
        self.rodar.side_effect = self.wscript
        sistema.criar_atalho()
        self.assertIn(f'sc.TargetPath = "{self.casa / "python.exe"}"', self.roteiro)
        self.assertIn('python.exe,0"', self.roteiro)        # sem o ícone nosso, o do Python

    def test_atalho_que_nao_nasceu_e_erro(self):
        antigo = self.mesa / "Jarvis.lnk"
        antigo.write_text("de antes")
        for falha in (None, OSError("sem wscript"), sistema.subprocess.TimeoutExpired("wscript.exe", 15)):
            self.rodar.side_effect = falha if falha else (lambda *_a, **_k: None)
            with self.assertRaisesRegex(RuntimeError, "não deixou criar o atalho"):
                sistema.criar_atalho()
            self.assertEqual(antigo.read_text(), "de antes")

    def test_com_o_pywin32(self):
        atalho = mock.Mock()
        cliente = types.ModuleType("win32com.client")
        cliente.Dispatch = mock.Mock()
        cliente.Dispatch.return_value.CreateShortcut.return_value = atalho
        self.app.mkdir()
        configuracao.ICONE.touch()
        with mock.patch.dict(sys.modules, {"win32com": types.ModuleType("win32com"), "win32com.client": cliente}):
            sistema.criar_atalho()
        self.assertEqual((atalho.TargetPath, atalho.Arguments, atalho.IconLocation),
                         (str(self.casa / "python.exe"), f'"{self.app / "iniciar.py"}"', str(configuracao.ICONE)))
        atalho.Save.assert_called_once_with()
        self.gerar.assert_not_called()

    def test_onde_fica_a_area_de_trabalho(self):
        nuvem = self.casa / "OneDrive" / "Área de Trabalho"
        nuvem.mkdir(parents=True)
        self.trocar(plataforma, "_mesa_pelo_shell", lambda: str(self.casa / "sumiu"))
        self.trocar(plataforma, "_mesa_pelo_registro", lambda: str(nuvem))
        self.assertEqual(sistema.pasta_desktop(), nuvem)
        self.trocar(plataforma, "_mesa_pelo_registro", lambda: "")
        self.assertEqual(sistema.pasta_desktop(), self.mesa)

    def test_iniciar_com_o_sistema(self):
        self.com_pythonw()
        self.assertFalse(sistema.autostart_ligado())
        self.assertTrue(sistema.alternar_autostart())
        self.assertEqual(self.registro.valores,
                         {"JARVIS_AI": f'"{self.casa / "pythonw.exe"}" "{self.app / "iniciar.py"}"'})
        self.assertTrue(sistema.autostart_ligado())
        self.assertFalse(sistema.alternar_autostart())
        self.assertEqual(self.registro.valores, {})
        self.assertEqual({a[:2] for a in self.registro.abertas},
                         {("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run")})

    def test_registro_trancado(self):
        self.registro.OpenKey = mock.Mock(side_effect=PermissionError("negado"))
        self.assertFalse(sistema.autostart_ligado())
        with self.assertRaises(PermissionError):
            sistema.alternar_autostart()


class Mac(ComPasta):
    sistema = "MAC"

    def test_tudo_passa_pelo_aplicativo_do_mac(self):
        mac = types.ModuleType("jarvis.mac")
        mac.instalar_app = mock.Mock(return_value=["/Apps/Jarvis.app"])
        mac.entra_ao_ligar = mock.Mock(side_effect=[False, True, OSError("sem permissão")])
        mac.entrar_ao_ligar = mock.Mock()
        with mock.patch.dict(sys.modules, {"jarvis.mac": mac}):
            self.assertEqual(sistema.criar_atalho(), "/Apps/Jarvis.app")
            self.assertEqual([sistema.alternar_autostart(), sistema.alternar_autostart()], [True, False])
            self.assertFalse(sistema.autostart_ligado())
        self.assertEqual(mac.entrar_ao_ligar.call_args_list, [mock.call(True), mock.call(False)])


class Icone(unittest.TestCase):
    def test_desenha_os_dois_arquivos(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("sem Pillow")
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / "nova" / "jarvis.ico"
            self.assertTrue(sistema.gerar_icone(destino))
            self.assertEqual(destino.read_bytes()[:4], b"\0\0\1\0")
            self.assertEqual(destino.with_suffix(".png").read_bytes()[1:4], b"PNG")

    def test_o_icone_do_aplicativo(self):
        self.assertEqual(sistema.caminho_icone(), configuracao.ICONE)


if __name__ == "__main__":
    unittest.main()
