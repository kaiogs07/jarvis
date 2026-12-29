"""A mão do Jarvis no disco, só em pasta temporária e com uma Lixeira de mentira."""

from __future__ import annotations

import errno
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import configuracao, lembretes, plataforma  # noqa: E402
from jarvis.ferramentas import arquivos, arquivos_travas as travas  # noqa: E402
from jarvis.nucleo import desfazer  # noqa: E402

# Lido uma vez, com a pasta pessoal de verdade fora do caminho: os testes nunca olham para ela.
SO_ATALHO = hasattr(os, "symlink") and os.name != "nt"


class Base(unittest.TestCase):
    """Uma conta inteira de mentira: pasta pessoal, Jarvis instalado dentro dela e Lixeira."""

    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.fora = Path(pasta.name) / "fora"
        self.casa = Path(pasta.name) / "casa"
        self.lixeira = Path(pasta.name) / "lixeira"
        for nome in ("Desktop", "Downloads", "Documents", "Pictures", "Music", "Movies", "Videos", "Library"):
            (self.casa / nome).mkdir(parents=True)
        self.fora.mkdir()
        self.lixeira.mkdir()
        self.mesa = self.casa / "Desktop"
        self.docs = self.casa / "Documents"
        self.raiz = self.casa / "Programas" / "Jarvis IA"
        self.nosso = self.raiz / "jarvis lkm2"
        for nome in ("jarvis", "extensoes", "dados/uploads", "dados/reunioes"):
            (self.nosso / nome).mkdir(parents=True)
        (self.nosso / "dados" / "chaves.json").write_text('{"gemini": "SEGREDO"}')
        self.trocar(Path, "home", staticmethod(lambda: self.casa))
        for nome, valor in {"RAIZ": self.raiz, "NOSSO": self.nosso, "PROGRAMA": self.nosso, "DADOS": self.nosso / "dados",
                            "TRABALHOS": self.nosso / "trabalhos", "BIBLIOTECA": self.raiz / "biblioteca",
                            "CHAVES_LEGADAS": self.raiz / "biblioteca/principal/config/api_keys.json"}.items():
            self.trocar(configuracao, nome, valor)
        limpo = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("XDG_")}
        ambiente = mock.patch.dict(os.environ, {**limpo, "HOME": str(self.casa)}, clear=True)
        ambiente.start()
        self.addCleanup(ambiente.stop)
        self.por_modulo("send2trash", types.SimpleNamespace(send2trash=self.jogar_fora))
        self.trocar(lembretes, "_falar", None)
        self.trocar(lembretes, "_avisar", None)
        desfazer.limpar()
        self.addCleanup(desfazer.limpar)
        self.trocar(arquivos, "_no_console", lambda recado: None)

    def trocar(self, onde, nome, valor):
        troca = mock.patch.object(onde, nome, valor)
        troca.start()
        self.addCleanup(troca.stop)

    def por_modulo(self, nome, modulo):
        troca = mock.patch.dict(sys.modules, {nome: modulo})
        troca.start()
        self.addCleanup(troca.stop)

    def jogar_fora(self, caminho):
        caminho = Path(caminho)
        destino = self.lixeira / caminho.name
        while os.path.lexists(destino):
            destino = destino.with_name(destino.name + "_")
        os.rename(caminho, destino)

    def usar(self, action, **campos):
        return json.loads(arquivos.ferramenta({"action": action, **campos}))

    def recusa(self, action, trecho="", **campos):
        resposta = self.usar(action, **campos)
        self.assertFalse(resposta["ok"], resposta)
        self.assertIn(trecho, resposta["detalhe"])
        return resposta

    def certo(self, action, **campos):
        resposta = self.usar(action, **campos)
        self.assertTrue(resposta["ok"], resposta)
        return resposta

    def voltar(self):
        return json.loads(desfazer.desfazer_ultimo())


class Entrada(Base):
    def test_pedido_torto_nunca_levanta_erro(self):
        for pedido in (None, {}, [], {"action": None}, {"action": "apagar_tudo"}, {"action": 7},
                       {"action": "list", "path": 5}, {"action": "write", "path": None, "name": None},
                       {"action": "read", "path": "a\0b"}, {"action": "find", "max_results": "muitos", "path": {}}):
            resposta = json.loads(arquivos.ferramenta(pedido))
            self.assertIsInstance(resposta["detalhe"], str)
        self.assertFalse(json.loads(arquivos.ferramenta(None))["ok"])
        self.recusa("apagar_tudo", "Não existe a ação")

    def test_acao_com_maiuscula_e_espaco(self):
        self.certo("  LIST ")

    def test_toda_acao_declarada_existe(self):
        self.assertEqual(set(arquivos.SCHEMA["properties"]["action"]["enum"]), set(arquivos._OPERACOES))

    def test_uma_linha_no_registro_sem_o_conteudo(self):
        linhas = []
        player = types.SimpleNamespace(write_log=linhas.append)
        arquivos.ferramenta({"action": "create_file", "name": "a.txt", "content": "minha senha"}, player)
        self.assertEqual(linhas, ["SYS: arquivos, create_file: a.txt"])

    def test_numeros_e_logicos_como_texto(self):
        for valor, esperado in (("false", False), ("0", False), ("não", False), ("NAO", False), (False, False),
                                ("true", True), (1, True), (None, True), ("", True)):
            self.assertIs(arquivos.logico({"x": valor}, "x", True), esperado, valor)
        for valor, esperado in (("7", 7), (7.9, 7), ("-1", 10), (0, 10), ("abc", 10), (None, 10), (999, 50),
                                (float("inf"), 10)):
            self.assertEqual(arquivos.inteiro({"x": valor}, "x", 10, 50), esperado, valor)

    def test_tamanhos(self):
        self.assertEqual([arquivos.tamanho(n) for n in (0, 812, 1536, 5 * 1024 ** 2, 3 * 1024 ** 5)],
                         ["0 B", "812 B", "1,5 KB", "5,0 MB", "3072,0 TB"])

    def test_permissao_negada_diz_onde_liberar_no_mac(self):
        self.trocar(plataforma, "MAC", True)
        with mock.patch.object(os, "scandir", side_effect=PermissionError(errno.EPERM, "não")):
            self.recusa("list", "Privacidade e Segurança")


class Resolver(Base):
    def test_atalhos(self):
        casos = {
            "": self.mesa, None: self.mesa, "desktop": self.mesa, "DESKTOP/": self.mesa, "Mesa": self.mesa,
            "Área de Trabalho": self.mesa, "area de trabalho": self.mesa,
            "desktop/notas/x.md": self.mesa / "notas/x.md", "desktop\\notas\\x.md": self.mesa / "notas/x.md",
            "documentos": self.docs, "Documents/a": self.docs / "a", "músicas": self.casa / "Music",
            "home": self.casa, "~": self.casa, "~/x": self.casa / "x", "~\\x": self.casa / "x",
            '"~/com espaço"': self.casa / "com espaço", " 'desktop' ": self.mesa,
            "notas.txt": self.casa / "notas.txt", "projetos/a.txt": self.casa / "projetos/a.txt",
        }
        for dito, esperado in casos.items():
            self.assertEqual(arquivos.resolver(dito), esperado, repr(dito))
        self.assertEqual(arquivos.resolver(str(self.fora)), self.fora)

    def test_relativo_nao_vale_a_partir_da_pasta_do_processo(self):
        antes = os.getcwd()
        self.addCleanup(os.chdir, antes)
        os.chdir(self.nosso)
        self.certo("create_file", path="notas.txt", content="oi")
        self.assertTrue((self.casa / "notas.txt").exists())
        self.assertFalse((self.nosso / "notas.txt").exists())

    def test_videos_no_mac_ficam_em_movies(self):
        self.trocar(plataforma, "MAC", True)
        self.assertEqual(arquivos.resolver("vídeos"), self.casa / "Movies")
        self.trocar(plataforma, "MAC", False)
        self.assertEqual(arquivos.resolver("videos"), self.casa / "Videos")

    def test_pastas_do_linux(self):
        self.trocar(plataforma, "LINUX", True)
        self.trocar(plataforma, "MAC", False)
        (self.casa / "Documentos").mkdir()
        (self.casa / ".config").mkdir()
        (self.casa / ".config" / "user-dirs.dirs").write_text(
            '# comentário\nXDG_DOCUMENTS_DIR="$HOME/Documentos"\nXDG_MUSIC_DIR="$HOME/NaoExiste"\n')
        self.assertEqual(arquivos.resolver("documents"), self.casa / "Documentos")
        self.assertEqual(arquivos.resolver("music"), self.casa / "Music")
        with mock.patch.dict(os.environ, {"XDG_DOCUMENTS_DIR": str(self.docs)}):
            self.assertEqual(arquivos.resolver("documents"), self.docs)


