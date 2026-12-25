"""O microfone e a caixa da voz (specs 13, seção 9.2)."""

import asyncio
import unittest
from unittest import mock

import numpy as np

from jarvis.nucleo import preferencias
from jarvis.voz.som import Situacao, destino_do_bloco
from testes.voz_de_mentira import Caso, bloco, fim, legenda, no_laco, tom, voz


class Destino(unittest.TestCase):
    def test_cada_linha_da_tabela(self):
        def nao():
            return False

        def sim():
            return True
        for situacao, destino in (
                (Situacao(janela=False), "palmas"),
                (Situacao(janela=False, calado=True, falando=True), "palmas"),
                (Situacao(janela=False, recolhida=True, calado=True), "palmas e palavra"),
                (Situacao(janela=False, recolhida=True, falando=True), "palmas"),
                (Situacao(falando=True), "eco"),
                (Situacao(calado=True), "palavra"),
                (Situacao(calado=True, cauda=True), "nada"),
                (Situacao(pode_ouvir=nao), "nada"),
                (Situacao(cauda=True, do_usuario=nao), "nada"),
                (Situacao(cauda=True, do_usuario=sim), "envio"),
                (Situacao(cauda=True, do_usuario=sim, tecla_solta=True), "nada"),
                (Situacao(tecla_solta=True), "nada"),
                (Situacao(celular=True), "nada"),
                (Situacao(), "envio")):
            with self.subTest(situacao=situacao):
                self.assertEqual(destino_do_bloco(situacao), destino)

    def test_calado_nao_pergunta_da_privacidade_nem_do_eco(self):
        pergunta = mock.Mock(return_value=True)
        destino_do_bloco(Situacao(calado=True, pode_ouvir=pergunta, do_usuario=pergunta))
        pergunta.assert_not_called()


class Microfone(Caso):
    async def falar(self, valor=1000, vezes=1):
        for _ in range(vezes):
            self.placa.microfone.entrega(bloco(valor))
        await self.passar()

    @no_laco
    async def test_o_som_vai_com_a_taxa_e_sobrevive_ao_buffer_reaproveitado(self):
        conexao = await self.ligar()
        som = bloco(1234)
        self.placa.microfone.entrega(som)
        som[:] = 0
        await self.passar()
        self.assertEqual(conexao.sons[0].mime_type, "audio/pcm;rate=16000")
        self.assertEqual(conexao.sons[0].data, bloco(1234).tobytes())
        self.assertEqual(self.tela.vezes("set_audio_level"), 1)

    @no_laco
    async def test_janela_fechada_so_ouve_palmas(self):
        conexao = await self.ligar()
        self.motor._janela_aberta = False
        await self.falar()
        self.assertEqual((self.motor.palmas.blocos, self.motor.detector.blocos, conexao.sons), (1, 0, []))

    @no_laco
    async def test_mudo_so_ouve_a_palavra_e_na_cauda_nem_ela(self):
        conexao = await self.ligar()
        self.tela.muted = True
        await self.falar()
        self.assertEqual((self.motor.detector.blocos, conexao.sons), (1, []))
        self.motor.som.marcar_fala(False)
        await self.falar()
        self.assertEqual((self.motor.detector.blocos, conexao.sons), (1, []))

    @no_laco
    async def test_na_cauda_a_guarda_de_eco_decide(self):
        conexao = await self.ligar()
        guarda = mock.Mock(return_value=False)
        with mock.patch.object(self.motor.som.eco, "e_voz_do_usuario", guarda):
            self.motor.som.marcar_fala(False)
            await self.falar()
            self.assertEqual(conexao.sons, [])
            guarda.return_value = True
            await self.falar(vezes=3)
        self.assertEqual(len(conexao.sons), 3)
        self.assertEqual(guarda.call_count, 2)          # reconhecido o usuário, não pergunta mais

    @no_laco
    async def test_falando_nada_sobe_mas_a_guarda_aprende(self):
        conexao = await self.ligar()
        self.motor.definir_fala(True)
        with mock.patch.object(self.motor.som.eco, "e_voz_do_usuario") as guarda:
            await self.falar()
        guarda.assert_called_once()
        self.assertEqual((conexao.sons, self.motor.detector.blocos), ([], 0))

    @no_laco
    async def test_segurar_para_falar(self):
        conexao = await self.ligar()
        self.assertEqual(self.tela.on_push_to_talk(True), "window")
        self.assertTrue(self.tela.tem_linha("Ctrl+Espaço"))
        await self.falar()
        self.assertEqual(conexao.sons, [])
        self.tela.ptt_hold(True)
        await self.falar()
        self.assertEqual(len(conexao.sons), 1)
        antes = list(self.tela.estados)
        self.tela.ptt_hold(False)
        await self.falar()
        self.assertEqual(len(conexao.sons), 1)
        self.assertEqual(self.tela.estados, antes)      # soltar a tecla não pinta "em espera"
        self.assertEqual(self.tela.on_push_to_talk(False), "off")
        await self.falar()
        self.assertEqual(len(conexao.sons), 2)

    @no_laco
    async def test_sem_permissao_de_ouvir_nada_entra_na_fila(self):
        conexao = await self.ligar()
        with mock.patch.object(self.motor, "pode_ouvir", return_value=False):
            await self.falar(vezes=5)
        self.assertEqual(conexao.sons, [])

    @no_laco
    async def test_fila_cheia_perde_o_mais_antigo(self):
        await self.ligar()
        for i in range(250):
            self.motor.som.enfileirar(bytes([i]))
        fila = self.motor.som.fila_do_microfone
        self.assertEqual((fila.qsize(), fila.get_nowait()["data"], fila._queue[-1]["data"]), (200, bytes([50]), bytes([249])))

    @no_laco
    async def test_erro_no_microfone_e_dito_uma_vez_e_nao_sobe(self):
        await self.ligar()
        with mock.patch.object(self.motor.palmas, "feed", side_effect=ValueError("x")):
            self.motor._janela_aberta = False
            await self.falar(vezes=4)
        self.assertEqual(self.console.getvalue().count("erro ao tratar o som"), 1)


