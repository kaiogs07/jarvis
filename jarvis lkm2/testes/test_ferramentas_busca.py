"""A busca com o Google e o DuckDuckGo de mentira. Os números entre parênteses são os casos da especificação."""

import sys
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from testes import so_com  # noqa: E402
from testes.apoio_midia import Player, SemMundo  # noqa: E402
from jarvis.ferramentas import busca  # noqa: E402
from jarvis.nucleo import ia  # noqa: E402
from jarvis.radar import perfil  # noqa: E402


class DDGSException(Exception):
    """Com o nome da biblioteca, que é por onde o módulo a reconhece."""


class RatelimitException(DDGSException):
    pass


class Cliente:
    """O DDGS do pacote. Cada tipo de busca devolve uma lista ou levanta o erro que recebeu."""

    def __init__(self, text=(), news=()):
        self.respostas = {"text": text, "news": news}
        self.pedidos = []

    def __enter__(self):
        return self

    def __exit__(self, *_erro):
        pass

    def _responder(self, tipo, consulta, opcoes):
        self.pedidos.append((tipo, consulta, opcoes))
        resposta = self.respostas[tipo]
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    def text(self, consulta, **opcoes):
        return self._responder("text", consulta, opcoes)

    def news(self, consulta, **opcoes):
        return self._responder("news", consulta, opcoes)


def do_google(escrito, *sites):
    trechos = [types.SimpleNamespace(web=types.SimpleNamespace(title=site, uri=f"https://vertex.google/redir/{site}"))
               for site in sites]
    return types.SimpleNamespace(candidates=[types.SimpleNamespace(
        content=types.SimpleNamespace(parts=[types.SimpleNamespace(text=escrito)]),
        grounding_metadata=types.SimpleNamespace(grounding_chunks=trechos))])


def pagina(n, **mais):
    return {"title": f"Página {n}", "body": f"Trecho {n}", "href": f"https://site{n}.com/a", **mais}


def achado(n, **mais):
    return {"title": f"Página {n}", "snippet": f"Trecho {n}", "url": f"https://site{n}.com/a", **mais}


def manchete(n, **mais):
    return {"title": f"Manchete {n}", "snippet": f"Resumo {n}", "url": f"https://jornal{n}.com/m", "source": f"Jornal {n}",
            "image": "", "date": "2026-12-23", **mais}


class Base(SemMundo):
    def setUp(self):
        super().setUp()
        busca._zerar_pausa()
        self.addCleanup(busca._zerar_pausa)
        self.falha = self.trocar_em(ia, "ultima_falha", return_value="")
        self.ordenar = self.trocar_em(perfil, "ordenar", side_effect=lambda itens: itens)
        self.player = Player()

    def google(self, *respostas):
        """As respostas da IA, em ordem. Exceção é levantada; None é "ninguém respondeu"."""
        return self.trocar_em(ia, "chamar", side_effect=list(respostas))

    def duck(self, **respostas):
        cliente = Cliente(**respostas)
        self.trocar_em(busca, "_cliente_ddg", return_value=cliente)
        return cliente

    def proibir_rede(self):
        self.trocar_em(busca, "_perguntar_ia", side_effect=AssertionError("não era para perguntar à IA"))
        self.trocar_em(busca, "_cliente_ddg", side_effect=AssertionError("não era para buscar"))


