"""Apoio dos testes de YouTube, tocador, busca e clima: nada sai do computador, e a janela é de mentira."""

import contextlib
import io
import json
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import webbrowser
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import plataforma, texto  # noqa: E402
from jarvis.nucleo import ia  # noqa: E402


class Player:
    """O que a janela oferece às ferramentas. Anota tudo; o vídeo entra na hora, a não ser com `recusa`."""

    def __init__(self, fonte="", recusa=False):
        self.fonte, self.recusa = fonte, recusa
        self.registro, self.falas, self.conteudos, self.leituras = [], [], [], []
        self.videos, self.comandos = [], []

    def write_log(self, linha):
        self.registro.append(linha)

    def request_say(self, instrucao):
        self.falas.append(instrucao)

    def show_content(self, titulo, escrito):
        self.conteudos.append((titulo, escrito))

    def show_news(self, materias):
        self.leituras.append(materias)

    def show_video(self, fonte, titulo="", muted=True, audio_source="", start_ms=0):
        self.videos.append({"fonte": fonte, "titulo": titulo, "mudo": muted, "som": audio_source, "inicio_ms": start_ms})
        if not self.recusa:
            self.fonte = fonte

    def video_is_playing(self):
        return bool(self.fonte)

    def video_source(self):
        return self.fonte

    def stop_video(self):
        self.comandos.append(("fechar",))
        self.fonte = ""

    def set_video_muted(self, mudo):
        self.comandos.append(("mudo", mudo))

    def pause_video(self, pausado=True):
        self.comandos.append(("pausa", pausado))

    def seek_video(self, ms, relativo=False):
        self.comandos.append(("pulo", ms, relativo))


class SemMundo(unittest.TestCase):
    """Rede proibida, navegador anotado em `paginas`, console em `console` e idioma português."""

    def setUp(self):
        self.idioma = self.trocar("jarvis.ajustes.idioma", return_value="Portuguese")
        texto._CACHE["ate"] = 0
        self.addCleanup(texto._CACHE.update, ate=0)
        for porta in ("getaddrinfo", "create_connection"):
            self.trocar_em(socket, porta, side_effect=AssertionError("o teste tentou usar a rede"))
        self.trocar_em(socket.socket, "connect", side_effect=AssertionError("o teste tentou usar a rede"))
        self.trocar_em(ia, "chamar", side_effect=AssertionError("o teste não preparou a resposta da IA"))
        self.paginas = []
        self.trocar_em(plataforma, "abrir", side_effect=lambda alvo: self.paginas.append(str(alvo)))
        self.outro_navegador = self.trocar_em(webbrowser, "open", return_value=False)
        self.console = io.StringIO()
        silencio = contextlib.redirect_stdout(self.console)
        silencio.__enter__()
        self.addCleanup(silencio.__exit__, None, None, None)

    def trocar(self, alvo, **opcoes):
        troca = mock.patch(alvo, **opcoes)
        self.addCleanup(troca.stop)
        return troca.start()

    def trocar_em(self, dono, nome, *novo, **opcoes):
        troca = mock.patch.object(dono, nome, *novo, **opcoes)
        self.addCleanup(troca.stop)
        return troca.start()

    def falar(self, lingua):
        self.idioma.return_value = lingua
        texto._CACHE["ate"] = 0

    def sem_navegador(self):
        self.trocar_em(plataforma, "abrir", side_effect=OSError("sem programa padrão"))

    def pasta(self):
        caminho = Path(tempfile.mkdtemp(prefix="midia de teste ")).resolve()
        self.addCleanup(shutil.rmtree, caminho, ignore_errors=True)
        return caminho

    def esperar_threads(self, comeco):
        """Espera terminar o que o Jarvis deixou em segundo plano com esse começo de nome."""
        for thread in threading.enumerate():
            if thread.name.startswith(comeco):
                thread.join(5)
                self.assertFalse(thread.is_alive(), thread.name)


def ler(resposta):
    """O JSON da ferramenta, já conferido no que toda resposta tem de ter."""
    lida = json.loads(resposta)
    assert isinstance(lida["ok"], bool) and lida["detalhe"].strip(), resposta
    return lida
