"""A chave de ativação: a conta da assinatura, o texto da chave, a que fica guardada e a parte que ela abre."""

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import jarvis
from jarvis import licenca
from jarvis.nucleo.assinatura import confere

HOJE = date.today()
SEGREDO = Ed25519PrivateKey.from_private_bytes(b"segredo de mentira para o teste!")


class Assinatura(unittest.TestCase):
    def test_exemplos_da_rfc_8032(self):
        for publica, mensagem, assinatura in (
                ("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
                 "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46b"
                 "d25bf5f0595bbe24655141438e7a100b"),
                ("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
                 "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c"
                 "387b2eaeb4302aeeb00d291612bb0c00")):
            with self.subTest(mensagem=mensagem):
                self.assertTrue(confere(*map(bytes.fromhex, (publica, mensagem, assinatura))))

    def test_igual_a_da_biblioteca_e_recusa_qualquer_troca(self):
        for n in range(12):
            segredo = Ed25519PrivateKey.from_private_bytes(bytes([n + 1]) * 32)
            publica, mensagem = segredo.public_key().public_bytes_raw(), b"x" * n
            assinatura = segredo.sign(mensagem)
            self.assertTrue(confere(publica, mensagem, assinatura))
            self.assertFalse(confere(publica, mensagem + b"!", assinatura))
            for i in (0, 31, 32, 63):
                trocada = bytearray(assinatura)
                trocada[i] ^= 1
                self.assertFalse(confere(publica, mensagem, bytes(trocada)))
            self.assertFalse(confere(SEGREDO.public_key().public_bytes_raw(), mensagem, assinatura))

    def test_tamanho_errado_ou_numero_grande_demais(self):
        publica = SEGREDO.public_key().public_bytes_raw()
        assinatura = SEGREDO.sign(b"oi")
        self.assertFalse(confere(publica, b"oi", assinatura[:-1]))
        self.assertFalse(confere(publica[:-1], b"oi", assinatura))
        self.assertFalse(confere(b"\xff" * 32, b"oi", assinatura))
        ordem = 2 ** 252 + 27742317777372353535851937790883648493
        outra = assinatura[:32] + (int.from_bytes(assinatura[32:], "little") + ordem).to_bytes(32, "little")
        self.assertFalse(confere(publica, b"oi", outra))       # a mesma conta escrita de outro jeito não vale


