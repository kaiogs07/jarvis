"""O vídeo na tela com janela e yt_dlp de mentira. Os números são os casos da especificação."""

import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from testes.apoio_midia import Player, SemMundo, ler  # noqa: E402
from jarvis import completo, parte, plataforma  # noqa: E402
from jarvis.ferramentas import tocador, youtube  # noqa: E402

ID = "dQw4w9WgXcQ"
PAGINA = f"https://www.youtube.com/watch?v={ID}"
SEGREDO = "https://rr1.googlevideo.com/videoplayback?ip=203.0.113.9&sig=ASSINATURA"


def formato(nome, linhas=0, imagem=True, som=False, **mais):
    return {"url": f"{SEGREDO}&f={nome}", "protocol": "https", "height": linhas or None, "ext": "mp4" if imagem else "m4a",
            "vcodec": "avc1.4d401f" if imagem else "none", "acodec": "mp4a.40.2" if som else "none", "tbr": 100, **mais}


def ficha(*formatos, **mais):
    return {"id": ID, "title": "Trailer de Duna", "webpage_url": PAGINA, "duration": 120.0,
            "formats": list(formatos) or [formato("junto", 720, som=True)], **mais}


class Base(SemMundo):
    def setUp(self):
        super().setUp()
        self.trocar_em(tocador, "_abrindo", None)
        self.trocar_em(tocador, "_ultimo", ("", ""))
        self.trocar_em(tocador, "ESPERA_NA_HORA_S", 0.1)
        self.trocar_em(tocador, "ESPERA_DEPOIS_S", 0.1)
        self.extrair = self.trocar_em(tocador, "_extrair", return_value=ficha())
        self.addCleanup(self.esperar_threads, "tocador")
        self.casa = self.pasta()
        self.trocar_em(Path, "home", return_value=self.casa)
        self.trocar_em(plataforma, "pasta_downloads", return_value=self.casa / "Downloads")
        self.trocar_em(plataforma, "pasta_mesa", return_value=self.casa / "Mesa")
        if videos := parte("videos"):
            self.trocar_em(videos, "pastas", return_value=[self.casa / "Extra"])
        self.player = Player()

    def usar(self, acao="play", player=None, **campos):
        return ler(tocador.ferramenta({"action": acao, **campos}, player or self.player))

    def arquivo(self, *partes):
        caminho = self.casa.joinpath(*(partes or ("férias.mp4",)))
        caminho.parent.mkdir(exist_ok=True)
        caminho.write_bytes(b"")
        return str(caminho)

    def segurar(self, resultado=None):
        """Prende a consulta ao YouTube até o teste soltar."""
        solta = threading.Event()
        self.addCleanup(solta.set)
        self.extrair.side_effect = lambda _alvo: solta.wait(5) and (resultado or ficha())

        def soltar():
            solta.set()
            self.esperar_threads("tocador")
        return soltar

    def sem_segredo(self, *escritos):
        for escrito in (*escritos, self.console.getvalue(), *self.player.registro, *self.player.falas):
            self.assertNotIn("googlevideo", str(escrito))
            self.assertNotIn("203.0.113.9", str(escrito))