class Travas(Base):
    MUDAM = ("create_file", "create_folder", "write", "delete", "rename", "move")

    def pedir(self, acao, caminho, **campos):
        extras = {"content": "x", "new_name": "outro", "destination": "documents"}
        return self.usar(acao, path=str(caminho), **{**extras, **campos})

    def test_fora_da_pasta_pessoal(self):
        alvo = self.fora / "hosts"
        alvo.write_text("127.0.0.1")
        relativo = "../fora/hosts"
        caminhos = (alvo, self.fora / "inexistente", relativo, f"~/{relativo}", f"desktop/../{relativo}")
        for acao in ("list", "info", "read", "find", "largest", "copy", *self.MUDAM):
            respostas = {json.dumps(self.pedir(acao, caminho), ensure_ascii=False) for caminho in caminhos}
            # A mesma frase para o que existe e para o que não existe.
            self.assertEqual(len(respostas), 1, acao)
            self.assertIn(travas.FORA_DA_AREA, respostas.pop(), acao)
        self.assertEqual(alvo.read_text(), "127.0.0.1")
        self.assertEqual(desfazer.historico(), [])

    def test_name_nao_fura_a_trava(self):
        (self.fora / "x").write_text("dela")
        for nome in (str(self.fora / "x"), "../../fora/x", "..\\..\\fora\\x"):
            for acao in ("read", "info", "copy", *self.MUDAM):
                self.recusa(acao, travas.FORA_DA_AREA, path="desktop", name=nome, content="y", new_name="z",
                            destination="documents")
        self.assertEqual((self.fora / "x").read_text(), "dela")

    def test_destino_fora(self):
        (self.mesa / "a.txt").write_text("a")
        for destino in (str(self.fora), "~/../fora/", str(self.fora / "novo.txt"), "documents/../../fora/b"):
            for acao in ("move", "copy"):
                self.recusa(acao, travas.FORA_DA_AREA, name="a.txt", destination=destino)
        self.assertEqual(os.listdir(self.fora), [])

    def test_pasta_vizinha_com_o_mesmo_comeco_de_nome(self):
        vizinha = self.casa.with_name("casa2")
        vizinha.mkdir()
        self.recusa("list", travas.FORA_DA_AREA, path=str(vizinha))

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_atalho_que_aponta_para_fora(self):
        (self.fora / "a").write_text("dela")
        (self.casa / "porta").symlink_to(self.fora)
        for acao in ("list", "find", "largest"):
            self.recusa(acao, travas.FORA_DA_AREA, path="~/porta")
        for acao in ("read", "write", "copy", "delete", "rename", "move"):
            self.recusa(acao, travas.FORA_DA_AREA, path="~/porta/a", content="x", new_name="b", destination="desktop")
        (self.mesa / "b").write_text("b")
        self.recusa("move", travas.FORA_DA_AREA, name="b", destination="~/porta")
        self.recusa("create_file", travas.FORA_DA_AREA, path="~/porta", name="novo")
        self.assertEqual({p.name: p.read_text() for p in self.fora.iterdir()}, {"a": "dela"})

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_atalho_em_circulo(self):
        (self.casa / "volta").symlink_to(self.casa / "volta")
        self.recusa("read", path="~/volta")
        self.assertTrue(arquivos.sensivel(self.casa / "volta"))

    def segredos(self):
        casa, dados = self.casa, self.nosso / "dados"
        return [
            dados / "chaves.json", dados / "ajustes.json", dados, dados / "lkm2" / "auth.json", dados / "rostos",
            configuracao.CHAVES_LEGADAS, casa / "outra" / "api_keys.json",
            casa / ".ssh" / "config", casa / ".ssh", casa / ".gnupg" / "x", casa / ".aws" / "credentials",
            casa / ".config" / "gcloud" / "credentials.db", casa / "Library" / "Keychains" / "login.keychain-db",
            casa / "Library/Application Support/Google/Chrome/Default/Login Data",
            casa / "AppData/Roaming/Microsoft/Credentials/abc", casa / ".mozilla/firefox/a/logins.json",
            casa / "projeto" / ".env", casa / "projeto" / ".env.local", casa / "projeto" / "prod.env",
            casa / "x" / "id_rsa", casa / "x" / "id_ed25519", casa / "x" / "id_rsa.antigo",
            casa / "x" / "servidor.pem", casa / "x" / "loja.p12", casa / "x" / "senhas.kdbx",
        ]

    def test_lugares_que_guardam_senha(self):
        for alvo in self.segredos():
            self.assertTrue(arquivos.sensivel(alvo), alvo)
            self.assertFalse(arquivos.pode_gravar(alvo), alvo)
            self.assertTrue(arquivos.sensivel(Path(str(alvo).upper().replace(str(self.casa).upper(), str(self.casa)))),
                            alvo)
        for alvo in (self.casa / "x" / "id_rsa.pub", self.casa / "envelope.txt", self.mesa / "chaves.json",
                     self.nosso / "dados/uploads/foto.jpg", self.nosso / "dados/reunioes/2026.md", self.mesa,
                     self.casa, self.nosso, self.casa / ".sshx"):
            self.assertFalse(arquivos.sensivel(alvo), alvo)

    def test_ponto_ponto_e_relativo_nao_enganam(self):
        dados = self.nosso / "dados"
        self.assertTrue(arquivos.sensivel(dados / "uploads" / ".." / "chaves.json"))
        self.assertTrue(arquivos.sensivel(Path("~/.ssh/config")))
        antes = os.getcwd()
        self.addCleanup(os.chdir, antes)
        os.chdir(dados)
        self.assertTrue(arquivos.sensivel(Path("chaves.json")))
        self.assertTrue(arquivos.sensivel(Path("uploads/../ajustes.json")))
        self.assertFalse(arquivos.sensivel(Path("uploads/foto.jpg")))
        self.assertTrue(arquivos.sensivel(Path("a\0b")))

    def test_pasta_chamada_env_nao_e_segredo(self):
        (self.casa / "projeto" / ".env" / "lib").mkdir(parents=True)
        self.assertFalse(arquivos.sensivel(self.casa / "projeto" / ".env"))

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_atalho_para_segredo(self):
        ssh = self.casa / ".ssh"
        ssh.mkdir()
        (ssh / "chave").write_text("SEGREDO")
        (self.mesa / "inocente").symlink_to(ssh)
        (self.mesa / "nota.txt").symlink_to(self.nosso / "dados" / "chaves.json")
        (self.nosso / "dados" / "uploads" / "foto.jpg").symlink_to(self.nosso / "dados" / "chaves.json")
        for alvo in (self.mesa / "inocente" / "chave", self.mesa / "nota.txt", self.nosso / "dados/uploads/foto.jpg"):
            self.assertTrue(arquivos.sensivel(alvo), alvo)
            for acao in ("read", "copy", "write"):
                resposta = self.recusa(acao, travas.GUARDA_SENHAS, path=str(alvo), content="x", destination="documents")
                self.assertNotIn("SEGREDO", json.dumps(resposta))
        # A pasta de senhas pode ser ela mesma um atalho para outro lugar.
        (self.casa / "guardado").mkdir()
        (self.casa / ".aws").symlink_to(self.casa / "guardado")
        self.assertTrue(arquivos.sensivel(self.casa / "guardado" / "qualquer"))

    @unittest.skipUnless(Path("/System/Volumes/Data").exists(), "só no Mac")
    def test_o_mesmo_lugar_por_outro_caminho_do_disco(self):
        outro = Path("/System/Volumes/Data") / (self.nosso / "dados/chaves.json").resolve().relative_to("/")
        self.assertTrue(outro.exists())
        self.assertTrue(arquivos.sensivel(outro))
        self.assertFalse(arquivos.pode_gravar(outro.parents[1] / "jarvis" / "x.py"))

    def test_nada_le_nem_mexe_em_segredo(self):
        for alvo in self.segredos():
            if alvo.name in ("dados", "rostos", ".ssh"):
                continue
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_text("SEGREDO")
            for acao in ("read", "copy", *self.MUDAM):
                resposta = self.pedir(acao, alvo)
                self.assertFalse(resposta["ok"], (acao, alvo))
                self.assertNotIn("SEGREDO", json.dumps(resposta))
            self.assertEqual(alvo.read_text(), "SEGREDO")

    def test_maiusculas_nao_enganam(self):
        (self.casa / ".ssh").mkdir()
        (self.casa / ".ssh" / "id_rsa").write_text("SEGREDO")
        self.recusa("read", travas.GUARDA_SENHAS, path="~/.SSH/ID_RSA")
        self.recusa("read", travas.GUARDA_SENHAS, path=str(self.nosso / "DADOS" / "Chaves.JSON"))
        self.recusa("create_file", travas.E_DO_JARVIS, path=str(self.nosso / "EXTENSOES" / "a.py"))
        self.assertFalse(self.usar("delete", path=str(self.casa / "DESKTOP"))["ok"])

    def test_pasta_com_segredo_dentro_nao_sai_do_lugar(self):
        (self.casa / ".config" / "gcloud").mkdir(parents=True)
        for acao in ("copy", "move", "delete", "rename"):
            self.recusa(acao, "senhas", path="~/.config", destination="desktop", new_name="outra")
        self.recusa("copy", travas.GUARDA_SENHAS, path=str(self.nosso / "dados"), destination="desktop")
        self.recusa("copy", "senhas", path=str(self.nosso), destination="desktop")
        self.assertEqual(os.listdir(self.mesa), [])

    def test_a_pasta_do_jarvis_e_so_de_leitura(self):
        (self.nosso / "jarvis" / "voz.py").write_text("codigo")
        (self.mesa / "a.py").write_text("a")
        self.assertEqual(self.certo("read", path=str(self.nosso / "jarvis/voz.py"))["texto"], "codigo")
        for pasta in ("extensoes", "jarvis", ".", "../biblioteca", "extensoes/../jarvis"):
            self.recusa("create_file", travas.E_DO_JARVIS, path=str(self.nosso / pasta), name="mau.py", content="x")
            self.recusa("create_folder", travas.E_DO_JARVIS, path=str(self.nosso / pasta), name="nova")
            self.recusa("move", travas.E_DO_JARVIS, name="a.py", destination=str(self.nosso / pasta / "mau.py"))
            self.recusa("copy", travas.E_DO_JARVIS, name="a.py", destination=str(self.nosso / pasta / "mau.py"))
        for acao in ("write", "delete", "rename", "move"):
            self.assertIn(travas.E_DO_JARVIS, self.pedir(acao, self.nosso / "jarvis/voz.py")["detalhe"])
        self.assertEqual(os.listdir(self.nosso / "extensoes"), [])
        self.certo("copy", path=str(self.nosso / "jarvis/voz.py"), destination="desktop")

    def test_oficinas_dentro_da_pasta_do_jarvis(self):
        for alvo in (self.nosso / "dados/uploads/a.txt", self.nosso / "trabalhos/site/index.html"):
            self.assertTrue(arquivos.pode_gravar(alvo), alvo)
            self.certo("create_file", path=str(alvo), content="x")
        self.assertFalse(arquivos.pode_gravar(self.nosso / "dados/reunioes/a.md"))
        self.assertFalse(arquivos.pode_gravar(self.nosso / "dados/uploads/../../jarvis/a.py"))
        self.assertFalse(self.usar("delete", path=str(self.nosso / "dados/uploads"))["ok"])

    def test_jarvis_solto_na_mesa_nao_trava_a_mesa(self):
        self.trocar(configuracao, "RAIZ", self.mesa)
        self.assertTrue(arquivos.pode_gravar(self.mesa / "a.txt"))
        self.assertFalse(arquivos.pode_gravar(self.nosso / "a.txt"))

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_atalho_para_a_pasta_do_jarvis(self):
        (self.mesa / "ext").symlink_to(self.nosso / "extensoes")
        self.recusa("create_file", travas.E_DO_JARVIS, path="desktop/ext", name="mau.py", content="x")
        (self.mesa / "a.py").write_text("a")
        self.recusa("move", travas.E_DO_JARVIS, name="a.py", destination="desktop/ext")
        self.assertEqual(os.listdir(self.nosso / "extensoes"), [])

    def test_lugares_que_executam_sozinhos(self):
        casa = self.casa
        for alvo in (casa / ".zshrc", casa / ".bashrc", casa / ".profile", casa / ".BASH_PROFILE",
                     casa / "dotfiles" / ".zshrc", casa / "Library/LaunchAgents/mau.plist",
                     casa / "library/launchagents/mau.plist", casa / ".config/autostart/mau.desktop",
                     casa / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/mau.bat",
                     casa / "site/.git/hooks/pre-commit", casa / "site/.git/config", casa / "nu.git/hooks/update"):
            self.assertFalse(arquivos.pode_gravar(alvo), alvo)
            self.recusa("write", travas.RODA_SOZINHO, path=str(alvo), content="mau")
            self.recusa("create_file", travas.RODA_SOZINHO, path=str(alvo), content="mau")
            self.assertFalse(alvo.exists())
        self.assertTrue(arquivos.pode_gravar(casa / "site" / "hooks" / "useTema.ts"))
        (casa / "inocente.txt").write_text("mau")
        self.recusa("rename", travas.RODA_SOZINHO, path="~/inocente.txt", new_name=".zshrc")
        self.recusa("move", travas.RODA_SOZINHO, path="~/inocente.txt", destination="~/.zprofile")
        self.recusa("copy", travas.RODA_SOZINHO, path="~/inocente.txt", destination="~/site/.git/hooks/pre-push")
        (casa / "pacote" / "autostart").mkdir(parents=True)
        for acao in ("copy", "move"):
            self.recusa(acao, travas.RODA_SOZINHO, path="~/pacote", destination="~/.config")
        self.recusa("rename", travas.RODA_SOZINHO, path="~/pacote", new_name=".config")

    def test_pastas_protegidas(self):
        (self.casa / "AppData").mkdir()
        for pasta in ("home", "desktop", "downloads", "documents", "pictures", "music", "videos", "~/Library",
                      "~/AppData", "~/Desktop/../Documents", str(self.casa / "Programas"), str(self.raiz)):
            for acao in ("delete", "rename", "move"):
                self.recusa(acao, path=pasta, new_name="x", destination="~/Downloads/novo")
        self.assertEqual(os.listdir(self.lixeira), [])
        self.assertTrue(self.docs.is_dir())
        (self.docs / "a.txt").write_text("a")
        self.certo("copy", path="documents", destination="desktop")      # copiar pode
        self.assertTrue((self.mesa / "Documents" / "a.txt").exists())

    def test_quem_extrai_sabe_de_lugar_reservado(self):
        self.assertTrue(travas.guarda_lugar_reservado(self.casa / ".config"))
        self.assertTrue(travas.guarda_lugar_reservado(self.casa))
        self.assertFalse(travas.guarda_lugar_reservado(self.docs))


