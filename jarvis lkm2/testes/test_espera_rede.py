"""Pedido vindo do outro computador: volta o resultado, não o "vou listar"."""

import asyncio
import unittest
from unittest import mock

from jarvis.voz import espera_rede
from jarvis.voz.espera_rede import EsperaRede, promete


class Espera(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        for nome, valor in (("ASSENTAR", 0.05), ("PROMESSA", 0.4)):
            p = mock.patch.object(espera_rede, nome, valor)
            p.start()
            self.addCleanup(p.stop)

    def nova(self):
        return EsperaRede(asyncio.get_running_loop())

    async def test_resposta_simples(self):
        e = self.nova()
        e.turno("São dez horas.")
        self.assertEqual(await e.resposta(1), "São dez horas.")

    async def test_anuncio_em_turno_proprio_e_depois_o_resultado(self):
        e = self.nova()
        e.turno("Vou listar os arquivos agora.")
        await asyncio.sleep(0.15)                      # o modelo demora a chamar a ferramenta
        self.assertTrue(e.aberta())
        e.ferramenta_comecou()
        await asyncio.sleep(0.15)
        e.ferramenta_terminou()
        e.turno("Há três arquivos: a, b e c.")
        self.assertEqual(await e.resposta(1), "Há três arquivos: a, b e c.")

    async def test_anuncio_no_mesmo_turno_da_ferramenta(self):
        # O fim do turno do anúncio só é lido depois que a ferramenta terminou.
        e = self.nova()
        e.ferramenta_comecou("Vou verificar.")
        e.ferramenta_terminou()
        e.turno("Vou verificar.")
        await asyncio.sleep(0.15)
        self.assertTrue(e.aberta())
        e.turno("O Premiere está na frente.")
        self.assertEqual(await e.resposta(1), "O Premiere está na frente.")

    async def test_anuncio_e_resultado_no_mesmo_turno(self):
        e = self.nova()
        e.ferramenta_comecou("Vou verificar.")
        e.ferramenta_terminou()
        e.turno("Vou verificar. O Premiere está na frente.")
        self.assertEqual(await e.resposta(1), "O Premiere está na frente.")

    async def test_duas_ferramentas_seguidas(self):
        e = self.nova()
        e.ferramenta_comecou()
        e.ferramenta_terminou()
        e.turno("Achei a pasta, vou abrir.")
        e.ferramenta_comecou()
        await asyncio.sleep(0.15)
        self.assertTrue(e.aberta())
        e.ferramenta_terminou()
        e.turno("Pasta aberta.")
        self.assertEqual(await e.resposta(1), "Pasta aberta.")

    async def test_promessa_sem_ferramenta_acaba_voltando(self):
        e = self.nova()
        e.turno("Vou ver isso.")
        self.assertEqual(await e.resposta(2), "Vou ver isso.")

    async def test_ferramenta_demorada_nao_fecha(self):
        e = self.nova()
        e.ferramenta_comecou("Um momento.")
        e.turno("Um momento.")
        self.assertIn("ainda estou fazendo", await e.resposta(0.2))

    async def test_sem_resposta_diz_o_que_sabe(self):
        self.assertIn("ainda não terminei", await self.nova().resposta(0.05))
        e = self.nova()
        e.ferramenta_comecou()
        e.ferramenta_terminou()
        self.assertIn("não veio", await e.resposta(0.05))

    async def test_turno_depois_de_fechada_nao_quebra(self):
        e = self.nova()
        e.turno("Pronto.")
        await e.resposta(1)
        e.turno("Outra conversa.")
        e.ferramenta_comecou()

    def test_promessas(self):
        for t in ("Vou listar os arquivos da sua área de trabalho agora, nina.", "Certo, vou verificar.",
                  "Um momento, senhor.", "Já vou abrir."):
            self.assertTrue(promete(t), t)
        for t in ("A pasta tem três vídeos.", "O volume está em 30.", "Voltei a música.", "Abri o Figma."):
            self.assertFalse(promete(t), t)


if __name__ == "__main__":
    unittest.main()
