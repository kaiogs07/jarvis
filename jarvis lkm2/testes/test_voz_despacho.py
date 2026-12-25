"""As ferramentas pedidas pelo modelo (specs 13, seção 9.5)."""

import json
import threading
import unittest

from jarvis import aplicativo
from jarvis.nucleo import confirmacao, desfazer
from testes.voz_de_mentira import (Caso, TRAVOU, cancela, chama, chamada, codigo, consumo, ferramenta, fim, legenda,
                                   no_laco, ouvido, voz)


class Fila(Caso):
    def lenta(self, nome="lenta", **campos):
        """Uma ferramenta que só termina quando o teste deixa."""
        comecou, pode = threading.Event(), threading.Event()
        self.addCleanup(pode.set)

        def executar(_p):
            comecou.set()
            pode.wait(TRAVOU)
            return json.dumps({"ok": True, "detalhe": f"{nome} terminou"})
        self.ferramentas.append(ferramenta(nome, executar, **campos))
        return comecou, pode

    async def durante(self, comecou):
        """O relógio do laço fica parado enquanto a thread trabalha: aqui se anda sem ele."""
        import asyncio
        for _ in range(4000):
            await asyncio.sleep(0)
            if comecou.is_set():
                break
        for _ in range(50):
            await asyncio.sleep(0)

    @no_laco
    async def test_leva_em_ordem_e_uma_resposta_so(self):
        ordem = []
        for nome in ("a", "b"):
            self.ferramentas.append(ferramenta(nome, lambda p, n=nome: ordem.extend([f"{n} começa", f"{n} acaba"]) or n))
        conexao = await self.ligar()
        await self.dizer(chama(chamada("1", "a"), chamada("2", "b")))
        await self.passar(1)
        self.assertEqual(ordem, ["a começa", "a acaba", "b começa", "b acaba"])
        self.assertEqual([[r.id for r in envio] for envio in conexao.respostas], [["1", "2"]])
        self.assertEqual(conexao.respostas[0][0].response, {"result": "a"})
        self.assertIsNone(conexao.respostas[0][0].scheduling)

    @no_laco
    async def test_ferramenta_demorada_nao_para_a_leitura(self):
        from jarvis import tokens
        comecou, pode = self.lenta()
        conexao = await self.ligar()
        conexao.chega(chama(chamada("1", "lenta")))
        await self.durante(comecou)
        conexao.chega(codigo("Z"), consumo(9))
        await self.durante(comecou)
        self.assertEqual(self.motor.conversa.retomada, "Z")
        tokens.registrar_live.assert_called_once()
        self.assertTrue(self.motor.despacho.ocupado)
        pode.set()
        await self.passar(1)
        self.assertEqual(conexao.resultado()["detalhe"], "lenta terminou")

    @no_laco
    async def test_cancelada_na_fila_nao_roda_e_rodando_nao_responde(self):
        comecou, pode = self.lenta()
        rodou = []
        self.ferramentas.append(ferramenta("outra", lambda p: rodou.append(1) or "ok"))
        conexao = await self.ligar()
        conexao.chega(chama(chamada("1", "lenta")), chama(chamada("2", "outra")))
        await self.durante(comecou)
        conexao.chega(cancela("1", "2"))
        await self.durante(comecou)
        pode.set()
        await self.passar(1)
        self.assertEqual((rodou, conexao.respostas, self.motor.despacho.ocupado), ([], [], False))

    @no_laco
    async def test_paralela_responde_sozinha_e_com_agenda(self):
        comecou, pode = self.lenta("longa")
        self.ferramentas.append(ferramenta("sininho", lambda p: "feito", comportamento="NON_BLOCKING", agenda="SILENT"))
        conexao = await self.ligar()
        conexao.chega(chama(chamada("1", "longa"), chamada("2", "sininho")))
        await self.durante(comecou)
        pode.set()
        await self.passar(1)
        self.assertEqual({tuple(r.id for r in envio) for envio in conexao.respostas}, {("1",), ("2",)})
        agendas = {r.id: r.scheduling and r.scheduling.value for envio in conexao.respostas for r in envio}
        self.assertEqual(agendas, {"1": None, "2": "SILENT"})

    @no_laco
    async def test_conexao_cai_no_meio_e_o_resultado_chega_como_recado(self):
        comecou, pode = self.lenta()
        conexao = await self.ligar()
        conexao.chega(chama(chamada("1", "lenta")))
        await self.durante(comecou)
        conexao.cai()
        await self.durante(comecou)
        pode.set()
        await self.nova_conexao(2)
        await self.passar(1)
        self.assertEqual((conexao.respostas, self.conexao.respostas), ([], []))
        recado, responder = self.conexao.textos[0]
        self.assertTrue(recado.startswith("[RESULTADO ATRASADO]") and responder)
        self.assertIn('- lenta: deu certo. "lenta terminou"', recado)


