"""A janela principal de pé, em `offscreen`: abertura, página, tecla de falar, alerta, vídeo e arquivos soltos.

A página não é carregada (o que iria para ela fica anotado), os tocadores de vídeo são de mentira e as
preferências ficam em pasta temporária.
"""

import json
import os
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from jarvis.paineis import janelas  # noqa: E402

TEM_QT = janelas.preparar_qt()          # antes de existir um QApplication

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QSizeF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDropEvent  # noqa: E402
from PySide6.QtMultimedia import QMediaPlayer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from jarvis import ajustes, parte  # noqa: E402
from jarvis.interface import hud, janela_vidro  # noqa: E402
from jarvis.nucleo import palavra, preferencias  # noqa: E402
from testes.test_hud_estado import CHAVE, ComPreferencias  # noqa: E402


class Aviso:
    def __init__(self):
        self.ligados = []

    def connect(self, funcao):
        self.ligados.append(funcao)

    def emit(self, *valores):
        for funcao in self.ligados:
            funcao(*valores)


class Tocador:
    """Faz o papel do QMediaPlayer. `recusar`: a fonte com este texto dá erro já no setSource."""

    PlaybackState, MediaStatus, Error = QMediaPlayer.PlaybackState, QMediaPlayer.MediaStatus, QMediaPlayer.Error
    recusar = ""

    def __init__(self, _dono=None):
        self.errorOccurred, self.mediaStatusChanged = Aviso(), Aviso()
        self.fonte, self.estado, self.posicao, self.saida = "", self.PlaybackState.StoppedState, 0, None

    def setAudioOutput(self, saida):
        self.saida = saida

    def setVideoOutput(self, _imagem):
        pass

    def setSource(self, url):
        self.fonte, self.posicao = url.toString(), 0
        if self.recusar and self.recusar in self.fonte:
            self.errorOccurred.emit(self.Error.FormatError, "codec")

    def play(self):
        self.estado = self.PlaybackState.PlayingState

    def pause(self):
        self.estado = self.PlaybackState.PausedState

    def stop(self):
        self.estado = self.PlaybackState.StoppedState

    def playbackState(self):
        return self.estado

    def position(self):
        return self.posicao

    def setPosition(self, ms):
        self.posicao = ms

    def duration(self):
        return 60_000

    def isSeekable(self):
        return True

    @property
    def tocando(self):
        return self.estado == self.PlaybackState.PlayingState


class Saida:
    def __init__(self, _dono=None):
        self.mudo, self.volume = False, 1.0

    def setMuted(self, mudo):
        self.mudo = mudo

    def isMuted(self):
        return self.mudo

    def setVolume(self, volume):
        self.volume = volume


@unittest.skipUnless(TEM_QT, "sem o navegador embutido do Qt")
class ComJanela(ComPreferencias):
    chave = CHAVE

    def setUp(self):
        super().setUp()
        self.trocar(janela_vidro.JanelaVidro, "carregar")
        if sexta := parte("sexta"):
            self.trocar(sexta, "_pasta_override", self.pasta / "sexta")
        self.frente = self.trocar(hud.MainWindow, "_trazer_para_frente")
        self.trocar(palavra, "pronto").return_value = False
        self.trocar(hud, "QMediaPlayer", Tocador)
        self.trocar(hud, "QAudioOutput", Saida)
        self.trocar(Tocador, "recusar", "")
        for alvo, comportamento in (("jarvis.diario.anotar", {}),
                                    ("jarvis.interface.sistema.autostart_ligado", {"return_value": False}),
                                    # O modo reunião de verdade registraria um atalho no sistema inteiro.
                                    ("jarvis.interface.reuniao_tela.ReuniaoTela", {"side_effect": RuntimeError("teste")})):
            if "reuniao" in alvo and not parte("reuniao"):
                continue
            troca = mock.patch(alvo, **comportamento)
            troca.start()
            self.addCleanup(troca.stop)
        if self.chave:
            preferencias.gravar(gemini_api_key=self.chave)
        self.abrir()

    def abrir(self):
        self.ui = hud.JarvisUI("rosto.png", (1, 2))
        self.win = self.ui._win
        self.addCleanup(self.fechar)
        self.enviadas = []
        self.win.ponte.enviar.connect(lambda bruto: self.enviadas.append(json.loads(bruto)))

    def fechar(self):
        self.win.close()
        self.win.deleteLater()
        QApplication.sendPostedEvents(self.win, QEvent.Type.DeferredDelete)

    def pagina_pronta(self):
        self.win._chegou('{"tipo": "pronto"}')

    def ate(self, condicao, segundos=2.0):
        fim = time.monotonic() + segundos
        while not condicao() and time.monotonic() < fim:
            QTest.qWait(5)
        self.assertTrue(condicao())

    def de_outra_thread(self, funcao):
        voz = threading.Thread(target=funcao)
        voz.start()
        voz.join(2)
        QApplication.processEvents()

    def registro(self) -> list[str]:
        return [linha["texto"] for linha in self.win._log.historico()]

    def tipos(self) -> list[str]:
        return [m["tipo"] for m in self.enviadas]