class Entrada(Base):
    def test_sem_nada_para_buscar(self):                                                    # (4) (7)
        self.proibir_rede()
        for pedido in ({}, None, {"query": None, "mode": None, "items": None, "aspect": None}, {"query": "  "},
                       {"mode": "compare"}, {"items": [" ", None]}):
            self.assertEqual(busca.ferramenta(pedido, self.player), "Informe o que deseja buscar.", pedido)
        self.assertEqual(self.player.registro, [])

    def test_modo_com_espaco_maiuscula_ou_desconhecido(self):
        perguntar = self.trocar_em(busca, "_perguntar_ia", return_value="Resposta.")
        for modo in (" SEARCH ", "qualquer", "compare"):
            busca.ferramenta({"query": "x", "mode": modo})
        self.assertEqual([chamada.args for chamada in perguntar.call_args_list], [("x",)] * 3)

    def test_itens_em_texto_separado_por_virgula(self):                                     # (17)
        google = self.google(do_google("Comparação pronta."))
        self.assertEqual(busca.ferramenta({"items": "PS5, Xbox , ps5"}, self.player), "Comparação pronta.")
        self.assertIn("PS5; Xbox.", google.call_args.args[0])
        self.assertEqual(self.player.conteudos, [("Comparação — PS5, Xbox", "Comparação pronta.")])

    def test_no_maximo_cinco_itens(self):
        self.assertEqual(busca._itens([str(n) for n in range(9)]), ["0", "1", "2", "3", "4"])

    def test_um_item_so_e_busca_comum(self):                                                # (66)
        google = self.google(do_google("Sobre A."))
        self.assertEqual(busca.ferramenta({"items": ["A"]}), "Sobre A.")
        self.assertEqual(google.call_args_list[0].args, ("A",))
        self.assertEqual(google.call_count, 1)

    def test_registro_curto_com_modo_e_consulta(self):
        self.google(do_google("ok"))
        busca.ferramenta({"query": "gato " * 60, "mode": "research"}, self.player)
        self.assertEqual(len(self.player.registro), 1)
        self.assertTrue(self.player.registro[0].startswith("SYS: Busca (research): gato"))
        self.assertLessEqual(len(self.player.registro[0]), 125)


class ComIA(Base):
    def test_busca_comum_vai_crua(self):                                                    # (1)
        google = self.google(do_google("Aprendizado de máquina."))
        self.assertEqual(busca.ferramenta({"query": "machine learning"}), "Aprendizado de máquina.")
        self.assertEqual(google.call_args.args, ("machine learning",))
        opcoes = google.call_args.kwargs
        self.assertEqual((opcoes["nivel"], opcoes["prazo_ms"], opcoes["prazo_total_ms"]), (ia.BUSCA, 30_000, 30_000))
        self.assertIn("Brazilian Portuguese", opcoes["config"]["system_instruction"])
        self.assertEqual(opcoes["config"]["tools"], [{"google_search": {}}])

    def test_preco_diz_pais_e_moeda_da_pessoa(self):
        google = self.google(do_google("R$ 3.500"), do_google("400 euros"))
        busca.ferramenta({"query": "PS5", "mode": "price"})
        self.falar("French")
        busca.ferramenta({"query": "PS5", "mode": "price"})
        pedidos = [chamada.args[0] for chamada in google.call_args_list]
        self.assertIn("Brazil, in Brazilian reais", pedidos[0])
        self.assertIn("France, in euros", pedidos[1])

    def test_junta_as_partes_na_ordem(self):
        resposta = do_google("Primeira. ")
        resposta.candidates[0].content.parts += [types.SimpleNamespace(text=None), types.SimpleNamespace(text="Segunda.")]
        self.google(resposta)
        self.assertEqual(busca.ferramenta({"query": "x"}), "Primeira. Segunda.")

    def test_fontes_sem_repetir_e_sem_endereco(self):                                       # (22)
        self.google(do_google("Resposta.", "g1.globo.com", "uol.com.br", "G1.globo.com"))
        resposta = busca.ferramenta({"query": "x"})
        self.assertEqual(resposta.splitlines()[-1], "Fonte: g1.globo.com, uol.com.br")
        self.assertNotIn("http", resposta)

    def test_mostra_na_tela_so_quando_deu_certo(self):                                      # (21)
        self.google(do_google("Resposta."), None)
        self.duck()
        busca.ferramenta({"query": "gatos"}, self.player)
        self.assertEqual(busca.ferramenta({"query": "nada"}, self.player), "Nenhum resultado encontrado para: nada")
        self.assertEqual(self.player.conteudos, [("Busca — gatos", "Resposta.")])

    def test_resposta_vazia_conta_como_falha(self):
        self.duck(text=[pagina(1)])
        for vazia in (None, types.SimpleNamespace(candidates=[]), types.SimpleNamespace(candidates=None), do_google("  ")):
            with self.subTest(vazia):
                self.google(vazia)
                self.assertTrue(busca.ferramenta({"query": "x"}).startswith("Resultados para: x"))


