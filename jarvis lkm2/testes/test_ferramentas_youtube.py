"""O YouTube sem YouTube: yt_dlp, legenda, IA e navegador simulados. Os números são os casos da especificação."""

import io
import json
import sys
import threading
import types
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from testes import so_com  # noqa: E402
from testes.apoio_midia import Player, SemMundo, ler  # noqa: E402
from jarvis import lembretes, parte, plataforma  # noqa: E402
from jarvis.ferramentas import controle_janelas, tocador, youtube, youtube_aberto  # noqa: E402
from jarvis.nucleo import ia  # noqa: E402

ID, OUTRO = "dQw4w9WgXcQ", "aaaaaaaaaaa"
PAGINA = f"https://www.youtube.com/watch?v={ID}"


def video(ident=ID, titulo="Um vídeo", url=""):
    return {"id": ident, "title": titulo, "url": url or f"https://www.youtube.com/watch?v={ident}"}


class Faixa:
    """Uma legenda como a biblioteca a entrega."""

    def __init__(self, idioma, *trechos, automatica=False):
        self.language_code, self.is_generated, self.trechos = idioma, automatica, trechos

    def fetch(self):
        return [types.SimpleNamespace(text=trecho, start=0.0, duration=1.0) for trecho in self.trechos]


class Base(SemMundo):
    def setUp(self):
        super().setUp()
        self.aberto = self.trocar_em(youtube_aberto, "video_aberto", return_value=None)
        self.consultar = self.trocar_em(youtube, "consultar", return_value={"entries": []})
        self.trocar_em(ia, "ultima_falha", return_value="")
        self.resumir = self.trocar_em(ia, "texto", return_value="É sobre gatos.")
        self.trocar_em(urllib.request, "urlopen", side_effect=OSError("sem rede"))
        self.anunciar = self.trocar_em(lembretes, "anunciar")
        self.player = Player()

    def usar(self, acao="", **campos):
        return ler(youtube.ferramenta({"action": acao, **campos}, self.player))

    def legendas(self, *faixas, erro=None):
        """Põe no lugar da biblioteca uma que só conhece estas faixas."""
        lista = mock.Mock(side_effect=erro, return_value=list(faixas))
        biblioteca = types.SimpleNamespace(YouTubeTranscriptApi=lambda: types.SimpleNamespace(list=lista))
        troca = mock.patch.dict(sys.modules, {"youtube_transcript_api": biblioteca})
        troca.start()
        self.addCleanup(troca.stop)
        return lista

    def oembed(self, titulo, canal="Canal"):
        ficha = json.dumps({"title": titulo, "author_name": canal}).encode()
        return self.trocar_em(urllib.request, "urlopen", side_effect=lambda *_a, **_k: io.BytesIO(ficha))


class Links(Base):
    def test_formatos_aceitos(self):                                                        # 24
        for link in (PAGINA, f"https://youtu.be/{ID}?si=x", f"https://www.youtube.com/embed/{ID}",
                     f"https://m.youtube.com/shorts/{ID}", f"https://youtube.com/live/{ID}?feature=share",
                     f"http://www.youtube.com/v/{ID}", ID, f"youtu.be/{ID}", f"  {PAGINA}&list=PL1&t=30 ",
                     f"https://www.youtube-nocookie.com/embed/{ID}"):
            self.assertEqual(youtube.id_do_video(link), ID, link)

    def test_o_que_nao_e_video(self):
        for link in (f"https://mal.com/?u=youtube.com/watch?v={ID}", f"https://youtube.com.mal.com/watch?v={ID}",
                     f"https://mal.com/youtu.be/{ID}", f"https://naoyoutube.com/watch?v={ID}", "https://www.youtube.com/",
                     "https://www.youtube.com/@canal", "https://www.youtube.com/playlist?list=PL123456789",
                     "https://www.youtube.com/embed/videoseries?list=PL1", f"ftp://youtube.com/watch?v={ID}",
                     "https://www.youtube.com/watch?v=curto", "", None, "um vídeo de gatos"):
            self.assertEqual(youtube.id_do_video(link), "", link)

    def test_primeiro_video_pula_short(self):                                               # 25
        self.consultar.return_value = {"entries": [None, video(OUTRO, url=f"https://www.youtube.com/shorts/{OUTRO}"), video()]}
        self.assertEqual(youtube.primeiro_video("gatos"), PAGINA)
        self.assertEqual(self.consultar.call_args, mock.call("ytsearch5:gatos", extract_flat=True))

    def test_primeiro_video_sem_achar(self):                                                # 26
        self.assertEqual(youtube.primeiro_video("   "), "")
        self.consultar.assert_not_called()
        for resposta in ({}, {"entries": None}, {"entries": [video("UC-canal-de-24-letras-xx")]}):
            self.consultar.return_value = resposta
            self.assertEqual(youtube.primeiro_video("x"), "")
        self.consultar.side_effect = RuntimeError("o YouTube recusou")
        self.assertEqual(youtube.primeiro_video("x"), "")

    def test_procura_que_demora_e_abandonada(self):
        solta = threading.Event()
        self.addCleanup(solta.set)
        self.trocar_em(youtube, "PRAZO_PROCURA_S", 0.05)
        self.consultar.side_effect = lambda *_a, **_k: solta.wait(5)
        self.assertEqual(youtube.primeiro_video("x"), "")


