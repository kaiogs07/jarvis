"""O botão Atualizar: acha, baixa, confere, troca e, se a versão nova não abre, volta para a anterior."""

import base64
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from jarvis import atualizacao as at
from jarvis import configuracao

SEGREDO = Ed25519PrivateKey.generate()


def _texto(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).decode().rstrip("=")


PUBLICA = _texto(SEGREDO.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def pacote(versao="1.0.7", base="base-a", edicao="gratis", arquivos=None, segredo=SEGREDO, **troca) -> bytes:
    junto = io.BytesIO()
    with zipfile.ZipFile(junto, "w") as z:
        for nome, texto in {"instalado": f"{versao}\n{base}\n", "jarvis/__init__.py": "", **(arquivos or {})}.items():
            item = zipfile.ZipInfo(nome)
            item.external_attr = (0o100755 if nome.endswith("programinha") else 0o100644) << 16
            z.writestr(item, texto)
    dentro = junto.getvalue()
    ficha = {"versao": versao, "base": base, "edicao": edicao, "tamanho": len(dentro), "sha256": hashlib.sha256(dentro).hexdigest(),
             "instaladores": {s: {"tamanho": 10, "sha256": hashlib.sha256(b"instalador").hexdigest()} for s in ("mac", "windows")}, **troca}
    dados = json.dumps(ficha).encode()
    return b"JARVISATU1\n" + f"{_texto(dados)}.{_texto(segredo.sign(at._CONTEXTO + dados))}\n".encode() + dentro


class Loja(BaseHTTPRequestHandler):
    """A página de versões, com pedaços; pode cair no meio ou mandar tudo sem respeitar o pedaço."""
    arquivos: dict = {}
    pedidos: list = []
    cair_em = 0
    sem_pedaco = False

    def do_GET(self):
        faixa = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers["Range"])
        self.pedidos.append((self.path, faixa[0]))
        corpo = self.arquivos.get(self.path)
        if corpo is None:
            self.send_error(404)
            return
        de, ate = (0, len(corpo)) if Loja.sem_pedaco else (int(faixa[1]), int(faixa[2]) + 1)
        corpo = corpo[de:ate]
        self.send_response(200 if Loja.sem_pedaco else 206)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        if Loja.cair_em and len(corpo) > Loja.cair_em and "latest" not in self.path:
            corpo, Loja.cair_em = corpo[:Loja.cair_em], 0
        self.wfile.write(corpo)

    def log_message(self, *_):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa = Path(pasta.name).resolve()
        self.app = self.casa / "programa" / "app"
        self.app.mkdir(parents=True)
        (self.app / "instalado").write_text("1.0.6\nbase-a\n")
        self.dados = self.casa / "dados"
        Loja.arquivos, Loja.pedidos, Loja.cair_em, Loja.sem_pedaco = {}, [], 0, False
        servidor = ThreadingHTTPServer(("127.0.0.1", 0), Loja)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        for nome, valor in {"CHAVE_PUBLICA": PUBLICA, "INSTALADO": True, "NOSSO": self.app, "PROGRAMA": self.app,
                            "VERSOES": self.dados / "versoes", "BAIXADOS": self.dados / "baixados",
                            "_ATUAL": self.dados / "versoes" / "atual.json", "_edicao": lambda: "gratis"}.items():
            self.por(at, nome, valor)
        self.por(os, "environ", {**os.environ, "JARVIS_LANCAMENTOS": f"http://127.0.0.1:{servidor.server_port}"})
        at._estado.update(estado="", detalhe="", andamento=0, nova="", tamanho=0)
        from jarvis import aplicativo
        self.reiniciar, self.fechar = self.por(aplicativo, "reiniciar"), self.por(aplicativo, "fechar")
        self.por(at.time, "sleep")

    def por(self, onde, nome, *valor):
        troca = mock.patch.object(onde, nome, *valor)
        self.addCleanup(troca.stop)
        return troca.start()

    def publicar(self, corpo: bytes, versao="1.0.7"):
        Loja.arquivos |= {f"/latest/download/{at.PACOTE}": corpo, f"/download/v{versao}/{at.PACOTE}": corpo}

    def atual(self) -> dict:
        return json.loads((self.dados / "versoes" / "atual.json").read_text())