class PausaDaCota(Base):
    def setUp(self):
        super().setUp()
        self.relogio = self.trocar_em(busca, "_agora", return_value=5000.0)
        self.duck(text=[pagina(1)])

    def test_cota_pausa_por_quinze_minutos(self):                                           # (14)
        google = self.google(None, do_google("De volta."))
        self.falha.return_value = "cota"
        busca.ferramenta({"query": "a"})
        self.assertTrue(busca.ferramenta({"query": "b"}).startswith("Resultados para: b"))
        self.assertEqual(google.call_count, 1)
        self.assertEqual(self.console.getvalue().count("acabou a cota"), 1)
        self.relogio.return_value += busca.PAUSA_S + 1
        self.assertEqual(busca.ferramenta({"query": "c"}), "De volta.")

    def test_cota_que_chega_como_excecao(self):                                             # (3)
        google = self.google(RuntimeError("429 RESOURCE_EXHAUSTED"))
        resposta = busca.ferramenta({"query": "machine learning"})
        self.assertTrue(resposta.startswith("Resultados para: machine learning"))
        self.assertIn("Fonte: https://site1.com/a", resposta)
        busca.ferramenta({"query": "outra"})
        self.assertEqual(google.call_count, 1)

    def test_outras_falhas_nao_pausam(self):                                                # (15)
        google = self.google(None, None)
        self.falha.return_value = "prazo"
        busca.ferramenta({"query": "a"})
        busca.ferramenta({"query": "b"})
        self.assertEqual(google.call_count, 2)


class Reserva(Base):
    def test_texto_com_numero_trecho_e_fonte(self):
        self.assertEqual(busca._em_texto("x", [achado(1), achado(2, url="")]),
                         "Resultados para: x\n\n1. Página 1\nTrecho 1\nFonte: https://site1.com/a\n\n2. Página 2\nTrecho 2")

    def test_quantidade_e_consulta_de_cada_modo(self):
        self.google(None, None, None)
        procurar = self.trocar_em(busca, "buscar_ddg", return_value=[achado(1)])
        for modo in ("search", "research", "price"):
            busca.ferramenta({"query": "PS5", "mode": modo})
        self.assertEqual([chamada.args for chamada in procurar.call_args_list],
                         [("PS5", 6), ("PS5", 10), ("PS5 Preços", 6)])
        self.assertTrue(all(chamada.kwargs == {"estrito": True} for chamada in procurar.call_args_list))

    def test_sem_rede_nao_e_nada_encontrado(self):                                          # (23)
        self.google(None)
        self.duck(text=DDGSException(OSError("[Errno 8] nodename nor servname provided, or not known")))
        resposta = busca.ferramenta({"query": "x"}, self.player)
        self.assertEqual(resposta, "Falha na busca: sem conexão com a internet")
        self.assertEqual(self.player.conteudos, [])

    def test_erro_inesperado_num_modo(self):                                                # (5)
        for erro, esperado in ((RuntimeError("indisponível"), "Falha na busca: indisponível"),
                               (RuntimeError("x" * 900), "Falha na busca: " + "x" * 200)):
            with mock.patch.object(busca, "_busca_comum", side_effect=erro):
                self.assertEqual(busca.ferramenta({"query": "teste"}), esperado)

    def test_comparacao_sem_ia(self):                                                       # (16)
        self.google(None)
        procurar = self.trocar_em(busca, "buscar_ddg", side_effect=lambda consulta, limite, estrito: (
            [achado(1), achado(2), achado(3)] if consulta.startswith("Alfa") else []))
        resposta = busca.ferramenta({"items": ["Alfa", "Beta"], "mode": "search", "aspect": "preço"})
        linhas = resposta.splitlines()
        self.assertEqual(linhas[:2], ["Comparação — preço", "─" * 40])
        self.assertEqual(linhas[2:], ["", "Alfa", "Trecho 1", "https://site1.com/a", "Trecho 2", "https://site2.com/a",
                                      "", "Beta", "Nenhum resultado encontrado para: Beta"])
        self.assertEqual({chamada.args for chamada in procurar.call_args_list}, {("Alfa preço", 3), ("Beta preço", 3)})

    def test_comparacao_sem_aspecto_leva_os_itens_no_cabecalho(self):
        self.google(None)
        self.duck(text=[pagina(1)])
        self.assertEqual(busca.ferramenta({"items": ["A", "B"]}).splitlines()[0], "Comparação — A, B")

    def test_comparacao_procura_os_itens_ao_mesmo_tempo(self):
        self.google(None)
        juntos = threading.Barrier(3, timeout=5)        # só passa quando as três buscas estão abertas

        def procurar(_consulta, _limite, estrito):
            juntos.wait()
            return [achado(1)]
        self.trocar_em(busca, "buscar_ddg", side_effect=procurar)
        self.assertNotIn("Falha", busca.ferramenta({"items": ["A", "B", "C"]}))

    def test_comparacao_vazia_e_comparacao_sem_rede(self):
        self.google(None, None)
        self.duck()
        self.assertEqual(busca.ferramenta({"items": ["A", "B"]}), "Nenhum resultado encontrado para: A, B")
        self.duck(text=RatelimitException("202"))
        self.assertEqual(busca.ferramenta({"items": ["A", "B"]}),
                         "Falha na busca: o serviço de busca limitou os pedidos por agora")