class ConsultaAoYtDlp(SemMundo):
    def test_so_consulta_e_nao_escreve_no_console(self):
        recebidas = {}

        class YoutubeDL:
            def __init__(self, opcoes):
                recebidas.update(opcoes)

            def __enter__(self):
                return self

            def __exit__(self, *_erro):
                pass

            def extract_info(self, alvo, download):
                recebidas["logger"].error("https://rr1.googlevideo.com/?ip=1.2.3.4")
                return {"alvo": alvo, "download": download}

        self.trocar_em(plataforma, "achar_programa", side_effect=lambda nome: "/x/node" if nome == "node" else "")
        with mock.patch.dict(sys.modules, {"yt_dlp": types.SimpleNamespace(YoutubeDL=YoutubeDL)}):
            self.assertEqual(youtube.consultar("ytsearch1:x", retries=1), {"alvo": "ytsearch1:x", "download": False})
        self.assertEqual((recebidas["noplaylist"], recebidas["socket_timeout"], recebidas["retries"]), (True, 10, 1))
        self.assertEqual(recebidas["js_runtimes"], {"node": {"path": "/x/node"}})
        self.assertEqual(self.console.getvalue(), "")


class Tocar(Base):
    def test_abre_o_video_achado(self):                                                     # 27
        self.consultar.return_value = {"entries": [video(titulo="Clipe & cia")]}
        resposta = self.usar("play", query="clipe")
        self.assertTrue(resposta["ok"])
        self.assertIn("Clipe & cia", resposta["detalhe"])
        self.assertEqual(self.paginas, [PAGINA])
        self.assertEqual(self.player.registro, ["SYS: YouTube, play: clipe"])

    def test_sem_achar_abre_a_busca(self):                                                  # 28
        resposta = self.usar(query="a & b")
        self.assertEqual(self.paginas, ["https://www.youtube.com/results?search_query=a+%26+b&sp=EgIQAQ%3D%3D"])
        self.assertTrue(resposta["ok"])
        self.assertIn("quem escolhe é você", resposta["detalhe"])

    def test_navegador_que_nao_abre(self):                                                  # 29
        self.consultar.return_value = {"entries": [video()]}
        self.sem_navegador()
        self.assertFalse(self.usar("play", query="x")["ok"])
        self.outro_navegador.assert_called_once_with(PAGINA)
        self.outro_navegador.return_value = True
        self.assertTrue(self.usar("play", query="x")["ok"])

    def test_so_o_link(self):
        self.assertTrue(self.usar("play", url="youtube.com/@canal")["ok"])
        self.assertEqual(self.paginas, ["https://youtube.com/@canal"])
        for link in ("", "https://mal.com/x", "javascript:alert(1)"):
            self.assertFalse(self.usar("play", url=link)["ok"], link)
        self.assertEqual(len(self.paginas), 1)

    def test_nulos_e_link_no_campo_errado(self):
        self.assertFalse(ler(youtube.ferramenta({"action": None, "query": None}))["ok"])
        self.assertFalse(ler(youtube.ferramenta(None))["ok"])
        self.assertTrue(self.usar(" PLAY ", query=PAGINA)["ok"])
        self.assertEqual(self.paginas, [PAGINA])

    def test_acao_desconhecida(self):                                                       # 38
        resposta = self.usar("xyz")
        self.assertFalse(resposta["ok"])
        for acao in ("play", "summarize", "get_info", "trending"):
            self.assertIn(acao, resposta["detalhe"])


