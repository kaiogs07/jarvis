"""Avisos, celular, lembretes e o outro computador (specs 13, seção 9.7)."""

import asyncio
import threading
import unittest

from jarvis import lembretes
from testes import so_com
from testes.voz_de_mentira import (Caso, bloco, chama, chamada, ferramenta, fim, legenda, no_laco, voz)


class Avisos(Caso):
    @no_laco
    async def test_aviso_da_maquina_so_conta_depois_de_enviado(self):
        self.vigia.conferir.return_value = "[SYSTEM_ALERT] memória cheia"
        conexao = await self.ligar()
        await self.passar(55)
        self.motor.usuario_falou()              # falou há 5 s: não é hora de puxar assunto
        await self.passar(10)
        self.assertEqual((conexao.textos, self.vigia.confirmar.call_count), ([], 0))
        conexao.falha_ao_enviar = OSError("caiu")
        await self.passar(60)
        self.assertEqual(self.vigia.confirmar.call_count, 0)
        conexao.falha_ao_enviar = None
        await self.passar(60)
        self.assertEqual(self.vigia.confirmar.call_count, 1)
        self.assertEqual(conexao.textos, [("[SYSTEM_ALERT] memória cheia", True)])
        self.vigia.conferir.assert_called_with(registrar=False)

    @no_laco
    async def test_leitura_que_falha_nao_acaba_com_a_ronda(self):
        self.vigia.conferir.side_effect = [OSError("sensor"), "[SYSTEM_ALERT] quente"]
        conexao = await self.ligar()
        await self.passar(130)
        self.assertEqual(len(conexao.textos), 1)

    @no_laco
    async def test_temas_contam_da_partida_e_nao_de_cada_conexao(self):
        await self.ligar()
        for vez in range(2, 7):
            await self.passar(55)
            self.conexao.cai()
            await self.nova_conexao(vez)
        await self.passar(80)
        self.assertEqual(self.monitores.conferir.call_count, 1)

    @no_laco
    async def test_manchete_que_nao_saiu_volta_depois(self):
        self.monitores.conferir.return_value = ["[MONITOR_ALERT] A", "[MONITOR_ALERT] B"]
        conexao = await self.ligar()
        await self.ate(lambda: conexao.textos)
        self.assertTrue(conexao.textos[0][0].startswith("[MONITOR_ALERT] A\n"))
        conexao.falha_ao_enviar = OSError("caiu")
        await self.passar(10)
        self.assertEqual([c.args for c in self.monitores.confirmar.call_args_list], [("[MONITOR_ALERT] A",)])


@so_com("remoto.servidor")
class Celular(Caso):
    @no_laco
    async def test_comando_acorda_registra_e_envia(self):
        conexao = await self.ligar()
        self.motor.dormir()
        self.celular.comandos.put_nowait("abre a agenda")
        await self.passar()
        self.assertTrue(self.motor.acordado)
        self.assertEqual(conexao.textos, [("abre a agenda", True)])
        self.assertEqual(self.memoria.falas, [("user", "abre a agenda", "texto-remoto")])
        self.assertTrue(self.tela.tem_linha("[Web]: abre a agenda"))

    @no_laco
    async def test_comando_sem_conexao_e_avisado(self):
        conexao = await self.ligar()
        self.gemini.roteiro.extend(OSError(61, "recusada") for _ in range(3))
        conexao.cai()
        await self.ate(lambda: self.motor.conexao is None)
        self.celular.comandos.put_nowait("oi")
        await self.passar(9)
        self.assertTrue(any(m["type"] == "sys" and "sem conexão" in m["text"] for m in self.celular.recebeu))

    @no_laco
    async def test_som_do_celular_respeita_a_privacidade(self):
        conexao = await self.ligar()
        self.motor.pode_ouvir = lambda origem="computador": origem != "celular"
        self.celular.audio_celular.put_nowait({"data": b"\1\0", "mime_type": "audio/pcm"})
        await self.passar(0.1)
        self.assertEqual(conexao.sons, [])

    @no_laco
    async def test_com_o_celular_falando_o_computador_espera_a_vez(self):
        conexao = await self.ligar()
        self.celular.audio_celular.put_nowait({"data": b"\1\0", "mime_type": "audio/pcm"})
        await self.passar(0.1)
        self.placa.microfone.entrega(bloco())
        await self.passar(0.1)
        self.assertEqual([s.data for s in conexao.sons], [b"\1\0"])
        self.assertEqual(conexao.sons[0].mime_type, "audio/pcm;rate=16000")
        await self.passar(1)
        self.placa.microfone.entrega(bloco())
        await self.passar(0.1)
        self.assertEqual(len(conexao.sons), 2)

    @no_laco
    async def test_falar_no_celular_acorda_e_a_resposta_toca(self):
        await self.ligar()
        self.motor.dormir()
        self.celular.audio_celular.put_nowait({"data": b"\1\0", "mime_type": "audio/pcm"})
        await self.passar(0.1)
        self.assertTrue(self.motor.acordado)
        await self.dizer(voz(9600), fim())
        await self.passar(1)
        self.assertEqual(len(self.placa.tocado()), 9600)
        self.assertEqual(sum(map(len, self.celular.ouviu)), 9600)

    @no_laco
    async def test_botao_acordar(self):
        await self.ligar()
        self.motor.dormir()
        self.celular.acordar()
        self.assertTrue(self.motor.acordado)
        linhas = len(self.tela.linhas)
        self.celular.acordar()
        self.assertEqual(len(self.tela.linhas), linhas)


