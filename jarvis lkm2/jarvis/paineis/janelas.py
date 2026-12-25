"""Janelas dos painéis: uma por painel, independentes da janela principal.

Cada janela é um QWebEngineView que carrega o frontend local por um esquema
próprio (jarvis://), fala com o Python por QtWebChannel e não alcança a rede:
só imagens http(s) passam pelo filtro. Tudo aqui roda na thread do Qt; quem
está em outra thread fala por sinais.
"""

from __future__ import annotations

import json
import mimetypes

from PySide6.QtCore import QBuffer, QByteArray, QFile, QIODevice, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QMainWindow

from jarvis import parte
from jarvis.interface import tema
from jarvis.interface.janela_vidro import MolduraVidro
from jarvis.paineis import arquivos

ESQUEMA = b"jarvis"
_preparado = False
_perfil = None
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("model/gltf+json", ".gltf")


def preparar_qt() -> bool:
    """Chamar ANTES de criar o QApplication: registra o esquema e carrega o WebEngine."""
    global _preparado
    if _preparado:
        return True
    try:
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtWebEngineCore import QWebEngineUrlScheme
        import PySide6.QtWebEngineWidgets  # noqa: F401  precisa existir antes do QApplication
    except Exception as exc:
        print(f"[Paineis] navegador embutido indisponível: {exc}")
        return False
    if QCoreApplication.instance() is not None:
        print("[Paineis] o QApplication já existia; os painéis ficam desligados nesta sessão.")
        return False
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    # Datas, números e corretor em português no Chromium embutido (sem isto: mm/dd/yyyy).
    import os
    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if "--lang=" not in flags:
        flags = (flags + " --lang=pt-BR").strip()
    # Mãos no PC: a página do HUD lê a câmera com o Jarvis atrás das outras janelas ou minimizado;
    # sem isto o Chromium segura os timers dela em 1 por segundo e o cursor da mão trava.
    for extra in ("--disable-background-timer-throttling", "--disable-renderer-backgrounding"):
        if extra not in flags:
            flags += " " + extra
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = flags.strip()
    esquema = QWebEngineUrlScheme(ESQUEMA)
    esquema.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    esquema.setFlags(QWebEngineUrlScheme.Flag.SecureScheme | QWebEngineUrlScheme.Flag.LocalAccessAllowed
                     | QWebEngineUrlScheme.Flag.CorsEnabled | QWebEngineUrlScheme.Flag.ContentSecurityPolicyIgnored
                     # fetch(): o holograma busca o quadro da câmera e o MediaPipe carrega WASM e modelo assim.
                     | QWebEngineUrlScheme.Flag.FetchApiAllowed)
    QWebEngineUrlScheme.registerScheme(esquema)
    _preparado = True
    return True


def disponivel() -> bool:
    return _preparado and arquivos.prontos()


def perfil_compartilhado():
    """O perfil web da sessão: HUD, estação e painéis usam o mesmo.

    Sem nome, é um perfil de memória: nada do que a interface mostra fica no disco
    do navegador. Ele serve jarvis://app/, injeta o qwebchannel e bloqueia a rede.
    Chamar na thread do Qt.
    """
    global _perfil
    if _perfil is not None:
        return _perfil
    from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineScript
    from PySide6.QtWidgets import QApplication
    perfil = QWebEngineProfile(QApplication.instance())
    perfil.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
    perfil.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
    perfil._esquema = _Esquema(perfil)
    perfil.installUrlSchemeHandler(ESQUEMA, perfil._esquema)
    perfil._filtro = _Filtro(perfil)
    perfil.setUrlRequestInterceptor(perfil._filtro)
    arquivo = QFile(":/qtwebchannel/qwebchannel.js")
    if arquivo.open(QIODevice.OpenModeFlag.ReadOnly):
        roteiro = QWebEngineScript()
        roteiro.setName("qwebchannel")
        roteiro.setSourceCode(bytes(arquivo.readAll()).decode("utf-8"))
        roteiro.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        roteiro.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        roteiro.setRunsOnSubFrames(False)
        perfil.scripts().insert(roteiro)
        arquivo.close()
    _perfil = perfil
    return perfil


class Ponte(QObject):
    """O único objeto que a página enxerga."""

    enviar = Signal(str)
    recebido = Signal(str)

    @Slot(str)
    def receber(self, bruto: str) -> None:
        self.recebido.emit(bruto)


