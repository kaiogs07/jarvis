"""O painel de Ajustes: a página de cada versão e a chave de ativação, por um servidor numa porta qualquer."""

import http.client
import json
import threading
import unittest
from unittest import mock

from jarvis import completo, licenca, parte
from jarvis.painel import servidor
from jarvis.radar import noticias
from jarvis.rotina import agenda, clima, email
from testes.test_licenca import Caso


class Painel(Caso):
    def setUp(self):
        super().setUp()
        self.servidor = servidor._Servidor(("127.0.0.1", 0), servidor._Handler)
        threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)

    def trocar(self, onde, nome, valor):
        troca = mock.patch.object(onde, nome, valor)
        troca.start()
        self.addCleanup(troca.stop)

    def pedir(self, caminho, corpo=None, **cabecalhos):
        conexao = http.client.HTTPConnection("127.0.0.1", self.servidor.server_port, timeout=5)
        self.addCleanup(conexao.close)
        if corpo is None:
            conexao.request("GET", caminho, headers=cabecalhos)
        else:
            conexao.request("POST", caminho, json.dumps(corpo), {"X-Jarvis-Local": "1", **cabecalhos})
        resposta = conexao.getresponse()
        texto = resposta.read().decode("utf-8")
        return resposta.status, json.loads(texto) if "json" in resposta.headers["Content-Type"] else texto


class Chaves(Painel):
    def test_salvar_avisa_a_janela(self):
        janela = mock.Mock()
        self.trocar(servidor, "_ui", janela)
        self.trocar(servidor, "salvar", lambda dados: dados)
        self.trocar(servidor, "estado", lambda: {})
        self.assertEqual(self.pedir("/api/ajustes", {"idioma": "Portuguese"})[0], 200)
        janela.chaves_mudaram.assert_called_once_with()


    def test_campos_ja_vem_com_a_chave_no_servico_certo(self):
        ordem = []
        self.trocar(servidor, "_reconhecer", lambda chaves: ordem.append("reconhece"))
        self.trocar(servidor, "carregar", lambda: ordem.append("le") or {"chaves": {}})
        self.assertEqual(self.pedir("/api/ajustes")[0], 200)
        self.assertEqual(ordem, ["le", "reconhece", "le"])

    def test_salvar_reconhece_antes_de_gravar(self):
        ordem = []
        self.trocar(servidor, "_ui", None)
        self.trocar(servidor, "_reconhecer", lambda chaves: ordem.append(chaves))
        self.trocar(servidor, "salvar", lambda dados: ordem.append("grava") or dados)
        self.trocar(servidor, "estado", lambda: {})
        self.pedir("/api/ajustes", {"chaves": {"google": "AQ.inventada"}})
        self.assertEqual(ordem, [{"google": "AQ.inventada"}, "grava"])


class Ativacao(Painel):
    def test_sem_chave_convida_a_ativar(self):
        codigo, quadro = self.pedir("/api/licenca")
        self.assertEqual(codigo, 200)
        self.assertIn("versão grátis", quadro["detalhe"])

    def test_chave_certa_fica_guardada(self):
        chave = self.chave(nome="Cliente de Teste", dias=30)
        codigo, quadro = self.pedir("/api/licenca", {"chave": f"  {chave[:40]}\n{chave[40:]} "})
        self.assertEqual((codigo, quadro["ok"], quadro["nome"]), (200, True, "Cliente de Teste"))
        self.assertEqual(licenca.guardada().nome, "Cliente de Teste")
        self.assertEqual(self.pedir("/api/licenca")[1]["nome"], "Cliente de Teste")

    def test_chave_ruim_diz_por_que_e_nao_troca_a_que_vale(self):
        self.pedir("/api/licenca", {"chave": self.chave(nome="Boa")})
        vencida = self.chave(nome="Velha", dias=-1)
        for ruim, motivo in (("qualquer coisa", "não parece uma chave"), ("", "não parece uma chave"), (vencida, "venceu em")):
            codigo, quadro = self.pedir("/api/licenca", {"chave": ruim})
            self.assertEqual((codigo, quadro["ok"]), (200, False))
            self.assertIn(motivo, quadro["detalhe"])
        self.assertEqual(licenca.guardada().nome, "Boa")
        self.assertEqual(self.pedir("/api/licenca", ["lista"])[0], 400)

    def test_outro_site_nao_ativa_nem_le(self):
        self.assertEqual(self.pedir("/api/licenca", {"chave": self.chave()}, Origin="https://site.com")[0], 403)
        self.assertEqual(self.pedir("/api/licenca", Host="site.com")[0], 403)
        self.assertIsNone(licenca.guardada())


class Pagina(Painel):
    def test_cada_versao_mostra_o_que_tem(self):
        codigo, pagina = self.pedir("/")
        self.assertEqual(codigo, 200)
        self.assertNotIn("<!--parte:", pagina)
        for trecho in ('id="pag-config"', 'id="pag-memoria"', 'id="ativacao-chave"', 'data-pag="ativacao"'):
            self.assertEqual(pagina.count(trecho), 1, trecho)
        for trecho in ('id="menu-sexta"', 'id="pag-obsidian"', 'id="pag-plugins"', 'id="remoto-estado"', "/api/sexta/",
                       'data-pag="financeiro"'):
            self.assertEqual(trecho in pagina, completo(), trecho)
        for trecho, de_quem in (('name="oura_token"', "saude.coletar"), ('id="google-bloco"', "paineis.google")):
            self.assertEqual(trecho in pagina, parte(de_quem) is not None, trecho)

    def test_rotas_pagas_so_com_a_parte_paga(self):
        self.assertEqual(self.pedir("/api/nada")[0], 404)
        if completo():
            self.skipTest("na completa elas leem as contas de verdade")
        for caminho in ("/api/sexta", "/api/obsidian", "/api/paineis", "/api/remoto", "/api/lkm2", "/api/google"):
            self.assertEqual(self.pedir(caminho)[0], 404, caminho)
            self.assertEqual(self.pedir(caminho, {})[0], 404, caminho)

    def test_briefing_sem_a_conta_nao_fala_de_agenda(self):
        self.trocar(clima, "agora", mock.Mock(side_effect=OSError("sem rede")))
        self.trocar(noticias, "por_tema", lambda limite: [{"titulo": "Manchete", "fonte": "Jornal", "tema": "Teste", "x": 1}])
        vazio = {"itens": [], "status": "nao_configurada"}
        self.trocar(agenda, "consultar", lambda: vazio)
        self.trocar(email, "consultar", lambda: vazio)
        quadro = self.pedir("/api/visao")[1]
        self.assertEqual((quadro["clima"], quadro["noticias"]),
                         ({}, [{"titulo": "Manchete", "fonte": "Jornal", "tema": "Teste"}]))
        self.assertEqual("agenda_status" in quadro, parte("paineis.google") is not None)

    def test_comando_escrito_chega_a_voz(self):
        self.trocar(servidor, "_ui", None)
        self.assertEqual(self.pedir("/api/comando", {"texto": "oi"})[0], 409)
        chegou = threading.Event()
        ouvidos = []
        servidor.definir_ui(mock.Mock(on_text_command=lambda texto: (ouvidos.append(texto), chegou.set())))
        self.assertEqual(self.pedir("/api/comando", {"texto": " que  horas são? "})[0], 200)
        self.assertTrue(chegou.wait(3))
        self.assertEqual(ouvidos, ["que horas são?"])


if __name__ == "__main__":
    unittest.main()
