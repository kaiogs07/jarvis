"""Pedidos avulsos ao Gemini: perguntas com começo e fim, fora da conversa por voz.

Quem precisa de uma resposta diz o tipo de trabalho (RAPIDO, CAPAZ ou BUSCA) e o prazo; a escolha
do modelo é daqui. Cada nível tem uma fila: o primeiro que responde encerra, e o que falhou descansa
um tempo para não atrasar os pedidos seguintes. Se ninguém responde, volta None (ou o `padrao` de
quem chamou) e `ultima_falha()` diz o motivo; falar com o usuário é tarefa da ferramenta.

A conversa por voz usa daqui só o cliente, o nome do modelo e o aviso de que um modelo falhou.
Nada aqui grava arquivo, e o log nunca leva a chave, o pedido nem a resposta.
"""

from __future__ import annotations

import asyncio
import errno
import hashlib
import io
import json
import re
import socket
import sys
import threading
import time
from concurrent.futures import Future
from types import SimpleNamespace
from typing import NamedTuple

from jarvis.nucleo import preferencias, servico

RAPIDO = "rapido"   # poucas palavras, com alguém esperando
CAPAZ = "capaz"     # resposta comprida ou entrada grande
BUSCA = "busca"     # depende do que está na web agora

# Cada modelo é citado uma vez só: quando o Google aposentar um, troca-se aqui.
_LITE_35 = "gemini-3.5-flash-lite"
_LITE_31 = "gemini-3.1-flash-lite"
_LITE_25 = "gemini-2.5-flash-lite"
_LITE_ATUAL = "gemini-flash-lite-latest"
_FLASH_36 = "gemini-3.6-flash"
_FLASH_35 = "gemini-3.5-flash"
_FLASH_30 = "gemini-3-flash-preview"
_FLASH_25 = "gemini-2.5-flash"
_FLASH_ATUAL = "gemini-flash-latest"
_AO_VIVO = "(ao vivo)"   # o lugar da API ao vivo na fila; o nome de verdade é o da conversa

# Pela velocidade medida em dezembro de 2026. A API ao vivo vem em segundo porque tem cota própria: na conta
# gratuita, é ela que atende quando a do primeiro acaba. Fica fora da busca por não trazer as fontes.
_FILAS = {
    RAPIDO: (_LITE_35, _AO_VIVO, _LITE_25, _LITE_31, _LITE_ATUAL, _FLASH_25, _FLASH_35, _FLASH_36, _FLASH_30),
    CAPAZ: (_LITE_35, _AO_VIVO, _FLASH_25, _FLASH_35, _LITE_25, _LITE_31, _FLASH_36, _FLASH_30, _FLASH_ATUAL),
    BUSCA: (_LITE_35, _FLASH_25, _FLASH_35, _LITE_25, _FLASH_ATUAL),
}
_RESERVAS_DA_VOZ = ("models/gemini-3.1-flash-live-preview", "models/gemini-2.5-flash-native-audio-preview-12-2025")

PRAZO_MINIMO_MS = 10_000   # a API recusa prazo menor
_FOLGA_MS = 30_000         # quanto a fila pode passar do prazo de uma tentativa
_MINUTO, _HORA = 60, 3600

_agora = time.monotonic
_trava = threading.Lock()
_desta_thread = threading.local()


def _avisar(recado: str) -> None:
    try:
        print(f"[IA] {recado}")
    except (OSError, ValueError):
        pass   # console em cp1252 ou já fechado: o pedido vale mais que o registro


# ---------------------------------------------------------------- o que cada falha provoca
class _Caso(NamedTuple):
    motivo: str         # o que ultima_falha() devolve
    frase: str          # como aparece no log
    descanso: int = 0   # segundos fora da fila
    basta: int = 0      # quantas iguais encerram a fila; 0 = segue até o fim


# Do que mais ajuda o usuário a resolver ao que menos ajuda: é a ordem que escolhe o motivo final.
_CASOS = {
    "chave_invalida": _Caso("chave_recusada", "a chave foi recusada", basta=1),
    "sem_permissao": _Caso("chave_recusada", "a chave não tem permissão", 5 * _MINUTO, basta=2),
    "sem_internet": _Caso("sem_internet", "sem conexão com a internet", basta=2),
    "cota": _Caso("cota", "cota esgotada", 5 * _MINUTO),
    "prazo": _Caso("prazo", "o prazo acabou", 5 * _MINUTO),
    "indisponivel": _Caso("indisponivel", "ocupado ou fora do ar", 30 * _MINUTO),
    "modelo": _Caso("modelo", "não existe ou não atende este pedido", 6 * _HORA),
    "pedido": _Caso("pedido", "recusou o pedido", basta=3),
    "vazio": _Caso("vazio", "respondeu sem texto"),
    "sem_pacote": _Caso("outro", "falta instalar o pacote google-genai", basta=1),
    "outro": _Caso("outro", "falhou"),
}
_POR_UTILIDADE = list(_CASOS)

