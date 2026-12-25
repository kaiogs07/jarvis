"""A conexão da voz: abrir, cair, reconectar e recusar (specs 13, seção 9.1)."""

import asyncio
import unittest
from unittest import mock

from jarvis import ajustes, parte
from jarvis.nucleo import preferencias
from jarvis.voz import conversa
from jarvis.voz.conversa import classificar
from jarvis.voz.ligacao import MODELO_RESERVA
from testes import so_com
from testes.voz_de_mentira import (ARGUMENTO, CHAVE, CHAVE_RECUSADA, CODIGO_RECUSADO, COTA, Caso, ErroDaApi, Janela,
                                   codigo, fim, legenda, no_laco, sem_internet, vai_fechar, voz)

ESCOLHIDO = "models/gemini-3.8-live"


class Configuracao(Caso):
    @no_laco
    async def test_primeira_conexao_com_tudo_padrao(self):
        await self.ligar()
        tentativa = self.gemini.tentativas[0]
        config = tentativa.config
        self.assertEqual((tentativa.modelo, tentativa.chave, tentativa.versao), (ESCOLHIDO, CHAVE, "v1alpha"))
        self.assertEqual([m.value for m in config.response_modalities], ["AUDIO"])
        self.assertIsNotNone(config.input_audio_transcription)
        self.assertIsNotNone(config.output_audio_transcription)
        self.assertIsNone(config.session_resumption.handle)
        self.assertIsNotNone(config.context_window_compression.sliding_window)
        self.assertEqual(config.speech_config.voice_config.prebuilt_voice_config.voice_name, "Charon")
        self.assertTrue(config.proactivity.proactive_audio)
        self.assertEqual(config.media_resolution.value, "MEDIA_RESOLUTION_MEDIUM")
        self.assertIsNone(config.realtime_input_config)
        self.assertIsNone(config.thinking_config)

    @no_laco
    async def test_ritmo_ligado_nao_manda_o_que_esta_no_padrao(self):
        preferencias.definir_ritmo_da_conversa({"enabled": True, "start_sensitivity": "default"})
        await self.ligar()
        escuta = self.gemini.tentativas[0].config.realtime_input_config.automatic_activity_detection
        self.assertEqual((escuta.silence_duration_ms, escuta.prefix_padding_ms), (550, 150))
        self.assertIsNone(escuta.start_of_speech_sensitivity)
        self.assertEqual(escuta.end_of_speech_sensitivity.value, "END_SENSITIVITY_HIGH")

    @no_laco
    async def test_sem_audio_proativo_a_versao_e_a_comum(self):
        preferencias.definir_audio_proativo(False)
        preferencias.definir_pensamento(True)
        await self.ligar()
        tentativa = self.gemini.tentativas[0]
        self.assertEqual(tentativa.versao, "v1beta")
        self.assertIsNone(tentativa.config.proactivity)
        self.assertEqual(tentativa.config.thinking_config.thinking_budget, -1)