class Desfechos(Caso):
    @no_laco
    async def test_erro_vira_ok_falso_e_uma_linha(self):
        def quebra(_p):
            raise ValueError("arquivo torto")
        self.ferramentas.append(ferramenta("quebra", quebra))
        conexao = await self.ligar()
        await self.dizer(chama(chamada("1", "quebra")))
        await self.passar(1)
        self.assertFalse(conexao.resultado()["ok"])
        self.assertEqual(sum(linha.startswith("ERR: ") for linha in self.tela.linhas), 1)
        self.assertEqual(conexao.textos, [])

    @no_laco
    async def test_nome_desconhecido_nao_derruba(self):
        conexao = await self.ligar()
        await self.dizer(chama(chamada("1", "nao_existe")))
        await self.passar(5)
        self.assertFalse(conexao.resultado()["ok"])
        self.assertIs(self.motor.conexao, conexao)

    @no_laco
    async def test_com_confirmacao_na_tela_o_computador_nao_e_controlado(self):
        rodou = []
        self.ferramentas += [ferramenta("computer_control", lambda p: rodou.append(1) or "ok"),
                             ferramenta("conta", lambda p: "ok")]
        conexao = await self.ligar()
        confirmacao.pedir("teste", "Reiniciar o computador", "Tudo será fechado.", lambda: None)
        await self.dizer(chama(chamada("1", "computer_control"), chamada("2", "conta")))
        await self.passar(1)
        self.assertEqual(rodou, [])
        self.assertIn("Reiniciar o computador", conexao.resultado(qual=0)["detalhe"])
        self.assertEqual(conexao.respostas[0][1].response["result"], "ok")

    @no_laco
    async def test_os_valores_nao_vao_ao_registro(self):
        self.ferramentas.append(ferramenta("anota", lambda p: "ok"))
        await self.ligar()
        await self.dizer(chama(chamada("1", "anota", texto="segredo-do-usuario")))
        await self.passar(1)
        self.assertIn("anota(texto)", self.console.getvalue())
        self.assertNotIn("segredo-do-usuario", self.console.getvalue() + "".join(self.tela.linhas))

    @no_laco
    async def test_a_fala_da_ferramenta_e_a_do_motor(self):
        def avisa(_p, falar=None):
            falar("[TESTE] avise")
            return "ok"
        self.ferramentas.append(ferramenta("avisa", avisa))
        conexao = await self.ligar()
        await self.dizer(chama(chamada("1", "avisa")))
        await self.passar(1)
        self.assertEqual(conexao.textos, [("[TESTE] avise", True)])


