"""A lista do "desfaz isso"."""

import json
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis.nucleo import desfazer  # noqa: E402


class Desfazer(unittest.TestCase):
    def setUp(self):
        desfazer.limpar()
        self.addCleanup(desfazer.limpar)
        self.feitos = []

    def guardar(self, rotulo, frase=""):
        desfazer.registrar(rotulo, lambda: self.feitos.append(rotulo) or frase)

    def ultimo(self):
        return json.loads(desfazer.desfazer_ultimo())

    def test_lista_vazia(self):
        self.assertFalse(self.ultimo()["ok"])
        self.assertEqual(desfazer.historico(), [])

    def test_reverte_so_a_mais_recente(self):
        self.guardar("A")
        self.guardar("B", "Voltou para Documentos.")
        resposta = self.ultimo()
        self.assertTrue(resposta["ok"])
        self.assertEqual(resposta["detalhe"], "Desfeito: B. Voltou para Documentos.")
        self.assertEqual(self.feitos, ["B"])
        self.assertEqual(desfazer.historico(), ["A"])

    def test_ficam_as_dez_ultimas(self):
        for i in range(12):
            self.guardar(str(i))
        self.assertEqual(desfazer.historico(), [str(i) for i in range(11, 1, -1)])
        with mock.patch.object(desfazer, "LIMITE", 2):
            self.guardar("nova")
        self.assertEqual(desfazer.historico(), ["nova", "11"])

    def test_falha_diz_o_motivo_e_nao_volta_para_a_lista(self):
        def falha():
            raise RuntimeError("a pasta já não está vazia " + "x" * 500)
        self.guardar("antes")
        desfazer.registrar("criei a pasta", falha)
        resposta = self.ultimo()
        self.assertFalse(resposta["ok"])
        self.assertIn("criei a pasta", resposta["detalhe"])
        self.assertIn("já não está vazia", resposta["detalhe"])
        self.assertLess(len(resposta["detalhe"]), 260)
        self.assertEqual(desfazer.historico(), ["antes"])

    def test_sys_exit_na_reversao(self):
        desfazer.registrar("x", sys.exit)
        self.assertFalse(self.ultimo()["ok"])

    def test_registrar_nunca_levanta_erro(self):
        desfazer.registrar("x", None)
        self.assertEqual(desfazer.historico(), [])
        for rotulo in ("a" * 300, "duas\nlinhas", "", None):
            desfazer.registrar(rotulo, lambda: "")
        vazio, nulo = desfazer.historico()[:2]
        self.assertTrue(vazio and nulo)
        self.assertEqual(desfazer.historico()[2:], ["duas linhas", "a" * 120])

    def test_reversao_que_registra_nao_trava(self):
        desfazer.registrar("x", lambda: self.guardar("de dentro"))
        t = threading.Thread(target=desfazer.desfazer_ultimo, daemon=True)
        t.start()
        t.join(2)
        self.assertFalse(t.is_alive())

    def test_dois_pedidos_juntos_pegam_entradas_diferentes(self):
        barreira = threading.Barrier(2, timeout=2)

        def reverter(rotulo):
            barreira.wait()
            self.feitos.append(rotulo)
        for rotulo in ("A", "B"):
            desfazer.registrar(rotulo, lambda r=rotulo: reverter(r))
        threads = [threading.Thread(target=desfazer.desfazer_ultimo) for _ in range(2)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(self.feitos), ["A", "B"])


if __name__ == "__main__":
    unittest.main()