class Reconexao(Caso):
    @no_laco
    async def test_queda_retoma_com_o_ultimo_codigo_retomavel(self):
        conexao = await self.ligar()
        await self.dizer(codigo("A"), codigo("B", retomavel=False))
        conexao.cai()
        await self.nova_conexao(2)
        self.assertEqual(self.gemini.codigos(), [None, "A"])
        self.assertTrue(self.tela.tem_linha("Conversa recuperada"))
        self.assertNotIn("A", self.console.getvalue().split())

    @no_laco
    async def test_troca_de_voz_recomeca_a_conversa_sem_espera(self):
        await self.ligar()
        await self.dizer(codigo("A"))
        preferencias.definir_voz("Kore")
        self.tela.on_voice_change()
        await self.nova_conexao(2)
        self.assertEqual(self.gemini.codigos(), [None, None])
        nova = self.gemini.tentativas[1].config.speech_config.voice_config.prebuilt_voice_config.voice_name
        self.assertEqual(nova, "Kore")
        self.assertLess(self.gemini.esperas()[0], 1)
        self.assertNotIn("sleeping", self.celular.situacoes() if self.celular else [])
        self.assertNotIn("SLEEPING", self.tela.estados)

    @no_laco
    async def test_troca_de_aparelho_continua_a_conversa(self):
        await self.ligar()
        await self.dizer(codigo("A"))
        with mock.patch.object(self.motor.som.eco, "zerar") as zerar:
            self.tela.on_audio_device_change()
            await self.nova_conexao(2)
        zerar.assert_any_call(sala=True)
        self.assertEqual(self.gemini.codigos(), [None, "A"])
        self.assertLess(self.gemini.esperas()[0], 1)

    @no_laco
    async def test_codigo_recusado_vira_conversa_nova_uma_vez(self):
        conexao = await self.ligar()
        await self.dizer(codigo("A"))
        self.gemini.roteiro.append(CODIGO_RECUSADO)
        conexao.cai()
        await self.nova_conexao(2)
        self.assertEqual(self.gemini.codigos(), [None, "A", None])
        self.assertTrue(self.tela.tem_linha("Não deu para recuperar"))
        self.assertEqual(self.gemini.esperas()[1], 0)

    @no_laco
    async def test_sem_internet_a_espera_dobra(self):
        self.gemini.roteiro.extend(sem_internet() for _ in range(8))
        await self.ligar()
        self.assertEqual(self.gemini.esperas(), [3, 6, 12, 24, 48, 60, 60, 60])
        self.assertTrue(self.tela.tem_linha("NET: Não consegui conectar. Confira a internet. Tento de novo em 3 segundos"))
        self.assertNotIn("SLEEPING", self.tela.estados)
        self.assertIn("OFFLINE", self.tela.estados)

    @no_laco
    async def test_depois_de_trocar_a_voz_a_espera_nao_vira_zero(self):
        await self.ligar()
        self.gemini.roteiro.extend([sem_internet(), sem_internet()])
        self.tela.on_voice_change()
        await self.nova_conexao(2)
        self.assertEqual(self.gemini.esperas()[1:], [3, 6])

    @no_laco
    async def test_troca_de_voz_pedida_durante_a_espera(self):
        conexao = await self.ligar()
        await self.dizer(codigo("A"))
        conexao.cai()
        await self.ate(lambda: self.motor.conexao is None)
        preferencias.definir_voz("Puck")
        self.tela.on_voice_change()
        self.tela.on_audio_device_change()
        await self.nova_conexao(2)
        await self.passar(10)
        self.assertEqual(self.gemini.codigos(), [None, None])
        self.assertEqual(len(self.gemini.tentativas), 2)

    @no_laco
    async def test_troca_de_voz_com_a_conexao_abrindo(self):
        self.montar()

        def trocar():
            self.gemini.ao_conectar = None
            preferencias.definir_voz("Aoede")
            self.motor.ligacao._pedido.set()        # é o que chega do laço pelo call_soon_threadsafe
            self.tela.on_voice_change()
        self.gemini.ao_conectar = trocar
        await self.ligar()
        await self.passar(5)
        vozes = [t.config.speech_config.voice_config.prebuilt_voice_config.voice_name for t in self.gemini.tentativas]
        self.assertEqual(vozes, ["Charon", "Aoede"])
        self.assertIsNone(self.gemini.codigos()[-1])

    @no_laco
    async def test_uma_boa_conexao_devolve_a_espera_ao_comeco(self):
        conexao = await self.ligar()
        self.gemini.roteiro.append(sem_internet())
        conexao.cai()
        await self.nova_conexao(2)
        self.assertEqual(self.gemini.esperas(), [3, 6])
        await self.passar(40)
        self.conexao.cai()
        await self.nova_conexao(3)
        self.assertAlmostEqual(self.gemini.esperas()[-1], 43, delta=0.3)

    @no_laco
    async def test_conexao_que_fecha_calada_nao_vira_laco(self):
        conexao = await self.ligar()

        async def nada():
            return
            yield
        conexao.receive = nada
        conexao.chega(fim())
        await self.nova_conexao(2)
        self.assertEqual(self.gemini.esperas(), [3])

    @no_laco
    async def test_fim_anunciado_espera_ele_terminar_de_falar(self):
        await self.ligar()
        await self.dizer(codigo("A"))
        self.conexao.chega(voz(48_000 * 3), vai_fechar("10s"))
        await self.ate(lambda: self.motor.falando)
        self.conexao.chega(legenda("Terminei."), fim())
        inicio = self.laco.time()
        await self.nova_conexao(2)
        self.assertGreater(self.laco.time() - inicio, 2)
        self.assertEqual(len(self.placa.tocado()), 48_000 * 3)
        self.assertEqual(self.gemini.codigos(), [None, "A"])
        self.assertFalse(any(linha.startswith(("ERR:", "NET:")) for linha in self.tela.linhas))

    @no_laco
    async def test_fim_anunciado_nao_passa_do_prazo(self):
        await self.ligar()
        inicio = self.laco.time()
        self.conexao.chega(legenda("Um turno que não fecha"), vai_fechar("10s"))
        await self.nova_conexao(2)
        self.assertAlmostEqual(self.laco.time() - inicio, 8, delta=0.5)

    @no_laco
    async def test_cancelar_a_voz_fecha_tudo(self):
        await self.ligar()
        self.tarefa.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await self.tarefa
        self.assertIsNone(self.motor.conexao)
        self.assertTrue(self.placa.microfone.fechado and self.placa.caixa.fechado)
        self.assertEqual(self.motor._tarefas, set())

    @so_com("remoto.servidor")
    @no_laco
    async def test_queda_de_rede_avisa_o_celular(self):
        conexao = await self.ligar()
        conexao.cai()
        await self.ate(lambda: self.motor.conexao is None)
        await self.passar(0.5)
        self.assertEqual(self.tela.estados[-1], "OFFLINE")
        await self.nova_conexao(2)
        self.assertNotIn("SLEEPING", self.tela.estados)
        self.assertEqual(self.celular.situacoes(), ["active", "sleeping", "active"])

    @no_laco
    async def test_bom_dia_uma_vez_so(self):
        self.montar()
        self.motor.abertura_do_dia = mock.AsyncMock()
        await self.ligar()
        for quantas in (2, 3, 4):
            self.motor.reconectar()
            await self.nova_conexao(quantas)
        self.motor.abertura_do_dia.assert_awaited_once()

    @so_com("sexta")
    @no_laco
    async def test_sem_bom_dia_com_a_sexta_no_comando(self):
        parte("sexta").ativa.return_value = True
        self.montar()
        self.motor.abertura_do_dia = mock.AsyncMock()
        await self.ligar()
        self.motor.abertura_do_dia.assert_not_awaited()

    @no_laco
    async def test_compacta_a_memoria_depois_de_tres_falas(self):
        conexao = await self.ligar()
        for texto in ("um", "dois", "três"):
            self.tela.on_text_command(texto)
        await self.passar()
        conexao.cai()
        await self.nova_conexao(2)
        self.assertEqual(self.memoria.compactou, 1)