class DuckDuckGo(Base):
    def test_falha_so_aparece_no_modo_estrito(self):                                        # (18)
        self.duck(text=ConnectionError("recusou"), news=ConnectionError("recusou"))
        for procurar in (busca.buscar_ddg, busca.noticias_ddg):
            self.assertEqual(procurar("x"), [])
            with self.assertRaises(busca.BuscaIndisponivel):
                procurar("x", estrito=True)
        self.assertTrue(issubclass(busca.BuscaIndisponivel, RuntimeError))

    def test_nada_encontrado_em_forma_de_excecao(self):
        self.duck(text=DDGSException("No results found."), news=DDGSException("No results found."))
        self.assertEqual(busca.buscar_ddg("x", estrito=True), [])
        self.assertEqual(busca.noticias_ddg("x", estrito=True), [])

    def test_noticia_sem_materia_cai_na_busca_comum(self):                                  # (19)
        self.duck(text=[pagina(1)])
        self.assertEqual(busca.noticias_ddg("x"), [achado(1, source="", image="", date="")])
        self.assertEqual(busca.noticias_ddg("x", estrito=True), [])

    def test_chaves_sempre_presentes_e_em_texto(self):
        self.duck(text=[{"title": None}], news=[{"title": "T", "image": "data:image/png;base64,AAAA"}])
        self.assertEqual(busca.buscar_ddg("x"), [{"title": "", "snippet": "", "url": ""}])
        self.assertEqual(busca.noticias_ddg("x"),
                         [{"title": "T", "snippet": "", "url": "", "source": "", "image": "", "date": ""}])

    def test_so_endereco_da_web(self):                                                      # (20)
        maus = ("javascript:alert(1)", "file:///etc/passwd", "https://", "//site.com", "https://si te.com/a",
                "https://bom.com\\@mau.com/", "https://site.com/\x00")
        self.duck(text=[pagina(n, href=mau) for n, mau in enumerate(maus)])
        self.assertEqual([item["url"] for item in busca.buscar_ddg("x")], [""] * len(maus))

    def test_repetidos_saem_pelo_endereco(self):
        self.duck(text=[pagina(1), pagina(1, title="Outro título"), pagina(2, href=""), pagina(3, href="")])
        self.assertEqual([item["title"] for item in busca.buscar_ddg("x")], ["Página 1", "Página 2", "Página 3"])

    def test_limite_entre_1_e_20_e_regiao(self):
        cliente = self.duck(text=[pagina(n) for n in range(30)])
        self.assertEqual([len(busca.buscar_ddg("x", limite)) for limite in (-3, 5, 99)], [1, 5, 20])
        self.assertEqual([pedido[2]["max_results"] for pedido in cliente.pedidos], [1, 5, 20])
        self.assertEqual({pedido[2]["region"] for pedido in cliente.pedidos}, {"br-pt"})

    def test_consulta_vazia_nao_usa_rede(self):
        self.proibir_rede()
        self.assertEqual((busca.buscar_ddg("  "), busca.noticias_ddg(None, estrito=True)), ([], []))

    def test_quem_passa_do_prazo_e_abandonado(self):
        solta = threading.Event()
        self.addCleanup(solta.set)
        self.trocar_em(busca, "PRAZO_DDG_S", 0.05)
        self.trocar_em(busca, "_cliente_ddg", side_effect=lambda: solta.wait(5))
        with self.assertRaisesRegex(busca.BuscaIndisponivel, "demorou demais"):
            busca.buscar_ddg("x", estrito=True)

    def test_pacote_ausente(self):
        with mock.patch.dict(sys.modules, {"ddgs": None}):
            with self.assertRaisesRegex(busca.BuscaIndisponivel, "falta no Jarvis"):
                busca.buscar_ddg("x", estrito=True)


