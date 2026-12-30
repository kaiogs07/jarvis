"""Acordar, dormir, calar e falar (specs 13, seção 9.3)."""

import time
import unittest
from unittest import mock

from jarvis import ajustes
from jarvis.nucleo import palavra, preferencias
from testes import so_com
from testes.voz_de_mentira import Caso, Janela, Tecla, chama, chamada, ferramenta, fim, legenda, no_laco, voz


class Espera(Caso):
    def montar(self):
        ajustes.salvar({"wake": True})
        palavra.pronto.return_value = True
        motor = super().montar()
        motor.acordar()
        return motor

    @no_laco
    async def test_dois_minutos_calado_dorme(self):
        await self.ligar()
        await self.passar(115)
        self.assertTrue(self.motor.acordado)
        await self.passar(12)
        self.assertFalse(self.motor.acordado)
        self.assertEqual(self.tela.estados[-1], "SLEEPING")
        self.assertTrue(self.tela.tem_linha("Em espera: 2 minutos sem conversa. Diga Jarvis"))
        self.motor.acordar("teste")
        await self.passar()
        if self.celular:
            self.assertEqual(self.celular.situacoes()[-2:], ["sleeping", "active"])

    @no_laco
    async def test_nao_dorme_sem_detector_falando_nem_trabalhando(self):
        await self.ligar()
        self.motor.detector.pronto = False
        await self.passar(200)
        self.assertTrue(self.motor.acordado)
        self.motor.detector.pronto = True
        with mock.patch.object(type(self.motor.despacho), "ocupado", True):
            await self.passar(60)
            self.assertTrue(self.motor.acordado)
        self.motor._falando = True
        self.motor.dormir_se_calado()
        self.assertTrue(self.motor.acordado)

    @no_laco
    async def test_quem_digita_nao_ve_o_jarvis_dormir(self):
        await self.ligar()
        await self.passar(100)
        self.tela.on_text_command("e amanhã?")
        await self.passar(60)
        self.assertTrue(self.motor.acordado)

    @no_laco
    async def test_botao_alterna(self):
        await self.ligar()
        self.tela.on_wake_manual()
        self.assertFalse(self.motor.acordado)
        self.tela.on_wake_manual()
        self.assertTrue(self.motor.acordado)
        self.motor._wake_enabled = False
        self.tela.on_wake_manual()
        self.assertTrue(self.motor.acordado)

    @no_laco
    async def test_a_palavra_abre_janela_e_microfone_uma_vez(self):
        self.tela._win = Janela()
        await self.ligar()
        self.motor.dormir()
        self.motor._janela_aberta, self.tela.muted = False, True
        self.tela.linhas.clear()
        self.motor.detector.ouviu()
        self.motor.detector.ouviu()
        self.assertEqual((self.tela.vezes("abrir_janela"), self.tela.vezes("abrir_microfone")), (1, 1))
        self.assertTrue(self.motor.acordado)
        self.assertEqual(sum("Acordei" in linha for linha in self.tela.linhas), 1)

    @no_laco
    async def test_palmas_so_com_a_janela_fechada(self):
        self.tela._win = Janela()
        await self.ligar()
        self.motor.palmas.ouviu()
        self.assertEqual(self.tela.vezes("abrir_janela"), 0)
        self.motor.dormir()
        self.motor._janela_aberta = False
        self.motor.palmas.ouviu()
        self.assertEqual(self.tela.vezes("abrir_janela"), 1)
        self.assertTrue(self.motor.acordado)

    @no_laco
    async def test_digitar_dormindo_acorda_e_envia(self):
        conexao = await self.ligar()
        self.motor.dormir()
        self.tela.on_text_command("oi")
        await self.passar()
        self.assertEqual((conexao.textos, self.memoria.falas), ([("oi", True)], [("user", "oi", "texto")]))
        self.assertTrue(self.motor.acordado)
        self.assertNotEqual(self.tela.estados[-1], "SLEEPING")

    @no_laco
    async def test_abrir_o_microfone_acorda(self):
        await self.ligar()
        self.motor.dormir()
        self.tela.on_mute(True)
        self.assertFalse(self.motor.acordado)
        self.tela.on_mute(False)                    # um vídeo que acabou também devolve o microfone
        self.assertFalse(self.motor.acordado)
        self.tela.on_mic_aberto()
        self.assertTrue(self.motor.acordado)
        self.assertEqual(self.tela.estados[-1], "LISTENING")

    @no_laco
    async def test_microfone_pela_bandeja_com_a_janela_fechada_nao_acorda(self):
        await self.ligar()
        self.motor.dormir()
        self.motor._janela_aberta = False
        self.tela.on_mic_aberto()
        self.assertFalse(self.motor.acordado)


