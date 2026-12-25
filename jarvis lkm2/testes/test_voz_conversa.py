"""O que se ouve, o que se diz e a instrução do assistente (specs 13, seções 9.4 e 9.8)."""

import unittest
from unittest import mock

from jarvis import ajustes, completo, parte
from jarvis.nucleo import preferencias
from jarvis.radar import perfil
from jarvis.voz import conversa
from testes import so_com
from testes.voz_de_mentira import (Caso, consumo, ferramenta, fim, interrompido, legenda, no_laco, ouvido, voz)


class Legenda(unittest.TestCase):
    def test_limpar(self):
        self.assertEqual(conversa.limpar("Ol<ctrl46>á\x07"), "Olá")
        self.assertEqual(conversa.limpar("a\tb\nc\r\x9f"), "a\tb\nc")

    def test_juntar(self):
        self.assertEqual(conversa.juntar(["Bom", " dia, tu", "do bem"]), "Bom dia, tudo bem")
        self.assertEqual(conversa.juntar(["Bom", "dia"]), "Bom dia")
        self.assertEqual(conversa.juntar([]), "")

    def test_repetido(self):
        self.assertTrue(conversa.repetido("sim", ["sim"]))
        self.assertFalse(conversa.repetido("sim", ["sim", "não"]))
        self.assertTrue(conversa.repetido("a reunião das dez", ["Tem ", "a reunião das dez", " e o almoço"]))
        self.assertFalse(conversa.repetido("", ["sim"]))


class Turno(Caso):
    def respostas(self):
        return [linha for linha in self.tela.linhas if linha.startswith("JARVIS: ")]

    @no_laco
    async def test_fim_de_turno_conta_a_todos_na_ordem(self):
        await self.ligar()
        ordem = []
        self.tela.on_fala = lambda t: ordem.append(("on_fala", t))
        self.tela.on_fala_parcial = lambda t: ordem.append(("parcial", t))
        escrever, registrar = self.tela.write_log, self.memoria.registrar
        with mock.patch.object(self.tela, "write_log", lambda t: (ordem.append(("linha", t)), escrever(t))), \
                mock.patch.object(self.memoria, "registrar", lambda *a: (ordem.append(("memória", *a)), registrar(*a))):
            await self.dizer(ouvido("Que horas"), ouvido(" são?"), voz(4800), legenda("São dez horas."), fim())
        self.assertEqual(ordem, [
            ("parcial", "Que horas"), ("parcial", "Que horas são?"),
            ("linha", "You: Que horas são?"), ("on_fala", "Que horas são?"), ("memória", "user", "Que horas são?", "voz"),
            ("linha", "JARVIS: São dez horas."), ("memória", "assistant", "São dez horas.", "voz")])
        if self.celular:
            falas = [m for m in self.celular.recebeu if m["type"] == "log"]
            self.assertEqual([(m["speaker"], m["text"]) for m in falas],
                             [("user", "Que horas são?"), ("jarvis", "São dez horas.")])

    @no_laco
    async def test_trecho_repetido_aparece_uma_vez(self):
        await self.ligar()
        with mock.patch.object(self.motor.som.visemas, "texto") as boca:
            await self.dizer(legenda("Sua reunião é às dez horas."), legenda("reunião é às dez horas."), fim())
        self.assertEqual(self.respostas(), ["JARVIS: Sua reunião é às dez horas."])
        boca.assert_called_once()

    @no_laco
    async def test_curtos_so_somem_se_iguais_ao_ultimo(self):
        await self.ligar()
        await self.dizer(legenda("sim"), legenda("sim"), fim())
        self.tela.on_text_command("e aí?")
        await self.passar()
        await self.dizer(legenda("sim"), legenda("não"), legenda("sim"), fim())
        self.assertEqual(self.respostas(), ["JARVIS: sim", "JARVIS: sim não sim"])

    @no_laco
    async def test_segundo_fim_com_a_mesma_resposta_nao_conta_de_novo(self):
        await self.ligar()
        await self.dizer(ouvido("abre"), legenda("Abri o Figma para você."), fim(), legenda("o Figma para você."), fim())
        self.assertEqual(len(self.respostas()), 1)
        await self.dizer(ouvido("abre de novo"), legenda("Abri o Figma para você."), fim())
        self.assertEqual(len(self.respostas()), 2)          # outro pedido: a mesma frase é resposta nova

    @no_laco
    async def test_erro_em_quem_ouve_nao_derruba(self):
        conexao = await self.ligar()
        self.tela.on_fala = mock.Mock(side_effect=ValueError("painel"))
        with mock.patch.object(self.memoria, "registrar", side_effect=OSError("disco")):
            await self.dizer(ouvido("oi"), legenda("Olá, tudo bem?"), fim())
        await self.passar(5)
        self.assertIs(self.motor.conexao, conexao)
        self.assertEqual(self.respostas(), ["JARVIS: Olá, tudo bem?"])

    @no_laco
    async def test_resposta_interrompida_some_e_a_fala_do_usuario_fica(self):
        await self.ligar()
        self.tela.on_fala = mock.Mock()
        await self.dizer(ouvido("conta uma história"), voz(48_000), legenda("Era uma vez um castelo"))
        self.tela.on_interrupt()
        await self.dizer(fim())
        self.assertTrue(self.tela.tem_linha("You: conta uma história"))
        self.tela.on_fala.assert_called_once_with("conta uma história")
        self.assertEqual(self.memoria.falas, [("user", "conta uma história", "voz")])
        self.assertEqual(self.respostas(), [])

    @no_laco
    async def test_interrompido_pelo_servidor_esvazia_a_fila(self):
        await self.ligar()
        await self.dizer(voz(480_000), interrompido())
        await self.passar(1)
        self.assertLess(len(self.placa.tocado()), 48_000)

    @no_laco
    async def test_conta_o_consumo(self):
        from jarvis import tokens
        await self.ligar()
        await self.dizer(consumo(321), fim())
        self.assertEqual(tokens.registrar_live.call_args.args[0].total_token_count, 321)
        tokens.turno_voz.assert_called_once()
        tokens.nova_sessao_voz.assert_called_once()


