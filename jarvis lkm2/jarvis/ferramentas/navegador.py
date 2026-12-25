"""Navegar por voz: abrir sites e pesquisas, e mexer nas páginas.

São duas janelas. Abrir um site ou uma pesquisa usa o navegador da pessoa, onde ela já está conectada; o Jarvis
manda abrir e não enxerga mais nada ali. Clicar, escrever, ler e o resto pedem uma janela que ele comande, com
perfil próprio: ela nasce na primeira ação dessas e vai sozinha ao último endereço aberto na janela da pessoa.
É assim que "abre a loja tal" seguido de "clica em entrar" funciona.

Enquanto há um trabalho em curso na janela controlada, o que se manda abrir continua nela.

Mexer dentro da página é da versão completa; sem ela, este módulo só abre.

As peças: `navegador_enderecos` (o que pode ser aberto), `navegador_instalados` (os navegadores da pessoa),
`navegador_janela` (a janela controlada) e `navegador_acoes` (o que se faz na página).
"""

from __future__ import annotations

import contextlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from jarvis import parte, plataforma
from jarvis.ferramentas import navegador_instalados as instalados
from jarvis.ferramentas.navegador_enderecos import BUSCADORES, ErroDoNavegador, completar, pesquisa, site
from jarvis.ferramentas.navegador_janela import Janela, Prazo, registrar_causa
from jarvis.licenca import da_completa

_FAZEM_NA_PAGINA = parte("ferramentas.navegador_acoes")
ACOES = _FAZEM_NA_PAGINA.ACOES if _FAZEM_NA_PAGINA else {}

DESCRICAO = (
    "Opens websites and web searches in the user's own everyday browser ('abre o YouTube', 'pesquisa tênis de "
    "corrida'). It only opens the page: it cannot click, type or read inside it. Fill browser only when the user said "
    "a browser's name; otherwise leave it out and their default is used. Say it was done only when ok is true, and "
    "tell the user what detalhe says when it is false. Not for Steam or Epic games, not for playing music, and not "
    "for questions that a web search tool can answer without opening a window."
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "action": {"type": "STRING", "enum": ["go_to", "search", "new_tab", "switch", "list_browsers"],
                   "description": "switch changes which browser is used from now on."},
        "browser": {"type": "STRING", "enum": list(instalados.CONHECIDOS),
                    "description": "Only if the user named it. Required for switch."},
        "url": {"type": "STRING", "description": "go_to, new_tab: address or site name. Empty just opens the browser."},
        "query": {"type": "STRING", "description": "search: the words to look up."},
        "engine": {"type": "STRING", "enum": list(BUSCADORES), "description": "search: Google when left out."},
        "incognito": {"type": "BOOLEAN", "description": "go_to, search, new_tab: private window, when asked for."},
    },
    "required": ["action"],
}

if _FAZEM_NA_PAGINA:
    DESCRICAO, SCHEMA = _FAZEM_NA_PAGINA.DESCRICAO, _FAZEM_NA_PAGINA.SCHEMA

EM_CURSO_S = 120         # depois disso, "abre tal site" volta para a janela da pessoa
ACAO_S = 38              # a voz espera no máximo 40 s por uma resposta
LER_S = 50
ENCERRAR_S = 3
_ROLAGEM_MAXIMA = 20_000
_FOTOS = (".png", ".jpg", ".jpeg")

_agora = time.monotonic


# ---------------------------------------------------------------- o que vale entre um pedido e outro
class _Estado:
    """Janelas controladas e preferências. A trava só cobre as contas daqui, nunca um navegador abrindo."""

    def __init__(self):
        self.trava = threading.RLock()
        self.janelas: dict[str, Janela] = {}      # por navegador; a usada por último fica no fim
        self.ativo = ""                           # o último usado na janela controlada ou escolhido com switch
        self.preferido = ""                       # o escolhido com switch
        self.lembrado = ""                        # último endereço aberto na janela da pessoa e ainda não visitado
        self.ultima_acao: float | None = None

    def abertas(self) -> list[Janela]:
        with self.trava:
            return [janela for janela in self.janelas.values() if janela.aberta]

    def em_uso(self) -> Janela | None:
        """A janela ativa ou, se ela já fechou, a mais recente das que sobraram."""
        abertas = self.abertas()
        return next((j for j in abertas if j.nome == self.ativo), abertas[-1] if abertas else None)

    def em_curso(self, nome: str) -> Janela | None:
        """A janela em que há trabalho acontecendo; com `nome`, só vale a daquele navegador."""
        with self.trava:
            if self.ultima_acao is None or _agora() - self.ultima_acao > EM_CURSO_S:
                return None
            if nome:
                return next((j for j in self.abertas() if j.nome == nome), None)
            return self.em_uso()

    def usou(self, janela: Janela) -> None:
        with self.trava:
            self.ativo = janela.nome
            if self.janelas.get(janela.nome) is janela:
                self.janelas[janela.nome] = self.janelas.pop(janela.nome)

    def esquecer(self, janela: Janela) -> None:
        """A janela foi fechada a pedido: não há para onde voltar."""
        with self.trava:
            janela.endereco_final = ""
            if self.ativo == janela.nome:
                self.ativo = ""

    def pegar_lembrado(self) -> str:
        with self.trava:
            endereco, self.lembrado = self.lembrado, ""
            return endereco

    def devolver_lembrado(self, endereco: str) -> None:
        with self.trava:
            self.lembrado = self.lembrado or endereco


