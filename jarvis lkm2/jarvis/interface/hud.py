"""Janela principal do Jarvis (Vidro orbital).

O desenho é React (interface-web/hud) dentro de uma JanelaVidro. Aqui fica o que a
página não faz: o estado da voz e o nível do som que movem o núcleo, o registro da
conversa, o vídeo nativo por cima da página, os arquivos soltos na janela e as ações
que a página pede. `JarvisUI`, no fim do arquivo, é o que a voz e as ferramentas recebem.

Protocolo com a página (JSON pela ponte):
  Python → página: {"tipo": "estado" | "audio" | "log" | "pacote" | "telas" | "config" | ...}
  página → Python: {"tipo": "chamar", "op", "ferramenta", "args"} → {"tipo": "resultado", "op", "ok", "dados"}
"""

from __future__ import annotations

import math
import os
import re
import sys
import threading
import time
from collections import deque
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")

from PySide6.QtCore import QEvent, QObject, QRect, QSizeF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QGuiApplication, QKeySequence, QPainterPath, QPalette, QRegion,
                         QShortcut)
from PySide6.QtWidgets import QApplication, QFileDialog, QFrame, QGraphicsScene, QGraphicsView
from shiboken6 import isValid

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
except Exception as _e:  # noqa: BLE001 - relatado, nunca fatal
    QMediaPlayer = QAudioOutput = QGraphicsVideoItem = None
    print(f"[Video] reprodução indisponível ({_e}).")
HAVE_VIDEO = QMediaPlayer is not None

from jarvis import completo, parte, plataforma
from jarvis.interface import midia, tema
from jarvis.interface.checkup_janela import CheckupJanela
from jarvis.interface.janela_vidro import JanelaVidro
from jarvis.nucleo import confirmacao, dispositivos, ia, palavra, preferencias, tecla
from jarvis.provedores.descobrir import tem_chave_de_voz

APP_VERSION = "LKM2"
VERSAO = "2.0"            # a página escreve "LKM2 · <versão>"
_DEFAULT_W, _DEFAULT_H = 1440, 900
_MIN_W, _MIN_H = 980, 640
_ACENTO_ANTIGO = "#58dce8"   # o padrão de antes do gelo; quem está com ele nunca escolheu uma cor
_COR = re.compile(r"#[0-9a-f]{6}")

# O que a voz pendura na janela para receber os pedidos da pessoa. Vale None enquanto ela não sobe.
_GANCHOS = ("on_text_command", "on_interrupt", "on_mute", "on_mic_aberto", "on_voice_change",
            "on_audio_device_change", "on_remote_clicked", "get_plugins", "get_plugin_settings", "wake_get_state",
            "on_wake_toggle", "on_wake_manual", "on_push_to_talk", "ptt_hold")


def _chamar(gancho, registro: "_Registro", *valores) -> None:
    """Usa um gancho da voz, se houver. Erro de lá vira linha no registro e não desfaz o que a janela já fez."""
    if gancho is None:
        return
    try:
        gancho(*valores)
    except Exception as exc:
        registro.append_log(f"ERR: A voz não atendeu a este pedido: {exc}")


def _entregar(gancho, texto: str) -> None:
    """Texto para a conversa, em thread própria: a voz pode demorar para aceitar."""
    if gancho is not None:
        threading.Thread(target=gancho, args=(texto,), daemon=True, name="texto-da-janela").start()


_SEM_CHAVE = ("SYS: Para conversar eu preciso de uma chave do Gemini ou da Vertex. "
              "Ela entra em Ajustes, quando você quiser.")


def _este_sistema() -> str:
    return "windows" if plataforma.WINDOWS else "mac" if plataforma.MAC else "linux"


def normalizar_acento(cor: str) -> str:
    """A cor escolhida dá o matiz; saturação e brilho são do tema.

    Um azul puro (#0800ff) vira um azul-lavanda luminoso: a escolha é respeitada e o
    destaque continua legível sobre o grafite.
    """
    import colorsys
    cor = (cor or "").strip().lower()
    try:
        r, g, b = (int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5))
    except (ValueError, IndexError):
        return tema.ACENTO
    h, s, _v = colorsys.rgb_to_hsv(r, g, b)
    s = s * 0.3 if s < 0.08 else min(0.55, max(0.22, s))
    r, g, b = colorsys.hsv_to_rgb(h, s, 1.0)
    return "#{:02x}{:02x}{:02x}".format(round(r * 255), round(g * 255), round(b * 255))


def _acento(cor) -> str:
    cor = str(cor or "").strip().lower()
    return normalizar_acento(cor) if _COR.fullmatch(cor) and cor != _ACENTO_ANTIGO else tema.ACENTO


def _diagnostico(nome: str) -> bool:
    try:
        from jarvis.ajustes import diagnostico
        return diagnostico(nome)
    except Exception:
        return False


def _fmt_tamanho(tamanho: int) -> str:
    if tamanho < 1024:
        return f"{tamanho} B"
    if tamanho < 1024 ** 2:
        return f"{tamanho / 1024:.1f} KB"
    if tamanho < 1024 ** 3:
        return f"{tamanho / 1024 ** 2:.1f} MB"
    return f"{tamanho / 1024 ** 3:.1f} GB"


_ROTULOS_ESTADO = {
    "MUTED": "Microfone silenciado", "LISTENING": "Ouvindo", "SPEAKING": "Respondendo",
    "THINKING": "Processando", "PROCESSING": "Processando", "SLEEPING": "Em espera",
    "INITIALISING": "Inicializando", "OFF": "Desligado", "OFFLINE": "Desconectado",
    "DISCONNECTED": "Desconectado", "SHUTDOWN": "Desligado",
}
_DESLIGADOS = {"MUTED", "SLEEPING", "OFF", "OFFLINE", "DISCONNECTED", "SHUTDOWN"}

_FALHAS_DO_VIDEO = {
    "ResourceError": "não consegui abrir o arquivo ou o endereço",
    "FormatError": "este formato não toca neste computador",
    "NetworkError": "a conexão falhou",
    "AccessDeniedError": "sem permissão para abrir",
}


def estado_visual(state: str, muted: bool) -> str:
    """Azul escuta, âmbar fala e pensa, vermelho desliga."""
    if muted or state in _DESLIGADOS:
        return "desligado"
    if state == "SPEAKING":
        return "falando"
    if state in ("THINKING", "PROCESSING"):
        return "pensando"
    if state == "LISTENING":
        return "escutando"
    return "ocioso"


def _fracao(valor) -> float | None:
    """`valor` preso entre 0 e 1, ou None se não é um número."""
    try:
        return min(1.0, max(0.0, float(valor)))
    except (TypeError, ValueError, OverflowError):
        return None


class _EstadoHud:
    """O que a página desenha da conversa: o estado e o nível do som. Aqui nada é pintado.

    O nível sobe pelas threads de áudio e desce no tique da janela. A camada, a ilha e o
    holograma leem estes atributos.
    """

    def __init__(self) -> None:
        self.state, self.speaking, self.muted = "INITIALISING", False, False
        self._telemetria: dict = {}
        self._eventos_hud: deque = deque(maxlen=16)
        self._trava = threading.Lock()          # a agenda é escrita pela voz e lida pela janela
        self._live_amp = self._amp_disp = 0.0   # o pico desde o último tique; o que está na tela
        self._visemes: tuple[list[float], float, float] | None = None   # níveis, hora do primeiro, duração de cada um
        self._vis_i: int | None = None          # o próximo nível a mostrar

    def set_audio_level(self, level) -> None:
        nivel = _fracao(level)
        if nivel is not None:
            self._live_amp = max(self._live_amp, nivel)

    def push_visemes(self, frames, hop, at) -> None:
        """Agenda os níveis da fala na hora em que cada um vai soar no alto-falante.

        A voz entrega o som em lotes, antes de ele tocar; o primeiro item de cada quadro é o nível.
        """
        try:
            duracao, inicio = max(0.001, float(hop)), float(at)
            niveis = [_fracao(quadro[0]) or 0.0 for quadro in frames or ()]
        except (TypeError, ValueError, LookupError, OverflowError):
            return
        if not niveis or not math.isfinite(duracao + inicio):
            return
        with self._trava:
            if not self._emendar(niveis, duracao, inicio):
                self._visemes, self._vis_i = (niveis, inicio, duracao), None

    def _emendar(self, niveis: list[float], duracao: float, inicio: float) -> bool:
        """Continua a agenda atual, se o lote tem o mesmo passo e encosta nela."""
        if self._visemes is None:
            return False
        agenda, desde, duracao_atual = self._visemes
        encaixe = round((inicio - desde) / duracao)
        if abs(duracao - duracao_atual) > 1e-6 or not 0 <= encaixe <= len(agenda) + 1:
            return False
        agenda = agenda[:encaixe] + niveis
        soaram = int((time.time() - desde) / duracao) - 2
        if soaram > 60:                         # numa resposta longa, a lista cresceria até o fim da fala
            agenda, desde = agenda[soaram:], desde + soaram * duracao
            self._vis_i = None if self._vis_i is None else max(0, self._vis_i - soaram)
        self._visemes = agenda, desde, duracao
        return True

    def _pico_da_agenda(self) -> float:
        """O maior nível que soou desde o último tique. A agenda que chegou ao fim é apagada."""
        if self._visemes is None:
            return 0.0
        agenda, desde, duracao = self._visemes
        # A folga cobre o arredondamento da conta: 0,02 s depois já é o segundo quadro de 0,02 s.
        soando = math.floor((time.time() - desde) / duracao + 0.001)
        if soando >= len(agenda):
            self._visemes = self._vis_i = None
            return 0.0
        if soando < 0:
            return 0.0
        proximo = soando if self._vis_i is None else self._vis_i
        self._vis_i = max(proximo, soando + 1)
        return max(agenda[proximo:soando + 1], default=0.0)

    def passo(self) -> float:
        """Um tique da janela, cerca de 30 por segundo: o nível a mostrar, com a queda já aplicada."""
        with self._trava:
            pico = self._pico_da_agenda()
        self._live_amp = max(self._live_amp, pico) * 0.74
        self._amp_disp += (self._live_amp - self._amp_disp) * 0.70
        return self._amp_disp


class _Registro:
    """As linhas da conversa: guarda as últimas e manda cada uma para a página."""

    def __init__(self, janela: "MainWindow", nome: str) -> None:
        self._janela = janela
        self._linhas: deque = deque(maxlen=240)
        self.nome_jarvis_lc = nome.lower()
        self.nome_sexta_lc = "sexta-feira"  # a fala dela também é a do assistente

    def _etiqueta(self, texto: str) -> str:
        baixo = texto.lower()
        if baixo.startswith("you:") or baixo.startswith("você:"):
            return "voce"
        if (baixo.startswith(f"{self.nome_jarvis_lc}:") or baixo.startswith("jarvis:")
                or baixo.startswith(f"{self.nome_sexta_lc}:") or baixo.startswith("sexta-feira:")):
            return "jarvis"
        if baixo.startswith("file:") or baixo.startswith("quiz:"):
            return "arquivo"
        if "err" in baixo[:6]:
            return "erro"
        return "sistema"

    def append_log(self, texto: str) -> None:
        texto = str(texto or "")
        etiqueta = self._etiqueta(texto)
        corpo = texto.split(":", 1)[1].strip() if ":" in texto[:12] else texto
        linha = {"hora": time.strftime("%H:%M"), "tag": etiqueta, "texto": corpo[:2000]}
        self._linhas.append(linha)
        self._janela.mandar_seguro({"tipo": "log", "linha": linha})

    def historico(self) -> list[dict]:
        return list(self._linhas)


class _ArquivoAtual:
    """O último arquivo entregue, para quando a pessoa pede algo "com este arquivo"."""

    def __init__(self) -> None:
        self._atual: str | None = None

    def current_file(self) -> str | None:
        return self._atual

    def guardar(self, caminho: str) -> None:
        self._atual = caminho