class EmAlta(Base):
    def test_abre_as_paradas_sem_inventar_lista(self):                                      # 78
        resposta = self.usar("trending")
        self.assertTrue(resposta["ok"])
        self.assertEqual((self.paginas, resposta["regiao"]), (["https://charts.youtube.com/"], "BR"))
        self.assertIn("não tem mais a lista geral", resposta["detalhe"])

    def test_pais_pedido_e_pais_do_idioma(self):
        self.assertEqual(self.usar("trending", region="pt")["regiao"], "PT")
        self.falar("German")
        self.assertEqual(self.usar("trending", region="Alemanha")["regiao"], "DE")
        self.sem_navegador()
        self.assertFalse(self.usar("trending")["ok"])


class Dados(Base):
    COMPLETA = {"title": "Aula", "channel": "Escola", "duration": 4503.0, "view_count": 1234567, "like_count": None,
                "upload_date": "20251224"}

    def test_completo(self):
        self.consultar.return_value = self.COMPLETA
        self.assertEqual(youtube.dados_do_video(ID), {
            "titulo": "Aula", "canal": "Escola", "duracao_s": 4503, "visualizacoes": 1234567,
            "publicado": "2025-12-24", "url": PAGINA})

    def test_rapido_nao_consulta_o_ytdlp(self):                                             # 36
        self.oembed('Gatos & "cães"')
        self.assertEqual(youtube.dados_do_video(ID, completo=False),
                         {"titulo": 'Gatos & "cães"', "canal": "Canal", "url": PAGINA})
        self.consultar.assert_not_called()

    def test_completo_que_falha_usa_o_rapido(self):
        self.oembed("Título")
        self.consultar.side_effect = RuntimeError("recusou")
        self.assertEqual(youtube.dados_do_video(ID)["titulo"], "Título")

    def test_nada_respondeu(self):                                                          # 70
        self.consultar.side_effect = RuntimeError("recusou")
        self.assertEqual(youtube.dados_do_video(ID), {})
        self.assertEqual(youtube.dados_do_video("não é um id"), {})
        self.assertFalse(self.usar("get_info", url=PAGINA)["ok"])

    def test_get_info_que_demora_responde_no_prazo(self):
        solta = threading.Event()
        self.addCleanup(solta.set)
        self.trocar_em(youtube, "RESPOSTA_S", 0.05)
        self.consultar.side_effect = lambda *_a, **_k: solta.wait(5)
        self.assertFalse(self.usar("get_info", url=PAGINA)["ok"])

    def test_get_info_diz_duracao_e_numeros(self):                                          # 37
        self.consultar.return_value = self.COMPLETA
        resposta = self.usar("get_info", url=PAGINA)
        self.assertEqual(resposta["detalhe"], '"Aula", do canal Escola, com 1:15:03 de duração. Tem 1.234.567 visualizações.')
        self.assertEqual(resposta["duracao_s"], 4503)
        self.assertEqual(self.player.falas, [])


class Legenda(Base):
    def test_idioma_da_pessoa_antes_do_ingles_feito_a_mao(self):                            # 35
        self.legendas(Faixa("en", "hello"), Faixa("pt", "olá", automatica=True))
        self.assertEqual(youtube.transcricao(ID), "olá")

    def test_ordem_das_faixas(self):
        frances, ingles = Faixa("fr", "salut"), Faixa("en-GB", "hello", automatica=True)
        manual, automatica = Faixa("pt-BR", "feita por gente"), Faixa("pt", "automática", automatica=True)
        for faixas, esperado in (((automatica, ingles, manual), "feita por gente"), ((frances, ingles), "hello"),
                                 ((frances,), "salut")):
            self.legendas(*faixas)
            self.assertEqual(youtube.transcricao(PAGINA), esperado)
        self.falar("Japanese")
        self.legendas(ingles, Faixa("ja", "やあ"))
        self.assertEqual(youtube.transcricao(ID), "やあ")

    def test_texto_corrido_sem_marcas_de_som(self):
        self.legendas(Faixa("pt", "[Música]", "primeira\nlinha", "segunda [aplausos] linha ♪"))
        self.assertEqual(youtube.transcricao(ID), "primeira linha segunda linha")

    def test_falha_vira_vazio(self):
        self.legendas(erro=RuntimeError("mudou tudo"))
        self.assertEqual(youtube.transcricao(ID), "")
        self.assertEqual(youtube.transcricao("https://mal.com"), "")

    def test_demora_vira_vazio(self):
        solta = threading.Event()
        self.addCleanup(solta.set)
        self.trocar_em(youtube, "PRAZO_LEGENDA_S", 0.05)
        self.legendas(erro=lambda _ident: solta.wait(5) and [])
        self.assertEqual(youtube.transcricao(ID), "")

    def test_nomes_de_erro_existem_na_biblioteca(self):
        import youtube_transcript_api
        for nome in ("TranscriptsDisabled", "NoTranscriptFound", "VideoUnavailable", "VideoUnplayable", "InvalidVideoId",
                     "AgeRestricted"):
            self.assertTrue(hasattr(youtube_transcript_api, nome), nome)