class ArquivoOuEndereco(Base):
    def test_arquivo_com_aspas_toca_sem_som(self):                                          # 40
        caminho = self.arquivo()
        resposta = self.usar(source=f' "{caminho}" ')
        self.assertEqual((resposta["ok"], resposta["estado"]), (True, "tocando"))
        self.assertEqual(self.player.videos, [
            {"fonte": caminho, "titulo": "férias.mp4", "mudo": True, "som": "", "inicio_ms": 0}])

    def test_til_e_link_de_arquivo(self):
        caminho = self.arquivo("um filme.mkv")
        with mock.patch.dict("os.environ", {"HOME": str(self.casa), "USERPROFILE": str(self.casa)}):
            self.assertTrue(self.usar(source="~/um filme.mkv")["ok"])
        self.assertTrue(self.usar(source=Path(caminho).as_uri())["ok"])
        self.assertEqual([video["fonte"] for video in self.player.videos], [caminho] * 2)

    def test_arquivo_que_a_janela_recusa(self):                                             # 41
        self.player.recusa = True
        resposta = self.usar(source=self.arquivo())
        self.assertEqual((resposta["ok"], resposta["estado"]), (False, "nada"))

    def test_outro_video_na_tela_nao_engana(self):                                          # 71
        self.player = Player(fonte="/outro.mp4", recusa=True)
        resposta = self.usar(source=self.arquivo())
        self.assertEqual((resposta["ok"], resposta["estado"]), (False, "tocando"))

    def test_janela_antiga_sem_video_source(self):
        janela = types.SimpleNamespace(show_video=mock.Mock(), video_is_playing=lambda: True)
        self.assertTrue(self.usar(player=janela, source=self.arquivo())["ok"])

    def test_janela_que_da_erro(self):
        self.player.show_video = mock.Mock(side_effect=RuntimeError("fechada"))
        self.assertFalse(self.usar(source=self.arquivo())["ok"])

    def test_caminho_ruim_nunca_vira_busca(self):                                           # 42
        texto = self.arquivo("contrato.pdf")
        for caminho in ("/nao/existe.mp4", "~/nao existe.mp4", "C:\\Users\\nina\\segredo.mp4", texto, str(self.casa),
                        "videos/segredo.mp4", "inexistente.mp4", "./x.mp4"):
            resposta = self.usar(source=caminho)
            self.assertFalse(resposta["ok"], caminho)
        self.extrair.assert_not_called()
        self.assertEqual((self.player.videos, self.paginas), ([], []))

    def test_so_o_nome_procura_nas_pastas(self):
        achados = [self.arquivo(pasta, f"{pasta}.mp4") for pasta in ("Downloads", "Mesa", *(["Extra"] if completo() else []))]
        self.arquivo("Downloads", "guardado.mp4")
        (self.casa / "Downloads" / "sub").mkdir()
        (self.casa / "Downloads" / "sub" / "fundo.mp4").write_bytes(b"")
        for caminho in achados:
            self.assertTrue(self.usar(source=Path(caminho).name.upper())["ok"])
        self.assertEqual([video["fonte"] for video in self.player.videos], achados)
        self.assertFalse(self.usar(source="fundo.mp4")["ok"])

    def test_pasta_de_videos_de_cada_sistema(self):
        for mac, pasta in ((True, "Movies"), (False, "Videos"), (False, "Vídeos")):
            caminho = self.arquivo(pasta, f"de {mac} {pasta}.mp4")
            with mock.patch.object(plataforma, "MAC", mac):
                self.assertTrue(self.usar(source=Path(caminho).name)["ok"], pasta)

    def test_acento_separado_no_nome(self):
        import unicodedata
        self.arquivo("Downloads", unicodedata.normalize("NFD", "férias.mp4"))
        self.assertTrue(self.usar(source=unicodedata.normalize("NFC", "férias.mp4"))["ok"])

    def test_endereco_de_midia(self):
        resposta = self.usar(source="https://site.com/v/meu%20v%C3%ADdeo.mp4?token=abc")
        self.assertEqual(resposta["titulo"], "meu vídeo.mp4")
        self.assertTrue(self.usar(source="https://site.com/ao-vivo.m3u8")["ok"])
        self.extrair.assert_not_called()

    def test_titulo_ate_oitenta(self):
        self.usar(source=f"https://site.com/{'a' * 200}.mp4")
        self.assertEqual(len(self.player.videos[0]["titulo"]), 80)

    def test_recusados(self):                                                               # 56
        for fonte in ("\\\\servidor\\x.mp4", "//servidor/x.mp4", "file://srv/x.mp4", "file:////srv/pasta/x.mp4",
                      "http://127.0.0.1:8765/x.mp4", "http://127.1/x.mp4", "http://2130706433/x.mp4", "javascript:1",
                      "http://localhost:8000/", "http://[::1]/x.mp4", "http://[::ffff:127.0.0.1]/x.mp4", "http://0.0.0.0/x.mp4",
                      "ftp://site.com/x.mp4", "http://", "https://bom.com\\@mau.com/x.mp4", "data:text/html,oi"):
            self.assertFalse(self.usar(source=fonte)["ok"], fonte)
        self.extrair.assert_not_called()
        self.assertEqual((self.player.videos, self.paginas), ([], []))