class Aparelhos(Caso):
    @no_laco
    async def test_escolhido_que_sumiu_ou_nao_abre_cai_no_padrao(self):
        preferencias.definir_microfone("Microfone USB")         # não existe mais
        preferencias.definir_alto_falante("Caixa Bluetooth")    # existe e não abre
        self.aparelhos["Caixa Bluetooth"] = 7
        self.placa.recusa.add(("output", 7))
        await self.ligar()
        self.assertTrue(self.tela.tem_linha("microfone Microfone USB não está disponível"))
        self.assertTrue(self.tela.tem_linha("alto-falante Caixa Bluetooth não está disponível"))
        self.assertIsNone(self.placa.microfone.opcoes["device"])
        self.assertIsNone(self.placa.caixa.opcoes["device"])

    @no_laco
    async def test_escolhido_que_existe_e_usado_sem_aviso(self):
        preferencias.definir_microfone("Microfone USB")
        self.aparelhos["Microfone USB"] = 3
        await self.ligar()
        self.assertEqual(self.placa.microfone.opcoes["device"], 3)
        self.assertFalse(self.tela.tem_linha("não está disponível"))

    @no_laco
    async def test_sem_caixa_nenhuma_avisa_e_tenta_de_novo(self):
        self.placa.recusa.add(("output", None))
        self.montar()
        self.tarefa = asyncio.create_task(self.motor.run())
        await self.ate(lambda: self.tela.tem_linha("Não encontrei nenhum alto-falante"))
        self.placa.recusa.clear()
        await self.nova_conexao(2)
        self.assertEqual(self.gemini.esperas(), [3])

    @no_laco
    async def test_microfone_tirado_no_meio_do_uso_reabre(self):
        conexao = await self.ligar()
        velho = self.placa.microfone
        velho.active = False
        await self.passar(3)
        self.assertIsNot(self.placa.microfone, velho)
        self.assertTrue(velho.fechado)
        self.assertEqual(sum("O microfone parou" in linha for linha in self.tela.linhas), 1)
        self.assertIs(self.conexao, conexao)            # a conversa nem percebe
        self.placa.microfone.entrega(bloco())
        await self.passar()
        self.assertEqual(len(conexao.sons), 1)