_estado = _Estado()


# ---------------------------------------------------------------- a ferramenta
def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    try:
        resposta = _atender(_entender(parameters))
    except ErroDoNavegador as erro:
        resposta = {"ok": False, "detalhe": str(erro)}
    except Exception as erro:
        registrar_causa("pedido", erro)
        resposta = {"ok": False, "detalhe": "Não consegui fazer isso no navegador."}
    if player is not None:
        with contextlib.suppress(Exception):
            player.write_log(f"SYS: {resposta['detalhe']}"[:120])
    return json.dumps(resposta, ensure_ascii=False)


def usar(parametros: dict) -> str:
    return ferramenta(parametros)


def _atender(pedido: dict) -> dict:
    acao = pedido["action"]
    if acao in ACOES:
        return _mexer(acao, pedido)
    fazer = {"go_to": _abrir, "search": _abrir, "new_tab": _abrir, "switch": _trocar,
             "list_browsers": _listar, "close": _fechar, "close_all": _fechar_todas}.get(acao)
    if fazer is None:
        raise ErroDoNavegador("Não entendi o que fazer no navegador." if ACOES else
                              da_completa("Clicar, escrever e ler dentro das páginas"))
    return fazer(pedido)


# ---------------------------------------------------------------- entender o pedido
def _entender(bruto) -> dict:
    """Todos os parâmetros com tipo certo e valor padrão: o que veio trocado ou vazio não derruba nada."""
    p = bruto if isinstance(bruto, dict) else {}
    curtos = {nome: _texto(p.get(nome)).strip() for nome in
              ("action", "browser", "target", "url", "query", "engine", "selector", "description", "key", "path")}
    quanto = abs(_inteiro(p.get("amount")))
    return {
        **curtos,
        "action": curtos["action"].lower(),
        "browser": "" if curtos["browser"].lower() in ("default", "padrão", "padrao") else curtos["browser"],
        "key": curtos["key"] or "Enter",
        "text": _texto(p.get("text")),
        "fields": _campos(p.get("fields")),
        "direction": "up" if _texto(p.get("direction")).strip().lower() == "up" else "down",
        "amount": min(quanto, _ROLAGEM_MAXIMA) or 500,
        "incognito": _sim(p.get("incognito"), padrao=False),
        "clear_first": _sim(p.get("clear_first"), padrao=True),
    }


def _texto(valor) -> str:
    return "" if valor is None or isinstance(valor, (dict, list)) else str(valor)


def _inteiro(valor) -> int:
    try:
        return int(float(valor))
    except (TypeError, ValueError, OverflowError):
        return 0


def _sim(valor, padrao: bool) -> bool:
    if isinstance(valor, str):
        dito = valor.strip().lower()
        if dito in ("true", "sim", "yes", "1"):
            return True
        return False if dito in ("false", "não", "nao", "no", "0") else padrao
    return bool(valor) if isinstance(valor, (bool, int, float)) else padrao


def _campos(valor) -> list[dict]:
    """Aceita a lista declarada, um campo só e o dicionário simples {seletor: valor}."""
    if isinstance(valor, dict):
        valor = [valor] if "selector" in valor else [{"selector": s, "value": v} for s, v in valor.items()]
    itens = [item for item in valor if isinstance(item, dict)] if isinstance(valor, list) else []
    return [{"selector": seletor, "value": _texto(item.get("value"))}
            for item in itens if (seletor := _texto(item.get("selector")).strip())]


