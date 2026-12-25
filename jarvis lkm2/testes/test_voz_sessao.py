"""O que é da casa: bom dia, janela, painéis e privacidade."""

import unittest
from unittest import mock

from jarvis import ajustes, parte
from jarvis.nucleo import palavra
from jarvis.rotina import bomdia
from jarvis.voz import sessao
from testes import so_com
from testes.voz_de_mentira import Caso, Detector, Janela, bloco, fim, legenda, no_laco, ouvido, voz

CENA = {"fala": "Bom dia, Nina. Hoje há duas reuniões.", "prioridade": "Reunião", "linhas": []}


class Casa(Caso):
    def setUp(self):
        super().setUp()
        self.ja_foi = False
        self.agiu = []
        self.trocar(bomdia, "apresentar", mock.Mock(return_value=dict(CENA)))
        self.trocar(bomdia, "ja_foi_hoje", lambda: self.ja_foi)
        self.trocar(bomdia, "marcar_hoje", mock.Mock())
        self.trocar(bomdia, "agir", self.agiu.append)
        self.trocar(sessao, "na_interface", mock.Mock())        # os filtros da janela são do Qt
        self.liberado = mock.Mock(return_value=True)
        self.trocar(sessao, "liberado", self.liberado)
        self.tela._win = Janela()

    def criar(self):
        motor = sessao.Sessao(self.tela)
        motor._bom_dia.join(5)
        return motor


class BomDia(Casa):
    @no_laco
    async def test_na_abertura_ele_diz_o_texto_exato_uma_vez(self):
        conexao = await self.ligar()
        await self.passar(1)
        self.assertEqual(len(conexao.textos), 1)
        self.assertTrue(conexao.textos[0][0].endswith(CENA["fala"]))
        bomdia.marcar_hoje.assert_called_once()
        self.assertEqual((self.tela.vezes("mostrar_briefing"), self.tela.vezes("trilha", "briefing")), (1, 1))
        conexao.cai()
        await self.nova_conexao(2)
        await self.passar(1)
        self.assertEqual(self.conexao.textos, [])

    @no_laco
    async def test_ja_dado_hoje_nao_repete(self):
        self.ja_foi = True
        conexao = await self.ligar()
        await self.passar(1)
        self.assertEqual(conexao.textos, [])
        self.assertTrue(self.tela.tem_linha("já foi dado"))

    @no_laco
    async def test_pedido_em_voz_cala_a_resposta_do_modelo_e_diz_o_briefing(self):
        self.ja_foi = True
        conexao = await self.ligar()
        await self.dizer(voz(4800), ouvido("bom dia"))
        await self.ate(lambda: conexao.textos)
        await self.dizer(fim())
        await self.passar(1)
        tocado = len(self.placa.tocado())
        self.assertLessEqual(tocado, 4800)
        await self.dizer(voz(9600), legenda(CENA["fala"]), fim())
        await self.passar(1)
        self.assertEqual(len(self.placa.tocado()), tocado + 9600)
        self.assertEqual(len(conexao.textos), 1)            # a mesma saudação chega duas vezes e vale uma
        self.assertEqual(self.agiu, [CENA])                 # o Obsidian abre no fim da fala

    @no_laco
    async def test_digitado(self):
        self.ja_foi = True
        conexao = await self.ligar()
        self.tela.on_text_command("Boa noite, Jarvis")
        await self.ate(lambda: conexao.textos)
        self.assertEqual(bomdia.apresentar.call_args.kwargs, {"abrir_obsidian": True, "saudacao": "Boa noite"})

    def test_frase_longa_e_conversa(self):
        self.assertEqual(sessao._pedido_bom_dia("Bom dia!"), "Bom dia")
        self.assertEqual(sessao._pedido_bom_dia("ele me disse bom dia e depois foi embora sem falar mais nada"), "")
        self.assertEqual(sessao._pedido_bom_dia("abre o Figma"), "")