class Ficha(Base):
    def test_so_vale_assinada_e_da_mesma_edicao(self):
        self.assertEqual(at.ler_ficha(pacote(), "gratis").versao, "1.0.7")
        outro = pacote(segredo=Ed25519PrivateKey.generate())
        mexido = bytearray(pacote())
        mexido[20] ^= 1
        for ruim in (outro, bytes(mexido), b"", b"<html>\n\n", b"JARVISATU1\nabc\n", pacote(edicao="completa"), pacote(versao="../x")):
            with self.subTest(ruim[:30]), self.assertRaises(ValueError):
                at.ler_ficha(ruim, "gratis")

    def test_versoes_sao_numeros(self):
        self.assertGreater(at.numero("1.0.10"), at.numero("1.0.9"))
        for ruim in ("1", "1.0.", "1.0.a", "../1.0"):
            with self.subTest(ruim), self.assertRaises(ValueError):
                at.numero(ruim)

    def test_a_chave_publica_do_aplicativo_e_so_das_atualizacoes(self):
        from jarvis.licenca import CHAVE_PUBLICA
        texto = Path(at.__file__).read_text(encoding="utf-8")
        nossa = re.search(r'^CHAVE_PUBLICA = "([\w-]{43})"', texto, re.M)[1]
        self.assertNotEqual(nossa, CHAVE_PUBLICA)


class Procurar(Base):
    def test_so_le_o_comeco_e_so_oferece_a_mais_nova(self):
        self.publicar(pacote())
        self.assertEqual(at.olhar()["estado"], "tem_nova")
        self.assertEqual(Loja.pedidos, [(f"/latest/download/{at.PACOTE}", "bytes=0-16383")])
        for igual_ou_velha in ("1.0.6", "1.0.5"):
            self.publicar(pacote(igual_ou_velha))
            self.assertEqual(at.olhar()["estado"], "em_dia")

    def test_sem_nenhuma_publicada_ou_sem_internet(self):
        self.assertEqual(at.olhar()["estado"], "em_dia")
        with mock.patch.dict(os.environ, {"JARVIS_LANCAMENTOS": "http://127.0.0.1:9"}):
            dito = at.olhar()
        self.assertEqual(dito["estado"], "falhou")
        self.assertIn("internet", dito["detalhe"])

    def test_arquivo_falso_nao_passa(self):
        self.publicar(pacote(segredo=Ed25519PrivateKey.generate()))
        self.assertIn("conferência", at.olhar()["detalhe"])

    def test_completa_sem_chave_diz_o_que_falta(self):
        with mock.patch.object(at, "_edicao", return_value="completa"), mock.patch.object(at, "_chave", return_value=""):
            self.assertIn("Ativação", at.olhar()["detalhe"])

    def test_completa_pede_ao_site_com_a_chave(self):
        with mock.patch.object(at, "_edicao", return_value="completa"), mock.patch.object(at, "_chave", return_value="K"), \
                mock.patch.object(at, "abrir", side_effect=OSError) as abrir:
            at.olhar()
            with self.assertRaises(OSError):
                at._abrir("mac", "1.0.7", 0, 9)
        self.assertEqual([c.args[:2] for c in abrir.call_args_list], [("atualizacao", "K"), ("instalador/mac", "K")])

    def test_pelo_codigo_nao_procura(self):
        self.por(at, "INSTALADO", False)
        self.assertEqual((at.olhar()["estado"], at.atualizar()["estado"], Loja.pedidos), ("codigo", "codigo", []))