class Abertura(ComJanela):
    def test_titulo_versao_e_lugar(self):
        self.assertTrue(self.win.windowTitle().endswith("LKM2"))
        self.assertEqual(self.win.config_web()["versao"], "2.0")
        area = QApplication.primaryScreen().availableGeometry()
        self.assertTrue(area.contains(self.win.geometry().topLeft()))

    def test_com_chave_nao_pede_nada(self):
        self.assertTrue(self.win._ready)
        self.assertNotIn("os_system", self.guardado())
        self.pagina_pronta()
        self.assertNotIn("folha", self.tipos())
        self.assertNotIn(CHAVE, json.dumps(self.enviadas))
        self.ui.wait_for_api_key()              # volta na hora

    def test_a_pagina_que_volta_recebe_tudo_de_novo(self):
        self.pagina_pronta()
        self.ate(lambda: len([t for t in self.tipos() if t == "controles"]) >= 2)     # um deles é da consulta da palavra
        self.enviadas.clear()
        self.win._confirmacao = {"titulo": "Desligar?", "detalhe": ""}
        self.pagina_pronta()
        for tipo in ("config", "estado", "historico", "controles", "video", "alerta"):
            self.assertIn(tipo, self.tipos())

    def test_o_que_a_voz_pede_de_outra_thread(self):
        self.pagina_pronta()
        ouvidos = []
        self.ui.on_mute = ouvidos.append

        def falar():
            self.ui.set_state("SPEAKING")
            self.ui.write_log("You: oi")
            self.ui.muted = True
        self.de_outra_thread(falar)
        self.assertEqual((ouvidos, self.ui.muted, self.win.hud.state), ([True], True, "MUTED"))
        self.assertIn({"estado": "SPEAKING", "mudo": False, "visual": "falando", "tipo": "estado"}, self.enviadas)
        self.assertIn("oi", self.registro())

    def test_quem_chama_recebe_a_resposta(self):
        self.pagina_pronta()
        self.enviadas.clear()
        respostas = []
        for ferramenta in ("mudo", "audio_aplicar", "inexistente", "setup_salvar"):
            self.win.atender({"op": ferramenta, "ferramenta": ferramenta, "args": {}}, respostas.append)
        self.assertEqual([r["ok"] for r in respostas], [True, True, False, False])
        self.assertIn("Cole a chave", respostas[-1]["erro"])
        self.assertNotIn("resultado", self.tipos())

    def test_conteudo_revisao_e_foto(self):
        self.pagina_pronta()
        self.ui.show_content("Receita", "Bata os ovos")
        self.ui.show_review("Contrato", "Curto", [{"o": "multa"}, "solto"], None)
        self.ui.show_quiz("Geral", [{"question": "2 + 2?", "answer": "4"}])
        self.ui.hide_quiz()
        self.ui.notify_phone_connected()
        for tipo in ("conteudo", "revisao", "quiz", "quiz_fechar", "remoto_conectado"):
            self.assertIn(tipo, self.tipos())
        self.assertEqual(next(m for m in self.enviadas if m["tipo"] == "revisao")["achados"], [{"o": "multa"}])

    def test_arquivo_solto_na_janela(self):
        self.pagina_pronta()
        self.win._instalar_soltar(True)
        self.assertTrue(self.win.acceptDrops())
        nota = self.pasta / "nota.txt"
        nota.write_text("oi")
        dados = QMimeData()
        dados.setUrls([QUrl.fromLocalFile(str(nota))])
        copiar, botao, tecla = Qt.DropAction.CopyAction, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        QApplication.sendEvent(self.win, QDragEnterEvent(QPoint(5, 5), copiar, dados, botao, tecla))
        QApplication.sendEvent(self.win, QDropEvent(QPointF(5, 5), copiar, dados, botao, tecla))
        self.assertEqual(self.ui.current_file, str(nota))
        self.assertIn("arquivo", self.tipos())

    def test_o_alerta_traz_a_janela_de_volta(self):
        self.win.hide()
        self.de_outra_thread(lambda: self.ui.show_confirm("Desligar o computador?", "Fecha tudo"))
        self.assertTrue(self.win.isVisible())
        self.frente.assert_called()
        self.win.showMinimized()
        self.ui.show_confirm("De novo?", "")
        self.assertFalse(self.win.isMinimized())
        self.ui.hide_confirm()
        self.assertIsNone(self.win._confirmacao)