class Resumo(Base):
    def setUp(self):
        super().setUp()
        self.legendas(Faixa("pt", "o gato subiu", "no telhado"))
        self.oembed("Gatos")

    def test_resume_uma_vez_so(self):                                                       # 30
        with mock.patch.dict(sys.modules, {"tkinter": None}):
            resposta = self.usar("summarize", url=PAGINA)
        self.assertEqual((resposta["resumo"], resposta["titulo"], resposta["url"], resposta["parcial"]),
                         ("É sobre gatos.", "Gatos", PAGINA, False))
        self.assertEqual(len(self.player.falas), 1)
        self.assertNotIn("É sobre gatos", self.player.falas[0] + resposta["detalhe"])
        self.assertEqual(self.player.conteudos, [("Resumo — Gatos", "É sobre gatos.")])
        chamada = self.resumir.call_args
        self.assertEqual(chamada.args, ("o gato subiu no telhado",))
        self.assertEqual({**chamada.kwargs, "config": ""},
                         {"nivel": ia.CAPAZ, "config": "", "prazo_ms": 60_000, "prazo_total_ms": 60_000})
        self.assertIn("Brazilian Portuguese", chamada.kwargs["config"]["system_instruction"])

    def test_idioma_configurado_e_nao_o_do_video(self):
        self.falar("Italian")
        self.usar("summarize", url=PAGINA)
        self.assertIn("in Italian,", self.resumir.call_args.kwargs["config"]["system_instruction"])

    def test_sem_video_nenhum_pede_o_link(self):                                            # 31
        resposta = self.usar("summarize")
        self.assertFalse(resposta["ok"])
        self.assertIn("link", resposta["detalhe"])
        self.assertFalse(self.usar("summarize", query="vídeo que não existe")["ok"])
        self.resumir.assert_not_called()

    def test_ordem_de_escolha_do_video(self):
        na_tela = self.trocar_em(tocador, "pagina_atual", return_value=PAGINA)
        self.aberto.return_value = {"url": f"https://www.youtube.com/watch?v={OUTRO}", "titulo": "Do navegador"}
        self.assertEqual(self.usar("summarize", url="Atual")["url"], PAGINA)
        na_tela.return_value = ""
        resposta = self.usar("summarize")
        self.assertEqual((resposta["url"][-11:], resposta["titulo"]), (OUTRO, "Do navegador"))
        self.aberto.return_value = None
        self.consultar.return_value = {"entries": [video(titulo="Achado")]}
        self.assertEqual(self.usar("summarize", query="gatos")["titulo"], "Achado")

    def test_link_errado_nao_vira_resumo_de_outro_video(self):                              # 68
        self.aberto.return_value = {"url": PAGINA, "titulo": "Outro"}
        lista = self.legendas(Faixa("pt", "x"))
        motivos = {self.usar("summarize", url=link)["detalhe"] for link in
                   ("https://vimeo.com/123", "https://www.youtube.com/@canal")}
        self.assertEqual(len(motivos), 2)
        lista.assert_not_called()

    def test_legenda_longa(self):                                                           # 32
        self.legendas(Faixa("pt", "palavra " * 12_500))
        resposta = self.usar("summarize", url=PAGINA)
        enviada = self.resumir.call_args.args[0]
        self.assertLessEqual(len(enviada), 80_000)
        self.assertGreater(len(enviada), 79_900)
        self.assertTrue(enviada.endswith("palavra"))
        self.assertTrue(resposta["parcial"])
        self.assertIn("só o começo", resposta["detalhe"])

    def test_salvar_nunca_sobrescreve(self):                                                # 33
        mesa = self.pasta()
        self.trocar_em(plataforma, "pasta_mesa", return_value=mesa)
        congelado = mock.Mock(now=mock.Mock(return_value=youtube.datetime(2026, 12, 23, 10, 0)))
        self.trocar_em(youtube, "datetime", congelado)
        arquivos = [self.usar("summarize", url=PAGINA, save=dito)["arquivo"] for dito in (True, "true")]
        self.assertEqual([Path(a).name for a in arquivos],
                         ["resumo-youtube-20261223-100000.txt", "resumo-youtube-20261223-100000-2.txt"])
        self.assertEqual(self.paginas, arquivos)
        self.assertEqual(Path(arquivos[0]).read_text("utf-8"),
                         f"Gatos\n{PAGINA}\n23/12/2026 10:00\n\nÉ sobre gatos.\n")

    def test_gravacao_que_falha_nao_perde_o_resumo(self):
        self.trocar_em(plataforma, "pasta_mesa", return_value=self.pasta() / "sem mesa")
        resposta = self.usar("summarize", url=PAGINA, save=True)
        self.assertTrue(resposta["ok"])
        self.assertEqual(resposta["resumo"], "É sobre gatos.")
        self.assertIn("não consegui salvar", resposta["detalhe"])
        self.assertNotIn("arquivo", resposta)

    def test_ia_sem_resposta_nao_grava_nada(self):                                          # 34
        mesa = self.pasta()
        self.trocar_em(plataforma, "pasta_mesa", return_value=mesa)
        self.resumir.return_value = ""
        resposta = self.usar("summarize", url=PAGINA, save=True)
        self.assertFalse(resposta["ok"])
        self.assertIn("Li a legenda", resposta["detalhe"])
        self.assertEqual((list(mesa.iterdir()), self.player.conteudos, self.paginas), ([], [], []))

    def test_motivos_de_nao_haver_legenda(self):                                            # 69
        desligada, bloqueado = type("TranscriptsDisabled", (Exception,), {}), type("IpBlocked", (Exception,), {})
        detalhes = []
        for erro in (desligada(), bloqueado()):
            self.legendas(erro=erro)
            detalhes.append(self.usar("summarize", url=PAGINA)["detalhe"])
        with mock.patch.dict(sys.modules, {"youtube_transcript_api": None}):
            detalhes.append(self.usar("summarize", url=PAGINA)["detalhe"])
        self.assertEqual(len(set(detalhes)), 3)
        self.assertNotRegex(" ".join(detalhes), r"pip|install|terminal")
        self.resumir.assert_not_called()

    def test_demora_responde_logo_e_avisa_no_fim(self):
        solta = threading.Event()
        self.trocar_em(youtube, "RESPOSTA_S", 0.05)
        self.resumir.side_effect = lambda *_a, **_k: solta.wait(5) and "Resumo tardio."
        resposta = self.usar("summarize", url=PAGINA)
        self.assertEqual((resposta["ok"], resposta["estado"]), (True, "resumindo"))
        self.anunciar.assert_not_called()
        solta.set()
        self.esperar_threads("youtube-resumo")
        titulo, _texto, instrucao = self.anunciar.call_args.args
        self.assertEqual(titulo, "Resumo do vídeo")
        self.assertIn("Resumo tardio.", instrucao)
        self.assertEqual(self.player.conteudos, [("Resumo — Gatos", "Resumo tardio.")])

    def test_demora_que_acaba_em_falha_tambem_avisa(self):
        solta = threading.Event()
        self.trocar_em(youtube, "RESPOSTA_S", 0.05)
        self.resumir.side_effect = lambda *_a, **_k: solta.wait(5) and ""
        self.usar("summarize", url=PAGINA)
        solta.set()
        self.esperar_threads("youtube-resumo")
        self.assertIn("não consegui resumir", self.anunciar.call_args.args[1])

    def test_sem_voz_nem_janela(self):
        self.assertTrue(ler(youtube.ferramenta({"action": "summarize", "url": PAGINA}))["ok"])