_POR_CODIGO = {400: "pedido", 401: "chave_invalida", 403: "sem_permissao", 404: "modelo", 429: "cota",
               503: "indisponivel", 504: "indisponivel"}
_POR_STATUS = {"INVALID_ARGUMENT": "pedido", "UNAUTHENTICATED": "chave_invalida", "PERMISSION_DENIED": "sem_permissao",
               "NOT_FOUND": "modelo", "RESOURCE_EXHAUSTED": "cota", "UNAVAILABLE": "indisponivel",
               "DEADLINE_EXCEEDED": "indisponivel"}
_REDE_FORA = {errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN, errno.ECONNREFUSED}


def _numero(codigo: int) -> str:
    """Só o número solto: dentro de um projeto, tamanho ou identificador ele não quer dizer nada."""
    return rf"(?<![\w./-]){codigo}(?![\w/-]|\.\d)"


_CHAVE_RUIM = re.compile(r"api[ _]key[ _](?:not[ _](?:valid|found)|invalid|expired)|invalid api key", re.I)
# Último recurso, quando o erro chega sem código HTTP. "API key not found" tem de cair na chave, não no modelo.
_PISTAS = [(caso, re.compile(pista, re.I)) for caso, pista in (
    ("cota", rf"\bquotas?\b|RESOURCE_EXHAUSTED|{_numero(429)}"),
    ("chave_invalida", rf"{_CHAVE_RUIM.pattern}|UNAUTHENTICATED|{_numero(401)}"),
    ("sem_permissao", rf"PERMISSION_DENIED|does not have permission|{_numero(403)}"),
    ("modelo", rf"\bnot found\b|NOT_FOUND|\bis not supported for (?!this model)|{_numero(404)}"),
    ("indisponivel", rf"\bunavailable\b|DEADLINE_EXCEEDED|deadline expired|{_numero(503)}|{_numero(504)}"),
    ("prazo", r"\btimed? ?out\b"),
    ("sem_internet", r"getaddrinfo failed|name or service not known|nodename nor servname|name resolution"
                     r"|network is unreachable|no route to host|connection refused|connect call failed"
                     r"|connection attempts failed"),
    ("pedido", rf"INVALID_ARGUMENT|{_numero(400)}|{_numero(1007)}"),
)]


def _codigo_de(erro) -> int:
    """Código HTTP ou de fechamento do WebSocket; 0 se o erro não traz nenhum."""
    if isinstance(erro, str):
        no_comeco = re.match(r"\s*([45]\d\d|1\d{3})\b", erro)
        return int(no_comeco[1]) if no_comeco else 0
    # A biblioteca de WebSocket guarda o fechamento em `rcvd` e a recusa da conexão em `response`.
    fontes = ((getattr(erro, "rcvd", None), "code"),) if hasattr(erro, "rcvd") else (
        (erro, "code"), (getattr(erro, "response", None), "status_code"))
    for fonte, campo in fontes:
        valor = getattr(fonte, campo, None)
        if isinstance(valor, int):
            return int(valor)
    return 0


def _pelo_tipo(erro) -> str:
    if any("Timeout" in classe.__name__ for classe in type(erro).__mro__):
        return "prazo"
    causa = erro
    while causa is not None:
        if isinstance(causa, socket.gaierror) or getattr(causa, "errno", None) in _REDE_FORA:
            return "sem_internet"
        causa = causa.__cause__
    return ""


def _pelo_texto(texto: str, codigo: int) -> str:
    for caso, pista in _PISTAS:
        if pista.search(texto):
            return caso
    # Sem código nenhum, a frase curta também acusa o modelo. Falando de um campo do pedido, não.
    if not codigo and re.search(r"\bis not supported\b(?! for this model)", texto, re.I):
        return "modelo"
    return "outro"


