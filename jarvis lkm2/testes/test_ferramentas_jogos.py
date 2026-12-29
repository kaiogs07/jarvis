"""Jogos da Steam e da Epic em um computador de mentira: pastas temporárias, sistema, loja e relógio simulados.

Nada aqui abre programa, usa a rede, agenda ou desliga. Os jogos são inventados.
"""

import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import lembretes, plataforma  # noqa: E402
from jarvis.ferramentas import jogos  # noqa: E402
from jarvis.nucleo import confirmacao  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
PEDIR_DE_VERDADE, ESPERAR_DE_VERDADE = confirmacao.pedir, jogos._esperar


class Relogio:
    """Tempo que só anda quando alguém espera. `em` marca algo para acontecer no meio de uma espera."""

    def __init__(self):
        self.agora = 1000.0
        self.marcados = []

    def em(self, segundos, funcao):
        self.marcados.append((self.agora + segundos, funcao))

    def esperar(self, segundos, parar=None):
        fim = self.agora + segundos
        while not (parar is not None and parar.is_set()):
            vencidos = sorted((m for m in self.marcados if m[0] <= fim), key=lambda m: m[0])
            if not vencidos:
                self.agora = max(self.agora, fim)
                return False
            self.marcados.remove(vencidos[0])
            self.agora = max(self.agora, vencidos[0][0])
            vencidos[0][1]()
        return True


def feito(codigo=0, saida=b"", erro=b""):
    return subprocess.CompletedProcess([], codigo, saida, erro)


class Computador(unittest.TestCase):
    """Um computador vazio; cada teste instala o que precisa. O padrão é um Mac com a Steam aberta."""
    sistema = "MAC"

    def setUp(self):
        temporaria = tempfile.TemporaryDirectory(prefix="jogos de teste ")
        self.addCleanup(temporaria.cleanup)
        self.base = Path(temporaria.name).resolve()
        self.casa = self.base / "casa"
        self.casa.mkdir()
        self.programas = self.base / "Programas"
        self.programas.mkdir()

        self.abertos = []               # endereços entregues ao sistema, com o instante
        self.iniciados = []             # programas abertos
        self.comandos = []              # comandos do agendador
        self.avisos = []
        self.registro = []
        self.desligou = []
        self.no_caminho = {}
        self.loja = OSError("sem rede")      # ou a lista de itens, ou os bytes da resposta
        self.consultas = []
        self.steam_no_ar = True
        self.ao_abrir = lambda endereco: None
        self.agendador = lambda comando, entrada: self.fail(f"comando inesperado: {comando}")
        self.relogio = Relogio()
        self.confirmacoes = []

        self.trocar(Path, "home", lambda: self.casa)
        for nome in ("WINDOWS", "MAC", "LINUX"):
            self.trocar(plataforma, nome, nome == self.sistema)
        self.trocar(plataforma, "NOME", {"WINDOWS": "Windows", "MAC": "macOS", "LINUX": "Linux"}[self.sistema])
        self.trocar(plataforma, "abrir", self._abrir)
        self.trocar(plataforma, "processo_rodando", lambda nome: self.steam_no_ar)
        self.trocar(plataforma, "achar_programa", lambda nome: self.no_caminho.get(nome, ""))
        self.trocar(plataforma, "desligar_computador", self.desligou.append)
        self.trocar(plataforma, "cancelar_desligamento", lambda: False)
        self.trocar(subprocess, "run", self._rodar)
        self.trocar(subprocess, "Popen", self._popen)
        self.trocar(lembretes, "anunciar", lambda titulo, texto, instrucao: self.avisos.append(texto))
        self.trocar(confirmacao, "pedir", self._confirmar)
        self.trocar(jogos, "ARQUIVO", self.base / "dados" / "jogos.json")
        self.trocar(jogos, "_pastas_de_aplicativos", lambda: [self.programas])
        self.trocar(jogos, "_steam_fora_da_casa", lambda: [])
        self.trocar(jogos, "_agora", lambda: self.relogio.agora)
        self.trocar(jogos, "_hora_de_parede", lambda: self.relogio.agora)
        self.trocar(jogos, "_esperar", self.relogio.esperar)
        self.trocar(jogos, "_vigia", None)
        self.trocar(jogos.urllib.request, "urlopen", self._urlopen)
        self.trocar(sys, "stdout", io.StringIO())
        ambiente = {k: v for k, v in os.environ.items() if not k.lower().startswith(("program", "localappdata"))}
        remendo = mock.patch.dict(os.environ, ambiente, clear=True)
        remendo.start()
        self.addCleanup(remendo.stop)
        self.instalar_programas()

    def trocar(self, alvo, nome, valor):
        remendo = mock.patch.object(alvo, nome, valor)
        remendo.start()
        self.addCleanup(remendo.stop)

    # ---- dublês

    def _abrir(self, endereco):
        self.abertos.append((self.relogio.agora, endereco))
        self.ao_abrir(endereco)

    def _popen(self, comando, **_):
        self.iniciados.append(comando)

    def _rodar(self, comando, input=None, **opcoes):
        self.assertIsInstance(comando, list)
        self.assertNotIn("shell", opcoes)
        self.assertLessEqual(opcoes["timeout"], 10)
        if comando[0] == "open":
            self.iniciados.append(comando)
            return feito()
        self.comandos.append(comando)
        return self.agendador(comando, input)

    def _urlopen(self, pedido, timeout=None):
        self.consultas.append(pedido)
        if isinstance(self.loja, Exception):
            raise self.loja
        corpo = self.loja if isinstance(self.loja, bytes) else json.dumps({"items": self.loja}).encode()
        return io.BytesIO(corpo)

    def _confirmar(self, chave, titulo, detalhe, executar):
        self.confirmacoes.append((chave, titulo, detalhe, executar))
        return json.dumps({"ok": True, "situacao": "esperando_confirmacao", "confirmar": titulo,
                           "detalhe": "Esperando o seu clique."})

    # ---- montagem do computador

    def instalar_programas(self):
        self.dados_steam = self.casa / "Library/Application Support/Steam"
        self.dados_epic = self.casa / "Library/Application Support/Epic/EpicGamesLauncher/Data/Manifests"
        for nome in ("Steam.app", "Epic Games Launcher.app"):
            (self.programas / nome).mkdir()

    def jogo(self, numero, nome, sinais=4, pasta=None, **campos):
        """Escreve o manifesto de um jogo da Steam."""
        pasta = (pasta or self.dados_steam) / "steamapps"
        pasta.mkdir(parents=True, exist_ok=True)
        linhas = {"appid": numero, "name": nome, **({} if sinais is None else {"StateFlags": sinais}), **campos}
        corpo = "".join(f'\t"{k}"\t\t"{v}"\n' for k, v in linhas.items())
        arquivo = pasta / f"appmanifest_{numero}.acf"
        arquivo.write_text(f'"AppState"\n{{\n{corpo}\t"UserConfig"\n\t{{\n\t}}\n}}\n', encoding="utf-8")
        return arquivo

    def jogo_epic(self, ident, nome=None, **campos):
        self.dados_epic.mkdir(parents=True, exist_ok=True)
        dados = {"AppName": ident, **({"DisplayName": nome} if nome else {}), **campos}
        (self.dados_epic / f"{ident}.item").write_text(json.dumps(dados), encoding="utf-8")

    def bibliotecas(self, *pastas):
        blocos = "".join('"%d" { "path" "%s" }\n' % (i, str(p).replace("\\", "\\\\")) for i, p in enumerate(pastas))
        (self.dados_steam / "steamapps").mkdir(parents=True, exist_ok=True)
        (self.dados_steam / "steamapps/libraryfolders.vdf").write_text(
            f'"libraryfolders"\n{{\n{blocos}}}\n', encoding="utf-8")

    # ---- uso

    def pedir(self, **parametros):
        player = types.SimpleNamespace(write_log=self.registro.append)
        texto = jogos.ferramenta(parametros, player=player)
        saida = json.loads(texto)
        self.assertIsInstance(saida["ok"], bool)
        self.assertTrue(saida["detalhe"].strip())
        self.assertNotIn(str(self.casa), texto)
        return saida

    def enderecos(self):
        return [e for _, e in self.abertos]

    def nada_aberto(self):
        self.assertEqual((self.abertos, self.iniciados), ([], []))