class Caixa(Caso):
    @no_laco
    async def test_corta_em_pedacos_e_toca_tudo(self):
        await self.ligar()
        som = tom(10_000)
        await self.dizer(voz(som), fim())
        await self.passar(1)
        self.assertEqual(self.placa.tocado(), som)
        self.assertLessEqual(max(len(e) for e in self.placa.caixa.escritas), 9600)

    @no_laco
    async def test_cada_lote_comeca_onde_o_anterior_acaba(self):
        await self.ligar()
        await self.dizer(voz(19_200), fim())
        await self.passar(1)
        instantes = [c[3] for c in self.tela.chamadas if c[0] == "push_visemes"]
        self.assertEqual(len(instantes), 2)
        self.assertAlmostEqual(instantes[1] - instantes[0], 9600 / 2 / 24_000, places=3)

    @no_laco
    async def test_uma_fala_um_comeco_e_um_fim(self):
        await self.ligar()
        await self.dizer(voz(96_000), legenda("Bom dia"), fim())
        await self.passar(5)
        self.assertEqual(self.tela.estados.count("SPEAKING"), 1)
        self.assertEqual((self.tela.vezes("trilha", "falar"), self.tela.vezes("trilha", "calar")), (1, 1))
        self.assertEqual(self.tela.estados[-1], "LISTENING")

    @no_laco
    async def test_turno_fechado_acaba_logo_e_deixa_a_cauda_da_placa(self):
        await self.ligar()
        await self.dizer(voz(9600), fim())
        await self.ate(lambda: self.tela.vezes("trilha", "calar"))
        self.assertAlmostEqual(self.motor.som._cauda_ate - self.laco.time(), 0.1 + 0.25, delta=0.05)

    @no_laco
    async def test_turno_aberto_espera_quatro_segundos(self):
        await self.ligar()
        await self.dizer(voz(9600))
        await self.ate(lambda: self.motor.falando)
        parou = self.laco.time()
        await self.passar(3.5)
        self.assertTrue(self.motor.falando)
        await self.ate(lambda: not self.motor.falando)
        self.assertAlmostEqual(self.laco.time() - parou, 4.0, delta=0.5)
        self.assertAlmostEqual(self.motor.som._cauda_ate - self.laco.time(), 0.1 + 0.25 + 0.6, delta=0.05)

    @no_laco
    async def test_latencia_absurda_vira_a_de_costume(self):
        for informada in (0, 3.0):
            self.placa.latencia = informada
            await self.ligar() if self.tarefa is None else self.tela.on_audio_device_change()
            await self.passar(1)
            self.assertEqual(self.motor.som._latencia, 0.20)

    @no_laco
    async def test_o_eco_recebe_o_maior_nivel_do_lote(self):
        await self.ligar()
        with mock.patch.object(self.motor.som.eco, "tocou") as tocou, \
                mock.patch("jarvis.nucleo.visemas.analisar", return_value=[(0.2, 0, 0), (0.9, 0, 0), (0.1, 0, 0)]):
            await self.dizer(voz(9600), fim())
            await self.passar(1)
        self.assertEqual(tocou.call_args.args[1:], (24_000, 0.9))

    @no_laco
    async def test_lote_curto_vai_como_nivel(self):
        await self.ligar()
        self.tela.chamadas.clear()
        curto = np.full(120, 8000, dtype=np.int16).tobytes()
        with mock.patch.object(self.motor.som.eco, "tocou") as tocou:
            await self.dizer(voz(curto), fim())
            await self.passar(1)
        self.assertEqual((self.tela.vezes("push_visemes"), self.tela.vezes("set_audio_level")), (0, 1))
        self.assertGreater(tocou.call_args.args[2], 0)

    @no_laco
    async def test_caixa_que_recusa_o_som_reabre_sem_derrubar_a_conversa(self):
        conexao = await self.ligar()
        velha = self.placa.caixa
        with mock.patch.object(velha, "write", side_effect=OSError("sumiu")):
            await self.dizer(voz(9600))
            await self.passar(1)
        self.assertIsNot(self.placa.caixa, velha)
        self.assertIs(self.conexao, conexao)
        self.assertTrue(self.tela.tem_linha("O alto-falante parou"))


if __name__ == "__main__":
    unittest.main()