def _diagnosticar(erro) -> str:
    """Qual dos _CASOS explica o erro, que pode ser exceção, grupo de exceções ou texto."""
    embrulhados = getattr(erro, "exceptions", None)
    if embrulhados:
        return min(map(_diagnosticar, embrulhados), key=_POR_UTILIDADE.index)
    if isinstance(erro, ImportError):
        return "sem_pacote"
    texto, codigo = str(erro), _codigo_de(erro)
    oficial = _POR_CODIGO.get(codigo) or _POR_STATUS.get(str(getattr(erro, "status", "")))
    if oficial == "pedido" and _CHAVE_RUIM.search(texto):
        return "chave_invalida"
    if oficial or 100 <= codigo < 600:
        return oficial or "outro"
    tipo = _pelo_tipo(erro) if isinstance(erro, BaseException) else ""
    return tipo or _pelo_texto(texto, codigo)


def _detalhe(erro, chave: str) -> str:
    """A mensagem do servidor pronta para o log: sem chave, numa linha só e curta."""
    texto = str(getattr(erro, "message", None) or erro or "") or type(erro).__name__
    if chave:
        texto = texto.replace(chave, "[chave]")
    texto = re.sub(r"AIza[\w-]{8,}|AQ\.[\w.-]{8,}", "[chave]", texto)
    return " ".join(texto.split())[:140]


# ---------------------------------------------------------------- descanso dos modelos
# (marca da chave, uso, modelo) -> quando volta. O uso separa quem tem cota ou consequência própria:
# um pedido avulso que falha não pode trocar a voz do Jarvis.
_descansos: dict[tuple[str, str, str], float] = {}
_TEXTO, _AVULSO, _CONVERSA = "texto", "avulso", "conversa"


def _marca(chave: str) -> str:
    # O serviço entra na marca: a recusa da Vertex não vale para a mesma chave no Gemini.
    lugar = "vertex:" if e_chave_vertex(chave) else ""
    return hashlib.sha256((lugar + chave).encode("utf-8", "replace")).hexdigest()[:12]


def _descansar(chave: str, uso: str, modelo: str, segundos: int) -> None:
    with _trava:
        _descansos[_marca(chave), uso, modelo] = _agora() + segundos


def _descansa(chave: str, uso: str, modelo: str) -> bool:
    with _trava:
        return _descansos.get((_marca(chave), uso, modelo), 0.0) > _agora()


def _duracao(segundos: int) -> str:
    return f"{segundos // _HORA} h" if segundos >= _HORA else f"{segundos // _MINUTO} min"


# ---------------------------------------------------------------- chave, cliente e nome do modelo
_VERTEX_GLOBAL = "https://aiplatform.googleapis.com/"
_REGIAO_PADRAO = "us-central1"


def chave_api(reler: bool = False) -> str:
    """A chave em uso agora. É lida do disco a cada consulta, então `reler` não muda nada."""
    return preferencias.chave_gemini().strip()


def _esta_ou_a_ativa(chave: str) -> str:
    return (chave or "").strip() or chave_api()


def e_chave_vertex(chave: str = "") -> bool:
    return servico.e_vertex(_esta_ou_a_ativa(chave))


def _sem_prefixo(modelo: str) -> str:
    return str(modelo or "").strip().removeprefix("vertex:").removeprefix("models/")


def nome_no_destino(modelo: str, chave: str = "") -> str:
    """O nome como a conta dona da chave espera: a Vertex não aceita `models/`."""
    if e_chave_vertex(chave):
        return _sem_prefixo(modelo)
    return str(modelo or "").strip().removeprefix("vertex:")


def _endereco_regional() -> str:
    # A região entra no endereço que recebe a chave: só passa o que tem cara de região. "global" cai no
    # padrão porque os modelos de voz não atendem lá; quem precisa do global manda base_url.
    regiao = str(preferencias.obter("vertex_location") or "").strip().lower()
    if not re.fullmatch(r"[a-z]+-[a-z]+\d{1,2}", regiao):
        regiao = _REGIAO_PADRAO
    return f"https://{regiao}-aiplatform.googleapis.com/"


def novo_cliente(chave: str = "", prazo_ms: int | None = None, http_options=None):
    """Cliente do SDK para a chave dada ou a configurada. Sem `prazo_ms` não há limite de tempo.

    Quem cria guarda a referência enquanto usa: o Python recolhe cliente sem dono e derruba o pedido.
    """
    chave = _esta_ou_a_ativa(chave)
    if not chave:
        raise RuntimeError("Falta a chave do Gemini. Ela é gravada nos ajustes do Jarvis.")
    from google import genai
    vertex = e_chave_vertex(chave)
    opcoes = _preenchidos(http_options)
    if prazo_ms is not None:
        opcoes["timeout"] = max(int(prazo_ms), PRAZO_MINIMO_MS)
    if vertex:
        opcoes.pop("api_version", None)   # v1alpha e v1beta são versões do AI Studio
        opcoes["base_url"] = opcoes.get("base_url") or _endereco_regional()
    return genai.Client(api_key=chave, vertexai=vertex, http_options=opcoes or None)