class Caso(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.arquivo = Path(tmp.name) / "licenca.json"
        publica = licenca._para_texto(SEGREDO.public_key().public_bytes_raw())
        for nome, valor in (("ARQUIVO", self.arquivo), ("CHAVE_PUBLICA", publica)):
            ajuste = mock.patch.object(licenca, nome, valor)
            ajuste.start()
            self.addCleanup(ajuste.stop)

    @staticmethod
    def chave(nome="Ana Souza", dias=None, segredo=SEGREDO):
        validade = None if dias is None else HOJE + timedelta(days=dias)
        return licenca.assinar(licenca.Licenca(nome, HOJE, validade, "7"), segredo)


class Chave(Caso):
    def test_ida_e_volta(self):
        lida = licenca.ler(self.chave("José d'Ávila", 30))
        self.assertEqual((lida.nome, lida.emitida, lida.validade, lida.numero),
                         ("José d'Ávila", HOJE, HOJE + timedelta(days=30), "7"))
        self.assertIsNone(licenca.ler(self.chave()).validade)

    def test_quebrada_pelo_whatsapp_ainda_serve(self):
        chave = self.chave()
        self.assertEqual(licenca.ler(f"  {chave[:40]}\n {chave[40:]} \r\n").nome, "Ana Souza")

    def test_recusa(self):
        boa = self.chave(dias=1)
        cabeca, dados, assinatura = boa.split(".")
        outra = licenca._para_texto(licenca.montar(licenca.Licenca("Ana Souza", HOJE)))
        for ruim in ("", "oi", boa[:-3], f"{cabeca}.{outra}.{assinatura}", f"{cabeca}.{dados}.ç{assinatura}",
                     self.chave(segredo=Ed25519PrivateKey.generate()), None, "JARVIS2" + boa[7:]):
            with self.subTest(ruim=ruim), self.assertRaises(licenca.Invalida):
                licenca.ler(ruim)

    def test_dias(self):
        quem = licenca.Licenca("Ana", HOJE, HOJE)
        self.assertEqual((quem.dias(), quem.vencida()), (1, False))                     # vale até o fim do dia
        self.assertEqual(quem.dias(HOJE + timedelta(days=1)), 0)
        self.assertEqual((licenca.Licenca("Ana").dias(), licenca.Licenca("Ana").vencida()), (None, False))


class Guardada(Caso):
    def test_ativar_guarda_e_vale(self):
        self.assertFalse(licenca.vale())
        self.assertEqual(licenca.ativar(self.chave(dias=10)).nome, "Ana Souza")
        self.assertTrue(licenca.vale())

    def test_uma_ruim_nao_apaga_a_boa(self):
        licenca.ativar(self.chave())
        antes = self.arquivo.read_bytes()
        for ruim in ("JARVIS1.a.b", self.chave(dias=-1)):
            with self.assertRaises(licenca.Invalida):
                licenca.ativar(ruim)
        self.assertEqual(self.arquivo.read_bytes(), antes)

    def test_vencida_trocada_ou_estragada_nao_vale(self):
        for conteudo in (json.dumps({"chave": self.chave(dias=-1)}), json.dumps({"chave": self.chave()[:-2]}),
                         json.dumps({"chave": 7}), "[]", "{", "", json.dumps({"outra": 1})):
            with self.subTest(conteudo=conteudo[:20]), mock.patch("builtins.print"):
                self.arquivo.write_text(conteudo, encoding="utf-8")
                self.assertFalse(licenca.vale())

    def quadro(self, completo, tem_pago):
        with mock.patch.object(jarvis, "completo", lambda: completo), \
                mock.patch.object(jarvis, "tem_pago", lambda: tem_pago):
            return licenca.situacao()

    def test_situacao(self):
        self.assertIn("versão grátis", self.quadro(False, False)["detalhe"])
        licenca.ativar(self.chave(dias=30))
        self.assertIn("instalador da versão grátis", self.quadro(False, False)["detalhe"])
        esperando = self.quadro(False, True)
        self.assertTrue(esperando["reiniciar"])
        self.assertIn("Reinicie", esperando["detalhe"])
        ativa = self.quadro(True, True)
        self.assertEqual((ativa["nome"], ativa["dias"], ativa["reiniciar"]), ("Ana Souza", 31, False))
        self.assertIn(f"até {HOJE + timedelta(days=30):%d/%m/%Y}", ativa["detalhe"])
        self.arquivo.write_text(json.dumps({"chave": self.chave(dias=-3)}), encoding="utf-8")
        vencida = self.quadro(False, True)
        self.assertTrue(vencida["vencida"])
        self.assertIn("Nada seu foi apagado", vencida["detalhe"])
        self.assertNotIn(self.chave(dias=-3), json.dumps(vencida))             # a chave não volta para a tela

    def test_aviso_so_perto_do_fim(self):
        for dias, trecho in ((None, ""), (30, ""), (7, ""), (6, "em 6 dias"), (1, "em 1 dia."), (0, "vence hoje"),
                             (-2, "venceu em"), (-30, "")):
            with self.subTest(dias=dias):
                self.arquivo.write_text(json.dumps({"chave": self.chave(dias=dias)}), encoding="utf-8")
                aviso = licenca.aviso_de_vencimento()
                self.assertTrue(trecho in aviso if trecho else aviso == "", aviso)


class Parte(unittest.TestCase):
    def test_o_que_nao_existe_e_nenhum(self):
        self.assertIsNone(jarvis.parte("isto_nao_existe"))
        self.assertIsNone(jarvis.parte("isto_nao_existe.nem_isto"))
        self.assertIs(jarvis.parte("licenca"), licenca)

    def test_modulo_que_existe_e_nao_carrega_mostra_o_erro(self):
        erro = ModuleNotFoundError("No module named 'numpy'", name="numpy")
        with mock.patch.object(jarvis, "import_module", side_effect=erro), self.assertRaises(ModuleNotFoundError):
            jarvis.parte("reuniao")

    def test_so_abre_com_a_pasta_e_a_chave(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp) / "pago" / "jarvis"
            with mock.patch.object(jarvis, "_PASTAS", [pasta]), mock.patch.object(jarvis, "__path__", ["livre"]):
                for existe, vale, completo in ((False, True, False), (True, False, False), (True, True, True)):
                    if existe:
                        pasta.mkdir(parents=True, exist_ok=True)
                    with mock.patch.object(licenca, "vale", lambda: vale):
                        jarvis._ligar()
                    self.assertEqual(jarvis.completo(), completo)
                jarvis.abrir_pago()
                self.assertEqual(jarvis.__path__, ["livre", str(pasta)])                # de novo não repete


if __name__ == "__main__":
    unittest.main()
