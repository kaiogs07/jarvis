"""open_app com a lista de programas, os processos e as janelas de mentira: nenhum programa é aberto."""

import contextlib
import io
import json
import plistlib
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis.ferramentas import abrir_app  # noqa: E402
from jarvis.nucleo import preferencias  # noqa: E402

INSTALADOS = ("Google Chrome", "Chrome Remote Desktop", "Visual Studio Code", "Xcode", "Adobe Photoshop 2025",
              "Adobe Photoshop 2026", "WordPad", "Microsoft Word", "GitHub Desktop", "Spotify", "Desinstalar Spotify")


class Base(unittest.TestCase):
    def setUp(self):
        self.rodados, self.soltos, self.abertos = [], [], []       # subprocess.run, Popen e plataforma.abrir
        self.processos, self.janelas, self.na_frente, self.ao_abrir = [], [], None, None
        self.codigo, self.relogio, self.leituras, self.achados = 0, 1000.0, 0, {}
        self.lista = [self.programa(nome) for nome in INSTALADOS]
        self.por(abrir_app, "_lista", [])
        self.por(abrir_app, "_feita_em", None)
        self.por(abrir_app.time, "monotonic", lambda: self.relogio)
        self.por(abrir_app.time, "sleep", self.passar)
        self.por(abrir_app.subprocess, "run", self.rodar)
        self.por(abrir_app.subprocess, "Popen", self.soltar)
        self.por(abrir_app.plataforma, "abrir", self.pedir)
        self.por(abrir_app.plataforma, "achar_programa", self.achados.get)
        self.por(abrir_app.janelas, "abertas", lambda: list(self.janelas))
        self.por(abrir_app.janelas, "frente", lambda: self.na_frente)
        self.por(abrir_app.janelas, "trazer", lambda j, espera=0.5: self.soltos.append(("trazer", j["id"])) or True)
        self.por(preferencias, "nome_assistente", lambda: "Sexta-Feira")
        psutil = types.SimpleNamespace(process_iter=lambda campos: [types.SimpleNamespace(info=p) for p in self.processos])
        self.trocar(sys.modules, psutil=psutil)
        self.sistema("MAC")
        for leitor in ("_do_mac", "_do_windows", "_do_linux"):
            self.por(abrir_app, leitor, self.ler)
        console = contextlib.redirect_stdout(io.StringIO())
        console.__enter__()
        self.addCleanup(console.__exit__, None, None, None)

    def por(self, onde, nome, valor, **opcoes):
        troca = mock.patch.object(onde, nome, valor, **opcoes)
        troca.start()
        self.addCleanup(troca.stop)

    def trocar(self, dicionario, **valores):
        troca = mock.patch.dict(dicionario, valores)
        troca.start()
        self.addCleanup(troca.stop)

    def sistema(self, nome):
        for outro in ("WINDOWS", "MAC", "LINUX"):
            self.por(abrir_app.plataforma, outro, outro == nome)
        self.por(abrir_app.plataforma, "NOME", {"WINDOWS": "Windows", "MAC": "macOS", "LINUX": "Linux"}[nome])

    @staticmethod
    def programa(nome, *outros):
        return abrir_app.Programa((nome, *outros), ("open", f"/Applications/{nome}.app"), pacote=f"/Applications/{nome}.app",
                                  processos=abrir_app._nomes_de_processo(nome))

    def ler(self):
        self.leituras += 1
        return iter(self.lista)

    def passar(self, segundos):
        self.relogio += segundos

    def _aparece(self):
        if self.ao_abrir:
            self.ao_abrir()

    def rodar(self, comando, **opcoes):
        self.conferir(comando, opcoes)
        self.rodados.append(comando)
        self._aparece()
        return types.SimpleNamespace(returncode=self.codigo, stdout="", stderr="")

    def soltar(self, comando, **opcoes):
        self.conferir(comando, opcoes)
        self.soltos.append(comando)
        self._aparece()

    def pedir(self, alvo):
        self.abertos.append(alvo)
        self._aparece()

    def conferir(self, comando, opcoes):
        self.assertIsInstance(comando, list)
        self.assertFalse(opcoes.get("shell"))
        self.assertNotIn(subprocess.PIPE, opcoes.values())

    def usar(self, nome):
        resposta = json.loads(abrir_app.ferramenta({"app_name": nome}))
        self.assertTrue(resposta["detalhe"].strip())
        return resposta

    def abriu(self, pedido, nome):
        self.rodados.clear()
        self.processos.clear()
        self.ao_abrir = lambda: self.processos.append({"name": "x", "exe": f"/Applications/{nome}.app/Contents/MacOS/x"})
        resposta = self.usar(pedido)
        self.assertEqual((resposta["ok"], resposta.get("situacao"), resposta.get("app")), (True, "aberto", nome), pedido)
        self.assertEqual(self.rodados, [["open", f"/Applications/{nome}.app"]])

    def nada(self, pedido, trecho=""):
        resposta = self.usar(pedido)
        self.assertFalse(resposta["ok"], resposta)
        self.assertIn(trecho, resposta["detalhe"])
        self.assertEqual((self.rodados, self.soltos, self.abertos), ([], [], []))
        return resposta