class SegundoPlano(Base):
    def test_responde_logo_e_abre_depois(self):                                             # 43
        soltar = self.segurar()
        inicio = time.monotonic()
        resposta = self.usar(source="trailer de Duna")
        self.assertLess(time.monotonic() - inicio, 0.2)
        self.assertEqual((resposta["ok"], resposta["estado"]), (True, "abrindo"))
        self.assertEqual(self.player.videos, [])
        soltar()
        self.assertEqual(self.player.videos, [{"fonte": f"{SEGREDO}&f=junto", "titulo": "Trailer de Duna", "mudo": True,
                                               "som": "", "inicio_ms": 0}])
        self.extrair.assert_called_once_with("ytsearch1:trailer de Duna")
        self.assertEqual(self.player.falas, [])
        self.sem_segredo(resposta)

    def test_fechar_antes_de_abrir(self):                                                   # 44
        soltar = self.segurar()
        self.usar(source="trailer de Duna")
        resposta = self.usar("stop")
        self.assertEqual((resposta["ok"], resposta["estado"]), (True, "fechado"))
        self.assertIn("Cancelei", resposta["detalhe"])
        soltar()
        self.assertEqual((self.player.videos, self.player.falas, self.paginas), ([], [], []))

    def test_pedido_novo_ganha(self):                                                       # 45
        soltar = self.segurar()
        self.usar(source="trailer de Duna")
        caminho = self.arquivo()
        self.assertTrue(self.usar(source=caminho)["ok"])
        soltar()
        self.assertEqual([video["fonte"] for video in self.player.videos], [caminho])
        self.assertEqual(self.paginas, [])

    def test_pedido_recusado_nao_cancela_o_que_abria(self):
        soltar = self.segurar()
        self.usar(source="trailer de Duna")
        self.assertFalse(self.usar(source="/nao/existe.mp4")["ok"])
        soltar()
        self.assertEqual(len(self.player.videos), 1)

    def test_som_e_ponto_pedidos_durante_a_abertura(self):                                  # 46
        soltar = self.segurar()
        self.usar(source="trailer de Duna")
        self.assertIn("microfone", self.usar("unmute")["detalhe"])
        self.assertIn("2:00", self.usar("seek", seconds=120)["detalhe"])
        for acao in ("pause", "resume", "forward", "back"):
            resposta = self.usar(acao)
            self.assertEqual((resposta["ok"], resposta["estado"]), (False, "abrindo"), acao)
        soltar()
        self.assertEqual((self.player.videos[0]["mudo"], self.player.videos[0]["inicio_ms"]), (False, 120_000))
        self.assertEqual(self.player.comandos, [])

    def test_ponto_escrito_no_link(self):                                                   # 52
        for link, esperado in ((f"{PAGINA}&t=120", 120_000), (f"youtu.be/{ID}?t=1m5s", 65_000),
                               (f"https://www.youtube.com/embed/{ID}?start=30", 30_000), (f"{PAGINA}#t=1h2m3s", 3_723_000),
                               (f"{PAGINA}&t=abc", 0), ("https://vimeo.com/1?t=9", 0)):
            self.usar(source=link)
            self.esperar_threads("tocador")
            self.assertEqual(self.player.videos[-1]["inicio_ms"], esperado, link)

    def test_falha_abre_o_navegador_sem_mostrar_endereco(self):                             # 50
        self.extrair.side_effect = RuntimeError(f"HTTP Error 403: {SEGREDO}")
        self.usar(source="trailer & cia")
        self.esperar_threads("tocador")
        self.assertEqual(self.paginas, [youtube.pagina_da_busca("trailer & cia")])
        self.assertEqual(len(self.player.falas), 1)
        self.assertTrue(self.player.falas[0].startswith("Tell the user"))
        self.assertNotIn("http", self.player.falas[0])
        self.sem_segredo()

    def test_link_que_falha_abre_a_propria_pagina(self):
        self.extrair.side_effect = RuntimeError("Private video. Sign in")
        self.usar(source=PAGINA)
        self.esperar_threads("tocador")
        self.assertEqual(self.paginas, [PAGINA])
        self.assertIn("privado", self.player.falas[0])

    def test_sem_navegador_a_fala_nao_diz_que_abriu(self):
        self.extrair.side_effect = RuntimeError("x")
        self.sem_navegador()
        self.usar(source="trailer")
        self.esperar_threads("tocador")
        self.assertIn("também não abriu", self.player.falas[0])

    def test_nada_encontrado(self):                                                         # 76
        self.extrair.return_value = {"entries": []}
        self.usar(source="xyz sem resultado")
        self.esperar_threads("tocador")
        self.assertEqual(self.paginas, [youtube.pagina_da_busca("xyz sem resultado")])
        self.assertIn(tocador.MOTIVOS["nada_encontrado"], self.player.falas[0])

    def test_player_sem_voz(self):                                                          # 57
        self.extrair.side_effect = RuntimeError("x")
        janela = types.SimpleNamespace(show_video=mock.Mock(), video_is_playing=lambda: False)
        with mock.patch.object(threading, "excepthook") as solta:
            self.usar(player=janela, source="trailer")
            self.esperar_threads("tocador")
        solta.assert_not_called()

    def test_janela_que_recusa_o_video_achado(self):
        self.player.recusa = True
        self.usar(source="trailer")
        self.esperar_threads("tocador")
        self.assertIn(tocador.MOTIVOS["tela"], self.player.falas[0])
        self.sem_segredo()