class _Janela(MolduraVidro, QMainWindow):
    """Janela de um painel: sem moldura, com a barra de título desenhada pela página."""

    fechando = Signal(str)

    def __init__(self, painel_id: str, titulo: str, perfil, icone=None):
        from PySide6.QtWebEngineWidgets import QWebEngineView

        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.perfil = perfil
        self.painel_id = painel_id
        self.pronta = False
        self.fila: list[str] = []
        self.recargas = 0
        self.recuperando = False
        self.setWindowTitle(f"{titulo} — Jarvis")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setStyleSheet(f"background:{tema.FUNDO_1};")
        if icone is not None:
            self.setWindowIcon(icone)
        self.setMinimumSize(420, 320)

        self.vista = QWebEngineView(self)
        self.vista.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.pagina = None
        self.montar_pagina()
        self.setCentralWidget(self.vista)

    def montar_pagina(self) -> None:
        """Página, canal e ponte novos. É o começo de toda janela e a volta de uma queda do navegador."""
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings

        antiga = self.pagina
        self.pronta = False
        self.pagina = QWebEnginePage(self.perfil, self.vista)
        self.pagina.setBackgroundColor(QColor(tema.FUNDO_1))
        ajustes = self.pagina.settings()
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, False)
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        self.ponte = Ponte(self.pagina)
        self.canal = QWebChannel(self.pagina)
        self.canal.registerObject("ponte", self.ponte)
        self.pagina.setWebChannel(self.canal)
        self.vista.setPage(self.pagina)
        if antiga is not None:
            antiga.deleteLater()

    def mandar(self, bruto: str) -> None:
        if self.pronta:
            self.ponte.enviar.emit(bruto)
        else:
            self.fila.append(bruto)

    def liberar(self) -> None:
        self.pronta = True
        for bruto in self.fila:
            self.ponte.enviar.emit(bruto)
        self.fila.clear()

    def closeEvent(self, evento) -> None:
        self.fechando.emit(self.painel_id)
        super().closeEvent(evento)

    def changeEvent(self, evento) -> None:
        super().changeEvent(evento)
        from PySide6.QtCore import QEvent
        if evento.type() == QEvent.Type.WindowStateChange:
            self.mandar(json.dumps({"tipo": "janela", "maximizada": self.isMaximized()}))


