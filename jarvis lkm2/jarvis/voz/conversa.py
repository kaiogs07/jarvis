"""O que se combina com o modelo ao abrir a conversa e o que se faz com o que ele manda de volta.

Aqui ficam a instrução, a configuração da sessão, a leitura das mensagens (som, legenda, fim de
turno, pedidos de ferramenta) e a classificação dos erros que derrubam a conexão.
"""

from __future__ import annotations

import asyncio
import platform
import re
import socket
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from google.genai import types

from jarvis import completo, parte, plataforma
from jarvis.licenca import COMO_ATIVAR
from jarvis.nucleo import preferencias

_INSTRUCAO = Path(__file__).with_name("instrucao.md")
_INSTRUCAO_MINIMA = ("Você é {nome}, o assistente de voz deste computador. Use as ferramentas para agir e só diga que "
                     "algo foi feito quando o resultado confirmar.")
_DESCRICAO_NA_LISTA = 150
_REPETICAO_LONGA = 12


# ── instrução ────────────────────────────────────────────────────────────────────

_DIAS = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")
_MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro")
_FALTA_NO_SISTEMA = {
    "janela_ativa": "saber em que janela o usuário está trabalhando",
    "modos": "arrumar as janelas de um modo de trabalho",
    "maos_pc": "mover janelas com a mão pela câmera",
    "aprendizado": "gravar e repetir uma tarefa feita com o mouse",
}


SO_NA_COMPLETA = (
    "criar programas e documentos, pesquisar um assunto a fundo, clicar e digitar por ele nos programas e nos sites, "
    "aprender e repetir tarefas, modos de trabalho, acompanhar a tela ao vivo, achar um momento dentro de um vídeo, "
    "modelar hologramas novos, mapa mental, painéis, modo reunião, mandar mensagens, finanças, lembrar por situação, "
    "caderno no Obsidian, a Sexta, e o uso pelo celular ou em vários computadores")


def montar_instrucao(motor) -> str:
    """Tudo o que o modelo precisa saber antes da primeira frase. Lê disco: chame fora do laço."""
    blocos = (_agora, _identidade, _memoria, _texto_principal, _quem_pensa, _perfil, _contas, _paineis, _trava_de_idioma, _sexta)
    prontos = []
    for bloco in blocos:
        try:
            prontos.append(str(bloco(motor) or "").strip())
        except Exception as erro:
            print(f"[Voz] a instrução ficou sem o bloco {bloco.__name__.strip('_')}: {erro}")
    return "\n\n".join(filter(None, prontos)) + "\n"


def nome_do_assistente() -> str:
    try:
        sexta = parte("sexta")
        if sexta and sexta.ativa():
            return sexta.ajustes()["nome"]
    except Exception as erro:
        print(f"[Voz] não consegui saber se a Sexta está no comando: {erro}")
    return preferencias.nome_assistente()


def _agora(_motor) -> str:
    h = datetime.now()
    return (f"[AGORA]\n{_DIAS[h.weekday()]}, {h.day} de {_MESES[h.month - 1]} de {h.year}, {h:%H:%M}, no horário deste "
            "computador. Parta daqui para calcular datas e lembretes.")


def _identidade(motor) -> str:
    usuario = preferencias.nome_usuario()
    tratamento = (f"O usuário se chama {usuario}. Trate-o pelo nome, sem repetir a cada frase." if usuario else
                  "Você ainda não sabe o nome do usuário. Trate-o com a forma respeitosa comum na língua em que você "
                  "fala, sem termo antiquado.")
    return f"[IDENTIDADE]\nSeu nome é {motor.nome}. {tratamento}"


def _memoria(_motor) -> str:
    from jarvis.memoria.compat import format_memory_for_prompt
    return format_memory_for_prompt()


