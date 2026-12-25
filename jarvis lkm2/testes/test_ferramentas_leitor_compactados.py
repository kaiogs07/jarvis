"""Compactados no leitor de arquivos: o que abre, onde abre e, principalmente, o que não pode abrir."""

from __future__ import annotations

import bz2
import errno
import gzip
import io
import os
import shutil
import sys
import tarfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis.ferramentas import arquivos_travas as travas, leitor_compactados  # noqa: E402
from jarvis.nucleo import desfazer  # noqa: E402
from testes.leitor_de_mentira import Leitor  # noqa: E402
from testes.test_ferramentas_arquivos import SO_ATALHO  # noqa: E402

_ATALHO = 0o120777 << 16


class Compactados(Leitor):
    def zip(self, nome, itens, onde=None):
        memoria = io.BytesIO()
        with zipfile.ZipFile(memoria, "w") as pacote:
            for item, conteudo in itens.items():
                pacote.writestr(item, conteudo)
        alvo = self.novo(nome, memoria.getvalue())
        return Path(shutil.move(alvo, onde / nome)) if onde else alvo

    def tar(self, nome, *itens, modo="w"):
        """Cada item é (nome, conteúdo) ou um TarInfo já pronto."""
        memoria = io.BytesIO()
        with tarfile.open(fileobj=memoria, mode=modo) as pacote:
            for item in itens:
                if isinstance(item, tarfile.TarInfo):
                    pacote.addfile(item)
                    continue
                dentro = tarfile.TarInfo(item[0])
                dentro.size = len(item[1])
                pacote.addfile(dentro, io.BytesIO(item[1]))
        return self.novo(nome, memoria.getvalue())

    def especial(self, nome, tipo, alvo=""):
        item = tarfile.TarInfo(nome)
        item.type, item.linkname = tipo, alvo
        return item

    # ------------------------------------------------------------ uso comum

    def test_listar(self):
        alvo = self.zip("a.zip", {f"f{i:02}.txt": "x" for i in range(40)})
        resposta = self.deu(alvo)
        self.assertEqual((resposta["total"], len(resposta["itens"])), (40, 30))
        self.assertEqual(resposta["itens"][0], {"nome": "f00.txt"})
        self.assertIn("30 primeiros", resposta["detalhe"])
        self.assertIn("vazio", self.deu(self.zip("b.zip", {}), "list")["detalhe"])
        self.negou(alvo, "delete", "listar o que há dentro ou abrir")
        self.assertEqual(self.pedidos, [])

    def test_abrir_ao_lado_sem_sobrescrever(self):
        alvo = self.zip("fotos.zip", {"dia/a.txt": "um", "b.txt": "dois"})
        resposta = self.deu(alvo, "extract")
        self.assertEqual(resposta["arquivo"], str(self.docs / "fotos"))
        self.assertIn("fotos", resposta["detalhe"])
        self.assertEqual((self.docs / "fotos" / "dia" / "a.txt").read_text(), "um")
        (self.docs / "fotos" / "b.txt").write_text("mexido")
        self.assertEqual(self.deu(alvo, "extract")["arquivo"], str(self.docs / "fotos_2"))
        self.assertEqual((self.docs / "fotos" / "b.txt").read_text(), "mexido")
        self.assertTrue(self.voltar()["ok"])
        self.assertFalse((self.docs / "fotos_2").exists())
        self.assertTrue((self.docs / "fotos").exists())

    def test_todos_os_tar(self):
        for nome, modo in (("a.tar", "w"), ("b.tar.gz", "w:gz"), ("c.tgz", "w:gz"), ("d.tar.bz2", "w:bz2"),
                           ("e.tbz2", "w:bz2"), ("f.tar.xz", "w:xz"), ("G.TXZ", "w:xz")):
            alvo = self.tar(nome, ("x.txt", b"oi"), modo=modo)
            self.assertEqual(self.deu(alvo, "list")["total"], 1, nome)
            self.assertEqual(self.deu(alvo, "extract")["arquivo"], str(self.docs / nome[0]), nome)
            self.assertEqual((self.docs / nome[0] / "x.txt").read_bytes(), b"oi")

    def test_um_arquivo_so(self):
        for nome, dados in (("nota.txt.gz", gzip.compress(b"oi")), ("dados.csv.bz2", bz2.compress(b"oi"))):
            alvo = self.novo(nome, dados)
            self.assertEqual(self.deu(alvo)["itens"], [{"nome": nome.rsplit(".", 1)[0]}])
            resposta = self.deu(alvo, "extract")
            self.assertEqual(resposta["arquivo"], str(self.docs / nome.rsplit(".", 1)[0]))
            self.assertEqual(Path(resposta["arquivo"]).read_bytes(), b"oi")
        self.assertEqual(Path(self.deu(self.docs / "nota.txt.gz", "extract")["arquivo"]).name, "nota_2.txt")
        nova = self.deu(self.docs / "nota.txt.gz", "extract", destination="documents/novas")["arquivo"]
        self.assertEqual(nova, str(self.docs.resolve() / "novas" / "nota.txt"))

    def test_nomes_com_acento(self):
        alvo = self.zip("a.zip", {"Xestao.txt": "x", "Yestao.txt": "y"})
        dados = alvo.read_bytes()      # o Mac grava UTF-8 sem avisar, e o Windows daqui usa cp850
        alvo.write_bytes(dados.replace(b"Xestao", "gestã".encode()).replace(b"Yestao", "vocêão"[:6].encode("cp850")))
        self.assertEqual([item["nome"] for item in self.deu(alvo)["itens"]], ["gestã.txt", "vocêão.txt"])

    def test_destino_pedido(self):
        alvo = self.zip("a.zip", {"x.txt": "x"})
        self.assertEqual(self.deu(alvo, "extract", destination="documents/nova")["arquivo"],
                         str(self.docs.resolve() / "nova"))
        self.assertEqual(self.deu(alvo, "extract", destination="documents/nova")["arquivo"],
                         str(self.docs.resolve() / "nova_2"))
        (self.docs / "vazia").mkdir()
        self.assertEqual(self.deu(alvo, "extract", destination="documents/vazia")["arquivo"],
                         str(self.docs.resolve() / "vazia"))
        self.assertTrue(self.deu(alvo, "extract", destination="downloads")["arquivo"].endswith("Downloads/a"))
        self.assertTrue(self.deu(alvo, "extract", destination="~")["arquivo"].endswith(f"{self.casa.name}/a"))

    def test_outro_disco(self):
        alvo = self.zip("a.zip", {"x.txt": "x"}, onde=self.fora)
        self.assertEqual(self.deu(alvo, "extract")["arquivo"], str(self.fora / "a"))
        self.assertTrue(self.deu(alvo, "extract", destination=str(self.fora / "outra"))["ok"])
        (self.fora.parent / "vizinha").mkdir()
        self.negou(alvo, "extract", "Só abro compactados", destination=str(self.fora.parent / "vizinha"))
        self.assertEqual(os.listdir(self.fora.parent / "vizinha"), [])

    # ------------------------------------------------------------ travas

    def test_nomes_que_saem_da_pasta(self):
        for nome in ("../fora.txt", "a/../../fora.txt", "/tmp/fora.txt", "..\\fora.txt", "C:\\fora.txt", "C:fora.txt"):
            with self.subTest(nome):
                self.negou(self.zip("mau.zip", {"bom.txt": "x", nome: "x"}), "extract", "Por segurança")
                self.negou(self.tar("mau.tar", ("bom.txt", b"x"), (nome, b"x")), "extract", "Por segurança")
                (self.docs / "mau.zip").unlink()
                (self.docs / "mau.tar").unlink()
        self.assertEqual(desfazer.historico(), [])

    def test_atalhos_e_dispositivos(self):
        for item in (self.especial("a", tarfile.SYMTYPE, "../../.ssh"), self.especial("a", tarfile.SYMTYPE, "/etc/hosts"),
                     self.especial("a", tarfile.LNKTYPE, "../fora"), self.especial("a", tarfile.LNKTYPE, "/etc/hosts"),
                     self.especial("a", tarfile.FIFOTYPE), self.especial("a", tarfile.CHRTYPE)):
            with self.subTest(tipo=item.type, alvo=item.linkname):
                self.negou(self.tar("mau.tar", ("bom.txt", b"x"), item), "extract", "Por segurança")
        atalho = zipfile.ZipInfo("dir/a")
        atalho.create_system, atalho.external_attr = 3, _ATALHO
        for alvo in ("../../fora", "/etc/hosts", "x" * 5000):
            self.negou(self.zip("mau.zip", {atalho: alvo}), "extract", "Por segurança")

    def test_tar_que_grava_atraves_de_um_atalho(self):
        alvo = self.tar("mau.tar", self.especial("dir", tarfile.SYMTYPE, str(self.fora)), ("dir/x.txt", b"x"))
        self.negou(alvo, "extract", "Por segurança")
        self.assertEqual(os.listdir(self.fora), [])

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_atalho_interno(self):
        resposta = self.deu(self.tar("a.tar", ("x.txt", b"oi"), self.especial("y", tarfile.SYMTYPE, "x.txt")), "extract")
        self.assertEqual((Path(resposta["arquivo"]) / "y").read_text(), "oi")
        atalho = zipfile.ZipInfo("dir/y")
        atalho.create_system, atalho.external_attr = 3, _ATALHO
        resposta = self.deu(self.zip("b.zip", {"x.txt": "oi", atalho: "../x.txt"}), "extract")
        self.assertIn("Deixei de fora 1 atalho", resposta["detalhe"])
        self.assertEqual((resposta["total"], os.listdir(resposta["arquivo"])), (1, ["x.txt"]))

    def test_destino_proibido(self):
        alvo = self.zip("a.zip", {"x.py": "x"})
        proibidos = ["/etc/a", str(self.fora), "../../etc", "~/.ssh", "~/.ssh/novo", "~/.SSH/novo", "documents/../.ssh/novo",
                     str(self.nosso / "dados" / "nova"), str(self.nosso / "jarvis" / "nova"),
                     str(self.nosso / "extensoes" / "nova"), str(self.nosso / "EXTENSOES" / "nova"),
                     "~/Library/LaunchAgents", "~/library/launchagents/x", "~/.config", "documents/repo/.git/hooks"]
        for destino in proibidos:
            with self.subTest(destino):
                self.negou(alvo, "extract", destination=destino)
        self.assertEqual(desfazer.historico(), [])

    @unittest.skipUnless(SO_ATALHO, "precisa de atalho simbólico")
    def test_destino_por_atalho(self):
        alvo = self.zip("a.zip", {"x.py": "x"})
        (self.docs / "inocente").symlink_to(self.nosso / "jarvis")
        (self.docs / "saida").symlink_to(self.fora)
        for destino in ("documents/inocente/nova", "documents/saida", "documents/saida/nova"):
            self.negou(alvo, "extract", destination=destino)

    def test_nome_do_compactado_nao_escolhe_lugar_reservado(self):
        for nome in (".ssh.zip", ".config.zip", ".zshrc.zip"):
            self.negou(self.zip(nome, {"x": "x"}, onde=self.casa), "extract")
        self.negou(self.novo(".env.gz", gzip.compress(b"x")), "extract", travas.GUARDA_SENHAS)
        musicas = self.casa / "Music"
        musicas.mkdir(exist_ok=True)
        for nome in ("..zip", "...zip"):
            resposta = self.deu(self.zip(nome, {"x": "x"}), "extract", destination=str(musicas))
            self.assertEqual(Path(resposta["arquivo"]).parent, musicas.resolve())

    def test_compactado_na_pasta_do_jarvis_abre_em_downloads(self):
        alvo = self.zip("a.zip", {"x.py": "x"}, onde=self.nosso / "extensoes" if (self.nosso / "extensoes").is_dir()
                        else self.nosso / "jarvis")
        self.assertEqual(Path(self.deu(alvo, "extract")["arquivo"]).parent, self.casa / "Downloads")

    def test_grande_demais(self):
        alvo = self.zip("a.zip", {f"{i}": "xx" for i in range(6)})
        self.trocar(leitor_compactados, "_MAX_ENTRADAS", 5)
        self.negou(alvo, "extract", "itens, então não abro")
        self.trocar(leitor_compactados, "_MAX_ENTRADAS", 6)
        self.trocar(leitor_compactados, "_MAX_BYTES", 11)
        self.negou(alvo, "extract", "passaria de")
        self.negou(self.novo("b.txt.gz", gzip.compress(b"x" * 12)), "extract", "passaria de")
        self.trocar(leitor_compactados, "_MAX_BYTES", 12)
        self.deu(alvo, "extract")
        self.deu(self.docs / "b.txt.gz", "extract")

    # ------------------------------------------------------------ o que não abre

    def test_rar_7z_e_senha(self):
        for nome in ("a.rar", "a.7z"):
            for acao in ("list", "extract"):
                self.negou(self.docs / self.novo(nome, b"x").name, acao, f"Não abro arquivos {nome[2:]}")
        alvo = self.zip("a.zip", {"x.txt": "x"})
        dados = bytearray(alvo.read_bytes())
        dados[6] |= 1                                    # marca de cifrado, no cabeçalho do item
        dados[dados.index(b"PK\x01\x02") + 8] |= 1       # e no índice
        alvo.write_bytes(dados)
        self.assertEqual(self.deu(alvo, "list")["total"], 1)
        self.negou(alvo, "extract", "protegido por senha")

    def test_estragado(self):
        inteiro = gzip.compress(os.urandom(5000))
        for nome, dados in (("a.zip", b"nada"), ("b.tar", b"nada"), ("c.tgz", b"nada"), ("d.txt.gz", b"nada"),
                            ("e.txt.gz", inteiro[:2000]), ("f.txt.bz2", b"nada"), ("g.txt.xz", b"nada")):
            self.negou(self.novo(nome, dados), "extract", "com defeito")

    def test_falha_no_meio_nao_deixa_pasta(self):
        alvo = self.zip("a.zip", {"x.txt": "x" * 100, "y.txt": "y" * 100})
        dados = alvo.read_bytes()
        alvo.write_bytes(dados.replace(b"y" * 100, b"z" * 100))
        self.negou(alvo, "extract", "com defeito")
        bom = self.zip("b.zip", {"x.txt": "x"})
        with mock.patch.object(zipfile.ZipFile, "extractall", side_effect=OSError(errno.ENOSPC, "cheio")):
            self.negou(bom, "extract", "disco está cheio")
        self.assertEqual(desfazer.historico(), [])


if __name__ == "__main__":
    unittest.main()