class Gerente(QObject):
    """Abre, foca, move, fixa e fecha as janelas. Seguro de chamar de qualquer thread."""

    _abrir = Signal(str, str, int, int)
    _mandar = Signal(str, str)
    _comando = Signal(str, str, object)

    def __init__(self, ao_receber, ao_fechar, ao_falhar, icone=None):
        super().__init__()
        self._janelas: dict[str, _Janela] = {}
        self._ao_receber = ao_receber
        self._ao_fechar = ao_fechar
        self._ao_falhar = ao_falhar
        self._icone = icone
        self._perfil = None
        self._abertas = 0
        self._abrir.connect(self._fazer_abrir)
        self._mandar.connect(self._fazer_mandar)
        self._comando.connect(self._fazer_comando)

    # ------------------------------------------------- chamadas de fora
    def abrir(self, painel_id: str, titulo: str, largura: int = 1040, altura: int = 760) -> None:
        self._abrir.emit(painel_id, titulo, largura, altura)

    def mandar(self, painel_id: str, mensagem: dict) -> None:
        self._mandar.emit(painel_id, json.dumps(mensagem, ensure_ascii=False, default=str))

    def focar(self, painel_id: str) -> None:
        self._comando.emit(painel_id, "focar", None)

    def fechar(self, painel_id: str) -> None:
        self._comando.emit(painel_id, "fechar", None)

    def fixar(self, painel_id: str, valor: bool) -> None:
        self._comando.emit(painel_id, "fixar", bool(valor))

    def mover(self, painel_id: str, geometria: dict) -> None:
        self._comando.emit(painel_id, "mover", geometria)

    def minimizar(self, painel_id: str) -> None:
        self._comando.emit(painel_id, "minimizar", None)

    def titulo(self, painel_id: str, titulo: str) -> None:
        self._comando.emit(painel_id, "titulo", titulo)

    def fechar_todas(self) -> None:
        for painel_id in list(self._janelas):
            self._comando.emit(painel_id, "fechar", None)

    def aquecer(self) -> None:
        """Sobe o motor do navegador antes do primeiro painel. Chamar na thread do Qt.

        A primeira página de uma sessão inicia o Chromium e segura o processo por quase meio
        segundo. Feito aqui, isso acontece na partida do aplicativo e não no meio de uma fala.
        """
        if getattr(self, "_morna", None) is not None:
            return
        try:
            from PySide6.QtWebEngineCore import QWebEnginePage
            self._morna = QWebEnginePage(self._perfil_web(), self)
            self._morna.setHtml(f"<html><body style='background:{tema.FUNDO_1}'></body></html>", QUrl("jarvis://app/"))
        except Exception as exc:
            print(f"[Paineis] pré-aquecimento falhou: {exc}")

    def abertas(self) -> list[str]:
        return list(self._janelas)

    def janela(self, painel_id: str):
        return self._janelas.get(painel_id)

    # ------------------------------------------------- thread do Qt
    def _perfil_web(self):
        if self._perfil is None:
            self._perfil = perfil_compartilhado()
        return self._perfil

    def _fazer_abrir(self, painel_id: str, titulo: str, largura: int, altura: int) -> None:
        if painel_id in self._janelas:
            self._fazer_comando(painel_id, "focar", None)
            return
        try:
            janela = _Janela(painel_id, titulo, self._perfil_web(), self._icone)
        except Exception as exc:
            self._ao_falhar(painel_id, f"O navegador embutido não abriu: {exc}")
            return
        self._janelas[painel_id] = janela
        janela.fechando.connect(self._fechou)
        self._ligar(janela)
        self._posicionar(janela, largura, altura)
        janela.vista.load(QUrl("jarvis://app/index.html"))
        janela.show()
        janela.raise_()
        janela.activateWindow()

    def _ligar(self, janela: _Janela) -> None:
        pid = janela.painel_id
        janela.ponte.recebido.connect(lambda bruto, pid=pid: self._chegou(pid, bruto))
        janela.pagina.renderProcessTerminated.connect(lambda *_a, pid=pid: self._caiu(pid))
        janela.pagina.loadFinished.connect(lambda ok, pid=pid: None if ok else self._falha_de_carga(pid))

    def _falha_de_carga(self, painel_id: str) -> None:
        janela = self._janelas.get(painel_id)
        # Durante a volta de uma queda a carga antiga é abortada: isso não é falha do painel.
        if janela is not None and not janela.recuperando:
            self._ao_falhar(painel_id, "A página do painel não carregou.")

    def _posicionar(self, janela: _Janela, largura: int, altura: int) -> None:
        tela = QGuiApplication.primaryScreen()
        area = tela.availableGeometry() if tela else None
        if area is None:
            janela.resize(largura, altura)
            return
        largura = min(largura, area.width() - 80)
        altura = min(altura, area.height() - 80)
        # Em cascata, para um painel novo não nascer exatamente em cima do anterior.
        passo = (self._abertas % 6) * 34
        self._abertas += 1
        x = area.x() + max(20, (area.width() - largura) // 2 - 90) + passo
        y = area.y() + max(20, (area.height() - altura) // 2 - 60) + passo
        janela.setGeometry(min(x, area.right() - largura), min(y, area.bottom() - altura), largura, altura)

    def _fazer_mandar(self, painel_id: str, bruto: str) -> None:
        janela = self._janelas.get(painel_id)
        if janela is not None:
            janela.mandar(bruto)

    def _fazer_comando(self, painel_id: str, comando: str, valor) -> None:
        janela = self._janelas.get(painel_id)
        if janela is None:
            return
        if comando == "focar":
            if janela.isMinimized():
                janela.showNormal()
            janela.show()
            janela.raise_()
            janela.activateWindow()
        elif comando == "fechar":
            janela.close()
        elif comando == "minimizar":
            janela.showMinimized()
        elif comando == "titulo":
            janela.setWindowTitle(f"{valor} — Jarvis")
        elif comando == "fixar":
            geometria = janela.geometry()
            janela.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(valor))
            # Trocar a flag esconde a janela; ela volta no mesmo lugar.
            janela.setGeometry(geometria)
            janela.show()
            janela.mandar(json.dumps({"tipo": "janela", "fixada": bool(valor)}))
        elif comando == "mover" and isinstance(valor, dict):
            g = janela.geometry()
            janela.setGeometry(int(valor.get("x", g.x())), int(valor.get("y", g.y())),
                               int(valor.get("largura", g.width())), int(valor.get("altura", g.height())))

    def _chegou(self, painel_id: str, bruto: str) -> None:
        try:
            mensagem = json.loads(bruto)
        except ValueError:
            return
        if not isinstance(mensagem, dict):
            return
        janela = self._janelas.get(painel_id)
        if janela is None:
            return
        if mensagem.get("tipo") == "pronto":
            janela.liberar()
            janela.mandar(json.dumps({"tipo": "janela", "fixada": bool(janela.windowFlags() & Qt.WindowType.WindowStaysOnTopHint),
                                      "maximizada": janela.isMaximized()}))
        # Arrastar, minimizar, maximizar e fechar vêm da barra desenhada pela página.
        if mensagem.get("tipo") == "janela" and janela.comando_moldura(str(mensagem.get("comando") or "")):
            return
        self._ao_receber(painel_id, mensagem)

    def _caiu(self, painel_id: str) -> None:
        janela = self._janelas.get(painel_id)
        if janela is None:
            return
        if janela.recuperando:
            return
        janela.pronta = False
        janela.recargas += 1
        janela.recuperando = True
        if janela.recargas > 2:
            self._ao_falhar(painel_id, "O navegador embutido caiu repetidas vezes.")
            return
        # Uma queda do processo de desenho não fecha o painel: a página volta e o serviço reenvia o programa.
        QTimer.singleShot(300, lambda: self._recarregar(painel_id))

    def _recarregar(self, painel_id: str) -> None:
        janela = self._janelas.get(painel_id)
        if janela is None:
            return
        # A página antiga morreu com o processo, e o canal com ela: monta tudo de novo.
        janela.montar_pagina()
        self._ligar(janela)
        janela.vista.load(QUrl("jarvis://app/index.html"))
        QTimer.singleShot(1500, lambda: setattr(janela, "recuperando", False))

    def _fechou(self, painel_id: str) -> None:
        if self._janelas.pop(painel_id, None) is not None:
            self._ao_fechar(painel_id)


def _criar_filtro_e_esquema():
    from PySide6.QtWebEngineCore import (QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor,
                                       QWebEngineUrlRequestJob, QWebEngineUrlSchemeHandler)

    class Esquema(QWebEngineUrlSchemeHandler):
        """Serve os arquivos compilados do frontend. Nada fora da pasta web sai por aqui."""

        def requestStarted(self, pedido) -> None:
            caminho = pedido.requestUrl().path().lstrip("/") or "index.html"
            if caminho.startswith("midia/"):
                # Capas, quadros da câmera e QR: bytes em memória, guardados pela interface.
                from jarvis.interface.midia import obter
                achado = obter(caminho[len("midia/"):])
                if achado is None:
                    pedido.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
                    return
                corpo = QBuffer(pedido)
                corpo.setData(QByteArray(achado[0]))
                corpo.open(QIODevice.OpenModeFlag.ReadOnly)
                pedido.reply(achado[1].encode("ascii"), corpo)
                return
            videos = parte("videos") if caminho.startswith("quadro/") else None
            raiz = None
            if videos:
                # Miniaturas das cenas de vídeo: a única coisa fora da pasta da página que ela pode pedir.
                raiz, caminho = videos.QUADROS, caminho[len("quadro/"):]
            elif caminho.startswith("holo/"):
                # Modelos do holograma: os que os agentes da Sexta escreveram e os arquivos 3D abertos.
                from jarvis.holograma import pasta as pasta_holograma
                raiz, caminho = pasta_holograma(), caminho[len("holo/"):]
            try:
                if raiz is None:
                    alvo = arquivos.achar(caminho)
                    if alvo is None:
                        raise FileNotFoundError(caminho)
                else:
                    alvo = (raiz / caminho).resolve()
                    alvo.relative_to(raiz.resolve())
                dados = alvo.read_bytes()
            except (ValueError, OSError):
                pedido.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
                return
            tipo = mimetypes.guess_type(alvo.name)[0] or "application/octet-stream"
            if alvo.suffix == ".js":
                tipo = "text/javascript"
            corpo = QBuffer(pedido)
            corpo.setData(QByteArray(dados))
            corpo.open(QIODevice.OpenModeFlag.ReadOnly)
            pedido.reply(tipo.encode("ascii"), corpo)

    class Filtro(QWebEngineUrlRequestInterceptor):
        """A página não faz pedidos de rede. Só imagens remotas (capas de notícia) passam."""

        def interceptRequest(self, info) -> None:
            url = info.requestUrl()
            esquema = url.scheme()
            if esquema in ("jarvis", "qrc", "data", "blob"):
                return
            imagem = info.resourceType() in (QWebEngineUrlRequestInfo.ResourceType.ResourceTypeImage,
                                             QWebEngineUrlRequestInfo.ResourceType.ResourceTypeFavicon)
            if esquema in ("http", "https") and imagem:
                return
            info.block(True)

    return Esquema, Filtro


def _Esquema(pai):
    return _criar_filtro_e_esquema()[0](pai)


def _Filtro(pai):
    return _criar_filtro_e_esquema()[1](pai)
