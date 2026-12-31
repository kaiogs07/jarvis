"""Ajustes e Plugins numa janela do próprio Jarvis, em vez de uma aba no navegador.

É o mesmo painel de http://127.0.0.1:8765 (que continua abrindo no navegador para
quem preferir). A janela tem perfil web próprio, sem disco: o perfil dos painéis
bloqueia a rede, e este precisa falar com o servidor local. Qualquer endereço que
não seja o painel abre no navegador do sistema.
"""

from __future__ import annotations

import ctypes
import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import QApplication, QMainWindow

from jarvis.interface import tema

_janela = None
_perfil = None


def _endereco(pagina: str) -> QUrl:
    try:
        from jarvis.painel.servidor import url
        base = url()
    except Exception:
        base = "http://127.0.0.1:8765/"
    base = base.rstrip("/") + "/"
    return QUrl(base + (f"#{pagina}" if pagina else ""))


def _local(url: QUrl) -> bool:
    return url.scheme() in ("http", "https") and url.host() in ("127.0.0.1", "localhost") and url.port() == _endereco("").port()


def _criar():
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView

    global _perfil
    if _perfil is None:
        _perfil = QWebEngineProfile(QApplication.instance())   # sem nome: só memória
        _perfil.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)

    class Pagina(QWebEnginePage):
        def acceptNavigationRequest(self, url, tipo, principal):  # noqa: N802
            if _local(url):
                return True
            if url.scheme() in ("http", "https", "mailto"):
                QDesktopServices.openUrl(url)
            return False

        def createWindow(self, _tipo):  # noqa: N802 — target=_blank: vai para o navegador
            alvo = QWebEnginePage(_perfil, self)
            alvo.urlChanged.connect(lambda u, a=alvo: (QDesktopServices.openUrl(u), a.deleteLater()))
            return alvo

    janela = QMainWindow()
    janela.setWindowTitle("Jarvis — Ajustes")
    janela.setMinimumSize(760, 560)
    janela.setStyleSheet(f"QMainWindow {{ background: {tema.FUNDO_1}; }}")
    vista = QWebEngineView(janela)
    pagina = Pagina(_perfil, vista)
    pagina.setBackgroundColor(QColor(tema.FUNDO_1))
    pagina.settings().setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)   # botão Inteira
    pagina.fullScreenRequested.connect(lambda pedido: _tela_cheia(janela, pedido))
    vista.setPage(pagina)
    janela.setCentralWidget(vista)
    janela.vista = vista
    tela = QApplication.primaryScreen()
    if tela is not None:
        area = tela.availableGeometry()
        largura, altura = min(1280, area.width() - 80), min(860, area.height() - 80)
        janela.setGeometry(area.x() + (area.width() - largura) // 2, area.y() + (area.height() - altura) // 2, largura, altura)
    janela.destroyed.connect(_esquecer)
    return janela


def _tela_cheia(janela, pedido) -> None:
    pedido.accept()
    if pedido.toggleOn():
        janela.antes_maximizada = janela.isMaximized()
        janela.showFullScreen()
    elif getattr(janela, "antes_maximizada", False):
        janela.showMaximized()
    else:
        janela.showNormal()


def _esquecer(*_a) -> None:
    global _janela
    _janela = None


def _barra_escura(janela) -> None:
    """Barra de título escura, na cor do fundo, com cantos do Windows 11."""
    if os.name != "nt":
        return
    try:
        hwnd = int(janela.winId())
        dwm = ctypes.windll.dwmapi
        sim = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(sim), 4)          # modo escuro
        canto = ctypes.c_int(2)
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(canto), 4)        # cantos arredondados
        r, g, b = (int(tema.FUNDO_1[i:i + 2], 16) for i in (1, 3, 5))
        cor = ctypes.c_uint(r | (g << 8) | (b << 16))                       # COLORREF = 0x00BBGGRR
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cor), 4)          # cor da barra
        borda = ctypes.c_uint(0xFFFFFFFE)
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(borda), 4)        # sem filete claro
    except Exception:
        pass


def abrir(pagina: str = "", icone=None) -> None:
    """Abre (ou traz para a frente) a janela de ajustes na página pedida. Chamar na thread do Qt."""
    global _janela
    if _janela is None:
        _janela = _criar()
        if icone is not None:
            _janela.setWindowIcon(icone)
        _janela.vista.load(_endereco(pagina))
        _janela.show()
        _barra_escura(_janela)
    else:
        if pagina:
            _janela.vista.page().runJavaScript(f"typeof irPara === 'function' && irPara({pagina!r})")
        if _janela.isMinimized():
            _janela.showNormal()
        _janela.show()
    _janela.raise_()
    _janela.activateWindow()