class LigarAPalavra(Caso):
    @no_laco
    async def test_sem_modelo_pede_para_baixar_e_nao_grava(self):
        await self.ligar()
        self.assertEqual(self.tela.on_wake_toggle(True), "need_download")
        self.assertFalse(ajustes.carregar()["wake"])

    @no_laco
    async def test_volta_na_hora_e_dorme_quando_o_modelo_carrega(self):
        await self.ligar()
        palavra.pronto.return_value = True
        self.motor.detector.pode_carregar.clear()
        inicio = time.perf_counter()
        self.assertEqual(self.tela.on_wake_toggle(True), "enabled")
        self.assertLess(time.perf_counter() - inicio, 0.5)
        self.assertTrue(self.tela.wake_get_state()["enabled"])
        self.assertTrue(self.motor.acordado)
        self.motor.detector.pode_carregar.set()
        self.esperar_thread("palavra-ligar")
        self.assertFalse(self.motor.acordado)
        self.assertTrue(ajustes.carregar()["wake"] and preferencias.palavra_ligada())

    @no_laco
    async def test_modelo_que_nao_carrega_volta_atras(self):
        await self.ligar()
        palavra.pronto.return_value = True
        self.motor.detector.carrega = False
        self.tela.on_wake_toggle(True)
        self.esperar_thread("palavra-ligar")
        self.assertFalse(self.tela.wake_get_state()["enabled"])
        self.assertFalse(ajustes.carregar()["wake"])
        self.assertTrue(self.motor.acordado)
        self.assertTrue(self.tela.tem_linha("não carregou"))

    @no_laco
    async def test_desligar_grava_nos_dois_lugares_e_acorda(self):
        ajustes.salvar({"wake": True})
        await self.ligar()
        self.motor.dormir()
        self.assertEqual(self.tela.on_wake_toggle(False), "disabled")
        self.assertFalse(ajustes.carregar()["wake"] or preferencias.palavra_ligada())
        self.assertTrue(self.motor.acordado)

    def test_notas_da_palavra_so_com_o_diagnostico_e_com_teto(self):
        motor = self.montar()
        motor.detector.log("score 0.42")
        self.assertFalse((self.pasta / "wake.log").exists())
        ajustes.salvar({"diagnostico": {"palavra": True}})
        (self.pasta / "wake.log").write_bytes(b"x" * 1_000_001)
        motor.detector.log("score 0.42")
        motor.detector.log("modelo carregado")
        self.assertRegex((self.pasta / "wake.log").read_text(), r"^\d\d:\d\d:\d\d score 0\.42\n$")
        self.assertTrue((self.pasta / "wake.log.1").exists())


class Calar(Caso):
    @no_laco
    async def test_mudo_durante_a_fala_cala_sem_dizer_interrompido(self):
        await self.ligar()
        await self.dizer(voz(48_000))
        self.tela.muted = True
        self.tela.on_mute(True)
        self.assertEqual(len(self.motor.som._saida), 0)
        self.assertFalse(self.motor.falando)
        self.assertFalse(self.tela.tem_linha("Interrompido"))

    @no_laco
    async def test_interromper_descarta_so_esta_resposta(self):
        await self.ligar()
        await self.dizer(voz(48_000), legenda("Vou contar uma história"))
        self.tela.on_interrupt()
        self.assertTrue(self.tela.tem_linha("Interrompido"))
        await self.passar(1)
        antes = self.placa.tocado()
        await self.dizer(voz(9600), fim())
        await self.passar(1)
        self.assertEqual(self.placa.tocado(), antes)
        self.assertNotIn("história", "".join(self.tela.linhas))
        await self.dizer(voz(9600), fim())
        await self.passar(1)
        self.assertEqual(len(self.placa.tocado()), len(antes) + 9600)

    @no_laco
    async def test_interromper_depois_do_fim_do_turno_nao_engole_a_proxima(self):
        await self.ligar()
        await self.dizer(voz(480_000), fim())
        self.tela.on_interrupt()
        await self.passar(1)
        antes = len(self.placa.tocado())
        self.assertLess(antes, 480_000)
        await self.dizer(voz(9600), fim())
        await self.passar(1)
        self.assertEqual(len(self.placa.tocado()), antes + 9600)

    @no_laco
    async def test_calar_vale_para_a_resposta_que_ainda_vem(self):
        await self.ligar()
        self.motor.calar_resposta()
        await self.passar(1)
        await self.dizer(voz(9600), voz(9600), fim())
        await self.passar(1)
        self.assertEqual(self.placa.tocado(), b"")
        await self.dizer(voz(9600), fim())
        await self.passar(1)
        self.assertEqual(len(self.placa.tocado()), 9600)

    @no_laco
    async def test_calar_vence_em_oito_segundos(self):
        await self.ligar()
        self.motor.calar_resposta()
        await self.passar(9)
        await self.dizer(voz(9600), fim())
        await self.passar(1)
        self.assertEqual(len(self.placa.tocado()), 9600)

    @no_laco
    async def test_dizer_desfaz_o_calar(self):
        await self.ligar()
        self.motor.calar_resposta()
        self.assertTrue(self.tela.request_say("conte"))
        await self.dizer(voz(9600), fim())
        await self.passar(1)
        self.assertEqual(len(self.placa.tocado()), 9600)