def _texto_principal(motor) -> str:
    try:
        texto = _INSTRUCAO.read_text(encoding="utf-8")
    except OSError as erro:
        print(f"[Voz] sem o arquivo {_INSTRUCAO.name}, vai a instrução mínima: {erro}")
        texto = _INSTRUCAO_MINIMA
    texto = _com_a_parte_paga(texto)
    declaradas = motor.registro.declaracoes()
    valores = {
        "nome": motor.nome,
        "maquina": f"{plataforma.NOME} {platform.mac_ver()[0] if plataforma.MAC else platform.release()}".strip(),
        "ferramentas": "\n".join(f"- {d['name']}: {' '.join(d['description'].split())[:_DESCRICAO_NA_LISTA]}"
                                 for d in declaradas),
        "limites": _limites({d["name"] for d in declaradas}),
    }
    # De uma vez só: o que entra no lugar de um nome não é lido de novo atrás de outro.
    return re.sub(r"\{(nome|maquina|ferramentas|limites)\}", lambda achado: valores[achado[1]], texto)


def _quem_pensa(motor) -> str:
    from jarvis.ferramentas.pensar import nomes
    voz, cerebro = nomes()
    if not cerebro or "pensar" not in {d["name"] for d in motor.registro.declaracoes()}:
        return (f"[QUEM PENSA]\nO modelo que ouve, pensa e fala é o {voz}. Se perguntarem que modelo ou que inteligência "
                "artificial você usa, diga esse nome.")
    return (f"[QUEM PENSA]\nVocê é a voz: o modelo que ouve e fala é o {voz}. Quem pensa é o cérebro que o usuário escolheu "
            f"nos Ajustes, o {cerebro}. Se perguntarem que modelo ou que inteligência artificial você usa, diga esses dois "
            "nomes e o que cada um faz. Nunca diga que o modelo é próprio nem que não sabe.\n"
            "- Pergunta de conhecimento, explicação, comparação, opinião, conselho, conta, ideia ou texto: chame pensar antes "
            "de responder, mesmo que você já saiba, e diga a resposta que voltar, sem trocar o conteúdo.\n"
            "- Cumprimento, conversa de uma frase, o que está na tela ou na câmera, o que está na memória e o que outra "
            "ferramenta resolve: é com você, sem chamar pensar.")


def _com_a_parte_paga(texto: str) -> str:
    """{+nome} dá lugar ao trecho pago; sem ele, ao que vier depois da barra, ou some com a linha."""
    paga = parte("voz.instrucao_paga")
    trechos = paga.TRECHOS if paga else {}

    def trocar(achado) -> str:
        dentro = trechos.get(achado[1], achado[2] or "")
        return dentro + achado[3] if dentro else ""
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"\{\+(\w+)(?:\|([^{}]*))?\}(\n?)", trocar, texto))


def _limites(declaradas: set[str]) -> str:
    linhas = []
    if "screen_process" in declaradas:
        acompanha = "watch_screen" in declaradas
        linhas.append(f"- Você enxerga o computador do usuário por {'duas ferramentas' if acompanha else 'uma ferramenta'}"
                      ": screen_process tira uma foto da janela em que ele trabalha ou dos monitores"
                      f"{', e watch_screen acompanha a tela por alguns minutos' if acompanha else ''}. "
                      f"Fora {'delas' if acompanha else 'dela'} você não vê nada. Quando a pergunta for sobre algo na tela, olhe você "
                      "mesmo; não diga que não tem acesso.")
    faltam = [o_que for recurso, o_que in _FALTA_NO_SISTEMA.items()
              if not plataforma.tem(recurso) and parte(recurso)]
    if faltam:
        linhas.append(f"- No {plataforma.NOME} ainda não dá para {'; '.join(faltam)}.")
    linhas.append("- O que não está na lista de ferramentas você não consegue fazer.")
    if not completo():
        linhas.append(f"- Você está na versão grátis. São da versão completa: {SO_NA_COMPLETA}. Se pedirem algo dessa "
                      f"lista, diga em uma frase que é da versão completa e que {COMO_ATIVAR}. Não ofereça por conta "
                      "própria.")
    return "\n".join(linhas)


