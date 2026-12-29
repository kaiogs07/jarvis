"""Catálogo próprio. A voz oferece isto; a mente executa.

A ordem é a que o modelo lê. O que é da versão completa só entra quando a pasta paga está aberta.
"""

from __future__ import annotations

from importlib import import_module

from jarvis import parte
from jarvis.nucleo.ferramental import Ferramenta
from jarvis.plataforma import MAC
from jarvis.radar import perfil


def _perfil(parameters: dict, player=None, session_memory=None) -> str:
    import json
    acao = parameters.get("acao", "consultar")
    try:
        if acao == "perguntar":
            return json.dumps(perfil.perguntar(), ensure_ascii=False)
        if acao == "responder":
            perfil.responder(str(parameters.get("id", "")), str(parameters.get("resposta", "")), "conversa")
            return "Resposta salva no perfil do onboarding."
        if acao == "abrir":
            if not player or not hasattr(player, "show_profile"):
                return "Interface de perfil indisponível."
            player.show_profile()
            return "Solicitação de abertura do onboarding enviada à interface."
        if acao == "consultar":
            dados = perfil.carregar()
            return json.dumps({"respostas": dados["respostas"], "assuntos": perfil.assuntos(),
                               "feedback_registrado": len(dados["feedback"]), "pergunta_pendente": dados["pendente"]}, ensure_ascii=False)
        return "Ação desconhecida."
    except (OSError, ValueError):
        return "Não foi possível salvar. Confira o id da pergunta e a resposta."


def _tela(parameters: dict, player=None, session_memory=None) -> str:
    acao = parameters.get("acao", "")
    if acao not in ("abrir", "fechar", "proxima", "anterior"):
        return "Ação de tela desconhecida."
    if not player or not hasattr(player, "control_news"):
        return "Tela de notícias indisponível."
    estado = player.news_status()
    if not estado.get("total"):
        return "Nenhuma matéria carregada. Busque notícias com web_search antes de abrir a leitura."
    if acao == "proxima" and estado.get("indice", 0) >= estado["total"] - 1:
        return "Você já está na última matéria desta busca."
    if acao == "anterior" and estado.get("indice", 0) <= 0:
        return "Você já está na primeira matéria desta busca."
    player.control_news(acao)
    return "Comando de tela enviado: " + acao


# Mexem no computador e na internet. Fazem parte do Jarvis: não aparecem na folha Plugins nem podem ser desligadas.
_DO_COMPUTADOR = (
    ("pensar", "pensar"),
    ("open_app", "abrir_app"),
    ("web_search", "busca"),
    ("weather_report", "clima"),
    ("youtube_video", "youtube"),
    ("video_player", "tocador"),
    ("browser_control", "navegador"),
    ("flight_finder", "voos"),
    ("send_message", "mensagens"),
    ("computer_settings", "ajustes_pc"),
    ("computer_control", "controle_pc"),
    ("desktop_control", "area_trabalho"),
    ("file_controller", "arquivos"),
    ("file_processor", "leitor_arquivos"),
    ("code_helper", "codigo"),
    ("dev_agent", "projetos"),
    ("game_updater", "jogos"),
)

_DA_COMPLETA = {"mensagens", "controle_pc", "codigo", "projetos"}

_DO_JARVIS = (
    ("checkup_sistema", "checkup"),
    ("paineis", "paineis.ferramenta"),
    ("videos", "videos"),
    ("modos", "modos"),
    ("lembretes", "lembretes"),
    ("aprendizado", "aprendizado"),
    ("musica", "musica"),
    ("financas", "financas.ferramenta"),
    ("sexta", "sexta"),
    ("holograma", "holograma"),
    ("forma", "forma"),
    ("maos_pc", "maos_pc"),
    ("sentinela", "sentinela"),
    ("modo_reuniao", "reuniao"),
    ("mapa_mental", "mapa_mental"),
    ("casa", "casa"),
    ("outra_maquina", "rede.pedidos"),
    ("versailles", "versailles"),      # só existe no Mac: é o agente que clica e digita nos programas
    ("memoria_jarvis", "memoria.ferramenta"),
    ("obsidian", "caderno.servico"),
    ("aulas", "aulas"),
)