class Resolver(Base):
    def escolher(self, *formatos):
        self.extrair.return_value = ficha(*formatos)
        achado = tocador.resolver("x")
        return tuple(achado[chave].rpartition("&f=")[2] for chave in ("video", "som")) if achado["ok"] else achado["motivo"]

    def test_campos(self):
        self.assertEqual(tocador.resolver("trailer"), {
            "ok": True, "video": f"{SEGREDO}&f=junto", "som": "", "titulo": "Trailer de Duna", "pagina": PAGINA,
            "duracao_s": 120})

    def test_busca_devolve_lista(self):
        self.extrair.return_value = {"entries": [None, ficha(), ficha(title="Segundo")]}
        self.assertEqual(tocador.resolver("trailer")["titulo"], "Trailer de Duna")

    def test_som_original_ganha_da_dublagem(self):                                          # 47
        imagem = formato("v", 720)
        self.assertEqual(self.escolher(imagem, formato("dub", imagem=False, som=True, tbr=320, language_preference=-1),
                                       formato("orig", imagem=False, som=True, tbr=64, ext="webm", language_preference=10)),
                         ("v", "orig"))
        self.assertEqual(self.escolher(formato("junto-dub", 720, som=True, language_preference=-1), imagem,
                                       formato("orig", imagem=False, som=True, language_preference=10)), ("v", "orig"))

    def test_720_e_m4a(self):                                                               # 48
        self.assertEqual(self.escolher(formato("1080", 1080), formato("480", 480), formato("720", 720),
                                       formato("webm", imagem=False, som=True, ext="webm", tbr=200),
                                       formato("m4a", imagem=False, som=True)), ("720", "m4a"))

    def test_h264_na_frente(self):
        som = formato("a", imagem=False, som=True)
        self.assertEqual(self.escolher(formato("vp9", 720, ext="webm", vcodec="vp9"), formato("av1", 720, vcodec="av01.0"),
                                       formato("avc", 480), som), ("avc", "a"))

    def test_so_em_pedacos(self):                                                           # 49
        self.assertEqual(self.escolher(formato("a", 720, som=True, protocol="m3u8_native")), "sem_formato")

    def test_dash_nao_conta(self):                                                          # 74
        self.assertEqual(self.escolher(formato("dash", 720, som=True, protocol="http_dash_segments"),
                                       formato("https", 480, som=True)), ("https", ""))

    def test_360_junto_perde_para_o_par(self):                                              # 73
        junto, som = formato("360", 360, som=True), formato("a", imagem=False, som=True)
        self.assertEqual(self.escolher(junto, formato("720", 720), som), ("720", "a"))
        self.assertEqual(self.escolher(junto, formato("720", 720)), ("360", ""))
        self.assertEqual(self.escolher(junto, formato("1080", 1080), som), ("360", ""))

    def test_acima_de_720_so_o_menor_e_so_se_nao_houver_outro(self):
        self.assertEqual(self.escolher(formato("2160", 2160, som=True), formato("1080", 1080, som=True)), ("1080", ""))

    def test_so_imagem_por_ultimo(self):
        self.assertEqual(self.escolher(formato("v", 720)), ("v", ""))

    def test_endereco_que_nao_e_da_web_nao_conta(self):
        self.assertEqual(self.escolher(formato("a", 720, som=True, url="http://127.0.0.1/x"),
                                       formato("b", 720, som=True, url="file:///x")), "sem_formato")

    def test_ficha_de_um_formato_so(self):
        self.extrair.return_value = {"title": "Clipe", "url": "https://site.com/clipe.mp4", "protocol": "https"}
        achado = tocador.resolver("https://site.com/pagina")
        self.assertEqual((achado["video"], achado["pagina"]), ("https://site.com/clipe.mp4", "https://site.com/pagina"))

    def test_motivos(self):                                                                 # 51
        for erro, motivo in ((ModuleNotFoundError("No module named 'yt_dlp'"), "sem_componente"),
                             (RuntimeError("[youtube] x: Private video"), "restrito"),
                             (RuntimeError("Sign in to confirm your age"), "restrito"),
                             (RuntimeError("not made this video available in your country"), "restrito"),
                             (RuntimeError("This live event will begin in 3 hours"), "ao_vivo"),
                             (RuntimeError("No video formats found!"), "sem_formato"),
                             (RuntimeError("Read timed out"), "prazo"),
                             (RuntimeError("Failed to resolve 'youtube.com' (getaddrinfo failed)"), "sem_internet"),
                             (RuntimeError("HTTP Error 403"), "recusado")):
            self.extrair.side_effect = erro
            self.assertEqual(tocador.resolver("x"), {"ok": False, "motivo": motivo})
            self.assertIn(motivo, tocador.MOTIVOS)

    def test_ao_vivo_e_prazo(self):
        self.extrair.return_value = ficha(live_status="is_live")
        self.assertEqual(tocador.resolver("x")["motivo"], "ao_vivo")
        self.trocar_em(tocador, "PRAZO_RESOLVER_S", 0.05)
        self.segurar()
        self.assertEqual(tocador.resolver("x")["motivo"], "prazo")

    def test_consulta_sem_baixar_lista(self):
        self.trocar_em(tocador, "_extrair", EXTRAIR)
        consultar = self.trocar_em(youtube, "consultar", return_value=ficha())
        tocador.resolver(PAGINA)
        self.assertEqual((consultar.call_args.args, consultar.call_args.kwargs["retries"]), ((PAGINA,), 1))