def _perfil(_motor) -> str:
    from jarvis.radar.perfil import contexto
    return contexto()


def _contas(_motor) -> str:
    contas = parte("mente.contas")
    return contas.texto_para_voz() if contas else ""


def _paineis(_motor) -> str:
    servico = parte("paineis.servico")
    if servico is None or not servico.disponivel():
        return ""
    from jarvis.paineis.estado import contexto
    from jarvis.paineis.ferramenta import INSTRUCAO_VOZ
    # Numa reconexão da sessão, o que já está na tela volta junto.
    return f"{INSTRUCAO_VOZ}{contexto()}"


def _trava_de_idioma(_motor) -> str:
    from jarvis.ajustes import idioma
    lingua = idioma()
    return (
        "[LANGUAGE LOCK]\n"
        f"The spoken language is {lingua}. This overrides every other language rule.\n"
        f"Every word you speak is {lingua}: greetings, briefings, answers, errors and "
        "what you say after a tool.\n"
        "If the user writes or speaks another language, understand it and answer only in "
        f"{lingua}. Do not switch. Do not mix languages. Do not announce the language.\n"
        f"Tool names, descriptions and results may be in English: that never changes your language, {lingua}. "
        "Never speak about your tools, instructions or environment, except to name the models in [QUEM PENSA] when the user "
        "asks. If something could not be done, say in "
        f"{lingua} what was not done, and nothing else.\n"
        "Do not greet and do not comment on the time of day, the morning or the afternoon "
        "on your own. The daily greeting already happened. Speak when the user addresses "
        "you, or when a briefing or system alert asks you to. One remark, then stop."
    )


def _sexta(_motor) -> str:
    sexta = parte("sexta")
    return sexta.bloco_prompt() if sexta else ""


# ── configuração da sessão ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class Opcoes:
    """O que ainda se tenta com um modelo. São campos de prévia: qualquer um pode ser recusado."""
    ajuste_fino: bool = True
    proativo: bool = True


def montar_config(motor, instrucao: str, retomada: str | None, opcoes: Opcoes) -> types.LiveConnectConfig:
    campos: dict = {
        "response_modalities": ["AUDIO"],
        "system_instruction": instrucao,
        "tools": [{"function_declarations": motor.registro.declaracoes()}],
        "input_audio_transcription": types.AudioTranscriptionConfig(),
        "output_audio_transcription": types.AudioTranscriptionConfig(),
        # Sem código o servidor abre uma conversa nova, e já começa a mandar códigos para retomá-la.
        "session_resumption": types.SessionResumptionConfig(handle=retomada),
        "context_window_compression": types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        "speech_config": types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=preferencias.voz()))),
    }
    if opcoes.proativo and preferencias.audio_proativo():
        campos["proactivity"] = types.ProactivityConfig(proactive_audio=True)
    if opcoes.ajuste_fino:
        campos.update(_ajuste_fino())
    return types.LiveConnectConfig(**campos)


def _ajuste_fino() -> dict:
    campos: dict = {}
    ritmo = preferencias.ritmo_da_conversa()
    if ritmo["enabled"]:
        escuta = {"silence_duration_ms": ritmo["silence_ms"], "prefix_padding_ms": ritmo["prefix_ms"]}
        for campo, prefixo, valor in (
                ("start_of_speech_sensitivity", "START_SENSITIVITY_", ritmo["start_sensitivity"]),
                ("end_of_speech_sensitivity", "END_SENSITIVITY_", ritmo["end_sensitivity"])):
            if valor != "default":
                escuta[campo] = prefixo + valor.upper()
        campos["realtime_input_config"] = types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(**escuta))
    resolucao = preferencias.resolucao_midia()
    if resolucao != "default":
        campos["media_resolution"] = f"MEDIA_RESOLUTION_{resolucao.upper()}"
    if preferencias.pensamento_ligado():
        campos["thinking_config"] = types.ThinkingConfig(thinking_budget=-1)
    return campos