class Achar(Base):
    def test_51_a_54_cada_pedido_acha_o_seu(self):
        for pedido, nome in (
                ("chrome", "Google Chrome"), ("Chrome Remote Desktop", "Chrome Remote Desktop"), ("xcode", "Xcode"),
                ("wordpad", "WordPad"), ("github desktop", "GitHub Desktop"), ("vscode", "Visual Studio Code"),
                ("VS Code", "Visual Studio Code"), ("photoshop", "Adobe Photoshop 2026"), ("spotfy", "Spotify"),
                ("photoshop 2025", "Adobe Photoshop 2025"), ("word", "Microsoft Word"),
                ("o aplicativo Spotify", "Spotify"), ("“Spotify.app”", "Spotify"), ("o jogo xcode", "Xcode"),
                ("Xcode.exe", "Xcode")):
            self.abriu(pedido, nome)

    def test_54_desinstalador_nunca(self):
        self.assertNotIn("Desinstalar Spotify", self.nada("desinstalar spotify", "Não achei").get("opcoes", []))

    def test_55_letra_solta(self):
        self.nada("a")

    def test_57_nada_vira_comando(self):
        for pedido in ("notepad.exe & calc", 'x" ; rm', "$(rm)"):
            self.nada(pedido)
        for pedido in ("ms-msdt:/id", "file:///etc/hosts", "/bin/sh", r"C:\x.exe", "steam:", "javascript:alert"):
            self.nada(pedido, "pelo nome")

    def test_nome_com_dois_pontos_nao_e_comando(self):
        self.lista.append(self.programa("Halo Infinite"))
        self.abriu("Halo: Infinite", "Halo Infinite")

    def test_65_pedido_ruim(self):
        for pedido in (None, "", "  ", '""'):
            self.nada(pedido, "Qual programa")
        for pedido in ("x" * 500, "chrome\nrm"):
            self.nada(pedido, "grande demais")
        self.assertFalse(json.loads(abrir_app.ferramenta(None))["ok"])

    def test_66_o_proprio_jarvis(self):
        for pedido in ("Sexta-Feira", "jarvis"):
            self.assertEqual(self.usar(pedido)["situacao"], "ja_estava_aberto")
        self.assertEqual((self.rodados, self.abertos), ([], []))

    def test_63_inexistente_com_parecidos(self):
        resposta = self.nada("photo editor", "Não achei")
        self.assertLessEqual(len(resposta.get("opcoes", [])), 5)
        self.assertIn("Adobe Photoshop 2026", self.nada("adobe premiere")["opcoes"])

    def test_empate_entre_programas_diferentes(self):
        self.lista += [self.programa("Nota Fiscal"), self.programa("Nota Rápida")]
        self.assertEqual(self.nada("nota", "Qual deles")["opcoes"], ["Nota Fiscal", "Nota Rápida"])

    def test_67_notepad_mais_mais(self):
        self.nada("notepad++", "só existe no Windows")
        self.sistema("WINDOWS")
        self.nada("notepad++", "Não achei")
        self.sistema("MAC")
        self.lista.append(self.programa("Notepad++"))
        self.passar(601)
        self.abriu("notepad++", "Notepad++")

    def test_68_programa_com_nome_de_site(self):
        self.lista += [self.programa("zoom.us"), self.programa("Paint.NET")]
        self.abriu("zoom.us", "zoom.us")
        self.abriu("paint.net", "Paint.NET")
        self.rodados.clear()
        resposta = self.usar("globo.com")
        self.assertEqual((self.abertos, resposta["situacao"], self.rodados), (["https://globo.com"], "site", []))

    def test_69_caractere_invisivel_no_nome(self):
        self.lista.append(self.programa("\u200eWhatsApp"))
        self.abriu("whatsapp", "\u200eWhatsApp")
        self.abriu("zap", "\u200eWhatsApp")

    def test_58_servico_com_site(self):
        resposta = self.usar("Netflix")
        self.assertEqual((self.abertos, resposta["situacao"], resposta["ok"]), (["https://www.netflix.com"], "site", True))
        self.assertIn("não está instalado", resposta["detalhe"])

    def test_servico_conhecido_nao_e_erro_de_grafia(self):
        self.lista.append(self.programa("Mail"))
        self.assertEqual((self.usar("gmail")["situacao"], self.abertos, self.rodados),
                         ("site", ["https://mail.google.com"], []))
        self.abriu("mail", "Mail")

    def test_parecidos_so_pelo_nome_que_aparece(self):
        self.lista = [self.programa("Casa", "Home"), self.programa("Croma")]
        self.assertEqual(self.nada("chrome", "Não achei")["opcoes"], ["Croma"])

    def test_59_endereco(self):
        self.assertEqual(self.usar("https://exemplo.com")["situacao"], "site")
        self.assertEqual(self.abertos, ["https://exemplo.com"])

    def test_70_word_no_linux(self):
        self.sistema("LINUX")
        self.lista = [self.programa("LibreOffice Writer"), self.programa("LibreOffice Calc")]
        self.assertEqual(self.nada("word", "Linux")["opcoes"], ["LibreOffice Writer"])
        self.assertNotIn("opcoes", self.nada("powerpoint", "Linux"))

    def test_programa_de_outro_sistema(self):
        self.sistema("WINDOWS")
        self.nada("safari", "só existe no macOS")

    def test_64_lista_refeita_uma_vez(self):
        self.nada("figma")
        self.assertEqual(self.leituras, 1)
        self.lista.append(self.programa("Figma"))
        self.nada("figma")                         # a lista ainda é de agora há pouco
        self.assertEqual(self.leituras, 1)
        self.passar(120)
        self.abriu("figma", "Figma")
        self.assertEqual(self.leituras, 2)

    def test_leitura_que_falha_mantem_a_lista(self):
        self.abriu("xcode", "Xcode")
        self.por(abrir_app, "_do_mac", mock.Mock(side_effect=ValueError("JSON ruim")))
        self.passar(700)
        self.abriu("xcode", "Xcode")