class Olhar(Base):
    def test_lista_em_ordem_sem_ocultos(self):
        (self.mesa / "Zebra").mkdir()
        for nome in ("b.txt", "Árvore.txt", ".oculto"):
            (self.mesa / nome).write_text("12345")
        resposta = self.certo("list")
        self.assertEqual(resposta["itens"], [{"nome": "Árvore.txt", "tipo": "arquivo", "tamanho": "5 B"},
                                             {"nome": "b.txt", "tipo": "arquivo", "tamanho": "5 B"},
                                             {"nome": "Zebra", "tipo": "pasta"}])
        self.assertEqual(resposta["total"], 3)
        self.assertEqual(resposta["detalhe"], "A pasta Mesa tem 3 itens.")

    def test_lista_vazia_e_recusas(self):
        self.assertIn("vazia", self.certo("list")["detalhe"])
        (self.mesa / "a.txt").write_text("a")
        for acao in ("list", "find", "largest"):
            self.recusa(acao, "Não encontrei", path="desktop/sumida")
            self.recusa(acao, "é um arquivo", path="desktop/a.txt")

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_atalho_quebrado_aparece_sem_tamanho(self):
        (self.mesa / "quebrado").symlink_to(self.casa / "nada")
        self.assertEqual(self.certo("list")["itens"], [{"nome": "quebrado", "tipo": "arquivo"}])

    def test_lista_com_teto(self):
        for i in range(250):
            (self.mesa / f"{i:03}.txt").touch()
        resposta = self.certo("list")
        self.assertEqual((len(resposta["itens"]), resposta["total"]), (100, 250))
        self.assertIn("150 de fora", resposta["detalhe"])

    def test_info(self):
        (self.mesa / "a.PDF").write_bytes(b"x" * 2048)
        dados = self.certo("info", name="a.PDF")["dados"]
        self.assertEqual((dados["nome"], dados["tipo"], dados["tamanho"], dados["extensao"]),
                         ("a.PDF", "arquivo", "2,0 KB", ".PDF"))
        self.assertRegex(dados["modificado_em"], r"^\d\d/\d\d/\d{4} \d\d:\d\d$")
        (self.mesa / "Pasta").mkdir()
        (self.mesa / "Pasta" / "b").touch()
        dados = self.certo("info", path="desktop/Pasta")["dados"]
        self.assertEqual((dados["tipo"], dados["itens_dentro"]), ("pasta", 1))
        self.assertNotIn("tamanho", dados)
        self.assertNotIn("extensao", dados)
        self.recusa("info", "Não encontrei", name="sumido.txt")

    def test_data_de_criacao_so_quando_o_sistema_guarda(self):
        (self.mesa / "a").touch()
        nascimento = time.mktime((2020, 1, 2, 3, 4, 0, 0, 0, -1))
        base = {"st_mtime": nascimento + 60, "st_ctime": nascimento + 90 * 86400, "st_size": 1, "st_mode": 0o100644}
        with mock.patch.object(Path, "stat", lambda *_a, **_k: types.SimpleNamespace(**base)), \
                mock.patch.object(Path, "is_dir", lambda _p: False):
            self.assertNotIn("criado_em", self.certo("info", name="a")["dados"])
        with mock.patch.object(Path, "stat",
                               lambda *_a, **_k: types.SimpleNamespace(**base, st_birthtime=nascimento)), \
                mock.patch.object(Path, "is_dir", lambda _p: False):
            self.assertEqual(self.certo("info", name="a")["dados"]["criado_em"], "02/01/2020 03:04")

    def test_leitura(self):
        (self.mesa / "a.txt").write_bytes("\ufeffação".encode() + b"\xff!")
        resposta = self.certo("read", name="a.txt")
        self.assertEqual((resposta["texto"], resposta["cortado"]), ("ação!", False))
        (self.mesa / "b.txt").write_text("é" * 10_000)
        resposta = self.certo("read", name="b.txt")
        self.assertEqual((len(resposta["texto"]), resposta["cortado"], resposta["total"]), (4000, True, 10_000))
        (self.mesa / "c.bin").write_bytes(b"PK\0\0")
        self.recusa("read", "file_processor", name="c.bin")
        self.recusa("read", "é uma pasta", path="documents")
        self.recusa("read", "Não encontrei", name="sumido")

    def test_arquivo_gigante_nao_e_carregado(self):
        grande = self.mesa / "log.txt"
        with grande.open("wb") as aberto:
            aberto.write("á".encode() * 5000)
            aberto.truncate(6 * 1024 * 1024)
        lidos = []
        abrir = Path.open

        def vigiar(caminho, *a, **k):
            aberto = abrir(caminho, *a, **k)
            ler = aberto.read
            return mock.MagicMock(__enter__=lambda s: s, __exit__=lambda *a: aberto.close(),
                                  read=lambda n=-1: lidos.append(n) or ler(n))
        with mock.patch.object(Path, "open", vigiar):
            resposta = self.certo("read", name="log.txt")
        self.assertEqual(lidos, [16_000])
        self.assertEqual((len(resposta["texto"]), resposta["total"]), (4000, 6 * 1024 * 1024))
        self.assertIn("6,0 MB", resposta["detalhe"])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "precisa de fila do sistema")
    def test_fila_do_sistema_nao_trava(self):
        os.mkfifo(self.mesa / "fila")
        self.recusa("read", "não é um arquivo comum", name="fila")
        self.recusa("write", "não é um arquivo comum", name="fila", content="x")
        self.recusa("copy", "não é um arquivo comum", name="fila", destination="documents")

    def test_disco(self):
        with mock.patch.object(arquivos.shutil, "disk_usage", lambda _c: (1000 * 1024 ** 3, 625 * 1024 ** 3, 375 * 1024 ** 3)):
            resposta = self.certo("disk_usage")
        self.assertEqual(resposta["livre_bytes"], 375 * 1024 ** 3)
        self.assertIn("625,0 GB em uso (62,5%)", resposta["detalhe"])
        self.certo("disk_usage", path=str(self.fora))      # a única ação sem trava de área: não lê arquivo
        self.recusa("disk_usage", path="~/sumida")


