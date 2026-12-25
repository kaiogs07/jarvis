"""A janela da ilha (jarvis/ilha.py explica a ideia).

Uma janela sem moldura, transparente e acima da barra de menus, com a página
ilha.html. A pílula é desenhada pela página; aqui a janela só acompanha o tamanho
dela (cresce antes da animação de abrir e encolhe depois da de fechar), para não
cobrir a barra de menus sem necessidade.

O mouse é vigiado por tempo (QCursor), não por eventos: o Jarvis não é o app da
frente quando a ilha aparece, e o macOS não entrega "mouse entrou" a um app inativo
de forma confiável.

Interface usada pela janela principal (hud.py): mostrar(), esconder(), estado(),
avisar() e uso_recente().
"""

from __future__ import annotations

import json
import sys
import time

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication
from PySide6.QtWidgets import QVBoxLayout, QWidget

from jarvis import ilha as regras

_MAC = sys.platform == "darwin"
_FECHAR_APOS = 0.35      # s fora da ilha antes de ela voltar a ser compacta
_ANIMACAO = 0.52         # s da mola de tamanho na página (--d-lenta)
_AVISO = 7.0             # s que um aviso fica aberto


def _geometria_tela() -> dict:
    """Centro do entalhe, topo da tela, entalhe e barra, em coordenadas do Qt."""
    if _MAC:
        from jarvis.interface import ilha_mac
        tela = ilha_mac.escolher(ilha_mac.telas())
        if tela:
            return tela
    principal = QGuiApplication.primaryScreen()
    area = principal.geometry() if principal is not None else QRect(0, 0, 1440, 900)
    util = principal.availableGeometry() if principal is not None else area
    return {"x": area.x(), "y": area.y(), "largura": area.width(), "altura": area.height(),
            "centro": area.x() + area.width() / 2, "entalhe": 0.0,
            "barra": max(0, util.y() - area.y()) or regras.BARRA_PADRAO}


def _encerrando() -> bool:
    """Saindo do Jarvis, a ilha não aparece no lugar do HUD: uma janela à vista faz o Qt desistir de encerrar."""
    try:
        from jarvis.aplicativo import saindo
        if saindo():
            return True
    except Exception:
        pass
    from PySide6.QtCore import QCoreApplication
    return QCoreApplication.closingDown()