class Abrir(Base):
    def test_60_ja_estava_aberto(self):
        self.processos = [{"name": "Xcode", "exe": "/Applications/Xcode.app/Contents/MacOS/Xcode"}]
        resposta = self.usar("xcode")
        self.assertEqual((resposta["situacao"], self.rodados), ("ja_estava_aberto", [["open", "/Applications/Xcode.app"]]))
        self.assertNotIn("frente", resposta["detalhe"])
        self.ao_abrir = lambda: setattr(self, "na_frente", {"id": 5, "pid": 3, "programa": "Xcode", "titulo": "App"})
        self.assertIn("veio para a frente", self.usar("xcode")["detalhe"])

    def test_ajudante_do_mesmo_pacote_nao_conta(self):
        self.processos = [{"name": "h", "exe": "/Applications/Xcode.app/Contents/Library/Ajudante.app/Contents/MacOS/h"}]
        self.assertEqual(self.usar("xcode")["situacao"], "abrindo")

    def test_61_o_sistema_aceita_e_nada_aparece(self):
        resposta = self.usar("xcode")
        self.assertEqual((resposta["ok"], resposta["situacao"]), (True, "abrindo"))
        self.assertNotIn("Abri ", resposta["detalhe"])
        self.assertGreaterEqual(self.relogio, 1008)

    def test_62_o_sistema_recusa(self):
        self.codigo = 1
        resposta = self.usar("xcode")
        self.assertEqual((resposta["ok"], resposta["situacao"]), (False, "falhou"))

    def test_demora_para_entregar(self):
        self.por(abrir_app.subprocess, "run", mock.Mock(side_effect=subprocess.TimeoutExpired("open", 8)))
        self.assertEqual(self.usar("xcode")["situacao"], "falhou")

    def test_windows_pela_lista_do_sistema(self):
        self.sistema("WINDOWS")
        self.lista = [abrir_app.Programa(("Word",), ("explorer.exe", r"shell:AppsFolder\Microsoft.Office.WINWORD.EXE.15"),
                                         processos=abrir_app._nomes_de_processo("Word", "WINWORD"))]
        self.ao_abrir = lambda: self.processos.append({"name": "WINWORD.EXE", "exe": None})
        self.assertEqual(self.usar("word")["situacao"], "aberto")
        self.assertEqual(self.soltos, [["explorer.exe", r"shell:AppsFolder\Microsoft.Office.WINWORD.EXE.15"]])

    def test_windows_traz_a_janela_que_ja_havia(self):
        self.sistema("WINDOWS")
        self.lista = [abrir_app.Programa(("Word",), ("explorer.exe", "x"), processos=frozenset({"word", "winword"}))]
        self.janelas = [{"id": 4, "pid": 9, "programa": "WINWORD", "titulo": "Carta - Word", "minimizada": True}]
        resposta = self.usar("word")
        self.assertEqual((resposta["situacao"], self.soltos), ("ja_estava_aberto", [("trazer", 4)]))
        self.assertIn("veio para a frente", resposta["detalhe"])

    def test_programa_da_loja_pelo_fim_do_titulo(self):
        self.sistema("WINDOWS")
        self.ao_abrir = lambda: self.janelas.append({"id": 4, "pid": 9, "programa": "", "titulo": "Calculadora",
                                                     "minimizada": False})
        self.assertEqual(self.usar("calculadora")["situacao"], "aberto")

    def test_explorador_so_conta_janela(self):
        self.sistema("WINDOWS")
        self.processos = [{"name": "explorer.exe", "exe": "x"}]
        self.assertEqual(self.usar("arquivos")["situacao"], "abrindo")
        self.assertEqual(self.soltos, [["explorer.exe"]])
        self.ao_abrir = lambda: self.janelas.append({"id": 4, "pid": 9, "programa": "explorer", "titulo": "Casa",
                                                     "minimizada": False})
        self.assertEqual(self.usar("explorador de arquivos")["situacao"], "aberto")

    def test_console_escondido_de_outro_programa_nao_conta(self):
        self.sistema("WINDOWS")
        self.processos = [{"name": "powershell.exe", "exe": "x"}]
        self.ao_abrir = lambda: self.janelas.append({"id": 4, "pid": 9, "programa": "WindowsTerminal",
                                                     "titulo": "Windows PowerShell", "minimizada": False})
        self.assertEqual(self.usar("powershell")["situacao"], "aberto")
        self.assertEqual(self.soltos, [["powershell.exe"]])

    def test_console_no_terminal_do_windows_11_traz_o_caminho_no_titulo(self):
        self.sistema("WINDOWS")
        for dito, titulo in (("cmd", r"C:\WINDOWS\SYSTEM32\cmd.exe"),
                             ("powershell", r"C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe")):
            with self.subTest(dito):
                self.janelas = []
                self.ao_abrir = lambda titulo=titulo: self.janelas.append(
                    {"id": 4, "pid": 9, "programa": "WindowsTerminal", "titulo": titulo, "minimizada": False})
                self.assertEqual(self.usar(dito)["situacao"], "aberto")

    def test_caminho_no_titulo_so_vale_para_console(self):
        janela = {"id": 4, "pid": 9, "programa": "WindowsTerminal", "titulo": r"C:\WINDOWS\SYSTEM32\cmd.exe", "minimizada": False}
        self.assertFalse(abrir_app._e_dele(abrir_app.Programa(("X",), ("x",), processos=frozenset({"cmd"})), janela))
        self.assertFalse(abrir_app._e_dele(abrir_app.Programa(("PowerShell",), ("x",), processos=frozenset({"powershell"}),
                                                              console=True), janela))

    def test_linux_pelo_atalho(self):
        self.sistema("LINUX")
        self.lista = [abrir_app.Programa(("GIMP",), ("gtk-launch", "org.gimp.GIMP"), alvo="/usr/share/x/org.gimp.GIMP.desktop",
                                         processos=frozenset({"gimp"}))]
        self.codigo = 1
        self.assertEqual(self.usar("gimp")["situacao"], "falhou")
        self.assertEqual(self.rodados, [["gtk-launch", "org.gimp.GIMP"], ["gio", "launch", "/usr/share/x/org.gimp.GIMP.desktop"]])

    def test_registro_so_com_o_nome(self):
        linhas = []
        abrir_app.ferramenta({"app_name": "xcode"}, player=types.SimpleNamespace(write_log=linhas.append))
        self.assertEqual(linhas, ["SYS: abrir programa: xcode"])

    def test_abrir_devolve_o_mesmo_dicionario(self):
        self.assertEqual(abrir_app.abrir("https://exemplo.com")["situacao"], "site")
        self.assertEqual(abrir_app.abrir("")["ok"], False)
        self.por(abrir_app, "_procurar", mock.Mock(side_effect=RuntimeError("x")))
        self.assertEqual(abrir_app.abrir("xcode")["situacao"], "falhou")