class Procurar(Base):
    def nomes(self, action="find", **campos):
        return [item["nome"] for item in self.certo(action, **campos)["itens"]]

    def test_filtros_se_somam(self):
        for nome in ("Orçamento.PDF", "orçamento.txt", "foto.pdf", "xpdf"):
            (self.docs / nome).touch()
        self.assertEqual(self.nomes(path="documents", name="ORÇA", extension="pdf"), ["Orçamento.PDF"])
        for extensao in ("pdf", ".pdf", "*.PDF"):
            self.assertEqual(sorted(self.nomes(path="documents", extension=extensao)), ["Orçamento.PDF", "foto.pdf"])
        resposta = self.certo("find", path="documents", name="nada")
        self.assertEqual(resposta["itens"], [])
        self.assertIn('com "nada" no nome na pasta Documentos', resposta["detalhe"])
        self.assertNotIn("total", resposta)

    def test_acento_gravado_de_outra_forma(self):
        (self.docs / "relato\u0301rio.txt").touch()
        self.assertEqual(len(self.nomes(path="documents", name="relatório")), 1)

    def test_limite_de_resultados(self):
        for i in range(60):
            (self.docs / f"{i}.txt").touch()
        self.assertEqual(len(self.nomes(path="documents", max_results=0)), 20)
        self.assertEqual(len(self.nomes(path="documents", max_results="300")), 50)
        self.assertIn("pode haver mais", self.certo("find", path="documents", max_results=3)["detalhe"])
        self.assertEqual(len(self.nomes("largest", path="documents", count=-1)), 10)

    def test_nao_se_perde_em_library(self):
        self.trocar(plataforma, "MAC", True)
        for i in range(600):
            (self.casa / "Library" / f"cache{i}").mkdir()
        (self.casa / "Library" / "alvo.txt").touch()
        for pasta in ("projeto/node_modules", ".oculta", "AppData", "Editor.app"):
            (self.casa / pasta).mkdir(parents=True)
            (self.casa / pasta / "alvo.txt").touch()
        (self.docs / "alvo.txt").touch()
        achado = self.certo("find", path="home", name="alvo")["itens"]
        self.assertEqual([item["pasta"] for item in achado], [str(self.docs.resolve())])
        self.assertEqual(len(self.nomes(path="~/Library", name="alvo")), 1)      # pedida, a pasta vale
        self.assertEqual(len(self.nomes(path="~/.oculta", name="alvo")), 1)

    def test_icloud_e_discos_de_nuvem_no_mac(self):
        icloud = self.casa / "Library/Mobile Documents/com~apple~CloudDocs/Contratos"
        nuvem = self.casa / "Library/CloudStorage/GoogleDrive"
        for pasta in (icloud, nuvem):
            pasta.mkdir(parents=True)
            (pasta / "alvo.txt").write_text("abc")
        self.trocar(plataforma, "MAC", True)
        self.assertEqual(len(self.nomes(path="home", name="alvo")), 2)
        self.assertEqual(self.nomes("largest", path="home").count("alvo.txt"), 2)
        self.trocar(plataforma, "MAC", False)
        self.assertEqual(self.nomes(path="home", name="alvo"), [])

    def test_pastas_rasas_primeiro(self):
        (self.docs / "a/b/c").mkdir(parents=True)
        (self.docs / "a/b/c/alvo1").touch()
        (self.docs / "z").mkdir()
        (self.docs / "z/alvo2").touch()
        self.assertEqual(self.nomes(path="documents", name="alvo", max_results=1), ["alvo2"])

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_nao_segue_atalho_de_pasta(self):
        (self.fora / "alvo.txt").touch()
        (self.docs / "porta").symlink_to(self.fora)
        (self.docs / "roda").symlink_to(self.docs)
        self.assertEqual(self.nomes(path="documents", name="alvo"), [])

    def test_para_no_prazo_e_avisa(self):
        (self.docs / "a").touch()
        self.trocar(arquivos, "_BUSCA_S", -1.0)
        self.trocar(arquivos, "_MAIORES_S", -1.0)
        self.assertIn("só em parte das pastas", self.certo("find", path="documents")["detalhe"])
        resposta = self.certo("largest", path="documents")
        self.assertIn("só parte das pastas", resposta["detalhe"])
        self.assertNotIn("total", resposta)

    def test_maiores(self):
        for nome, bytes_ in (("p", 10), ("g", 3000), ("m", 200), ("m2", 200)):
            (self.docs / nome).write_bytes(b"x" * bytes_)
        resposta = self.certo("largest", path="documents", count=3)
        self.assertEqual([item["nome"] for item in resposta["itens"]][0], "g")
        self.assertEqual((len(resposta["itens"]), resposta["total"]), (3, 4))
        self.assertEqual(resposta["itens"][0]["tamanho"], "2,9 KB")
        self.assertIn("nenhum arquivo", self.certo("largest", path="music")["detalhe"])


