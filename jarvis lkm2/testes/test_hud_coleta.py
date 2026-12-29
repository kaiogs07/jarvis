"""O que a coleta do HUD busca a cada oito segundos (jarvis/interface/camada.py)."""

import unittest
from unittest import mock

from jarvis.interface import camada


class Clima(unittest.TestCase):
    def setUp(self):
        self.camada = camada.Camada.__new__(camada.Camada)      # sem janela nem relógio: só a coleta
        self.hora = 1000.0
        self.lingua = "Portuguese"
        self.agora = mock.Mock(side_effect=lambda: {"ok": True, "vez": self.agora.call_count})
        for alvo, novo in (("jarvis.rotina.clima.agora", self.agora), ("jarvis.texto.nome", lambda: self.lingua),
                           ("jarvis.interface.camada.time.monotonic", lambda: self.hora)):
            troca = mock.patch(alvo, novo)
            troca.start()
            self.addCleanup(troca.stop)

    def test_guarda_por_cinco_minutos(self):
        self.assertEqual(self.camada._clima()["vez"], 1)
        self.hora += 299
        self.assertEqual(self.camada._clima()["vez"], 1)
        self.hora += 2
        self.assertEqual(self.camada._clima()["vez"], 2)

    def test_falha_tenta_de_novo_na_volta_seguinte(self):
        self.agora.side_effect = [{"ok": False}, {"ok": True}]
        self.assertFalse(self.camada._clima()["ok"])
        self.hora += 8
        self.assertTrue(self.camada._clima()["ok"])

    def test_outro_idioma_busca_o_texto_de_novo(self):
        self.camada._clima()
        self.lingua = "English"
        self.assertEqual(self.camada._clima()["vez"], 2)


if __name__ == "__main__":
    unittest.main()