class SemChave(ComJanela):
    chave = ""

    def setUp(self):
        super().setUp()
        self.painel = self.trocar(hud.MainWindow, "_abrir_painel_web")

    def test_abre_sem_folha_obrigatoria_e_mostra_o_painel_uma_vez(self):
        self.assertFalse(self.win._ready)
        self.pagina_pronta()
        self.pagina_pronta()                    # a página recarregou
        self.assertNotIn("folha", self.tipos())
        self.painel.assert_called_once_with("config")
        self.assertEqual(self.win.hud.state, "OFFLINE")

    def test_quem_ja_salvou_os_ajustes_nao_ve_o_painel_sozinho(self):
        ajustes.salvar({"onboarding_ok": True})
        self.pagina_pronta()
        self.painel.assert_not_called()
        self.assertTrue(any("Gemini ou da Vertex" in linha for linha in self.registro()))

    def test_pergunta_sem_chave_diz_o_que_falta(self):
        self.ui.on_text_command = mock.Mock()
        self.win._enviar_comando("que horas são?")
        self.ui.on_text_command.assert_not_called()
        self.assertIn("Gemini ou da Vertex", self.registro()[-1])

    def test_chave_salva_no_painel_vale_sem_reiniciar(self):
        for campo, chave in (("google", CHAVE), ("vertex", "AQ." + "x" * 40)):
            with self.subTest(campo):
                self.win._ready = False
                ajustes.salvar({"gemini_api_key": "", "chaves": {"google": "", "vertex": "", campo: chave}})
                self.de_outra_thread(self.ui.chaves_mudaram)
                self.assertTrue(self.win._ready)
                self.assertEqual(self.win.hud.state, "LISTENING")

    def test_so_a_chave_de_outro_servico_explica_e_continua_esperando(self):
        ajustes.salvar({"chaves": {"openai": "sk-" + "x" * 40}})
        self.de_outra_thread(self.ui.chaves_mudaram)
        self.assertFalse(self.win._ready)
        self.assertIn("Gemini ou da Vertex", self.registro()[-1])

    def test_salvar_libera_a_voz(self):
        self.pagina_pronta()
        voz = threading.Thread(target=self.ui.wait_for_api_key, daemon=True)
        voz.start()
        respostas = []
        self.win.atender({"op": 1, "ferramenta": "setup_salvar", "args": {"chave": CHAVE}}, respostas.append)
        voz.join(2)
        self.assertFalse(voz.is_alive())
        self.assertTrue(respostas[0]["ok"])
        self.assertEqual(self.win.hud.state, "LISTENING")
        self.assertNotIn(CHAVE, json.dumps(self.enviadas))
        self.painel.reset_mock()
        self.ui.prompt_reconfig()
        self.assertFalse(self.win._ready)
        self.painel.assert_called_once_with("config")