class Embutidas(Caso):
    async def pedir(self, nome, **parametros):
        await self.dizer(chama(chamada("x", nome, **parametros)))
        await self.passar(1)
        return self.conexao.resultado()

    @no_laco
    async def test_guardar_fato_registra_antes_a_fala(self):
        await self.ligar()
        await self.dizer(ouvido("eu gosto de café coado"))
        resultado = await self.pedir("save_memory", category="preferences", key="cafe", value="café coado")
        self.assertTrue(resultado["ok"] and resultado["silencio"])
        self.assertEqual(self.memoria.falas, [("user", "eu gosto de café coado", "voz-ferramenta")])
        self.compat.update_memory.assert_called_once_with({"preferences": {"cafe": {"value": "café coado"}}})

    @no_laco
    async def test_guardar_errado_nao_derruba(self):
        conexao = await self.ligar()
        self.assertFalse((await self.pedir("save_memory", category="x", key="a", value="b"))["ok"])
        self.assertFalse((await self.pedir("save_memory", category="notes", key="a"))["ok"])
        self.compat.update_memory.side_effect = ValueError("já existe outro valor")
        self.assertIn("já existe outro valor", (await self.pedir("save_memory", category="notes", key="a", value="b"))["detalhe"])
        self.assertIs(self.motor.conexao, conexao)

    @no_laco
    async def test_procurar_na_memoria(self):
        await self.ligar()
        self.compat.search_memory.return_value = '[{"valor": "café"}]'
        self.assertEqual((await self.pedir("recall_memory", query="café"))["lembrancas"], [{"valor": "café"}])
        self.compat.search_memory.assert_called_once_with("café", limit=8)

    @no_laco
    async def test_desfazer(self):
        await self.ligar()
        self.assertIn("Não há nada", (await self.pedir("undo", action="list"))["detalhe"])
        desfazer.registrar("Mover foto.png", lambda: "Voltei a foto.")
        desfazer.registrar("Volume em 30", lambda: "Voltei o volume.")
        lista = (await self.pedir("undo", action="list"))["detalhe"]
        self.assertIn("1. Volume em 30; 2. Mover foto.png", lista)
        self.assertIn("volume", (await self.pedir("undo"))["detalhe"].casefold())
        self.assertNotIn("Volume", (await self.pedir("undo", action="list"))["detalhe"])

    @no_laco
    async def test_temas_so_dizem_que_deu_certo_se_deu(self):
        await self.ligar()
        temas = []
        self.monitores.listar.side_effect = lambda: list(temas)
        self.monitores.adicionar.side_effect = lambda t: temas.append(t) or f"Acompanhando {t}."
        self.assertTrue((await self.pedir("manage_monitor", action="add", topic="Fórmula 1"))["ok"])
        self.assertTrue((await self.pedir("manage_monitor", action="add", topic="fórmula 1"))["ok"])
        self.monitores.adicionar.side_effect = lambda t: "Não acompanho criptomoedas."
        self.assertFalse((await self.pedir("manage_monitor", action="add", topic="bitcoin"))["ok"])
        self.assertFalse((await self.pedir("manage_monitor", action="add"))["ok"])
        self.assertFalse((await self.pedir("manage_monitor", action="dançar", topic="x"))["ok"])

    @no_laco
    async def test_encerrar_espera_a_despedida(self):
        await self.ligar()
        self.assertTrue((await self.pedir("shutdown_jarvis"))["ok"])
        self.conexao.chega(voz(96_000), legenda("Até logo."), fim())
        await self.passar(0.5)
        aplicativo.sair.assert_not_called()
        self.assertFalse((await self.pedir("system_status"))["ok"])       # não começa mais nada
        await self.ate(lambda: aplicativo.sair.called)
        self.assertEqual(len(self.placa.tocado()), 96_000)
        aplicativo.sair.assert_called_once()

    @no_laco
    async def test_encerrar_sem_despedida_nao_fica_preso(self):
        await self.ligar()
        inicio = self.laco.time()
        await self.pedir("shutdown_jarvis")
        await self.ate(lambda: aplicativo.sair.called)
        self.assertAlmostEqual(self.laco.time() - inicio, 6, delta=1.2)

    @no_laco
    async def test_estado_da_maquina(self):
        await self.ligar()
        self.assertEqual((await self.pedir("system_status"))["detalhe"], "tudo bem")


if __name__ == "__main__":
    unittest.main()
