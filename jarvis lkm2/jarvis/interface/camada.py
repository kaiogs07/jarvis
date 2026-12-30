"""Dados dos widgets do HUD e das estações.

Herdeiro de jarvis/hud/camada.py sem o desenho Qt: coleta clima, agenda, e-mail,
notícias, caderno, consumo, saúde e hardware numa thread a cada 8 s e entrega o
pacote, já em JSON, à janela principal e às estações. Os bytes das capas viram
endereços jarvis://app/midia/… (ver jarvis.interface.midia).

A interface pública que o resto do Jarvis usa continua a mesma: instalar(),
pedir_estacoes(), empurrar_temporario(), resize_para() e atualizar().
"""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from jarvis import parte
from jarvis.ajustes import carregar, salvar
from jarvis.interface import midia

_CLIMA_VALE = 300.0     # segundos

# O widget e a parte de que ele precisa para ter o que mostrar; None é de todo mundo.
_WIDGETS = {"clima": None, "agenda": "paineis.google", "email": "paineis.google", "noticias": None, "hardware": None,
            "caderno": "caderno.servico", "tokens": None, "saude": "saude.coletar", "camera": None, "impressora": None}
IDS = tuple(ident for ident, precisa in _WIDGETS.items() if precisa is None or parte(precisa))

TITULOS = {
    "clima": "Clima",
    "agenda": "Agenda",
    "email": "E-mail",
    "noticias": "Notícias",
    "hardware": "Sistema",
    "caderno": "Caderno",
    "tokens": "Consumo",
    "saude": "Saúde",
    "camera": "Câmera",
    "impressora": "Impressora 3D",
}

PADRAO = {
    "esquerda": [{"id": "clima"}, {"id": "agenda"}, {"id": "email"}, {"id": "noticias"}],
    "direita": [{"id": "hardware"}, {"id": "tokens"}, {"id": "caderno"}],
    "extra": [{"id": "clima"}, {"id": "hardware"}, {"id": "noticias"}, {"id": "saude"}],
}
PADRAO = {coluna: [item for item in itens if item["id"] in IDS] for coluna, itens in PADRAO.items()}

VERSAO_TELAS = 6


def telas() -> dict:
    """Disposição salva. A versão 5 (HUD antigo) é aproveitada: mesmos ids, mesma ordem.

    Coluna que a pessoa esvaziou fica vazia. O padrão só volta para a que nunca foi salva ou só tinha widgets que esta
    versão não tem.
    """
    bruto = carregar().get("telas")
    if not isinstance(bruto, dict) or bruto.get("versao") not in (5, VERSAO_TELAS):
        return {k: [dict(i) for i in v] for k, v in PADRAO.items()}
    saida = {}
    for nome, padrao in PADRAO.items():
        limpos, vistos = [], set()
        for item in bruto.get(nome) or []:
            ident = item.get("id") if isinstance(item, dict) else None
            if ident in IDS and ident not in vistos:
                vistos.add(ident)
                limpos.append({"id": ident, "recolhido": bool(item.get("recolhido", False))})
        saida[nome] = limpos if limpos or bruto.get(nome) == [] else [dict(i) for i in padrao]
    return saida


def gravar(novas: dict) -> dict:
    limpas = {}
    for nome in PADRAO:
        itens = []
        for item in novas.get(nome) or []:
            ident = item.get("id") if isinstance(item, dict) else item
            if ident in IDS and ident not in [i["id"] for i in itens]:
                itens.append({"id": ident, "recolhido": bool(isinstance(item, dict) and item.get("recolhido"))})
        limpas[nome] = itens
    # Só a chave telas: regravar o arquivo inteiro desfazia o que o painel acabou de salvar.
    salvar({"telas": dict(limpas, versao=VERSAO_TELAS)})
    return telas()


def _baixar(url: str) -> bytes:
    """Capa de notícia. Com 350 KB a foto de capa de muitos portais não passava."""
    from jarvis.radar.materia import baixar_imagem
    return baixar_imagem(url, limite=3_000_000)


