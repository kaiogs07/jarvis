"""Chaves "AQ.": o Gemini e a Vertex usam o mesmo começo, e cada uma tem de ir para o serviço que a aceita."""

import contextlib
import io
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from jarvis import ajustes, configuracao
from jarvis.nucleo import ia, preferencias, servico
from jarvis.painel import servidor
from jarvis.provedores import credencial, descobrir

NOVA = "AQ.chave-inventada-do-gemini-0123456789"
NUVEM = "AQ.chave-inventada-da-vertex-0123456789"
ANTIGA = "AIza-chave-inventada-0123456789"


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.respostas = {servico._LISTAR: {NOVA}, servico._CONTAR: {NUVEM}}
        self.sem_rede = False
        self.perguntas = []
        self.hora = 1000.0
        self.saida = io.StringIO()
        for troca in (mock.patch.object(ajustes, "ARQUIVO", self.pasta / "ajustes.json"),
                      mock.patch.object(configuracao, "CHAVES", self.pasta / "chaves.json"),
                      mock.patch.object(configuracao, "CHAVES_LEGADAS", self.pasta / "nada.json"),
                      mock.patch.object(servico, "_sem_resposta", {}),
                      mock.patch.object(servico, "_agora", lambda: self.hora),
                      mock.patch.object(servidor, "_TESTES", {}),
                      contextlib.redirect_stdout(self.saida)):
            troca.__enter__()
            self.addCleanup(troca.__exit__, None, None, None)
        self.verdadeira = servico._aceita
        aceita = mock.patch.object(servico, "_aceita", self.aceita)
        aceita.start()
        self.addCleanup(aceita.stop)

    def aceita(self, endereco, chave, corpo=None):
        self.perguntas.append(chave)
        return None if self.sem_rede else chave in self.respostas[endereco]


class DeQuemE(Base):
    def test_cada_uma_no_seu_servico(self):
        self.assertEqual(servico.descobrir(NOVA), servico.GEMINI)
        self.assertEqual(servico.descobrir(NUVEM), servico.VERTEX)
        self.assertEqual((ia.e_chave_vertex(NOVA), ia.e_chave_vertex(NUVEM)), (False, True))

    def test_a_antiga_nem_pergunta(self):
        self.assertEqual(servico.descobrir(ANTIGA), servico.GEMINI)
        self.assertEqual(servico.descobrir(""), "")
        self.assertEqual(self.perguntas, [])

    def test_pergunta_uma_vez_e_nao_guarda_a_chave(self):
        for _ in range(3):
            servico.descobrir(NOVA)
        self.assertEqual(len(self.perguntas), 2)
        self.assertNotIn(NOVA, (self.pasta / "chaves.json").read_text(encoding="utf-8"))
        self.assertNotIn(NOVA, self.saida.getvalue())

    def test_quem_vale_nos_dois_continua_na_vertex(self):
        self.respostas[servico._LISTAR].add(NUVEM)
        self.assertEqual(servico.descobrir(NUVEM), servico.VERTEX)

    def test_sem_internet_nada_muda_e_depois_pergunta_de_novo(self):
        self.sem_rede = True
        self.assertEqual(servico.descobrir(NOVA), "")
        self.assertTrue(ia.e_chave_vertex(NOVA))
        self.sem_rede = False
        self.assertEqual(servico.descobrir(NOVA), "", "perguntou de novo cedo demais")
        self.hora += servico._ESPERA_S + 1
        self.assertEqual(servico.descobrir(NOVA), servico.GEMINI)

    def test_vertex_muda_nao_basta_para_decidir(self):
        with mock.patch.object(servico, "_aceita", lambda onde, chave, corpo=None: True if onde == servico._LISTAR else None):
            self.assertEqual(servico.descobrir(NOVA), "")

    def test_o_cliente_vai_para_o_endereco_certo(self):
        servico.descobrir(NOVA)
        servico.descobrir(NUVEM)
        self.assertFalse(ia.novo_cliente(NOVA).vertexai)
        self.assertTrue(ia.novo_cliente(NUVEM).vertexai)

    def test_a_recusa_da_vertex_nao_descansa_o_modelo_no_gemini(self):
        with mock.patch.object(ia, "_descansos", {}):
            ia._descansar(NOVA, "conversa", "x", 60)
            self.assertTrue(ia._descansa(NOVA, "conversa", "x"))
            servico.descobrir(NOVA)
            self.assertFalse(ia._descansa(NOVA, "conversa", "x"))

    def test_codigos_do_google(self):
        recebidos = []

        class Falso(BaseHTTPRequestHandler):
            def do_GET(self):
                recebidos.append((self.path, self.headers["x-goog-api-key"]))
                self.send_response(int(self.path[1:]))
                self.end_headers()
            do_POST = do_GET

            def log_message(self, *a):
                pass
        web = HTTPServer(("127.0.0.1", 0), Falso)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        for codigo, esperado in ((200, True), (404, True), (429, True), (400, False), (401, False), (403, False), (503, None)):
            with self.subTest(codigo):
                self.assertIs(self.verdadeira(f"http://127.0.0.1:{web.server_port}/{codigo}", NOVA), esperado)
        self.assertEqual({chave for _, chave in recebidos}, {NOVA})
        self.assertFalse(any(NOVA in caminho for caminho, _ in recebidos), "a chave não pode ir no endereço")
        self.assertIsNone(self.verdadeira("http://127.0.0.1:1/", NOVA))


