"""Abrir na janela da pessoa: que comando sai em cada sistema. Nenhum programa roda, e o registro é de mentira."""

import contextlib
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import webbrowser
from pathlib import Path
from unittest import mock

from jarvis import plataforma
from jarvis.ferramentas import navegador, navegador_instalados as instalados
from jarvis.ferramentas.navegador_enderecos import ErroDoNavegador
from jarvis.ferramentas.navegador_instalados import Padrao, Programa

LOJA = "https://loja.com"
USUARIO, MAQUINA, CLASSES = "HKEY_CURRENT_USER", "HKEY_LOCAL_MACHINE", "HKEY_CLASSES_ROOT"
ESCOLHA = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\{}\UserChoice"
MENU = r"SOFTWARE\Clients\StartMenuInternet"


class Registro(types.ModuleType):
    """O módulo winreg com as chaves dadas: {(raiz, chave): {nome do valor: texto}}."""

    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, HKEY_CLASSES_ROOT = USUARIO, MAQUINA, CLASSES

    def __init__(self):
        super().__init__("winreg")
        self.chaves: dict[tuple, dict] = {}

    @contextlib.contextmanager
    def OpenKey(self, raiz, chave):
        if not any(r == raiz and (c == chave or c.startswith(chave + "\\")) for r, c in self.chaves):
            raise FileNotFoundError(chave)
        yield raiz, chave

    def QueryValueEx(self, aberta, valor):
        try:
            return self.chaves[aberta][valor], 1
        except KeyError:
            raise FileNotFoundError(valor) from None

    def EnumKey(self, aberta, indice):
        raiz, chave = aberta
        filhas = dict.fromkeys(c[len(chave) + 1:].split("\\")[0] for r, c in self.chaves
                               if r == raiz and c.startswith(chave + "\\"))
        try:
            return list(filhas)[indice]
        except IndexError:
            raise OSError("acabou") from None


class Caso(unittest.TestCase):
    SISTEMA = "mac"

    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa = Path(pasta.name).resolve()
        self.comandos: list[list[str]] = []
        self.recusa = lambda comando: False      # o que o `open` do Mac não consegue abrir
        self.no_path: dict[str, str] = {}
        self.startfile = mock.Mock()
        self.webbrowser = mock.Mock(return_value=False)
        self.registro = Registro()
        for troca in (
                mock.patch.multiple(plataforma, WINDOWS=self.SISTEMA == "windows", MAC=self.SISTEMA == "mac",
                                    LINUX=self.SISTEMA == "linux"),
                mock.patch.object(navegador, "_estado", navegador._Estado()),
                mock.patch.object(Path, "home", lambda: self.casa),
                mock.patch.object(instalados, "_APLICATIVOS_MAC", (self.casa / "Sistema",)),
                mock.patch.object(subprocess, "run", self.rodar),
                mock.patch.object(subprocess, "Popen", self.soltar),
                mock.patch.object(shutil, "which", self.no_path.get),
                mock.patch.object(webbrowser, "open", self.webbrowser),
                mock.patch.object(os, "startfile", self.startfile, create=True),
                mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.casa / "Local"),
                                             "PROGRAMFILES": str(self.casa / "Programas")}, clear=True),
                mock.patch.dict(sys.modules, {"winreg": self.registro}),
                mock.patch("sys.stdout", io.StringIO())):
            troca.start()
            self.addCleanup(troca.stop)

    def rodar(self, comando, **opcoes):
        self.assertIsInstance(comando, list)
        self.assertFalse(opcoes.get("shell"))
        self.assertLessEqual(opcoes["timeout"], 10)
        self.comandos.append(comando)
        return subprocess.CompletedProcess(comando, int(self.recusa(comando)), "", "")

    def soltar(self, comando, **opcoes):
        self.assertIsInstance(comando, list)
        self.assertFalse(opcoes.get("shell"))
        self.comandos.append(comando)
        return mock.Mock()

    def usar(self, acao, **parametros):
        return json.loads(navegador.usar({"action": acao, **parametros}))

    def programa(self, *partes) -> str:
        caminho = self.casa.joinpath(*partes)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.touch()
        return str(caminho)

    def recusados_nao_abrem(self):
        for ruim in ("file:///x", "javascript:alert(1)", "mailto:a@b.com", "ms-settings://x", "--opcao=x://y",
                     "\\\\servidor\\x"):
            with self.subTest(ruim):
                self.assertFalse(self.usar("go_to", url=ruim, browser="chrome")["ok"])
                self.assertFalse(self.usar("go_to", url=ruim)["ok"])
        self.assertEqual(self.comandos, [])
        self.startfile.assert_not_called()
        self.webbrowser.assert_not_called()