class Recusas(Caso):
    @no_laco
    async def test_cota_dentro_de_grupos_troca_de_modelo_ja(self):
        await self.ligar()
        self.conexao.cai(ExceptionGroup("a", [ExceptionGroup("b", [COTA])]))
        await self.nova_conexao(2)
        self.assertEqual([t.modelo for t in self.gemini.tentativas], [ESCOLHIDO, "models/gemini-3.1-flash-live-preview"])
        self.assertLess(self.gemini.esperas()[0], 1)
        self.assertTrue(self.tela.tem_linha("chegou ao limite. Agora uso gemini-3.1-flash-live-preview"))

    @no_laco
    async def test_sem_vaga_em_nenhum_modelo_espera_quinze_segundos(self):
        self.gemini.roteiro.extend([COTA] * 3)
        await self.ligar()
        self.assertEqual(self.gemini.esperas(), [0, 0, 15])
        self.assertTrue(self.tela.tem_linha("Nenhum modelo de voz tem vaga"))

    @no_laco
    async def test_configuracao_recusada_perde_uma_opcao_por_vez(self):
        self.gemini.roteiro.extend([ARGUMENTO] * 3)
        await self.ligar()
        tem = [(conversa.tem_ajuste_fino(t.config), bool(t.config.proactivity), t.modelo)
               for t in self.gemini.tentativas]
        self.assertEqual(tem, [(True, True, ESCOLHIDO), (False, True, ESCOLHIDO), (False, False, ESCOLHIDO),
                               (True, True, MODELO_RESERVA)])
        self.assertEqual(self.gemini.esperas(), [0, 0, 0])
        self.assertEqual(self.tela.vezes("prompt_reconfig"), 0)

        outro = "models/gemini-2.5-flash-native-audio-latest"
        ajustes.salvar({"escolha": {"voz_modelo": outro}})
        self.motor.reconectar()
        await self.nova_conexao(2)
        ultima = self.gemini.tentativas[-1]
        self.assertEqual((ultima.modelo, conversa.tem_ajuste_fino(ultima.config), bool(ultima.config.proactivity)),
                         (outro, True, True))

    @no_laco
    async def test_1007_com_tudo_simples_sobe_a_escada_sem_pedir_chave(self):
        ajustes.salvar({"escolha": {"voz_modelo": MODELO_RESERVA}})
        self.gemini.roteiro.extend([ARGUMENTO] * 4)
        await self.ligar()
        self.assertEqual(self.gemini.esperas(), [0, 0, 3, 6])
        self.assertEqual(self.tela.vezes("prompt_reconfig"), 0)

    @no_laco
    async def test_chave_recusada_pede_outra_e_recomeca(self):
        self.tela._win = Janela()
        self.gemini.roteiro.extend([ARGUMENTO, CHAVE_RECUSADA])
        self.montar()
        self.tarefa = asyncio.create_task(self.motor.run())
        await self.passar(30)
        self.assertEqual(len(self.gemini.tentativas), 2)
        self.assertEqual(self.tela.vezes("prompt_reconfig"), 1)
        self.assertTrue(self.tela.tem_linha("ERR: A chave do Gemini"))
        self.assertEqual(self.tela.estados[-1], "OFFLINE")
        self.tela._win._ready = True
        await self.nova_conexao(1)
        self.assertTrue(conversa.tem_ajuste_fino(self.gemini.tentativas[-1].config))

    @no_laco
    async def test_sem_chave_nenhuma_nao_tenta_conectar(self):
        self.tela._win = Janela()
        ajustes.ARQUIVO.unlink()
        preferencias.gravar(gemini_api_key="")
        self.montar()
        self.tarefa = asyncio.create_task(self.motor.run())
        await self.passar(5)
        self.assertEqual(self.gemini.tentativas, [])
        self.assertEqual(self.tela.vezes("prompt_reconfig"), 1)

    @no_laco
    async def test_a_chave_nao_aparece_em_lugar_nenhum(self):
        self.gemini.roteiro.append(ErroDaApi(500, "INTERNAL", f"falha em https://x/?key={CHAVE}"))
        await self.ligar()
        self.assertNotIn(CHAVE, self.console.getvalue() + "\n".join(self.tela.linhas))