class Comandos(Base):
    def setUp(self):
        super().setUp()
        self.player.fonte = "/aberto/por/outra/ferramenta.mp4"

    def test_pulos(self):                                                                   # 53 54
        for acao, segundos, esperado in (
                ("forward", 30, (30_000, True)), ("forward", "abc", (10_000, True)), ("forward", -5, (5_000, True)),
                ("forward", 0, (10_000, True)), ("forward", "nan", (10_000, True)), ("back", None, (-10_000, True)),
                ("back", "2,5", (-2_500, True)), ("seek", 120, (120_000, False)), ("seek", -3, (0, False)),
                ("seek", 0, (0, False)), ("seek", 1e12, (86_400_000, False))):
            resposta = self.usar(acao, seconds=segundos)
            self.assertTrue(resposta["ok"])
            self.assertEqual(self.player.comandos[-1], ("pulo", *esperado), (acao, segundos))

    def test_seek_diz_a_posicao_ou_pergunta(self):
        self.assertIn("1:02:03", self.usar("seek", seconds=3723)["detalhe"])
        quantos = len(self.player.comandos)
        for invalido in (None, "", "abc"):
            self.assertFalse(self.usar("seek", seconds=invalido)["ok"])
        self.assertEqual(len(self.player.comandos), quantos)

    def test_pausa_som_e_fechar(self):
        self.assertEqual([self.usar(acao)["estado"] for acao in ("pause", "resume", "mute", "unmute", "stop")],
                         ["pausado", "tocando", "tocando", "tocando", "fechado"])
        self.assertEqual(self.player.comandos,
                         [("pausa", True), ("pausa", False), ("mudo", True), ("mudo", False), ("fechar",)])

    def test_unmute_avisa_do_microfone(self):
        self.assertIn("microfone", self.usar("unmute")["detalhe"])

    def test_estado_de_video_pausado(self):
        self.player.video_is_paused = lambda: True
        self.assertEqual(self.usar("mute")["estado"], "pausado")

    def test_sinonimos(self):
        for dito, comando in (("sound on", ("mudo", False)), ("SOUND_OFF", ("mudo", True)), ("close", ("fechar",))):
            self.usar(dito)
            self.assertEqual(self.player.comandos[-1], comando)

    def test_sem_video_nenhum(self):                                                        # 55
        self.player.fonte = ""
        for acao in ("stop", "mute", "unmute", "pause", "resume", "forward", "back", "seek"):
            resposta = self.usar(acao, seconds=5)
            self.assertEqual((resposta["ok"], resposta["estado"]), (False, "nada"), acao)
        self.assertEqual(self.player.comandos, [])

    def test_fechar_um_e_cancelar_o_outro(self):                                            # 72
        soltar = self.segurar()
        self.usar(source="trailer")
        self.usar("pause")
        self.assertEqual(self.player.comandos, [("pausa", True)])
        self.assertEqual(self.usar("stop")["estado"], "fechado")
        soltar()
        self.assertEqual(self.player.comandos.count(("fechar",)), 1)
        self.assertEqual(self.player.videos, [])