class Genericos(Base):
    def test_56_windows(self):
        self.sistema("WINDOWS")
        self.achados["wt"] = "wt.exe"
        for pedido, comando in (("calculadora", ["calc.exe"]), ("Bloco de Notas", ["notepad.exe"]),
                                ("terminal", ["wt.exe"]), ("cmd", ["cmd.exe"]), ("PowerShell", ["powershell.exe"])):
            self.soltos.clear()
            self.assertTrue(self.usar(pedido)["ok"])
            self.assertEqual(self.soltos, [comando])
        self.achados.clear()
        self.soltos.clear()
        self.usar("terminal")
        self.assertEqual(self.soltos, [["powershell.exe"]])
        for pedido, alvo in (("Configurações", "ms-settings:"), ("gerenciador de tarefas", "taskmgr.exe")):
            self.usar(pedido)
            self.assertEqual(self.abertos[-1], alvo)

    def test_56_mac(self):
        self.por(abrir_app, "_pacote_de", lambda numero: f"/System/Applications/{numero}.app")
        self.por(abrir_app, "_nome_mostrado", lambda pacote: "Nome do Mac")
        for pedido, numero in (("calculadora", "com.apple.calculator"), ("bloco de notas", "com.apple.TextEdit"),
                               ("ajustes", "com.apple.systempreferences"), ("prompt", "com.apple.Terminal"),
                               ("monitor de atividade", "com.apple.ActivityMonitor")):
            self.assertEqual(self.usar(pedido)["app"], "Nome do Mac")
            self.assertEqual(self.rodados[-1], ["open", "-b", numero])
        self.na_frente = {"id": 5, "pid": 3, "programa": "Finder", "titulo": "Casa"}
        self.assertEqual(self.usar("arquivos")["situacao"], "aberto")
        self.assertEqual(self.rodados[-1], ["open", str(Path.home())])

    def test_56_linux(self):
        self.sistema("LINUX")
        self.nada("calculadora", "Não achei")
        self.achados.update({"kcalc": "/usr/bin/kcalc", "gedit": "/usr/bin/gedit", "systemsettings": "/usr/bin/systemsettings"})
        for pedido, programa in (("calculadora", "kcalc"), ("bloco de notas", "gedit"), ("configurações", "systemsettings")):
            self.usar(pedido)
            self.assertEqual(self.soltos[-1], [f"/usr/bin/{programa}"])
        self.usar("arquivos")
        self.assertEqual(self.abertos, [str(Path.home())])

    def test_terminal_do_linux_pelas_categorias(self):
        self.sistema("LINUX")
        with tempfile.TemporaryDirectory() as pasta:
            atalho = Path(pasta) / "kitty.desktop"
            atalho.write_text("[Desktop Entry]\nName=kitty\nCategories=System;TerminalEmulator;\n", encoding="utf-8")
            self.lista = [abrir_app.Programa(("kitty",), ("gtk-launch", "kitty"), alvo=str(atalho))]
            self.usar("terminal")
        self.assertEqual(self.rodados[0], ["gtk-launch", "kitty"])

    def test_navegador(self):
        self.usar("navegador")
        self.assertEqual(self.abertos, ["https://www.google.com"])