def _tarefas_caderno(limite: int = 3) -> list[str]:
    import re
    caderno = parte("caderno.servico")
    if caderno is None or not caderno.COFRE.is_dir():
        return []
    COFRE = caderno.COFRE
    achadas = []
    for caminho in COFRE.rglob("*.md"):
        rel = caminho.relative_to(COFRE)
        if any(pedaco.startswith(".") for pedaco in rel.parts):
            continue
        try:
            texto = caminho.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for linha in texto.splitlines():
            marca = re.match(r"\s*[-*]\s+\[\s\]\s+(.+)", linha)
            if not marca:
                continue
            achadas.append(marca.group(1).strip()[:90])
            if len(achadas) >= limite:
                return achadas
    return achadas


def _notas_caderno(limite: int = 4) -> list[dict]:
    try:
        caderno = parte("caderno.servico")
        notas = (caderno.listar("", limite).get("notas") or []) if caderno else []
    except Exception:
        return []
    return [{"titulo": n.get("titulo") or "Nota", "nota": n.get("nota") or ""} for n in notas[:limite]]


def _sem_bytes(item: dict) -> dict:
    """Notícia pronta para JSON: a capa vira endereço jarvis://."""
    limpo = {k: v for k, v in item.items() if not isinstance(v, (bytes, bytearray))}
    capa = item.get("imagem_bytes") or b""
    limpo["imagem_url"] = midia.guardar(capa) if capa else ""
    return limpo


def serializar(pacote: dict) -> dict:
    saida = {}
    for chave, valor in (pacote or {}).items():
        if chave == "noticias":
            saida[chave] = [_sem_bytes(n) for n in (valor or []) if isinstance(n, dict)]
        elif isinstance(valor, (bytes, bytearray)):
            continue
        else:
            saida[chave] = valor
    return saida