class CriarEEscrever(Base):
    def test_criar_e_desfazer(self):
        resposta = self.certo("create_file", name="notas/a.md", content="linha\r\noutra\n")
        alvo = self.mesa / "notas" / "a.md"
        self.assertEqual(alvo.read_bytes(), b"linha\r\noutra\n")
        self.assertEqual(resposta["arquivo"], str(alvo.resolve()))
        self.assertEqual(desfazer.historico(), ["a.md criado"])
        self.assertTrue(self.voltar()["ok"])
        self.assertFalse(alvo.exists())
        self.assertEqual(os.listdir(self.lixeira), [])

    def test_criar_nao_passa_por_cima(self):
        (self.mesa / "a.txt").write_text("dela")
        self.recusa("create_file", "use write", name="a.txt", content="nova")
        self.assertEqual((self.mesa / "a.txt").read_text(), "dela")
        self.assertEqual(desfazer.historico(), [])

    def test_criado_e_editado_vai_para_a_lixeira(self):
        self.certo("create_file", name="a.txt", content="")
        (self.mesa / "a.txt").write_text("trabalho dela")
        self.assertTrue(self.voltar()["ok"])
        self.assertFalse((self.mesa / "a.txt").exists())
        self.assertEqual((self.lixeira / "a.txt").read_text(), "trabalho dela")

    def test_desfazer_o_que_ja_sumiu(self):
        self.certo("create_file", name="a.txt")
        (self.mesa / "a.txt").unlink()
        resposta = self.voltar()
        self.assertFalse(resposta["ok"])
        self.assertIn("já não está mais", resposta["detalhe"])

    def test_falta_o_nome(self):
        for acao in ("create_file", "write"):
            self.recusa(acao, "nome do arquivo", content="x")
            self.recusa(acao, "nome do arquivo", path="documents", content="x")
            self.recusa(acao, "nome do arquivo", path="documents/nova/", content="x")
        self.recusa("create_folder", "nome da pasta")

    def test_pasta(self):
        self.certo("create_folder", name="Orçamentos/2026")
        self.assertTrue((self.mesa / "Orçamentos/2026").is_dir())
        (self.mesa / "Orçamentos/2026/.DS_Store").touch()
        self.assertTrue(self.voltar()["ok"])
        self.assertFalse((self.mesa / "Orçamentos/2026").exists())
        self.assertTrue((self.mesa / "Orçamentos").is_dir())

    def test_pasta_que_ja_existia(self):
        (self.mesa / "X").mkdir()
        self.assertIn("já existia", self.certo("create_folder", name="X")["detalhe"])
        self.assertEqual(desfazer.historico(), [])
        (self.mesa / "arq").write_text("a")
        self.recusa("create_folder", "Já existe um arquivo", name="arq")
        self.recusa("create_folder", name="arq/dentro")

    def test_pasta_com_coisas_fica(self):
        self.certo("create_folder", name="X")
        (self.mesa / "X" / "dela.txt").write_text("a")
        resposta = self.voltar()
        self.assertFalse(resposta["ok"])
        self.assertIn("coisas dentro", resposta["detalhe"])
        self.assertTrue((self.mesa / "X" / "dela.txt").exists())

    def test_escrever_e_desfazer_devolve_os_mesmos_bytes(self):
        alvo = self.mesa / "a.txt"
        alvo.write_bytes("ação".encode("latin-1"))
        alvo.chmod(0o640)
        self.certo("write", name="a.txt", content="novo")
        self.assertEqual((alvo.read_text(), alvo.stat().st_mode & 0o777), ("novo", 0o640 if os.name != "nt" else 0o666))
        self.assertTrue(self.voltar()["ok"])
        self.assertEqual(alvo.read_bytes(), "ação".encode("latin-1"))
        self.assertEqual([p.name for p in self.mesa.iterdir()], ["a.txt"])      # nenhum provisório esquecido

    def test_acrescentar(self):
        alvo = self.mesa / "a.txt"
        alvo.write_text("um")
        self.certo("write", name="a.txt", content="dois", append=True)
        self.assertEqual(alvo.read_text(), "umdois")
        self.voltar()
        self.assertEqual(alvo.read_text(), "um")
        self.certo("write", name="a.txt", content="três", append="false")
        self.assertEqual(alvo.read_text(encoding="utf-8"), "três")

    def test_escrever_em_arquivo_novo(self):
        self.certo("write", path="documents/nova", name="a.txt", content="x")
        self.assertTrue(self.voltar()["ok"])
        self.assertFalse((self.docs / "nova/a.txt").exists())
        self.recusa("write", "o que devo escrever", name="b.txt")

    def test_arquivo_grande_nao_tem_volta(self):
        alvo = self.mesa / "g.txt"
        alvo.write_bytes(b"x" * 1_000_001)
        self.assertIn("não tem volta", self.certo("write", name="g.txt", content="novo")["detalhe"])
        self.assertEqual(alvo.read_text(), "novo")
        self.assertEqual(desfazer.historico(), [])
        alvo.write_bytes(b"x" * 1_000_000)
        self.certo("write", name="g.txt", content="novo")
        self.voltar()
        self.assertEqual(alvo.stat().st_size, 1_000_000)

    def test_volta_guarda_o_que_a_pessoa_escreveu_depois(self):
        alvo = self.mesa / "a.txt"
        alvo.write_text("antes")
        self.certo("write", name="a.txt", content="jarvis")
        alvo.write_text("dela, mais novo")
        self.assertTrue(self.voltar()["ok"])
        self.assertEqual(alvo.read_text(), "antes")
        self.assertEqual((self.lixeira / "a.txt").read_text(), "dela, mais novo")

    def test_volta_de_escrita_quando_a_pasta_sumiu(self):
        pasta = self.docs / "p"
        pasta.mkdir()
        (pasta / "a.txt").write_text("antes")
        self.certo("write", path="documents/p/a.txt", content="depois")
        (pasta / "a.txt").unlink()
        pasta.rmdir()
        self.assertTrue(self.voltar()["ok"])
        self.assertEqual((pasta / "a.txt").read_text(), "antes")

    def test_falha_no_meio_nao_estraga(self):
        alvo = self.mesa / "a.txt"
        alvo.write_text("inteiro")
        with mock.patch.object(arquivos.os, "replace", side_effect=OSError(errno.ENOSPC, "cheio")):
            self.recusa("write", "disco está cheio", name="a.txt", content="novo")
        self.assertEqual(alvo.read_text(), "inteiro")
        self.assertEqual([p.name for p in self.mesa.iterdir()], ["a.txt"])
        with mock.patch.object(Path, "write_bytes", side_effect=OSError(errno.ENOSPC, "cheio")):
            self.recusa("create_file", "disco está cheio", name="b.txt", content="novo")
        self.assertFalse((self.mesa / "b.txt").exists())

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_escrever_por_um_atalho_troca_o_arquivo_apontado(self):
        (self.docs / "real.txt").write_text("a")
        (self.mesa / "atalho.txt").symlink_to(self.docs / "real.txt")
        self.certo("write", name="atalho.txt", content="b")
        self.assertTrue((self.mesa / "atalho.txt").is_symlink())
        self.assertEqual((self.docs / "real.txt").read_text(), "b")