# ---------------------------------------------------------------- o que vem no pedido
def _e_um(coisa, modulo: str, classe: str) -> bool:
    """isinstance sem importar o pacote: se o objeto existe, quem o criou já carregou o módulo."""
    return isinstance(coisa, getattr(sys.modules.get(modulo), classe, ()))


def _preenchidos(coisa) -> dict:
    """Cópia rasa dos campos com valor, de um dicionário ou de um objeto do SDK; vazia para o resto."""
    if isinstance(coisa, dict):
        pares = coisa.items()
    else:
        pares = coisa if _e_um(coisa, "pydantic", "BaseModel") else ()
    return {campo: valor for campo, valor in pares if valor is not None}


def _parte(item) -> dict | None:
    """Texto ou imagem em bytes no formato da API; None para qualquer outra coisa."""
    if isinstance(item, str):
        return {"text": item}
    campos = _preenchidos(item)
    if campos.keys() == {"text"} and isinstance(campos["text"], str):
        return campos
    if campos.keys() == {"inline_data"}:
        dados = _preenchidos(campos["inline_data"])
        if dados.get("data") and str(dados.get("mime_type") or "").lower().startswith("image/"):
            return {"inline_data": {"data": dados["data"], "mime_type": dados["mime_type"]}}
    return None


def _em_branco(item) -> bool:
    if item is None or (isinstance(item, dict) and not item):
        return True
    parte = _parte(item)
    return parte is not None and "text" in parte and not parte["text"].strip()


def _aproveitaveis(conteudo) -> list:
    itens = conteudo if isinstance(conteudo, (list, tuple)) else [conteudo]
    return [item for item in itens if not _em_branco(item)]


class _PedidoFalado(NamedTuple):
    partes: list      # dicionários da API ou imagens do Pillow, na ordem de quem pediu
    instrucao: str


_INSTRUCAO_FALADA = (
    "Quem lê a sua resposta é um programa, pela transcrição do que você disser. Diga somente o resultado "
    "pedido: nada de saudação, explicação, comentário ou oferta de ajuda, e não repita a pergunta. Se o pedido "
    "for JSON, a resposta inteira é o JSON, válido, com aspas duplas. Se for uma palavra ou um número, é só "
    "isso. Nomes de arquivo, endereços, datas e códigos saem idênticos aos que você recebeu, letra por letra."
)
# Campos que a sessão cumpre ou que não mudam o sentido da resposta. Com qualquer outro, ela não serve.
_CONFIG_FALADA = {"system_instruction", "response_modalities", "response_mime_type", "temperature", "top_p", "top_k",
                  "seed", "max_output_tokens", "thinking_config", "safety_settings", "automatic_function_calling"}


def _textos(valor) -> list[str] | None:
    """Os textos de uma instrução de sistema em qualquer formato aceito; None se há algo que não é texto."""
    if isinstance(valor, (list, tuple)):
        grupos = [_textos(item) for item in valor]
        return None if None in grupos else [texto for grupo in grupos for texto in grupo]
    partes = _preenchidos(valor).get("parts")
    if partes is not None:
        return _textos(partes)
    texto = (_parte(valor) or {}).get("text")
    return None if texto is None else [texto]


def _para_falar(itens: list, config) -> _PedidoFalado | None:
    """O pedido como a API ao vivo entende; None se alguma parte dele ficaria de fora."""
    if not (config is None or isinstance(config, dict) or _e_um(config, "pydantic", "BaseModel")):
        return None
    campos = {nome: valor for nome, valor in _preenchidos(config).items() if valor not in ("", [], {})}
    modalidades = {str(getattr(m, "value", m)).upper() for m in campos.get("response_modalities", ())}
    instrucao = _textos(campos.get("system_instruction", []))
    if campos.keys() - _CONFIG_FALADA or modalidades - {"TEXT"} or instrucao is None:
        return None
    partes = [item if _e_um(item, "PIL.Image", "Image") else _parte(item) for item in itens]
    return None if None in partes else _PedidoFalado(partes, "\n\n".join([_INSTRUCAO_FALADA, *instrucao]))