def tem_ajuste_fino(config: types.LiveConnectConfig) -> bool:
    return any((config.realtime_input_config, config.media_resolution, config.thinking_config))


# ── legenda ──────────────────────────────────────────────────────────────────────

_MARCA = re.compile(r"<ctrl\d+>")
_CONTROLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def limpar(texto: str) -> str:
    """Tira as marcas e os caracteres de controle que o modelo deixa escapar na legenda."""
    return _CONTROLE.sub("", _MARCA.sub("", str(texto or "")))


def juntar(pedacos: list[str]) -> str:
    """Os pedaços trazem os próprios espaços e podem partir uma palavra. Sem espaço em nenhum, eram palavras soltas."""
    com_espacos = any(p != p.strip() for p in pedacos)
    return re.sub(r"[ \t]{2,}", " ", ("" if com_espacos else " ").join(pedacos)).strip()


def repetido(trecho: str, ja_ditos: list[str]) -> bool:
    """O servidor às vezes manda de novo o fim da legenda. Curto só conta se for igual ao último."""
    trecho = trecho.strip()
    if not trecho or not ja_ditos:
        return False
    if len(trecho) < _REPETICAO_LONGA:
        return trecho == ja_ditos[-1].strip()
    return trecho in juntar(ja_ditos)


class Conversa:
    """O turno em andamento e a leitura do que o modelo manda."""

    def __init__(self, motor) -> None:
        self._motor = motor
        self.retomada: str | None = None          # só na memória: abrir o programa começa uma conversa nova
        self._ultima_resposta = ""
        self.recomecar()

    def recomecar(self) -> None:
        self.turno_aberto = False                 # chegou som ou texto do modelo depois do último fim de turno
        self.descartado = False                   # a resposta deste turno foi interrompida
        self._entrada: list[str] = []
        self._saida: list[str] = []

    def nova_troca(self) -> None:
        """O usuário ou o programa pediu outra coisa: dizer a mesma frase de novo deixa de ser repetição."""
        self._ultima_resposta = ""

    def fala_do_usuario(self) -> str:
        return juntar(self._entrada)

    def dito(self) -> str:
        return juntar(self._saida)

    async def receber(self, conexao) -> None:
        """Nada aqui espera: uma ferramenta demorada não pode impedir de ler o que vem depois."""
        while True:
            chegou = False
            async for mensagem in conexao.receive():        # termina a cada turno
                chegou = True
                self._ler(mensagem)
            if not chegou:
                raise ConnectionError("a conversa fechou sem aviso")
            await asyncio.sleep(0)

    def _ler(self, mensagem) -> None:
        motor = self._motor
        uso = getattr(mensagem, "usage_metadata", None)
        if uso is not None:
            motor.em_ordem(_contar_uso, uso)
        codigo = getattr(mensagem, "session_resumption_update", None)
        if codigo is not None and codigo.resumable and codigo.new_handle:
            self.retomada = codigo.new_handle
        aviso = getattr(mensagem, "go_away", None)
        if aviso is not None:
            motor.ligacao.fim_anunciado(_segundos(aviso.time_left))
        canceladas = getattr(mensagem, "tool_call_cancellation", None)
        if canceladas is not None:
            motor.despacho.cancelar(list(canceladas.ids or []))
        conteudo = getattr(mensagem, "server_content", None)
        if conteudo is not None:
            self._ler_conteudo(conteudo)
        pedido = getattr(mensagem, "tool_call", None)
        if pedido is not None and pedido.function_calls:
            motor.despacho.chegou(list(pedido.function_calls))

    def _ler_conteudo(self, conteudo) -> None:
        if getattr(conteudo, "interrupted", None):
            self._motor.interrompido_pelo_servidor()
        for som in _sons(conteudo):
            self._respondendo()
            self._motor.voz_chegou(som)
        legenda = getattr(conteudo, "output_transcription", None)
        if legenda is not None and legenda.text:
            self._ler_resposta(limpar(legenda.text))
        ouvido = getattr(conteudo, "input_transcription", None)
        if ouvido is not None and ouvido.text:
            self._ler_usuario(limpar(ouvido.text))
        if getattr(conteudo, "turn_complete", None):
            self._fechar_turno()

    def _respondendo(self) -> None:
        if not self.turno_aberto:
            self.turno_aberto = True
            self._motor.resposta_comecou()

    def _ler_resposta(self, trecho: str) -> None:
        if not trecho:
            return
        self._respondendo()
        anteriores = [self._ultima_resposta, *self._saida] if self._ultima_resposta else self._saida
        if repetido(trecho, anteriores):
            return
        self._saida.append(trecho)
        if not self.descartado:
            self._motor.som.visemas.texto(trecho)

    def _ler_usuario(self, trecho: str) -> None:
        if not trecho:
            return
        self.nova_troca()
        self._entrada.append(trecho)
        self._motor.usuario_falou()
        self._avisar_tela("on_fala_parcial", self.fala_do_usuario())

    def _fechar_turno(self) -> None:
        motor = self._motor
        usuario, resposta, descartado = self.fala_do_usuario(), self.dito(), self.descartado
        self.recomecar()
        motor.turno_fechou()
        motor.em_ordem(_contar_turno)
        if usuario:
            motor.ui.write_log(f"You: {usuario}")
            self._avisar_tela("on_fala", usuario)
            motor.lembrar("user", usuario, "voz")
            motor.ao_celular(_linha_do_celular("user", usuario))
        if resposta:
            motor.rondas.resposta_da_rede(resposta)
            if descartado or (len(resposta) >= _REPETICAO_LONGA and resposta in self._ultima_resposta):
                return
            self._ultima_resposta = resposta
            motor.ui.write_log(f"{motor.nome}: {resposta}")
            motor.lembrar("assistant", resposta, "voz")
            motor.ao_celular(_linha_do_celular("jarvis", resposta))

    def _avisar_tela(self, gancho: str, texto: str) -> None:
        funcao = getattr(self._motor.ui, gancho, None)
        if funcao is None:
            return
        try:
            funcao(texto)
        except Exception as erro:
            print(f"[Voz] erro em {gancho}: {erro}")