class NosAjustes(Base):
    def test_a_foto_do_convidado(self):
        # A chave nova estava no campo Vertex, com voz e cérebro da Vertex, e a pessoa a passou para o campo Google.
        ajustes.salvar({"chaves": {"vertex": NOVA}, "escolha": {"voz_modelo": "vertex:gemini-3.8-live",
                                                                 "cerebro_modelo": "vertex:gemini-3.8-flash"}})
        servico.descobrir(descobrir.chave_da_voz())
        for passo in ("ao abrir a versão nova", "depois de salvar de novo"):
            with self.subTest(passo):
                atual = ajustes.carregar()
                self.assertEqual((atual["chaves"]["google"], atual["chaves"]["vertex"]), (NOVA, ""))
                self.assertEqual(atual["escolha"]["voz_modelo"], "models/gemini-3.8-live")
                self.assertEqual(atual["escolha"]["cerebro_modelo"], "gemini-3.8-flash")
                self.assertEqual(descobrir.chave_da_voz(), NOVA)
                conta = credencial.credencial()
                self.assertEqual((conta["provedor"], conta["chave"], conta["modelo"]), ("google", NOVA, "gemini-3.8-flash"))
                ajustes.salvar({"chaves": {"google": NOVA, "vertex": ""}})

    def test_quem_usa_a_vertex_nao_muda(self):
        escolha = {"voz_modelo": "vertex:gemini-3.8-live", "cerebro_modelo": "vertex:gemini-3.8-flash"}
        ajustes.salvar({"chaves": {"vertex": NUVEM}, "escolha": escolha})
        antes = ajustes.carregar()
        servico.descobrir(NUVEM)
        self.assertEqual(ajustes.carregar(), antes)
        self.assertEqual(credencial.credencial()["provedor"], "vertex")

    def test_as_duas_ao_mesmo_tempo(self):
        for chave in (NOVA, NUVEM):
            servico.descobrir(chave)
        for google, vertex in ((NOVA, NUVEM), (NUVEM, NOVA)):
            with self.subTest(google=google[:22]):
                ajustes.salvar({"chaves": {"google": google, "vertex": vertex}})
                chaves = ajustes.carregar()["chaves"]
                self.assertEqual((chaves["google"], chaves["vertex"]), (NOVA, NUVEM))

    def test_antiga_e_nova_ficam_as_duas(self):
        servico.descobrir(NOVA)
        ajustes.salvar({"chaves": {"google": ANTIGA, "vertex": NOVA}})
        chaves = ajustes.carregar()["chaves"]
        self.assertEqual((chaves["google"], chaves["vertex"]), (ANTIGA, NOVA))


class NaTela(Base):
    def setUp(self):
        super().setUp()
        self.pings = []
        ping = mock.patch.object(servidor, "_ping", self.ping)
        ping.start()
        self.addCleanup(ping.stop)

    def ping(self, chave, vertex):
        self.pings.append((chave, ia.e_chave_vertex(chave)))
        certa = chave == NOVA and not self.pings[-1][1] or chave == NUVEM and self.pings[-1][1]
        return {"ok": certa, "detalhe": "" if certa else "403"}

    def test_chave_nova_aparece_como_google(self):
        ajustes.salvar({"chaves": {"google": NOVA}})
        quadro = servidor.estado()
        self.assertTrue(quadro["google_salva"] and quadro["google_teste"]["ok"])
        self.assertFalse(quadro["vertex_salva"])
        self.assertNotIn(NOVA, json.dumps(quadro))

    def test_chave_da_vertex_continua_la(self):
        ajustes.salvar({"chaves": {"vertex": NUVEM}})
        quadro = servidor.estado()
        self.assertTrue(quadro["vertex_salva"] and quadro["vertex_teste"]["ok"])
        self.assertFalse(quadro["google_salva"])

    def test_recusada_pelos_dois_explica_o_que_fazer(self):
        ajustes.salvar({"chaves": {"google": "AQ.chave-que-ninguem-aceita-0123"}})
        self.assertIn("espere um minuto", servidor.estado()["vertex_teste"]["detalhe"])


if __name__ == "__main__":
    unittest.main()