class Lembrete(Caso):
    def falar(self, texto="[LEMBRETE] tomar água"):
        return lembretes.definir_saidas.call_args.kwargs["falar"](texto)

    @no_laco
    async def test_dormindo_o_lembrete_toca_uma_vez_e_ele_segue_dormindo(self):
        await self.ligar()
        self.motor.dormir()
        self.assertTrue(self.falar())
        await self.dizer(voz(9600), fim())
        await self.passar(1)
        self.assertEqual(len(self.placa.tocado()), 9600)
        self.assertFalse(self.motor.acordado)
        self.assertEqual(self.tela.estados[-1], "SLEEPING")
        await self.dizer(voz(9600), fim())
        await self.passar(1)
        self.assertEqual(len(self.placa.tocado()), 9600)

    @no_laco
    async def test_mudo_janela_fechada_ou_sem_conexao_nao_promete(self):
        conexao = await self.ligar()
        self.tela.muted = True
        self.assertFalse(self.falar())
        self.tela.muted = False
        self.motor._janela_aberta = False
        self.assertFalse(self.falar())
        self.motor._recolhida = True            # virou ilha porque dormiu: ninguém a fechou
        self.assertTrue(self.falar())
        await self.passar()
        self.assertEqual(len(conexao.textos), 1)
        self.motor.conexao = None
        self.assertFalse(self.falar())

    @no_laco
    async def test_pedido_comum_dormindo_nao_toca(self):
        await self.ligar()
        self.motor.dormir()
        self.tela.request_say("conte")
        await self.dizer(voz(9600), fim())
        await self.passar(1)
        self.assertEqual(self.placa.tocado(), b"")


class OutroComputador(Caso):
    def pedir(self, texto="lista a pasta", de="Estúdio"):
        """Como a rede faz: de outra thread, que fica presa até a resposta."""
        saida = {}

        def rodar():
            try:
                saida["texto"] = self.motor.rondas.pedido_da_rede(texto, de)
            except Exception as erro:
                saida["erro"] = erro
        thread = threading.Thread(target=rodar, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        return saida

    async def chegou(self, quantos=1):
        """O pedido entra por outra thread: o laço gira até ele aparecer, sem o relógio correr."""
        for _ in range(200_000):
            if len(self.conexao.textos) >= quantos:
                return
            await asyncio.sleep(0)
        self.fail("o pedido da rede não chegou ao modelo")

    async def respondido(self, saida):
        await self.ate(lambda: self.motor.rondas._pedido_da_rede is None)
        for _ in range(200_000):
            if saida:
                return
            await asyncio.sleep(0)

    @no_laco
    async def test_volta_o_resultado_e_nao_o_anuncio(self):
        self.ferramentas.append(ferramenta("listar", lambda p: "3 arquivos"))
        await self.ligar()
        saida = self.pedir()
        await self.chegou()
        self.assertIn("(Pedido que o usuário fez no Jarvis de Estúdio.", self.conexao.textos[0][0])
        await self.dizer(legenda("Vou listar os arquivos."), chama(chamada("1", "listar")), fim())
        await self.dizer(legenda("São três arquivos na pasta."), fim())
        await self.respondido(saida)
        self.assertEqual(saida, {"texto": "São três arquivos na pasta."})
        self.assertTrue(self.tela.tem_linha("[Estúdio]: lista a pasta"))

    @no_laco
    async def test_dois_juntos_nao_trocam_as_respostas(self):
        await self.ligar()
        primeira = self.pedir("um")
        await self.chegou(1)
        segunda = self.pedir("dois")
        for _ in range(500):
            await asyncio.sleep(0)
        self.assertEqual(len(self.conexao.textos), 1)
        await self.dizer(legenda("Resposta do primeiro."), fim())
        await self.ate(lambda: len(self.conexao.textos) == 2)
        await self.dizer(legenda("Resposta do segundo."), fim())
        await self.respondido(segunda)
        self.assertEqual((primeira, segunda), ({"texto": "Resposta do primeiro."}, {"texto": "Resposta do segundo."}))

    @no_laco
    async def test_conexao_cai_depois_de_enviado_volta_um_texto(self):
        await self.ligar()
        saida = self.pedir()
        await self.chegou()
        self.conexao.cai()
        await self.respondido(saida)
        self.assertIn("conexão caiu", saida["texto"])

    @no_laco
    async def test_sem_conexao_levanta_erro_para_a_mente_atender(self):
        await self.ligar()
        self.motor.conexao = None
        saida = self.pedir()
        for _ in range(500):
            await asyncio.sleep(0)
        await self.passar(9)
        for _ in range(200_000):
            if saida:
                break
            await asyncio.sleep(0)
        self.assertIn("sem conexão", str(saida["erro"]))


if __name__ == "__main__":
    unittest.main()