def _embutir(imagem) -> dict:
    """Imagem do Pillow como PNG; foto grande vai em JPEG, que pesa uma fração."""
    saida = io.BytesIO()
    if imagem.width * imagem.height > 1_500_000 and imagem.mode in ("RGB", "L", "CMYK", "YCbCr"):
        mime = "image/jpeg"
        imagem.convert("RGB").save(saida, "JPEG", quality=90)
    else:
        mime = "image/png"
        if imagem.mode not in ("1", "L", "LA", "P", "RGB", "RGBA", "I;16"):
            imagem = imagem.convert("RGB")
        imagem.save(saida, "PNG")
    return {"inline_data": {"data": saida.getvalue(), "mime_type": mime}}


# ---------------------------------------------------------------- um pedido por REST
_enderecos: dict[str, str] = {}   # Vertex: modelo -> "global" ou "região", o que respondeu por último


def _gerar(modelo: str, itens: list, config, chave: str, prazo_ms: int, http_options=None):
    cliente = novo_cliente(chave=chave, prazo_ms=prazo_ms, http_options=http_options)
    return cliente.models.generate_content(model=nome_no_destino(modelo, chave), contents=itens, config=config)


def _pedir_escrito(modelo: str, itens: list, config, chave: str, prazo_ms: int):
    if not e_chave_vertex(chave):
        return _gerar(modelo, itens, config, chave, prazo_ms)
    # Na Vertex, a família 2.5 mora nas regiões e os modelos novos, no endereço global. Quem não está
    # num lugar pode estar no outro: só o segundo 404 diz que o modelo não existe.
    with _trava:
        primeiro = _enderecos.get(modelo) or ("região" if modelo.startswith("gemini-2.5") else "global")
    limite = _agora() + prazo_ms / 1000
    for lugar in (primeiro, "global" if primeiro == "região" else "região"):
        opcoes = {"base_url": _VERTEX_GLOBAL} if lugar == "global" else None
        resta = max(int((limite - _agora()) * 1000), PRAZO_MINIMO_MS)
        try:
            resposta = _gerar(modelo, itens, config, chave, min(prazo_ms, resta), opcoes)
        except Exception as erro:
            if lugar == primeiro and _diagnosticar(erro) == "modelo":
                continue
            raise
        with _trava:
            _enderecos[modelo] = lugar
        return resposta


# ---------------------------------------------------------------- um pedido pela API ao vivo
_vagas = threading.BoundedSemaphore(3)   # a conta limita as sessões abertas, e a conversa precisa de uma
_ESPERA_VAGA_S = 3.0
_SOBRA_S = 1.5       # a transcrição pode terminar depois do aviso de fim do turno
_FECHAMENTO_S = 0.5


class _SemVaga(Exception):
    pass


class _Ouvido:
    """O que a sessão já mandou: a transcrição, na ordem de chegada, e o consumo mais recente."""

    def __init__(self):
        self.pedacos: list[str] = []
        self.uso = None
        self.turno_acabou = False
        self.nada_mais_vem = False

    def receber(self, mensagem) -> None:
        self.uso = getattr(mensagem, "usage_metadata", None) or self.uso
        conteudo = getattr(mensagem, "server_content", None)
        if getattr(mensagem, "go_away", None) or getattr(conteudo, "interrupted", None):
            raise ConnectionError("a sessão foi interrompida antes do fim da resposta")
        transcricao = getattr(conteudo, "output_transcription", None)
        if transcricao is not None:
            self.pedacos.append(getattr(transcricao, "text", None) or "")
            self.nada_mais_vem = bool(getattr(transcricao, "finished", None))
        if getattr(conteudo, "turn_complete", None):
            self.turno_acabou = True

    def resposta(self) -> SimpleNamespace:
        return SimpleNamespace(text="".join(self.pedacos).strip(), usage_metadata=self.uso, candidates=None)


async def _mensagens(sessao):
    """Tudo o que a sessão mandar. O receive() do SDK para a cada fim de turno; aqui ele recomeça."""
    chegou = True
    while chegou:
        chegou = False
        async for mensagem in sessao.receive():
            chegou = True
            yield mensagem


async def _ouvir(sessao, ouvido: _Ouvido, limite: float) -> None:
    mensagens = _mensagens(sessao)
    async for mensagem in mensagens:
        ouvido.receber(mensagem)
        if ouvido.turno_acabou:
            break
    else:
        raise ConnectionError("a sessão fechou antes do fim da resposta")

    async def sobra():
        async for mensagem in mensagens:
            ouvido.receber(mensagem)
            if ouvido.nada_mais_vem:
                return

    if not ouvido.nada_mais_vem:
        # Um décimo de folga: o texto já está completo e não pode se perder no fim do prazo.
        espera = min(_SOBRA_S, limite - asyncio.get_running_loop().time() - 0.1)
        try:
            await asyncio.wait_for(sobra(), max(espera, 0))
        except Exception:
            pass   # o turno já tinha acabado: vale o que chegou