class Noticias(Base):
    LISTA = ("1. **Primeira manchete**\nJornal A, 23/12\nhttps://a.com/1\n\n"
             "2. Segunda manchete\nJornal B, 22/12\nhttps://b.com/2")

    def materias(self, *itens):
        return self.trocar_em(busca, "noticias_ddg", return_value=list(itens))

    def test_sem_consulta_busca_as_de_hoje(self):                                           # (8)
        procurar = self.materias(manchete(1), manchete(2))
        resposta = busca.ferramenta({"mode": "news"}, self.player)
        self.assertEqual(procurar.call_args.args[0], "notícias de hoje")
        self.assertTrue(resposta.startswith("Resultados para: notícias de hoje\n\n1. Manchete 1 [Jornal 1]\nResumo 1\n"))

    def test_tela_e_texto_na_mesma_ordem(self):                                             # (9)
        self.materias(manchete(1), manchete(2, url=""), manchete(3))
        self.ordenar.side_effect = lambda itens: itens[::-1]
        resposta = busca.ferramenta({"mode": "news", "query": "clima"}, self.player)
        self.assertEqual(len(self.player.leituras), 1)
        na_tela = [materia["titulo"] for materia in self.player.leituras[0]]
        no_texto = [linha.split(". ")[1].split(" [")[0] for linha in resposta.splitlines() if "[Jornal" in linha]
        self.assertEqual(na_tela, ["Manchete 3", "Manchete 2", "Manchete 1"])
        self.assertEqual(no_texto, na_tela)
        self.assertEqual(self.player.conteudos, [])

    def test_formato_do_radar(self):
        self.materias(manchete(1, image="https://jornal1.com/f.jpg"), manchete(2, title=""))
        busca.noticias("clima", player=self.player)
        self.assertEqual(self.player.leituras[0], [{
            "titulo": "Manchete 1", "resumo": "Resumo 1", "url": "https://jornal1.com/m", "fonte": "Jornal 1",
            "imagem": "https://jornal1.com/f.jpg", "quando": "2026-12-23", "tema": "clima"}])

    def test_perfil_quebrado_nao_perde_as_noticias(self):                                   # (10)
        self.materias(manchete(1), manchete(2))
        self.ordenar.side_effect = OSError("perfil ilegível")
        self.assertIn("1. Manchete 1", busca.noticias("x", player=self.player))
        self.assertEqual(len(self.player.leituras[0]), 2)

    def test_atrasado_nao_mexe_na_tela(self):                                               # (11)
        solta = threading.Event()
        self.trocar_em(busca, "PRAZO_MANCHETES_S", 0.05)
        self.trocar_em(busca, "noticias_ddg", side_effect=lambda *_a: solta.wait(5) and [manchete(9)])
        google = self.google(do_google(self.LISTA))
        resposta = busca.ferramenta({"mode": "news", "query": "x"}, self.player)
        solta.set()
        self.esperar_threads("busca-noticias")
        self.assertEqual([m["titulo"] for m in self.player.leituras[0]], ["Primeira manchete", "Segunda manchete"])
        self.assertEqual(len(self.player.leituras), 1)
        self.assertIn("https://b.com/2", resposta)
        self.assertEqual(google.call_args.kwargs["prazo_total_ms"], 10_000)

    def test_linha_de_fontes_nao_entra_na_ultima_materia(self):                             # (67)
        self.materias()
        self.google(do_google(self.LISTA, "a.com", "b.com"))
        resposta = busca.ferramenta({"mode": "news", "query": "x"}, self.player)
        self.assertEqual(self.player.leituras[0][-1]["resumo"], "Jornal B, 22/12")
        self.assertNotIn("Fonte:", resposta)

    def test_ia_sem_links_vai_para_o_painel(self):
        self.materias()
        escrito = "Hoje o assunto foi a votação no Congresso, que terminou depois da meia-noite."
        self.google(do_google(escrito))
        self.assertEqual(busca.noticias("política", player=self.player), escrito)
        self.assertEqual(self.player.conteudos, [("Notícias — política", escrito)])

    def test_tudo_falha(self):                                                              # (12) (13)
        self.materias()
        self.google(None, None)
        self.assertEqual(busca.ferramenta({"mode": "news", "query": "x"}, self.player),
                         "Nenhum resultado encontrado para: x")
        self.assertEqual([titulo for titulo, _ in self.player.conteudos], ["Radar indisponível"])
        self.assertEqual(busca.noticias("x"), "")

    def test_janela_sem_leitura_recebe_o_texto(self):
        from jarvis.radar.materia import de_texto
        self.materias(manchete(1), manchete(2))
        janela = types.SimpleNamespace(show_content=mock.Mock(), write_log=mock.Mock())
        escrito = busca.noticias("clima", player=janela)
        janela.show_content.assert_called_once_with("NEWS — clima", escrito)
        # É assim que a janela transforma o texto de volta em matérias.
        self.assertEqual([m["url"] for m in de_texto(escrito, "clima")], ["https://jornal1.com/m", "https://jornal2.com/m"])

    def test_pausa_da_cota_vale_aqui_tambem(self):
        self.materias()
        google = self.google(None)
        self.falha.return_value = "cota"
        busca.noticias("x")
        busca.noticias("x")
        self.assertEqual(google.call_count, 1)

    def test_janela_que_quebra_nao_derruba(self):
        self.materias(manchete(1))
        self.player.show_news = mock.Mock(side_effect=RuntimeError("janela fechada"))
        self.assertEqual(busca.noticias("x", player=self.player), "")