# O que uma descrição diz de uma ferramenta que não está nesta versão sai dela: a voz chamaria o que não existe.
_CITAM = (
    ("ferramentas.controle_pc", "; to do things inside a program, computer_control", ""),
    ("ferramentas.controle_pc", "; mouse, key combinations and finding things on screen are computer_control", ""),
    ("ferramentas.controle_pc", "; clicking and typing are computer_control", ""),
    ("casa", "; the TV is casa", ""),
    ("casa", ", casa (the user's own home: rooms with the air conditioner and the TV, controlled by the hand; "
             "same as casa acao=holograma)", ""),
    ("versailles", "; a task with several steps inside a Mac program is versailles", ""),
    ("mente.ferramentas", " A report made in several steps, with sources, is pesquisar.", ""),
    ("videos", ", a song is musica, and finding the point of a video where something is said is videos.", ", and a song is musica."),
)
_SO_NO_MAC = {"versailles"}
_CORTES = [(trecho, fica) for modulo, trecho, fica in _CITAM if not parte(modulo) or modulo in _SO_NO_MAC and not MAC]


def _descricao(m) -> str:
    texto = m.DESCRICAO
    for trecho, fica in _CORTES:
        texto = texto.replace(trecho, fica)
    return texto


def _do_computador(nome: str, modulo: str) -> Ferramenta | None:
    """Biblioteca que falta em um módulo tira só a ferramenta dele; a voz sobe com as outras."""
    origem = "jarvis/ferramentas/" + modulo
    try:
        m = parte("ferramentas." + modulo) if modulo in _DA_COMPLETA else import_module("jarvis.ferramentas." + modulo)
        if m is None:
            return None
        return Ferramenta(nome, _descricao(m), m.SCHEMA, m.ferramenta, origem=origem, embutida=True)
    except Exception as exc:
        return Ferramenta(nome, "", {}, None, origem=origem, embutida=True, valida=False,
                          erro=f"{type(exc).__name__}: {exc}")


def _do_jarvis(nome: str, modulo: str) -> Ferramenta | None:
    m = parte(modulo)
    if m is None or modulo in _SO_NO_MAC and not MAC:
        return None
    return Ferramenta(nome, _descricao(m), m.SCHEMA, m.ferramenta, origem="jarvis/" + modulo.partition(".")[0])


_da_mente = parte("mente.ferramentas")

_FERRAMENTAS = tuple(f for f in (
    *(_do_computador(nome, modulo) for nome, modulo in _DO_COMPUTADOR),
    *(_do_jarvis(nome, modulo) for nome, modulo in _DO_JARVIS),
    Ferramenta(
        nome="perfil_noticias",
        descricao=("Read or update the shared progressive onboarding profile. Ask one returned question naturally; "
                     "save the user's explicit answer with its id. A single search request is not a lasting preference. "
                     "Use abrir to open the editable onboarding screen."),
        parametros={"type": "OBJECT", "properties": {
            "acao": {"type": "STRING", "enum": ["consultar", "perguntar", "responder", "abrir"]},
            "id": {"type": "STRING", "enum": ["assuntos", "evitar", "apresentacao"]},
            "resposta": {"type": "STRING"}}, "required": ["acao"]},
        executar=_perfil, origem="jarvis/radar/perfil",
    ),
    Ferramenta(
        nome="tela_noticias",
        descricao="Control the loaded news reading screen when the user asks to open, close, go next or go back. Read news using web_search mode news first.",
        parametros={"type": "OBJECT", "properties": {
            "acao": {"type": "STRING", "enum": ["abrir", "fechar", "proxima", "anterior"]}}, "required": ["acao"]},
        executar=_tela, origem="jarvis/radar/janela",
    ),
    *(_da_mente.FERRAMENTAS if _da_mente else ()),
) if f is not None)


def registrar(registro) -> None:
    for ferramenta in _FERRAMENTAS:
        registro.adicionar(ferramenta)