def _sons(conteudo) -> list[bytes]:
    partes = getattr(getattr(conteudo, "model_turn", None), "parts", None) or []
    dados = (getattr(getattr(parte, "inline_data", None), "data", None) for parte in partes)
    return [som for som in dados if som]


def _segundos(prazo) -> float:
    """O tempo que resta, como "9.5s". Sem entender, é melhor contar que acaba já."""
    numero = re.search(r"\d+(\.\d+)?", str(prazo or ""))
    return float(numero[0]) if numero else 0.0


def _contar_uso(uso) -> None:
    from jarvis.tokens import registrar_live
    registrar_live(uso)


def _contar_turno() -> None:
    from jarvis.tokens import turno_voz
    turno_voz()


def _linha_do_celular(quem: str, texto: str) -> dict:
    return {"type": "log", "speaker": quem, "text": texto, "ts": datetime.now().isoformat(timespec="seconds")}


# ── erros ────────────────────────────────────────────────────────────────────────

class PedidoDeReconexao(Exception):
    """Não é falha: alguém pediu para refazer a conexão, ou o servidor avisou que vai encerrá-la."""


class SemChave(Exception):
    pass


_CHAVE_RUIM = re.compile(r"api[ _]key[ _](?:not[ _](?:valid|found)|invalid|expired)|(?:invalid|expired) api key", re.I)
_SEM_COTA = re.compile(r"quota|resource[ _]exhausted|rate limit|too many requests", re.I)
_SEM_MODELO = re.compile(r"\bmodels?\b.*(?:not found|not available)|not supported for (?:api version|bidi)", re.I | re.S)
_CODIGO_RECUSADO = re.compile(r"\bhandle\b|resum", re.I)
_NAO_ENCONTRADO = re.compile(r"not[ _]found", re.I)
_CAMPO_RECUSADO = re.compile(r"unknown (?:name|field)|invalid (?:argument|resource field|value|json payload)|"
                             r"cannot find field|not (?:supported|allowed|enabled) (?:for|in) (?:this|the) model", re.I)


