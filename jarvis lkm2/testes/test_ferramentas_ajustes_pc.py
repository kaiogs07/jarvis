"""Ajustes do computador num Windows, num Mac e num Linux de mentira.

Nada aqui toca em volume, tela, teclado, janela, registro ou rede: todo comando do sistema cai em
`Computador.rodar`, e comando que ele não conhece reprova o teste.
"""

import contextlib
import importlib.util
import io
import json
import os
import re
import string
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import parte  # noqa: E402
from jarvis.ferramentas import ajustes_pc  # noqa: E402
from jarvis.nucleo import confirmacao, desfazer, maos  # noqa: E402

SISTEMAS = ("windows", "mac", "linux")
JARVIS, OUTRO = os.getpid(), 999_999
ESPERANDO = '{"ok": true, "situacao": "esperando_confirmacao", "detalhe": "texto do porteiro"}'
TECLAS = maos.NOMES


class Player:
    def __init__(self):
        self.linhas, self.falas = [], []

    def write_log(self, linha):
        self.linhas.append(linha)

    def request_say(self, texto):
        self.falas.append(texto)


class Computador:
    """O estado do computador simulado e tudo o que foi feito com ele, em ordem, em `feitos`."""

    def __init__(self, sistema: str, pasta: Path):
        self.sistema, self.pasta = sistema, pasta
        self.volume, self.mudo = 55, False
        self.brilho = [50]
        self.tema = {"windows": {"AppsUseLightTheme": 1, "SystemUsesLightTheme": 1}, "mac": False,
                     "linux": "default"}[sistema]
        self.wifi, self.tem_wifi = True, True
        self.area, self.sem_area, self.colados = "antigo", False, []
        self.frente, self.outra_janela, self.obedece = OUTRO, True, True
        self.programa, self.fecha, self.aberta = "", True, True      # o programa da frente, e se ele aceita o X
        self.classe = {}                                             # janela -> classe, no Windows
        self.anotadas = []                                           # as janelas em que o Jarvis disse que ia mexer
        self.acessibilidade, self.pediu_acesso = True, 0
        self.mouse = (300, 300)
        self.programas = {"pactl", "brightnessctl", "xrandr", "gsettings", "wmctrl", "xdotool", "nmcli",
                          "loginctl", "gnome-screenshot", "gnome-control-center", "gnome-system-monitor"}
        self.pendente = ""
        self.quebrados: dict[str, object] = {}      # programa -> código de saída ou exceção
        self.feitos: list[tuple] = []
        self.comandos: list[tuple] = []
        self.pedidos: list[tuple] = []
        self.desconhecidos: list[tuple] = []
        self.teclado = types.SimpleNamespace(
            FAILSAFE=False, PAUSE=9, FAILSAFE_POINTS=[(0, 0)], position=lambda: self.mouse,
            isValidKey=lambda t: t in TECLAS[sistema], hotkey=self._hotkey, press=self._press, write=self._write,
            scroll=lambda n: self.feitos.append(("roda", n)))

    # ---- o que foi feito

    @property
    def teclas(self):
        return [f[1] for f in self.feitos if f[0] == "teclas"]

    # ---- teclado e área de transferência

    def _hotkey(self, *teclas, interval=0.0):
        if self.mouse in self.teclado.FAILSAFE_POINTS:
            raise RuntimeError("fail-safe")
        self.trava_no_uso = self.teclado.FAILSAFE
        self.feitos.append(("teclas", teclas))
        if teclas[-1] == "v":
            self.colados.append(self.area)

    def _press(self, tecla, presses=1):
        self.feitos += [("teclas", (tecla,))] * presses

    def _write(self, texto, interval=0.0):
        self.feitos.append(("digitado", texto, interval))

    def _copiar(self, texto):
        if self.sem_area:
            raise RuntimeError("sem programa")
        self.area = texto

    def _ler_area(self):
        if self.sem_area:
            raise RuntimeError("sem programa")
        return self.area

    # ---- janelas

    def trazer(self, *_args, **_kw):
        self.feitos.append(("frente", _args[0]))
        if self.obedece:
            self.frente = OUTRO

    def user32(self):
        return types.SimpleNamespace(
            GetForegroundWindow=lambda: self.frente,
            ShowWindowAsync=lambda *a: self.feitos.append(("mostrar", *a)) or 1,
            PostMessageW=self._post, IsWindow=lambda _janela: self.aberta, IsWindowVisible=lambda _janela: self.aberta,
            SendMessageTimeoutW=lambda *a: self.feitos.append(("aviso", *a)) or 1,
            LockWorkStation=lambda: self.feitos.append(("bloqueio",)) or 1)

    def _post(self, *mensagem):
        self.feitos.append(("post", *mensagem))
        if mensagem[1] == 0x10 and self.fecha:
            self.aberta = False
        return self.fecha is not None

    def janelas_mac(self, minimizadas=True):
        if not self.outra_janela:
            return []
        return [{"hwnd": 7, "pid": OUTRO, "estado": "normal", "rect": [100, 100, 500, 400]}]

    # ---- som do Windows

    def pycaw(self, antiga=False):
        def gravar(nivel, _contexto):
            self.volume = nivel * 100

        def mudar(mudo, _contexto):
            self.mudo = bool(mudo)
        volume = types.SimpleNamespace(
            GetMasterVolumeLevelScalar=lambda: self.volume / 100, GetMute=lambda: int(self.mudo),
            SetMasterVolumeLevelScalar=gravar, SetMute=mudar)
        interface = types.SimpleNamespace(_iid_="iid")
        ativado = types.SimpleNamespace(QueryInterface=lambda i: volume if i is interface else None)
        aparelho = types.SimpleNamespace(Activate=lambda *a: ativado) if antiga else \
            types.SimpleNamespace(EndpointVolume=volume)
        pycaw = types.ModuleType("pycaw")
        pycaw.pycaw = types.SimpleNamespace(
            AudioUtilities=types.SimpleNamespace(GetSpeakers=lambda: aparelho), IAudioEndpointVolume=interface)
        return {"pycaw": pycaw, "pycaw.pycaw": pycaw.pycaw,
                "comtypes": types.SimpleNamespace(CLSCTX_ALL=23, CoInitialize=lambda: self.feitos.append(("com", 1)),
                                                  CoUninitialize=lambda: self.feitos.append(("com", 0)))}

    # ---- registro do Windows

    def winreg(self):
        def ler(_chave, nome):
            if nome not in self.tema:
                raise FileNotFoundError(nome)
            return self.tema[nome], 4
        return types.SimpleNamespace(
            HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, REG_DWORD=4, QueryValueEx=ler,
            OpenKey=lambda *a: contextlib.nullcontext(1), CreateKeyEx=lambda *a: contextlib.nullcontext(1),
            SetValueEx=lambda _c, nome, _r, _t, valor: self.tema.__setitem__(nome, valor))

    # ---- comandos

    def rodar(self, comando, **opcoes):
        comando = tuple(comando)
        self.comandos.append(comando)
        self.feitos.append(("comando", comando))
        if "timeout" not in opcoes or opcoes.get("shell"):
            self.desconhecidos.append(("sem prazo ou com shell", comando))
        quebra = self.quebrados.get(comando[0])
        if isinstance(quebra, BaseException):
            raise quebra
        if self.sistema == "linux" and comando[0] in ("pactl", "gsettings", "wmctrl") and \
                comando[0] not in self.programas:
            raise FileNotFoundError(comando[0])
        saida = "" if quebra else getattr(self, "_" + self.sistema)(*comando)
        if saida is None:
            self.desconhecidos.append(comando)
            quebra = 1
        erro = "erro técnico em inglês" if quebra else ""
        return subprocess.CompletedProcess(comando, quebra or 0, saida or "", erro)

    def _mac(self, programa, *args):
        texto = " ".join(args)
        if programa == "networksetup":
            if args[0] == "-listallhardwareports":
                return ("Hardware Port: Ethernet\nDevice: en0\nEthernet Address: x\n\n"
                        "Hardware Port: Wi-Fi\nDevice: en7\nEthernet Address: y\n")
            if args[1] != "en7":
                return None
            if args[0] == "-setairportpower":
                self.wifi = args[2] == "on"
                return ""
            return f"Wi-Fi Power (en7): {'On' if self.wifi else 'Off'}\n" if self.tem_wifi else "en7 is not Wi-Fi.\n"
        if programa in ("pmset", "open"):
            return ""
        if programa != "osascript":
            return None
        if texto == "-e get volume settings":
            nivel = "missing value" if self.volume is None else self.volume
            return (f"output volume:{nivel}, input volume:75, alert volume:100, "
                    f"output muted:{str(self.mudo).lower()}\n")
        if "set volume" in texto:
            if nivel := re.search(r"output volume (\d+)", texto):
                self.volume = int(nivel[1])
            if mudo := re.search(r"output muted (true|false)", texto):
                self.mudo = mudo[1] == "true"
            return ""
        if texto.endswith("get dark mode"):
            return f"{str(self.tema).lower()}\n"
        if tema := re.search(r"set dark mode to (true|false)$", texto):
            self.tema = tema[1] == "true"
            return ""
        conhecidas = ("to key code 144", "to key code 145", "to restart", "to shut down",
                      'to keystroke "q" using {control down, command down}')
        return "" if texto.endswith(conhecidas) else None

    def _linux(self, programa, *args):
        if programa == "pactl":
            ordem, _destino, *resto = args
            if ordem == "get-sink-volume":
                return f"Volume: front-left: 36044 /  {self.volume}% / -15,00 dB,   front-right: 36044 /  9%\n"
            if ordem == "get-sink-mute":
                return f"Mute: {'yes' if self.mudo else 'no'}\n"
            if ordem == "set-sink-mute":
                self.mudo = {"1": True, "0": False, "toggle": not self.mudo}[resto[0]]
                return ""
            numero = int(resto[0].strip("%"))
            self.volume = self.volume + numero if resto[0][0] in "+-" else numero
            return ""
        if programa == "brightnessctl":
            if "set" in args:
                self.brilho = [int(args[-1].strip("%"))]
                return ""
            return f"intel_backlight,backlight,4000,{self.brilho[0]}%,8000\n"
        if programa == "xrandr":
            if args == ("--verbose",):
                return ("Screen 0: minimum 8 x 8\nDP-1 disconnected (normal)\nHDMI-1 connected 1920x1080+1920+0\n"
                        "\tBrightness: 0.30\neDP-1 connected primary 1920x1080+0+0\n"
                        f"\tGamma: 1.0\n\tBrightness: {self.brilho[0] / 100}\n")
            if args == ("--listactivemonitors",):
                return ("Monitors: 2\n 0: +*eDP-1 1600/344x900/194+0+0  eDP-1\n"
                        " 1: +HDMI-1 1920/527x1080/296+1600+0  HDMI-1\n")
            if args[:3] == ("--output", "eDP-1", "--brightness"):
                self.brilho = [round(float(args[3]) * 100)]
                return ""
        if programa == "gsettings":
            if args[0] == "get":
                return f"'{self.tema}'\n"
            self.tema = args[3]
            return ""
        if programa == "nmcli":
            if "device" in args:
                return "wifi\nethernet\n" if self.tem_wifi else "ethernet\n"
            if len(args) == 3:
                self.wifi = args[2] == "on"
            return "enabled\n" if self.wifi else "disabled\n"
        if programa == "wmctrl":
            return "0  * DG: 3520x1080  VP: 0,0  WA: 0,30 3520x1050  Mesa\n" if args == ("-d",) else ""
        if programa == "xdotool":
            return "WINDOW=1\nX=1700\nY=50\nWIDTH=400\nHEIGHT=300\nSCREEN=0\n" if "getwindowgeometry" in args else ""
        if programa in ("gnome-screenshot", "scrot"):
            Path(args[-1]).write_bytes(b"png")
            return ""
        return "" if programa in ("xset", "loginctl", "xdg-screensaver", "systemctl") else None

    def _windows(self, programa, *args):
        if programa == "shutdown":
            return ""
        if programa != "powershell":
            return None
        roteiro = args[-1]
        if niveis := re.search(r"\$niveis = @\(([\d,]+)\)", roteiro):
            self.brilho = [int(n) for n in niveis[1].split(",")]
            return ""
        if "CurrentBrightness" in roteiro:
            return "".join(f"{n}\r\n" for n in self.brilho)
        if "Enable-NetAdapter" in roteiro or "Disable-NetAdapter" in roteiro:
            self.wifi = "Enable-NetAdapter" in roteiro
            return ""
        if "InterfaceAdminStatus" in roteiro:
            return ("1\r\n" if self.wifi else "2\r\n") if self.tem_wifi else ""
        return None