class Ilha(QWidget):
    """O Jarvis recolhido no topo da tela."""

    pediu_abrir = Signal()
    pediu_encerrar = Signal()
    _aviso_sig = Signal(str, str)

    def __init__(self, hud=None):
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        from jarvis.paineis.janelas import Ponte, perfil_compartilhado

        bandeiras = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                     | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus
                     | Qt.WindowType.NoDropShadowWindowHint)
        super().__init__(None, bandeiras)
        self.setWindowTitle("Jarvis — Ilha")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        # Qt 6.9+: o layout de uma janela de cima desconta a "área segura", e no Mac a faixa do
        # entalhe e da barra de menus não é segura. A página descia 32 pt e o topo ficava vazio.
        respeita = getattr(Qt.WidgetAttribute, "WA_ContentsMarginsRespectsSafeArea", None)
        if respeita is not None:
            self.setAttribute(respeita, False)
        self.setStyleSheet("background: transparent;")
        self._hud = hud
        self._pronta = False
        self._fila: list[str] = []
        self._forma = "compacta"
        self._estado = "SLEEPING"
        self._geo: dict = {}
        self._medidas: dict = regras.tamanhos(0, regras.BARRA_PADRAO)
        self._fora_desde = 0.0
        self._aviso_ate = 0.0
        self._encolher_em = 0.0
        self._elevada = False
        self._saindo = False
        self._identidade = ("Jarvis", "")
        self._cursor = QPoint()
        self._uso_em = 0.0

        self.vista = QWebEngineView(self)
        self.vista.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.vista.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.vista.setStyleSheet("background: transparent;")
        self.pagina = QWebEnginePage(perfil_compartilhado(), self.vista)
        self.pagina.setBackgroundColor(QColor(0, 0, 0, 0))
        ajustes = self.pagina.settings()
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
        self.ponte = Ponte(self.pagina)
        self.ponte.recebido.connect(self._chegou)
        self.canal = QWebChannel(self.pagina)
        self.canal.registerObject("ponte", self.ponte)
        self.pagina.setWebChannel(self.canal)
        self.vista.setPage(self.pagina)
        self.pagina.renderProcessTerminated.connect(lambda *_a: QTimer.singleShot(400, self._carregar))
        caixa = QVBoxLayout(self)
        caixa.setContentsMargins(0, 0, 0, 0)
        caixa.addWidget(self.vista)

        self._aviso_sig.connect(self._avisar)
        self._relogio = QTimer(self)          # mouse e fim de aviso
        self._relogio.setInterval(80)
        self._relogio.timeout.connect(self._passo)
        self._dados = QTimer(self)            # o que a ilha mostra ao abrir
        self._dados.setInterval(2000)
        self._dados.timeout.connect(self._mandar_resumo)
        self._uso = QTimer(self)              # mouse mexendo na janela principal (não recolher no meio do uso)
        self._uso.setInterval(1000)
        self._uso.timeout.connect(self._vigiar_uso)
        self._uso.start()
        for sinal in ("screenAdded", "screenRemoved", "primaryScreenChanged"):
            try:
                getattr(QGuiApplication.instance(), sinal).connect(lambda *_a: self._posicionar())
            except Exception:
                pass
        self._carregar()

    # ------------------------------------------------------------------ página
    def _carregar(self) -> None:
        self._pronta = False
        self.vista.load(QUrl("jarvis://app/ilha.html"))

    def _mandar(self, mensagem: dict) -> None:
        bruto = json.dumps(mensagem, ensure_ascii=False, default=str)
        if self._pronta:
            self.ponte.enviar.emit(bruto)
        else:
            self._fila.append(bruto)
            del self._fila[:-50]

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
            self._mandar_geo()
            self._mandar({"tipo": "forma", "forma": self._forma})
            self._mandar({"tipo": "estado", "estado": self._estado})
            self._mandar_resumo()
        elif tipo == "abrir":
            self.pediu_abrir.emit()
        elif tipo == "encerrar":
            self.pediu_encerrar.emit()

    # ------------------------------------------------------------------ posição e tamanho
    def _posicionar(self) -> None:
        self._geo = _geometria_tela()
        self._medidas = regras.tamanhos(self._geo.get("entalhe", 0), self._geo.get("barra", 0))
        self._mandar_geo()
        self._ajustar_janela(self._forma)

    def _mandar_geo(self) -> None:
        self._mandar({"tipo": "geo", "formas": self._medidas, "entalhe": self._geo.get("entalhe", 0),
                      "barra": self._geo.get("barra", regras.BARRA_PADRAO)})

    def _retangulo(self, forma: str) -> QRect:
        medida = self._medidas.get(forma) or self._medidas["compacta"]
        centro = float(self._geo.get("centro", 0))
        topo = int(self._geo.get("y", 0))
        return QRect(int(round(centro - medida["w"] / 2)), topo, medida["w"], medida["h"])

    def _ajustar_janela(self, forma: str) -> None:
        if not self._geo:
            return
        self._por(self._retangulo(forma))

    def _por(self, ret: QRect) -> None:
        self.setGeometry(ret)
        if _MAC and self.isVisible():
            from jarvis.interface import ilha_mac
            ilha_mac.posicionar(self, ret.x(), ret.y(), ret.width(), ret.height())

    def _mudar_forma(self, forma: str) -> None:
        if forma not in regras.FORMAS or forma == self._forma:
            return
        anterior = self._retangulo(self._forma)
        nova = self._retangulo(forma)
        self._forma = forma
        if nova.width() >= anterior.width() and nova.height() >= anterior.height():
            # Crescer: a janela primeiro, a pílula anima por dentro.
            self._ajustar_janela(forma)
            self._encolher_em = 0.0
        else:
            # Encolher: a pílula anima e a janela acompanha no fim; até lá, cabe as duas.
            self._por(anterior.united(nova))
            self._encolher_em = time.monotonic() + _ANIMACAO
        self._mandar({"tipo": "forma", "forma": forma})

    # ------------------------------------------------------------------ interface pública
    def mostrar(self) -> None:
        if not regras.ligada() or _encerrando():
            return
        self._saindo = False
        self._identidade = self._ler_identidade()
        self._forma = "ouvindo" if self._estado == "LISTENING" else "compacta"
        self._posicionar()
        self._mandar({"tipo": "forma", "forma": self._forma})
        if not self.isVisible():
            self.show()
            if _MAC and not self._elevada:
                from jarvis.interface import ilha_mac
                self._elevada = ilha_mac.elevar(self)
            self._ajustar_janela(self._forma)   # de novo, já visível: no Mac o quadro nativo vai para o topo
            self._mandar({"tipo": "entrar"})
        self.raise_()
        self._mandar_resumo()
        self._relogio.start()
        self._dados.start()

    def esconder(self, animar: bool = True) -> None:
        self._relogio.stop()
        self._dados.stop()
        if not self.isVisible() or self._saindo:
            return
        if not animar:
            self.hide()
            return
        self._saindo = True
        self._mandar({"tipo": "sair"})

        def _fim() -> None:
            if self._saindo:
                self._saindo = False
                self.hide()
                self._forma = "compacta"
        QTimer.singleShot(240, _fim)

    def estado(self, estado: str) -> None:
        self._estado = str(estado or "")
        self._mandar({"tipo": "estado", "estado": self._estado})
        if not self.isVisible() or self._saindo:
            return
        if self._estado == "LISTENING" and self._forma == "compacta":
            self._mudar_forma("ouvindo")
        elif self._estado != "LISTENING" and self._forma == "ouvindo":
            self._mudar_forma("compacta")

    def avisar(self, titulo: str, texto: str) -> None:
        """De qualquer thread. Só aparece com a ilha à vista (com a janela aberta, o aviso é do HUD)."""
        self._aviso_sig.emit(str(titulo or ""), str(texto or ""))

    def uso_recente(self, segundos: float = 60.0) -> bool:
        """O mouse mexeu sobre a janela principal, com ela na frente, nos últimos segundos."""
        return bool(self._uso_em) and time.monotonic() - self._uso_em < segundos

    # ------------------------------------------------------------------ por dentro
    def _avisar(self, titulo: str, texto: str) -> None:
        if not self.isVisible() or self._saindo:
            return
        self._mandar({"tipo": "aviso", "titulo": titulo, "texto": texto})
        self._aviso_ate = time.monotonic() + _AVISO
        self._mudar_forma("aviso")

    def _passo(self) -> None:
        agora = time.monotonic()
        if self._encolher_em and agora >= self._encolher_em:
            self._encolher_em = 0.0
            self._ajustar_janela(self._forma)
        if self._forma == "aviso":
            if agora < self._aviso_ate:
                return
            self._aviso_ate = 0.0
            self._mudar_forma("ouvindo" if self._estado == "LISTENING" else "compacta")
            return
        dentro = self._retangulo(self._forma).contains(QCursor.pos())
        if dentro:
            self._fora_desde = 0.0
            if self._forma == "compacta":
                self._mandar_resumo()
                self._mudar_forma("aberta")
        elif self._forma == "aberta":
            if not self._fora_desde:
                self._fora_desde = agora
            elif agora - self._fora_desde >= _FECHAR_APOS:
                self._fora_desde = 0.0
                self._mudar_forma("ouvindo" if self._estado == "LISTENING" else "compacta")

    def _vigiar_uso(self) -> None:
        hud = self._hud
        if hud is None:
            return
        posicao = QCursor.pos()
        mexeu = posicao != self._cursor
        self._cursor = posicao
        try:
            na_frente = hud.isVisible() and hud.isActiveWindow() and hud.frameGeometry().contains(posicao)
        except RuntimeError:
            return
        if mexeu and na_frente:
            self._uso_em = time.monotonic()

    def _ler_identidade(self) -> tuple[str, str]:
        hud = self._hud
        nome, acento = "Jarvis", ""
        if hud is None:
            return nome, acento
        try:
            config = hud.config_web()
            nome = str(config.get("nome") or nome)
            acento = str(config.get("acento") or "")
        except Exception:
            nome = str(getattr(hud, "_assistant_name", nome) or nome)
        return (nome[:1].upper() + nome[1:].lower()) if nome.isupper() else nome, acento

    def _mandar_resumo(self) -> None:
        pacote, janela, pendentes = {}, {}, []
        camada = getattr(self._hud, "_camada_lkm2", None)
        if camada is not None:
            pacote = dict(getattr(camada, "_pacote_web", None) or {})
        try:
            from jarvis import janela_ativa
            janela = janela_ativa.ultima()
        except Exception:
            janela = {}
        try:
            from jarvis import lembretes
            pendentes = lembretes.pendentes()
        except Exception:
            pendentes = []
        nome, acento = self._identidade
        self._mandar(regras.resumo(pacote=pacote, janela=janela, lembretes=pendentes, nome=nome, acento=acento))