class VideoAberto(Base):
    def test_achado_pelo_titulo_da_janela(self):
        self.trocar_em(controle_janelas, "abertas", return_value=[{"titulo": "Sem nada", "id": 2},
                                                                   {"titulo": "(3) Aula de gatos - YouTube - Chrome", "id": 1}])
        self.trocar_em(youtube_aberto, "_url_do_navegador", return_value="")
        self.consultar.return_value = {"entries": [video()]}
        self.assertEqual(VIDEO_ABERTO(), {"url": PAGINA, "titulo": "Aula de gatos"})

    @so_com("mapa_mental")
    def test_o_mapa_mental_usa_a_legenda_e_o_titulo(self):
        mapa_mental = parte("mapa_mental")
        self.legendas(Faixa("pt", "fala do vídeo"))
        self.oembed("Aula & cia")
        fonte = mapa_mental.preparar_fonte("mapa desse vídeo", PAGINA)
        self.assertEqual((fonte["titulo"], fonte["material"]), ("Aula & cia", "fala do vídeo"))
        self.legendas()
        with self.assertRaisesRegex(ValueError, "não tem legenda"):
            mapa_mental.preparar_fonte("", PAGINA)


VIDEO_ABERTO = youtube_aberto.video_aberto     # a função de verdade; nos testes o nome no módulo é trocado

if __name__ == "__main__":
    unittest.main()