class _SoltarArquivo(QObject):
    """Arquivo arrastado para a janela. O Chromium não dá o caminho; o Qt dá."""

    def __init__(self, janela: "MainWindow") -> None:
        super().__init__(janela)
        self._janela = janela

    def eventFilter(self, obj, ev):
        tipo = ev.type()
        if tipo in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            if ev.mimeData().hasUrls():
                ev.acceptProposedAction()
                if tipo == QEvent.Type.DragEnter:
                    self._janela.mandar({"tipo": "arrastando", "ativo": True})
                return True
        elif tipo == QEvent.Type.DragLeave:
            self._janela.mandar({"tipo": "arrastando", "ativo": False})
            return False
        elif tipo == QEvent.Type.Drop:
            self._janela.mandar({"tipo": "arrastando", "ativo": False})
            urls = ev.mimeData().urls() if ev.mimeData().hasUrls() else []
            if urls:
                caminho = urls[0].toLocalFile()
                if caminho and Path(caminho).is_dir():
                    pastas = [url.toLocalFile() for url in urls[:6] if Path(url.toLocalFile()).is_dir()]
                    if self._janela._pastas_soltas(pastas):
                        ev.acceptProposedAction()
                        return True
                if caminho and Path(caminho).is_file():
                    ev.acceptProposedAction()
                    self._janela._on_file_selected(caminho)
                    return True
        return False


class Aplicativo(QApplication):
    """Avisa quando o sistema pede para sair.

    Um filtro de eventos em Python no aplicativo inteiro derruba o PySide6 quando o mouse passa pela página: ele vê
    também os objetos internos do Chromium. Quem precisa de um evento filtra só o widget que o recebe."""

    ao_pedir_saida = None

    def event(self, ev) -> bool:
        if ev.type() == QEvent.Type.Quit and self.ao_pedir_saida is not None:
            self.ao_pedir_saida()
        return super().event(ev)


class _TeclaNaJanela(QObject):
    """Segurar para falar com a janela em foco, onde a voz não consegue vigiar o teclado inteiro.

    O atalho do Qt só avisa apertar e repetir. Quem percebe a soltura é o filtro de eventos, pela
    tecla de verdade ou pela perda do foco; o relógio é a reserva, para a soltura que não chegar.
    """

    PRIMEIRO_APERTO, REPETINDO = 1500, 600      # ms; a primeira repetição do teclado costuma levar 500
    _DO_MODIFICADOR = {Qt.KeyboardModifier.ControlModifier: Qt.Key.Key_Control,
                       Qt.KeyboardModifier.MetaModifier: Qt.Key.Key_Meta,
                       Qt.KeyboardModifier.AltModifier: Qt.Key.Key_Alt,
                       Qt.KeyboardModifier.ShiftModifier: Qt.Key.Key_Shift}

    def __init__(self, janela: "MainWindow", ao_segurar) -> None:
        super().__init__(janela)
        self._janela = janela
        self._ao_segurar = ao_segurar
        self._segurando = False
        self._vigiados: list = []
        combinacao = QKeySequence(tecla.sequencia_qt())
        self._modificadores = combinacao[0].keyboardModifiers()
        self._teclas = {combinacao[0].key(), *(t for m, t in self._DO_MODIFICADOR.items() if m & self._modificadores)}
        self._atalho = QShortcut(combinacao, janela)
        self._atalho.activated.connect(self._apertou)
        self._relogio = QTimer(self)
        self._relogio.setSingleShot(True)
        self._relogio.timeout.connect(self._sem_noticia)

    def _apertou(self) -> None:
        if self._segurando:
            self._relogio.start(self.REPETINDO)
            return
        self._segurando = True
        # Só enquanto segura: a soltura chega a quem tem o foco; a perda do foco, à janela.
        app = QApplication.instance()
        self._vigiar(None, self._janela)
        self._vigiar(None, QApplication.focusWidget())
        app.focusChanged.connect(self._vigiar)
        app.applicationStateChanged.connect(self._soltou)
        self._relogio.start(self.PRIMEIRO_APERTO)
        self._ao_segurar(True)

    def _vigiar(self, _antes, widget) -> None:
        if widget is not None and widget not in self._vigiados:
            widget.installEventFilter(self)
            self._vigiados.append(widget)

    def eventFilter(self, obj, ev) -> bool:
        tipo = ev.type()
        if tipo == QEvent.Type.KeyRelease:
            if not ev.isAutoRepeat() and ev.key() in self._teclas:
                self._soltou()
        elif tipo == QEvent.Type.WindowDeactivate:
            self._soltou()
        return False

    def _sem_noticia(self) -> None:
        # Com a repetição do teclado desligada não chega aviso nenhum: o sistema diz se ainda está apertada.
        if self._modificadores & QGuiApplication.queryKeyboardModifiers() == self._modificadores:
            self._relogio.start(self.REPETINDO)
        else:
            self._soltou()

    def _soltou(self, *_) -> None:
        if self._segurando:
            self._segurando = False
            self._relogio.stop()
            app = QApplication.instance()
            app.focusChanged.disconnect(self._vigiar)
            app.applicationStateChanged.disconnect(self._soltou)
            for widget in self._vigiados:
                if isValid(widget):
                    widget.removeEventFilter(self)
            self._vigiados.clear()
            self._ao_segurar(False)

    def desmontar(self) -> None:
        self._soltou()
        self._atalho.setEnabled(False)          # deleteLater só age na próxima volta do laço
        for peca in (self._atalho, self):
            peca.deleteLater()
        self._ao_segurar(False)


class _Quiz:
    """Uma rodada de perguntas: a vez, a nota de cada resposta e o recado que volta para a conversa."""

    _SITUACAO = {True: "certa", False: "errada", None: "SEM NOTA"}

    def __init__(self, topico: str, perguntas: list[dict], corretor) -> None:
        self.topico = topico
        self.perguntas = perguntas
        self.corretor = corretor
        self.vez = 0
        self.veredito: dict | None = None       # o da pergunta na tela; None enquanto não há resposta
        self.respostas: list[dict] = []

    def para_tela(self) -> dict:
        pergunta = self.perguntas[self.vez]
        return {"topico": self.topico, "i": self.vez, "total": len(self.perguntas),
                "pergunta": str(pergunta.get("question") or ""),
                "opcoes": [str(o) for o in pergunta.get("options") or []],
                "respondida": self.veredito is not None, "veredito": self.veredito}

    def responder(self, dada: str) -> dict | None:
        """A primeira resposta vale; as outras da mesma pergunta são ignoradas."""
        if self.veredito is not None:
            return None
        pergunta, certa = self.perguntas[self.vez], None
        if callable(self.corretor):
            with suppress(Exception):           # sem nota agora, o modelo corrige depois
                certa = self.corretor(pergunta, dada)
        certa = None if certa is None else bool(certa)
        esperada = str(pergunta.get("answer") or "")
        self.respostas.append({"pergunta": pergunta.get("question") or "", "dada": dada.strip(),
                               "esperada": esperada, "certa": certa})
        self.veredito = {"correto": certa, "esperado": esperada, "nota": str(pergunta.get("note") or ""),
                         "ultima": self.vez + 1 == len(self.perguntas)}
        return self.veredito

    def avancar(self) -> bool:
        """Passa para a próxima; falso se aquela era a última."""
        if self.vez + 1 == len(self.perguntas):
            return False
        self.vez += 1
        self.veredito = None
        return True

    def placar(self) -> str:
        return f"{sum(r['certa'] is True for r in self.respostas)} de {len(self.respostas)}"

    def recado(self) -> str:
        sem_nota = sum(r["certa"] is None for r in self.respostas)
        linhas = [f"[QUIZ_DONE] assunto: {self.topico or 'geral'} | acertos: {self.placar()}"
                  + (f" | sem nota: {sem_nota}" if sem_nota else "")]
        linhas += [f"{n}) {r['pergunta']} | respondeu: {r['dada'] or 'nada'} | esperado: {r['esperada']} | "
                   f"{self._SITUACAO[r['certa']]}" for n, r in enumerate(self.respostas, 1)]
        linhas.append(
            "O quiz terminou. Dê você a nota das que estão SEM NOTA: vale a resposta que quer dizer o mesmo que a "
            "esperada, mesmo com outras palavras. Depois conte em poucas frases quantas a pessoa acertou, o que errou e "
            "por quê. Não guarde o placar na memória; um assunto que ela está estudando ou um erro que se repete, sim.")
        return "\n".join(linhas)


class _SemAPaga:
    """O lugar de jarvis/interface/hud_pago.py na versão grátis: a janela pergunta, e a resposta é nada."""

    def _ligar_a_paga(self) -> None: ...

    def _enviar_a_paga(self) -> None: ...

    def _enviar_persona(self) -> None: ...

    def _aplicar_sexta(self) -> None: ...

    def _quem_comanda(self) -> tuple[str, dict]:
        return "jarvis", {}

    def _pastas_soltas(self, _pastas: list[str]) -> bool:
        return False


_paga = parte("interface.hud_pago")