_ilha: Ilha | None = None


def instalar(hud) -> Ilha | None:
    """Cria a ilha da janela principal, se ela estiver disponível e ligada. Na thread do Qt."""
    global _ilha
    if not regras.ligada():
        return None
    if _ilha is None:
        _ilha = Ilha(hud)
        _ilha.pediu_abrir.connect(lambda: getattr(hud, "_abrir_pela_voz", lambda: None)())
        from jarvis.aplicativo import sair
        _ilha.pediu_encerrar.connect(sair)
    hud._ilha = _ilha
    return _ilha


def avisar(titulo: str, texto: str) -> None:
    """De qualquer thread; sem ilha, não faz nada."""
    if _ilha is not None:
        _ilha.avisar(titulo, texto)


def _demo() -> None:
    """Abre só a ilha, sem o resto do Jarvis, e passa pelas formas: .venv/bin/python3 -m jarvis.interface.ilha"""
    from jarvis.paineis import janelas as janelas_paineis
    janelas_paineis.preparar_qt()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    ilha = Ilha(None)
    ilha.pediu_abrir.connect(lambda: print("[Ilha] clique: abrir o Jarvis"))
    ilha.pediu_encerrar.connect(lambda: (print("[Ilha] Encerrar"), app.quit()))
    ilha.mostrar()
    passos = [(2500, lambda: ilha.estado("LISTENING")), (5000, lambda: ilha.estado("SLEEPING")),
              (6500, lambda: ilha.avisar("Lembrete", "Reunião com o Miguel em 10 minutos.")),
              (15000, lambda: ilha._mudar_forma("aberta")), (19000, lambda: ilha._mudar_forma("compacta"))]
    for espera, passo in passos:
        QTimer.singleShot(espera, passo)
    if "--ficar" not in sys.argv:
        QTimer.singleShot(23000, app.quit)
    app.exec()


if __name__ == "__main__":
    _demo()
