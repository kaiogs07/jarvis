"""Os lembretes por hora, e o que ele responde sem a parte das situações."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from jarvis import lembretes


class Caso(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.falas = []
        for nome, valor in (("ARQUIVO", Path(tmp.name) / "lembretes.json"), ("iniciar", lambda: None),
                            ("_falar", lambda instrucao: self.falas.append(instrucao) or True), ("_avisar", None)):
            ajuste = mock.patch.object(lembretes, nome, valor)
            ajuste.start()
            self.addCleanup(ajuste.stop)

    def pedir(self, **p):
        return json.loads(lembretes.ferramenta(p))

    def test_dispara_na_hora_uma_vez(self):
        self.assertTrue(self.pedir(acao="criar", texto="tomar  água", minutos=10)["ok"])
        lembretes._verificar()
        self.assertEqual(self.falas, [])
        depois = datetime.now() + timedelta(minutes=11)
        with mock.patch.object(lembretes, "datetime", mock.Mock(wraps=datetime, now=lambda: depois)), \
                mock.patch("builtins.print"):
            lembretes._verificar()
            lembretes._verificar()
        self.assertEqual(len(self.falas), 1)
        self.assertIn("tomar água", self.falas[0])
        self.assertEqual(self.pedir(acao="listar")["itens"], [])

    def test_recusa_o_que_nao_da(self):
        ontem = (datetime.now() - timedelta(days=1)).isoformat(timespec="minutes")
        for p in ({"texto": ""}, {"texto": "x"}, {"texto": "x", "quando": ontem}, {"texto": "x", "quando": "amanhã"},
                  {"texto": "x", "minutos": "dez"}, {"texto": "x", "gatilho": "chover"}):
            with self.subTest(p=p):
                self.assertFalse(self.pedir(acao="criar", **p)["ok"])

    def test_cancelar_por_palavras(self):
        self.pedir(acao="criar", texto="ligar para o João", minutos=5)
        self.pedir(acao="criar", texto="ligar para a Ana", minutos=5)
        self.assertFalse(self.pedir(acao="cancelar", alvo="ligar")["ok"])
        self.assertTrue(self.pedir(acao="cancelar", alvo="joao")["ok"])
        self.assertEqual([i["texto"] for i in self.pedir(acao="listar")["itens"]], ["ligar para a Ana"])

    def test_sem_a_parte_paga_so_por_hora(self):
        with mock.patch.object(lembretes, "parte", lambda nome: None):
            r = self.pedir(acao="criar", texto="responder", gatilho="abrir", programa="Gmail")
            self.assertFalse(r["ok"])
            self.assertIn("versão completa", r["detalhe"])
            # Um lembrete por situação guardado antes não quebra os outros, e some quando vence.
            lembretes._gravar([{"id": "a", "texto": "x", "gatilho": "abrir", "criado": datetime.now().isoformat()}])
            lembretes._verificar()
        self.assertEqual((len(lembretes.listar()), self.falas), (1, []))


if __name__ == "__main__":
    unittest.main()