class MoverCopiarRenomear(Base):
    def test_mover_e_desfazer(self):
        (self.mesa / "a.txt").write_text("a")
        resposta = self.certo("move", name="a.txt", destination="documents")
        self.assertEqual(resposta["detalhe"], "Movi a.txt para a pasta Documentos.")
        self.assertEqual(desfazer.historico(), ["a.txt movido para a pasta Documentos"])
        self.assertTrue((self.docs / "a.txt").exists())
        self.assertTrue(self.voltar()["ok"])
        self.assertTrue((self.mesa / "a.txt").exists())

    def test_destinos(self):
        (self.mesa / "a.txt").write_text("a")
        self.certo("move", name="a.txt", destination="documents/novo/b.txt")
        self.assertTrue((self.docs / "novo/b.txt").is_file())
        self.certo("move", path="documents/novo/b.txt", destination="documents/outra/")
        self.assertTrue((self.docs / "outra/b.txt").is_file())
        self.recusa("move", "para onde", path="documents/outra/b.txt")
        self.recusa("move", "o que devo mover", destination="documents")
        self.recusa("move", "Não encontrei", name="sumido", destination="documents")
        self.recusa("move", "já está na pasta outra", path="documents/outra/b.txt", destination="documents/outra")

    def test_nada_e_sobrescrito(self):
        (self.mesa / "a.txt").write_text("nova")
        (self.docs / "a.txt").write_text("dela")
        for acao in ("move", "copy"):
            self.recusa(acao, "Já existe", name="a.txt", destination="documents")
        self.assertEqual(((self.mesa / "a.txt").read_text(), (self.docs / "a.txt").read_text()), ("nova", "dela"))
        self.assertEqual(desfazer.historico(), [])

    def test_volta_nao_sobrescreve(self):
        (self.mesa / "a.txt").write_text("a")
        self.certo("move", name="a.txt", destination="documents")
        (self.mesa / "a.txt").write_text("outra")
        resposta = self.voltar()
        self.assertFalse(resposta["ok"])
        self.assertIn("Já existe", resposta["detalhe"])
        self.assertEqual((self.mesa / "a.txt").read_text(), "outra")

    def test_volta_recria_a_pasta_de_origem(self):
        (self.mesa / "p").mkdir()
        (self.mesa / "p/a.txt").write_text("a")
        self.certo("move", name="p/a.txt", destination="documents")
        (self.mesa / "p").rmdir()
        self.assertTrue(self.voltar()["ok"])
        self.assertTrue((self.mesa / "p/a.txt").exists())

    def test_pasta_para_onde_ja_ha_outra(self):
        for lugar, conteudo in ((self.mesa, "nova"), (self.docs, "antiga")):
            (lugar / "X").mkdir()
            (lugar / "X" / conteudo).touch()
        for acao in ("move", "copy"):
            self.recusa(acao, "Já existe", name="X", destination="documents")
        self.assertEqual(os.listdir(self.docs / "X"), ["antiga"])
        self.assertEqual(os.listdir(self.mesa / "X"), ["nova"])

    def test_pasta_para_dentro_dela_mesma(self):
        (self.mesa / "X" / "sub").mkdir(parents=True)
        for acao in ("move", "copy"):
            for destino in ("desktop/X/sub", "desktop/X", "desktop/X/novo/lugar", "desktop/x/SUB"):
                self.recusa(acao, name="X", destination=destino)
        self.assertEqual(os.listdir(self.mesa / "X"), ["sub"])
        self.assertEqual(os.listdir(self.mesa / "X/sub"), [])

    def test_copiar_arquivo_leva_a_data_e_desfaz_pela_lixeira(self):
        (self.mesa / "a.txt").write_text("a")
        os.utime(self.mesa / "a.txt", (1_000_000_000, 1_000_000_000))
        self.certo("copy", name="a.txt", destination="documents")
        self.assertEqual((self.docs / "a.txt").stat().st_mtime, 1_000_000_000)
        self.assertTrue(self.voltar()["ok"])
        self.assertTrue((self.lixeira / "a.txt").exists())
        self.assertTrue((self.mesa / "a.txt").exists())

    def test_copiar_pasta_e_desfazer(self):
        (self.mesa / "X/sub").mkdir(parents=True)
        (self.mesa / "X/sub/a").write_text("a")
        self.certo("copy", name="X", destination="documents/Copia")
        self.assertEqual((self.docs / "Copia/sub/a").read_text(), "a")
        (self.docs / "Copia/dela").write_text("posto depois")
        self.assertTrue(self.voltar()["ok"])
        self.assertTrue((self.lixeira / "Copia/dela").exists())
        self.assertTrue((self.mesa / "X/sub/a").exists())

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_copia_leva_os_atalhos_como_atalhos(self):
        (self.fora / "segredo").write_text("de fora")
        (self.mesa / "X").mkdir()
        (self.mesa / "X/quebrado").symlink_to("nada")
        (self.mesa / "X/fora").symlink_to(self.fora)
        self.certo("copy", name="X", destination="documents")
        self.assertTrue((self.docs / "X/quebrado").is_symlink())
        self.assertTrue((self.docs / "X/fora").is_symlink())

    def test_copia_que_falha_nao_deixa_resto(self):
        (self.mesa / "X").mkdir()
        (self.mesa / "X/a").write_text("a")

        def meia_copia(_de, para, **_k):
            (Path(para) / "metade").touch()
            raise arquivos.shutil.Error([("a", "b", "falhou")])
        with mock.patch.object(arquivos.shutil, "copytree", meia_copia):
            self.recusa("copy", "pela metade", name="X", destination="documents")
        self.assertFalse((self.docs / "X").exists())
        with mock.patch.object(arquivos.shutil, "copy2", side_effect=OSError(errno.ENOSPC, "cheio")):
            self.recusa("copy", "disco está cheio", path="desktop/X/a", destination="documents")
        self.assertFalse((self.docs / "a").exists())
        self.assertEqual(desfazer.historico(), [])

    def test_mover_para_outro_disco_que_falha(self):
        (self.mesa / "a.txt").write_text("a")

        def meio_caminho(_de, para):
            Path(para).write_text("metade")
            raise OSError(errno.ENOSPC, "cheio")
        with mock.patch.object(arquivos.os, "rename", side_effect=OSError(errno.EXDEV, "outro disco")), \
                mock.patch.object(arquivos.shutil, "move", meio_caminho):
            self.recusa("move", "disco está cheio", name="a.txt", destination="documents")
        self.assertTrue((self.mesa / "a.txt").exists())
        self.assertFalse((self.docs / "a.txt").exists())

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_atalho_vale_por_ele_mesmo(self):
        (self.docs / "real.txt").write_text("real")
        for nome, destino in (("bom", self.docs / "real.txt"), ("quebrado", self.casa / "nada"), ("fora", self.fora)):
            atalho = self.mesa / nome
            atalho.symlink_to(destino)
            self.certo("move", name=nome, destination="music")
            self.assertTrue((self.casa / "Music" / nome).is_symlink())
            self.assertTrue(self.voltar()["ok"])
            self.assertTrue(atalho.is_symlink())
            self.certo("rename", name=nome, new_name="n" + nome)
            self.assertTrue(self.voltar()["ok"])
            self.assertTrue(atalho.is_symlink())
            self.certo("delete", name=nome)
            self.assertTrue((self.lixeira / nome).is_symlink())
        self.assertEqual((self.docs / "real.txt").read_text(), "real")
        self.assertTrue(self.fora.is_dir())

    def test_renomear(self):
        (self.mesa / "a.txt").write_text("a")
        (self.mesa / "b.txt").write_text("b")
        self.recusa("rename", "Diga o nome novo", name="a.txt")
        self.recusa("rename", "Já existe", name="a.txt", new_name="b.txt")
        for novo in ("../../x", "/tmp/x", "sub/x", "sub\\x", "..", ".", "a\0b", str(self.fora / "x")):
            self.recusa("rename", "só o nome", name="a.txt", new_name=novo)
        self.certo("rename", name="a.txt", new_name="c.txt")
        self.assertEqual(sorted(p.name for p in self.mesa.iterdir()), ["b.txt", "c.txt"])
        self.assertTrue(self.voltar()["ok"])
        self.assertTrue((self.mesa / "a.txt").exists())

    def test_renomear_so_as_maiusculas(self):
        (self.mesa / "foto.JPG").write_text("a")
        self.certo("rename", name="foto.JPG", new_name="foto.jpg")
        self.assertEqual(os.listdir(self.mesa), ["foto.jpg"])
        self.assertTrue(self.voltar()["ok"])
        self.assertEqual(os.listdir(self.mesa), ["foto.JPG"])

    def test_no_windows_so_as_maiusculas_tambem_e_outro_nome(self):
        um, outro = PureWindowsPath("C:/x/foto.JPG"), PureWindowsPath("C:/x/foto.jpg")
        self.assertEqual(um, outro)                      # é assim que o Windows compara, e por isso o == não serve
        self.assertFalse(arquivos._igualzinho(um, outro))
        self.assertTrue(arquivos._igualzinho(um, PureWindowsPath("C:/x/foto.JPG")))
        self.assertTrue(arquivos._igualzinho(um, PureWindowsPath("c:/X/foto.JPG")))      # a pasta é a mesma

    def test_nome_que_o_modelo_disse_com_outras_maiusculas(self):
        (self.mesa / "Foto.JPG").write_text("a")
        if not (self.mesa / "foto.jpg").exists():
            self.skipTest("este disco diferencia maiúsculas")
        self.certo("rename", name="foto.jpg", new_name="foto.jpg")
        self.assertEqual(os.listdir(self.mesa), ["foto.jpg"])
        self.voltar()
        self.assertEqual(os.listdir(self.mesa), ["Foto.JPG"])

    def test_copia_demorada_segue_sozinha_e_avisa(self):
        (self.mesa / "a.txt").write_text("a")
        solta, avisos = threading.Event(), []
        copiar = arquivos.shutil.copy2
        self.trocar(arquivos.shutil, "copy2", lambda *a: solta.wait(5) and copiar(*a))
        self.trocar(lembretes, "anunciar", lambda *a: avisos.append(a))
        original = arquivos.com_prazo
        self.trocar(arquivos, "com_prazo", lambda *a, **k: original(*a, **{**k, "espera": 0.05}))
        player = types.SimpleNamespace(write_log=lambda _l: None, request_say=lambda _t: None)
        resposta = json.loads(arquivos.ferramenta({"action": "copy", "name": "a.txt", "destination": "documents"}, player))
        self.assertEqual(resposta["situacao"], "em_andamento")
        solta.set()
        fim = time.monotonic() + 5
        while not avisos and time.monotonic() < fim:
            time.sleep(0.01)
        self.assertIn("Copiei a.txt", avisos[0][1])
        self.assertTrue((self.docs / "a.txt").exists())


