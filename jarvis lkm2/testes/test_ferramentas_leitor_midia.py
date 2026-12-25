"""Áudio, vídeo e transcrição do leitor de arquivos (specs 07, casos 63 a 78).

Os cortes e conversões usam o ffmpeg deste computador, em arquivos de poucos segundos feitos na hora.
A transcrição usa modelos de mentira.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import plataforma  # noqa: E402
from jarvis.ferramentas import leitor_midia, leitor_transcricao as transcricao  # noqa: E402
from jarvis.nucleo import ia  # noqa: E402
from testes.leitor_de_mentira import Leitor  # noqa: E402

FFMPEG = plataforma.achar_programa("ffmpeg") and plataforma.achar_programa("ffprobe")
SO_FFMPEG = unittest.skipUnless(FFMPEG, "sem ffmpeg neste computador")
IMAGEM = ("-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=12")
SOM = ("-f", "lavfi", "-i", "sine=frequency=440:duration=12")


def setUpModule():
    global _pasta
    _pasta = Path(tempfile.mkdtemp(prefix="jarvis_midia_"))
    if FFMPEG:
        def fazer(nome, *opcoes):
            subprocess.run([plataforma.achar_programa("ffmpeg"), "-loglevel", "error", *opcoes, _pasta / nome], check=True,
                           stdin=subprocess.DEVNULL, timeout=60)
        # Um quadro-chave a cada 5 s: é onde o corte sem recomprimir costuma errar.
        fazer("filme.mp4", *IMAGEM, *SOM, "-c:v", "libx264", "-g", "50", "-keyint_min", "50", "-sc_threshold", "0",
              "-pix_fmt", "yuv420p", "-c:a", "aac")
        fazer("mudo.mp4", *IMAGEM, "-c:v", "libx264", "-pix_fmt", "yuv420p")
        fazer("musica.mp3", *SOM, "-c:a", "libmp3lame")


def tearDownModule():
    shutil.rmtree(_pasta, ignore_errors=True)


class Midia(Leitor):
    def copia(self, nome):
        return Path(shutil.copy(_pasta / nome, self.docs / nome))

    def ficha(self, resposta):
        return leitor_midia._examinar(Path(resposta["arquivo"]))


@SO_FFMPEG
class Video(Midia):
    def test_corte_entre_quadros_chave_tem_imagem(self):
        resposta = self.deu(self.copia("filme.mp4"), "trim", start="2", end="4")
        ficha = self.ficha(resposta)
        self.assertTrue(ficha.video and ficha.audio)
        self.assertAlmostEqual(ficha.duracao, 2, delta=2.2)
        self.assertGreater(ficha.duracao, 1.5)
        self.assertEqual(Path(resposta["arquivo"]).name, "filme_trim.mp4")
        self.assertIn("variar um pouco", resposta["detalhe"])

    def test_tempos_que_nao_dao(self):
        filme = self.copia("filme.mp4")
        for campos, trecho in (({"start": "4", "end": "2"}, "depois do começo"), ({"start": "50"}, "só tem 12 segundos"),
                               ({"start": "logo"}, "Não entendi o tempo"), ({}, "de onde até onde")):
            self.negou(filme, "trim", trecho, **campos)

    def test_sem_som(self):
        mudo = self.copia("mudo.mp4")
        self.negou(mudo, "extract_audio", "não tem som")
        self.negou(mudo, "transcribe", "não tem som")
        self.assertIn("sem som", self.deu(mudo)["detalhe"])

    def test_informacoes(self):
        dados = self.deu(self.copia("filme.mp4"))["dados"]
        self.assertEqual((dados["largura"], dados["altura"], dados["quadros_por_segundo"]), (160, 90, 10))
        self.assertAlmostEqual(dados["duracao_s"], 12, delta=0.2)

    def test_tirar_o_som_e_um_quadro(self):
        filme = self.copia("filme.mp4")
        som = self.deu(filme, "extract_audio")
        self.assertTrue(som["arquivo"].endswith("filme_audio.mp3") and self.ficha(som).audio)
        quadro = Path(self.deu(filme, "extract_frame", timestamp="00:03")["arquivo"])
        self.assertEqual((quadro.name, quadro.read_bytes()[:3]), ("filme_frame_0003.jpg", b"\xff\xd8\xff"))
        self.negou(filme, "extract_frame", "não há quadro", timestamp="99")

    def test_comprimir_converter_e_repetir(self):
        filme = self.copia("filme.mp4")
        primeira = self.deu(filme, "compress", quality="30")
        self.assertEqual(self.ficha(primeira).video["codec_name"], "h264")
        self.assertTrue(primeira["antes"] and primeira["depois"])
        segunda = self.deu(filme, "compress")
        self.assertTrue(segunda["arquivo"].endswith("filme_compressed_2.mp4"))
        self.assertTrue(self.deu(filme, "convert", format=".mkv")["arquivo"].endswith("filme_converted.mkv"))
        self.negou(filme, "convert", "Não converto para abc", format="abc")

    def test_arquivo_estragado(self):
        self.negou(self.novo("ruim.mp4", b"isto nao e um video"), "compress", "defeito")

    def test_qualidade_maior_e_melhor(self):
        filme, usados = self.copia("filme.mp4"), []

        def produzir(t, sufixo, extensao, opcoes, *_resto):
            usados.append(opcoes[opcoes.index("-crf") + 1])
            return filme
        with mock.patch.object(leitor_midia, "_produzir", produzir):
            for pedida in ("90", "", "1", "100"):
                self.deu(filme, "compress", quality=pedida)
        self.assertEqual(usados, [20, 27, 40, 18])


@SO_FFMPEG
class Audio(Midia):
    def test_cortar_com_tempos_escritos_de_dois_jeitos(self):
        resposta = self.deu(self.copia("musica.mp3"), "trim", start="00:00:01", end="2")
        self.assertAlmostEqual(self.ficha(resposta).duracao, 1, delta=0.15)
        self.assertTrue(resposta["arquivo"].endswith("musica_trim_1s_2s.mp3"))

    def test_sem_fim_vai_ate_o_fim(self):
        resposta = self.deu(self.copia("musica.mp3"), "trim", start="10,5")
        self.assertAlmostEqual(self.ficha(resposta).duracao, 1.5, delta=0.2)
        self.assertTrue(resposta["arquivo"].endswith("musica_trim_10s_12s.mp3"))

    def test_converter_e_informar(self):
        musica = self.copia("musica.mp3")
        self.assertEqual(self.ficha(self.deu(musica, "convert", format="wav")).audio["codec_name"], "pcm_s16le")
        self.assertIn("mono", self.deu(musica, "info")["detalhe"])


class SemFfmpeg(Midia):
    def setUp(self):
        super().setUp()
        self.trocar(plataforma, "achar_programa", lambda _nome: "")

    def test_diz_o_que_falta_e_informa_so_o_tamanho(self):
        filme = self.novo("a.mp4", b"x" * 2000)
        for acao in ("trim", "compress", "convert", "extract_audio", "extract_frame", "transcribe"):
            self.negou(filme, acao, "falta instalar o ffmpeg", start="1", end="2")
        self.assertEqual(set(self.deu(filme, "info")["dados"]), {"tamanho"})


class ErroHttp(Exception):
    def __init__(self, code, texto=""):
        super().__init__(texto or f"{code} erro")
        self.code = code


def resposta(*falas):
    """(rótulo, texto) por parte, como o modelo de transcrição devolve."""
    partes = [types.SimpleNamespace(text=None, audio_transcription=types.SimpleNamespace(speaker_label=quem, text=dito))
              for quem, dito in falas]
    return types.SimpleNamespace(candidates=[types.SimpleNamespace(content=types.SimpleNamespace(parts=partes))])


class Transcricao(Leitor):
    def setUp(self):
        super().setUp()
        self.trocar(transcricao, "_ausentes", set())
        self.trocar(leitor_midia, "_examinar", lambda _a: leitor_midia.Ficha(60.0, None, {"channels": 1}))
        self.trechos = 1
        self.trocar(transcricao, "_preparar", self.preparar)
        self.esperas = []
        self.trocar(transcricao.time, "sleep", self.esperas.append)
        self.roteiro, self.chamadas, self.clientes = [], [], []
        self.trocar(ia, "chave_api", lambda *a: "chave-de-mentira")
        self.vertex = False
        self.trocar(ia, "e_chave_vertex", lambda *a: self.vertex)
        self.trocar(ia, "novo_cliente", self.cliente)
        self.uso = mock.Mock()
        self.trocar(ia, "anotar_uso", self.uso)
        self.reserva = mock.Mock(return_value="")
        self.trocar(ia, "texto", self.reserva)

    def preparar(self, _arquivo, pasta, _e_video):
        partes = [pasta / f"parte{i:03}.ogg" for i in range(self.trechos)]
        for parte in partes:
            parte.write_bytes(b"som")
        return partes

    def cliente(self, *_a, **opcoes):
        self.clientes.append(opcoes)

        def gerar(*, model, contents, config):
            self.chamadas.append((model, contents, config))
            passo = self.roteiro.pop(0)
            if isinstance(passo, Exception):
                raise passo
            return passo
        return types.SimpleNamespace(models=types.SimpleNamespace(generate_content=gerar))

    @property
    def modelos(self):
        return [chamada[0] for chamada in self.chamadas]

    def audio(self, nome="reuniao.mp3"):
        return self.novo(nome, b"som")

    def test_404_tira_o_modelo_ate_fechar(self):
        self.roteiro = [ErroHttp(404), resposta((None, "oi")), resposta((None, "de novo"))]
        self.assertEqual(self.deu(self.audio())["modelo"], transcricao.MODELOS[1])
        self.deu(self.audio("outra.mp3"))
        self.assertEqual(self.modelos, [*transcricao.MODELOS, transcricao.MODELOS[1]])
        self.assertEqual(self.esperas, [])

    def test_cota_cheia_espera_e_insiste(self):
        self.roteiro = [ErroHttp(429), ErroHttp(503), resposta((None, "pronto"))]
        self.assertEqual(self.deu(self.audio())["texto"], "pronto")
        self.assertEqual((self.esperas, set(self.modelos)), ([5, 15], {transcricao.MODELOS[0]}))
        self.uso.assert_called_once_with(transcricao.MODELOS[0], mock.ANY)

    def test_outro_erro_passa_ao_proximo_sem_esperar(self):
        self.roteiro = [ErroHttp(400), resposta((None, "pronto"))]
        self.deu(self.audio())
        self.assertEqual((self.esperas, self.modelos), ([], list(transcricao.MODELOS)))

    def test_quem_fala(self):
        self.roteiro = [resposta(("0", "Bom dia."), ("spk:0", "Tudo bem?"), ("1", "Tudo."), ("Ana", "Oi."))]
        texto = self.deu(self.audio())["texto"]
        self.assertEqual(texto, "Pessoa 1: Bom dia. Tudo bem?\n\nPessoa 2: Tudo.\n\nAna: Oi.")
        self.assertEqual((self.docs / "reuniao_transcript.txt").read_text(encoding="utf-8"), texto)

    def test_mais_de_um_trecho_leva_o_tempo_e_o_aviso(self):
        self.trechos = 6
        self.roteiro = [resposta(("0", f"parte {i}")) for i in range(6)]
        texto = self.deu(self.audio())["texto"]
        self.assertTrue(texto.startswith("(Áudio longo"))
        for tempo in ("[00:00]", "[14:00]", "[01:10:00]"):
            self.assertIn(tempo, texto)

    def test_trecho_que_falha_vai_para_a_reserva_sem_perder_os_outros(self):
        self.trechos = 2
        self.reserva.return_value = "dito pela reserva"
        self.roteiro = [resposta((None, "um")), ErroHttp(400), ErroHttp(400)]
        texto = self.deu(self.audio())["texto"]
        self.assertIn("[00:00]\num", texto)
        self.assertIn("[14:00]\ndito pela reserva", texto)

    def test_reserva_e_dita(self):
        self.reserva.return_value = "fala comum"
        self.roteiro = [ErroHttp(400), ErroHttp(400)]
        resultado = self.deu(self.audio(), save=False)
        self.assertEqual((resultado["modelo"], resultado["texto"]), ("gemini", "fala comum"))
        self.assertIn("sem separar quem fala", resultado["detalhe"])
        self.assertFalse((self.docs / "reuniao_transcript.txt").exists())

    def test_ninguem_responde_ou_nao_ha_fala(self):
        self.roteiro = [ErroHttp(400), ErroHttp(400)]
        self.negou(self.audio(), trecho="sem conexão")
        self.reserva.return_value = "[sem fala]"
        self.roteiro = [ErroHttp(400), ErroHttp(400)]
        self.negou(self.audio(), trecho="Não achei fala")

    def test_so_a_vertex_usa_o_endereco_global(self):
        for self.vertex in (True, False):
            self.roteiro = [resposta((None, "oi"))]
            self.deu(self.audio())
        self.assertEqual([c["http_options"] for c in self.clientes],
                         [{"base_url": "https://aiplatform.googleapis.com/"}, None])
        self.assertEqual({c["prazo_ms"] for c in self.clientes}, {600_000})

    def test_vocabulario_e_idioma(self):
        self.roteiro = [resposta((None, "oi"))]
        self.deu(self.audio(), vocabulary="Orion, LKM ,", language="pt-BR")
        pedido = self.chamadas[0][2].audio_transcription_config
        self.assertEqual((pedido.diarization, pedido.custom_vocabulary, pedido.language_codes),
                         (True, ["Orion", "LKM"], ["pt-BR"]))

    def test_pedido_sobre_o_que_foi_dito(self):
        self.roteiro = [resposta(("0", "A entrega é na sexta."))]
        resultado = self.deu(self.audio("filme.mp4"), instruction="quando é a entrega?")
        self.assertEqual(resultado["texto"], "Resposta do modelo.")
        self.assertIn("quando é a entrega?", self.pedidos[0].texto)
        self.assertIn("A entrega é na sexta.", self.pedidos[0].texto)
        self.assertTrue((self.docs / "filme_transcript.txt").exists())

    def test_acao_desconhecida_sem_pedido_diz_o_que_existe(self):
        self.negou(self.audio(), "dançar", "Posso transcrever")


class Preparo(Leitor):
    def test_video_nunca_vai_inteiro(self):
        self.trocar(leitor_midia, "_examinar", lambda _a: None)
        self.trocar(leitor_midia, "_exigir_ffmpeg", lambda: "ffmpeg")
        self.trocar(transcricao, "rodar_programa", lambda *a: types.SimpleNamespace(returncode=1, stderr=b""))
        enviar = mock.Mock()
        self.trocar(ia, "novo_cliente", enviar)
        self.trocar(ia, "texto", enviar)
        self.negou(self.novo("a.mp4", b"x"), "transcribe", "Não consegui separar o som")
        enviar.assert_not_called()

    def test_audio_sem_preparo_segue_como_veio(self):
        som = self.novo("a.mp3", b"x")
        self.trocar(plataforma, "achar_programa", lambda _nome: "")
        self.assertEqual(transcricao._preparar(som, self.docs, False), [som])

    @SO_FFMPEG
    def test_prepara_em_opus(self):
        with tempfile.TemporaryDirectory() as pasta:
            trechos = transcricao._preparar(_pasta / "filme.mp4", Path(pasta), True)
            self.assertEqual([t.name for t in trechos], ["parte000.ogg"])
            ficha = leitor_midia._examinar(trechos[0])
            self.assertEqual((ficha.audio["codec_name"], ficha.audio["channels"], ficha.video), ("opus", 1, None))


if __name__ == "__main__":
    unittest.main()