class Camada(QObject):
    """Coleta os dados e distribui para a janela e para as estações."""

    _aplicar_sig = Signal(object)
    _pedir_sig = Signal()
    _temp_sig = Signal(object)

    def __init__(self, janela) -> None:
        super().__init__(janela)
        self.janela = janela
        self._pacote: dict = {}
        self._pacote_web: dict = {}
        self._estacoes: list = []
        self.coluna_esquerda = None   # compatibilidade: o HUD antigo media a coluna por aqui
        self.coluna_direita = None
        self._aplicar_sig.connect(self._aplicar)
        self._pedir_sig.connect(self.pedir_estacoes)
        self._temp_sig.connect(self._mostrar_temporario)
        QTimer.singleShot(200, self.atualizar)

    # ------------------------------------------------------------------ compatibilidade
    def resize_para(self) -> None:
        """O layout agora é da página; nada a recalcular aqui."""

    def encaixar(self) -> None:
        self.janela._camada_lkm2 = self

    def remontar(self) -> None:
        self.enviar_telas()

    def _personalizar(self) -> None:
        self.janela.abrir_folha("layout")

    # ------------------------------------------------------------------ telas
    def enviar_telas(self) -> None:
        dados = {"tipo": "telas", "telas": telas(), "titulos": TITULOS, "ids": list(IDS)}
        self.janela.mandar_seguro(dados)
        for estacao in self._estacoes:
            estacao.mandar(dados)

    # ------------------------------------------------------------------ cartão do momento
    def empurrar_temporario(self, titulo: str, texto: str, serie=None,
                            imagem: str = "", fonte: str = "") -> None:
        """Resposta do momento no topo da coluna esquerda.

        `imagem` é um endereço: a capa é baixada fora da thread do Qt, porque
        chamar a rede de dentro de um comando de voz travaria a janela.
        """
        dados = {"titulo": titulo or "", "texto": texto or "", "serie": list(serie or []),
                 "imagem": str(imagem or ""), "fonte": fonte or ""}
        if dados["imagem"]:
            threading.Thread(target=self._com_capa, args=(dados,), daemon=True).start()
            return
        self._temp_sig.emit(dados)

    def _com_capa(self, dados: dict) -> None:
        try:
            dados["imagem_url"] = midia.guardar(_baixar(dados.get("imagem") or ""))
        except Exception:
            dados["imagem_url"] = ""
        self._temp_sig.emit(dados)

    def _mostrar_temporario(self, dados: dict | None) -> None:
        dados = dict(dados or {})
        dados.pop("imagem_bytes", None)
        self.janela.mandar_seguro({"tipo": "temporario", "dados": dados})

    # ------------------------------------------------------------------ coleta
    def atualizar(self) -> None:
        threading.Thread(target=self._coletar, daemon=True, name="hud-coleta").start()

    def _coletar(self) -> None:
        pacote: dict = {"_reagendar": True}
        try:
            pacote["clima_dados"] = self._clima()
        except Exception:
            pacote["clima_dados"] = {}
        try:
            from jarvis.rotina.agenda import consultar as consultar_agenda
            dados = consultar_agenda()
            pacote["agenda"] = dados["itens"]
            pacote["agenda_status"] = dados["status"]
        except Exception:
            pacote.update(agenda=[], agenda_status="indisponivel")
        try:
            pacote["tarefas"] = _tarefas_caderno()
        except Exception:
            pacote["tarefas"] = []
        try:
            pacote["caderno"] = _notas_caderno()
        except Exception:
            pacote["caderno"] = []
        try:
            from jarvis.rotina.email import consultar as consultar_email
            dados = consultar_email()
            pacote["email"] = dados["itens"]
            pacote["email_status"] = dados["status"]
        except Exception:
            pacote.update(email=[], email_status="indisponivel")
        try:
            pacote["noticias"] = self._noticias()
        except Exception:
            pacote["noticias"] = []
        try:
            from jarvis.tokens import resumo
            pacote["tokens"] = resumo()
        except Exception:
            pacote["tokens"] = {}
        try:
            coletar = parte("saude.coletar")
            pacote["saude"] = parte("saude.registro").marcadores(coletar.do_dia()) if coletar else []
        except Exception:
            pacote["saude"] = []
        try:
            from jarvis.hud.hardware import ler as ler_hardware
            pacote["aneis"] = ler_hardware().get("aneis") or []
        except Exception:
            pacote["aneis"] = []
        self._aplicar_sig.emit(pacote)

    def _clima(self) -> dict:
        """A previsão guardada por cinco minutos: a fonte só muda a cada quinze, e a coleta passa a cada oito segundos."""
        from jarvis.rotina.clima import agora
        from jarvis.texto import nome as idioma
        lingua = idioma()
        quando, de, dados = getattr(self, "_cache_clima", (0.0, "", {}))
        if dados.get("ok") and de == lingua and time.monotonic() - quando < _CLIMA_VALE:
            return dados
        dados = agora()
        self._cache_clima = (time.monotonic(), lingua, dados)
        return dados

    def _noticias(self) -> list[dict]:
        from jarvis.radar.noticias import por_tema
        from jarvis.radar.perfil import assuntos, ordenar
        temas = tuple(assuntos())
        cache = getattr(self, "_cache_noticias", (0, []))
        if time.monotonic() - cache[0] <= 300 and temas == getattr(self, "_cache_assuntos", ()):
            return ordenar(cache[1])
        from concurrent.futures import ThreadPoolExecutor

        from jarvis.radar.idioma import traduzir
        from jarvis.radar.materia import enriquecer
        noticias = por_tema(limite=2)
        if not noticias:
            # Nenhuma fonte respondeu: ficam as de antes, e a próxima tentativa é em um minuto.
            self._cache_noticias = (time.monotonic() - 240, cache[1])
            self._cache_assuntos = temas
            return ordenar(cache[1])

        def _capa(item: dict) -> None:
            try:
                pronto = enriquecer(item)
            except Exception:
                pronto = {"imagem_bytes": _baixar(item.get("imagem") or "")}
            for campo in ("url", "imagem", "imagem_bytes", "resumo", "quando", "fonte"):
                if pronto.get(campo):
                    item[campo] = pronto[campo]

        # Todas, não só as primeiras: o feed do Google não traz imagem.
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="capa") as fila:
            list(fila.map(_capa, noticias[:12]))
        traduzir(noticias)      # o resumo só chega com a página da matéria
        # Capa que falhou tenta de novo em um minuto, não em cinco.
        completas = all(n.get("imagem_bytes") for n in noticias[:12])
        self._cache_noticias = (time.monotonic() - (0 if completas else 240), noticias)
        self._cache_assuntos = temas
        return noticias

    def _aplicar(self, pacote: dict) -> None:
        reagendar = False
        if pacote:
            pacote = dict(pacote)
            reagendar = bool(pacote.pop("_reagendar", False))
            self._pacote = pacote
            self._pacote_web = serializar(pacote)
        hud = getattr(self.janela, "hud", None)
        if hud is not None:
            hud._telemetria = self._pacote
        mensagem = {"tipo": "pacote", "dados": self._pacote_web}
        self.janela.mandar_seguro(mensagem)
        for estacao in self._estacoes:
            estacao.mandar(mensagem)
        if reagendar:
            QTimer.singleShot(8000, self.atualizar)

    def noticias_atuais(self) -> list[dict]:
        return list(self._pacote.get("noticias") or [])

    # ------------------------------------------------------------------ estações
    def pedir_estacoes(self) -> None:
        if threading.current_thread() is not threading.main_thread():
            self._pedir_sig.emit()
            return
        try:
            self._abrir_estacoes()
        except Exception as exc:
            # Sem isto a falha morre dentro do slot do Qt e o pedido parece atendido.
            import traceback
            print(f"[Jarvis] estação não abriu: {exc}")
            traceback.print_exc()

    def _abrir_estacoes(self) -> None:
        from PySide6.QtWidgets import QApplication

        from jarvis.interface.janela_vidro import JanelaVidro
        if self._estacoes:
            for janela in self._estacoes:
                janela.showNormal()
                janela.raise_()
                janela.activateWindow()
            return
        app = QApplication.instance()
        tela = self.janela.screen() if hasattr(self.janela, "screen") else None
        tela = tela or (app.primaryScreen() if app else None)
        if tela is None:
            return
        area = tela.availableGeometry()
        estacao = JanelaVidro("Jarvis — Estação", "estacao.html", None, minimo=(320, 360),
                              icone=self.janela.windowIcon())
        estacao._ao_receber = lambda m, e=estacao: self._da_estacao(e, m)
        estacao.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        estacao.destroyed.connect(lambda *_a, e=estacao: self._esquecer(e))
        # Nunca a tela inteira: uma coluna encostada na direita, com a barra à mão.
        largura = max(340, min(520, int(area.width() * 0.3)))
        altura = max(360, area.height() - 120)
        estacao.setGeometry(area.right() - largura - 24, area.top() + 48, largura, altura)
        estacao.carregar()
        estacao.show()
        estacao.raise_()
        estacao.activateWindow()
        self._estacoes.append(estacao)

    def _da_estacao(self, estacao, mensagem: dict) -> None:
        tipo = mensagem.get("tipo")
        if tipo == "pronto":
            estacao.mandar({"tipo": "telas", "telas": telas(), "titulos": TITULOS, "ids": list(IDS)})
            estacao.mandar({"tipo": "pacote", "dados": self._pacote_web})
            estacao.mandar({"tipo": "config", "dados": self.janela.config_web()})
        elif tipo == "chamar":
            self.janela.atender(mensagem, responder=estacao.mandar)

    def _esquecer(self, janela) -> None:
        self._estacoes = [j for j in self._estacoes if j is not janela]


_camada: Camada | None = None


def instalar(janela) -> Camada:
    global _camada
    camada = Camada(janela)
    camada.encaixar()
    _camada = camada
    return camada


def pedir_estacoes() -> None:
    if _camada is not None:
        _camada.pedir_estacoes()


def atualizar_bloqueio(_bloqueado: bool) -> None:
    return
