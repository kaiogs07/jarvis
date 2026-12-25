"""Janela sem moldura que continua sendo uma janela do Windows.

A página desenha a própria barra de título; o Windows continua cuidando do resto:
arrastar (startSystemMove), redimensionar pelas bordas (WM_NCHITTEST), encaixe
nas laterais, animação de maximizar, sombra e cantos arredondados do Windows 11.
Sem isso, uma janela "frameless" do Qt perde o snap e a sombra e parece um
pop-up solto.

O conteúdo é um QWebEngineView do perfil compartilhado (jarvis://), com a mesma
ponte JSON dos painéis. Mensagens com tipo "janela" são tratadas aqui; o resto
vai para `ao_receber`.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from ctypes import wintypes

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QMainWindow

from jarvis.interface import tema

_WIN = os.name == "nt"
_BORDA = 7  # px lógicos de alça para redimensionar

if _WIN:
    # Cópia própria do user32: o ctypes.windll.user32 é compartilhado, e um módulo que muda os
    # argtypes dele (ex.: GetWindowRect com outro tipo de RECT) fazia o WM_NCHITTEST abaixo levantar
    # erro dentro do nativeEvent, o que derruba o app inteiro (aconteceu com as mãos no PC em 30/10).
    _user32 = ctypes.WinDLL("user32")
    _dwm = ctypes.windll.dwmapi

    class _MARGINS(ctypes.Structure):
        _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]

    class _NCCALCSIZE_PARAMS(ctypes.Structure):
        _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


# No Mac a janela não perde a moldura: a barra de título fica transparente por cima da
# página (Qt 6.9+), com os três botões do macOS e o redimensionar pela borda que o
# sistema já dá. A página esconde os próprios botões de janela e abre espaço para os
# do Mac à esquerda.
_MAC_NATIVO = sys.platform == "darwin" and hasattr(Qt.WindowType, "ExpandedClientAreaHint")

_CSS_MAC = """
.janela-ctl { display: none !important; }
header.topo, header.sx-topo { padding-left: 84px !important; }
"""


def _bandeiras_janela():
    if _MAC_NATIVO:
        return (Qt.WindowType.Window | Qt.WindowType.ExpandedClientAreaHint
                | Qt.WindowType.NoTitleBarBackgroundHint)
    return Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint


def _vestir_mac(pagina) -> None:
    from PySide6.QtWebEngineCore import QWebEngineScript
    script = QWebEngineScript()
    script.setName("jarvis-mac")
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
    script.setSourceCode(
        "document.documentElement.dataset.sistema='mac';"
        "var s=document.createElement('style');s.textContent=" + json.dumps(_CSS_MAC) + ";"
        "document.head.appendChild(s);")
    pagina.scripts().insert(script)


def _sistema(indice: int, dpi: int) -> int:
    try:
        return int(_user32.GetSystemMetricsForDpi(indice, dpi))
    except Exception:
        return int(_user32.GetSystemMetrics(indice))


class MolduraVidro:
    """Mixin para QMainWindow sem moldura: DWM, bordas de redimensionar, arrastar, maximizar.

    Vem antes de QMainWindow na herança (class X(MolduraVidro, QMainWindow)) e não é QObject.
    """

    _dwm_ok = False

    def alternar_maximizar(self) -> None:
        if self.isFullScreen() or self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def alternar_tela_cheia(self) -> None:
        if self.isFullScreen():
            self.showMaximized() if getattr(self, "_antes_cheia", "") == "max" else self.showNormal()
        else:
            self._antes_cheia = "max" if self.isMaximized() else ""
            self.showFullScreen()

    def comando_moldura(self, acao: str) -> bool:
        """mover, minimizar, maximizar, tela_cheia, fechar. Devolve False se não for comando de moldura."""
        if acao == "mover":
            alca = self.windowHandle()
            if alca is not None and not self.isFullScreen():
                alca.startSystemMove()
        elif acao == "minimizar":
            self.showMinimized()
        elif acao == "maximizar":
            self.alternar_maximizar()
        elif acao == "tela_cheia":
            self.alternar_tela_cheia()
        elif acao == "fechar":
            self.close()
        else:
            return False
        return True

    def showEvent(self, evento) -> None:
        super().showEvent(evento)
        self._preparar_dwm()

    # ------------------------------------------------------------------ Windows
    def _preparar_dwm(self) -> None:
        """Devolve à janela sem moldura o que o Windows dá a uma janela comum."""
        if not _WIN:
            return
        hwnd = int(self.winId())
        try:
            estilo = _user32.GetWindowLongW(hwnd, -16)
            # WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU:
            # sem eles não há encaixe, animação de minimizar nem sombra.
            novo = estilo | 0x00C00000 | 0x00040000 | 0x00020000 | 0x00010000 | 0x00080000
            if novo != estilo:
                _user32.SetWindowLongW(hwnd, -16, novo)
                _user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
            if not self._dwm_ok:
                escuro = ctypes.c_int(1)
                _dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(escuro), 4)
                canto = ctypes.c_int(2)  # DWMWCP_ROUND
                _dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(canto), 4)
                borda = ctypes.c_uint(0xFFFFFFFE)  # DWMWA_COLOR_NONE: sem filete claro na borda
                _dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(borda), 4)
                margens = _MARGINS(0, 0, 0, 1)
                _dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margens))
                self._dwm_ok = True
        except Exception as exc:  # cosmético: a janela funciona sem isso
            print(f"[Interface] DWM indisponível: {exc}")

    def nativeEvent(self, tipo, mensagem):
        # Nunca chamar super().nativeEvent: a chamada base já derrubou o processo
        # (visto no PyQt6; mantido por segurança). Devolver (False, 0) já deixa o Qt tratar a mensagem normalmente.
        if not _WIN or bytes(tipo) != b"windows_generic_MSG":
            return False, 0
        try:
            msg = wintypes.MSG.from_address(int(mensagem))
        except Exception:
            return False, 0

        if msg.message == 0x0083 and msg.wParam:  # WM_NCCALCSIZE: a área útil é a janela toda
            if _user32.IsZoomed(msg.hWnd) and not self.isFullScreen():
                # Maximizada, o Windows põe a janela além da tela pela espessura da moldura.
                params = _NCCALCSIZE_PARAMS.from_address(msg.lParam)
                dpi = _user32.GetDpiForWindow(msg.hWnd) or 96
                fx = _sistema(32, dpi) + _sistema(92, dpi)   # SM_CXSIZEFRAME + SM_CXPADDEDBORDER
                fy = _sistema(33, dpi) + _sistema(92, dpi)   # SM_CYSIZEFRAME + SM_CXPADDEDBORDER
                r = params.rgrc[0]
                r.left += fx
                r.top += fy
                r.right -= fx
                r.bottom -= fy
            return True, 0

        if msg.message == 0x0084:  # WM_NCHITTEST: bordas redimensionam, o resto é da página
            if self.isMaximized() or self.isFullScreen():
                return True, 1  # HTCLIENT
            x = ctypes.c_short(msg.lParam & 0xFFFF).value
            y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
            rect = wintypes.RECT()
            _user32.GetWindowRect(msg.hWnd, ctypes.byref(rect))
            b = int(_BORDA * self.devicePixelRatioF())
            esq, dir_ = x < rect.left + b, x >= rect.right - b
            cima, baixo = y < rect.top + b, y >= rect.bottom - b
            if cima and esq:
                return True, 13
            if cima and dir_:
                return True, 14
            if baixo and esq:
                return True, 16
            if baixo and dir_:
                return True, 17
            if esq:
                return True, 10
            if dir_:
                return True, 11
            if cima:
                return True, 12
            if baixo:
                return True, 15
            return True, 1
        return False, 0


class JanelaVidro(MolduraVidro, QMainWindow):
    """QMainWindow sem moldura com um QWebEngineView e a ponte JSON."""

    estado_janela = Signal(object)

    def __init__(self, titulo: str, pagina: str, ao_receber=None, *, minimo=(420, 320),
                 fundo: str = tema.FUNDO_1, icone=None, parent=None):
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        from jarvis.paineis.janelas import Ponte, perfil_compartilhado

        super().__init__(parent, _bandeiras_janela())
        self.setWindowTitle(titulo)
        self.setMinimumSize(*minimo)
        self.setStyleSheet(f"QMainWindow {{ background: {fundo}; }}")
        if icone is not None:
            self.setWindowIcon(icone)
        self._ao_receber = ao_receber
        self._pagina_rel = pagina
        self._pronta = False
        self._fila: list[str] = []
        self._dwm_ok = False

        self.vista = QWebEngineView(self)
        self.vista.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.pagina = QWebEnginePage(perfil_compartilhado(), self.vista)
        self.pagina.setBackgroundColor(QColor(fundo))
        ajustes = self.pagina.settings()
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)
        # Som da página sem precisar de clique (a abertura da forma humanoide é chamada pela voz).
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        self.ponte = Ponte(self.pagina)
        self.ponte.recebido.connect(self._chegou)
        self.canal = QWebChannel(self.pagina)
        self.canal.registerObject("ponte", self.ponte)
        self.pagina.setWebChannel(self.canal)
        self.vista.setPage(self.pagina)
        self.setCentralWidget(self.vista)
        if _MAC_NATIVO:
            _vestir_mac(self.pagina)
        self.pagina.renderProcessTerminated.connect(lambda *_a: QTimer.singleShot(400, self.recarregar))

    # ------------------------------------------------------------------ página
    def carregar(self) -> None:
        self._pronta = False
        self.vista.load(QUrl(f"jarvis://app/{self._pagina_rel}"))

    def recarregar(self) -> None:
        """O processo de desenho caiu: a página volta e pede o estado de novo ao ficar pronta."""
        self.carregar()

    def mandar(self, mensagem: dict) -> None:
        """Seguro só na thread do Qt. Fora dela, use um sinal."""
        bruto = json.dumps(mensagem, ensure_ascii=False, default=str)
        if self._pronta:
            self.ponte.enviar.emit(bruto)
        else:
            self._fila.append(bruto)
            del self._fila[:-400]

    def _chegou(self, bruto: str) -> None:
        try:
            mensagem = json.loads(bruto)
        except ValueError:
            return
        if not isinstance(mensagem, dict):
            return
        tipo = mensagem.get("tipo")
        if tipo == "pronto":
            self._pronta = True
            for item in self._fila:
                self.ponte.enviar.emit(item)
            self._fila.clear()
            self._avisar_estado()
        elif tipo == "janela":
            self._comando_janela(str(mensagem.get("acao") or ""))
            return
        if self._ao_receber is not None:
            self._ao_receber(mensagem)

    # ------------------------------------------------------------------ comandos de janela
    def _comando_janela(self, acao: str) -> None:
        self.comando_moldura(acao)

    def _avisar_estado(self) -> None:
        estado = {"maximizada": self.isMaximized(), "tela_cheia": self.isFullScreen(),
                  "ativa": self.isActiveWindow()}
        self.estado_janela.emit(estado)
        if self._pronta:
            self.ponte.enviar.emit(json.dumps({"tipo": "janela", **estado}))

    def changeEvent(self, evento) -> None:
        super().changeEvent(evento)
        if evento.type() in (QEvent.Type.WindowStateChange, QEvent.Type.ActivationChange):
            self._avisar_estado()
