"""Liga a janela de diagnóstico à coleta local sem bloquear a interface."""

from __future__ import annotations

from concurrent.futures import Future
from datetime import datetime
from threading import Thread

from PySide6.QtCore import QObject, QTimer, Signal

from jarvis import checkup
from jarvis.interface.janela_vidro import JanelaVidro


class JanelaCheckup(JanelaVidro):
    fechada = Signal()

    def closeEvent(self, evento) -> None:
        super().closeEvent(evento)
        self.fechada.emit()


class CheckupJanela(QObject):
    pedido = Signal(object)
    resultado = Signal(object)

    def __init__(self, hud) -> None:
        super().__init__(hud)
        self.hud = hud
        self.janela = None
        self.estado: dict = {}
        self.espera: list[Future] = []
        self.limite_apresentacao = QTimer(self)
        self.limite_apresentacao.setSingleShot(True)
        self.limite_apresentacao.timeout.connect(self._apresentado)
        self.pedido.connect(self.iniciar)
        self.resultado.connect(self._concluir)

    def iniciar(self, futuro: Future | None = None) -> None:
        if self.janela is None:
            self.janela = JanelaCheckup("Jarvis · Check-up do sistema", "checkup.html", self._receber,
                                        minimo=(820, 600), icone=self.hud.windowIcon(), parent=self.hud)
            self.janela.fechada.connect(self._apresentado)
            self.janela.resize(1440, 820)
            self.janela.carregar()
        if futuro is not None and not self.janela.isFullScreen():
            self.janela.alternar_tela_cheia()
        elif self.janela.isMinimized():
            self.janela.showNormal()
        else:
            self.janela.show()
        self.janela.raise_()
        self.janela.activateWindow()

        if futuro is not None:
            self.espera.append(futuro)
        if self.estado and not self.estado["apresentado"]:
            self._publicar()
            return
        self.estado = {"id": self.estado.get("id", 0) + 1, "executando": True, "apresentado": False, "itens": [],
                       "modulos": [{"id": id_, "nome": nome} for id_, nome in checkup.MODULOS],
                       "iniciado": datetime.now().astimezone().isoformat(timespec="seconds")}
        self._publicar()
        estado, mudo = self.hud.hud.state, self.hud._muted
        Thread(target=self._coletar, args=(estado, mudo), daemon=True, name="checkup-sistema").start()

    def _receber(self, mensagem: dict) -> None:
        if mensagem.get("tipo") == "pronto":
            self._publicar()
        elif mensagem.get("tipo") == "checkup_apresentado" and mensagem.get("id") == self.estado.get("id"):
            self._apresentado()
        elif mensagem.get("tipo") == "checkup_repetir":
            self._apresentado()
            self.iniciar()

    def _publicar(self) -> None:
        if self.janela is not None and self.estado:
            config = self.hud.config_web()
            identidade = {chave: config[chave] for chave in ("nome", "acento", "versao")}
            self.janela.mandar({"tipo": "checkup_estado", "dados": {**self.estado, "identidade": identidade}})

    def _coletar(self, estado: str, mudo: bool) -> None:
        self.resultado.emit(checkup.verificar(estado, mudo))

    def _concluir(self, itens: list[dict]) -> None:
        self.estado.update(executando=False, itens=itens)
        self._publicar()
        if self.janela and self.janela.isVisible():
            # A fala acompanha o veredito. Libera também se a página falhar ou estiver suspensa.
            self.limite_apresentacao.start(18_000)
        else:
            self._apresentado()

    def _apresentado(self) -> None:
        if not self.estado or self.estado["executando"]:
            return
        self.estado["apresentado"] = True
        self.limite_apresentacao.stop()
        espera, self.espera = self.espera, []
        for futuro in espera:
            futuro.set_result(self.estado["itens"])