class TeclaDeFalar(ComJanela):
    def setUp(self):
        super().setUp()
        self.ouvidos = []
        self.ui.ptt_hold = self.ouvidos.append

    def montar(self):
        self.ui.usar_tecla_na_janela(True)
        self.win.activateWindow()
        self.assertTrue(QTest.qWaitForWindowActive(self.win))
        self.tecla = self.win._tecla_falar
        self.combinacao = (Qt.Key.Key_Space, self.tecla._modificadores)

    def test_liga_uma_vez_e_desliga(self):
        self.ui.usar_tecla_na_janela(True)
        primeira = self.win._tecla_falar
        self.ui.usar_tecla_na_janela(True)
        self.assertIs(self.win._tecla_falar, primeira)
        self.ui.usar_tecla_na_janela(False)
        self.assertIsNone(self.win._tecla_falar)
        self.assertEqual(self.ouvidos, [False])
        self.ui.usar_tecla_na_janela(False)
        self.assertEqual(self.ouvidos, [False])

    def test_nasce_na_thread_da_janela(self):
        self.de_outra_thread(lambda: self.ui.usar_tecla_na_janela(False))
        self.assertIsNone(self.win._tecla_falar)
        self.de_outra_thread(lambda: self.ui.usar_tecla_na_janela(True))
        self.assertIs(self.win._tecla_falar._atalho.thread(), QApplication.instance().thread())

    def test_apertar_e_soltar(self):
        self.montar()
        QTest.keyPress(self.win, *self.combinacao)
        self.assertEqual(self.ouvidos, [True])
        QTest.qWait(30)
        QTest.keyRelease(self.win, *self.combinacao)
        self.assertEqual(self.ouvidos, [True, False])
        QTest.keyPress(self.win, *self.combinacao)
        self.assertEqual(self.ouvidos, [True, False, True])

    def test_repetir_nao_abre_de_novo_e_outra_tecla_nao_solta(self):
        self.montar()
        self.assertGreater(self.tecla.PRIMEIRO_APERTO, 1000)     # a primeira repetição do teclado chega depois de 500 ms
        for _ in range(3):
            self.tecla._apertou()
        QTest.keyRelease(self.win, Qt.Key.Key_A)
        self.assertEqual(self.ouvidos, [True])
        self.assertEqual(self.tecla._relogio.interval(), self.tecla.REPETINDO)

    def test_perder_o_foco_solta(self):
        self.montar()
        self.tecla._apertou()
        QApplication.sendEvent(self.win, QEvent(QEvent.Type.WindowDeactivate))
        self.assertEqual(self.ouvidos, [True, False])

    def test_a_soltura_chega_por_quem_tem_o_foco_e_o_vigia_sai_depois(self):
        self.montar()
        self.tecla._apertou()
        dentro = hud.QFrame(self.win)
        self.tecla._vigiar(None, dentro)         # o foco passou para a página no meio da fala
        self.assertIn(self.win, self.tecla._vigiados)
        QTest.keyRelease(dentro, *self.combinacao)
        self.assertEqual(self.ouvidos, [True, False])
        self.assertEqual(self.tecla._vigiados, [])

    def test_trocar_de_programa_solta(self):
        self.montar()
        self.tecla._apertou()
        QApplication.instance().applicationStateChanged.emit(Qt.ApplicationState.ApplicationInactive)
        self.assertEqual(self.ouvidos, [True, False])

    def test_o_relogio_so_solta_se_a_tecla_nao_esta_apertada(self):
        self.montar()
        self.tecla._apertou()
        with mock.patch.object(hud.QGuiApplication, "queryKeyboardModifiers", return_value=self.tecla._modificadores):
            self.tecla._sem_noticia()
        self.assertEqual(self.ouvidos, [True])
        self.assertTrue(self.tecla._relogio.isActive())
        with mock.patch.object(hud.QGuiApplication, "queryKeyboardModifiers", return_value=Qt.KeyboardModifier.NoModifier):
            self.tecla._sem_noticia()
        self.assertEqual(self.ouvidos, [True, False])

    def test_desligar_com_a_tecla_apertada_solta(self):
        self.montar()
        self.tecla._apertou()
        self.ui.usar_tecla_na_janela(False)
        self.assertEqual(self.ouvidos[:2], [True, False])
        QTest.keyPress(self.win, *self.combinacao)
        self.assertNotIn(True, self.ouvidos[1:])

    def test_so_monta_se_a_voz_nao_consegue(self):
        for alcance, monta in (("global", False), ("window", True)):
            preferencias.definir_segurar_para_falar(False)
            self.ui.on_push_to_talk = lambda _liga, alcance=alcance: alcance
            self.win._acao_controle({"nome": "ptt"})
            self.assertEqual(self.win._tecla_falar is not None, monta)