class Atualizar(Base):
    def test_troca_so_o_codigo_e_reinicia(self):
        self.publicar(pacote(arquivos={"jarvis/novo.py": "x = 1", "jarvis/programinha": "oi"}))
        at._atualizar()
        nova = self.dados / "versoes" / "1.0.7"
        self.assertEqual((nova / "jarvis" / "novo.py").read_text(), "x = 1")
        self.assertEqual((nova / "programa").read_text(), str(self.app))
        if os.name == "posix":
            self.assertTrue(os.access(nova / "jarvis" / "programinha", os.X_OK))
        self.assertEqual(self.atual(), {"versao": "1.0.7", "tentativas": 0})
        self.assertEqual(list((self.dados / "baixados").iterdir()), [])
        self.assertEqual([p.name for p in self.app.iterdir()], ["instalado"], "o programa instalado não é tocado")
        self.reiniciar.assert_called_once_with()

    def test_queda_no_meio_continua_de_onde_parou(self):
        corpo = pacote(arquivos={"jarvis/grande.bin": "0123456789" * 9000})
        self.publicar(corpo)
        Loja.cair_em = 5000
        at._atualizar()
        self.assertEqual(at.situacao()["estado"], "falhou")
        self.reiniciar.assert_not_called()
        at._atualizar()
        self.reiniciar.assert_called_once_with()
        comeco = at.ler_ficha(corpo, "gratis").comeco
        self.assertTrue(Loja.pedidos[-1][1].startswith(f"bytes={comeco + 5000}-"), Loja.pedidos)

    def test_servidor_que_ignora_o_pedaco(self):
        self.publicar(pacote())
        Loja.sem_pedaco = True
        at._atualizar()
        self.reiniciar.assert_called_once_with()

    def test_com_defeito_e_descartado(self):
        certo = pacote()
        self.publicar(certo[:-5] + b"xxxxx")
        at._atualizar()
        self.assertIn("defeito", at.situacao()["detalhe"])
        self.assertFalse((self.dados / "versoes").exists())
        self.assertEqual(list((self.dados / "baixados").iterdir()), [])
        self.reiniciar.assert_not_called()

    def test_pacote_assinado_mas_errado_nao_entra(self):
        for arquivos in ({"../fora.py": "x"}, {"instalado": "9.9.9\noutra\n"}):
            with self.subTest(arquivos):
                self.publicar(pacote(arquivos=arquivos))
                at._atualizar()
                self.assertEqual(at.situacao()["estado"], "falhou")
                self.assertFalse((self.dados / "versoes" / "1.0.7").exists())
                self.assertFalse((self.dados / "fora.py").exists())
        self.reiniciar.assert_not_called()

    def test_sem_espaco(self):
        self.publicar(pacote())
        with mock.patch.object(at.shutil, "disk_usage", return_value=mock.Mock(free=10)):
            at._atualizar()
        self.assertIn("espaço", at.situacao()["detalhe"])

    def test_base_nova_baixa_o_instalador(self):
        self.publicar(pacote(base="base-b"))
        for sistema, nome in (("mac", "Jarvis-1.0.7.dmg"), ("windows", "Jarvis-1.0.7-Instalar.exe")):
            with self.subTest(sistema), mock.patch.object(at, "_sistema", return_value=sistema), mock.patch.object(at, "_abrir_instalador") as abrir:
                Loja.arquivos[f"/download/v1.0.7/{nome}"] = b"instalador"
                self.fechar.reset_mock()
                at._atualizar()
                self.assertEqual(abrir.call_args.args[0].read_bytes(), b"instalador")
                self.fechar.assert_called_once_with()
        self.reiniciar.assert_not_called()

    def test_a_que_nao_abriu_aqui_vai_pelo_instalador(self):
        (self.dados / "versoes").mkdir(parents=True)
        at._ATUAL.write_text('{"versao": "1.0.7", "tentativas": 3}')
        self.publicar(pacote())
        self.assertIn("voltei para a anterior", at.olhar()["detalhe"])
        self.assertTrue(at._pede_instalador(at.procurar()))

    def test_o_nome_do_instalador_e_o_que_o_montar_da(self):
        self.assertEqual((at._instalador("1.0.7", "windows"), at._instalador("1.0.7", "mac")), ("Jarvis-1.0.7-Instalar.exe", "Jarvis-1.0.7.dmg"))