class Base(unittest.TestCase):
    def setUp(self):
        self.console = io.StringIO()
        saida = contextlib.redirect_stdout(self.console)
        saida.__enter__()
        self.addCleanup(saida.__exit__, None, None, None)
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name)

    @contextlib.contextmanager
    def em(self, sistema):
        """Troca o computador inteiro pelo simulado enquanto durar o bloco."""
        pc = Computador(sistema, self.pasta)
        desfazer.limpar()
        a, p, jm = ajustes_pc, ajustes_pc.plataforma, ajustes_pc.janelas_mac
        self.esperas = []
        modulos = {"jarvis.nucleo.maos": pc.teclado, "winreg": pc.winreg(),
                   "pyperclip": types.SimpleNamespace(copy=pc._copiar, paste=pc._ler_area), **pc.pycaw()}
        with contextlib.ExitStack() as pilha:
            for remendo in (
                    mock.patch.object(p, "WINDOWS", sistema == "windows"),
                    mock.patch.object(p, "MAC", sistema == "mac"),
                    mock.patch.object(p, "LINUX", sistema == "linux"),
                    mock.patch.object(p, "abrir", lambda alvo: pc.feitos.append(("abrir", alvo))),
                    mock.patch.object(p, "achar_programa", lambda n: f"/usr/bin/{n}" if n in pc.programas else ""),
                    mock.patch.object(subprocess, "run", pc.rodar),
                    mock.patch.object(subprocess, "Popen", lambda c, **_kw: pc.feitos.append(("programa", tuple(c)))),
                    mock.patch.object(a.time, "sleep", self.esperas.append),
                    mock.patch.object(a, "_user32", pc.user32),
                    mock.patch.object(a.Path, "home", lambda: pc.pasta),
                    mock.patch.object(a.janelas, "frente", lambda: {"id": pc.frente, "pid": pc.frente, "programa": pc.programa,
                                                              "classe": pc.classe.get(pc.frente, "")}),
                    mock.patch.object(a.janelas, "anotar_trabalho", lambda: pc.anotadas.append(pc.frente)),
                    mock.patch.object(a.janelas, "ultima_de_trabalho",
                                      lambda: {"id": OUTRO, "pid": OUTRO} if pc.outra_janela else None),
                    mock.patch.object(a.janelas, "trazer", lambda j: pc.trazer(j["id"]) or pc.frente == OUTRO),
                    mock.patch.object(jm, "pode_controlar", lambda: pc.acessibilidade),
                    mock.patch.object(jm, "pedir_acessibilidade", lambda: setattr(pc, "pediu_acesso", 1)),
                    mock.patch.object(jm, "pid_da_frente", lambda: pc.frente),
                    mock.patch.object(jm, "janelas", pc.janelas_mac),
                    mock.patch.object(jm, "elemento", lambda n: f"janela {n}"),
                    mock.patch.object(jm, "a_frente", lambda el, ativar=False: ativar and pc.trazer(el)),
                    mock.patch.object(jm, "colocar", lambda el, r: pc.feitos.append(("colocar", el, r)) or True),
                    mock.patch.object(jm, "minimizar", lambda el: pc.feitos.append(("minimizar", el)) or True),
                    mock.patch.object(jm, "monitor_do_ponto", lambda x, y: {"area": [0, 25, 1441, 900]}),
                    mock.patch.object(confirmacao, "titulo_pendente", lambda: pc.pendente),
                    mock.patch.object(confirmacao, "pedir", lambda *args: pc.pedidos.append(args) or ESPERANDO),
                    mock.patch.dict(os.environ, {"XDG_SESSION_TYPE": "x11"}),
                    mock.patch.dict(sys.modules, modulos)):
                pilha.enter_context(remendo)
            yield pc
        desfazer.limpar()
        self.assertEqual(pc.desconhecidos, [], "comando que o computador simulado não conhece")

    def pedir(self, acao=None, valor=None, player=None, **outros):
        parametros = {**({"action": acao} if acao is not None else {}),
                      **({"value": valor} if valor is not None else {}), **outros}
        return json.loads(ajustes_pc.ferramenta(parametros, player))