class Classificar(unittest.TestCase):
    def tipo(self, erro, retomando=False, conectou=False):
        return classificar(erro, retomando=retomando, conectou=conectou)

    def test_cada_tipo(self):
        grupo = BaseExceptionGroup("g", [asyncio.CancelledError(), sem_internet()])
        for erro, esperado in (
                (asyncio.CancelledError(), "cancelado"),
                (BaseExceptionGroup("g", [asyncio.CancelledError()]), "cancelado"),
                (grupo, "rede"),
                (ExceptionGroup("g", [conversa.PedidoDeReconexao(), sem_internet()]), "pedido"),
                (ErroDaApi(401, "UNAUTHENTICATED", ""), "chave"),
                (CHAVE_RECUSADA, "chave"),
                (COTA, "cota"),
                (ErroDaApi(404, "NOT_FOUND", "models/x is not found"), "cota"),
                (ARGUMENTO, "opcao"),
                (TimeoutError(), "rede"),
                (RuntimeError("qualquer coisa"), "outro")):
            self.assertEqual(self.tipo(erro), esperado, erro)

    def test_depois_de_conectar_a_configuracao_nao_tem_culpa(self):
        self.assertEqual(self.tipo(ARGUMENTO, conectou=True), "outro")
        self.assertEqual(self.tipo(CODIGO_RECUSADO, retomando=True, conectou=True), "outro")

    def test_codigo_so_se_estava_retomando(self):
        self.assertEqual(self.tipo(CODIGO_RECUSADO, retomando=True), "retomada")
        self.assertNotEqual(self.tipo(CODIGO_RECUSADO), "retomada")


if __name__ == "__main__":
    unittest.main()