class Digitar(Caso):
    @no_laco
    async def test_registra_e_envia(self):
        conexao = await self.ligar()
        self.tela.on_text_command("  que horas são?  ")
        await self.passar()
        self.assertEqual(conexao.textos, [("que horas são?", True)])
        self.assertEqual(self.memoria.falas, [("user", "que horas são?", "texto")])
        self.assertFalse(self.tela.tem_linha("You:"))       # quem chama já escreveu

    @no_laco
    async def test_recado_do_programa_nao_e_fala_do_usuario(self):
        conexao = await self.ligar()
        self.tela.on_text_command("[FILE_UPLOADED] foto.png")
        await self.passar()
        self.assertEqual((len(conexao.textos), self.memoria.falas), (1, []))

    @no_laco
    async def test_sem_conexao_avisa(self):
        conexao = await self.ligar()
        conexao.cai()
        await self.ate(lambda: self.motor.conexao is None)
        self.tela.on_text_command("oi")
        self.assertTrue(self.tela.tem_linha("Estou sem conexão"))

    @no_laco
    async def test_mudo_responde_por_escrito_sem_som(self):
        await self.ligar()
        self.tela.muted = True
        self.tela.on_text_command("oi")
        await self.dizer(voz(9600), legenda("Olá, Nina, tudo certo?"), fim())
        await self.passar(1)
        self.assertEqual(self.placa.tocado(), b"")
        self.assertTrue(self.tela.tem_linha("Olá, Nina"))


class SegurarParaFalar(Caso):
    def test_ligado_na_partida_monta_o_atalho_da_janela(self):
        preferencias.definir_segurar_para_falar(True)
        self.montar()
        self.assertEqual(self.tela.vezes("usar_tecla_na_janela", True), 1)

    def test_com_alcance_global_a_janela_nao_precisa_dele(self):
        preferencias.definir_segurar_para_falar(True)
        with mock.patch.object(Tecla, "alcance", "global"):
            self.montar()
        self.assertEqual(self.tela.vezes("usar_tecla_na_janela", False), 1)

    def test_desligado_e_so_um_toque(self):
        motor = self.montar()
        motor._awake = False
        self.tela.ptt_hold(True)
        self.assertTrue(motor.acordado)
        self.assertFalse(motor.tecla_solta)


class Estados(Caso):
    @no_laco
    async def test_ferramenta_mostra_que_esta_pensando(self):
        vistos = []
        self.ferramentas.append(ferramenta("conta", lambda p: vistos.append(self.tela.estados[-1]) or "ok"))
        await self.ligar()
        await self.dizer(chama(chamada("1", "conta")))
        await self.passar(1)
        self.assertEqual(vistos, ["THINKING"])
        self.assertEqual(self.tela.estados[-1], "LISTENING")

    @no_laco
    async def test_nao_repete_o_mesmo_estado(self):
        await self.ligar()
        await self.dizer(voz(9600), fim(), voz(9600), fim())
        await self.passar(5)
        repetidos = [a for a, b in zip(self.tela.estados, self.tela.estados[1:]) if a == b]
        self.assertEqual(repetidos, [])

    @so_com("remoto.servidor")
    @no_laco
    async def test_acesso_remoto_devolve_o_que_a_tela_mostra(self):
        await self.ligar()
        self.assertEqual(self.tela.on_remote_clicked(), ("https://192.168.0.2:8765", "chave-do-celular",
                                                         "jarvis://chave-do-celular", "https://192.168.0.2:8765/entrar"))
        self.assertTrue(self.tela.tem_linha("100.64.0.2"))
        self.motor.servidor = None
        self.assertIsNone(self.tela.on_remote_clicked())


if __name__ == "__main__":
    unittest.main()