async def _conversar(modelo: str, partes: list, instrucao: str, chave: str, prazo_s: float,
                     ouvido: _Ouvido, entrega: Future) -> None:
    limite = asyncio.get_running_loop().time() + prazo_s
    cliente = novo_cliente(chave=chave, http_options={"api_version": "v1beta"})
    # Estes modelos só respondem em áudio; o que interessa é a transcrição do que dizem.
    config = {"response_modalities": ["AUDIO"], "output_audio_transcription": {}, "system_instruction": instrucao}
    async with cliente.aio.live.connect(model=nome_no_destino(modelo, chave), config=config) as sessao:
        await sessao.send_client_content(turns={"role": "user", "parts": partes}, turn_complete=True)
        await _ouvir(sessao, ouvido, limite)
        entrega.set_result(ouvido.resposta())


def _pedir_falado(modelo: str, pedido: _PedidoFalado, chave: str, prazo_ms: int) -> SimpleNamespace:
    """Abre uma sessão só para este pedido. Laço e thread próprios: quem chama pode já ter um laço rodando."""
    limite = _agora() + prazo_ms / 1000
    partes = [parte if isinstance(parte, dict) else _embutir(parte) for parte in pedido.partes]
    if not _vagas.acquire(timeout=_ESPERA_VAGA_S):
        raise _SemVaga
    prazo_s = max(limite - _agora(), 0)
    ouvido, entrega, fechou = _Ouvido(), Future(), threading.Event()

    def sessao() -> None:
        try:
            asyncio.run(asyncio.wait_for(
                _conversar(modelo, partes, pedido.instrucao, chave, prazo_s, ouvido, entrega), prazo_s))
        except Exception as erro:
            if not entrega.done():
                entrega.set_exception(erro)
        finally:
            _vagas.release()   # só agora: até aqui a sessão ainda contava no limite da conta
            fechou.set()

    threading.Thread(target=sessao, name="ia-ao-vivo", daemon=True).start()
    try:
        resposta = entrega.result(timeout=prazo_s)
    except Exception:
        if ouvido.uso is not None:   # a resposta se perdeu, mas foi cobrada
            anotar_uso(_sem_prefixo(modelo), ouvido.resposta())
        raise
    fechou.wait(_FECHAMENTO_S)   # quem perguntar em seguida já encontra a vaga
    return resposta


# ---------------------------------------------------------------- a fila de modelos
class _Vez(NamedTuple):
    modelo: str
    uso: str


def _fila(nivel: str, chave: str, falado: bool) -> list[_Vez]:
    """Quem tentar, na ordem, sem os que descansam. Se todos descansam, vão todos."""
    if nivel in _FILAS:
        nomes = _FILAS[nivel]
    else:
        pedido = _sem_prefixo(nivel)
        nomes = (pedido, *(nome for nome in _FILAS[CAPAZ] if nome != pedido))
    todos = [_Vez(modelo_ao_vivo(), _AVULSO) if nome == _AO_VIVO else _Vez(nome, _TEXTO)
             for nome in nomes if falado or nome != _AO_VIVO]
    acordados = [vez for vez in todos if not _descansa(chave, vez.uso, vez.modelo)
                 and not (nivel == BUSCA and _descansa(chave, BUSCA, vez.modelo))]
    return acordados or todos


def _registrar_falha(vez: _Vez, nivel: str, caso: str, erro, chave: str) -> None:
    descanso = _CASOS[caso].descanso
    if descanso:
        # A busca do Google tem cota própria: esgotada, o modelo segue servindo aos outros níveis.
        uso = BUSCA if nivel == BUSCA and caso == "cota" else vez.uso
        _descansar(chave, uso, vez.modelo, descanso)
    recado = f"{_sem_prefixo(vez.modelo)}: {_CASOS[caso].frase}"
    if descanso:
        recado += f", descansa {_duracao(descanso)}"
    _avisar(recado + (f" ({_detalhe(erro, chave)})" if erro is not None else ""))


def _insistir_e_inutil(casos: list[str]) -> bool:
    ultimo = casos[-1]
    # A rede pode piscar: só conta como fora se falhou duas vezes seguidas.
    olhar = casos[-2:] if ultimo == "sem_internet" else casos
    return 0 < _CASOS[ultimo].basta <= olhar.count(ultimo)


def ultima_falha() -> str:
    """Por que o último `chamar` desta thread não deu em nada; vazio se deu certo."""
    return getattr(_desta_thread, "motivo", "")