# ---------------------------------------------------------------- abrir
def _abrir(pedido: dict) -> dict:
    acao, motor = pedido["action"], ""
    if acao == "search":
        if not pedido["query"]:
            raise ErroDoNavegador("O que você quer pesquisar?")
        motor, endereco = pesquisa(pedido["query"], pedido["engine"])
    else:
        endereco = completar(pedido["url"])
    o_que = f"a pesquisa no {motor}" if motor else site(endereco) if endereco else ""

    janela = None
    if not pedido["incognito"] and (endereco or acao == "new_tab"):
        janela = _estado.em_curso(_nome_dito(pedido["browser"]))
    if janela is None:
        return _abrir_na_da_pessoa(pedido, endereco, o_que)
    return _abrir_na_controlada(janela, endereco, o_que, aba_nova=acao == "new_tab")


def _nome_dito(dito: str) -> str:
    """O id, ou o próprio texto quando não é um navegador conhecido (que não tem janela, mas foi dito)."""
    return instalados.identificar(dito) or dito


def _abrir_na_controlada(janela: Janela, endereco: str, o_que: str, aba_nova: bool) -> dict:
    async def trabalho(janela: Janela, prazo: Prazo) -> dict:
        _estado.usou(janela)
        if aba_nova:
            await janela.abrir_aba(endereco, prazo)
        else:
            await janela.ir(endereco, prazo)
        _estado.pegar_lembrado()   # a página em uso agora é esta
        onde = f"na janela do {instalados.falado(janela.nome)} que eu controlo"
        return {"url": janela.endereco, "detalhe": janela.com_avisos(f"Abri {o_que or 'uma aba vazia'} {onde}.")}
    return _na_janela(janela, trabalho)


def _abrir_na_da_pessoa(pedido: dict, endereco: str, o_que: str) -> dict:
    anonima = pedido["incognito"]
    escolhido = pedido["browser"] or _estado.preferido
    abertura = instalados.abrir(escolhido, endereco, anonima)
    if endereco and not anonima:
        with _estado.trava:
            _estado.lembrado = endereco
    nome = abertura.navegador
    onde = f"no {instalados.falado(nome)}" if nome else "no seu navegador"
    if not o_que:
        frase = f"Abri uma janela anônima {onde}." if anonima else f"Abri a janela {onde}."
    else:
        frase = f"Abri {o_que} {onde}{', em janela anônima' if anonima else ''}."
    if abertura.faltou:
        frase = f"Não achei o {_falado(escolhido)} neste computador. {frase}"
    return {"ok": True, **({"navegador": nome} if nome else {}), "janela": "usuario",
            **({"url": endereco} if endereco else {}), "detalhe": frase}


def _falado(dito: str) -> str:
    return instalados.falado(instalados.identificar(dito)) or dito[:40]


# ---------------------------------------------------------------- mexer na página
def _mexer(acao: str, pedido: dict) -> dict:
    pergunta = _o_que_falta(acao, pedido)
    if pergunta:
        raise ErroDoNavegador(pergunta)
    if acao == "screenshot":
        pedido["destino"] = _destino_da_foto(pedido["path"])
    fazer, mexe, exige_janela = ACOES[acao]

    citado, programa = _quem_atende(pedido["browser"])
    janela, nasceu = _janela_do(programa, citado, abrir=not exige_janela)
    if janela is None:
        if exige_janela:
            raise ErroDoNavegador("Só mexo na janela que eu mesmo abro, e não há nenhuma aberta. A sua eu não alcanço.")
        raise ErroDoNavegador("A sua janela eu não enxergo, e ainda não abri nenhuma página para mexer. "
                              "Em qual site você quer que eu faça isso?")
    with _estado.trava:
        _estado.ultima_acao = _agora()

    async def trabalho(janela: Janela, prazo: Prazo) -> dict:
        _estado.usou(janela)
        if acao == "close_tab":
            _estado.pegar_lembrado()   # não se vai a um site só para fechá-lo
        else:
            await _levar_ao_lembrado(janela, prazo)
        return await janela.agir(fazer, pedido, prazo, mexe)

    resposta = _na_janela(janela, trabalho)
    if resposta["ok"] and citado != janela.nome and (pedido["browser"] or nasceu):
        resposta["detalhe"] += _outro_no_lugar(citado, janela.nome)
    if acao == "close_tab" and not janela.aberta:
        _estado.esquecer(janela)
    return resposta