class Som(Base):
    def test_nivel_e_desfazer(self):                                            # 1
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                r = self.pedir("volume_set", "30")
                self.assertEqual((r["ok"], r["acao"], r["valor"], round(pc.volume)), (True, "volume_set", 30, 30))
                self.assertEqual(desfazer.historico(), ["volume de 55% para 30%"])
                volta = json.loads(desfazer.desfazer_ultimo())
                self.assertEqual((volta["ok"], round(pc.volume)), (True, 55))
                self.assertIn("55%", volta["detalhe"])
                self.assertEqual(desfazer.historico(), [])

    def test_formas_do_numero(self):                                            # 2
        with self.em("mac") as pc:
            for valor, final in (("30%", 30), (150, 100), ("-5", 0), (" 42 ", 42), (33.0, 33), ("20 por cento", 20)):
                self.assertEqual(self.pedir("volume_set", valor)["valor"], final)
                self.assertEqual(pc.volume, final)

    def test_sem_nivel_nao_mexe(self):                                          # 3
        with self.em("mac") as pc:
            for valor in (None, "alto", "", "9" * 5000):
                r = self.pedir("volume_set", valor)
                self.assertFalse(r["ok"])
                self.assertIn("0 a 100", r["detalhe"])
            self.assertEqual((pc.comandos, desfazer.historico()), ([], []))

    def test_subir_e_descer(self):                                              # 4, 5
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                for acao, valor, final in (("volume_up", None, 50), ("volume_down", 25, 15), ("volume_down", "-7", 33),
                                           ("volume_up", "muito", 50), ("volume_up", 400, 100)):
                    pc.volume = 40
                    self.assertEqual(self.pedir(acao, valor)["valor"], final)

    def test_no_limite(self):                                                   # 6
        with self.em("linux") as pc:
            pc.volume = 100
            r = self.pedir("volume_up")
            self.assertTrue(r["ok"])
            self.assertIn("máximo", r["detalhe"])
            pc.volume = 130                 # o Linux deixa passar de 100: aumentar não pode abaixar
            self.assertEqual(self.pedir("volume_up")["valor"], 100)
            self.assertEqual(pc.volume, 130)
            pc.volume = 0
            self.assertIn("mínimo", self.pedir("volume_down")["detalhe"])
            self.assertEqual(desfazer.historico(), [])

    def test_sem_leitura(self):                                                 # 7
        with self.em("linux") as pc, mock.patch.object(ajustes_pc, "_ler_som", lambda: None):
            self.assertTrue(self.pedir("volume_up", 20)["ok"])
            self.assertIn(("pactl", "set-sink-volume", "@DEFAULT_SINK@", "+20%"), pc.comandos)
            self.pedir("volume_down")
            self.assertEqual(pc.volume, 65)
            self.pedir("toggle_mute")
            self.assertTrue(pc.mudo)
            self.pedir("volume_set", 12)
            self.assertEqual((pc.volume, pc.mudo, desfazer.historico()), (12, False, []))
        with self.em("windows") as pc:
            sys.modules["pycaw"] = sys.modules["pycaw.pycaw"] = None
            self.assertTrue(self.pedir("volume_up", 5)["ok"])
            self.assertEqual(pc.teclas, [("volumeup",)] * 3)                    # 2 pontos por toque, para cima
            self.pedir("toggle_mute")
            self.assertEqual((pc.teclas[-1], desfazer.historico()), (("volumemute",), []))
        with self.em("mac") as pc:
            pc.quebrados["osascript"] = 1
            r = self.pedir("volume_up")
            self.assertFalse(r["ok"])
            self.assertNotIn("inglês", r["detalhe"])

    def test_windows_sem_controle_de_volume(self):                              # 8
        with self.em("windows") as pc:
            sys.modules["pycaw"] = sys.modules["pycaw.pycaw"] = None
            for acao, valor in (("volume_set", 30), ("mute", None), ("unmute", None)):
                self.assertFalse(self.pedir(acao, valor)["ok"])
            self.assertEqual(pc.teclas, [])

    def test_windows_com_a_biblioteca_antiga_e_com_na_thread(self):
        with self.em("windows") as pc:
            sys.modules.update(pc.pycaw(antiga=True))
            self.assertEqual(self.pedir("volume_set", 20)["valor"], 20)
            com = [f[1] for f in pc.feitos if f[0] == "com"]
            self.assertEqual(com, [1, 0] * (len(com) // 2))
            self.assertTrue(com)

    def test_objeto_com_e_solto_antes_de_fechar_o_com(self):
        with self.em("windows") as pc:
            som = sys.modules["pycaw.pycaw"].AudioUtilities.GetSpeakers().EndpointVolume

            class Aparelho:
                EndpointVolume = som

                def __del__(self):
                    pc.feitos.append(("com", "solto"))
            sys.modules["pycaw.pycaw"].AudioUtilities.GetSpeakers = Aparelho
            for leitura in (lambda: 0.5, mock.Mock(side_effect=OSError("sem aparelho"))):
                som.GetMasterVolumeLevelScalar = leitura
                pc.feitos.clear()
                ajustes_pc._ler_som()
                self.assertEqual([f[1] for f in pc.feitos], [1, "solto", 0])

    def test_mudo(self):                                                        # 9, 10
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                self.assertTrue(self.pedir("mute")["ok"])
                self.assertTrue(pc.mudo)
                self.assertIn("já estava mudo", self.pedir("mute")["detalhe"])
                self.assertEqual(len(desfazer.historico()), 1)
                desfazer.desfazer_ultimo()
                self.assertEqual((pc.mudo, round(pc.volume)), (False, 55))
                self.assertIn("já estava ligado", self.pedir("unmute")["detalhe"])
                pc.mudo = True
                self.pedir("unmute")
                self.assertFalse(pc.mudo)
                self.pedir("toggle_mute")
                self.assertTrue(pc.mudo)

    def test_subir_tira_do_mudo_e_descer_nao(self):
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                pc.mudo = True
                self.assertIn("mudo", self.pedir("volume_down")["detalhe"])
                self.assertTrue(pc.mudo)
                self.pedir("volume_up")
                self.assertFalse(pc.mudo)

    def test_nivel_com_som_mudo(self):                                          # 42
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                pc.volume, pc.mudo = 20, True
                self.pedir("volume_set", 40)
                self.assertEqual((round(pc.volume), pc.mudo), (40, False))
                desfazer.desfazer_ultimo()
                self.assertEqual((round(pc.volume), pc.mudo), (20, True))

    def test_desfazer_recusado(self):                                           # 43
        with self.em("mac") as pc:
            self.pedir("volume_set", 30)
            pc.quebrados["osascript"] = 1
            volta = json.loads(desfazer.desfazer_ultimo())
            self.assertFalse(volta["ok"])
            self.assertIn("O Mac não aceitou", volta["detalhe"])
            self.assertEqual(desfazer.historico(), [])

    def test_comando_aceito_que_nao_mudou_nada_e_falha(self):
        with self.em("windows"), mock.patch.object(ajustes_pc, "_gravar_som"):
            self.assertFalse(self.pedir("volume_set", 30)["ok"])
            self.assertFalse(self.pedir("mute")["ok"])
            self.assertEqual(desfazer.historico(), [])

    def test_saida_sem_volume_no_mac(self):
        with self.em("mac") as pc:
            pc.volume = None
            self.assertIn("HDMI", self.pedir("volume_up")["detalhe"])

    def test_falta_o_programa_no_linux(self):
        with self.em("linux") as pc:
            pc.programas.discard("pactl")
            self.assertIn("pactl", self.pedir("volume_up")["detalhe"])


class Tela(Base):
    def test_brilho_no_windows(self):                                           # 11
        with self.em("windows") as pc:
            pc.brilho = [40, 95]
            r = self.pedir("brightness_up")
            self.assertEqual((r["valor"], pc.brilho), (50, [50, 100]))
            self.assertEqual(desfazer.historico(), ["brilho de 40% e 95% para 50% e 100%"])
            self.assertTrue(json.loads(desfazer.desfazer_ultimo())["ok"])
            self.assertEqual(pc.brilho, [40, 95])
            pc.quebrados["powershell"] = 1
            r = self.pedir("brightness_up")
            self.assertFalse(r["ok"])
            self.assertIn("não aceita ajuste de brilho", r["detalhe"])
            pc.quebrados.clear()
            pc.brilho = []
            self.assertFalse(self.pedir("brightness_up")["ok"])
            self.assertEqual(desfazer.historico(), [])

    def test_brilho_no_mac(self):                                               # 12
        with self.em("mac") as pc:
            self.assertTrue(self.pedir("brightness_down")["ok"])
            self.assertTrue(pc.comandos[-1][-1].endswith("key code 145"))
            self.assertEqual(desfazer.historico(), [])

    def test_brilho_no_linux(self):
        with self.em("linux") as pc:
            self.assertEqual(self.pedir("brightness_down")["valor"], 40)
            pc.brilho = [0]
            self.assertIn("mínimo", self.pedir("brightness_down")["detalhe"])
            pc.programas.discard("brightnessctl")
            pc.brilho = [15]
            self.assertEqual(self.pedir("brightness_down")["valor"], 10)
            self.assertIn("mínimo", self.pedir("brightness_down")["detalhe"])
            pc.programas.discard("xrandr")
            self.assertIn("brightnessctl", self.pedir("brightness_up")["detalhe"])

    def test_brilho_passa_para_o_segundo_meio(self):
        with self.em("linux") as pc:
            pc.quebrados["brightnessctl"] = 1
            self.assertEqual(self.pedir("brightness_up")["valor"], 60)
            self.assertIn(("xrandr", "--output", "eDP-1", "--brightness", "0.60"), pc.comandos)

    def test_brilho_com_numero(self):                                           # 44
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                self.assertIn("passo", self.pedir("brightness_up", "80")["detalhe"])
                if sistema != "mac":
                    self.assertEqual(pc.brilho, [60])

    def test_tema_ja_escolhido(self):                                           # 13
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                self.pedir("dark_mode", "escuro")
                antes = json.dumps(pc.tema)
                self.assertEqual(len(desfazer.historico()), 1)
                for valor in ("on", "dark", True):
                    self.assertIn("já estava escuro", self.pedir("dark_mode", valor)["detalhe"])
                self.assertEqual((json.dumps(pc.tema), len(desfazer.historico())), (antes, 1))
                self.assertIn("claro", self.pedir("dark_mode", "light")["detalhe"])

    def test_desfazer_do_tema_restaura(self):                                   # 14
        for sistema, claro in (("windows", {"AppsUseLightTheme": 1, "SystemUsesLightTheme": 0}), ("mac", False),
                               ("linux", "prefer-light")):
            with self.subTest(sistema), self.em(sistema) as pc:
                pc.tema = json.loads(json.dumps(claro))
                self.assertTrue(self.pedir("dark_mode")["ok"])
                self.assertNotEqual(pc.tema, claro)
                self.assertEqual(desfazer.historico(), ["tema de claro para escuro"])
                pc.tema = json.loads(json.dumps(claro))      # a pessoa trocou à mão no meio tempo
                self.assertTrue(json.loads(desfazer.desfazer_ultimo())["ok"])
                self.assertEqual(pc.tema, claro)

    def test_desfazer_do_tema_recusado(self):
        with self.em("linux") as pc:
            self.pedir("dark_mode")
            with mock.patch.object(pc, "_linux", lambda *a: "'prefer-dark'\n"):      # aceita a ordem e não muda
                volta = json.loads(desfazer.desfazer_ultimo())
            self.assertFalse(volta["ok"])
            self.assertIn("não aceitou voltar", volta["detalhe"])

    def test_tema_do_windows_avisa_as_janelas_e_aceita_registro_vazio(self):
        with self.em("windows") as pc:
            pc.tema = {}
            self.assertIn("escuro", self.pedir("dark_mode")["detalhe"])
            self.assertEqual(pc.tema, {"AppsUseLightTheme": 0, "SystemUsesLightTheme": 0})
            self.assertIn("ImmersiveColorSet", next(f for f in pc.feitos if f[0] == "aviso"))

    def test_permissao_de_automacao(self):
        with self.em("mac") as pc:
            for quebra in (1, subprocess.TimeoutExpired("osascript", 5)):
                pc.quebrados["osascript"] = quebra
                r = self.pedir("dark_mode")
                self.assertFalse(r["ok"])
                self.assertIn("Automação", r["detalhe"])

    def test_apagar_a_tela(self):
        with self.em("windows") as pc:
            self.assertTrue(self.pedir("sleep_display")["ok"])
            self.assertIn(("post", 0xFFFF, 0x0112, 0xF170, 2), pc.feitos)
        with self.em("mac") as pc:
            self.pedir("screen_off")
            self.assertEqual(pc.comandos, [("pmset", "displaysleepnow")])
        with self.em("linux") as pc:
            pc.quebrados["xset"] = 1
            self.assertFalse(self.pedir("sleep_display")["ok"])

    def test_bloquear(self):
        with self.em("windows") as pc:
            self.assertTrue(self.pedir("lock_screen")["ok"])
            self.assertEqual((pc.feitos, pc.teclas), ([("bloqueio",)], []))
        with self.em("mac") as pc:
            self.assertTrue(self.pedir("lock_screen")["ok"])
            self.assertEqual(len(pc.comandos), 1)
            pc.quebrados["osascript"] = 1
            r = self.pedir("lock_screen")
            self.assertFalse(r["ok"])
            self.assertIn("pedir senha ao acordar", r["detalhe"])
            self.assertEqual((pc.comandos[-1], pc.teclas), (("pmset", "displaysleepnow"), []))
        with self.em("linux") as pc:
            pc.programas.add("xdg-screensaver")
            pc.quebrados["loginctl"] = 1
            self.assertTrue(self.pedir("lock_screen")["ok"])
            self.assertEqual(pc.comandos[-1], ("xdg-screensaver", "lock"))
            pc.quebrados["xdg-screensaver"] = 1
            self.assertFalse(self.pedir("lock_screen")["ok"])

    def test_captura(self):
        with self.em("windows") as pc:
            self.assertIn("escolher a área", self.pedir("screenshot")["detalhe"])
            self.assertEqual(pc.teclas, [("win", "shift", "s")])
        with self.em("mac") as pc:
            self.pedir("screenshot")
            self.assertEqual(pc.teclas, [("command", "shift", "3")])
        with self.em("linux") as pc:
            (self.pasta / "Imagens").mkdir()
            self.assertIn(str(self.pasta / "Imagens"), self.pedir("screenshot")["detalhe"])
            self.assertEqual(len(list((self.pasta / "Imagens").iterdir())), 1)
            with mock.patch.object(pc, "_linux", lambda *a: ""):        # diz que deu certo e não salva
                with mock.patch.object(ajustes_pc.time, "strftime", lambda _f: "outra-hora"):
                    self.assertFalse(self.pedir("screenshot")["ok"])
            pc.programas.discard("gnome-screenshot")
            self.assertIn("Instale", self.pedir("screenshot")["detalhe"])


class Janelas(Base):
    def test_jarvis_na_frente_com_outra_janela(self):                           # 26
        for sistema, teclas in (("windows", ("alt", "f4")), ("mac", ("command", "q"))):
            with self.subTest(sistema), self.em(sistema) as pc:
                pc.frente = JARVIS
                self.assertTrue(self.pedir("close_app")["ok"])
                self.assertEqual([f[0] for f in pc.feitos], ["frente", "teclas"])
                self.assertEqual(pc.teclas, [teclas])
        with self.em("mac") as pc:
            pc.frente = os.getppid()
            self.pedir("close_window")
            self.assertEqual(pc.feitos[0][0], "frente")

    def test_jarvis_na_frente_sem_outra_janela(self):                           # 27
        for sistema in ("windows", "mac"):
            for caso in ("sem outra", "a outra não assumiu"):
                with self.subTest((sistema, caso)), self.em(sistema) as pc:
                    pc.frente = JARVIS
                    pc.outra_janela, pc.obedece = caso != "sem outra", False
                    for acao, valor in (("close_app", None), ("close_window", None), ("type_text", "oi"),
                                        ("press_key", "a"), ("enter", None), ("copy", None), ("maximize", None),
                                        ("reload_n", 3), ("scroll_up", None)):
                        r = self.pedir(acao, valor)
                        self.assertFalse(r["ok"], acao)
                        self.assertIn("Clique na janela", r["detalhe"])
                    self.assertEqual((pc.teclas, pc.area), ([], "antigo"))
                    self.assertFalse([f for f in pc.feitos if f[0] in ("roda", "mostrar", "colocar")])

    def encaixada(self, pc):
        """Uma janela acabou de ir para um lado, e o Windows pergunta qual vai para o outro."""
        pc.frente, pc.classe = 55, {55: "XamlExplorerHostIslandWindow"}

    def test_pergunta_do_windows_ao_encaixar_nao_e_o_alvo(self):
        for acao, valor in (("close_window", None), ("close_app", None), ("maximize", None), ("minimize", None),
                            ("snap_left", None), ("snap_right", None), ("type_text", "oi"), ("copy", None),
                            ("pause_video", None), ("press_key", "a"), ("scroll_down", None)):
            with self.subTest(acao), self.em("windows") as pc:
                self.encaixada(pc)
                self.assertTrue(self.pedir(acao, valor)["ok"])
                self.assertEqual(pc.feitos[0], ("frente", OUTRO))
                self.assertFalse([f for f in pc.feitos if f[0] in ("mostrar", "post") and f[1] != OUTRO])

    def test_anota_a_janela_antes_de_encaixar(self):
        with self.em("windows") as pc:
            self.assertTrue(self.pedir("snap_left")["ok"])
            self.assertEqual(pc.anotadas, [OUTRO])

    def test_teclas_que_respondem_a_pergunta_do_windows(self):
        for acao, valor in (("enter", None), ("escape", None), ("press_key", "tab"), ("press_key", "seta para baixo")):
            with self.subTest((acao, valor)), self.em("windows") as pc:
                self.encaixada(pc)
                self.assertTrue(self.pedir(acao, valor)["ok"])
                self.assertEqual([f[0] for f in pc.feitos], ["teclas"])

    def test_pergunta_do_windows_que_nao_sai_da_frente(self):
        with self.em("windows") as pc:
            self.encaixada(pc)
            pc.obedece = False
            r = self.pedir("close_window")
            self.assertFalse(r["ok"])
            self.assertIn("aperte Esc", r["detalhe"])
            self.assertFalse([f for f in pc.feitos if f[0] in ("post", "teclas")])

    def test_trocas_seguem_direto(self):                                        # 41
        for sistema in SISTEMAS:
            for acao in ("switch_window", "show_desktop"):
                with self.subTest((sistema, acao)), self.em(sistema) as pc:
                    pc.frente = JARVIS
                    self.assertTrue(self.pedir(acao)["ok"])
                    self.assertEqual([f[0] for f in pc.feitos], ["teclas"])

    def test_area_de_trabalho_no_linux(self):                                   # 25
        with self.em("linux") as pc:
            self.pedir("show_desktop")
            self.assertEqual(pc.teclas, [("win", "d")])

    def test_maximizar_minimizar_e_metades(self):
        with self.em("windows") as pc:
            self.pedir("maximize")
            self.pedir("minimize")
            self.pedir("snap_left")
            # Antes de encaixar, volta ao normal: já encaixada do outro lado, ela só iria para o meio.
            self.assertEqual(pc.feitos, [("mostrar", OUTRO, 3), ("mostrar", OUTRO, 6), ("mostrar", OUTRO, 9),
                                         ("teclas", ("win", "left"))])
        with self.em("mac") as pc:
            for acao in ("maximize", "snap_left", "snap_right", "minimize"):
                self.assertTrue(self.pedir(acao)["ok"])
            self.assertEqual(pc.feitos, [("colocar", "janela 7", [0, 25, 1441, 900]),
                                         ("colocar", "janela 7", [0, 25, 720, 900]),
                                         ("colocar", "janela 7", [720, 25, 1441, 900]), ("minimizar", "janela 7")])

    def test_fechar_janela_no_windows(self):
        with self.em("windows") as pc:
            pc.programa = "mspaint"
            self.assertEqual(self.pedir("close_window")["detalhe"], "Fechei a janela da frente.")
            self.assertEqual(pc.feitos, [("post", OUTRO, 0x10, 0, 0)])
        with self.em("windows") as pc:          # perguntou se é para salvar
            pc.fecha = False
            r = self.pedir("close_window")
            self.assertTrue(r["ok"])
            self.assertIn("continua aberta", r["detalhe"])
        with self.em("windows") as pc:          # aberto como administrador
            pc.fecha = None
            self.assertFalse(self.pedir("close_window")["ok"])

    def test_fechar_janela_com_abas_fecha_so_a_aba(self):
        for programa in ("chrome", "msedge", "Comet", "explorer", "Notepad", "Code"):
            with self.subTest(programa), self.em("windows") as pc:
                pc.programa = programa
                self.assertTrue(self.pedir("close_window")["ok"])
                self.assertEqual(pc.feitos, [("teclas", ("ctrl", "w"))])

    def test_mac_janela_que_nao_da_para_arrumar(self):
        with self.em("mac") as pc:
            with mock.patch.object(ajustes_pc.janelas_mac, "colocar", lambda *a: False):
                self.assertFalse(self.pedir("maximize")["ok"])
            with mock.patch.object(ajustes_pc.janelas_mac, "minimizar", lambda *a: False):
                self.pedir("minimize")
                self.assertEqual(pc.teclas, [("command", "m")])
            cheia = [{**pc.janelas_mac()[0], "estado": "tela_cheia"}]
            with mock.patch.object(ajustes_pc.janelas_mac, "janelas", lambda minimizadas: cheia):
                self.assertIn("tela cheia", self.pedir("snap_left")["detalhe"])

    def test_janelas_no_linux(self):
        with self.em("linux") as pc:
            self.pedir("maximize")
            self.assertEqual(pc.comandos, [("wmctrl", "-r", ":ACTIVE:", "-b", "add,maximized_vert,maximized_horz")])
            self.pedir("snap_right")        # a janela está no segundo monitor, que começa em x=1600
            self.assertEqual(pc.comandos[-1], ("wmctrl", "-r", ":ACTIVE:", "-e", "0,2560,30,960,1050"))
            pc.quebrados["xdotool"] = 1     # sem saber onde ela está, vale o monitor principal
            self.pedir("snap_left")
            self.assertEqual(pc.comandos[-1], ("wmctrl", "-r", ":ACTIVE:", "-e", "0,0,30,800,870"))
            pc.programas -= {"wmctrl", "xdotool"}
            self.assertIn("wmctrl", self.pedir("maximize")["detalhe"])
            self.pedir("minimize")
            self.assertEqual(pc.teclas, [("win", "h")])

    def test_nada_disso_registra_desfazer(self):
        with self.em("mac"):
            for acao in ("close_app", "maximize", "minimize", "switch_window"):
                self.pedir(acao)
            self.assertEqual(desfazer.historico(), [])


class Teclado(Base):
    def test_toda_tecla_existe_na_biblioteca(self):                             # 24
        for sistema in SISTEMAS:
            with self.em(sistema) as pc:
                for acao in ajustes_pc._ATALHOS:
                    with self.subTest((sistema, acao)):
                        self.assertTrue(self.pedir(acao)["ok"])
                        self.assertLessEqual(set(pc.teclas[-1]), TECLAS[sistema])
        self.assertNotIn("super", TECLAS["linux"])
        self.assertNotIn("plus", TECLAS["windows"] | TECLAS["mac"] | TECLAS["linux"])

    def test_aba_e_zoom(self):
        with self.em("mac") as pc:
            for acao in ("zoom_in", "zoom_out", "next_tab", "prev_tab", "redo"):
                self.pedir(acao)
            self.assertEqual(pc.teclas, [("command", "="), ("command", "-"), ("ctrl", "tab"), ("ctrl", "shift", "tab"),
                                         ("command", "shift", "z")])

    def test_atalho_nao_promete_efeito(self):
        with self.em("windows"):
            self.assertTrue(self.pedir("close_tab")["detalhe"].startswith("Enviei"))

    def test_mac_sem_acessibilidade(self):                                      # 28
        with self.em("mac") as pc:
            pc.acessibilidade = False
            for acao in ("copy", "maximize", "brightness_up"):
                r = self.pedir(acao)
                self.assertFalse(r["ok"])
                self.assertIn("Acessibilidade", r["detalhe"])
            self.assertEqual((pc.pediu_acesso, pc.feitos), (1, []))

    def test_sem_a_biblioteca_do_teclado(self):                                 # 29
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                sys.modules["jarvis.nucleo.maos"] = None
                r = self.pedir("copy")
                self.assertFalse(r["ok"])
                self.assertIn("teclado", r["detalhe"])
                self.assertNotIn("maos", r["detalhe"].lower())
                self.assertEqual((self.pedir("volume_up")["ok"], round(pc.volume)), (True, 65))
                self.assertTrue(self.pedir("dark_mode")["ok"])

    def test_recarregar(self):                                                  # 30, 45
        with self.em("windows") as pc:
            for valor, vezes in ((999, 10), ("muito", 1), (None, 1), (0, 1), (-4, 1), (3, 3)):
                pc.feitos.clear()
                self.esperas.clear()
                self.pedir("reload_n", valor)
                self.assertEqual(pc.teclas, [("f5",)] * vezes)
                self.assertEqual(self.esperas, [0.8] * (vezes - 1))

    def test_rolagem(self):                                                     # 31, 45
        esperado = {"windows": (-500, 500, 5000, 1), "mac": (-12, 12, 125, 1), "linux": (-5, 5, 50, 1)}
        for sistema, valores in esperado.items():
            with self.subTest(sistema), self.em(sistema) as pc:
                self.pedir("scroll_down")
                self.pedir("scroll_up", "muito")
                self.pedir("scroll_up", -90000)
                self.pedir("scroll_up", 0 if sistema == "windows" else 5)
                self.assertEqual(tuple(f[1] for f in pc.feitos if f[0] == "roda"), valores)

    def test_trava_de_canto(self):                                              # 46
        with self.em("windows") as pc:
            pc.teclado.FAILSAFE = False
            self.pedir("copy")
            self.assertTrue(pc.trava_no_uso)
            pc.mouse = (0, 0)
            r = self.pedir("copy")
            self.assertFalse(r["ok"])
            self.assertIn("canto da tela", r["detalhe"])

    def test_uma_tecla(self):                                                   # 23
        with self.em("windows") as pc:
            for valor in ("enter", "Seta para cima", "ESPAÇO", "apagar", "A", "+"):
                self.assertTrue(self.pedir("press_key", valor)["ok"], valor)
            self.assertTrue(self.pedir("press_key", key="tab")["ok"])
            self.assertEqual(pc.teclas, [("enter",), ("up",), ("space",), ("backspace",), ("a",), ("+",), ("tab",)])
            pc.feitos.clear()
            self.assertIn("não existe", self.pedir("press_key", "xyz")["detalhe"])
            quem_faz = "computer_control" if parte("ferramentas.controle_pc") else "versão completa"
            self.assertIn(quem_faz, self.pedir("press_key", "ctrl+c")["detalhe"])
            self.assertIn("qual tecla", self.pedir("press_key")["detalhe"])
            self.assertEqual(pc.teclas, [])


class Texto(Base):
    def test_cola_e_devolve_a_area(self):                                       # 19
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                r = self.pedir("type_text", "  coração\n")
                self.assertTrue(r["ok"])
                self.assertIn("7 caracteres", r["detalhe"])
                self.assertEqual((pc.colados, pc.area), (["coração"], "antigo"))

    def test_colagem_falha(self):                                               # 20
        with self.em("mac") as pc:
            pc.mouse = (0, 0)
            r = self.pedir("type_text", "coração")
            self.assertFalse(r["ok"])
            self.assertIn("canto", r["detalhe"])
            self.assertEqual((pc.area, pc.feitos), ("antigo", []))

    def test_sem_texto_e_com_enter(self):                                       # 21
        with self.em("windows") as pc:
            for valor in (None, "", " \n "):
                self.assertFalse(self.pedir("type_text", valor)["ok"])
            self.assertEqual((pc.feitos, pc.area), ([], "antigo"))
            self.pedir("type_text", text="oi")
            self.assertEqual(pc.teclas, [("ctrl", "v")])
            pc.feitos.clear()
            for enter in (True, "sim", "1"):
                self.pedir("type_text", 0, press_enter=enter)
            self.assertEqual(pc.teclas, [("ctrl", "v"), ("enter",)] * 3)
            self.assertEqual(pc.colados, ["oi", "0", "0", "0"])

    def test_value_vence_text(self):
        with self.em("windows") as pc:
            self.pedir("write", "do value", text="do text")
            self.assertEqual(pc.colados, ["do value"])

    def test_o_texto_nao_aparece_em_lugar_nenhum(self):                         # 22
        for situacao in ("normal", "canto", "sem area", "erro inesperado"):
            with self.subTest(situacao), self.em("linux") as pc:
                player = Player()
                pc.mouse = (0, 0) if situacao == "canto" else pc.mouse
                pc.sem_area = situacao == "sem area"
                quebra = mock.Mock(side_effect=ValueError("senhá123")) if situacao == "erro inesperado" else \
                    ajustes_pc.entrada.colar
                with mock.patch.object(ajustes_pc.entrada, "colar", quebra):
                    r = ajustes_pc.ferramenta({"action": "type_text", "value": "senhá123"}, player)
                ajustes_pc.ferramenta({"action": "press_key", "value": "scrolllock"}, player)
                tudo = r + self.console.getvalue() + "".join(player.linhas + player.falas)
                self.assertNotIn("senh", tudo)
                self.assertNotIn("scrolllock", tudo)
                self.assertEqual(player.linhas, ["SYS: type_text", "SYS: press_key"])

    def test_sem_area_de_transferencia(self):
        with self.em("linux") as pc:
            pc.sem_area = True
            self.assertTrue(self.pedir("type_text", "ola")["ok"])
            self.assertEqual(pc.feitos, [("digitado", "ola", 0.03)])
            r = self.pedir("type_text", "olá")
            self.assertFalse(r["ok"])
            self.assertIn("área de transferência", r["detalhe"])
            self.assertFalse(self.pedir("type_text", "a" * 801)["ok"])      # passaria do tempo de uma resposta
            self.assertEqual(len(pc.feitos), 1)


class Programas(Base):
    def test_abrir(self):
        with self.em("windows") as pc:
            for acao in ("file_explorer", "open_settings", "task_manager", "open_run"):
                self.assertTrue(self.pedir(acao)["ok"])
            self.assertEqual(pc.feitos, [("abrir", str(self.pasta)), ("abrir", "ms-settings:"),
                                         ("abrir", "taskmgr.exe"), ("teclas", ("win", "r"))])
        with self.em("mac") as pc:
            self.pedir("open_settings")
            self.assertEqual(pc.comandos, [("open", "-b", "com.apple.systempreferences")])

    def test_executar_so_no_windows(self):                                      # 37
        for sistema in ("mac", "linux"):
            with self.em(sistema) as pc:
                r = self.pedir("open_run")
                self.assertFalse(r["ok"])
                self.assertIn("só existe no Windows", r["detalhe"])
                self.assertEqual(pc.feitos, [])

    def test_linux_sem_os_programas(self):
        with self.em("linux") as pc:
            with mock.patch.object(ajustes_pc.plataforma, "abrir", mock.Mock(side_effect=FileNotFoundError)):
                self.assertIn("xdg-open", self.pedir("file_explorer")["detalhe"])
            pc.programas = {"htop"}
            for acao in ("open_settings", "task_manager"):
                self.assertFalse(self.pedir(acao)["ok"])
            pc.programas = {"htop", "xterm"}
            self.assertTrue(self.pedir("task_manager")["ok"])
            self.assertEqual(pc.feitos, [("programa", ("xterm", "-e", "htop"))])


class Confirmar(Base):
    def test_so_o_clique_desliga(self):                                         # 15
        for sistema in SISTEMAS:
            for extra in ({}, {"confirmed": "yes", "confirm": True}):
                with self.subTest((sistema, extra)), self.em(sistema) as pc:
                    self.assertEqual(ajustes_pc.ferramenta({"action": "shutdown", **extra}), ESPERANDO)
                    self.assertEqual((len(pc.pedidos), pc.feitos), (1, []))
                    chave, titulo, detalhe, _executar = pc.pedidos[0]
                    self.assertEqual(chave, "shutdown")
                    self.assertLessEqual((len(titulo), len(detalhe)), (120, 300))
                    self.assertEqual("10 segundos" in detalhe, sistema == "windows")

    def test_depois_do_clique(self):
        esperado = {
            "windows": [("shutdown", "/r", "/t", "10"), ("shutdown", "/s", "/t", "10")],
            "mac": [("osascript", "-e", 'tell application "System Events" to restart'),
                    ("osascript", "-e", 'tell application "System Events" to shut down')],
            "linux": [("systemctl", "reboot", "--no-ask-password"), ("systemctl", "poweroff", "--no-ask-password")]}
        for sistema, comandos in esperado.items():
            with self.subTest(sistema), self.em(sistema) as pc:
                player = Player()
                for acao in ("restart", "shutdown"):
                    ajustes_pc.ferramenta({"action": acao}, player)
                    self.assertTrue(pc.pedidos[-1][3]())
                self.assertEqual((pc.comandos, player.falas), (comandos, []))
                self.assertEqual(desfazer.historico(), [])
                pc.quebrados[comandos[0][0]] = 1
                for *_, executar in pc.pedidos:
                    self.assertIn("não", executar())
                self.assertEqual(len(player.falas), 2)

    def test_um_pedido_por_vez(self):                                           # 16
        with self.em("windows") as pc:
            pc.pendente = "Fechar tudo"
            for acao in ("restart", "shutdown", "toggle_wifi"):
                r = self.pedir(acao)
                self.assertFalse(r["ok"])
                self.assertIn("Fechar tudo", r["detalhe"])
            self.assertEqual((pc.pedidos, pc.feitos), ([], []))

    def test_no_linux_nenhuma_tecla_com_o_aviso_na_tela(self):
        with self.em("linux") as pc:
            pc.pendente = "Desligar o computador"
            for acao, valor in (("enter", None), ("press_key", "enter"), ("pause_video", None), ("type_text", "oi")):
                self.assertFalse(self.pedir(acao, valor)["ok"])
            self.assertEqual((pc.feitos, pc.area), ([], "antigo"))

    def test_wifi_recusado(self):                                               # 17
        for sistema, programa in (("windows", "powershell"), ("mac", "networksetup"), ("linux", "nmcli")):
            with self.subTest(sistema), self.em(sistema) as pc:
                player = Player()
                self.assertEqual(ajustes_pc.ferramenta({"action": "toggle_wifi"}, player), ESPERANDO)
                rodar = pc.rodar

                def recusar(comando, **opcoes):
                    texto = " ".join(comando)
                    mexe = "Disable-" in texto or "-setairportpower" in texto or texto.endswith("wifi off")
                    return subprocess.CompletedProcess(comando, 1, "", "Access is denied") if mexe else \
                        rodar(comando, **opcoes)
                with mock.patch.object(subprocess, "run", recusar):
                    frase = pc.pedidos[0][3]()
                self.assertIn("não deixou desligar", frase)
                self.assertEqual("administrador" in frase, sistema == "windows")
                self.assertEqual(len(player.falas), 1)
                self.assertIn(frase, player.falas[0])
                self.assertTrue(pc.wifi)

    def test_wifi_ja_como_pedido(self):                                         # 18
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                r = self.pedir("toggle_wifi", "on")
                self.assertTrue(r["ok"])
                self.assertIn("já está ligado", r["detalhe"])
                pc.tem_wifi = False
                self.assertIn("não tem Wi-Fi", self.pedir("toggle_wifi")["detalhe"])
                self.assertEqual(pc.pedidos, [])

    def test_wifi_muda_e_confere(self):
        for sistema in SISTEMAS:
            with self.subTest(sistema), self.em(sistema) as pc:
                ajustes_pc.ferramenta({"action": "toggle_wifi", "value": "não"})
                self.assertIn("sem cabo", pc.pedidos[0][2])
                self.assertTrue(pc.wifi)
                self.assertIn("desligado", pc.pedidos[0][3]())
                self.assertFalse(pc.wifi)
                self.assertIn("já estava desligado", pc.pedidos[0][3]())
                ajustes_pc.ferramenta({"action": "toggle_wifi"})
                pc.wifi = True              # mudou entre o pedido e o clique: vale o estado do clique
                pc.pedidos[1][3]()
                self.assertFalse(pc.wifi)

    def test_wifi_que_diz_ok_e_nao_muda(self):
        with self.em("mac") as pc:
            ajustes_pc.ferramenta({"action": "toggle_wifi"})
            with mock.patch.object(ajustes_pc, "_ler_wifi", lambda: True):
                self.assertIn("não deixou", pc.pedidos[0][3]())

    def test_com_o_porteiro_de_verdade(self):
        pedir, pendente = confirmacao.pedir, confirmacao.titulo_pendente
        fim, linhas = threading.Event(), []

        def registrar(linha):
            linhas.append(linha)
            if "10 segundos" in linha:
                fim.set()
        self.addCleanup(confirmacao.ligar, None, None)
        with self.em("windows") as pc, mock.patch.object(confirmacao, "pedir", pedir), \
                mock.patch.object(confirmacao, "titulo_pendente", pendente):
            confirmacao.ligar(lambda *_a: None, lambda: None, registrar)
            self.assertEqual(self.pedir("shutdown")["situacao"], "esperando_confirmacao")
            self.assertIn("Desligar o computador", self.pedir("restart")["detalhe"])
            self.assertEqual(pc.comandos, [])
            confirmacao.responder(True)
            self.assertTrue(fim.wait(3), linhas)
            self.assertEqual(pc.comandos, [("shutdown", "/s", "/t", "10")])


class Entender(Base):
    def acao_de(self, frase, valor=None):
        acao, da_frase, _ = ajustes_pc._entender({"description": frase})
        return acao, da_frase

    def test_volume_por_extenso(self):                                          # 32, 33, 47
        with self.em("mac") as pc:
            pc.volume = 60
            r = self.pedir(description="abaixa o volume em 20")
            self.assertEqual((r["acao"], r["valor"]), ("volume_down", 40))
            for frase, final in (("coloca o volume em 20", 20), ("volume em 150", 100),
                                 ("aumenta o volume para 50", 50), ("põe o som em 35%", 35)):
                r = self.pedir(description=frase)
                self.assertEqual((r["ok"], r["valor"], pc.volume), (True, final, final))
            self.assertEqual(self.pedir(description="coloca o volume em 20", value=70)["valor"], 70)
            antes = pc.volume
            self.assertNotEqual(self.pedir(description="abre as sessões 3").get("acao"), "volume_set")
            self.assertEqual(pc.volume, antes)

    def test_frases(self):
        for frase, esperado in (
                ("deixa mais alto", ("volume_up", "")), ("Diminui o som", ("volume_down", "")),
                ("muta", ("mute", "")), ("tira o som", ("mute", "")), ("volta o som", ("unmute", "")),
                ("tira do mudo", ("unmute", "")), ("mais claro", ("brightness_up", "")),
                ("reduz o brilho", ("brightness_down", "")), ("apaga a tela", ("sleep_display", "")),
                ("modo escuro", ("dark_mode", "on")), ("coloca o modo claro", ("dark_mode", "off")),
                ("desliga o modo escuro", ("dark_mode", "off")), ("troca o tema", ("dark_mode", "")),
                ("fecha isso", ("close_window", "")), ("fecha essa janela aí", ("close_window", "")),
                ("fecha o programa", ("close_app", "")), ("tela cheia", ("full_screen", "")),
                ("mostra a área de trabalho", ("show_desktop", "")), ("minimiza", ("minimize", "")),
                ("maximiza isso", ("maximize", "")), ("atualiza a página", ("refresh_page", "")),
                ("abre uma aba", ("new_tab", "")), ("fecha a aba", ("close_tab", "")),
                ("tranca o computador", ("lock_screen", "")), ("tira um print", ("screenshot", "")),
                ("gerenciador de tarefas", ("task_manager", "")), ("desliga o PC", ("shutdown", "")),
                ("reinicia o computador", ("restart", "")), ("liga o Wi-Fi", ("toggle_wifi", "on")),
                ("desliga a internet", ("toggle_wifi", "off")), ("desliga o wi fi", ("toggle_wifi", "off")),
                ("turn off the computer", ("shutdown", "")), ("dá para fechar esta janela?", ("close_window", ""))):
            with self.subTest(frase):
                self.assertEqual(self.acao_de(frase), esperado)

    def test_negacao_e_pergunta(self):                                          # 34
        for frase in ("não desliga o computador", "o wifi está ligado?", "nunca reinicia o PC", "o som está mudo",
                      "o modo escuro está ligado?", "qual o volume?", "don't lock the computer",
                      "desbloqueia a tela", "unlock the screen"):
            with self.subTest(frase), self.em("mac") as pc:
                r = self.pedir(description=frase)
                self.assertFalse(r["ok"])
                self.assertEqual((r["sugestoes"], pc.feitos, pc.pedidos), ([], [], []))

    def test_nome_com_outra_grafia(self):                                       # 35
        for bruto, acao in (("Volume-Up", "volume_up"), (" fullscreen ", "full_screen"), ("volum_up", "volume_up"),
                            ("volumeup", "volume_up"), ("page down", "page_down"), ("PLAY_PAUSE", "pause_video"),
                            ("write_on_screen", "type_text"), ("reload_page_n", "reload_n")):
            self.assertEqual(ajustes_pc._entender({"action": bruto})[0], acao)

    def test_grafia_nunca_escolhe_o_perigoso(self):                             # 36
        for bruto, certa in (("shutdwn", "shutdown"), ("restrt", "restart"), ("clos_app", "close_app"),
                             ("toggle_wfi", "toggle_wifi"), ("close_tb", "close_tab"), ("typetext", "type_text")):
            with self.subTest(bruto), self.em("mac") as pc:
                r = self.pedir(bruto)
                self.assertFalse(r["ok"])
                self.assertIn(certa, r["sugestoes"])
                self.assertLessEqual(len(r["sugestoes"]), 5)
                self.assertEqual((pc.feitos, pc.pedidos), ([], []))

    def test_quase_o_nome_mas_o_contrario(self):
        for bruto in ("unlock_screen", "screen_on", "brightness_max"):
            self.assertEqual(ajustes_pc._entender({"action": bruto})[0], "")

    def test_action_errada_olha_a_descricao(self):
        with self.em("mac"):
            self.assertEqual(self.pedir("algo_inexistente", description="tira o som")["acao"], "mute")

    def test_nada_reconhecido(self):
        with self.em("mac") as pc:
            r = self.pedir("qzx")
            self.assertEqual((r["ok"], r["sugestoes"]), (False, []))
            self.assertIn("volume", r["detalhe"])
            self.assertEqual(pc.feitos, [])


class Geral(Base):
    def test_todo_nome_do_schema_tem_comportamento(self):                       # 40
        nomes = ajustes_pc.SCHEMA["properties"]["action"]["enum"]
        self.assertEqual((len(nomes), len(set(nomes))), (59, 59))
        for sistema in SISTEMAS:
            for nome in nomes:
                for valor in (None, "20", "on"):
                    with self.subTest((sistema, nome, valor)), self.em(sistema):
                        bruto = ajustes_pc.ferramenta({"action": nome, "value": valor}, Player())
                        r = json.loads(bruto)
                        self.assertIsInstance(r["ok"], bool)
                        self.assertTrue(r["detalhe"])
                        self.assertTrue(bruto == ESPERANDO or r["acao"] == nome)
        self.assertEqual(self.console.getvalue(), "")

    def test_toda_expressao_leva_a_uma_acao(self):
        for frase, (acao, _valor) in ajustes_pc._EXPRESSOES.items():
            self.assertIn(acao, ajustes_pc._ACOES, frase)
        total = sum(len(falas.split("|")) for _, _, falas in ajustes_pc._FALAS)
        self.assertEqual(len(ajustes_pc._EXPRESSOES), total, "duas expressões viraram a mesma")

    def test_prazo_estourado(self):                                             # 38
        for sistema, programa, acao in (("mac", "osascript", "volume_set"), ("linux", "gsettings", "dark_mode"),
                                        ("windows", "powershell", "brightness_up"), ("linux", "nmcli", "toggle_wifi")):
            with self.subTest((sistema, acao)), self.em(sistema) as pc:
                pc.quebrados[programa] = subprocess.TimeoutExpired(programa, 5)
                r = self.pedir(acao, "30")
                self.assertFalse(r["ok"])
                self.assertNotIn("Timeout", r["detalhe"])

    def test_entradas_estranhas(self):                                          # 39
        with self.em("mac"):
            for parametros in (None, {}, [], {"action": None}, {"action": 7}, {"action": ["mute"]},
                               {"action": "volume_set", "value": {"a": 1}},
                               {"action": "copy", "press_enter": object()}):
                r = json.loads(ajustes_pc.ferramenta(parametros, None))
                self.assertIn("detalhe", r)

    def test_registro_na_tela(self):
        class Quebrado:
            def write_log(self, _linha):
                raise RuntimeError("janela fechada")
        with self.em("mac"):
            player = Player()
            self.pedir("volume_up", player=player)
            self.pedir("shutdown", player=player)
            self.assertEqual(player.linhas, ["SYS: volume_up", "SYS: shutdown"])
            self.assertTrue(self.pedir("volume_down", player=Quebrado())["ok"])

    def test_descricao_diz_o_que_o_modelo_precisa(self):
        for trecho in ("musica", "casa", "computer_control", "undo", "restart", "shutdown", "toggle_wifi",
                       "description", "click"):
            self.assertIn(trecho, ajustes_pc.DESCRICAO)
        self.assertEqual(set(ajustes_pc.SCHEMA["properties"]), {"action", "description", "value", "press_enter"})
        self.assertNotIn("required", ajustes_pc.SCHEMA)


if __name__ == "__main__":
    unittest.main()