class Apagar(Base):
    def test_vai_para_a_lixeira(self):
        (self.mesa / "a.txt").write_text("a")
        (self.mesa / "X").mkdir()
        self.certo("delete", name="a.txt")
        self.certo("delete", name="X")
        self.assertEqual(sorted(os.listdir(self.lixeira)), ["X", "a.txt"])
        self.recusa("delete", "Não encontrei", name="a.txt")
        self.recusa("delete", "o que devo apagar")

    def test_sem_lixeira_nada_some(self):
        (self.mesa / "a.txt").write_text("a")
        with mock.patch.dict(sys.modules, {"send2trash": None}):
            self.recusa("delete", "send2trash", name="a.txt")
        for falha in (OSError("cheia"), None):      # erro, ou a Lixeira que diz que foi e não levou
            modulo = types.SimpleNamespace(send2trash=mock.Mock(side_effect=falha))
            with mock.patch.dict(sys.modules, {"send2trash": modulo}):
                self.recusa("delete", "deixei onde está", name="a.txt")
        self.assertTrue((self.mesa / "a.txt").exists())
        self.assertEqual(desfazer.historico(), [])

    def test_no_mac_e_no_linux_a_volta_e_pela_lixeira(self):
        self.trocar(plataforma, "WINDOWS", False)
        for mac, comando in ((True, "Colocar de Volta"), (False, "Restaurar")):
            self.trocar(plataforma, "MAC", mac)
            (self.mesa / "a.txt").write_text("a")
            self.certo("delete", name="a.txt")
            resposta = self.voltar()
            self.assertFalse(resposta["ok"])
            self.assertIn("está na Lixeira", resposta["detalhe"])
            self.assertIn(comando, resposta["detalhe"])

    def lixeira_do_windows(self, itens, devolve=True):
        """O Explorer de mentira: cada item é (nome mostrado, pasta de origem, arquivo guardado, quando)."""
        com = types.SimpleNamespace(CoInitialize=mock.Mock(), CoUninitialize=mock.Mock())
        feitos = []

        def item(nome, pasta, guardado, quando):
            return types.SimpleNamespace(
                Name=nome, Path=guardado, pasta=pasta, ExtendedProperty=lambda _p: quando,
                InvokeVerb=lambda verbo: feitos.append((quando, verbo)) or devolve and (self.mesa / "a.txt").touch())
        pasta = types.SimpleNamespace(Items=lambda: [item(*i) for i in itens],
                                      GetDetailsOf=lambda i, coluna: str(i.pasta) if coluna == 1 else "")
        explorer = types.SimpleNamespace(Namespace=lambda numero: pasta if numero == 10 else None)
        self.por_modulo("pythoncom", com)
        self.por_modulo("win32com", types.ModuleType("win32com"))
        self.por_modulo("win32com.client", types.SimpleNamespace(Dispatch=lambda _n: explorer))
        self.trocar(plataforma, "WINDOWS", True)
        self.trocar(arquivos.time, "sleep", lambda _s: None)
        return com, feitos

    def test_volta_no_windows(self):
        mesa = self.mesa.resolve()
        com, feitos = self.lixeira_do_windows([
            ("a.txt", mesa, "C:/$R/1.txt", 1), ("a", mesa, "C:/$R/2.txt", 3), ("a", mesa, "C:/$R/3.pdf", 9),
            ("a.txt", self.docs, "C:/$R/4.txt", 8)])
        (self.mesa / "a.txt").write_text("a")
        self.certo("delete", name="a.txt")
        self.assertTrue(self.voltar()["ok"])
        self.assertEqual(feitos, [(3, "UNDELETE")])      # o mais novo entre os que são mesmo ele
        com.CoInitialize.assert_called_once()
        com.CoUninitialize.assert_called_once()

    def test_windows_que_nao_devolve(self):
        com, _ = self.lixeira_do_windows([("a.txt", self.mesa.resolve(), "C:/$R/1.txt", 1)], devolve=False)
        (self.mesa / "a.txt").write_text("a")
        self.certo("delete", name="a.txt")
        self.assertIn("continua na Lixeira", self.voltar()["detalhe"])
        com.CoUninitialize.assert_called_once()
        (self.mesa / "a.txt").write_text("b")
        self.certo("delete", name="a.txt")
        (self.mesa / "a.txt").write_text("outro")
        self.assertIn("Já há outro item", self.voltar()["detalhe"])