def _o_que_falta(acao: str, pedido: dict) -> str:
    """A pergunta a fazer quando o pedido veio incompleto; antes disso nada é aberto."""
    if acao == "click" and not (pedido["text"].strip() or pedido["selector"]):
        return "Em que eu devo clicar?"
    if acao == "smart_click" and not pedido["description"]:
        return "Em que eu devo clicar?"
    if acao == "smart_type" and not pedido["description"]:
        return "Em qual campo eu devo escrever?"
    if acao in ("type", "smart_type") and not pedido["text"]:
        return "O que eu devo escrever?"
    if acao == "fill_form" and not pedido["fields"]:
        return "Quais campos eu preencho, e com o quê?"
    return ""


def _quem_atende(dito: str) -> tuple[str, instalados.Programa]:
    """O navegador que a pessoa citou ou usa, e o programa que vai atender por ele na janela controlada."""
    with _estado.trava:
        em_uso = _estado.em_uso()
        citado = _nome_dito(dito) or _estado.ativo or (em_uso.nome if em_uso else "") or _estado.preferido
        aberta = next((j for j in _estado.abertas() if j.nome == citado), None)
    if aberta:
        return citado, aberta.programa
    citado = citado or instalados.padrao().nome
    return citado, instalados.para_controlar(citado)


def _janela_do(programa: instalados.Programa, citado: str, abrir: bool) -> tuple[Janela | None, bool]:
    """A janela desse programa e se ela acabou de nascer. Sem página para mostrar, nenhuma nasce."""
    with _estado.trava:
        atual = _estado.janelas.get(programa.nome)
        nasce = atual is None or not atual.aberta
        if nasce:
            if not (abrir and (_estado.lembrado or (atual and atual.endereco_final))):
                return None, False
            atual = _nascer(programa, atual)
        atual.atendeu.add(citado)
        return atual, nasce


def _nascer(programa: instalados.Programa, anterior: Janela | None) -> Janela:
    janela = Janela(programa, anterior)
    _estado.janelas[programa.nome] = janela
    return janela


async def _levar_ao_lembrado(janela: Janela, prazo: Prazo) -> None:
    """Vai à página que a pessoa acabou de abrir na janela dela, ou à que estava aberta antes de ela fechar esta."""
    destino = _estado.pegar_lembrado() or janela.comeco
    if not destino:
        return
    chegou = False
    try:
        await janela.ir(destino, prazo)
        chegou = True
    finally:
        if not chegou:   # a próxima tentativa tem de ir para lá também, e não agir na página errada
            _estado.devolver_lembrado(destino)


def _na_janela(janela: Janela, trabalho) -> dict:
    base = {"ok": True, "navegador": janela.nome, "janela": "controlada"}
    try:
        return {**base, **janela.pedir(trabalho, ACAO_S)}
    except ErroDoNavegador as erro:
        return {**base, "ok": False, "detalhe": str(erro)}


def _outro_no_lugar(citado: str, atendeu: str) -> str:
    if not citado:
        return f" Usei o {instalados.falado(atendeu)}."
    motivo = ("eu não consigo comandar" if citado in instalados.SO_NA_JANELA_DA_PESSOA else "não achei aqui")
    return f" Usei o {instalados.falado(atendeu)}, porque o {_falado(citado)} {motivo}."


def _destino_da_foto(pedido: str) -> Path:
    mesa = plataforma.pasta_mesa()
    if not pedido:
        return mesa / f"pagina_{datetime.now():%Y%m%d_%H%M%S}.png"
    recusa = ErroDoNavegador("Só guardo a foto dentro da sua pasta pessoal, como PNG ou JPG.")
    try:
        alvo = Path(pedido)
        if alvo.parts[0] == "~":
            alvo = Path.home().joinpath(*alvo.parts[1:])
        alvo = (mesa / alvo).resolve()   # um caminho completo ganha da mesa
        dentro = [alvo.relative_to(raiz.resolve()) for raiz in (Path.home(), mesa)
                  if alvo.is_relative_to(raiz.resolve())]
    except (OSError, ValueError, IndexError, RuntimeError):
        raise recusa from None
    if not (dentro and dentro[0].parts) or any(parte.startswith(".") for parte in dentro[0].parts):
        raise recusa
    if not alvo.suffix:
        alvo = alvo.with_suffix(".png")
    if alvo.suffix.lower() not in _FOTOS:
        raise recusa
    return alvo


# ---------------------------------------------------------------- administrar as janelas
def _trocar(pedido: dict) -> dict:
    dito = pedido["browser"] or pedido["target"]
    if not dito:
        raise ErroDoNavegador("Para qual navegador você quer mudar?")
    nome = instalados.identificar(dito)
    if not instalados.achar(nome):
        raise ErroDoNavegador(f"Não achei o {_falado(dito)} neste computador; continuo com o de antes.")
    with _estado.trava:
        em_uso = _estado.em_uso()
        if em_uso is None or em_uso.nome != nome:
            _estado.ultima_acao = None   # o próximo "abre" vai para o navegador escolhido
        _estado.preferido = _estado.ativo = nome
    frase = f"A partir de agora uso o {instalados.falado(nome)}."
    if nome in instalados.SO_NA_JANELA_DA_PESSOA:
        frase += " Para mexer nas páginas continuo pelo Chrome."
    return {"ok": True, "navegador": nome, "detalhe": frase}