def _desistir(motivo: str, recado: str = "") -> None:
    _desta_thread.motivo = motivo
    if recado:
        _avisar(recado)


def _texto_de(resposta) -> str:
    return str(getattr(resposta, "text", None) or "").strip()


def chamar(conteudo, nivel: str = RAPIDO, config=None, prazo_ms: int = PRAZO_MINIMO_MS, chave: str = "", *,
           prazo_total_ms: int | None = None, ao_vivo: bool = True):
    """A resposta do primeiro modelo que atender, ou None. Bloqueia: fora da interface e do laço da voz.

    `nivel` também aceita o nome de um modelo, que é tentado antes da fila CAPAZ. `prazo_ms` vale para cada
    tentativa e `prazo_total_ms` para a soma. Quem precisa de `.candidates` passa `ao_vivo=False`.
    """
    # A chave pode ser trocada no painel durante o pedido: ele termina com a que começou.
    chave = _esta_ou_a_ativa(chave)
    if not chave:
        return _desistir("sem_chave", "nenhuma chave do Gemini configurada")
    itens = _aproveitaveis(conteudo)
    if not itens:
        return _desistir("pedido", "o pedido chegou vazio")

    prazo_ms = max(int(prazo_ms or 0), PRAZO_MINIMO_MS)
    fim = _agora() + (prazo_ms + _FOLGA_MS if prazo_total_ms is None else prazo_total_ms) / 1000
    falado = _para_falar(itens, config) if ao_vivo and nivel != BUSCA else None
    casos: list[str] = []
    for vez in _fila(nivel, chave, falado is not None):
        resta = int((fim - _agora()) * 1000)
        if casos and resta < PRAZO_MINIMO_MS:
            casos.append("prazo")
            _avisar("o tempo total acabou antes de outro modelo responder")
            break
        tentativa = max(min(prazo_ms, resta), PRAZO_MINIMO_MS)
        falha = None
        try:
            if vez.uso == _AVULSO:
                resposta = _pedir_falado(vez.modelo, falado, chave, tentativa)
            else:
                resposta = _pedir_escrito(vez.modelo, itens, config, chave, tentativa)
        except _SemVaga:
            _avisar(f"{_sem_prefixo(vez.modelo)}: sem vaga para outra sessão ao vivo, passa ao próximo")
            continue
        except Exception as erro:
            caso, falha = _diagnosticar(erro), erro
        else:
            anotar_uso(_sem_prefixo(vez.modelo), resposta)
            if _texto_de(resposta):
                _desta_thread.motivo = ""
                return resposta
            caso = "vazio"
        _registrar_falha(vez, nivel, caso, falha, chave)
        casos.append(caso)
        if _insistir_e_inutil(casos):
            break
    return _desistir(_CASOS[min(casos, key=_POR_UTILIDADE.index)].motivo if casos else "outro")


def so_deste(modelo: str, conteudo: list, config, prazo_ms: int, chave: str) -> str:
    """O texto deste modelo e de nenhum outro. A falha sobe para quem chamou, que a explica com `motivo`."""
    resposta = _pedir_escrito(_sem_prefixo(modelo), conteudo, config, chave, max(prazo_ms, PRAZO_MINIMO_MS))
    anotar_uso(_sem_prefixo(modelo), resposta)
    return _texto_de(resposta)


def motivo(erro: BaseException) -> str:
    """A falha nas palavras de `ultima_falha`."""
    return _CASOS[_diagnosticar(erro)].motivo


def texto(conteudo, nivel: str = RAPIDO, config=None, prazo_ms: int = PRAZO_MINIMO_MS, chave: str = "",
          padrao: str = "", **extras) -> str:
    """Só o texto da resposta; `padrao` se ninguém respondeu. `extras` são os opcionais de `chamar`."""
    return _texto_de(chamar(conteudo, nivel, config, prazo_ms, chave, **extras)) or padrao


# ---------------------------------------------------------------- JSON no meio da resposta
_JSON = json.JSONDecoder(strict=False)   # aceita quebra de linha dentro de texto, que os modelos mandam
_ABERTURA = re.compile(r'\{\s*["}]|\[\s*["{\[\]\d\-tfn]')   # chave ou colchete de JSON; {nome} não é
_PONTUACAO = re.compile(r'"(?:[^"\\]|\\.)*"?|[{}\[\]]', re.S)
_MAX_ABERTURAS = 200