class Chamadores(Base):
    @so_com("paineis.fontes")
    def test_painel_de_pesquisa(self):
        from jarvis.paineis import fontes
        from jarvis.rotina import cache
        self.addCleanup(cache.invalidar, "painel:pesquisa:")
        cliente = self.duck(text=[pagina(1), pagina(2), pagina(3)])
        achado = fontes._pesquisa({"consulta": "gatos de teste", "limite": 2}, None)
        self.assertEqual([(item["titulo"], item["url"], item["resumo"], item["fonte"]) for item in achado["itens"]],
                         [("Página 1", "https://site1.com/a", "Trecho 1", "site1.com"),
                          ("Página 2", "https://site2.com/a", "Trecho 2", "site2.com")])
        self.assertEqual(cliente.pedidos[0][2]["max_results"], 2)
        self.duck(text=ConnectionError("caiu"))
        with self.assertRaisesRegex(fontes.Recusa, "Confira a internet"):
            fontes._pesquisa({"consulta": "outra de teste"}, None)

    def test_radar_acha_a_pagina_do_jornal(self):
        from jarvis.radar import materia
        self.trocar_em(materia, "_decodificar_google", return_value="")
        self.trocar_em(materia, "_ORIGINAIS", type(materia._ORIGINAIS)())
        cliente = self.duck(text=[pagina(1, title="Outra coisa"), pagina(2, title="Congresso aprova reforma hoje",
                                                                         href="https://www.jornal.com/reforma")])
        item = {"titulo": "Congresso aprova reforma", "url": "https://news.google.com/rss/articles/abc",
                "fonte_url": "https://jornal.com"}
        self.assertEqual(materia._original(item), "https://www.jornal.com/reforma")
        self.assertEqual(cliente.pedidos[0][1:], ("Congresso aprova reforma site:jornal.com",
                                                  {"region": "br-pt", "max_results": 3}))


class Sigilo(Base):
    def test_consulta_nao_vai_para_o_console(self):
        self.google(RuntimeError("falhou ao procurar segredo da pessoa"))
        self.duck(text=ConnectionError("https://duck/?q=segredo"))
        busca.ferramenta({"query": "segredo da pessoa"}, self.player)
        self.assertNotIn("segredo", self.console.getvalue())
        self.assertIn("segredo", self.player.registro[0])


if __name__ == "__main__":
    unittest.main()