class DepoisDeAbrir(Base):
    def test_confirma_e_arruma(self):
        versoes = self.dados / "versoes"
        for nome in ("1.0.7", "1.0.8", ".1.0.9"):
            (versoes / nome).mkdir(parents=True)
        at._ATUAL.write_text('{"versao": "1.0.8", "tentativas": 1}')
        self.por(at, "NOSSO", versoes / "1.0.8")
        at.abriu_bem()
        self.assertEqual(self.atual()["tentativas"], 0)
        at.arrumar()
        self.assertEqual(sorted(p.name for p in versoes.iterdir()), ["1.0.8", "atual.json"])

    def test_instalador_por_cima_aposenta_a_baixada(self):
        (self.dados / "versoes" / "1.0.5").mkdir(parents=True)
        at._ATUAL.write_text('{"versao": "1.0.5", "tentativas": 0}')
        at.arrumar()
        self.assertEqual(list((self.dados / "versoes").iterdir()), [])


@unittest.skipUnless(os.name == "posix", "abre o iniciar.py com HOME trocado")
class Iniciar(Base):
    def setUp(self):
        super().setUp()
        raiz = Path(__file__).resolve().parents[1]
        (self.app / "iniciar.py").write_bytes((raiz / "iniciar.py").read_bytes())
        self.escrever(self.app, "base")
        ambiente = {"HOME": str(self.casa), "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1"}
        with mock.patch.object(Path, "home", return_value=self.casa), mock.patch.dict(os.environ, ambiente, clear=True):
            ficha = importlib.util.spec_from_file_location("c", self.app / "jarvis" / "configuracao.py")
            modulo = importlib.util.module_from_spec(ficha)
            ficha.loader.exec_module(modulo)
        self.versoes, self.ambiente = modulo.DADOS / "versoes", ambiente

    def escrever(self, pasta: Path, nome: str, corpo=""):
        (pasta / "jarvis").mkdir(parents=True, exist_ok=True)
        (pasta / "jarvis" / "__init__.py").touch()
        (pasta / "jarvis" / "configuracao.py").write_bytes(Path(configuracao.__file__).read_bytes())
        (pasta / "jarvis" / "aplicacao.py").write_text(
            f"from jarvis.configuracao import NOSSO, PROGRAMA, BIBLIOTECA\n{corpo}\ndef rodar():\n    print({nome!r}, PROGRAMA, BIBLIOTECA)\n")

    def baixada(self, versao="1.0.7", base="base-a", corpo="", vezes=0):
        self.escrever(self.versoes / versao, versao, corpo)
        (self.versoes / versao / "instalado").write_text(f"{versao}\n{base}\n")
        (self.versoes / "atual.json").write_text(json.dumps({"versao": versao, "tentativas": vezes}))

    def abrir(self) -> list[str]:
        feito = subprocess.run([sys.executable, str(self.app / "iniciar.py")], env=self.ambiente, capture_output=True, text=True, timeout=60)
        self.erro = feito.stderr
        return feito.stdout.split()

    def test_escolhe_a_baixada_com_a_biblioteca_do_programa(self):
        self.assertEqual(self.abrir()[0], "base")
        self.baixada()
        self.assertEqual(self.abrir(), ["1.0.7", str(self.app), str(self.app.parent / "biblioteca")])
        self.assertEqual(json.loads((self.versoes / "atual.json").read_text())["tentativas"], 1)

    def test_fica_na_instalada_quando_deve(self):
        for caso in ({"base": "base-b"}, {"versao": "1.0.6"}, {"versao": "1.0.5"}, {"vezes": 3}):
            with self.subTest(caso):
                self.baixada(**caso)
                self.assertEqual(self.abrir()[0], "base")
        (self.versoes / "atual.json").write_text("{ruim")
        self.assertEqual(self.abrir()[0], "base")
        (self.versoes / "atual.json").write_text('{"versao": "8.0.0"}')
        self.assertEqual(self.abrir()[0], "base")

    def test_a_que_quebra_ao_abrir_volta_sozinha(self):
        self.baixada(corpo="raise RuntimeError('quebrada')")
        self.assertEqual(self.abrir()[0], "base")
        self.assertIn("quebrada", self.erro)
        self.assertEqual(json.loads((self.versoes / "atual.json").read_text())["tentativas"], 3)

    def test_jarvis_mudado_de_lugar(self):
        self.baixada()
        (self.versoes / "1.0.7" / "programa").write_text("/lugar/antigo")
        self.assertEqual(self.abrir()[1], str(self.app))


if __name__ == "__main__":
    unittest.main()