class MainWindow(_paga.JanelaPaga if _paga else _SemAPaga, JanelaVidro):
    _log_sig = Signal(str)
    _estado_sig = Signal(str)
    _tecla_sig = Signal(bool)
    _news_sig = Signal(object)
    _news_control_sig = Signal(str)
    _profile_sig = Signal()
    _content_sig = Signal(str, str)
    _reconfig_sig = Signal()
    _chaves_sig = Signal()
    _camera_sig = Signal(bytes)
    _cam_stream_sig = Signal(bool)
    _cam_frame_sig = Signal(bytes)
    _video_open_sig = Signal(str, str, bool, str)
    _wake_btns_sig = Signal()
    _video_fechar_sig = Signal()
    _video_mudo_sig = Signal(bool)
    _video_pause_sig = Signal(bool)
    _video_seek_sig = Signal(int, bool)
    _clipboard_sig = Signal(str)
    _confirm_sig = Signal(str, str)
    _confirm_hide_sig = Signal()
    _wake_dl_sig = Signal(bool, str)
    _mostrar_sig = Signal()
    _dar_lugar_sig = Signal()
    _mic_sig = Signal(bool)
    _wake_hit_sig = Signal()
    _palma_hit_sig = Signal()
    _trilha_sig = Signal(str)
    _musica_sig = Signal(str, str, float)
    _briefing_sig = Signal(object)
    _sexta_sig = Signal()
    _quiz_sig = Signal(str, object, object)
    _quiz_hide_sig = Signal()
    _review_sig = Signal(str, str, object, object)
    _mandar_sig = Signal(object)
    _maos_cursor_sig = Signal(object)
    _noticia_sig = Signal(int, object)
    _resposta_sig = Signal(object, object)

    def __init__(self, face_path: str = ""):
        self._assistant_name: str = preferencias.nome_assistente()
        super().__init__(f"{self._assistant_name.upper()} — {APP_VERSION}", "hud.html", self._receber,
                         minimo=(_MIN_W, _MIN_H))
        lugar = QRect(0, 0, _DEFAULT_W, _DEFAULT_H)
        tela = QApplication.primaryScreen()
        if tela is not None:
            area = tela.availableGeometry()
            lugar.moveCenter(area.center())
            lugar = lugar.intersected(area)     # numa tela menor, a barra de título ficaria de fora
        self.setGeometry(lugar)

        for gancho in _GANCHOS:
            setattr(self, gancho, None)

        self._ready = tem_chave_de_voz()             # a voz espera por ele antes de conectar
        self._convidou = False                       # o painel de ajustes já se abriu sozinho nesta sessão
        self._muted = False
        self.hud = _EstadoHud()
        self.checkup = CheckupJanela(self)
        self._log = _Registro(self, self._assistant_name)
        self._drop_zone = _ArquivoAtual()
        self._confirmacao: dict | None = None
        self._quiz: _Quiz | None = None
        self._secoes_plugins: list[dict] = []
        self._remoto: dict | None = None
        self._news_lista: list[dict] = []
        self._news_indice = 0
        self._news_geracao = 0
        self._news_pendente = False
        self._news_estado: dict = {"indice": 0, "total": 0, "aberta": False}
        self._news_atual: dict = {}
        self._ultimo_nivel = -1.0
        self._ultimo_quadro = 0.0
        self._folha_pendente: dict | None = None
        self._ilha = None             # jarvis/interface/ilha.py, posta por instalar() (só no Mac, se ligada)
        self._camera_ligada = False
        self._cedeu = False           # recolhida por _dar_lugar: a conversa segue pela ilha
        self._mostrada_em = 0.0       # reaberta depois de um pedido de recolher: o pedido caduca
        self._baixando_wake = False
        self._tecla_falar: _TeclaNaJanela | None = None

        self._montar_video()
        self._ligar_sinais()
        from jarvis import forma as _forma
        _forma.ao_mudar(lambda e: self.mandar_seguro({"tipo": "forma", **e}))
        self._ligar_a_paga()

        self._audio_tmr = QTimer(self)
        self._audio_tmr.setTimerType(Qt.TimerType.PreciseTimer)
        self._audio_tmr.timeout.connect(self._tick_audio)
        self._audio_tmr.start(33)

        QApplication.clipboard().dataChanged.connect(self._copiaram_algo)
        self._soltar = _SoltarArquivo(self)
        self._aceitam_arquivo: list = []        # guardados: o Python largaria o widget do Chromium, e com ele a marca
        self.vista.loadFinished.connect(self._instalar_soltar)
        threading.Thread(target=self._aquecer_palavra, daemon=True, name="palavra-estado").start()
        self.carregar()

    # ================================================================== ponte
    def _ligar_sinais(self) -> None:
        for sinal, atender in (
            (self._log_sig, self._log.append_log), (self._estado_sig, self._apply_state),
            (self._mandar_sig, self.mandar), (self._resposta_sig, lambda responder, msg: responder(msg)),
            (self._mic_sig, self._set_muted), (self._tecla_sig, self._apply_ptt_shortcut),
            (self._wake_btns_sig, self._enviar_controles), (self._wake_dl_sig, self._on_wake_install_done),
            (self._wake_hit_sig, self._wake_da_voz), (self._palma_hit_sig, self._palma_da_voz),
            (self._mostrar_sig, self._abrir_pela_voz), (self._dar_lugar_sig, self._dar_lugar),
            (self._reconfig_sig, self._pedir_outra_chave), (self._chaves_sig, self._chaves_mudaram),
            (self._clipboard_sig, self._show_clipboard_panel),
            (self._confirm_sig, self._show_confirm_banner), (self._confirm_hide_sig, self._hide_confirm_banner),
            (self._content_sig, self._show_content), (self._review_sig, self._show_review),
            (self._quiz_sig, self._show_quiz), (self._quiz_hide_sig, self._hide_quiz),
            (self._briefing_sig, self._mostrar_briefing), (self._sexta_sig, self._aplicar_sexta),
            (self._news_sig, self._receive_news), (self._news_control_sig, self._control_news),
            (self._noticia_sig, self._noticia_pronta), (self._profile_sig, self._show_profile),
            (self._camera_sig, self._show_camera_frame), (self._cam_stream_sig, self._on_cam_stream),
            (self._cam_frame_sig, self._on_cam_frame),
            (self._video_open_sig, self._on_video_open), (self._video_fechar_sig, self._on_video_close),
            (self._video_mudo_sig, self._on_video_mute), (self._video_pause_sig, self._set_video_paused),
            (self._video_seek_sig, self._seek_video),
            (self._trilha_sig, self._trilha), (self._musica_sig, self._musica),
        ):
            sinal.connect(atender)

    def mandar_seguro(self, mensagem: dict) -> None:
        """mandar() de qualquer thread."""
        if threading.current_thread() is threading.main_thread():
            self.mandar(mensagem)
        else:
            self._mandar_sig.emit(mensagem)

    def _receber(self, mensagem: dict) -> None:
        tipo = mensagem.get("tipo")
        if tipo == "pronto":
            self._enviar_tudo()
        elif tipo == "chamar":
            self.atender(mensagem, responder=self.mandar)

    def atender(self, mensagem: dict, responder) -> None:
        """Uma chamada da página: executa a ação e devolve {tipo: resultado, op, ok, dados}."""
        op = mensagem.get("op")
        nome = str(mensagem.get("ferramenta") or "")
        args = mensagem.get("args") or {}
        acao = getattr(self, f"_acao_{nome}", None)
        if acao is None:
            responder({"tipo": "resultado", "op": op, "ok": False, "erro": f"ação desconhecida: {nome}"})
            return

        def devolver(dados=None, ok: bool = True, erro: str = "") -> None:
            msg = {"tipo": "resultado", "op": op, "ok": ok, "dados": dados, "erro": erro}
            if threading.current_thread() is threading.main_thread():
                responder(msg)
            else:
                self._resposta_sig.emit(responder, msg)

        try:
            resultado = acao(dict(args), devolver) if getattr(acao, "assincrona", False) else acao(dict(args))
        except Exception as exc:
            devolver(None, False, str(exc))
            return
        if not getattr(acao, "assincrona", False):
            devolver(resultado)

    def config_web(self) -> dict:
        try:
            from jarvis.texto import nome as idioma
            lingua = idioma()
        except Exception:
            lingua = "Portuguese"
        persona, dela = self._quem_comanda()
        nome = dela.get("nome") or self._assistant_name
        # A cor dela vai como está: a identidade da Sexta não passa pela correção de matiz do Jarvis.
        acento = dela["cor"] if persona == "sexta" else _acento(preferencias.obter("ui_color"))
        return {"nome": nome, "usuario": preferencias.nome_usuario(), "acento": acento,
                "acento_padrao": tema.ACENTO, "voz": preferencias.voz(), "vozes": list(preferencias.VOZES),
                "versao": VERSAO, "idioma": lingua, "persona": persona, "completo": completo()}

    def _enviar_tudo(self) -> None:
        """A página (re)abriu: manda tudo o que ela precisa para desenhar o estado atual."""
        self._titulo_da_persona()
        self.mandar({"tipo": "config", "dados": self.config_web()})
        self._enviar_persona()
        self._mandar_estado()
        self.mandar({"tipo": "eventos", "itens": [{"hora": h, "texto": t} for h, t in self.hud._eventos_hud]})
        self.mandar({"tipo": "historico", "linhas": self._log.historico()})
        camada = getattr(self, "_camada_lkm2", None)
        if camada is not None:
            camada.enviar_telas()
            if camada._pacote_web:
                self.mandar({"tipo": "pacote", "dados": camada._pacote_web})
        self._enviar_controles()
        self._enviar_video()
        from jarvis import forma as _forma
        self.mandar({"tipo": "forma", **_forma.atual()})
        self._enviar_a_paga()
        if self._folha_pendente:
            self.mandar(self._folha_pendente)
            self._folha_pendente = None
        if not self._ready:
            self._convidar_a_por_chave()
        if self._confirmacao:
            self.mandar({"tipo": "alerta", **self._confirmacao})
        if self._quiz:
            self._desenhar_quiz()

    def abrir_folha(self, nome: str, dados: dict | None = None) -> None:
        mensagem = {"tipo": "folha", "nome": nome, "dados": dados or {}}
        if self._pronta:
            self.mandar(mensagem)
        else:
            self._folha_pendente = mensagem

    def _instalar_soltar(self, _ok: bool) -> None:
        # A moldura também: a página não cobre a janela inteira, e o Chromium troca o alvo dele a cada recarga.
        for widget in (self, self.vista, self.vista.focusProxy()):
            if widget is not None and widget not in self._aceitam_arquivo:
                widget.setAcceptDrops(True)
                widget.installEventFilter(self._soltar)
                self._aceitam_arquivo.append(widget)

    # ================================================================== áudio do núcleo
    def _tick_audio(self) -> None:
        nivel = self.hud.passo()
        if not self._pronta or not self._janela_visivel():
            return
        if abs(nivel - self._ultimo_nivel) < 0.004 and nivel < 0.004:
            return
        self._ultimo_nivel = nivel
        self.ponte.enviar.emit('{"tipo":"audio","n":%.3f}' % nivel)

    # ================================================================== estado
    def _mandar_estado(self) -> None:
        self.mandar({"tipo": "estado", "estado": self.hud.state, "mudo": self._muted,
                     "visual": estado_visual(self.hud.state, self._muted)})

    def _apply_state(self, state: str) -> None:
        if self._muted and state == "LISTENING":
            state = "MUTED"
        rotulo = _ROTULOS_ESTADO.get(state)
        if rotulo and (not self.hud._eventos_hud or self.hud._eventos_hud[-1][1] != rotulo):
            hora = time.strftime("%H:%M")
            self.hud._eventos_hud.append((hora, rotulo))
            self.mandar({"tipo": "evento", "hora": hora, "texto": rotulo})
        anterior = self.hud.state
        self.hud.state = state
        self.hud.speaking = state == "SPEAKING"
        self._mandar_estado()
        ilha = self._ilha
        if ilha is not None:
            ilha.estado(state)
            if state == "SLEEPING" and self._cedeu:
                self._terminar_de_recolher()
            # Calado até o fim do prazo da voz: a janela vira a ilha.
            if state == "SLEEPING" and anterior in ("LISTENING", "SPEAKING", "THINKING", "PROCESSING"):
                pedido = time.monotonic()
                QTimer.singleShot(1500, lambda: self._recolher_para_ilha(pedido))
        if getattr(self, "_trilha_modo", "") == "musica" and state not in ("SHUTDOWN", "OFF"):
            pass
        elif state in ("THINKING", "PROCESSING"):
            if self._janela_visivel():
                self._trilha("pensar")
            else:
                self._parar_trilha()
        elif state in ("SLEEPING", "OFFLINE", "DISCONNECTED", "SHUTDOWN", "OFF"):
            self._parar_trilha()
        elif state == "LISTENING" and getattr(self, "_trilha_modo", "") == "pensar":
            self._trilha("parar")

    def _toggle_mute(self) -> None:
        # Um aperto deliberado decide: o que o vídeo fez ou ia fazer fica para trás.
        self._video_auto_muted = False
        self._video_mic_manual = True
        self._set_muted(not self._muted)
        if not self._muted:
            _chamar(self.on_mic_aberto, self._log)

    def _set_muted(self, mudo: bool, nota: str = "") -> None:
        if bool(mudo) == self._muted:
            return
        self._muted = self.hud.muted = bool(mudo)
        self._apply_state("MUTED" if mudo else "LISTENING")
        self._log.append_log(f"SYS: {'Mudo.' if mudo else 'Microfone aberto.'} {nota}".rstrip())
        _chamar(self.on_mute, self._log, self._muted)

    def _do_interrupt(self) -> None:
        _chamar(self.on_interrupt, self._log)

    def _enviar_comando(self, texto: str, registrar: bool = True) -> None:
        texto = (texto or "").strip()
        if not texto:
            return
        if registrar:
            self._log.append_log(f"You: {texto}")
        from jarvis.checkup import pedido_direto
        if pedido_direto(texto):
            self.checkup.iniciar()
            return
        if not self._ready:
            self._log.append_log(_SEM_CHAVE)
            return
        _entregar(self.on_text_command, texto)

    # ================================================================== ações da página
    def _acao_comando(self, a: dict):
        self._enviar_comando(str(a.get("texto") or ""))
        return True

    def _acao_encerrar(self, _a: dict):
        """Botão Encerrar da barra: fecha o Jarvis por completo, sem bandeja nem ilha."""
        from jarvis.aplicativo import sair
        sair()
        return True

    def _acao_checkup_sistema(self, _a: dict):
        self.checkup.iniciar()
        return True

    def _acao_mudo(self, _a: dict):
        self._toggle_mute()
        return {"mudo": self._muted}

    def _acao_interromper(self, _a: dict):
        self._do_interrupt()
        return True

    def _acao_forma(self, a: dict):
        """Botão SAIR da forma humanoide (e qualquer troca de forma vinda da página)."""
        from jarvis import forma as _forma
        return _forma.mudar(a.get("forma"), a.get("cenario"))

    def _acao_forma_camera(self, a: dict):
        """Botão CÂMERA da forma humanoide: liga a câmera só para a mão (a voz não recebe os quadros)."""
        from jarvis import forma as _forma
        return _forma.camera(bool(a.get("ligar")))

    def _acao_forma_pinca(self, a: dict):
        """Pinça na câmera = vez do usuário falar: interrompe a fala, abre o microfone e acorda.

        Com 'segurar para falar' ligado, a pinça segura o microfone aberto até soltar.
        """
        segurando = bool(a.get("segurando"))
        ptt = preferencias.segurar_para_falar()
        if segurando:
            if self.hud.speaking:
                self._do_interrupt()
            if self._muted:
                self._set_muted(False, "Pinça na câmera.")
            self._segurar_microfone(True)
        elif ptt:
            self._segurar_microfone(False)
        return {"ptt": ptt}

    def _acao_abrir_ajustes(self, a: dict):
        pagina = str(a.get("pagina") or "")
        self._abrir_painel_web(pagina)
        return True

    def _acao_estacoes(self, _a: dict):
        camada = getattr(self, "_camada_lkm2", None)
        if camada is not None:
            camada.pedir_estacoes()
        return True

    def _acao_layout(self, _a: dict):
        from jarvis.interface import camada
        return {"telas": camada.telas(), "titulos": camada.TITULOS, "ids": list(camada.IDS)}

    def _acao_layout_salvar(self, a: dict):
        from jarvis.interface import camada
        novas = camada.gravar(a.get("telas") or {})
        cam = getattr(self, "_camada_lkm2", None)
        if cam is not None:
            cam.enviar_telas()
        return {"telas": novas}

    def _acao_layout_padrao(self, _a: dict):
        from jarvis.interface import camada
        return self._acao_layout_salvar({"telas": camada.PADRAO})

    def _acao_atualizar_widgets(self, _a: dict):
        cam = getattr(self, "_camada_lkm2", None)
        if cam is not None:
            cam.atualizar()
        return True

    def _acao_arquivo(self, _a: dict):
        caminho, _f = QFileDialog.getOpenFileName(self, "Escolha um arquivo para o Jarvis", str(Path.home()))
        if caminho:
            self._on_file_selected(caminho)
        return bool(caminho)

    def _acao_abrir_url(self, a: dict):
        url = str(a.get("url") or "")
        if url.startswith(("http://", "https://")):
            QDesktopServices.openUrl(QUrl(url))
            return True
        return False

    def _acao_area_acao(self, a: dict):
        self._enviar_comando(str(a.get("texto") or ""), registrar=False)
        return True

    def _acao_temporario_fechar(self, _a: dict):
        return True

    def _acao_atalho_desktop(self, _a: dict):
        from jarvis.interface.sistema import criar_atalho
        try:
            destino = criar_atalho()
            self._log.append_log("SYS: Atalho criado na área de trabalho.")
            return {"ok": True, "destino": destino}
        except Exception as exc:
            self._log.append_log(f"ERR: O atalho não foi criado — {exc}")
            raise

    # ---------------------------------------------------------------- controles
    def _wake_state(self) -> dict:
        """O que os controles mostram da palavra de ativação. A voz sabe melhor; sem ela, vale o que está no disco."""
        if self.wake_get_state is not None:
            with suppress(Exception):
                estado = self.wake_get_state()
                return {campo: bool(estado.get(campo)) for campo in ("ready", "enabled", "awake")}
        try:
            return {"ready": bool(palavra.pronto()), "enabled": preferencias.palavra_ligada(), "awake": True}
        except Exception:
            return {"ready": False, "enabled": False, "awake": True}

    def _aquecer_palavra(self) -> None:
        """A primeira consulta pode levar 2 s carregando bibliotecas; feita aqui, a página não espera por ela."""
        self._wake_state()
        with suppress(RuntimeError):            # a janela pode ter fechado no meio
            self._wake_btns_sig.emit()

    def controles(self) -> dict:
        from jarvis.interface.sistema import autostart_ligado
        return {"wake": self._wake_state(), "baixando_wake": self._baixando_wake,
                "ptt": {"ligado": preferencias.segurar_para_falar(), "tecla": tecla.rotulo()},
                "briefing": preferencias.briefing_ligado(), "autostart": autostart_ligado(),
                "tela_cheia": self.isFullScreen(), "mudo": self._muted}

    def _enviar_controles(self) -> None:
        self.mandar({"tipo": "controles", "dados": self.controles()})

    def _acao_controles(self, _a: dict):
        return self.controles()

    def _acao_controle(self, a: dict):
        nome = str(a.get("nome") or "")
        if nome == "tela_cheia":
            self.alternar_tela_cheia()
        elif nome == "briefing":
            preferencias.definir_briefing(not preferencias.briefing_ligado())
        elif nome == "autostart":
            from jarvis.interface.sistema import alternar_autostart
            try:
                ligado = alternar_autostart(self._assistant_name)
                self._log.append_log(f"SYS: Iniciar com o sistema {'ligado' if ligado else 'desligado'}.")
            except Exception as exc:
                self._log.append_log(f"ERR: Iniciar com o sistema falhou — {exc}")
                raise
        elif nome == "wake":
            self._toggle_wake_word()
        elif nome == "wake_manual":
            _chamar(self.on_wake_manual, self._log)
        elif nome == "ptt":
            self._toggle_ptt()
        elif nome == "mudo":
            self._toggle_mute()
        return self.controles()

    def _toggle_wake_word(self) -> None:
        if self._baixando_wake:
            return
        estado = self._wake_state()
        if estado["ready"]:
            _chamar(self.on_wake_toggle, self._log, not estado["enabled"])
            return
        self._baixando_wake = True

        def instalar() -> None:
            try:
                deu_certo, motivo = palavra.instalar(log=lambda m: self._log_sig.emit(f"SYS: {m}"))
            except Exception as exc:
                deu_certo, motivo = False, str(exc)
            if deu_certo:
                _chamar(self.on_wake_toggle, self._log, True)
            self._wake_dl_sig.emit(deu_certo, motivo)
        threading.Thread(target=instalar, daemon=True, name="palavra-instalar").start()

    def _on_wake_install_done(self, ok: bool, msg: str) -> None:
        self._baixando_wake = False
        if not ok:                              # o sucesso a própria instalação já contou
            self._log.append_log(f"ERR: A palavra de ativação não foi instalada: {msg}")
        self._enviar_controles()

    def _toggle_ptt(self) -> None:
        quer = not preferencias.segurar_para_falar()
        preferencias.definir_segurar_para_falar(quer)
        alcance = ""
        if self.on_push_to_talk is not None:
            try:
                alcance = self.on_push_to_talk(quer)
            except Exception as exc:
                self._log.append_log(f"ERR: Segurar para falar falhou — {exc}")
                preferencias.definir_segurar_para_falar(False)
        self._apply_ptt_shortcut(alcance == "window")

    def _apply_ptt_shortcut(self, precisa: bool) -> None:
        """Onde a voz não vigia a tecla com outro programa na frente (Mac e Linux), quem percebe é a janela."""
        if precisa and self._tecla_falar is None:
            self._tecla_falar = _TeclaNaJanela(self, self._segurar_microfone)
        elif not precisa and self._tecla_falar is not None:
            self._tecla_falar.desmontar()
            self._tecla_falar = None

    def _segurar_microfone(self, segurando: bool) -> None:
        _chamar(self.ptt_hold, self._log, bool(segurando))

    # ---------------------------------------------------------------- painel web (ajustes)
    def _abrir_painel_web(self, pagina: str = "") -> None:
        try:
            from jarvis.interface.ajustes_janela import abrir as abrir_ajustes
            abrir_ajustes(pagina, self.windowIcon())
            return
        except Exception as exc:
            print(f"[Interface] ajustes em janela própria indisponível: {exc}")
        import webbrowser
        try:
            from jarvis.painel.servidor import url
            endereco = url()
        except Exception:
            endereco = "http://127.0.0.1:8765/"
        if pagina:
            endereco = endereco.rstrip("/") + f"/#{pagina}"
        if not webbrowser.open(endereco):
            self._log.append_log(f"SYS: Abra {endereco} no navegador.")

    # ---------------------------------------------------------------- chaves
    def _convidar_a_por_chave(self) -> None:
        """Sem chave o Jarvis abre do mesmo jeito. O painel aparece sozinho até a pessoa salvar os ajustes uma vez."""
        self._apply_state("OFFLINE")
        if self._convidou:                      # a página pode recarregar no meio da sessão
            return
        self._convidou = True
        self._log.append_log(_SEM_CHAVE)
        from jarvis.ajustes import carregar
        if not carregar().get("onboarding_ok"):
            self._abrir_painel_web("config")

    def _pedir_outra_chave(self) -> None:
        """A voz não conectou por causa da chave."""
        self._apply_state("OFFLINE")
        self._abrir_painel_web("config")

    def _chaves_mudaram(self) -> None:
        """O painel salvou os ajustes. Se a voz esperava uma chave, a nova vale já, sem reiniciar."""
        if self._ready:
            return
        if not tem_chave_de_voz():
            self._log.append_log(_SEM_CHAVE)
            return
        self._ready = True
        self._apply_state("LISTENING")
        self._log.append_log("SYS: Chave guardada. Conectando a voz.")

    def _acao_setup_salvar(self, a: dict):
        chave = str(a.get("chave") or "").strip()
        if not chave:
            raise ValueError("Cole a chave do Gemini para continuar.")
        if len(chave) <= 15:
            raise ValueError("Esta chave está incompleta. Copie a chave inteira do Google AI Studio e cole de novo.")
        so = str(a.get("so") or "").strip().lower()
        so = so if so in ("windows", "mac", "linux") else _este_sistema()
        # O painel guarda a dele à parte e ela ganha da daqui: sem ir para lá também, a chave nova seria ignorada.
        no_painel = {"chaves": {"google": chave}}
        if ia.e_chave_vertex(chave):
            no_painel = {"chaves": {"vertex": chave, "google": ""}, "gemini_api_key": ""}
        try:
            preferencias.gravar(gemini_api_key=chave, os_system=so)
            from jarvis.ajustes import salvar
            salvar(no_painel)
        except OSError as exc:
            raise RuntimeError("Não consegui guardar a chave: o disco recusou a gravação. Confira o espaço livre e a "
                               "permissão da pasta do Jarvis e tente de novo.") from exc
        em_uso = ia.chave_api(reler=True)
        self._ready = True
        self._dar_nome(preferencias.nome_assistente())
        self._apply_state("LISTENING")
        self._log.append_log(f"SYS: {self._assistant_name} no ar.")
        if em_uso != chave:
            self._log.append_log("SYS: A chave ficou guardada, mas o modelo de voz escolhido usa a do Vertex. "
                                 "Para usar a nova, troque o modelo de voz nos ajustes.")
        return True

    # ---------------------------------------------------------------- identidade
    def _dar_nome(self, nome: str) -> None:
        self._assistant_name = nome
        self._log.nome_jarvis_lc = nome.lower()
        self._titulo_da_persona()

    def _acao_identidade(self, _a: dict):
        return self.config_web()

    def _acao_identidade_salvar(self, a: dict):
        nome = str(a.get("nome") or "").strip() or "JARVIS"
        acento = str(a.get("acento") or "").strip().lower()
        voz = str(a.get("voz") or "").strip()
        mudou_voz = voz in preferencias.VOZES and voz != preferencias.voz()
        cor = {"ui_color": acento} if _COR.fullmatch(acento) else {}
        preferencias.gravar(assistant_name=nome, user_name=str(a.get("usuario") or "").strip(), **cor)
        if mudou_voz:
            preferencias.definir_voz(voz)
        self._dar_nome(nome)
        self._log.append_log(f"SYS: Identidade atualizada — {nome.upper()}")
        if mudou_voz:
            self._log.append_log(f"SYS: Voz definida — {voz}")
        config = self.config_web()
        self.mandar({"tipo": "config", "dados": config})
        for estacao in getattr(getattr(self, "_camada_lkm2", None), "_estacoes", []):
            estacao.mandar({"tipo": "config", "dados": config})
        if mudou_voz:
            _chamar(self.on_voice_change, self._log)
        return config

    # ---------------------------------------------------------------- plugins
    def _acao_plugins(self, _a: dict):
        lista = self.get_plugins() if self.get_plugins else []
        return [{"nome": p.get("name"), "valido": bool(p.get("valid")), "ligado": bool(p.get("enabled")),
                 "descricao": p.get("description") or "", "arquivo": p.get("file") or "", "erro": p.get("error") or ""}
                for p in lista or []]

    def _acao_plugin_alternar(self, a: dict):
        nome = str(a.get("nome") or "")
        ligado = not preferencias.extensao_ligada(nome)
        preferencias.ligar_extensao(nome, ligado)
        return {"nome": nome, "ligado": ligado}

    def _acao_ajustes_plugins(self, _a: dict):
        secoes = self.get_plugin_settings() if self.get_plugin_settings else []
        self._secoes_plugins = list(secoes or [])
        saida = []
        for sec in self._secoes_plugins:
            ns = str(sec.get("namespace") or "")
            acao = sec.get("action") if isinstance(sec.get("action"), dict) else {}
            campos = [
                {"chave": f["key"], "tipo": (f.get("type") or "text").lower(), "rotulo": f.get("label") or f["key"],
                 "opcoes": [str(o) for o in f.get("options", [])], "dica": f.get("placeholder") or ""}
                for f in (sec.get("fields") or []) if isinstance(f, dict) and f.get("key")
            ]
            valores = {}
            for f in campos:
                guardado = (sec.get("values") or {}).get(f["chave"])
                if guardado is None:
                    guardado = next((c.get("default") for c in sec.get("fields") or []
                                     if isinstance(c, dict) and c.get("key") == f["chave"]), None)
                valores[f["chave"]] = guardado
            saida.append({"ns": ns, "titulo": sec.get("title") or ns, "campos": campos, "valores": valores,
                          "acao": str(acao.get("label") or "") if callable(acao.get("run")) else ""})
        return saida

    def _acao_ajustes_plugins_salvar(self, a: dict):
        preferencias.gravar_ajustes_extensao(str(a.get("ns") or ""), dict(a.get("valores") or {}))
        return True

    def _acao_ajustes_plugins_testar(self, a: dict, devolver):
        ns = str(a.get("ns") or "")
        valores = dict(a.get("valores") or {})
        sec = next((s for s in self._secoes_plugins if s.get("namespace") == ns), None)
        rodar = ((sec or {}).get("action") or {}).get("run")
        if not callable(rodar):
            devolver({"ok": False, "mensagem": "Esta seção não tem teste."})
            return
        preferencias.gravar_ajustes_extensao(ns, valores)

        def trabalho():
            try:
                res = rodar(valores)
                ok, msg = (bool(res[0]), str(res[1])) if isinstance(res, tuple) and len(res) == 2 else (bool(res), str(res))
            except Exception as exc:
                ok, msg = False, str(exc)
            devolver({"ok": ok, "mensagem": msg})
        threading.Thread(target=trabalho, daemon=True).start()
    _acao_ajustes_plugins_testar.assincrona = True

    # ---------------------------------------------------------------- áudio
    def _acao_audio(self, _a: dict):
        return {"padrao": dispositivos.PADRAO_DO_SISTEMA,
                "entradas": dispositivos.listar("input"), "saidas": dispositivos.listar("output"),
                "entrada": preferencias.microfone(), "saida": preferencias.alto_falante()}

    def _acao_audio_aplicar(self, a: dict):
        entrada, saida = (str(a.get(lado) or "").strip() for lado in ("entrada", "saida"))
        mudou = (entrada, saida) != (preferencias.microfone(), preferencias.alto_falante())
        if mudou:
            preferencias.definir_microfone(entrada)
            preferencias.definir_alto_falante(saida)
            self._log.append_log("SYS: Dispositivos de áudio atualizados.")
            _chamar(self.on_audio_device_change, self._log)
        return {"mudou": mudou}

    # ---------------------------------------------------------------- memória
    def _acao_memoria(self, _a: dict):
        from jarvis.memoria.compat import all_entries_for_ui
        from jarvis.memoria.servico import instancia as memoria
        estado = memoria().estado()
        return {"contexto": estado["contexto"]["turnos"], "curto": estado["curto"]["ocupacao"],
                "longo": estado["longo"]["registros"],
                "registros": [{"chave": r["key"], "valor": r["value"], "categoria": r["category"],
                               "quando": r.get("updated") or ""} for r in all_entries_for_ui()]}

    def _acao_memoria_esquecer(self, a: dict):
        from jarvis.memoria.compat import forget
        forget(str(a.get("chave") or ""), str(a.get("categoria") or ""))
        return self._acao_memoria({})

    # ---------------------------------------------------------------- acesso remoto
    def _gerar_remoto(self) -> dict:
        if self.on_remote_clicked is None:
            raise RuntimeError("O acesso remoto não está rodando.")
        resultado = self.on_remote_clicked()
        if not resultado:
            raise RuntimeError("Não foi possível gerar a chave.")
        url, chave = resultado[0], resultado[1]
        auto = resultado[2] if len(resultado) >= 3 else ""
        manual = resultado[3] if len(resultado) >= 4 else url
        qr = ""
        try:
            from io import BytesIO

            import qrcode
            gerador = qrcode.QRCode(box_size=8, border=1, error_correction=qrcode.constants.ERROR_CORRECT_M)
            gerador.add_data(auto or url)
            gerador.make(fit=True)
            png = BytesIO()
            gerador.make_image(fill_color="#0b0f14", back_color="white").save(png, format="PNG")
            qr = midia.guardar(png.getvalue())
        except Exception:
            qr = ""
        self._remoto = {"url": url, "chave": chave, "manual": manual or url, "auto": auto, "qr": qr,
                        "expira": time.time() + 600, "conectado": False}
        self._log.append_log(f"SYS: Chave remota gerada — {manual or url}")
        return self._remoto

    def _acao_remoto(self, _a: dict):
        return self._gerar_remoto()

    def notify_phone_connected(self) -> None:
        if self._remoto:
            self._remoto["conectado"] = True
        self.mandar_seguro({"tipo": "remoto_conectado"})

    # ---------------------------------------------------------------- confirmação de ação irreversível
    def _show_confirm_banner(self, titulo: str, detalhe: str) -> None:
        self._confirmacao = {"titulo": titulo, "detalhe": detalhe}
        self.mandar({"tipo": "alerta", **self._confirmacao})
        self._abrir_pela_voz()                  # o pedido tem prazo e só vale respondido aqui

    def _hide_confirm_banner(self) -> None:
        if self._confirmacao is not None:
            self._confirmacao = None
            self.mandar({"tipo": "alerta_fechar"})

    def _acao_confirmar(self, a: dict):
        # O alerta sai primeiro: a resposta pode estar prestes a desligar a máquina.
        self._hide_confirm_banner()
        try:
            confirmacao.responder(a.get("sim") is True)
        except Exception as exc:
            self._log.append_log(f"ERR: A confirmação falhou — {exc}")
        return True

    # ---------------------------------------------------------------- área de transferência
    def _copiaram_algo(self) -> None:
        try:
            texto = QApplication.clipboard().text().strip()
            if len(texto) >= 10:
                self._clipboard_sig.emit(texto)
        except Exception:
            pass

    def _show_clipboard_panel(self, texto: str) -> None:
        if self.isActiveWindow():
            self.mandar({"tipo": "area_transferencia", "texto": texto[:800]})

    # ---------------------------------------------------------------- arquivo entregue
    def _on_file_selected(self, caminho: str) -> None:
        arquivo = Path(caminho)
        try:
            tamanho = _fmt_tamanho(arquivo.stat().st_size)
        except OSError:
            self._log.append_log(f"ERR: Não consegui ler {arquivo.name}.")
            return
        self._drop_zone.guardar(caminho)
        extensao = arquivo.suffix.lstrip(".").lower()
        self._log.append_log(f"FILE: {arquivo.name} ({tamanho}) carregado")
        self.mandar({"tipo": "arquivo", "nome": arquivo.name, "tamanho": tamanho, "extensao": extensao})
        _entregar(self.on_text_command,
                  f"[FILE_UPLOADED] caminho: {caminho} | nome: {arquivo.name} | tipo: {extensao or 'sem extensão'} | "
                  f"tamanho: {tamanho}. Este arquivo acabou de ser entregue na janela. Em uma frase, diga pelo nome que "
                  "você já está vendo o arquivo e pergunte o que é para fazer com ele.")

    # ---------------------------------------------------------------- conteúdo, revisão, briefing
    def _show_content(self, titulo: str, texto: str) -> None:
        from jarvis.texto import t as _t
        if titulo.upper().startswith("NEWS"):
            from jarvis.radar.materia import de_texto
            itens = de_texto(texto, titulo.split("—", 1)[-1].strip())
            if itens:
                self._receive_news(itens)
                return
        if titulo.strip().lower() in {"notícias", "noticias", "bom dia", _t("noticias").lower(), _t("bom_dia").lower()}:
            return
        if texto.strip() == _t("manchetes_lado"):
            return
        self.mandar({"tipo": "conteudo", "titulo": titulo[:60], "texto": texto.strip(), "hora": time.strftime("%H:%M")})
        camada = getattr(self, "_camada_lkm2", None)
        if camada is not None:
            numeros = [float(n.replace(",", ".")) for n in re.findall(r"-?\d+(?:[.,]\d+)?", texto or "")]
            camada.empurrar_temporario(titulo, texto, numeros[:12])

    def _show_review(self, titulo: str, resumo: str, achados, incertos) -> None:
        self.mandar({"tipo": "revisao", "titulo": (titulo or "Documento")[:80], "resumo": resumo or "",
                     "achados": [dict(f) for f in (achados or []) if isinstance(f, dict)],
                     "incertos": [str(u) for u in (incertos or [])], "hora": time.strftime("%H:%M")})

    def _titulo_da_persona(self) -> None:
        nome = self._quem_comanda()[1].get("nome") or self._assistant_name
        self.setWindowTitle(f"{nome.upper()} — {APP_VERSION}")

    def _mostrar_briefing(self, cena: dict) -> None:
        if self._quem_comanda()[0] != "jarvis":
            return
        self.mandar({"tipo": "briefing", "dados": {
            "hora": str(cena.get("hora") or ""), "prioridade": str(cena.get("prioridade") or ""),
            "detalhe": str(cena.get("detalhe") or ""), "linhas": [str(l) for l in (cena.get("linhas") or [])]}})
        QTimer.singleShot(1600, self._abrir_pela_voz)

    # ---------------------------------------------------------------- quiz
    def _show_quiz(self, topico: str, perguntas, corretor=None) -> None:
        validas = [p for p in perguntas or () if isinstance(p, dict)]
        if validas:
            self._quiz = _Quiz(topico or "", validas, corretor)
            self._desenhar_quiz()

    def _desenhar_quiz(self) -> None:
        self.mandar({"tipo": "quiz", "dados": self._quiz.para_tela()})

    def _hide_quiz(self) -> None:
        self._quiz = None
        self.mandar({"tipo": "quiz_fechar"})

    def _acao_quiz_responder(self, a: dict):
        return self._quiz.responder(str(a.get("resposta") or "")) if self._quiz else None

    def _acao_quiz_proxima(self, _a: dict):
        if not self._quiz:
            return None
        continua = self._quiz.avancar()
        if continua:
            self._desenhar_quiz()
        else:
            terminado = self._quiz
            self._hide_quiz()
            self._log.append_log(f"QUIZ: {terminado.topico or 'quiz'} — {terminado.placar()} certas")
            _entregar(self.on_text_command, terminado.recado())
        return {"fim": not continua}

    def _acao_quiz_fechar(self, _a: dict):
        self._quiz = None
        return True

    # ---------------------------------------------------------------- notícias e perfil
    def _receive_news(self, itens) -> None:
        from jarvis.radar.perfil import abrir_automaticamente
        self._news_lista = [dict(n) for n in itens if n.get("titulo")][:8]
        self._news_pendente = True
        if abrir_automaticamente():
            self._show_news(self._news_lista)
            return
        self._news_estado = {"indice": 0, "total": len(self._news_lista), "aberta": False}
        self.mandar({"tipo": "noticias_fechar"})
        camada = getattr(self, "_camada_lkm2", None)
        if camada and self._news_lista:
            principal = self._news_lista[0]
            camada.empurrar_temporario("Notícias", principal.get("titulo", ""),
                                       imagem=principal.get("imagem", ""), fonte=principal.get("fonte", ""))

    def _show_news(self, itens) -> None:
        self._news_lista = [dict(n) for n in itens if n.get("titulo")][:8]
        if not self._news_lista:
            return
        self._news_pendente = False
        self._news_indice = 0
        self._noticia_mostrar()

    def _item_web(self, item: dict) -> dict:
        from jarvis.radar import perfil
        from jarvis.radar.janela import data_legivel
        from jarvis.radar.materia import endereco
        fonte = " · ".join(filter(None, [str(item.get("fonte", "")), perfil.tema(item),
                                          data_legivel(str(item.get("quando", "")))]))
        return {"titulo": str(item.get("titulo", "")), "fonte": fonte,
                "resumo": str(item.get("resumo") or ""), "url": endereco(item.get("url", "")) or ""}

    def _voto_atual(self) -> int:
        from jarvis.radar import perfil
        if not self._news_lista:
            return 0
        alvo = self._news_lista[self._news_indice]
        return int(perfil.carregar()["feedback"].get(perfil.identidade(alvo), {}).get("voto", 0) or 0)

    def _noticia_mostrar(self) -> None:
        from jarvis.radar.idioma import traduzir
        from jarvis.radar.materia import enriquecer
        self._news_geracao += 1
        geracao = self._news_geracao
        item = self._news_lista[self._news_indice]
        self._news_atual = item
        self._news_estado = {"indice": self._news_indice, "total": len(self._news_lista), "aberta": True}
        self.mandar({"tipo": "noticias", "dados": {
            "indice": self._news_indice, "total": len(self._news_lista), "item": self._item_web(item),
            "voto": self._voto_atual(), "imagem": "", "carregando": True}})

        def buscar():
            try:
                dados = enriquecer(item)
            except Exception:
                dados = dict(item)
            traduzir([dados])
            self._noticia_sig.emit(geracao, dados)
        threading.Thread(target=buscar, daemon=True).start()

    def _noticia_pronta(self, geracao: int, dados: dict) -> None:
        if geracao != self._news_geracao or not self._news_estado.get("aberta"):
            return
        self._news_atual = dict(dados)
        imagem = ""
        bruto = dados.get("imagem_bytes") or b""
        if bruto:
            try:
                from jarvis.radar.janela import imagem_segura
                pix = imagem_segura(bruto)
                if not pix.isNull():
                    imagem = midia.guardar(bruto)
            except Exception:
                imagem = ""
        self.mandar({"tipo": "noticias", "dados": {
            "indice": self._news_indice, "total": len(self._news_lista), "item": self._item_web(dados),
            "voto": self._voto_atual(), "imagem": imagem, "carregando": False}})

    def _acao_noticias_abrir(self, a: dict):
        camada = getattr(self, "_camada_lkm2", None)
        itens = camada.noticias_atuais() if camada is not None else []
        if not itens and self._news_lista:
            itens = self._news_lista
        indice = int(a.get("indice") or 0)
        self._show_news(itens)
        if 0 < indice < len(self._news_lista):
            self._news_indice = indice
            self._noticia_mostrar()
        return bool(itens)

    def _acao_noticias_navegar(self, a: dict):
        alvo = self._news_indice + int(a.get("passo") or 0)
        if 0 <= alvo < len(self._news_lista):
            self._news_indice = alvo
            self._noticia_mostrar()
        return True

    def _acao_noticias_fechar(self, _a: dict):
        self._news_geracao += 1
        self._news_estado = {"indice": self._news_indice, "total": len(self._news_lista), "aberta": False}
        return True

    def _acao_noticia_voto(self, a: dict):
        from jarvis.radar import perfil
        if not self._news_lista:
            return {"voto": 0}
        alvo = self._news_lista[self._news_indice]
        atual = self._voto_atual()
        voto = int(a.get("voto") or 0)
        novo = 0 if voto == atual else voto
        perfil.votar(alvo, novo)
        return {"voto": novo, "aviso": "Feedback removido." if not novo else
                "Preferência salva. Vou ajustar os próximos destaques."}

    def _acao_noticia_fonte(self, _a: dict):
        from jarvis.radar.materia import endereco
        url = endereco(self._news_atual.get("url", ""))
        if url:
            QDesktopServices.openUrl(QUrl(url))
        return bool(url)

    def _control_news(self, acao: str) -> None:
        if acao in ("abrir", "proxima", "anterior") and self._news_pendente:
            self._show_news(self._news_lista)
            if acao == "abrir":
                return
        if acao == "fechar":
            self._acao_noticias_fechar({})
            self.mandar({"tipo": "noticias_fechar"})
        elif acao == "proxima":
            self._acao_noticias_navegar({"passo": 1})
        elif acao == "anterior":
            self._acao_noticias_navegar({"passo": -1})
        elif acao == "abrir" and self._news_lista:
            self._noticia_mostrar()
            self._abrir_pela_voz()

    def _show_profile(self) -> None:
        self.abrir_folha("perfil")

    def _acao_perfil(self, _a: dict):
        from jarvis.radar import perfil
        respostas = perfil.carregar()["respostas"]
        return {"perguntas": dict(perfil.PERGUNTAS),
                "respostas": {k: (v or {}).get("valor", "") for k, v in respostas.items()}}

    def _acao_perfil_salvar(self, a: dict):
        from jarvis.radar import perfil
        for chave, valor in (a.get("valores") or {}).items():
            if chave in perfil.PERGUNTAS:
                perfil.responder(chave, str(valor or "").strip(), permitir_vazio=True)
        return {"aviso": "Perfil salvo. O radar vai usar essas preferências nas próximas leituras."}

    # ---------------------------------------------------------------- câmera
    def _show_camera_frame(self, dados: bytes) -> None:
        url = midia.guardar(dados, "previa")
        if url:
            self.mandar({"tipo": "camera_previa", "url": url})

    def _on_cam_stream(self, ligar: bool) -> None:
        self._camera_ligada = bool(ligar)
        self.mandar({"tipo": "camera", "ativa": bool(ligar)})

    def _on_cam_frame(self, dados: bytes) -> None:
        agora = time.monotonic()
        if agora - self._ultimo_quadro < 0.08:   # ~12 quadros por segundo bastam para a prévia
            return
        self._ultimo_quadro = agora
        url = midia.guardar(dados, "camera")
        if url:
            self.mandar({"tipo": "camera_quadro", "url": url})

    def start_camera_stream(self) -> None:
        # A câmera é aberta por jarvis.camera, pelo nome; a voz tira dali o quadro mais recente.
        from jarvis import camera
        self._cam_stream_sig.emit(True)
        camera.ao_vivo.iniciar(previa=self._cam_frame_sig.emit, fim=lambda: self._cam_stream_sig.emit(False))

    def stop_camera_stream(self) -> None:
        from jarvis import camera
        # Com o holograma usando a câmera, só a voz e a prévia param; a mão continua controlando.
        camera.ao_vivo.liberar_voz()

    def _acao_camera_parar(self, _a: dict):
        self.stop_camera_stream()
        return True

    # ---------------------------------------------------------------- vídeo (nativo, sobre a página)
    def _montar_video(self) -> None:
        self._video_on = self._video_split = self._video_paused = False
        self._video_auto_muted = False          # o microfone foi fechado aqui, por causa do som do vídeo
        self._video_mic_manual = False
        self._video_fonte = ""
        self._video_titulo = ""
        self._video_volume = 80
        self._video_area = None
        if not HAVE_VIDEO:
            self._video_scene = self._video_item = self._video_widget = None
            self._video_player = self._video_audio = self._video_sound = self._video_sound_out = None
            self._video_sync = self._video_relogio = None
            return
        self._montar_palco()
        # O segundo é para o som que chega separado (o YouTube não serve mais imagem e som juntos).
        self._video_player, self._video_audio = self._novo_tocador(self._on_video_error, self._video_item)
        self._video_sound, self._video_sound_out = self._novo_tocador(self._sem_som_separado)
        self._video_sync = self._novo_relogio(1000, self._sync_video_sound)
        self._video_relogio = self._novo_relogio(250, self._enviar_video)
        self._set_video_volume(80)

    def _montar_palco(self) -> None:
        """Onde a imagem aparece. Item gráfico, não QVideoWidget: uma janela nativa cobriria as folhas da página."""
        cena, imagem = QGraphicsScene(self), QGraphicsVideoItem()
        cena.addItem(imagem)
        imagem.nativeSizeChanged.connect(self._fit_video)
        palco = QGraphicsView(cena, self.vista)
        palco.setBackgroundBrush(QColor("black"))
        palco.setFrameShape(QFrame.Shape.NoFrame)
        palco.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        palco.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        palco.hide()
        self._video_scene, self._video_item, self._video_widget = cena, imagem, palco

    def _novo_tocador(self, ao_falhar, imagem=None) -> tuple:
        """Um tocador e a saída de som dele, que nasce muda: quem abre o vídeo decide se há som."""
        saida, tocador = QAudioOutput(self), QMediaPlayer(self)
        saida.setMuted(True)
        tocador.setAudioOutput(saida)
        if imagem is not None:
            tocador.setVideoOutput(imagem)
            tocador.mediaStatusChanged.connect(self._on_video_status)
        tocador.errorOccurred.connect(ao_falhar)
        return tocador, saida

    def _em_uso(self) -> list:
        """Os tocadores do vídeo aberto: o da imagem e, se o som veio separado, o dele."""
        return [self._video_player, self._video_sound] if self._video_split else [self._video_player]

    def _novo_relogio(self, cada_ms: int, funcao) -> QTimer:
        relogio = QTimer(self)
        relogio.setInterval(cada_ms)
        relogio.timeout.connect(funcao)
        return relogio

    def _enviar_video(self) -> None:
        if not self._video_on or not self._video_player:
            self.mandar({"tipo": "video", "dados": {"aberto": False}})
            return
        saida = self._video_sound_out if self._video_split else self._video_audio
        self.mandar({"tipo": "video", "dados": {
            "aberto": True, "titulo": self._video_titulo, "pausado": self._video_paused,
            "mudo": bool(saida and saida.isMuted()), "pos": int(self._video_player.position()),
            "dur": int(self._video_player.duration()), "volume": self._video_volume}})

    def _acao_video_area(self, a: dict):
        try:
            x, y, w, h = (int(round(float(a[k]))) for k in ("x", "y", "w", "h"))
        except (KeyError, TypeError, ValueError):
            return False
        self._video_area = (x, y, w, h)
        self._posicionar_video()
        return True

    def _posicionar_video(self) -> None:
        if self._video_widget is None:
            return
        if not (self._video_on and self._video_area and self._video_area[2] > 40 and self._video_area[3] > 40):
            self._video_widget.hide()
            return
        x, y, w, h = self._video_area
        self._video_widget.setGeometry(x, y, w, h)
        caminho = QPainterPath()
        caminho.addRoundedRect(0, 0, w, h, 16, 16)
        self._video_widget.setMask(QRegion(caminho.toFillPolygon().toPolygon()))
        self._video_widget.show()
        self._video_widget.raise_()
        self._fit_video()

    def _on_video_open(self, fonte: str, titulo: str, mudo: bool, fonte_som: str = "") -> None:
        if self._video_player is None:
            self._log.append_log("SYS: Reprodução de vídeo indisponível nesta instalação do Qt.")
            return
        self.stop_camera_stream()
        self._soltar_midia()
        self._video_titulo = (titulo or "Vídeo")[:80]
        self._video_fonte = fonte
        self._video_paused = False
        self._video_split = bool(fonte_som)
        self._video_on = True                   # antes do som: é assim que o microfone sabe que tem de fechar
        self._set_video_muted(bool(mudo))
        if fonte_som:
            self._video_sync.start()
        for tocador, endereco in zip(self._em_uso(), (fonte, fonte_som)):
            self._tocar(tocador, endereco)
        if not self._video_on:                  # a imagem falhou na hora: o som separado não fica tocando sozinho
            self._soltar_midia()
            return
        self._video_relogio.start()
        self._enviar_video()
        self._posicionar_video()
        inicio = int(getattr(self, "_video_start_ms", 0) or 0)
        self._video_start_ms = 0
        if inicio > 0:
            self._seek_video_when_ready(inicio, fonte, 40)

    @staticmethod
    def _tocar(tocador, fonte: str) -> None:
        # os.path.exists, não Path.exists: os endereços do YouTube passam do tamanho que um nome de arquivo aceita.
        tocador.setSource(QUrl.fromLocalFile(fonte) if os.path.exists(fonte) else QUrl(fonte))
        tocador.play()

    def _soltar_midia(self) -> None:
        """Para tudo e larga os arquivos: aberto aqui, o Windows não deixa mover nem apagar o vídeo."""
        for relogio in filter(None, (self._video_relogio, self._video_sync)):
            relogio.stop()
        for tocador in filter(None, (self._video_player, self._video_sound)):
            tocador.stop()
            tocador.setSource(QUrl())

    def _seek_video_when_ready(self, inicio: int, fonte: str, tentativas: int) -> None:
        """setPosition logo depois de setSource é ignorado: espera o player saber a duração."""
        if not self._video_on or self._video_fonte != fonte or tentativas <= 0:
            return
        try:
            if self._video_player.duration() > 0 and self._video_player.isSeekable():
                for tocador in self._em_uso():
                    tocador.setPosition(inicio)
                return
        except Exception:
            return
        QTimer.singleShot(250, lambda: self._seek_video_when_ready(inicio, fonte, tentativas - 1))

    def _on_video_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._video_paused = True
            self._microfone_pelo_video()
            self._enviar_video()

    def _set_video_paused(self, pausado: bool) -> None:
        if not (self._video_on and self._video_player):
            return
        self._video_paused = bool(pausado)
        for tocador in self._em_uso():
            tocador.pause() if pausado else tocador.play()
        self._microfone_pelo_video()
        self._enviar_video()

    def _seek_video(self, ms: int, relativo: bool = False) -> None:
        if not (self._video_on and self._video_player):
            return
        total = self._video_player.duration()
        alvo = (self._video_player.position() + ms) if relativo else ms
        alvo = max(0, min(int(alvo), max(0, total - 500) if total > 0 else int(alvo)))
        for tocador in self._em_uso():
            tocador.setPosition(alvo)

    def _set_video_volume(self, valor: int) -> None:
        self._video_volume = max(0, min(100, int(valor)))
        for saida in filter(None, (self._video_audio, self._video_sound_out)):
            saida.setVolume(self._video_volume / 100.0)

    def _fit_video(self, *_tamanho) -> None:
        """O vídeo inteiro dentro da área, na proporção dele. A cena, menor que a vista, fica centralizada."""
        if not self._video_item or self._video_item.nativeSize().isEmpty():
            return
        area = QSizeF(self._video_widget.viewport().size())
        cabe = self._video_item.nativeSize().scaled(area, Qt.AspectRatioMode.KeepAspectRatio)
        self._video_item.setSize(cabe)
        self._video_scene.setSceneRect(0, 0, cabe.width(), cabe.height())

    def _on_video_close(self) -> None:
        self._video_on = self._video_split = self._video_paused = False
        self._video_fonte = ""
        self._soltar_midia()
        if self._video_widget:
            self._video_widget.hide()
        self._microfone_pelo_video()
        self._enviar_video()

    def stop_video(self) -> None:
        """De qualquer thread."""
        self._video_fechar_sig.emit()

    def video_is_playing(self) -> bool:
        """Há vídeo aberto. Pausado também conta: é o que permite retomar."""
        return self._video_on

    def _set_video_muted(self, mudo: bool) -> None:
        for saida in filter(None, (self._video_audio, self._video_sound_out)):
            saida.setMuted(bool(mudo))
        self._microfone_pelo_video()
        self._enviar_video()

    def _on_video_mute(self, mudo: bool) -> None:
        self._set_video_muted(mudo)

    def _microfone_pelo_video(self) -> None:
        """Microfone fechado enquanto o vídeo faz barulho; só se foi o Jarvis quem fechou.

        O eco do Jarvis é subtraído do microfone, mas o som do vídeo sai por outra
        saída: com o microfone aberto, o assistente responderia ao filme.
        """
        som = bool(self._video_on and self._video_sound_out and not self._video_sound_out.isMuted()
                   and not self._video_paused)
        if self._video_mic_manual:
            if not som:
                self._video_mic_manual = False
            else:
                return
        if som and not self._muted:
            self._video_auto_muted = True
            self._set_muted(True, "O som do vídeo está ligado — silencie, feche ou aperte F4 para falar. "
                                  "Digitar continua funcionando.")
        elif not som and self._video_auto_muted:
            self._video_auto_muted = False
            self._set_muted(False, "O vídeo silenciou.")

    def _sync_video_sound(self) -> None:
        """Mantém o som separado junto da imagem (deriva de ~0,5 s em 9 s, medido)."""
        if not self._video_split or self._video_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            return
        agora = self._video_player.position()
        if abs(self._video_sound.position() - agora) > 300:
            self._video_sound.setPosition(agora)

    def _on_video_error(self, erro=None, detalhe: str = "") -> None:
        if not self._video_on:
            return
        print(f"[Video] {getattr(erro, 'name', erro)}: {detalhe}")
        motivo = _FALHAS_DO_VIDEO.get(getattr(erro, "name", ""), "o tocador do sistema recusou")
        self._log.append_log(f"SYS: O vídeo não pôde ser reproduzido: {motivo}.")
        self._on_video_close()

    def _sem_som_separado(self, _erro=None, detalhe: str = "") -> None:
        """O som que vinha à parte falhou: segue só a imagem, e o microfone volta."""
        if not self._video_split:
            return
        print(f"[Video] som separado: {detalhe}")
        self._video_split = False
        self._video_sync.stop()
        self._video_sound.stop()
        self._log.append_log("SYS: O som deste vídeo não abriu; segue só a imagem.")
        self._set_video_muted(True)

    def _acao_video(self, a: dict):
        acao = str(a.get("acao") or "")
        if acao == "pausar":
            self._set_video_paused(not self._video_paused)
        elif acao == "buscar":
            self._seek_video(int(a.get("ms") or 0), bool(a.get("relativo")))
        elif acao == "volume":
            self._set_video_volume(int(a.get("valor") or 0))
        elif acao == "mudo":
            saida = self._video_sound_out if self._video_split else self._video_audio
            if saida:
                self._set_video_muted(not saida.isMuted())
        elif acao == "fechar":
            self._on_video_close()
        self._enviar_video()
        return True

    # ---------------------------------------------------------------- trilha sonora
    def _garantir_trilha(self) -> bool:
        if getattr(self, "_trilha_player", None) is not None:
            return True
        if QMediaPlayer is None or QAudioOutput is None:
            return False
        self._trilha_out = QAudioOutput(self)
        self._trilha_out.setVolume(0.22)
        self._trilha_player = QMediaPlayer(self)
        self._trilha_player.setAudioOutput(self._trilha_out)
        try:
            self._trilha_player.setLoops(QMediaPlayer.Loops.Infinite)
        except Exception:
            pass
        self._trilha_modo = ""
        self._trilha_ultima = ""
        self._musica_fila: list[str] = []
        self._musica_volume = 0.25
        self._trilha_player.mediaStatusChanged.connect(self._fim_da_faixa)
        # Investigar "a música para sozinha": "diagnostico": {"musica": true} nos ajustes (vale ao abrir o tocador).
        if _diagnostico("musica"):
            self._trilha_player.playbackStateChanged.connect(
                lambda s: print(f"[DiagMusica] estado {s.name} modo={self._trilha_modo} vol={self._trilha_out.volume():.2f}", flush=True))
            self._trilha_player.mediaStatusChanged.connect(
                lambda s: print(f"[DiagMusica] midia {s.name}", flush=True))
            self._trilha_player.errorOccurred.connect(
                lambda e, m: print(f"[DiagMusica] ERRO {e} {m}", flush=True))
            self._trilha_out.volumeChanged.connect(
                lambda v: print(f"[DiagMusica] volume {v:.2f}", flush=True))
        return True

    # ---------------------------------------------------------------- música pedida
    def _musica(self, acao: str, caminho: str, volume: float) -> None:
        """tocar (caminho = a faixa; fila = o resto embaralhado), proxima, parar, volume (0 a 1)."""
        if acao == "parar":
            if getattr(self, "_trilha_modo", "") == "musica":
                self._parar_trilha()
            return
        if not self._garantir_trilha():
            return
        if acao == "volume":
            self._musica_volume = min(1.0, max(0.02, float(volume)))
            if self._trilha_modo == "musica":
                self._trilha_out.setVolume(self._musica_volume)
            return
        if acao == "tocar":
            import random
            from jarvis.voz.trilha import faixas
            resto = [str(f) for f in faixas() if str(f) != caminho]
            random.shuffle(resto)
            self._musica_fila = resto
        elif acao == "proxima":
            if not self._musica_fila:
                from jarvis.voz.trilha import faixas
                self._musica_fila = [str(f) for f in faixas() if str(f) != self._trilha_ultima]
            caminho = self._musica_fila.pop(0) if self._musica_fila else ""
        if not caminho or not Path(caminho).is_file():
            return
        try:
            self._trilha_player.setLoops(QMediaPlayer.Loops.Once)
        except Exception:
            pass
        self._trilha_modo = "musica"
        self._trilha_ultima = caminho
        self._trilha_out.setVolume(self._musica_volume)
        self._trilha_player.setSource(QUrl.fromLocalFile(caminho))
        self._trilha_player.play()

    def _fim_da_faixa(self, status) -> None:
        if getattr(self, "_trilha_modo", "") == "musica" and status == QMediaPlayer.MediaStatus.EndOfMedia:
            QTimer.singleShot(400, lambda: self._musica("proxima", "", 0.0))

    def _tocar_trilha(self, caminho, volume: float, modo: str) -> None:
        arquivo = Path(caminho)
        if not self._janela_visivel():   # janela guardada não toca
            self._parar_trilha()
            return
        if not arquivo.is_file() or not self._garantir_trilha():
            return
        if self._trilha_modo == modo and self._trilha_ultima == str(arquivo):
            self._trilha_out.setVolume(volume)
            if self._trilha_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self._trilha_player.play()
            return
        self._trilha_modo = modo
        self._trilha_ultima = str(arquivo)
        try:
            self._trilha_player.setLoops(QMediaPlayer.Loops.Infinite)
        except Exception:
            pass
        self._trilha_out.setVolume(volume)
        self._trilha_player.setSource(QUrl.fromLocalFile(str(arquivo)))
        self._trilha_player.play()

    def _janela_visivel(self) -> bool:
        return self.isVisible() and not bool(self.windowState() & Qt.WindowState.WindowMinimized)

    def _parar_trilha(self) -> None:
        if _diagnostico("musica"):
            import traceback
            print("[DiagMusica] _parar_trilha por: " + " <- ".join(
                f"{f.name}:{f.lineno}" for f in traceback.extract_stack()[-5:-1]), flush=True)
        tocador = getattr(self, "_trilha_player", None)
        if not tocador:
            return
        tocador.stop()
        tocador.setSource(QUrl())
        self._trilha_modo = ""
        self._trilha_ultima = ""

    def _encerrar_briefing(self) -> None:
        if getattr(self, "_trilha_modo", "") == "briefing":
            self._parar_trilha()

    def _trilha(self, acao: str) -> None:
        musica = getattr(self, "_trilha_modo", "") == "musica"
        if acao == "parar":
            if not musica:          # a música pedida só para por pedido (ou com a janela fechada)
                self._parar_trilha()
            return
        if musica and acao == "falar":
            self._trilha_out.setVolume(min(0.06, self._musica_volume))
            return
        if musica and acao == "calar":
            self._trilha_out.setVolume(self._musica_volume)
            return
        if musica and acao == "pensar":
            return
        if acao in ("pensar", "briefing") and not self._janela_visivel():
            self._parar_trilha()
            return
        if not self._garantir_trilha():
            return
        if acao == "falar" and self._trilha_modo:
            self._trilha_out.setVolume(0.07)
            return
        if acao == "calar":
            if self._trilha_modo == "briefing":
                self._trilha_out.setVolume(0.16)
                QTimer.singleShot(8000, self._encerrar_briefing)
                return
            self._parar_trilha()
            return
        if acao == "briefing":
            from jarvis.voz.trilha import do_briefing
            if faixa := do_briefing():
                self._tocar_trilha(faixa, 0.34, "briefing")
            return
        if acao == "pensar":
            if self._trilha_modo == "briefing":
                return
            if self._trilha_modo == "pensar" and \
                    self._trilha_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                return
            import random
            from jarvis.voz.trilha import do_pensar
            todas = do_pensar()
            opcoes = [p for p in todas if str(p) != self._trilha_ultima] or todas
            if opcoes:
                self._tocar_trilha(random.choice(opcoes), 0.2, "pensar")

    # ---------------------------------------------------------------- janela
    def _ocupada_para_ilha(self) -> str:
        """O que a janela está mostrando e se perderia ao virar ilha ("" se nada)."""
        if getattr(self, "_video_on", False):
            return "vídeo"
        if self._quiz:
            return "quiz"
        if self._confirmacao:
            return "confirmação"
        if getattr(self, "_trilha_modo", "") == "musica":
            return "música"
        if self._camera_ligada:
            return "câmera"
        return ""

    def _recolher_para_ilha(self, pedido: float = 0.0) -> None:
        """De volta à espera e calado: a janela sai da frente e fica só a ilha no topo.
        Não recolhe com algo em uso na janela nem com o mouse mexendo nela há pouco."""
        ilha = self._ilha
        if ilha is None or self.hud.state != "SLEEPING" or not self._janela_visivel():
            return
        if pedido and self._mostrada_em > pedido:
            return
        from jarvis import ilha as regras
        if not (regras.ligada() and regras.recolher_em_espera()):
            return
        motivo = self._ocupada_para_ilha() or ("em uso" if ilha.uso_recente() else "")
        if motivo:
            print(f"[Ilha] a janela fica: {motivo}")
            return
        self.hide()

    def _dar_lugar(self) -> None:
        """Outro programa vai trabalhar na tela: a janela vira a ilha, mas o Jarvis segue acordado."""
        if self._ilha is None or not self._janela_visivel():
            return
        motivo = self._ocupada_para_ilha()
        if motivo:
            print(f"[Ilha] a janela fica: {motivo}")
            return
        self._cedeu = True
        self.hide()

    def _terminar_de_recolher(self) -> None:
        """O Jarvis voltou à espera com a janela já fora da frente: agora vale como janela fechada."""
        self._cedeu = False
        aviso = getattr(self, "_ao_ocultar", None)
        if callable(aviso) and not self._janela_visivel():
            aviso()

    def _wake_da_voz(self) -> None:
        aviso = getattr(self, "_ao_wake", None)
        if callable(aviso):
            aviso()

    def _palma_da_voz(self) -> None:
        aviso = getattr(self, "_ao_palma", None)
        if callable(aviso):
            aviso()

    def _abrir_pela_voz(self) -> None:
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.activateWindow()
        self.raise_()
        self._trazer_para_frente()

    def _trazer_para_frente(self) -> None:
        """Com outro programa em foco, o Windows só pisca o ícone; emprestar a fila de entrada libera o foco."""
        if plataforma.MAC:
            # Vindo da ilha ou da palavra Jarvis, o app está em segundo plano e o macOS não o ativa sozinho.
            from jarvis.interface.ilha_mac import trazer_jarvis_para_frente
            trazer_jarvis_para_frente()
            return
        if not plataforma.WINDOWS:
            return
        with suppress(Exception):
            import ctypes
            sistema, minha = ctypes.windll.user32, int(self.winId())
            if sistema.IsIconic(minha):
                sistema.ShowWindow(minha, 9)
            frente = sistema.GetForegroundWindow()
            if frente == minha:
                return
            nosso = ctypes.windll.kernel32.GetCurrentThreadId()
            dele = sistema.GetWindowThreadProcessId(frente, None) if frente else 0
            preso = bool(dele and dele != nosso and sistema.AttachThreadInput(dele, nosso, True))
            try:
                sistema.BringWindowToTop(minha)
                sistema.SetForegroundWindow(minha)
            finally:
                if preso:
                    sistema.AttachThreadInput(dele, nosso, False)
            if sistema.GetForegroundWindow() != minha:      # por cima de todas e de volta ao normal
                for posicao in (-1, -2):
                    sistema.SetWindowPos(minha, posicao, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    def hideEvent(self, evento) -> None:
        super().hideEvent(evento)
        self._parar_trilha()
        if self._ilha is not None:
            self._ilha.mostrar()
        aviso = getattr(self, "_ao_ocultar", None)
        if callable(aviso):
            aviso()

    def showEvent(self, evento) -> None:
        super().showEvent(evento)
        self._cedeu = False
        if self.isMinimized():
            return
        self._mostrada_em = time.monotonic()
        if self._ilha is not None:
            self._ilha.esconder()
        aviso = getattr(self, "_ao_exibir", None)
        if callable(aviso):
            aviso()

    def changeEvent(self, evento) -> None:
        super().changeEvent(evento)
        if evento.type() != QEvent.Type.WindowStateChange:
            return
        if self.isMinimized():
            aviso = getattr(self, "_ao_ocultar", None)
            if self._ilha is not None:
                self._ilha.mostrar()
        elif self.isVisible():
            aviso = getattr(self, "_ao_exibir", None)
            self._mostrada_em = time.monotonic()
            if self._ilha is not None:
                self._ilha.esconder()
        else:
            return
        if callable(aviso):
            aviso()

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        camada = getattr(self, "_camada_lkm2", None)
        if camada is not None:
            camada.resize_para()


def _paleta_escura(app: QApplication) -> None:
    """Diálogos nativos (abrir arquivo) no mesmo grafite da interface."""
    p = QPalette()
    fundo, texto = QColor(tema.FUNDO_2), QColor(tema.TEXTO)
    for papel, cor in ((QPalette.ColorRole.Window, fundo), (QPalette.ColorRole.Base, QColor(tema.FUNDO_1)),
                       (QPalette.ColorRole.AlternateBase, QColor(tema.FUNDO_3)), (QPalette.ColorRole.Button, fundo),
                       (QPalette.ColorRole.Text, texto), (QPalette.ColorRole.WindowText, texto),
                       (QPalette.ColorRole.ButtonText, texto), (QPalette.ColorRole.ToolTipBase, fundo),
                       (QPalette.ColorRole.ToolTipText, texto), (QPalette.ColorRole.Highlight, QColor(tema.ACENTO)),
                       (QPalette.ColorRole.HighlightedText, QColor(tema.TEXTO_INVERSO))):
        p.setColor(papel, cor)
    app.setPalette(p)


class JarvisUI:
    """O que a voz, as ferramentas e aplicacao.py recebem da janela (nas ferramentas chega como `player`).

    É chamada de qualquer thread: o que mexe na tela vai por sinal e volta na hora. Aceita também
    atributos que não conhece, porque a voz pendura os dela (`request_say`, `on_fala`...).
    `face_path` e `size` são aceitos e ignorados: quem cuida do rosto e do tamanho é a janela.
    """

    def __init__(self, face_path: str = "", size=None) -> None:
        app = self._app = QApplication.instance() or Aplicativo(sys.argv)
        if plataforma.LINUX:                      # é por estes nomes que o menu e a barra do Linux acham o ícone da janela
            app.setApplicationName("Jarvis")
            app.setDesktopFileName("jarvis")
        app.setStyle("Fusion")
        app.setFont(QFont("Segoe UI Variable Text", 10))
        _paleta_escura(app)
        self.root = SimpleNamespace(mainloop=app.exec)      # aplicacao.py roda o programa por aqui
        self._win = MainWindow()
        self._win.show()

    # ---------------------------------------------------------------- estado, som e registro
    @property
    def muted(self) -> bool:
        return self._win._muted

    @muted.setter
    def muted(self, v: bool) -> None:
        self._win._mic_sig.emit(bool(v))

    @property
    def current_file(self) -> str | None:
        return self._win._drop_zone.current_file()

    def set_state(self, estado: str) -> None:
        self._win._estado_sig.emit(str(estado))

    def set_audio_level(self, nivel: float) -> None:
        self._win.hud.set_audio_level(nivel)

    def push_visemes(self, quadros, passo: float, instante: float) -> None:
        self._win.hud.push_visemes(quadros, passo, instante)

    def write_log(self, texto: str) -> None:
        linha = str(texto or "")
        with suppress(Exception):
            from jarvis.diario import anotar
            anotar(linha)
        self._win._log_sig.emit(linha)

    def usar_tecla_na_janela(self, precisa: bool) -> None:
        """A voz avisa que não consegue vigiar a tecla de falar sozinha; o atalho nasce na thread da janela."""
        self._win._tecla_sig.emit(bool(precisa))

    # ---------------------------------------------------------------- chave e celular
    def wait_for_api_key(self) -> None:
        """Segura a thread da voz (que morre com o programa) até haver uma chave."""
        while not self._win._ready:
            time.sleep(0.1)

    def prompt_reconfig(self) -> None:
        self._win._ready = False                # já, sem esperar a janela: a voz olha logo depois
        self._win._reconfig_sig.emit()

    def chaves_mudaram(self) -> None:
        """O painel de ajustes salvou."""
        self._win._chaves_sig.emit()

    def notify_phone_connected(self) -> None:
        self._win.notify_phone_connected()

    # ---------------------------------------------------------------- alerta, conteúdo, quiz e revisão
    def show_confirm(self, titulo: str, detalhe: str) -> None:
        self._win._confirm_sig.emit(str(titulo or "")[:120], str(detalhe or "")[:300])

    def hide_confirm(self) -> None:
        self._win._confirm_hide_sig.emit()

    def show_content(self, titulo: str, texto: str) -> None:
        self._win._content_sig.emit(str(titulo or "")[:48], str(texto or "")[:4000])

    def show_quiz(self, topico: str, perguntas, corretor=None) -> None:
        self._win._quiz_sig.emit(str(topico or ""), list(perguntas or []), corretor)

    def hide_quiz(self) -> None:
        self._win._quiz_hide_sig.emit()

    def show_review(self, titulo: str, resumo: str, achados, incertos=None) -> None:
        self._win._review_sig.emit(str(titulo or ""), str(resumo or ""), list(achados or []), list(incertos or []))

    # ---------------------------------------------------------------- som e janela
    def trilha(self, acao: str) -> None:
        try:
            self._win._trilha_sig.emit(str(acao))
        except Exception:
            pass

    def musica(self, acao: str, caminho: str = "", volume: float = 0.0) -> dict:
        """Pedido de música da voz. Devolve o que está tocando agora, lido antes do pedido valer."""
        win = self._win
        tocando = getattr(win, "_trilha_ultima", "") if getattr(win, "_trilha_modo", "") == "musica" else ""
        win._musica_sig.emit(str(acao), str(caminho or ""), float(volume or 0.0))
        return {"tocando": tocando, "janela_visivel": bool(win._janela_visivel()),
                "volume": round(getattr(win, "_musica_volume", 0.25), 2)}

    def mostrar_briefing(self, cena: dict) -> None:
        try:
            self._win._briefing_sig.emit(dict(cena or {}))
        except Exception:
            pass

    def atualizar_sexta(self) -> None:
        try:
            self._win._sexta_sig.emit()
        except Exception:
            pass

    def abrir_janela(self) -> None:
        self._win._mostrar_sig.emit()

    def dar_lugar(self) -> None:
        """De uma thread de trabalho: tira a janela da frente sem calar o Jarvis e espera ela sair."""
        self._win._dar_lugar_sig.emit()
        limite = time.monotonic() + 0.6
        while self._win._janela_visivel() and time.monotonic() < limite:
            time.sleep(0.03)

    def checkup_sistema(self) -> list[dict]:
        """A ferramenta de voz chama em uma thread de trabalho."""
        from concurrent.futures import Future

        futuro: Future = Future()
        self._win.checkup.pedido.emit(futuro)
        return futuro.result(timeout=30)

    def abrir_microfone(self) -> None:
        self._win._mic_sig.emit(False)

    # ---------------------------------------------------------------- notícias e perfil
    def show_news(self, itens) -> None:
        self._win._news_sig.emit(list(itens or []))

    def control_news(self, acao: str) -> None:
        self._win._news_control_sig.emit(acao)

    def news_status(self) -> dict:
        return dict(getattr(self._win, "_news_estado", {}))

    def show_profile(self) -> None:
        self._win._profile_sig.emit()

    # ---------------------------------------------------------------- câmera e vídeo
    def start_camera_stream(self) -> None:
        self._win.start_camera_stream()

    def stop_camera_stream(self) -> None:
        self._win.stop_camera_stream()

    def show_camera_frame(self, jpeg: bytes) -> None:
        self._win._camera_sig.emit(bytes(jpeg or b""))

    def show_video(self, fonte: str, titulo: str = "", muted: bool = True, audio_source: str = "",
                   start_ms: int = 0) -> None:
        """Vídeo no centro do HUD. Sempre começa sem som: trilha falando por cima do Jarvis piora o assistente."""
        self._win._video_start_ms = max(0, int(start_ms or 0))
        self._win._video_open_sig.emit(str(fonte or ""), str(titulo or ""), bool(muted), str(audio_source or ""))

    def video_source(self) -> str:
        if not self._win.video_is_playing():
            return ""
        return str(getattr(self._win, "_video_fonte", "") or "")

    def pause_video(self, paused: bool = True) -> None:
        self._win._video_pause_sig.emit(bool(paused))

    def stop_video(self) -> None:
        self._win.stop_video()

    def set_video_muted(self, muted: bool) -> None:
        self._win._video_mudo_sig.emit(bool(muted))

    def seek_video(self, ms: int, relative: bool = False) -> None:
        self._win._video_seek_sig.emit(int(ms), bool(relative))

    def video_is_playing(self) -> bool:
        return self._win.video_is_playing()

    def video_is_paused(self) -> bool:
        return bool(getattr(self._win, "_video_paused", False))

    def video_position_ms(self) -> int:
        try:
            if self._win.video_is_playing() and self._win._video_player:
                return int(self._win._video_player.position())
        except Exception:
            pass
        return 0


def _repassar(nome: str) -> property:
    """Quem escreve o gancho na fachada escreve na janela, que é quem o chama."""
    return property(lambda ui: getattr(ui._win, nome), lambda ui, funcao: setattr(ui._win, nome, funcao))


for _nome in _GANCHOS:
    setattr(JarvisUI, _nome, _repassar(_nome))
del _nome