class ListaDoSistema(unittest.TestCase):
    """Cada leitor com a saída do sistema simulada."""

    def test_windows(self):
        itens = [{"Name": "Calculadora", "AppID": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"},
                 {"Name": "Photoshop", "AppID": r"{6D809377-6AF0-444B-8957-A3773F02200E}\Adobe\Photoshop.exe"},
                 {"Name": "Discord", "AppID": "com.squirrel.Discord.Discord"},
                 {"Name": "Site do jogo", "AppID": "https://exemplo.com"}]
        with mock.patch.object(abrir_app, "rodar", lambda comando, prazo: json.dumps(itens)):
            achados = list(abrir_app._do_windows())
        self.assertEqual([p.nomes[0] for p in achados], ["Calculadora", "Photoshop", "Discord"])
        self.assertEqual(achados[1].comando, ("explorer.exe", "shell:AppsFolder\\" + itens[1]["AppID"]))
        self.assertIn("photoshop", achados[1].processos)
        self.assertIn("discord", achados[2].processos)
        for saida in (None, "", json.dumps(itens[0])):
            with mock.patch.object(abrir_app, "rodar", lambda comando, prazo, saida=saida: saida):
                self.assertEqual(len(list(abrir_app._do_windows())), 1 if saida else 0)

    def test_windows_pergunta_direto_antes_do_powershell(self):
        itens = [types.SimpleNamespace(Name="Spotify", Path="Spotify.Spotify!App"), types.SimpleNamespace(Name="Site", Path="https://x")]
        pasta = types.SimpleNamespace(Items=lambda: types.SimpleNamespace(Count=len(itens), Item=itens.__getitem__))
        feitos = []
        sistema = types.SimpleNamespace(NameSpace=lambda lugar: feitos.append(lugar) or pasta)
        comtypes = types.SimpleNamespace(CoInitialize=lambda: feitos.append("liga"), CoUninitialize=lambda: feitos.append("desliga"))
        cliente = types.SimpleNamespace(CreateObject=lambda nome, dynamic: feitos.append(nome) or sistema)
        with mock.patch.dict(sys.modules, {"comtypes": comtypes, "comtypes.client": cliente}), \
                mock.patch.object(abrir_app, "rodar", side_effect=AssertionError("não precisava do PowerShell")):
            achados = list(abrir_app._do_windows())
        self.assertEqual([p.comando for p in achados], [("explorer.exe", "shell:AppsFolder\\Spotify.Spotify!App")])
        self.assertEqual(feitos, ["liga", "Shell.Application", "shell:AppsFolder", "desliga"])

    def test_windows_sem_nenhuma_lista_usa_os_atalhos(self):
        with tempfile.TemporaryDirectory() as pasta:
            menu = Path(pasta) / "Microsoft/Windows/Start Menu/Programs/Adobe"
            menu.mkdir(parents=True)
            (menu / "Photoshop.lnk").touch()
            (menu / "desktop.ini").touch()
            with mock.patch.dict(abrir_app.os.environ, {"APPDATA": pasta, "PROGRAMDATA": ""}), \
                    mock.patch.object(abrir_app, "rodar", lambda comando, prazo: None), \
                    contextlib.redirect_stdout(io.StringIO()):
                achados = list(abrir_app._do_windows())
        self.assertEqual([(p.nomes, p.comando, Path(p.alvo).name) for p in achados], [(("Photoshop",), (), "Photoshop.lnk")])

    def test_windows_marca_no_comeco_do_texto(self):
        with mock.patch.object(abrir_app, "rodar", lambda comando, prazo: '\ufeff[{"Name": "Word", "AppID": "w"}]'):
            self.assertEqual([p.nomes[0] for p in abrir_app._do_windows()], ["Word"])

    def test_mac_ate_duas_pastas(self):
        with tempfile.TemporaryDirectory() as pasta:
            casa = Path(pasta)
            for caminho in ("Um.app/Contents/Dentro.app", "Suite/Dois.app", "Suite/Mais/Tres.app", "Suite/Mais/La/Quatro.app",
                            ".Oculto.app"):
                (casa / "Applications" / caminho).mkdir(parents=True)
            (casa / "Applications/Um.app/Contents/Info.plist").write_bytes(plistlib.dumps({}))
            nomes = [p.stem for p in abrir_app._pacotes(casa / "Applications", 2)]
            self.assertEqual(sorted(nomes), ["Dois", "Tres", "Um"])
            self.assertEqual(list(abrir_app._pacotes(casa / "nao existe", 2)), [])

    def test_linux(self):
        with tempfile.TemporaryDirectory() as pasta:
            casa, sistema = Path(pasta) / "casa", Path(pasta) / "sistema"
            textos = {
                casa / "applications/a.desktop": "[Desktop Entry]\nName=Files\nName[pt_BR]=Arquivos da Ana\nType=Application\n",
                casa / "applications/b.desktop": "[Desktop Entry]\nName=Escondido\nNoDisplay=true\n",
                sistema / "applications/b.desktop": "[Desktop Entry]\nName=Escondido\n",
                sistema / "applications/kde/c.desktop": "[Desktop Entry]\nName=Kate\nExec=kate %U\n[Desktop Action x]\nName=Novo\n",
                sistema / "applications/d.desktop": "[Desktop Entry]\nName=Pagina\nType=Link\n"}
            for arquivo, texto in textos.items():
                arquivo.parent.mkdir(parents=True, exist_ok=True)
                arquivo.write_text(texto, encoding="utf-8")
            ambiente = {"XDG_DATA_HOME": str(casa), "XDG_DATA_DIRS": str(sistema)}
            with mock.patch.dict(abrir_app.os.environ, ambiente), \
                    mock.patch.object(abrir_app.Path, "home", lambda: Path(pasta) / "vazia"):
                achados = {p.nomes: p.comando for p in abrir_app._do_linux() if pasta in p.alvo}
        self.assertEqual(achados, {("Arquivos da Ana", "Files"): ("gtk-launch", "a"), ("Kate",): ("gtk-launch", "kde-c")})

    def test_fora_da_lista(self):
        for nome in ("Uninstall Steam", "Desinstalar Spotify", "Leia-me", "README", "Ajuda do Word", "Release Notes"):
            self.assertTrue(abrir_app._NAO_E_PROGRAMA.search(abrir_app.simples(nome)), nome)
        for nome in ("Helper Pro", "Steam", "Manuais do Mestre"):
            self.assertFalse(abrir_app._NAO_E_PROGRAMA.search(abrir_app.simples(nome)), nome)

    def test_console_novo_so_para_quem_e_console(self):
        with mock.patch.object(abrir_app.plataforma, "WINDOWS", True), \
                mock.patch.object(abrir_app.plataforma, "flags_sem_janela", lambda: 0x08000000), \
                mock.patch.object(abrir_app.subprocess, "Popen") as abrir:
            abrir_app._soltar(("cmd.exe",), console=True)
            abrir_app._soltar(("calc.exe",))
        prompt, calculadora = (chamada.kwargs for chamada in abrir.call_args_list)
        self.assertEqual(prompt["creationflags"], 0x10)
        self.assertNotIn("stdout", prompt)
        self.assertTrue(calculadora["creationflags"] & 0x08000000)
        self.assertEqual(calculadora["stdout"], subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()
