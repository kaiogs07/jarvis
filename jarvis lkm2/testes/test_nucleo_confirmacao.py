"""O aviso que espera o clique da pessoa, com uma janela de mentira."""

import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import ajustes  # noqa: E402
from jarvis.nucleo import confirmacao  # noqa: E402


def ate(condicao, prazo=2.0):
    """Espera curta por outra thread."""
    fim = time.monotonic() + prazo
    while not condicao() and time.monotonic() < fim:
        time.sleep(0.005)
    return condicao()


class Base(unittest.TestCase):
    def setUp(self):
        self.tela, self.log, self.rodou = [], [], []
        self.pronto = threading.Event()
        confirmacao.ligar(lambda t, d: self.tela.append((t, d)), lambda: self.tela.append("some"), self.log.append)
        self.addCleanup(self.limpar)

    def limpar(self):
        confirmacao.ligar(None, None)
        confirmacao.responder(False)

    def acao(self):
        self.rodou.append(threading.current_thread())
        self.pronto.set()
        return "Desligando."

    def pedir(self, titulo="Desligar o computador", acao=None, chave="shutdown"):
        return json.loads(confirmacao.pedir(chave, titulo, "Salve o que estiver aberto.", acao or self.acao))


class Pedir(Base):
    def test_sem_tela(self):
        confirmacao.ligar(None, None)
        resposta = self.pedir()
        self.assertEqual((resposta["ok"], resposta["situacao"]), (False, "sem_tela"))
        confirmacao.responder(True)
        self.assertEqual(self.rodou, [])

    def test_abre_o_aviso_e_nao_executa(self):
        resposta = self.pedir()
        self.assertEqual((resposta["ok"], resposta["situacao"], resposta["confirmar"]),
                         (True, "esperando_confirmacao", "Desligar o computador"))
        self.assertTrue(resposta["detalhe"] and resposta["aviso"])
        self.assertNotIn("status", resposta)
        self.assertEqual(self.tela, [("Desligar o computador", "Salve o que estiver aberto.")])
        self.assertEqual(confirmacao.titulo_pendente(), "Desligar o computador")
        self.assertIn("Desligar o computador", self.log[0])
        self.assertEqual(self.rodou, [])

    def test_segundo_pedido_nao_toma_o_lugar(self):
        self.pedir("Primeiro")
        resposta = self.pedir("Segundo")
        self.assertEqual((resposta["ok"], resposta["situacao"], resposta["confirmar"]),
                         (False, "ja_ha_confirmacao", "Primeiro"))
        self.assertEqual(len(self.tela), 1)

    def test_dois_pedidos_ao_mesmo_tempo(self):
        barreira, respostas = threading.Barrier(2), []

        def um(titulo):
            barreira.wait()
            respostas.append(self.pedir(titulo)["situacao"])
        threads = [threading.Thread(target=um, args=(t,)) for t in ("A", "B")]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(respostas), ["esperando_confirmacao", "ja_ha_confirmacao"])
        self.assertEqual(len(self.tela), 1)

    def test_acao_que_nao_e_funcao(self):
        self.assertEqual(json.loads(confirmacao.pedir("x", "X", "", "shutdown"))["situacao"], "falha")
        self.assertEqual((self.tela, confirmacao.titulo_pendente()), ([], ""))

    def test_aviso_que_nao_abre(self):
        confirmacao.ligar(mock.Mock(side_effect=RuntimeError("fechou")), None, self.log.append)
        resposta = self.pedir()
        self.assertEqual((resposta["ok"], resposta["situacao"]), (False, "falha"))
        self.assertEqual(confirmacao.titulo_pendente(), "")
        confirmacao.responder(True)
        self.assertEqual(self.rodou, [])

    def test_titulo_vazio_ainda_conta_como_pendente(self):
        self.pedir("  ")
        self.assertTrue(confirmacao.titulo_pendente())