class Mesa(Base):
    def conteudo(self):
        return sorted(str(p.relative_to(self.mesa)) for p in self.mesa.rglob("*") if p.is_file() or p.is_symlink())

    def test_arruma_e_desfaz(self):
        for nome in ("foto.HEIC", "conta.pdf", "site.webloc", "baixando.crdownload", "repetido.png", ".oculto"):
            (self.mesa / nome).write_text(nome)
        (self.mesa / "Projeto").mkdir()
        (self.mesa / "Imagens").mkdir()
        (self.mesa / "Imagens" / "repetido.png").write_text("antigo")
        antes = self.conteudo()
        resposta = self.certo("organize_desktop", path="documents", name="nada")
        self.assertEqual((resposta["movidos"], resposta["pulados"]), (2, 1))
        self.assertEqual(resposta["itens"], [{"nome": "conta.pdf", "pasta": "Documentos"},
                                             {"nome": "foto.HEIC", "pasta": "Imagens"}])
        self.assertEqual((self.mesa / "Imagens/repetido.png").read_text(), "antigo")
        self.assertEqual((self.mesa / "repetido.png").read_text(), "repetido.png")
        self.assertEqual(len(desfazer.historico()), 1)
        self.assertTrue(self.voltar()["ok"])
        self.assertEqual(self.conteudo(), antes)
        self.assertFalse((self.mesa / "Documentos").exists())
        self.assertTrue((self.mesa / "Imagens").exists())
        self.assertTrue((self.mesa / "Projeto").exists())

    def test_nada_a_mover(self):
        resposta = self.certo("organize_desktop")
        self.assertEqual((resposta["movidos"], resposta["pulados"], resposta["itens"]), (0, 0, []))
        self.assertIn("já está arrumada", resposta["detalhe"])
        self.assertEqual(desfazer.historico(), [])

    def test_arquivo_com_nome_de_pasta_de_tipo(self):
        for ocupado in ("Outros", "others"):
            (self.mesa / ocupado).write_text(ocupado)
        for nome in ("a.png", "b.pdf"):
            (self.mesa / nome).touch()
        resposta = self.certo("organize_desktop")
        self.assertEqual((resposta["movidos"], resposta["pulados"]), (2, 2))
        self.assertEqual((self.mesa / "Outros").read_text(), "Outros")

    def test_reaproveita_as_pastas_em_ingles(self):
        (self.mesa / "Images").mkdir()
        for nome in ("a.png", "b.xyz", "c.dmg", "d.py", "e.csv"):
            (self.mesa / nome).touch()
        self.certo("organize_desktop")
        self.assertEqual(sorted(p.name for p in self.mesa.iterdir()),
                         ["Código", "Documentos", "Images", "Instaladores", "Outros"])

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_atalhos_ficam(self):
        (self.mesa / "link.png").symlink_to(self.docs)
        self.trocar(plataforma, "MAC", True)
        (self.mesa / "apelido.pdf").write_bytes(b"book\0\0\0\0mark\0\0\0\0resto")
        (self.mesa / "Imagens").symlink_to(self.fora)      # uma pasta de tipo que levaria para fora
        (self.mesa / "a.png").touch()
        resposta = self.certo("organize_desktop")
        self.assertEqual((resposta["movidos"], resposta["pulados"]), (1, 0))
        self.assertTrue((self.mesa / "Images" / "a.png").exists())
        self.assertEqual(os.listdir(self.fora), [])

    def test_por_data(self):
        for nome, quando in (("a.txt", (2026, 3, 10)), ("b.txt", (2026, 4, 1)), ("c.txt", (2026, 3, 30))):
            (self.mesa / nome).touch()
            instante = time.mktime((*quando, 12, 0, 0, 0, 0, -1))
            os.utime(self.mesa / nome, (instante, instante))
        resposta = arquivos.organizar_mesa("data")
        self.assertEqual((resposta["ok"], resposta["movidos"]), (True, 3))
        self.assertEqual(self.conteudo(), ["2026-03/a.txt", "2026-03/c.txt", "2026-04/b.txt"])
        self.voltar()
        self.assertEqual(self.conteudo(), ["a.txt", "b.txt", "c.txt"])
        self.assertEqual(len(list(self.mesa.iterdir())), 3)

    def test_modo_desconhecido(self):
        (self.mesa / "a.png").touch()
        resposta = arquivos.organizar_mesa("cor")
        self.assertIn('modo "cor"', resposta["detalhe"])
        self.assertTrue((self.mesa / "Imagens/a.png").exists())

    def test_falha_no_meio_conta_o_que_foi(self):
        for nome in ("a.png", "b.pdf", "c.zip"):
            (self.mesa / nome).touch()
        mudar = os.rename

        def teimoso(de, para):
            if Path(de).name == "b.pdf":
                raise PermissionError(errno.EACCES, "preso")
            mudar(de, para)
        with mock.patch.object(arquivos.os, "rename", teimoso):
            resposta = self.certo("organize_desktop")
        self.assertEqual((resposta["movidos"], resposta["pulados"]), (2, 1))
        self.assertTrue(self.voltar()["ok"])
        self.assertEqual(self.conteudo(), ["a.png", "b.pdf", "c.zip"])

    def test_volta_parcial_e_volta_nenhuma(self):
        for nome in ("a.png", "b.png"):
            (self.mesa / nome).write_text(nome)
        self.certo("organize_desktop")
        (self.mesa / "a.png").write_text("outra")
        resposta = self.voltar()
        self.assertTrue(resposta["ok"])
        self.assertIn("1 arquivo voltou para a mesa e 1 não pôde", resposta["detalhe"])
        self.assertEqual((self.mesa / "a.png").read_text(), "outra")
        self.assertTrue((self.mesa / "Imagens/a.png").exists())
        (self.mesa / "a.png").unlink()
        self.certo("organize_desktop")
        for guardado in (self.mesa / "Imagens").iterdir():
            guardado.unlink()
        self.assertFalse(self.voltar()["ok"])

    def test_mesa_que_nao_existe_ou_fica_fora(self):
        self.trocar(plataforma, "pasta_mesa", lambda: self.casa / "Sumida")
        self.assertFalse(arquivos.organizar_mesa()["ok"])
        self.trocar(plataforma, "pasta_mesa", lambda: self.fora)
        self.assertIn(travas.FORA_DA_AREA, arquivos.organizar_mesa()["detalhe"])


if __name__ == "__main__":
    unittest.main()
