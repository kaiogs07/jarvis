"""A janela dos Ajustes: o botão Inteira, clicado de verdade numa página servida neste computador."""

import os
import re
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from jarvis.paineis import janelas  # noqa: E402

TEM_QT = janelas.preparar_qt()          # antes de existir um QApplication

from PySide6.QtCore import QPoint, Qt, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from jarvis.interface import ajustes_janela  # noqa: E402

PAGINA = (Path(ajustes_janela.__file__).resolve().parents[1] / "painel" / "pagina.html").read_text(encoding="utf-8")
DO_BOTAO = re.search(r'document\.getElementById\("cheio"\)\.onclick = .*?\n\};', PAGINA, re.S).group(0)


class Servidor(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        corpo = ('<body style="margin:0"><button id="cheio" style="width:300px;height:200px">Inteira</button>'
                 f"<script>{DO_BOTAO}</script></body>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *_a):
        pass


@unittest.skipUnless(TEM_QT, "sem o Qt")
class BotaoInteira(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        servidor = ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        endereco = QUrl(f"http://127.0.0.1:{servidor.server_port}/")
        troca = mock.patch.object(ajustes_janela, "_endereco", lambda _pagina: endereco)
        troca.start()
        self.addCleanup(troca.stop)
        self.janela = ajustes_janela._criar()
        self.addCleanup(self._fechar)
        carregou = []
        self.janela.vista.loadFinished.connect(carregou.append)
        self.janela.vista.load(endereco)
        self.janela.show()
        self.assertTrue(self._ate(lambda: carregou == [True], 20), "a página não abriu")
        self._ate(lambda: self.janela.vista.focusProxy() is not None)
        QTest.qWait(300)

    def _fechar(self):
        self.janela.close()
        self.janela.deleteLater()
        QTest.qWait(50)

    def _ate(self, condicao, segundos=5):
        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            if condicao():
                return True
            QTest.qWait(20)
        return condicao()

    def _clicar(self):
        QTest.mouseClick(self.janela.vista.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(60, 60))

    def test_abre_na_tela_toda_e_volta(self):
        self._clicar()
        self.assertTrue(self._ate(self.janela.isFullScreen), "o clique não abriu a tela cheia")
        QTest.qWait(300)
        self._clicar()
        self.assertTrue(self._ate(lambda: not self.janela.isFullScreen()), "o segundo clique não voltou")

    def test_quem_estava_maximizada_volta_maximizada(self):
        self.janela.showMaximized()
        QTest.qWait(300)
        self._clicar()
        self.assertTrue(self._ate(self.janela.isFullScreen))
        QTest.qWait(300)
        self._clicar()
        self.assertTrue(self._ate(lambda: not self.janela.isFullScreen()))
        self.assertTrue(self.janela.isMaximized())


if __name__ == "__main__":
    unittest.main()
