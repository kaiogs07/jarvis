"""A chave de teste: um computador só, um passe por dia, corte à distância, e nada disso toca em quem comprou."""

import json
import tempfile
import threading
import time
import unittest
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import jarvis
from jarvis import aplicativo, lembretes, licenca, licenca_teste

SEGREDO = Ed25519PrivateKey.from_private_bytes(b"segredo de mentira para o teste!")
AQUI, OUTRO, DIA = "a" * 64, "b" * 64, 86_400


def passe(numero="7", computador=AQUI, de=0, dura=DIA, segredo=SEGREDO, contexto=b"jarvis-passe-1\n"):
    agora = int(time.time()) + de
    dados = json.dumps({"i": numero, "c": computador, "de": agora, "ate": agora + dura}).encode()
    return f"PASSE1.{licenca._para_texto(dados)}.{licenca._para_texto(segredo.sign(contexto + dados))}"


class Caso(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.arquivo = Path(tmp.name) / "licenca.json"
        self.pedidos, self.avisos, self.reinicios, self.codigo = [], [], [], 200
        self.resposta = lambda: {"ok": True, "passe": passe()}
        caso = self

        class Site(BaseHTTPRequestHandler):
            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                caso.pedidos.append((self.path, self.headers["Authorization"], corpo))
                self.send_response(caso.codigo)
                self.end_headers()
                self.wfile.write(json.dumps(caso.resposta()).encode())

            def log_message(self, *_a):
                pass

        servidor = HTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        parar = mock.Mock(wait=lambda _s: False)
        for troca in (mock.patch.dict("os.environ", JARVIS_SITE=f"http://127.0.0.1:{servidor.server_port}"),
                      mock.patch.object(licenca, "ARQUIVO", self.arquivo),
                      mock.patch.object(licenca, "CHAVE_PUBLICA",
                                        licenca._para_texto(SEGREDO.public_key().public_bytes_raw())),
                      mock.patch.object(licenca_teste, "computador", lambda: AQUI),
                      mock.patch.object(licenca_teste, "_parar", parar),
                      mock.patch.object(lembretes, "anunciar", lambda _t, texto, _i: self.avisos.append(texto)),
                      mock.patch.object(aplicativo, "reiniciar", lambda: self.reinicios.append(1)),
                      mock.patch("builtins.print")):
            troca.start()
            self.addCleanup(troca.stop)

    @staticmethod
    def chave(dias=29, teste=True):
        hoje = date.today()
        return licenca.assinar(licenca.Licenca("Ana", hoje, hoje + timedelta(days=dias), "7", teste), SEGREDO)

    def guardar(self, dias=29, **resto):
        self.arquivo.write_text(json.dumps({"chave": self.chave(dias), **resto}), encoding="utf-8")

    def guardado(self):
        return json.loads(self.arquivo.read_text(encoding="utf-8"))

    def recusar(self, motivo="Esta chave de teste já está em uso em outro computador."):
        self.codigo, self.resposta = 403, lambda: {"ok": False, "recusa": motivo}

    def completo(self, sim=True, tem=True):
        for nome, valor in (("completo", sim), ("tem_pago", tem)):
            troca = mock.patch.object(jarvis, nome, lambda v=valor: v)
            troca.start()
            self.addCleanup(troca.stop)


class Colar(Caso):
    def test_prende_a_este_computador_e_abre(self):
        self.assertTrue(licenca.ativar(self.chave()).teste)
        self.assertEqual(self.pedidos, [("/api/jarvis/ativar", f"Bearer {self.chave()}", {"computador": AQUI})])
        self.assertTrue(licenca.vale())
        self.assertEqual(len(self.pedidos), 1)                       # com o passe em dia, abrir não usa a internet

    def test_recusada_ou_sem_internet_nao_ativa_nem_apaga_a_que_havia(self):
        self.arquivo.write_text(json.dumps({"chave": self.chave(teste=False)}), encoding="utf-8")
        antes = self.arquivo.read_bytes()
        self.recusar()
        with self.assertRaisesRegex(licenca.Invalida, "outro computador"):
            licenca.ativar(self.chave())
        for codigo, resposta in ((500, {}), (403, {}), (200, []), (404, {"recusa": "x"})):
            self.codigo, self.resposta = codigo, lambda r=resposta: r
            with self.subTest(codigo=codigo), self.assertRaisesRegex(licenca.Invalida, "precisa de internet"):
                licenca.ativar(self.chave())
        with mock.patch.dict("os.environ", JARVIS_SITE="http://127.0.0.1:9"), \
                self.assertRaisesRegex(licenca.Invalida, "precisa de internet"):
            licenca.ativar(self.chave())
        self.assertEqual(self.arquivo.read_bytes(), antes)

    def test_relogio_errado_ou_computador_sem_identidade(self):
        self.resposta = lambda: {"ok": True, "passe": passe(de=3 * DIA)}
        with self.assertRaisesRegex(licenca.Invalida, "relógio"):
            licenca.ativar(self.chave())
        with mock.patch.object(licenca_teste, "computador", lambda: ""), \
                self.assertRaisesRegex(licenca.Invalida, "identificar este computador"):
            licenca.ativar(self.chave())
        self.assertFalse(self.arquivo.exists())

    def test_a_de_quem_comprou_nao_passa_pelo_site(self):
        licenca.ativar(self.chave(teste=False))
        self.assertTrue(licenca.vale())
        self.assertEqual((self.pedidos, self.guardado()), ([], {"chave": self.chave(teste=False)}))

    def test_trocar_o_comeco_nao_transforma_uma_na_outra(self):
        for teste, de, para in ((True, "JARVIS2", "JARVIS1"), (False, "JARVIS1", "JARVIS2")):
            with self.assertRaises(licenca.Invalida):
                licenca.ler(self.chave(teste=teste).replace(de, para))


class Passe(Caso):
    def test_so_serve_o_verdadeiro_deste_computador_desta_chave_e_de_hoje(self):
        self.assertTrue(licenca_teste._passe_serve(passe(), "7"))
        outro = Ed25519PrivateKey.generate()
        for nome, ruim in (("outro computador", passe(computador=OUTRO)), ("outra chave", passe("8")),
                           ("vencido", passe(de=-2 * DIA)), ("do futuro", passe(de=3600)), ("falso", passe(segredo=outro)),
                           ("assinado para outra coisa", passe(contexto=b"jarvis-teste-1\n")), ("vazio", ""), ("nada", None),
                           ("torto", "PASSE1.a.b"), ("numero", 7), ("a chave", self.chave())):
            with self.subTest(nome):
                self.assertFalse(licenca_teste._passe_serve(ruim, "7"))

    def test_copiar_a_pasta_para_outro_computador_nao_abre(self):
        self.guardar(passe=passe())
        self.assertTrue(licenca.vale())
        self.recusar()
        with mock.patch.object(licenca_teste, "computador", lambda: OUTRO):
            self.assertFalse(licenca.vale())
        self.assertEqual(self.pedidos[-1][2], {"computador": OUTRO})


class AoAbrir(Caso):
    def test_depois_de_dias_desligado_renova_sozinho(self):
        self.guardar(passe=passe(de=-5 * DIA))
        self.assertTrue(licenca.vale())
        self.assertTrue(licenca_teste.aberta("7"))

    def test_sem_internet_nao_abre_e_nao_repete_a_pergunta_em_cada_processo(self):
        self.guardar(passe=passe(de=-5 * DIA))
        self.codigo = 500
        self.assertFalse(licenca.vale())
        self.assertFalse(licenca.vale())
        self.assertEqual(len(self.pedidos), 1)
        self.guardar(tentado=int(time.time()) - 120)
        self.codigo = 200
        self.assertTrue(licenca.vale())

    def test_cortada_no_painel_nao_abre_e_volta_se_devolverem(self):
        self.guardar(passe=passe(de=-2 * DIA))
        self.recusar("Esta chave de teste não vale mais.")
        self.assertFalse(licenca.vale())
        self.assertEqual(self.guardado(), {"chave": self.chave(), "recusa": "Esta chave de teste não vale mais."})
        self.completo(False)
        self.assertEqual(licenca.situacao()["detalhe"], "Esta chave de teste não vale mais. Nada seu foi apagado.")
        self.codigo, self.resposta = 200, lambda: {"ok": True, "passe": passe()}
        self.assertTrue(licenca.vale())

    def test_vencida_nem_pergunta(self):
        self.guardar(-1, passe=passe())
        self.assertFalse(licenca.vale())
        self.assertEqual(self.pedidos, [])


class Aberto(Caso):
    def test_renova_calado(self):
        self.completo()
        self.guardar(passe=passe(dura=60))
        self.assertEqual(licenca_teste.verificar(), 0)
        self.assertEqual((self.avisos, self.reinicios, len(self.pedidos)), ([], [], 1))

    def test_corte_avisa_e_volta_para_a_gratis_uma_vez(self):
        self.completo()
        self.guardar(passe=passe())
        self.recusar("Esta chave de teste não vale mais.")
        licenca_teste.verificar()
        self.assertEqual(self.reinicios, [1])
        self.assertIn("Nada seu foi apagado", self.avisos[0])
        self.assertNotIn("passe", self.guardado())
        self.completo(False)
        licenca_teste.verificar()
        self.assertEqual((len(self.avisos), self.reinicios), (1, [1]))

    def test_sem_internet_so_volta_depois_do_passe_e_na_segunda_falta(self):
        self.completo()
        self.codigo = 500
        self.guardar(passe=passe())
        self.assertEqual(licenca_teste.verificar(5), 0)
        self.guardar(passe=passe(de=-2 * DIA))
        faltas = licenca_teste.verificar()
        self.assertEqual((faltas, self.reinicios), (1, []))          # pode ser o computador acordando
        licenca_teste.verificar(faltas)
        self.assertEqual(self.reinicios, [1])

    def test_vence_com_ele_aberto(self):
        self.completo()
        self.guardar(-1, passe=passe())
        licenca_teste.verificar()
        self.assertEqual((self.reinicios, self.pedidos), ([1], []))

    def test_na_gratis_avisa_quando_volta(self):
        self.completo(False)
        self.guardar()
        licenca_teste.verificar()
        self.assertIn("Reinicie", self.avisos[0])
        self.assertTrue(licenca.situacao()["reiniciar"])

    def test_nao_mexe_com_quem_comprou_nem_com_quem_colou_outra(self):
        self.completo()
        self.assertEqual(licenca_teste.verificar(), 0)
        licenca.ativar(self.chave(teste=False))
        self.assertEqual((licenca_teste.verificar(), self.pedidos), (0, []))
        self.guardar(passe=passe())

        def trocar():
            self.arquivo.write_text('{"chave": "nova"}', encoding="utf-8")
            return {"ok": True, "passe": passe()}

        self.resposta = trocar
        licenca_teste.renovar()
        self.assertEqual(self.guardado(), {"chave": "nova"})


class Tela(Caso):
    def test_nao_diz_a_data_ate_chegar_perto(self):
        self.completo()
        self.guardar(29, passe=passe())
        quadro = licenca.situacao()
        self.assertEqual((quadro["validade"], quadro["dias"]), ("", None))
        self.assertEqual(quadro["detalhe"], "Versão completa ativa, com uma chave de teste neste computador.")
        self.assertEqual(licenca.aviso_de_vencimento(), "")
        self.guardar(3, passe=passe())
        self.assertIn(f"até {date.today() + timedelta(days=3):%d/%m/%Y}", licenca.situacao()["detalhe"])
        self.assertIn("vence em 3 dias", licenca.aviso_de_vencimento())

    def test_sem_passe_explica_e_no_instalador_gratis_tambem(self):
        self.completo(False)
        self.guardar()
        self.assertIn("Confira a internet", licenca.situacao()["detalhe"])
        self.assertFalse(licenca.situacao()["reiniciar"])
        self.completo(False, tem=False)
        self.assertIn("instalador da versão grátis", licenca.situacao()["detalhe"])


class Identidade(unittest.TestCase):
    def test_estavel_escondida_e_sem_quebrar(self):
        marcas = set()
        for quem in ("ABC-123\n", "abc-123"):
            with mock.patch.object(licenca_teste, "_identidade", lambda q=quem: q):
                marcas.add(licenca_teste.computador())
        self.assertEqual(len(marcas), 1)
        self.assertRegex(marcas.pop(), r"^[0-9a-f]{64}$")
        with mock.patch.object(licenca_teste, "_identidade", lambda: ""):
            self.assertEqual(licenca_teste.computador(), "")
        with mock.patch.object(licenca_teste, "_identidade", side_effect=OSError):
            self.assertEqual(licenca_teste.computador(), "")

    def test_este_computador_se_identifica(self):
        self.assertRegex(licenca_teste.computador(), r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