class Responder(Base):
    def test_sim_roda_uma_vez_em_outra_thread(self):
        self.pedir()
        confirmacao.responder(True)
        confirmacao.responder(True)
        self.assertTrue(self.pronto.wait(2))
        self.assertTrue(ate(lambda: any("Desligando." in linha for linha in self.log)))
        self.assertEqual(len(self.rodou), 1)
        self.assertIsNot(self.rodou[0], threading.current_thread())
        self.assertIn("shutdown", self.rodou[0].name)
        self.assertTrue(self.rodou[0].daemon)
        self.assertEqual(self.tela.count("some"), 2)
        self.assertEqual(confirmacao.titulo_pendente(), "")

    def test_nao_descarta(self):
        self.pedir()
        confirmacao.responder(False)
        self.assertEqual(self.tela[-1], "some")
        self.assertIn("Cancelado", self.log[-1])
        self.assertEqual(self.pedir("Outro")["situacao"], "esperando_confirmacao")
        self.assertEqual(self.rodou, [])

    def test_so_o_sim_de_verdade_vale(self):
        self.pedir()
        confirmacao.responder("false")
        self.assertIn("Cancelado", self.log[-1])

    def test_sem_pedido_so_fecha_o_aviso(self):
        confirmacao.responder(True)
        self.assertEqual((self.tela, self.log), (["some"], []))

    def test_acao_que_falha(self):
        def falha():
            raise RuntimeError("o Windows recusou " + "x" * 500)
        self.pedir(acao=falha)
        confirmacao.responder(True)
        self.assertTrue(ate(lambda: self.log[-1].startswith("ERR: ")))
        self.assertLess(len(self.log[-1]), 340)

    def test_resultado_longo_e_cortado(self):
        self.pedir(acao=lambda: "linha\n" * 500)
        confirmacao.responder(True)
        self.assertTrue(ate(lambda: "linha linha" in self.log[-1]))
        self.assertLess(len(self.log[-1]), 340)

    def test_janela_e_registro_com_defeito(self):
        quebrado = mock.Mock(side_effect=RuntimeError("fechou"))
        with mock.patch("builtins.print"):
            for log in (None, quebrado):
                self.pronto.clear()
                confirmacao.ligar(lambda t, d: None, quebrado, log)
                self.assertTrue(self.pedir()["ok"])
                confirmacao.responder(True)
                self.assertTrue(self.pronto.wait(2))
            time.sleep(0.02)

    def test_cancelar(self):
        self.pedir(chave="jogos")
        self.assertFalse(confirmacao.cancelar("shutdown"))
        self.assertTrue(confirmacao.cancelar("jogos"))
        self.assertFalse(confirmacao.cancelar("jogos"))
        self.assertEqual((self.tela[-1], confirmacao.titulo_pendente()), ("some", ""))


class Prazo(Base):
    def test_vence_e_some_sozinho(self):
        with mock.patch.object(confirmacao, "PRAZO_S", 0.05):
            self.pedir()
        self.assertTrue(ate(lambda: "vencido" in self.log[-1]))
        self.assertEqual((self.tela[-1], confirmacao.titulo_pendente()), ("some", ""))
        confirmacao.responder(True)
        time.sleep(0.02)
        self.assertEqual(self.rodou, [])

    def test_o_vencimento_do_primeiro_nao_apaga_o_segundo(self):
        with mock.patch.object(confirmacao, "PRAZO_S", 0.05):
            self.pedir("Primeiro")
        self.assertTrue(ate(lambda: confirmacao.titulo_pendente() == ""))
        self.assertEqual(self.pedir("Segundo")["situacao"], "esperando_confirmacao")
        time.sleep(0.1)
        self.assertEqual(confirmacao.titulo_pendente(), "Segundo")
        self.assertEqual([t if t == "some" else t[0] for t in self.tela], ["Primeiro", "some", "Segundo"])
        self.assertEqual(sum("vencido" in linha for linha in self.log), 1)

    def test_computador_que_dormiu(self):
        self.pedir()
        agora = time.time()
        with mock.patch.object(confirmacao.time, "time", lambda: agora + 120):
            self.assertEqual(confirmacao.titulo_pendente(), "")
            confirmacao.responder(True)
            self.assertIn("vencido", self.log[-1])
        time.sleep(0.02)
        self.assertEqual(self.rodou, [])

    def test_pedido_novo_no_lugar_do_que_venceu_dormindo(self):
        self.pedir("Velho")
        agora = time.time()
        with mock.patch.object(confirmacao.time, "time", lambda: agora + 120):
            self.assertEqual(self.pedir("Novo")["situacao"], "esperando_confirmacao")
            self.assertEqual(confirmacao.titulo_pendente(), "Novo")
        self.assertEqual([t if t == "some" else t[0] for t in self.tela], ["Velho", "some", "Novo"])

    def test_espera_o_aviso_anterior_sumir(self):
        """Um pedido feito no instante em que o anterior sai da tela não some junto com ele."""
        saindo, segue = threading.Event(), threading.Event()
        self.addCleanup(segue.set)

        def esconder():
            saindo.set()
            segue.wait(1)
            self.tela.append("some")
        confirmacao.ligar(lambda t, d: self.tela.append(t), esconder, self.log.append)
        self.pedir("Primeiro")
        threading.Thread(target=confirmacao.responder, args=(False,), daemon=True).start()
        self.assertTrue(saindo.wait(2))
        respostas = []
        segundo = threading.Thread(target=lambda: respostas.append(self.pedir("Segundo")["situacao"]))
        segundo.start()
        time.sleep(0.05)
        self.assertEqual(self.tela, ["Primeiro"])
        segue.set()
        segundo.join(2)
        self.assertEqual(respostas, ["esperando_confirmacao"])
        self.assertEqual(self.tela, ["Primeiro", "some", "Segundo"])


class Exige(unittest.TestCase):
    def ler(self, **kw):
        return mock.patch.object(ajustes, "carregar", **kw)

    def test_le_a_escolha(self):
        with self.ler(return_value={"confirmar": {"codigo": True, "mensagens": False}}):
            self.assertTrue(confirmacao.exige("codigo"))
            self.assertFalse(confirmacao.exige("mensagens"))
            self.assertFalse(confirmacao.exige("outro"))
        with self.ler(return_value={}):
            self.assertFalse(confirmacao.exige("codigo"))

    def test_ajustes_ilegiveis_perguntam(self):
        with self.ler(side_effect=ajustes.Ilegivel("cortado")):
            self.assertTrue(confirmacao.exige("codigo"))


if __name__ == "__main__":
    unittest.main()