@dataclass(frozen=True)
class _Fato:
    erro: BaseException
    codigo: int
    status: str
    texto: str


def classificar(erro: BaseException, *, retomando: bool, conectou: bool) -> str:
    """Um destes: cancelado, pedido, retomada, chave, cota, opcao, rede ou outro.

    "cota" é também o modelo que não existe ou não está liberado: nos dois casos vale trocar de modelo.
    """
    erros = erros_de(erro)
    fatos = [_Fato(e, _codigo_de(e), str(getattr(e, "status", None) or "").upper(), str(e))
             for e in erros if not isinstance(e, asyncio.CancelledError)]
    if not fatos:
        return "cancelado"
    if any(isinstance(f.erro, PedidoDeReconexao) for f in fatos):
        return "pedido"
    if retomando and not conectou and any(map(_do_codigo, fatos)):
        return "retomada"
    if any(map(_da_chave, fatos)):
        return "chave"
    if any(map(_do_modelo, fatos)):
        return "cota"
    if not conectou and any(map(_argumento_ruim, fatos)):
        return "opcao"
    return "rede" if any(map(_da_rede, fatos)) else "outro"


def erros_de(erro: BaseException) -> list[BaseException]:
    """Os erros de dentro de um grupo, em qualquer nível."""
    if isinstance(erro, BaseExceptionGroup):
        return [dentro for e in erro.exceptions for dentro in erros_de(e)]
    return [erro]


def _codigo_de(erro: BaseException) -> int:
    """Código HTTP ou de fechamento do WebSocket; 0 se o erro não traz nenhum."""
    if hasattr(erro, "rcvd"):                # a biblioteca de WebSocket guarda o fechamento aqui
        valor = getattr(erro.rcvd, "code", None)
    else:
        valor = getattr(erro, "code", None) or getattr(getattr(erro, "response", None), "status_code", None)
    return int(valor) if isinstance(valor, int) else 0


def _argumento_ruim(f: _Fato) -> bool:
    return f.codigo in (400, 1007) or f.status == "INVALID_ARGUMENT" or bool(_CAMPO_RECUSADO.search(f.texto))


def _do_codigo(f: _Fato) -> bool:
    return (_argumento_ruim(f) or f.codigo == 404 or f.status == "NOT_FOUND"
            or bool(_CODIGO_RECUSADO.search(f.texto) or _NAO_ENCONTRADO.search(f.texto)))


def _da_chave(f: _Fato) -> bool:
    return (isinstance(f.erro, SemChave) or f.codigo == 401 or f.status == "UNAUTHENTICATED"
            or bool(_CHAVE_RUIM.search(f.texto)))


def _do_modelo(f: _Fato) -> bool:
    return (f.codigo in (403, 404, 429) or f.status in ("RESOURCE_EXHAUSTED", "NOT_FOUND", "PERMISSION_DENIED")
            or bool(_SEM_COTA.search(f.texto) or _SEM_MODELO.search(f.texto)))


def _da_rede(f: _Fato) -> bool:
    causa: BaseException | None = f.erro
    while causa is not None:
        nome = type(causa).__name__
        if isinstance(causa, (OSError, TimeoutError, socket.gaierror)) or "Timeout" in nome or "Connect" in nome:
            return True
        causa = causa.__cause__
    return f.codigo in (1001, 1006)