class Instrucao(Caso):
    def instrucao(self):
        return conversa.montar_instrucao(self.motor or self.montar())

    def test_troca_so_os_quatro_nomes(self):
        arquivo = self.pasta / "instrucao.md"
        arquivo.write_text("{nome} {outra} {limites} {ferramentas} {maquina}", encoding="utf-8")
        self.trocar(conversa, "_INSTRUCAO", arquivo)
        texto = self.instrucao()
        self.assertIn("JARVIS {outra} ", texto)
        for nome in ("{nome}", "{limites}", "{ferramentas}", "{maquina}"):
            self.assertNotIn(nome, texto)

    def test_sem_o_arquivo_vai_a_minima(self):
        self.trocar(conversa, "_INSTRUCAO", self.pasta / "nao-existe.md")
        self.assertIn("Você é JARVIS, o assistente de voz deste computador.", self.instrucao())

    def test_ferramenta_nova_aparece_cortada(self):
        self.ferramentas.append(ferramenta("rachar_conta", lambda p: "", descricao="a" * 400))
        self.assertIn(f"- rachar_conta: {'a' * 150}\n", self.instrucao())

    def test_descricao_com_chaves_nao_e_lida_de_novo(self):
        self.ferramentas.append(ferramenta("esperta", lambda p: "", descricao="usa {limites} e {nome}"))
        self.assertIn("- esperta: usa {limites} e {nome}", self.instrucao())

    def test_um_idioma_so(self):
        ajustes.salvar({"idioma": "en"})
        texto = self.instrucao()
        self.assertIn(f"The spoken language is {ajustes.idioma()}.", texto)
        self.assertEqual(texto.count("[LANGUAGE LOCK]"), 1)
        fora_da_trava = texto.split("[LANGUAGE LOCK]")[0].casefold()
        self.assertNotIn("responda em português", fora_da_trava)
        self.assertNotIn("idioma da última mensagem", fora_da_trava)

    @so_com("sexta")
    def test_com_a_sexta_no_comando(self):
        parte("sexta").ativa.return_value = True
        motor = self.montar()
        motor.nome = conversa.nome_do_assistente()
        self.assertIn("Seu nome é Sexta.", self.instrucao())

    def test_nome_do_usuario(self):
        self.assertIn("forma respeitosa", self.instrucao())
        preferencias.gravar(user_name="Bia")
        self.assertIn("O usuário se chama Bia.", self.instrucao())

    def test_bloco_que_falha_fica_de_fora(self):
        self.trocar(perfil, "contexto", mock.Mock(side_effect=ValueError("perfil")))
        if completo():
            self.trocar(parte("mente.contas"), "texto_para_voz", mock.Mock(side_effect=OSError("contas")))
        texto = self.instrucao()
        self.assertIn("[MEMÓRIA] gosta de café", texto)
        self.assertEqual(texto.rstrip().endswith("[SEXTA]"), completo())

    def test_todo_rotulo_usado_no_programa_esta_explicado(self):
        texto = self.instrucao()
        for rotulo in ("LEMBRETE", "RESULTADO ATRASADO", "FILE_UPLOADED", "QUIZ_DONE", "SYSTEM_ALERT", "MONITOR_ALERT"):
            self.assertIn(f"[{rotulo}]", texto)
        for rotulo in ("CONTAS", "FINANÇAS", "VERSAILLES", "TRABALHO CONCLUÍDO", "TRABALHO COM ERRO",
                       "TRABALHO CANCELADO", "MENSAGEM", "RESULTADO DE CÓDIGO", "PAINÉIS ABERTOS NO DESKTOP"):
            (self.assertIn if completo() else self.assertNotIn)(f"[{rotulo}]", texto)


if __name__ == "__main__":
    unittest.main()