class Ferramenta(Base):
    def test_sem_tela(self):                                                                # 39
        for acao in ("play", "stop", "pause"):
            for player in (None, types.SimpleNamespace()):
                self.assertFalse(ler(tocador.ferramenta({"action": acao, "source": "x"}, player))["ok"])

    def test_play_sem_fonte_pergunta(self):
        self.assertIn("?", self.usar("play", source=None)["detalhe"])
        self.assertIn("?", self.usar("", source=' "" ')["detalhe"])

    def test_acao_desconhecida(self):                                                       # 79
        resposta = self.usar("abrir")
        self.assertFalse(resposta["ok"])
        for acao in ("play", "stop", "seek"):
            self.assertIn(acao, resposta["detalhe"])
        self.assertTrue(self.usar("abrir", source=self.arquivo())["ok"])

    def test_pagina_atual(self):                                                            # 75
        self.assertEqual(tocador.pagina_atual(self.player), "")
        self.usar(source=PAGINA)
        self.esperar_threads("tocador")
        self.assertEqual(tocador.pagina_atual(self.player), PAGINA)
        self.player.fonte = "/outra.mp4"
        self.assertEqual(tocador.pagina_atual(self.player), "")
        self.usar(source=self.arquivo())
        self.assertEqual(tocador.pagina_atual(self.player), "")
        self.assertEqual(tocador.pagina_atual(None), "")

    def test_titulo_com_dois_pontos_e_busca(self):
        self.usar(source="Duna:Parte 2 trailer")
        self.esperar_threads("tocador")
        self.extrair.assert_called_once_with("ytsearch1:Duna:Parte 2 trailer")

    def test_registro_sem_o_que_foi_pedido(self):
        self.usar(source=self.arquivo())
        self.assertEqual(self.player.registro, ["SYS: Vídeo: play"])


EXTRAIR = tocador._extrair      # a função de verdade; nos testes o nome no módulo é trocado

if __name__ == "__main__":
    unittest.main()