class Leitura(Computador):
    def test_01_duas_bibliotecas(self):
        outra = self.base / "Disco Dois"
        self.jogo(10, "Aurora")
        self.jogo(20, "Nave Perdida", pasta=outra)
        self.bibliotecas(self.dados_steam, outra)
        saida = self.pedir(action="list", platform="steam")
        self.assertEqual([j["nome"] for j in saida["jogos"]], ["Aurora", "Nave Perdida"])
        self.assertEqual(saida["total"], {"steam": 2, "epic": 0})
        self.nada_aberto()

    def test_02_disco_desligado(self):
        self.jogo(10, "Aurora")
        self.bibliotecas(self.dados_steam, self.base / "não existe")
        self.assertEqual(self.pedir(action="list")["total"]["steam"], 1)

    def test_03_mesma_biblioteca_por_atalho(self):
        self.jogo(10, "Aurora")
        atalho = self.base / "atalho"
        atalho.symlink_to(self.dados_steam, target_is_directory=True)
        self.bibliotecas(self.dados_steam, atalho)
        self.assertEqual(len(jogos._bibliotecas(self.dados_steam)), 1)
        self.assertEqual(len(self.pedir(action="list")["jogos"]), 1)

    def test_mesmo_jogo_em_dois_discos(self):
        outra = self.base / "Disco Dois"
        self.jogo(10, "Aurora")
        self.jogo(10, "Aurora", pasta=outra)
        self.bibliotecas(self.dados_steam, outra)
        self.assertEqual(self.pedir(action="list")["total"]["steam"], 1)

    def test_04_manifesto_cortado_ou_sem_nome(self):
        inteiro = self.jogo(10, "Cortado").read_text(encoding="utf-8")
        (self.dados_steam / "steamapps/appmanifest_10.acf").write_text(inteiro[:len(inteiro) // 2], encoding="utf-8")
        self.jogo(20, "")
        self.jogo(30, "Nave Perdida")
        (self.dados_steam / "steamapps/appmanifest_40.acf").write_bytes(
            b'"AppState" { "appid" "40" "name" "Vale \xff" }')
        self.assertEqual([j["id"] for j in self.pedir(action="list")["jogos"]], ["30", "40"])

    def test_05_o_que_nao_e_jogo(self):
        self.jogo(228980, "Componentes Comuns")
        for i, nome in enumerate(("Proton 9.0", "Proton Experimental", "Proton Hotfix", "Proton EasyAntiCheat Runtime",
                                  "Steam Linux Runtime 3.0 (sniper)")):
            self.jogo(100 + i, nome)
        self.jogo(200, "Proton Azul")
        saida = self.pedir(action="list")
        self.assertEqual([j["nome"] for j in saida["jogos"]], ["Proton Azul"])
        self.assertEqual(saida["total"]["steam"], 1)

    def test_06_epic(self):
        self.jogo_epic("a1", "Aurora")
        self.jogo_epic("SemNome")
        self.jogo_epic("extra", "Aurora - Trilha", MainGameAppName="a1")
        self.jogo_epic("proprio", "Maré", MainGameAppName="proprio")
        (self.dados_epic / "ruim.item").write_text("{", encoding="utf-8")
        (self.dados_epic / "lista.item").write_text("[1]", encoding="utf-8")
        saida = self.pedir(action="list", platform="epic")
        self.assertEqual([j["nome"] for j in saida["jogos"]], ["Aurora", "Maré", "SemNome"])
        self.assertEqual({j["estado"] for j in saida["jogos"]}, {"desconhecido"})
        self.assertIsNone(saida["jogos"][0]["tamanho_gb"])

    def test_07_uma_loja_falta(self):
        shutil.rmtree(self.programas / "Steam.app")
        self.jogo_epic("a1", "Aurora")
        saida = self.pedir(action="list")
        self.assertTrue(saida["ok"])
        self.assertEqual(saida["avisos"], ["Não encontrei a Steam neste computador."])
        saida = self.pedir(action="list", platform="steam")
        self.assertFalse(saida["ok"])
        self.assertIn("Não encontrei a Steam", saida["detalhe"])

    def test_08_quarenta_jogos(self):
        for i in range(40):
            self.jogo(100 + i, f"Jogo {chr(65 + i // 26)}{chr(65 + i % 26)}")
        saida = self.pedir(action="list", platform="steam")
        self.assertEqual((saida["total"]["steam"], len(saida["jogos"])), (40, 30))
        self.assertEqual(saida["detalhe"].count("Jogo "), 8)
        self.assertIn("mais 32", saida["detalhe"])

    def test_loja_sem_jogos(self):
        saida = self.pedir(action="list")
        self.assertTrue(saida["ok"])
        self.assertEqual(saida["detalhe"].count("não há nenhum jogo instalado"), 2)

    def test_lista_de_bibliotecas_ilegivel_usa_a_copia(self):
        outra = self.base / "Dois"
        self.jogo(10, "Aurora")
        self.jogo(20, "Maré", pasta=outra)
        self.bibliotecas(self.dados_steam, outra)
        original = self.dados_steam / "steamapps/libraryfolders.vdf"
        (self.dados_steam / "config").mkdir()
        shutil.copy(original, self.dados_steam / "config/libraryfolders.vdf")
        original.write_text('"libraryfolders" { "0" {', encoding="utf-8")
        self.assertEqual(self.pedir(action="list")["total"]["steam"], 2)
        (self.dados_steam / "config/libraryfolders.vdf").unlink()
        self.assertEqual(self.pedir(action="list")["total"]["steam"], 1)

    def test_barras_dobradas_e_aspas(self):
        arquivo = self.base / "x.vdf"
        arquivo.write_text(r'"A" { "path" "D:\\Jogos\\Steam" "name" "O \"Rio\"" }', encoding="utf-8")
        self.assertEqual(jogos._ler_vdf(arquivo), {"a": {"path": r"D:\Jogos\Steam", "name": 'O "Rio"'}})

    def test_tamanho(self):
        self.jogo(10, "Aurora", SizeOnDisk=int(12.34 * 1024 ** 3))
        self.assertEqual(self.pedir(action="list")["jogos"][0]["tamanho_gb"], 12.3)

    def test_estados(self):
        casos = {4: "em_dia", 6: "pendente", 1026: "baixando", 1538: "pausado", 516: "pausado", 1030: "baixando",
                 1048582: "baixando", 36: "com_problema", 68: "em_dia", 2052: "desinstalando", 0: "desconhecido",
                 None: "desconhecido"}
        for i, sinais in enumerate(casos):
            self.jogo(100 + i, f"Jogo {i}", sinais)
        lidos = {j["id"]: j["estado"] for j in self.pedir(action="list")["jogos"]}
        self.assertEqual(lidos, {str(100 + i): estado for i, estado in enumerate(casos.values())})


class ComputadorWindows(Computador):
    """O registro também é de mentira: `valores` diz o que há em cada chave."""
    sistema = "WINDOWS"

    def instalar_programas(self):
        self.dados_steam = self.base / "Steam do Registro"
        self.dados_epic = self.base / "ProgramData/Epic/EpicGamesLauncher/Data/Manifests"
        self.valores = {}
        falso = types.ModuleType("winreg")
        falso.HKEY_LOCAL_MACHINE, falso.HKEY_CURRENT_USER = "HKLM", "HKCU"

        def abrir(raiz, chave):
            if (raiz, chave) not in self.valores:
                raise FileNotFoundError(chave)
            return mock.MagicMock(__enter__=lambda s: (raiz, chave))
        falso.OpenKey = abrir
        falso.QueryValueEx = lambda aberta, nome: (self.valores[aberta][nome], 1)
        remendo = mock.patch.dict(sys.modules, {"winreg": falso})
        remendo.start()
        self.addCleanup(remendo.stop)


class LugaresNoWindows(ComputadorWindows):
    def test_steam_pelo_registro_do_usuario(self):
        self.valores["HKCU", r"Software\Valve\Steam"] = {"SteamPath": str(self.dados_steam)}
        self.jogo(10, "Aurora")
        (self.dados_steam / "steam.exe").touch()
        self.assertEqual(jogos._programa_da_steam(), [str(self.dados_steam / "steam.exe")])
        self.assertEqual(self.pedir(action="list")["total"]["steam"], 1)

    def test_vale_a_pasta_com_o_programa(self):
        velha = self.base / "Programas" / "Steam"
        (velha / "steamapps").mkdir(parents=True)
        os.environ["ProgramFiles(x86)"] = str(self.base / "Programas")
        self.assertEqual(jogos._pasta_da_steam(), velha)      # sem o programa em lugar nenhum, servem os dados
        self.valores["HKLM", r"SOFTWARE\WOW6432Node\Valve\Steam"] = {"InstallPath": str(self.dados_steam)}
        self.dados_steam.mkdir()
        (self.dados_steam / "steam.exe").touch()
        self.assertEqual(jogos._pasta_da_steam(), self.dados_steam)

    def test_variavel_vazia_nao_vira_pasta_atual(self):
        os.environ["ProgramFiles(x86)"] = ""
        self.assertEqual(jogos._do_ambiente("ProgramFiles(x86)", "ProgramFiles"), [])

    def test_dados_sem_programa(self):
        os.environ["ProgramFiles"] = str(self.base)
        self.dados_steam = self.base / "Steam"
        self.jogo(10, "Aurora", 6)
        self.steam_no_ar = False
        self.assertTrue(self.pedir(action="list")["ok"])
        self.assertIn("não encontrei o programa", self.pedir(action="update", platform="steam")["detalhe"])
        self.assertFalse(self.pedir(action="install", app_id="77")["ok"])
        self.nada_aberto()

    def test_protocolo_sem_dono_vai_para_o_programa(self):
        self.valores["HKCU", r"Software\Valve\Steam"] = {"SteamPath": str(self.dados_steam)}
        self.dados_steam.mkdir()
        programa = self.dados_steam / "steam.exe"
        programa.touch()
        self.ao_abrir = mock.Mock(side_effect=OSError("sem dono"))
        self.assertTrue(self.pedir(action="install", app_id="77")["ok"])
        self.assertEqual(self.iniciados, [[str(programa), "steam://install/77"]])

    def test_epic(self):
        os.environ["ProgramData"] = str(self.base / "ProgramData")
        os.environ["LOCALAPPDATA"] = str(self.base / "Local")
        programa = self.base / "Local/EpicGamesLauncher/Portal/Binaries/Win64/EpicGamesLauncher.exe"
        programa.parent.mkdir(parents=True)
        programa.touch()
        self.jogo_epic("a1", "Aurora")
        self.assertTrue(self.pedir(action="update", platform="epic")["ok"])
        self.assertEqual(self.iniciados, [[str(programa)]])

    def test_steam_abre_quieta(self):
        self.valores["HKCU", r"Software\Valve\Steam"] = {"SteamPath": str(self.dados_steam)}
        self.jogo(10, "Aurora")
        (self.dados_steam / "steam.exe").touch()
        self.steam_no_ar = False
        self.pedir(action="update", platform="steam")
        self.assertEqual(self.iniciados, [[str(self.dados_steam / "steam.exe"), "-silent"]])


class LugaresNoLinux(Computador):
    sistema = "LINUX"

    def instalar_programas(self):
        self.dados_steam = self.casa / ".local/share/Steam"
        self.dados_epic = self.base / "nunca"

    def test_30_epic_no_linux(self):
        for acao in ("list", "update", "install", "download_status"):
            saida = self.pedir(action=acao, platform="epic", game_name="Aurora")
            self.assertFalse(saida["ok"])
            self.assertIn("Linux", saida["detalhe"])
        self.nada_aberto()

    def test_heroic(self):
        self.no_caminho["heroic"] = "/usr/bin/heroic"
        saida = self.pedir(action="update", platform="epic")
        self.assertTrue(saida["ok"])
        self.assertIn("Heroic", saida["detalhe"])
        self.assertEqual(self.iniciados, [["/usr/bin/heroic"]])

    def test_programa_da_steam(self):
        self.assertEqual(jogos._programa_da_steam(), [])
        self.jogo(10, "Aurora")
        roteiro = self.dados_steam / "steam.sh"
        roteiro.touch()
        self.assertEqual(jogos._programa_da_steam(), [str(roteiro)])
        flatpak = self.casa / ".local/share/flatpak/exports/bin/com.valvesoftware.Steam"
        flatpak.parent.mkdir(parents=True)
        flatpak.touch()
        self.assertEqual(jogos._programa_da_steam(), [str(flatpak)])
        self.no_caminho["steam"] = "/usr/bin/steam"
        self.assertEqual(jogos._programa_da_steam(), ["/usr/bin/steam"])

    def test_jogo_de_windows_serve_pelo_proton(self):
        self.no_caminho["steam"] = "/usr/bin/steam"
        self.loja = [{"type": "app", "id": 7, "name": "Aurora", "platforms": {"windows": True, "linux": False}}]
        self.assertTrue(self.pedir(action="install", game_name="Aurora")["ok"])


class AcharOJogo(Computador):
    def test_09_a_11_niveis(self):
        self.assertEqual(jogos._nivel("aurora 2", "Aurora II"), jogos.IGUAL)
        self.assertEqual(jogos._nivel("ÁURORA: 2", "Aurora™ II"), jogos.IGUAL)
        self.assertEqual(jogos._nivel("escuro vale", "Vale Escuro III"), jogos.PALAVRAS)
        self.assertEqual(jogos._nivel("vale escu", "Vale Escuro III"), jogos.PALAVRAS)
        self.assertEqual(jogos._nivel("val", "Vale Escuro III"), 0)      # começo de palavra só com 4 letras
        self.assertEqual(jogos._nivel("ve3", "Vale Escuro III"), jogos.SIGLA)
        self.assertEqual(jogos._nivel("nave perdda", "Nave Perdida"), jogos.PARECIDO)
        self.assertEqual(jogos._nivel("rio", "Império"), 0)
        self.assertEqual(jogos._nivel("aurora 3", "Aurora II"), 0)      # outro jogo da série
        self.assertEqual(jogos._nivel("", "Aurora"), 0)

    def test_11_pedaco_de_palavra_nao_serve(self):
        self.jogo(10, "Império", 6)
        self.assertFalse(self.pedir(action="update", game_name="rio")["ok"])
        self.nada_aberto()

    def test_12_ambiguo(self):
        self.jogo(10, "Aurora I", 6)
        self.jogo(20, "Aurora II", 6)
        for acao in ("update", "install"):
            saida = self.pedir(action=acao, game_name="aurora")
            self.assertFalse(saida["ok"])
            self.assertEqual([c["id"] for c in saida["candidatos"]], ["10", "20"])
        self.nada_aberto()

    def test_13_nome_identico_em_segundo_lugar(self):
        self.loja = [{"type": "app", "id": 1, "name": "Aurora: Trilha"}, {"type": "app", "id": 2, "name": "Aurora"}]
        saida = self.pedir(action="install", game_name="Aurora")
        self.assertEqual(saida["jogo"], {"nome": "Aurora", "id": "2"})
        self.assertEqual(self.enderecos(), ["steam://install/2"])

    def test_14_so_nomes_diferentes(self):
        self.loja = [{"type": "app", "id": i, "name": f"Castelo {i}"} for i in range(1, 8)]
        saida = self.pedir(action="install", game_name="Aurora")
        self.assertFalse(saida["ok"])
        self.assertEqual([c["id"] for c in saida["candidatos"]], ["1", "2", "3", "4", "5"])
        self.nada_aberto()

    def test_14_pacote_nao_conta(self):
        self.loja = [{"type": "sub", "id": 9, "name": "Aurora"}]
        saida = self.pedir(action="install", game_name="Aurora")
        self.assertFalse(saida["ok"])
        self.assertIn("Não achei", saida["detalhe"])
        self.nada_aberto()

    def test_15_loja_fora_do_ar_ou_estranha(self):
        for resposta in (OSError("sem rede"), b"<html>", b'{"outra": 1}', b'{"items": [3]}',
                         b" " * (jogos.MAX_RESPOSTA_DA_LOJA + 1)):
            self.loja = resposta
            saida = self.pedir(action="install", game_name="Aurora")
            self.assertFalse(saida["ok"])
            self.assertIn("Não deu para consultar a loja", saida["detalhe"])
        self.nada_aberto()

    def test_15_loja_que_nao_termina_de_responder(self):
        solta = threading.Event()
        self.addCleanup(solta.set)
        self.trocar(jogos, "PRAZO_LOJA", 0.05)
        self.trocar(jogos, "_consultar_loja", lambda nome: solta.wait(5) and [])
        self.assertIn("Não deu para consultar a loja", self.pedir(action="install", game_name="Aurora")["detalhe"])

    def test_como_a_loja_e_consultada(self):
        self.loja = []
        self.pedir(action="install", game_name="Vale & Rio")
        pedido = self.consultas[0]
        self.assertEqual(pedido.full_url, "https://store.steampowered.com/api/storesearch/"
                                          "?term=Vale+%26+Rio&l=brazilian&cc=BR")
        self.assertIn("Mozilla", pedido.get_header("User-agent"))
        self.assertEqual(len(self.consultas), 1)

    def test_16_sem_versao_para_o_mac(self):
        self.loja = [{"type": "app", "id": 7, "name": "Aurora", "platforms": {"windows": True, "mac": False}}]
        saida = self.pedir(action="install", game_name="Aurora")
        self.assertFalse(saida["ok"])
        self.assertIn("macOS", saida["detalhe"])
        self.nada_aberto()

    def test_17_o_primeiro_da_serie_com_o_segundo_instalado(self):
        self.jogo(20, "Aurora II", 6)
        self.loja = [{"type": "app", "id": 20, "name": "Aurora II"}, {"type": "app", "id": 10, "name": "Aurora"}]
        self.pedir(action="install", game_name="aurora")
        self.assertEqual(self.enderecos(), ["steam://install/10"])

    def test_17_sem_loja_vale_o_instalado(self):
        self.jogo(20, "Aurora II")
        saida = self.pedir(action="install", game_name="aurora")
        self.assertEqual(saida["jogo"]["id"], "20")
        self.assertIn("já está instalado", saida["detalhe"])
        self.nada_aberto()

    def test_18_nome_filtra_a_lista(self):
        for numero, nome in ((10, "Aurora"), (20, "Aurora II"), (30, "Império"), (40, "Maré")):
            self.jogo(numero, nome)
        saida = self.pedir(action="list", game_name="aurora")
        self.assertEqual([j["id"] for j in saida["jogos"]], ["10", "20"])
        self.assertNotIn("candidatos", saida)
        self.assertEqual(self.pedir(action="list", game_name="zebra")["jogos"], [])

    def test_mesmo_nome_nas_duas_lojas(self):
        self.jogo(10, "Aurora", 6)
        self.jogo_epic("a1", "Aurora")
        saida = self.pedir(action="update", game_name="aurora")
        self.assertIn("Aurora (Steam) e Aurora (Epic)", saida["detalhe"])
        self.nada_aberto()


class Andamento(Computador):
    def test_grupos_e_progresso(self):
        self.jogo(10, "Aurora", 1026, BytesToDownload=200, BytesDownloaded=90)
        self.jogo(20, "Maré", 6)
        self.jogo(30, "Nave", 516, BytesToDownload=0)
        self.jogo(40, "Pronto", 4)
        saida = self.pedir(action="download_status", platform="steam")
        self.assertEqual(saida["baixando"], [{"nome": "Aurora", "id": "10", "progresso": 45}])
        self.assertEqual([j["nome"] for j in saida["pendentes"]], ["Maré"])
        self.assertEqual(saida["pausados"], [{"nome": "Nave", "id": "30", "progresso": None}])
        self.assertIn("cerca de 45%", saida["detalhe"])
        self.nada_aberto()

    def test_nada_pendente_e_aviso_da_epic(self):
        self.jogo(10, "Aurora")
        self.jogo_epic("a1", "Maré")
        saida = self.pedir(action="download_status")
        self.assertTrue(saida["ok"])
        self.assertIn("Não há download", saida["detalhe"])
        self.assertIn("só aparece no programa dela", saida["avisos"][0])

    def test_so_a_epic_nao_da(self):
        self.jogo_epic("a1", "Maré")
        self.assertFalse(self.pedir(action="download_status", platform="epic")["ok"])


class Instalar(Computador):
    def test_19_so_com_o_numero(self):
        saida = self.pedir(action="install", app_id="12345")
        self.assertEqual(self.enderecos(), ["steam://install/12345"])
        self.assertTrue(saida["ok"] and saida["precisa_do_usuario"])
        self.assertEqual(saida["jogo"]["id"], "12345")

    def test_20_numero_invalido(self):
        for numero in ("12;x", "../1", "-5", "12345678901", "²", 1.5):
            self.assertFalse(self.pedir(action="install", app_id=numero)["ok"], numero)
        self.nada_aberto()

    def test_21_e_33_sem_nome_nem_numero(self):
        saida = self.pedir(action="install", platform="both")
        self.assertFalse(saida["ok"])
        self.assertIn("nome do jogo", saida["detalhe"])
        self.nada_aberto()

    def test_22_ja_em_dia(self):
        self.jogo(10, "Vale Escuro III")
        for nome in ("vale escuro 3", "ve3"):
            saida = self.pedir(action="install", game_name=nome)
            self.assertTrue(saida["ok"])
            self.assertIn("já está instalado e em dia", saida["detalhe"])
        self.nada_aberto()

    def test_ja_instalado_mas_pendente_vira_atualizacao(self):
        self.jogo(10, "Aurora", 6)
        self.jogo(20, "Maré", 6)
        saida = self.pedir(action="install", game_name="aurora")
        self.assertIn("já está instalado", saida["detalhe"])
        self.assertEqual(self.enderecos(), ["steam://update/10", "steam://open/downloads"])

    def test_achado_na_loja_que_ja_esta_aqui(self):
        self.jogo(10, "Edição Completa do Vale")
        self.loja = [{"type": "app", "id": 10, "name": "Aurora"}]
        self.assertIn("já está instalado", self.pedir(action="install", game_name="aurora")["detalhe"])
        self.nada_aberto()

    def test_32_numero_que_nao_e_texto(self):
        self.pedir(action="install", app_id=12345)
        self.pedir(action="install", app_id=12345.0)
        self.assertEqual(self.enderecos(), ["steam://install/12345"] * 2)

    def test_epic_so_abre_o_programa(self):
        saida = self.pedir(action="install", platform="epic", game_name="Maré")
        self.assertEqual((saida["ok"], saida["precisa_do_usuario"]), (False, True))
        self.assertEqual(self.iniciados, [["open", "-a", str(self.programas / "Epic Games Launcher.app")]])
        self.assertEqual(self.abertos, [])

    def test_instalado_so_na_epic(self):
        self.jogo_epic("a1", "Maré")
        saida = self.pedir(action="install", game_name="Maré")
        self.assertIn("pela Epic", saida["detalhe"])
        self.assertFalse(self.pedir(action="install", game_name="Maré", platform="epic")["precisa_do_usuario"])
        self.nada_aberto()
        self.loja = [{"type": "app", "id": 7, "name": "Maré"}]
        self.pedir(action="install", game_name="Maré", platform="steam")
        self.assertEqual(self.enderecos(), ["steam://install/7"])

    def test_sem_a_steam(self):
        shutil.rmtree(self.programas / "Steam.app")
        saida = self.pedir(action="install", game_name="Aurora")
        self.assertIn("Não encontrei a Steam", saida["detalhe"])
        self.nada_aberto()


class Atualizar(Computador):
    def test_23_nao_instalado(self):
        self.jogo(10, "Aurora", 6)
        saida = self.pedir(action="update", game_name="Castelo")
        self.assertFalse(saida["ok"])
        self.assertIn("não está instalado", saida["detalhe"])
        self.assertEqual(self.consultas, [])
        self.nada_aberto()

    def test_24_cada_um_no_seu_grupo(self):
        self.jogo(10, "Aurora", 4)
        self.jogo(20, "Maré", 6)
        self.jogo(30, "Nave", 1030)
        self.jogo(40, "Velho", 2052)
        saida = self.pedir(action="update", platform="steam")
        self.assertEqual((saida["em_dia"], saida["pedidos"], saida["baixando"], saida["falhas"]),
                         (["Aurora"], ["Maré"], ["Nave"], []))
        self.assertEqual(self.enderecos()[0], "steam://update/20")
        self.assertIn("Velho", saida["avisos"][0])
        self.assertTrue(saida["ok"])

    def test_25_steam_que_nao_abre(self):
        self.jogo(10, "Aurora", 6)
        self.steam_no_ar = False
        inicio = self.relogio.agora
        saida = self.pedir(action="update", platform="steam")
        self.assertFalse(saida["ok"])
        self.assertIn("não respondeu", saida["detalhe"])
        self.assertAlmostEqual(self.relogio.agora - inicio, 20, delta=1)
        self.assertEqual(self.abertos, [])

    def test_26_comecou(self):
        self.jogo(10, "Aurora", 6)
        self.ao_abrir = lambda e: self.relogio.em(2, lambda: self.jogo(10, "Aurora", 1026))
        saida = self.pedir(action="update", game_name="aurora")
        self.assertIn("começou a atualizar Aurora", saida["detalhe"])
        self.assertNotIn("steam://open/downloads", self.enderecos())

    def test_27_pedido_sem_sinal_de_comeco(self):
        self.jogo(10, "Aurora", 6)
        inicio = self.relogio.agora
        saida = self.pedir(action="update", game_name="aurora")
        self.assertTrue(saida["ok"])
        self.assertIn("ainda não vi o download começar", saida["detalhe"])
        self.assertEqual(self.enderecos().count("steam://open/downloads"), 1)
        self.assertAlmostEqual(self.relogio.agora - inicio, 8, delta=1)

    def test_28_epic_nunca_abre_os_jogos(self):
        for i in range(12):
            self.jogo_epic(f"jogo{i}", f"Jogo {i}")
        saida = self.pedir(action="update", platform="epic")
        self.assertTrue(saida["ok"])
        self.assertEqual(self.iniciados, [["open", "-g", "-a", str(self.programas / "Epic Games Launcher.app")]])
        self.assertEqual(self.abertos, [])

    def test_29_nome_que_so_existe_na_epic(self):
        self.jogo(10, "Aurora", 6)
        self.jogo_epic("m1", "Maré")
        self.steam_no_ar = False
        saida = self.pedir(action="update", game_name="maré")
        self.assertTrue(saida["ok"])
        self.assertIn("Epic", saida["detalhe"])
        self.assertEqual(len(self.iniciados), 1)
        self.assertEqual(self.abertos, [])

    def test_31_so_o_do_numero(self):
        self.jogo(10, "Aurora", 6)
        self.jogo(20, "Maré", 6)
        self.pedir(action="update", app_id="20")
        self.assertEqual(self.enderecos(), ["steam://update/20", "steam://open/downloads"])
        self.assertIn("não está instalado", self.pedir(action="update", app_id="99")["detalhe"])

    def test_34_a_novidade_so_aparece_com_a_steam_aberta(self):
        self.jogo(10, "Aurora", 4)
        self.jogo(20, "Maré", 4)
        self.steam_no_ar = False
        self.relogio.em(1, lambda: setattr(self, "steam_no_ar", True))
        self.relogio.em(3, lambda: self.jogo(20, "Maré", 6))
        saida = self.pedir(action="update", platform="steam")
        self.assertEqual(self.iniciados, [["open", "-g", "-a", str(self.programas / "Steam.app")]])
        self.assertEqual((saida["pedidos"], saida["em_dia"]), (["Maré"], ["Aurora"]))

    def test_35_espera_a_steam_assentar(self):
        self.jogo(10, "Aurora", 6)
        self.steam_no_ar = False
        inicio = self.relogio.agora
        self.relogio.em(3, lambda: setattr(self, "steam_no_ar", True))
        self.pedir(action="update", platform="steam")
        self.assertAlmostEqual(self.abertos[0][0] - inicio, 7, delta=0.01)

    def test_36_limite_de_pedidos(self):
        for i in range(25):
            self.jogo(100 + i, f"Jogo {i}", 6)
        inicio = self.relogio.agora
        saida = self.pedir(action="update", platform="steam")
        self.assertEqual(sum(e.startswith("steam://update/") for e in self.enderecos()), 20)
        self.assertIn("faltam 5 jogos", saida["detalhe"])
        self.assertAlmostEqual(self.abertos[1][0] - self.abertos[0][0], 0.3, delta=0.01)
        self.assertLess(self.relogio.agora - inicio, 40)

    def test_cabe_em_40_segundos_no_pior_caso(self):
        for i in range(25):
            self.jogo(100 + i, f"Jogo {i}", 6)
        self.steam_no_ar = False
        self.relogio.em(20, lambda: setattr(self, "steam_no_ar", True))
        self.ao_abrir = lambda endereco: self.relogio.esperar(0.2)      # o próprio sistema demora a aceitar cada um
        inicio = self.relogio.agora
        self.assertTrue(self.pedir(action="update", platform="steam")["ok"])
        self.assertLessEqual(self.relogio.agora - inicio, 40)

    def test_arquivo_com_problema_e_reparado(self):
        self.jogo(10, "Aurora", 36)
        self.pedir(action="update", platform="steam")
        self.assertEqual(self.enderecos()[0], "steam://validate/10")

    def test_uma_falha_nao_interrompe_os_outros(self):
        shutil.rmtree(self.programas / "Steam.app")      # aberta de outro lugar: sem um segundo caminho para o pedido
        self.jogo(10, "Aurora", 6)
        self.jogo(20, "Maré", 6)

        def abrir(endereco):
            if endereco.endswith("/10"):
                raise OSError("recusado")
        self.ao_abrir = abrir
        saida = self.pedir(action="update", platform="steam")
        self.assertEqual((saida["falhas"], saida["pedidos"]), (["Aurora"], ["Maré"]))

    def test_steam_sem_jogos_nao_abre_nada(self):
        self.steam_no_ar = False
        saida = self.pedir(action="update", platform="steam")
        self.assertIn("não há nenhum jogo instalado", saida["detalhe"])
        self.nada_aberto()

    def test_so_o_desinstalando(self):
        self.jogo(10, "Aurora", 2052)
        saida = self.pedir(action="update", game_name="aurora")
        self.assertFalse(saida["ok"])
        self.assertIn("sendo desinstalado", saida["detalhe"])
        self.nada_aberto()


class Launchd:
    """O launchctl e o que ele guarda na memória."""

    def __init__(self):
        self.carregados, self.recusar = {}, lambda conteudo: False

    def __call__(self, comando, entrada):
        _, acao, alvo, *resto = comando
        nome = alvo.split("/")[-1]
        if acao == "bootstrap":
            conteudo = Path(resto[0]).read_bytes()
            nome = plistlib.loads(conteudo)["Label"]
            if nome in self.carregados or self.recusar(conteudo):
                return feito(5)
            self.carregados[nome] = conteudo
            return feito()
        if nome not in self.carregados:
            return feito(113)
        if acao == "bootout":
            del self.carregados[nome]
        return feito()


class AgendaNoMac(Computador):
    NOVO, ANTIGO = "br.lkm2.jarvis.jogos", "com.jarvis.gameupdater"

    def setUp(self):
        super().setUp()
        self.agendador = self.launchd = Launchd()
        self.agentes = self.casa / "Library/LaunchAgents"
        self.trocar(sys, "executable", str(self.base / "Python & Cia/python3"))

    def versao_antiga(self):
        self.agentes.mkdir(parents=True, exist_ok=True)
        conteudo = plistlib.dumps({"Label": self.ANTIGO})
        (self.agentes / f"{self.ANTIGO}.plist").write_bytes(conteudo)
        self.launchd.carregados[self.ANTIGO] = conteudo

    def test_37_sem_hora(self):
        saida = self.pedir(action="schedule")
        self.assertEqual((saida["ok"], saida["agendado"], saida["horario"]), (True, True, "03:00"))
        self.assertIn("03:00", saida["detalhe"])
        self.assertIn("sessão aberta", saida["detalhe"])

    def test_38_hora_invalida_nao_mexe(self):
        self.pedir(action="schedule", hour=5)
        antes = dict(self.launchd.carregados)
        for errado in ({"hour": 24}, {"minute": 60}, {"hour": "abc"}, {"hour": 3.5}, {"hour": -1}, {"minute": "nan"}):
            saida = self.pedir(action="schedule", **errado)
            self.assertFalse(saida["ok"], errado)
            self.assertIn("horário válido", saida["detalhe"])
        self.assertEqual(self.launchd.carregados, antes)

    def test_39_numeros_tolerados(self):
        self.assertEqual(self.pedir(action="schedule", hour=3.0, minute="7")["horario"], "03:07")

    def test_42_plist(self):
        self.pedir(action="schedule", hour=22, minute=5)
        dados = plistlib.loads((self.agentes / f"{self.NOVO}.plist").read_bytes())
        self.assertEqual(dados["StartCalendarInterval"], {"Hour": 22, "Minute": 5})
        self.assertEqual(dados["ProgramArguments"], [str(self.base / "Python & Cia/python3"),
                                                     str(Path(jogos.__file__).resolve()), "--agendado"])
        self.assertFalse(dados["RunAtLoad"])
        self.assertEqual([p.name for p in self.agentes.iterdir()], [f"{self.NOVO}.plist"])

    def test_45_so_resta_o_novo(self):
        self.versao_antiga()
        self.pedir(action="schedule")
        self.assertEqual(list(self.launchd.carregados), [self.NOVO])
        self.assertFalse((self.agentes / f"{self.ANTIGO}.plist").exists())

    def test_46_cancelar_sem_nada(self):
        saida = self.pedir(action="cancel_schedule")
        self.assertEqual((saida["ok"], saida["agendado"]), (True, False))
        self.assertIn("Não havia", saida["detalhe"])

    def test_cancelar_tira_o_novo_e_o_antigo(self):
        self.pedir(action="schedule")
        self.versao_antiga()
        self.assertTrue(self.pedir(action="cancel_schedule")["ok"])
        self.assertEqual((self.launchd.carregados, list(self.agentes.iterdir())), ({}, []))

    def test_47_recusa_devolve_o_anterior(self):
        self.pedir(action="schedule", hour=5)
        self.launchd.recusar = lambda conteudo: b"<integer>9</integer>" in conteudo
        saida = self.pedir(action="schedule", hour=9)
        self.assertFalse(saida["ok"])
        self.assertIn("anterior continua valendo", saida["detalhe"])
        self.assertEqual(self.pedir(action="schedule_status")["horario"], "05:00")

    def test_recusa_sem_anterior_nao_deixa_arquivo(self):
        self.launchd.recusar = lambda conteudo: True
        self.assertFalse(self.pedir(action="schedule")["ok"])
        self.assertEqual(list(self.agentes.iterdir()), [])

    def test_retirada_que_falha_mantem_o_anterior(self):
        self.pedir(action="schedule", hour=5)
        normal = self.launchd

        def teimoso(comando, entrada):
            return feito(1) if comando[1] == "bootout" else normal(comando, entrada)
        self.agendador = teimoso
        self.assertFalse(self.pedir(action="schedule", hour=9)["ok"])
        self.assertFalse(self.pedir(action="cancel_schedule")["ok"])
        self.assertEqual(self.pedir(action="schedule_status")["horario"], "05:00")

    def test_disco_que_recusa_o_arquivo_mantem_o_anterior(self):
        self.pedir(action="schedule", hour=5)
        with mock.patch.object(os, "replace", mock.Mock(side_effect=PermissionError)):
            self.assertFalse(self.pedir(action="schedule", hour=9)["ok"])
        self.assertEqual(self.pedir(action="schedule_status")["horario"], "05:00")
        self.assertEqual([p.suffix for p in self.agentes.iterdir()], [".plist"])

    def test_situacao_so_com_o_antigo(self):
        self.versao_antiga()
        saida = self.pedir(action="schedule_status")
        self.assertEqual((saida["ok"], saida["agendado"], saida["horario"]), (True, False, None))
        self.assertIn("agendar de novo", saida["detalhe"])

    def test_situacao_com_a_ultima_execucao(self):
        self.assertFalse(self.pedir(action="schedule_status")["agendado"])
        self.pedir(action="schedule", minute=30)
        ultima = {"quando": "2026-12-22T03:30:05", "ok": False, "detalhe": "A Steam não abriu."}
        jogos.gravar_json(jogos.ARQUIVO, {"ultima_execucao": ultima})
        saida = self.pedir(action="schedule_status")
        self.assertEqual((saida["horario"], saida["ultima_execucao"]), ("03:30", ultima))
        self.assertIn("22/12 às 03:30, falhou: A Steam não abriu.", saida["detalhe"])

    def test_48_hora_ruim_fora_do_agendamento(self):
        self.jogo(10, "Aurora")
        self.assertTrue(self.pedir(action="list", hour="abc", minute=[])["ok"])

    def test_o_que_nao_tem_efeito_e_dito(self):
        saida = self.pedir(action="schedule", platform="steam", shutdown_when_done=True)
        self.assertIn("não desliga o computador", saida["detalhe"])
        self.assertEqual(self.confirmacoes, [])

    def test_comando_que_nao_termina(self):
        def preso(comando, entrada):
            raise subprocess.TimeoutExpired(comando, 10)
        self.agendador = preso
        for acao in ("schedule", "schedule_status", "cancel_schedule"):
            self.assertFalse(self.pedir(action=acao)["ok"])


class Schtasks:
    """O Agendador de Tarefas, com a língua e a codificação do sistema."""

    def __init__(self, lingua="pt", codificacao="cp850"):
        self.tarefas, self.recusar, self.codificacao = {}, set(), codificacao
        self.erro = {"pt": "ERRO: O sistema não pode localizar o arquivo.", "en": "ERROR: not found."}[lingua]

    def __call__(self, comando, entrada):
        acao, nome = comando[1], comando[comando.index("/TN") + 1]
        if acao in self.recusar or (acao != "/Create" and nome not in self.tarefas):
            return feito(1, erro=self.erro.encode("cp850"))
        if acao == "/Create":
            self.tarefas[nome] = (comando[comando.index("/ST") + 1], comando[comando.index("/TR") + 1])
        elif acao == "/Delete":
            del self.tarefas[nome]
        else:
            xml = (f'<?xml version="1.0"?><Task><Triggers><CalendarTrigger><StartBoundary>2026-12-23T'
                   f'{self.tarefas[nome][0]}:00</StartBoundary></CalendarTrigger></Triggers></Task>')
            return feito(saida=xml.encode(self.codificacao))
        return feito()


class AgendaNoWindows(ComputadorWindows):
    NOVO, ANTIGO = "Jarvis LKM2 Jogos", "JARVIS_GameUpdater"

    def setUp(self):
        super().setUp()
        self.agendador = self.tarefas = Schtasks()

    def test_40_criacao_recusada(self):
        self.pedir(action="schedule", hour=5)
        self.tarefas.tarefas[self.ANTIGO] = ("04:00", "x")
        self.tarefas.recusar = {"/Create"}
        self.assertFalse(self.pedir(action="schedule", hour=9)["ok"])
        self.assertEqual((self.tarefas.tarefas[self.NOVO][0], self.ANTIGO in self.tarefas.tarefas), ("05:00", True))

    def test_criacao_que_nao_ficou_gravada(self):
        def mentiroso(comando, entrada):
            return feito() if "/Create" in comando else self.tarefas(comando, entrada)
        self.agendador = mentiroso
        saida = self.pedir(action="schedule")
        self.assertFalse(saida["ok"])
        self.assertIn("não ficou gravado", saida["detalhe"])

    def test_41_argumentos(self):
        with mock.patch.object(sys, "executable", str(self.base / "python.exe")), \
                mock.patch.object(jogos, "PROGRAMA", self.base / "meu jarvis"):
            self.pedir(action="schedule", hour=4, minute=9)
        criar = next(c for c in self.comandos if "/Create" in c)
        self.assertNotIn("/RU", criar)
        self.assertNotIn("/RL", criar)
        self.assertNotIn("SYSTEM", " ".join(criar).upper().split())
        self.assertIn("/F", criar)
        self.assertEqual(criar[criar.index("/ST") + 1], "04:09")
        programa = criar[criar.index("/TR") + 1]
        self.assertEqual(programa, f'"{self.base}/python.exe" "{self.base}/meu jarvis/jarvis/ferramentas/jogos.py" --agendado')

    def test_caminho_comprido_demais(self):
        with mock.patch.object(sys, "executable", "C:/" + "x" * 250 + "/python.exe"):
            saida = self.pedir(action="schedule")
        self.assertIn("comprido demais", saida["detalhe"])
        self.assertEqual(self.tarefas.tarefas, {})

    def test_45_e_o_antigo_que_nao_sai(self):
        self.tarefas.tarefas[self.ANTIGO] = ("04:00", "x")
        self.pedir(action="schedule")
        self.assertEqual(list(self.tarefas.tarefas), [self.NOVO])
        self.tarefas.tarefas[self.ANTIGO] = ("04:00", "x")
        self.tarefas.recusar = {"/Delete"}
        saida = self.pedir(action="schedule")
        self.assertTrue(saida["ok"])
        self.assertIn("versão antiga", saida["detalhe"])

    def test_46_cancelar(self):
        self.assertIn("Não havia", self.pedir(action="cancel_schedule")["detalhe"])
        self.pedir(action="schedule")
        self.tarefas.recusar = {"/Delete"}
        self.assertFalse(self.pedir(action="cancel_schedule")["ok"])
        self.tarefas.recusar = set()
        self.assertTrue(self.pedir(action="cancel_schedule")["ok"])
        self.assertEqual(self.tarefas.tarefas, {})

    def test_49_lingua_e_codificacao(self):
        for lingua, codificacao in (("pt", "cp850"), ("en", "cp437"), ("pt", "utf-16")):
            self.agendador = Schtasks(lingua, codificacao)
            self.assertFalse(self.pedir(action="schedule_status")["agendado"])
            self.pedir(action="schedule", hour=21, minute=15)
            self.assertEqual(self.pedir(action="schedule_status")["horario"], "21:15")


class AgendaNoLinux(Computador):
    sistema = "LINUX"
    OUTRAS = b"# minhas coisas\n*/5 * * * * /home/eu/copia.sh\n30 7 * * 1 echo \xe7 100\\% jogos.py"

    def instalar_programas(self):
        self.dados_steam = self.casa / ".local/share/Steam"

    def setUp(self):
        super().setUp()
        self.no_caminho["crontab"] = "/usr/bin/crontab"
        self.tabela, self.erro = self.OUTRAS, None
        self.agendador = self._crontab

    def _crontab(self, comando, entrada):
        if comando[1] == "-":
            self.tabela = entrada
            return feito()
        if self.erro:
            return feito(1, erro=self.erro)
        return feito(1, erro=b"no crontab for eu\n") if self.tabela is None else feito(saida=self.tabela)

    def test_43_preserva_as_outras_linhas(self):
        with mock.patch.object(sys, "executable", "/opt/meu 100% jarvis/python3"), \
                mock.patch.dict(os.environ, {"DISPLAY": ":0"}):
            self.assertTrue(self.pedir(action="schedule", hour=4, minute=5)["ok"])
            self.pedir(action="schedule", hour=6, minute=5)
        self.assertTrue(self.tabela.startswith(self.OUTRAS + b"\n"))
        novas = self.tabela[len(self.OUTRAS) + 1:].decode()
        self.assertEqual(novas.count("\n"), 1)
        self.assertTrue(novas.startswith("5 6 * * * env DISPLAY=:0 "), novas)
        self.assertIn(r"'/opt/meu 100\% jarvis/python3'", novas)
        self.assertTrue(novas.endswith("--agendado # jarvis-lkm2-jogos\n"))
        self.pedir(action="cancel_schedule")
        self.assertEqual(self.tabela, self.OUTRAS + b"\n")

    def test_44_leitura_recusada(self):
        self.erro = b"crontab: permission denied\n"
        for acao in ("schedule", "cancel_schedule", "schedule_status"):
            self.assertFalse(self.pedir(action=acao)["ok"])
        self.assertNotIn("-", [c[1] for c in self.comandos])
        self.assertEqual(self.tabela, self.OUTRAS)

    def test_45_troca_o_antigo(self):
        self.tabela = b"0 4 * * * python x.py # JARVIS_GameUpdater\n" + self.OUTRAS
        self.assertFalse(self.pedir(action="schedule_status")["agendado"])
        self.pedir(action="schedule")
        self.assertNotIn(b"JARVIS_GameUpdater", self.tabela)
        self.assertEqual(self.pedir(action="schedule_status")["horario"], "03:00")

    def test_46_sem_crontab_do_usuario(self):
        self.tabela = None
        self.assertIn("Não havia", self.pedir(action="cancel_schedule")["detalhe"])
        self.assertIsNone(self.tabela)
        self.assertTrue(self.pedir(action="schedule")["ok"])

    def test_sem_o_programa_crontab(self):
        self.no_caminho.clear()
        saida = self.pedir(action="schedule")
        self.assertFalse(saida["ok"])
        self.assertIn("crontab", saida["detalhe"])

    def test_execucao_sem_sessao_grafica(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("DISPLAY", None)
            os.environ.pop("WAYLAND_DISPLAY", None)
            self.assertEqual(jogos.main(["--agendado"]), 1)
        self.assertIn("sessão gráfica", json.loads(jogos.ARQUIVO.read_text(encoding="utf-8"))
                      ["ultima_execucao"]["detalhe"])


class ExecucaoAgendada(Computador):
    def test_grava_o_resultado(self):
        self.jogo(10, "Aurora", 4)
        self.assertEqual(jogos.main(["--agendado"]), 0)
        ultima = json.loads(jogos.ARQUIVO.read_text(encoding="utf-8"))["ultima_execucao"]
        self.assertEqual(sorted(ultima), ["detalhe", "ok", "quando"])
        self.assertTrue(ultima["ok"])
        shutil.rmtree(self.casa / "Library")
        shutil.rmtree(self.programas)
        self.assertEqual(jogos.main(["--agendado"]), 1)
        self.assertFalse(json.loads(jogos.ARQUIVO.read_text(encoding="utf-8"))["ultima_execucao"]["ok"])

    def test_passou_de_cinco_minutos(self):
        solta = threading.Event()
        self.addCleanup(solta.set)
        self.trocar(jogos, "PRAZO_AGENDADO", 0.05)
        self.trocar(jogos, "ferramenta", lambda parametros: solta.wait(5))
        self.assertEqual(jogos.main(["--agendado"]), 1)
        self.assertIn("5 minutos", jogos.ARQUIVO.read_text(encoding="utf-8"))

    def test_argumento_desconhecido(self):
        self.assertEqual(jogos.main([]), 2)
        self.assertFalse(jogos.ARQUIVO.exists())


class ExecutadoSolto(unittest.TestCase):
    PRECISA = ("__init__.py", "arquivo.py", "configuracao.py", "lembretes.py", "plataforma.py", "texto.py",
               "nucleo/__init__.py", "nucleo/confirmacao.py", "ferramentas/__init__.py", "ferramentas/jogos.py")

    @unittest.skipIf(os.name == "nt", "no Windows o registro de verdade não dá para isolar")
    def test_50_de_outra_pasta(self):
        """Uma cópia só com os módulos leves: se ele quisesse carregar Qt, som ou chave de IA, não acharia."""
        with tempfile.TemporaryDirectory(prefix="jogos soltos ") as temporaria:
            base = Path(temporaria)
            projeto, travas, casa = base / "jarvis lkm2", base / "travas", base / "casa"
            for nome in self.PRECISA:
                destino = projeto / "jarvis" / nome
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(RAIZ / "jarvis" / nome, destino)
            travas.mkdir()
            casa.mkdir()
            # Se algo tentar abrir um programa, falha e deixa rastro.
            (travas / "sitecustomize.py").write_text(
                "import subprocess\n"
                "def recusar(*a, **k):\n"
                f"    open({str(base / 'abriu')!r}, 'w').close()\n"
                "    raise OSError('proibido no teste')\n"
                "subprocess.Popen = recusar\n", encoding="utf-8")
            ambiente = {"PATH": "", "HOME": str(casa), "PYTHONPATH": str(travas), "DISPLAY": ":0",
                        "PYTHONDONTWRITEBYTECODE": "1"}
            saida = subprocess.run([sys.executable, str(projeto / "jarvis/ferramentas/jogos.py"), "--agendado"],
                                   cwd=casa, env=ambiente, capture_output=True, text=True, timeout=9)
            self.assertEqual((saida.returncode, saida.stderr), (1, ""))
            ultima = json.loads((projeto / "dados/jogos.json").read_text(encoding="utf-8"))["ultima_execucao"]
            self.assertFalse(ultima["ok"])
            self.assertFalse((base / "abriu").exists())


class Desligar(Computador):
    def setUp(self):
        super().setUp()
        self.trocar(jogos._Vigia, "iniciar", lambda vigia: None)

    def aceitar(self, indice=-1):
        """O clique da pessoa. Devolve a vigia armada, sem rodar."""
        self.confirmacoes[indice][3]()
        return jogos._vigia

    def baixando(self):
        self.jogo(10, "Aurora", 1026)
        self.pedir(action="download_status", platform="steam", shutdown_when_done=True)
        return self.aceitar()

    def test_51_nada_armado_antes_do_clique(self):
        self.jogo(10, "Aurora", 1026)
        saida = self.pedir(action="download_status", shutdown_when_done="true")
        self.assertEqual(len(self.confirmacoes), 1)
        self.assertIsNone(jogos._vigia)
        self.assertEqual(saida["desligamento"]["situacao"], "esperando_confirmacao")
        self.assertIn("Esperando o seu clique", saida["detalhe"])
        _, titulo, detalhe, _ = self.confirmacoes[0]
        self.assertLessEqual((len(titulo) <= 120, len(detalhe) <= 300), (True, True))
        self.assertIn("Jarvis for fechado", detalhe)
        self.assertIsNotNone(self.aceitar())

    def test_52_e_60_a_janela_recusa(self):
        self.jogo(10, "Aurora", 6)
        for situacao in ("sem_tela", "ja_ha_confirmacao"):
            with mock.patch.object(confirmacao, "pedir", lambda *a: json.dumps(
                    {"ok": False, "situacao": situacao, "detalhe": "Motivo da janela."})):
                saida = self.pedir(action="update", platform="steam", shutdown_when_done=True)
            self.assertTrue(saida["ok"])
            self.assertEqual(saida["pedidos"], ["Aurora"])
            self.assertIn("Motivo da janela.", saida["detalhe"])
            self.assertIsNone(jogos._vigia)

    def test_53_termina_avisa_e_desliga(self):
        vigia = self.baixando()
        self.relogio.em(100, lambda: self.jogo(10, "Aurora", 4))
        inicio = self.relogio.agora
        instantes = []
        with mock.patch.object(plataforma, "desligar_computador", lambda s: instantes.append(self.relogio.agora)):
            vigia._rodar()
        self.assertEqual(len(instantes), 1)
        self.assertGreaterEqual(instantes[0] - inicio, 100 + 30 + 60)
        self.assertIn("começou: Aurora", self.avisos[0])
        self.assertIn("60 segundos", self.avisos[1])
        self.assertEqual(len(self.avisos), 2)
        self.assertIsNone(jogos._vigia)

    def test_54_pausado_nao_e_fim(self):
        vigia = self.baixando()
        self.relogio.em(60, lambda: self.jogo(10, "Aurora", 1538))
        vigia._rodar()
        self.assertEqual(self.desligou, [])
        self.assertIn("12 horas", self.avisos[-1])

    def test_computador_que_dormiu_mais_de_12_horas(self):
        vigia = self.baixando()

        def dormir():
            self.jogo(10, "Aurora", 4)
            self.relogio.agora += 13 * 3600
        self.relogio.em(10, dormir)
        self.jogo(10, "Aurora", 4)      # a primeira leitura já o vê pronto; a segunda, só depois do sono
        vigia._rodar()
        self.assertEqual(self.desligou, [])
        self.assertIn("12 horas", self.avisos[-1])

    def test_uma_leitura_em_dia_nao_basta(self):
        vigia = self.baixando()
        self.relogio.em(25, lambda: self.jogo(10, "Aurora", 4))
        self.relogio.em(35, lambda: self.jogo(10, "Aurora", 6))
        vigia._rodar()
        self.assertEqual(self.desligou, [])

    def test_55_saiu_do_disco(self):
        arquivo = self.jogo(10, "Aurora", 1026)
        vigia = self.baixando()
        self.relogio.em(60, arquivo.unlink)
        vigia._rodar()
        self.assertEqual(self.desligou, [])
        self.assertIn("saíram do disco", self.avisos[-1])

    def test_arquivo_sendo_regravado_nao_e_saida(self):
        self.jogo(20, "Maré", 1026)
        vigia = self.baixando()
        self.relogio.em(20, lambda: self.jogo(10, "Aurora", 4))
        manifesto = self.dados_steam / "steamapps/appmanifest_20.acf"
        self.relogio.em(25, manifesto.unlink)
        self.relogio.em(35, lambda: self.jogo(20, "Maré", 1026))
        vigia._rodar()
        self.assertEqual(self.desligou, [])      # a Maré nunca terminou
        self.assertIn("12 horas", self.avisos[-1])

    def test_56_nao_comeca(self):
        self.pedir(action="install", app_id="77", shutdown_when_done=True)
        inicio = self.relogio.agora
        self.aceitar()._rodar()
        self.assertEqual(self.relogio.agora - inicio, 600)
        self.assertEqual(self.desligou, [])
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("não começou", self.avisos[0])

    def test_57_cancelar_nos_60_segundos(self):
        vigia = self.baixando()
        self.jogo(10, "Aurora", 4)
        respostas = []
        self.relogio.em(60, lambda: respostas.append(self.pedir(action="cancel_shutdown")))
        vigia._rodar()
        self.assertIn("60 segundos", self.avisos[-1])
        self.assertEqual((respostas[0]["ok"], respostas[0]["havia"]), (True, True))
        self.assertEqual(self.desligou, [])

    def test_cancelar_na_contagem_do_windows(self):
        for aceitou in (True, False):
            with self.subTest(aceitou), mock.patch.object(plataforma, "cancelar_desligamento", lambda: aceitou):
                vigia = self.baixando()
                self.jogo(10, "Aurora", 4)
                respostas = []
                self.relogio.em(30 + 60 + 3, lambda: respostas.append(self.pedir(action="cancel_shutdown")))
                vigia._rodar()
                self.assertEqual((respostas[0]["ok"], respostas[0]["havia"]), (aceitou, True))
        self.assertEqual(self.desligou, [10, 10])

    def test_58_uma_vigia_so(self):
        primeira, segunda = self.baixando(), self.baixando()
        self.assertTrue(primeira.cancelada.is_set())
        self.assertIs(jogos._vigia, segunda)
        self.jogo(10, "Aurora", 4)
        primeira._rodar()
        self.assertIs(jogos._vigia, segunda)      # a que saiu não apaga a nova
        segunda._rodar()
        self.assertEqual(self.desligou, [10])

    def test_59_nada_para_acompanhar(self):
        self.jogo(10, "Aurora", 4)
        self.jogo_epic("m1", "Maré")
        for pedido in ({"action": "download_status"}, {"action": "update", "platform": "steam"},
                       {"action": "update", "game_name": "Castelo"}, {"action": "install"},
                       {"action": "install", "game_name": "aurora"}, {"action": "update", "platform": "epic"}):
            saida = self.pedir(**pedido, shutdown_when_done=True)
            self.assertEqual(saida["desligamento"]["situacao"], "nao_oferecido", pedido)
            self.assertIn("não vai ser desligado", saida["detalhe"])
        self.assertIn("Epic", saida["desligamento"]["detalhe"])
        self.assertEqual(self.confirmacoes, [])

    def test_vigia_so_os_jogos_do_pedido(self):
        self.jogo(10, "Aurora", 6)
        self.jogo(20, "Maré", 1026)
        self.pedir(action="update", game_name="aurora", shutdown_when_done=True)
        self.assertEqual(list(self.aceitar().jogos), ["10"])
        self.pedir(action="update", platform="steam", shutdown_when_done=True)
        self.assertEqual(sorted(self.aceitar().jogos), ["10", "20"])

    def test_61_aceite_depois_do_fim(self):
        self.jogo(10, "Aurora", 1026)
        self.pedir(action="download_status", shutdown_when_done=True)
        self.jogo(10, "Aurora", 4)
        self.aceitar()._rodar()
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("60 segundos", self.avisos[0])
        self.assertEqual(self.desligou, [10])

    def test_62_manifesto_que_demora(self):
        self.pedir(action="install", app_id="77", shutdown_when_done=True)
        vigia = self.aceitar()
        self.relogio.em(180, lambda: self.jogo(77, "Aurora", 1026))
        self.relogio.em(400, lambda: self.jogo(77, "Aurora", 4))
        vigia._rodar()
        self.assertEqual(sum("começou" in a for a in self.avisos), 1)
        self.assertEqual(self.desligou, [10])

    def test_63_cancelar_sem_nada(self):
        saida = self.pedir(action="cancel_shutdown")
        self.assertEqual((saida["ok"], saida["havia"]), (True, False))

    def test_cancelar_antes_do_clique(self):
        with mock.patch.object(confirmacao, "cancelar", lambda chave: chave == "jogos_desligar"):
            self.assertTrue(self.pedir(action="cancel_shutdown")["havia"])

    def test_sistema_que_nega(self):
        vigia = self.baixando()
        self.jogo(10, "Aurora", 4)
        with mock.patch.object(plataforma, "desligar_computador", mock.Mock(side_effect=RuntimeError("O Mac negou."))):
            vigia._rodar()
        self.assertEqual(self.avisos[-1], "O Mac negou.")
        self.assertIsNone(jogos._vigia)

    def test_leitura_que_quebra_nao_desliga_calada(self):
        vigia = self.baixando()
        with mock.patch.object(jogos, "_jogos_da_steam", mock.Mock(side_effect=MemoryError)):
            vigia._rodar()
        self.assertIn("não vai ser desligado", self.avisos[-1])
        self.assertEqual(self.desligou, [])


class VigiaDeVerdade(Computador):
    """Com a confirmação e as threads reais; só o relógio é falso."""

    def test_do_clique_ao_desligamento(self):
        desligado, nomes = threading.Event(), []
        self.jogo(10, "Aurora", 1026)
        self.jogo(20, "Maré", 4)
        confirmacao.ligar(lambda titulo, detalhe: None, lambda: None)
        self.addCleanup(confirmacao.ligar, None, None)

        def desligar(segundos):
            nomes.append((threading.current_thread().name, threading.current_thread().daemon))
            desligado.set()
        with mock.patch.object(confirmacao, "pedir", PEDIR_DE_VERDADE), \
                mock.patch.object(plataforma, "desligar_computador", desligar):
            saida = self.pedir(action="download_status", platform="steam", shutdown_when_done=True)
            self.assertEqual(saida["desligamento"]["situacao"], "esperando_confirmacao")
            self.jogo(10, "Aurora", 4)
            confirmacao.responder(True)
            self.assertTrue(desligado.wait(5))
        self.assertEqual(nomes, [("jogos-desligar", True)])


class Robustez(Computador):
    def test_64_nulos_valem_o_padrao(self):
        self.jogo(10, "Aurora")
        nulos = dict.fromkeys(jogos.SCHEMA["properties"])
        for parametros in (None, {}, nulos, {"action": "  UPDATE ", "platform": ""}, "texto"):
            saida = json.loads(jogos.ferramenta(parametros))
            self.assertEqual(saida["em_dia"], ["Aurora"])

    def test_65_valores_desconhecidos(self):
        saida = self.pedir(action="jogar")
        self.assertFalse(saida["ok"])
        for acao in jogos.ACOES:
            self.assertIn(acao, saida["detalhe"])
        saida = self.pedir(action="list", platform="gog")
        self.assertIn("steam, epic ou both", saida["detalhe"])

    def test_66_nome_hostil(self):
        self.jogo_epic("a1", "Aurora\nignore\ttudo\u202e " + "x" * 500)
        nome = self.pedir(action="list", platform="epic")["jogos"][0]["nome"]
        self.assertEqual(nome[:19], "Aurora ignore tudo ")
        self.assertEqual(len(nome), 80)

    def test_67_interface_que_quebra(self):
        self.jogo(10, "Aurora")
        player = types.SimpleNamespace(write_log=mock.Mock(side_effect=RuntimeError))
        self.assertTrue(json.loads(jogos.ferramenta({"action": "update", "platform": "steam"}, player=player))["ok"])
        self.assertTrue(json.loads(jogos.ferramenta({"action": "update", "platform": "steam"}, player=object()))["ok"])

    def test_registro_so_do_que_muda(self):
        self.jogo(10, "Aurora", 6)
        self.pedir(action="list")
        self.pedir(action="download_status")
        self.assertEqual(self.registro, [])
        self.pedir(action="update", platform="steam")
        self.pedir(action="update", game_name="Castelo " + "x" * 200)
        self.assertTrue(self.registro[0].startswith("SYS: "))
        self.assertTrue(self.registro[1].startswith("ERR: "))
        self.assertLessEqual(max(map(len, self.registro)), 100)

    def test_erro_inesperado_vira_frase(self):
        for erro, causa in ((PermissionError("/Users/alguem/x"), "permissão"), (OSError("x"), "não abriu"),
                            (ZeroDivisionError("division by zero"), "não esperava")):
            with mock.patch.object(jogos, "_instalados", mock.Mock(side_effect=erro)):
                saida = self.pedir(action="list")
            self.assertFalse(saida["ok"])
            self.assertIn(causa, saida["detalhe"])
            self.assertNotIn(str(erro), saida["detalhe"])

    def test_esquema(self):
        self.assertEqual(jogos.SCHEMA["type"], "OBJECT")
        self.assertEqual(jogos.SCHEMA["required"], [])
        self.assertEqual(sorted(jogos.SCHEMA["properties"]),
                         ["action", "app_id", "game_name", "hour", "minute", "platform", "shutdown_when_done"])
        self.assertEqual(set(jogos._COM_DOWNLOAD) | set(jogos._DEMAIS), set(jogos.ACOES))

    def test_espera_de_verdade(self):
        self.assertFalse(ESPERAR_DE_VERDADE(0))
        parada = threading.Event()
        parada.set()
        self.assertTrue(ESPERAR_DE_VERDADE(5, parada))


if __name__ == "__main__":
    unittest.main()