class SemVigiaGlobal(unittest.TestCase):
    """Um filtro de eventos no aplicativo inteiro derruba o PySide6 quando o mouse passa pela página."""

    def test_nenhum_filtro_no_aplicativo(self):
        raiz = Path(hud.__file__).parents[2]
        achados = [f"{p.relative_to(raiz)}: {linha.strip()}"
                   for pasta in ("jarvis", "pago/jarvis") for p in (raiz / pasta).rglob("*.py")
                   for linha in p.read_text(encoding="utf-8").splitlines()
                   if re.search(r"(\bapp|instance\(\))\.installEventFilter", linha)]
        self.assertEqual(achados, [])

    def test_o_aplicativo_avisa_o_pedido_de_sair(self):
        pedidos = []
        falso = mock.Mock(ao_pedir_saida=lambda: pedidos.append(1))
        with mock.patch.object(hud.QApplication, "event", return_value=True), \
                mock.patch.object(hud, "super", lambda: mock.Mock(event=lambda _ev: True), create=True):
            hud.Aplicativo.event(falso, QEvent(QEvent.Type.Quit))
            hud.Aplicativo.event(falso, QEvent(QEvent.Type.User))
        self.assertEqual(pedidos, [1])


class Video(ComJanela):
    IMAGEM, SOM = "https://video.test/imagem", "https://video.test/som"

    def setUp(self):
        super().setUp()
        self.pagina_pronta()
        self.imagem, self.som = self.win._video_player, self.win._video_sound

    def mandado(self) -> dict:
        return [m for m in self.enviadas if m["tipo"] == "video"][-1]["dados"]

    def test_as_saidas_nascem_mudas(self):
        self.assertTrue(self.imagem.saida.mudo and self.som.saida.mudo)
        self.assertFalse(self.ui.video_is_playing())

    def test_com_o_som_separado(self):
        self.ui.show_video(self.IMAGEM, "Show", audio_source=self.SOM)
        self.assertEqual((self.imagem.fonte, self.som.fonte), (self.IMAGEM, self.SOM))
        self.assertTrue(self.imagem.tocando and self.som.tocando)
        self.assertTrue(self.win._video_sync.isActive())
        self.assertEqual(self.mandado()["titulo"], "Show")
        self.ui.pause_video()
        self.assertFalse(self.imagem.tocando or self.som.tocando)
        self.assertTrue(self.ui.video_is_playing() and self.ui.video_is_paused())
        self.ui.pause_video(False)
        self.assertTrue(self.imagem.tocando and self.som.tocando)
        self.ui.seek_video(5000)
        self.assertEqual((self.imagem.posicao, self.som.posicao), (5000, 5000))

    def test_o_som_separado_acompanha_a_imagem(self):
        self.ui.show_video(self.IMAGEM, audio_source=self.SOM)
        for atraso, esperado in ((250, 10_250), (900, 10_000)):
            self.imagem.posicao, self.som.posicao = 10_000, 10_000 + atraso
            self.win._sync_video_sound()
            self.assertEqual(self.som.posicao, esperado)

    def test_arquivo_local_e_endereco_comprido(self):
        filme = self.pasta / "férias 1.mp4"
        filme.write_bytes(b"")
        self.ui.show_video(str(filme))
        self.assertEqual(self.imagem.fonte, QUrl.fromLocalFile(str(filme)).toString())
        self.assertFalse(self.win._video_sync.isActive())
        comprido = self.IMAGEM + "?a=" + "x" * 3000
        self.ui.show_video(comprido)
        self.assertEqual(self.imagem.fonte, comprido)

    def test_o_som_do_video_fecha_o_microfone(self):
        self.ui.show_video(self.IMAGEM, muted=False)
        self.assertTrue(self.ui.muted)
        self.ui.stop_video()
        self.assertFalse(self.ui.muted)
        self.ui.show_video(self.IMAGEM)
        self.assertFalse(self.ui.muted)

    def test_fechar_solta_os_arquivos_e_pode_repetir(self):
        self.ui.show_video(self.IMAGEM, audio_source=self.SOM)
        for _ in range(2):
            self.de_outra_thread(self.ui.stop_video)
            self.assertEqual((self.imagem.fonte, self.som.fonte), ("", ""))
            self.assertFalse(self.imagem.tocando or self.som.tocando)
            self.assertFalse(self.win._video_on or self.win._video_split or self.win._video_paused)
            self.assertFalse(self.win._video_sync.isActive() or self.win._video_relogio.isActive())
            self.assertEqual(self.mandado(), {"aberto": False})
        self.ui.pause_video()
        self.assertFalse(self.ui.video_is_paused())

    def test_erro_na_imagem_fecha(self):
        self.ui.show_video(self.IMAGEM, muted=False)
        self.imagem.errorOccurred.emit(Tocador.Error.NetworkError, "timeout")
        self.assertFalse(self.ui.video_is_playing() or self.ui.muted)
        self.assertIn("O vídeo não pôde ser reproduzido: a conexão falhou.", self.registro())

    def test_erro_ja_na_abertura_nao_deixa_o_som_tocando(self):
        Tocador.recusar = "imagem"
        self.ui.show_video(self.IMAGEM, muted=False, audio_source=self.SOM)
        self.assertFalse(self.ui.video_is_playing() or self.ui.muted or self.som.tocando)
        self.assertEqual(self.som.fonte, "")
        self.assertFalse(self.win._video_sync.isActive() or self.win._video_relogio.isActive())

    def test_erro_no_som_separado_deixa_a_imagem(self):
        self.ui.show_video(self.IMAGEM, muted=False, audio_source=self.SOM)
        antes = len(self.registro())
        for _ in range(2):
            self.som.errorOccurred.emit(Tocador.Error.ResourceError, "403")
        self.assertTrue(self.ui.video_is_playing() and self.imagem.tocando)
        self.assertFalse(self.som.tocando or self.win._video_sync.isActive() or self.ui.muted)
        self.assertEqual([t for t in self.registro()[antes:] if "som deste vídeo" in t],
                         ["O som deste vídeo não abriu; segue só a imagem."])

    def test_o_quadro_inteiro_cabe_na_area(self):
        self.win._fit_video()                   # sem saber o tamanho do vídeo, não faz nada
        self.ui.show_video(self.IMAGEM)
        self.win._acao_video_area({"x": 10, "y": 10, "w": 400, "h": 400})
        with mock.patch.object(self.win, "_video_item", wraps=self.win._video_item) as item:
            item.nativeSize.return_value = QSizeF(1920, 1080)
            self.win._fit_video(QSizeF(1920, 1080))
            tamanho = item.setSize.call_args.args[0]
        self.assertEqual((tamanho.width(), tamanho.height()), (400, 225))
        self.assertEqual(self.win._video_scene.sceneRect().size(), tamanho)


class SemVideo(ComJanela):
    def abrir(self):
        for nome, valor in (("HAVE_VIDEO", False), ("QMediaPlayer", None), ("QAudioOutput", None)):
            self.trocar(hud, nome, valor)
        super().abrir()

    def test_tudo_e_aceito(self):
        antes = len(self.registro())
        self.ui.show_video("https://video.test/a")
        self.assertEqual(self.registro()[antes:], ["Reprodução de vídeo indisponível nesta instalação do Qt."])
        self.ui.pause_video()
        self.ui.set_video_muted(False)
        self.ui.seek_video(10)
        self.ui.stop_video()
        self.assertFalse(self.ui.video_is_playing() or self.ui.muted)
        self.win._acao_video_area({"x": 0, "y": 0, "w": 300, "h": 200})
        self.win._fit_video()


if __name__ == "__main__":
    unittest.main()