def _fecha_em(texto: str, abre: int) -> int:
    """Posição logo depois do par do colchete ou chave em `abre`; -1 se ele nunca fecha."""
    fundo = 0
    for sinal in _PONTUACAO.finditer(texto, abre):
        if sinal[0] in ("{", "["):
            fundo += 1
        elif sinal[0] in ("}", "]"):
            fundo -= 1
            if not fundo:
                return sinal.end()
    return -1


def _maior_json(texto: str):
    """O maior objeto ou lista completo dentro do texto; None se não há, ou se a resposta veio cortada."""
    maior, tamanho, aqui = None, 0, 0
    for _ in range(_MAX_ABERTURAS):
        abertura = _ABERTURA.search(texto, aqui)
        if abertura is None:
            break
        inicio = abertura.start()
        try:
            valor, fim = _JSON.raw_decode(texto, inicio)
        except (ValueError, RecursionError) as erro:
            if abertura[0][-1] not in '"{[' and getattr(erro, "pos", 0) < len(texto):
                aqui = inicio + 1   # um [nota] ou [0, 10) de frase; o JSON ainda pode vir depois
                continue
            fim = _fecha_em(texto, inicio)
            if fim < 0:
                return None   # cortado: o que há dentro é um pedaço, não a resposta
        else:
            if fim - inicio > tamanho:
                maior, tamanho = valor, fim - inicio
        aqui = fim
    return maior


def _ler_json(texto: str):
    sem_cerca = re.sub(r"^```[\w-]*\s*|\s*```$", "", texto)
    for candidato in (texto, sem_cerca):
        try:
            return _JSON.decode(candidato)
        except (ValueError, RecursionError):
            continue
    return _maior_json(sem_cerca)


def em_json(conteudo, nivel: str = RAPIDO, config=None, prazo_ms: int = PRAZO_MINIMO_MS, chave: str = "",
            padrao=None, **extras):
    """O valor do JSON que o modelo respondeu; `padrao` se ninguém respondeu ou não havia JSON completo."""
    resposta = _texto_de(chamar(conteudo, nivel, config, prazo_ms, chave, **extras))
    if not resposta:
        return padrao
    valor = _ler_json(resposta)
    if valor is None:
        _avisar("a resposta não trouxe um JSON completo")
        return padrao
    return valor


# ---------------------------------------------------------------- o modelo da conversa por voz
def _chave_da_conversa() -> str:
    try:
        from jarvis.provedores import descobrir
        return descobrir.chave_da_voz() or chave_api()
    except Exception:
        return chave_api()


def _nome_da_conversa(modelo: str) -> str:
    curto = _sem_prefixo(modelo)
    return curto if not curto or curto.startswith("projects/") else f"models/{curto}"


def modelo_ao_vivo(preferido: str = "") -> str:
    """Com que modelo abrir a conversa agora: o escolhido ou, se ele descansa, a primeira reserva acordada."""
    if not preferido:
        try:
            from jarvis.provedores import descobrir
            preferido = descobrir.modelo_live()
        except Exception:
            preferido = ""
    # Sem completar com a lista da API: há modelos ao vivo que só transcrevem ou recusam a conversa.
    candidatos = [nome for nome in dict.fromkeys((_nome_da_conversa(preferido), *_RESERVAS_DA_VOZ)) if nome]
    chave = _chave_da_conversa()
    return next((nome for nome in candidatos if not _descansa(chave, _CONVERSA, nome)), candidatos[0])


def falhou_ao_vivo(modelo: str, erro) -> bool:
    """A conversa caiu com `erro` (exceção ou texto). True se o problema é o modelo e vale trocar já."""
    segundos = {"cota": 5 * _MINUTO, "modelo": 6 * _HORA, "sem_permissao": 6 * _HORA}.get(_diagnosticar(erro))
    if segundos is None:
        return False
    _descansar(_chave_da_conversa(), _CONVERSA, _nome_da_conversa(modelo), segundos)
    _avisar(f"{_sem_prefixo(modelo)} sai da conversa por {_duracao(segundos)}")
    return True


# ---------------------------------------------------------------- consumo
_contador = None


def ao_usar(funcao) -> None:
    """Quem recebe `(modelo, uso)` a cada resposta. É um só: o novo toma o lugar do anterior; None desliga."""
    global _contador
    with _trava:
        _contador = funcao


def anotar_uso(modelo: str, resposta) -> None:
    """Avisa o contador de uma resposta. `chamar`, `texto` e `em_json` já avisam das suas."""
    with _trava:
        contador = _contador
    if contador is None:
        return
    try:
        contador(str(modelo or ""), getattr(resposta, "usage_metadata", None))
    except Exception as erro:
        _avisar(f"o contador de tokens falhou ({type(erro).__name__})")