class Nomes(unittest.TestCase):
    def test_nomes_comerciais(self):
        for dito, nome in {"Google Chrome": "chrome", " CHROME ": "chrome", "Microsoft Edge": "edge", "MS Edge": "edge",
                           "msedge": "edge", "Mozilla Firefox": "firefox", "opera gx": "operagx", "Opera-GX": "operagx",
                           "opera_gx": "operagx", "opera": "opera", "Brave Browser": "brave", "netscape": "",
                           "": ""}.items():
            with self.subTest(dito):
                self.assertEqual(instalados.identificar(dito), nome)

    def test_pedaco_do_registro(self):
        for registro, nome in {"ChromeHTML": "chrome", "MSEdgeHTM": "edge", "FirefoxURL-308046B0": "firefox",
                               "OperaStable": "opera", "OperaGXStable": "operagx", "BraveHTML": "brave",
                               "VivaldiHTM.X": "vivaldi", "google-chrome.desktop": "chrome", "ArcHTML": ""}.items():
            with self.subTest(registro):
                self.assertEqual(instalados._pelo_pedaco(registro), nome)


class NoMac(Caso):
    def setUp(self):
        super().setUp()
        self.de_sempre = Padrao("safari", "/Sistema/Safari.app")
        troca = mock.patch.object(instalados, "_padrao_mac", lambda: self.de_sempre)
        troca.start()
        self.addCleanup(troca.stop)

    def aplicativo(self, nome, executavel="Programa", pasta="Sistema", ficha=None) -> Path:
        dentro = self.casa / pasta / f"{nome}.app" / "Contents"
        (dentro / "MacOS").mkdir(parents=True)
        (dentro / "MacOS" / executavel).touch()
        (dentro / "MacOS" / "Ajudante").touch()
        (dentro / "Info.plist").write_bytes(ficha or plistlib.dumps({"CFBundleExecutable": executavel}))
        return dentro / "MacOS" / executavel

    def test_padrao_com_endereco(self):
        r = self.usar("go_to", url="instagram")
        self.assertEqual(self.comandos, [["open", "https://instagram.com"]])
        self.assertEqual((r["ok"], r["janela"], r["navegador"]), (True, "usuario", "safari"))

    def test_recusados(self):
        self.recusados_nao_abrem()

    def test_sem_endereco_abre_o_aplicativo(self):
        self.usar("go_to")
        self.assertEqual(self.comandos, [["open", "-a", "/Sistema/Safari.app"]])

    def test_navegador_dito(self):
        self.usar("go_to", url=LOJA, browser="Google Chrome")
        self.assertEqual(self.comandos, [["open", "-a", "Google Chrome", LOJA]])

    def test_dito_mas_ausente(self):
        self.recusa = lambda comando: "Vivaldi" in comando
        r = self.usar("go_to", url=LOJA, browser="vivaldi")
        self.assertEqual(self.comandos[-1], ["open", LOJA])
        self.assertEqual((r["ok"], r["navegador"]), (True, "safari"))
        self.assertIn("Vivaldi", r["detalhe"])

    def test_anonima(self):
        self.assertTrue(self.usar("go_to", url=LOJA, incognito=True, browser="chrome")["ok"])
        self.assertEqual(self.comandos, [["open", "-na", "Google Chrome", "--args", "--incognito", LOJA]])
        self.assertEqual(navegador._estado.lembrado, "")

    def test_anonima_onde_nao_da(self):
        for pedido in ({"browser": "safari"}, {"browser": "comet"}, {}):
            self.assertFalse(self.usar("go_to", url=LOJA, incognito=True, **pedido)["ok"])
        self.de_sempre = Padrao("", "/Aplicativos/Arc.app")
        self.assertFalse(self.usar("go_to", url=LOJA, incognito=True)["ok"])
        self.assertEqual(self.comandos, [])

    def test_padrao_fora_da_tabela(self):
        self.de_sempre = Padrao("", "/Aplicativos/Arc.app")
        r = self.usar("go_to")
        self.assertEqual(self.comandos, [["open", "-a", "/Aplicativos/Arc.app"]])
        self.assertTrue(r["ok"])
        self.assertNotIn("navegador", r)

    def test_open_falhou_tenta_o_webbrowser(self):
        self.recusa = lambda comando: True
        self.assertFalse(self.usar("go_to", url=LOJA)["ok"])
        self.webbrowser.assert_called_once_with(LOJA)
        self.webbrowser.return_value = True
        self.assertTrue(self.usar("go_to", url=LOJA)["ok"])

    def test_nenhum_navegador(self):
        self.recusa = lambda comando: True
        r = self.usar("go_to")
        self.assertFalse(r["ok"])
        self.assertIn(["open", "-a", "Google Chrome"], self.comandos)
        self.assertEqual(navegador._estado.lembrado, "")

    def test_switch_nao_abre_nada(self):
        self.aplicativo("Firefox")
        self.assertTrue(self.usar("switch", browser="firefox")["ok"])
        self.assertFalse(self.usar("switch", browser="vivaldi")["ok"])
        self.assertEqual(self.comandos, [])
        self.usar("go_to", url=LOJA)
        self.assertEqual(self.comandos, [["open", "-a", "Firefox", LOJA]])

    def test_controlar_usa_o_executavel_da_ficha(self):
        chrome = self.aplicativo("Google Chrome", "Google Chrome")
        brave = self.aplicativo("Brave Browser", "Brave Browser", pasta="Applications")
        for pedido in ("chrome", "comet", "firefox", "safari", "vivaldi", ""):
            with self.subTest(pedido):
                self.assertEqual(instalados.para_controlar(pedido), Programa("chrome", "chrome", str(chrome)))
        self.assertEqual(instalados.para_controlar("brave"), Programa("brave", "", str(brave)))

    def test_controlar_sem_chrome(self):
        self.assertEqual(instalados.para_controlar("safari"), Programa("chromium"))
        edge = self.aplicativo("Microsoft Edge")
        self.assertEqual(instalados.para_controlar("safari"), Programa("edge", "msedge", str(edge)))

    def test_ficha_estragada_vale_como_ausente(self):
        self.aplicativo("Google Chrome", ficha=b"<plist><dict>")
        self.assertEqual(instalados.para_controlar("chrome"), Programa("chromium"))