def _listar(_pedido: dict) -> dict:
    ativa = _estado.em_uso()
    abertos = [{"navegador": janela.nome, "ativo": janela is ativa} for janela in _estado.abertas()]
    frase = "Janelas que eu controlo: " + ", ".join(instalados.falado(a["navegador"]) for a in abertos) + "."
    return {"ok": True, "abertos": abertos,
            "detalhe": frase if abertos else "Não há nenhuma janela controlada por mim aberta."}


def _fechar(pedido: dict) -> dict:
    dito = _nome_dito(pedido["browser"])
    with _estado.trava:
        if not dito:
            janela = _estado.em_uso()
        else:
            abertas = _estado.abertas()
            janela = next((j for j in abertas if j.nome == dito), None) \
                or next((j for j in abertas if dito in j.atendeu), None)
            if _estado.ativo == dito:
                _estado.ativo = ""
        if _estado.preferido and _estado.preferido in (dito, janela.nome if janela else ""):
            _estado.preferido = ""
    if janela is None:
        de_qual = f" do {_falado(dito)}" if dito else ""
        return {"ok": True, "detalhe": f"Não há janela{de_qual} controlada por mim para fechar."}
    fechou = janela.fechar()
    _estado.esquecer(janela)
    nome = instalados.falado(janela.nome)
    return {"ok": fechou, "navegador": janela.nome,
            "detalhe": f"Fechei a janela do {nome} que eu controlava." if fechou
            else f"A janela do {nome} não quis fechar."}


def _fechar_todas(_pedido: dict) -> dict:
    abertas = _estado.abertas()
    if not abertas:
        return {"ok": True, "fechados": [], "detalhe": "Não há janela controlada por mim para fechar."}
    with ThreadPoolExecutor(len(abertas)) as ajudantes:
        saiu = list(ajudantes.map(Janela.fechar, abertas))
    for janela in abertas:
        _estado.esquecer(janela)
        if _estado.preferido == janela.nome:
            _estado.preferido = ""
    fechados = [janela.nome for janela, fechou in zip(abertas, saiu) if fechou]
    presas = [instalados.falado(janela.nome) for janela, fechou in zip(abertas, saiu) if not fechou]
    frase = f"Fechei: {', '.join(map(instalados.falado, fechados))}." if fechados else ""
    if presas:
        frase = f"{frase} Não quis fechar: {', '.join(presas)}.".strip()
    return {"ok": not presas, "fechados": fechados, "detalhe": frase}


# ---------------------------------------------------------------- para os outros módulos
def ler_pagina(endereco: str, limite: int = 12_000, espera: float = 10.0) -> str:
    """O texto de uma página, lido numa aba nova da janela controlada, que fica aberta. Levanta ErroDoNavegador.

    Não conta como trabalho em curso: depois de uma busca de voos, "abre o YouTube" vai para a janela da pessoa.
    """
    destino = completar(endereco)
    if not destino:
        raise ErroDoNavegador("Faltou o endereço da página.")
    citado, programa = _quem_atende("")
    with _estado.trava:
        janela = _estado.janelas.get(programa.nome)
        if janela is None or not janela.aberta:
            janela = _nascer(programa, janela)
        janela.atendeu.add(citado)

    async def trabalho(janela: Janela, prazo: Prazo) -> str:
        _estado.usou(janela)
        if janela.em_branco:
            await janela.ir(destino, prazo)
        else:
            await janela.abrir_aba(destino, prazo)
        _estado.pegar_lembrado()   # "clica no primeiro" passa a valer para esta página
        return (await janela.texto_sossegado(espera, prazo))[:limite]
    return janela.pedir(trabalho, LER_S)


def encerrar() -> None:
    """Fecha as janelas controladas quando o Jarvis sai. Nunca levanta nem passa de 3 s."""
    with contextlib.suppress(Exception):
        fim = time.monotonic() + ENCERRAR_S
        abertas = _estado.abertas()
        for janela in abertas:
            janela.mandar_fechar()
        for janela in abertas:
            janela.esperar_fim(max(0.0, fim - time.monotonic()))