class AJanela(Casa):
    @no_laco
    async def test_fechar_cala_e_abrir_acorda(self):
        self.ja_foi = True
        await self.ligar()
        await self.dizer(voz(48_000))
        self.motor._ao_esconder()
        self.assertFalse(self.motor.atendendo or self.motor.falando)
        self.assertEqual(self.tela.estados[-1], "SLEEPING")
        self.assertTrue(self.tela.tem_linha("Janela fechada. Parei de falar."))
        self.motor._ao_mostrar()
        self.assertTrue(self.motor.atendendo)

    @no_laco
    async def test_janela_que_cedeu_o_lugar_continua_ouvindo(self):
        self.ja_foi = True
        await self.ligar()
        self.tela._win._cedeu = True
        self.motor._ao_esconder()
        self.assertTrue(self.motor.atendendo)

    @no_laco
    async def test_virou_ilha_por_dormir_ainda_ouve_a_palavra(self):
        self.ja_foi = True
        ajustes.salvar({"wake": True})
        palavra.pronto.return_value = True
        await self.ligar()
        self.tela._win._ilha = object()
        self.motor.dormir()
        await self.passar(1.5)
        self.motor._ao_esconder()
        self.assertTrue(self.motor.recolhida)
        self.placa.microfone.entrega(bloco())
        self.assertEqual(self.motor.detector.blocos, 1)
        self.motor.detector.ouviu()
        self.assertEqual(self.tela.vezes("abrir_janela"), 1)

    def test_sem_modelo_da_palavra_segue_ouvindo_direto(self):
        self.ja_foi = True
        ajustes.salvar({"wake": True})
        self.trocar(Detector, "iniciar", lambda _detector: False)
        motor = self.montar()
        palavra.instalar.assert_called_once()
        self.assertTrue(motor.acordado)
        self.assertFalse(motor.estado_da_palavra()["enabled"])
        self.assertTrue(self.tela.tem_linha("ainda não tem modelo local"))
        self.assertTrue(ajustes.carregar()["wake"])         # a escolha do usuário não muda


class Privacidade(Casa):
    @no_laco
    async def test_envio_desligado_avisa_uma_vez_e_vale_para_o_celular(self):
        self.ja_foi = True
        ajustes.salvar({"privacidade": {"audio_nuvem": False}})
        conexao = await self.ligar()
        for _ in range(5):
            self.placa.microfone.entrega(bloco())
        if self.celular:
            self.celular.audio_celular.put_nowait({"data": b"\1\0", "mime_type": "audio/pcm"})
        await self.passar(0.1)
        self.assertEqual(conexao.sons, [])
        self.assertEqual(sum("não entra na conversa" in linha for linha in self.tela.linhas), 1)
        ajustes.salvar({"privacidade": {"audio_nuvem": True}})
        await self.passar(1.1)
        self.placa.microfone.entrega(bloco())
        await self.passar(0.1)
        self.assertEqual(len(conexao.sons), 1)

    @no_laco
    async def test_trava_de_rosto_vale_so_para_o_computador(self):
        self.ja_foi = True
        ajustes.salvar({"face_lock": True})
        self.liberado.return_value = False
        await self.ligar()
        self.assertFalse(self.motor.pode_ouvir())
        self.assertTrue(self.motor.pode_ouvir("celular"))


@so_com("paineis.servico")
class Paineis(Casa):
    @no_laco
    async def test_botao_pede_e_selecao_so_informa(self):
        estado, servico = parte("paineis.estado"), parte("paineis.servico")
        self.ja_foi = True
        self.trocar(servico, "disponivel", lambda: True)
        self.trocar(estado, "ao_mudar", mock.Mock())
        self.trocar(servico, "ao_agir", mock.Mock())
        self.trocar(estado, "contexto", lambda: "[PAINÉIS ABERTOS NO DESKTOP]\nClima")
        conexao = await self.ligar()
        botao = servico.ao_agir.call_args.args[0]
        self.assertTrue(botao(mock.Mock(titulo="Clima"), "previsão de amanhã"))
        self.motor._contar_paineis()
        self.motor._contar_paineis()
        await self.passar()
        self.assertEqual([responder for _t, responder in conexao.textos], [True, False])
        self.assertIn('[No painel "Clima" o usuário pediu]: previsão de amanhã', conexao.textos[0][0])


if __name__ == "__main__":
    unittest.main()