class PadraoDoMac(unittest.TestCase):
    def descobrir(self, caminho):
        endereco = caminho and mock.Mock(path=lambda: caminho)
        espaco = mock.Mock()
        espaco.sharedWorkspace().URLForApplicationToOpenURL_.return_value = endereco
        with mock.patch.dict(sys.modules, {"AppKit": types.SimpleNamespace(NSWorkspace=espaco),
                                           "Foundation": types.SimpleNamespace(NSURL=mock.Mock())}):
            return instalados._padrao_mac()

    def test_o_que_o_sistema_diz(self):
        self.assertEqual(self.descobrir("/Applications/Google Chrome.app"),
                         Padrao("chrome", "/Applications/Google Chrome.app"))
        self.assertEqual(self.descobrir("/Applications/Arc.app"), Padrao("", "/Applications/Arc.app"))
        self.assertEqual(self.descobrir(None), Padrao("safari", ""))

    def test_sem_pyobjc(self):
        with mock.patch.dict(sys.modules, {"AppKit": None}):
            self.assertEqual(instalados._padrao_mac(), Padrao("safari", ""))


class NoWindows(Caso):
    SISTEMA = "windows"

    def padrao(self, prog_id, linha, protocolo="https"):
        self.registro.chaves[USUARIO, ESCOLHA.format(protocolo)] = {"ProgId": prog_id}
        self.registro.chaves[CLASSES, rf"{prog_id}\shell\open\command"] = {"": linha}

    def test_recusados(self):
        self.programa("Local", "x")
        self.no_path["chrome.exe"] = self.programa("Chrome", "chrome.exe")
        self.recusados_nao_abrem()

    def test_padrao_com_endereco(self):
        r = self.usar("go_to", url=LOJA)
        self.startfile.assert_called_once_with(LOJA)
        self.assertTrue(r["ok"])

    def test_startfile_falhou(self):
        self.startfile.side_effect = OSError
        self.webbrowser.return_value = True
        self.assertTrue(self.usar("go_to", url=LOJA)["ok"])
        self.webbrowser.assert_called_once_with(LOJA)

    def test_comet_so_na_pasta_do_perplexity(self):
        comet = self.programa("Local", "Perplexity", "Comet", "Application", "comet.exe")
        r = self.usar("go_to", url=LOJA, browser="comet")
        self.assertEqual(self.comandos, [[comet, LOJA]])
        self.assertEqual(r["navegador"], "comet")

    def test_padrao_desconhecido_roda_so_o_programa(self):
        arc = self.programa("Meu Arc", "Arc.exe")
        self.padrao("ArcHTML.1", f'"{arc}" --single-argument %1')
        self.assertTrue(self.usar("new_tab")["ok"])
        self.assertEqual(self.comandos, [[arc]])

    def test_padrao_pelo_http_quando_o_https_nao_serve(self):
        self.padrao("SumiuHTML", '"C:\\nao\\existe.exe" %1')
        brave = self.programa("Brave", "brave.exe")
        self.padrao("BraveHTML", f"{brave} --x %1", "http")
        self.assertEqual(instalados.padrao(), Padrao("brave", brave))

    def test_sem_registro_e_chrome(self):
        self.assertEqual(instalados.padrao(), Padrao("chrome", ""))

    def test_padrao_nao_se_passa_pelo_pedido(self):
        chrome = self.programa("Chrome", "chrome.exe")
        self.padrao("ChromeHTML", f'"{chrome}" %1')
        self.assertEqual(instalados.achar("brave"), "")
        self.assertEqual(instalados.achar("chrome"), chrome)
        r = self.usar("go_to", url=LOJA, browser="brave")
        self.assertEqual((r["navegador"], self.comandos), ("chrome", []))
        self.startfile.assert_called_once_with(LOJA)
        self.assertIn("Não achei o Brave", r["detalhe"])

    def test_opera_e_opera_gx(self):
        gx = self.programa("Local", "Programs", "Opera GX", "opera.exe")
        self.no_path["opera.exe"] = gx
        self.assertEqual((instalados.achar("opera"), instalados.achar("operagx")), ("", gx))
        comum = self.programa("Local", "Programs", "Opera", "opera.exe")
        self.no_path["opera.exe"] = comum
        self.assertEqual((instalados.achar("opera"), instalados.achar("operagx")), (comum, gx))
        self.usar("go_to", url=LOJA, browser="Opera GX", incognito=True)
        self.assertEqual(self.comandos, [[gx, "--private", LOJA]])

    def test_registro_com_nome_que_nao_e_o_do_programa(self):
        firefox = self.programa("Raposa", "firefox.exe")
        vivaldi = self.programa("V", "vivaldi.exe")
        self.registro.chaves[MAQUINA, rf"{MENU}\Google Chrome\shell\open\command"] = {"": '"C:\\sumiu\\chrome.exe"'}
        self.registro.chaves[MAQUINA, rf"{MENU}\Firefox-308046B0\shell\open\command"] = {"": f'"{firefox}"'}
        self.registro.chaves[USUARIO, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\vivaldi.exe"] = {"": vivaldi}
        self.assertEqual([instalados.achar(n) for n in ("firefox", "vivaldi", "chrome", "safari")],
                         [firefox, vivaldi, "", ""])

    def test_controlar_com_padrao_desconhecido(self):
        chrome = self.programa("Chrome", "chrome.exe")
        self.no_path["chrome.exe"] = chrome
        self.assertEqual(instalados.para_controlar(""), Programa("chrome", "chrome", chrome))


class NoLinux(Caso):
    SISTEMA = "linux"

    def test_ausente_vai_para_o_xdg_open(self):
        r = self.usar("go_to", url=LOJA, browser="vivaldi")
        self.assertEqual(self.comandos[-1], ["xdg-open", LOJA])
        self.assertIn("Não achei o Vivaldi", r["detalhe"])

    def test_firefox_anonimo(self):
        self.no_path["firefox"] = "/usr/bin/firefox"
        self.usar("search", query="x", browser="firefox", incognito=True)
        self.assertEqual(self.comandos, [["/usr/bin/firefox", "-private-window", "https://www.google.com/search?q=x"]])

    def test_padrao(self):
        def resposta(saida):
            return mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, saida))
        for saida, nome in (("brave-browser.desktop\n", "brave"), ("outro.desktop", "chrome"), ("", "chrome")):
            with resposta(saida):
                self.assertEqual(instalados.padrao(), Padrao(nome, ""))
        with mock.patch.object(subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(instalados.padrao(), Padrao("chrome", ""))

    def test_nenhum(self):
        with self.assertRaises(ErroDoNavegador):
            instalados.abrir("", "")


if __name__ == "__main__":
    unittest.main()
