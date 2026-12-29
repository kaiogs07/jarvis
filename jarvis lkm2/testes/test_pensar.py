"""A pergunta que a voz leva ao cérebro escolhido: quem responde, o que ele recebe e o que acontece se ele falha."""

import json
from unittest import mock

from jarvis.ferramentas import pensar
from jarvis.voz import conversa
from testes.voz_de_mentira import Caso


class Pensar(Caso):
    def setUp(self):
        super().setUp()
        self.conta = {"provedor": "google", "modelo": "gemini-3.8-flash", "chave": "chave-de-teste"}
        self.trocar(pensar, "credencial", lambda: self.conta)
        self.trocar(pensar, "_antes", lambda: [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "olá"}])
        self.trocar(pensar, "_instrucao", lambda pergunta: "instrução")

    def pedir(self, pergunta="por que o céu é azul?"):
        return json.loads(pensar.ferramenta({"pergunta": pergunta}))

    def test_responde_o_modelo_escolhido_com_a_conversa(self):
        with mock.patch.object(pensar.ia, "so_deste", return_value="Por causa do ar.") as gemini:
            self.assertEqual(self.pedir(), {"ok": True, "detalhe": "Por causa do ar.", "modelo": "gemini-3.8-flash"})
        modelo, falas, config, _prazo, chave = gemini.call_args.args
        self.assertEqual((modelo, chave), ("gemini-3.8-flash", "chave-de-teste"))
        self.assertEqual([f["role"] for f in falas], ["user", "model", "user"])
        self.assertEqual(config["thinking_config"], {"thinking_level": "low"})

    def test_a_familia_antiga_vai_sem_nivel(self):
        self.conta["modelo"] = "gemini-2.5-flash"
        with mock.patch.object(pensar.ia, "so_deste", return_value="x") as gemini:
            self.pedir()
        self.assertNotIn("thinking_config", gemini.call_args.args[2])

    def test_os_outros_fabricantes(self):
        for provedor, modelo, enviado, resposta in (
                ("openai", "gpt-6-sol", "gpt-6-sol", {"choices": [{"message": {"content": " sim "}}]}),
                ("openrouter", "openrouter/x/y", "x/y", {"choices": [{"message": {"content": "sim"}}]}),
                ("anthropic", "claude-x", "claude-x", {"content": [{"type": "text", "text": "sim"}]})):
            self.conta.update(provedor=provedor, modelo=modelo)
            with self.subTest(provedor), mock.patch.object(pensar, "_enviar", return_value=resposta) as enviar:
                self.assertEqual(self.pedir()["detalhe"], "sim")
                self.assertEqual((enviar.call_args.args[0], enviar.call_args.args[2]["model"]), (provedor, enviado))

    def test_se_ele_falha_a_voz_responde_sozinha(self):
        with mock.patch.object(pensar.ia, "so_deste", side_effect=RuntimeError("429 RESOURCE_EXHAUSTED quota")):
            feito = self.pedir()
        self.assertFalse(feito["ok"])
        self.assertIn("a cota dele acabou", feito["detalhe"])
        self.assertIn("Responda você mesmo", feito["detalhe"])
        self.conta["chave"] = ""
        self.assertIn("sem chave", self.pedir()["detalhe"])

    def test_falas_seguidas_da_mesma_pessoa_viram_uma(self):
        falas = [{"role": "user", "content": "a"}, {"role": "user", "content": "b"}, {"role": "assistant", "content": "c"}]
        self.assertEqual([f["content"] for f in pensar._alternadas(falas)], ["a\nb", "c"])

    def test_a_voz_sabe_os_nomes_dos_modelos(self):
        texto = conversa._quem_pensa(self.montar())
        self.assertNotIn("models/", texto)
        self.assertNotIn("chame pensar", texto)                 # sem a ferramenta na lista, não se fala dela
        with mock.patch.object(self.motor.registro, "declaracoes", return_value=[{"name": "pensar"}]):
            texto = conversa._quem_pensa(self.motor)
            self.assertIn("chame pensar", texto)
            self.assertIn("gemini-3.8-flash", texto)
            self.conta["chave"] = ""
            self.assertNotIn("chame pensar", conversa._quem_pensa(self.motor))


if __name__ == "__main__":
    import unittest
    unittest.main()
