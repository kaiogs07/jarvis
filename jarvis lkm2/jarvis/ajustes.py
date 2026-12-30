"""Ajustes do Jarvis LKM2. Ficam na pasta do aplicativo."""

from __future__ import annotations

import sys
import threading
from copy import deepcopy
from pathlib import Path

from jarvis.arquivo import Ilegivel, gravar_json, ler_json
from jarvis.configuracao import DADOS

ARQUIVO = DADOS / "ajustes.json"
_TRAVA = threading.RLock()

# Direto dos portais: vêm com a data e o endereço da matéria, e o Google Notícias recusa quem pergunta muito.
FEEDS = [
    {"tema": "Tecnologia", "url": "https://g1.globo.com/rss/g1/tecnologia/"},
    {"tema": "Modelos de IA", "url": "https://olhardigital.com.br/tag/inteligencia-artificial/feed/"},
    {"tema": "Política", "url": "https://g1.globo.com/rss/g1/politica/"},
]
# As de fábrica até a 1.0.8, em inglês. Toda gravação as copiava para o arquivo da pessoa, então são trocadas na leitura.
_FEEDS_ANTIGOS = {
    ("Tecnologia", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
    ("Modelos de IA", "https://hnrss.org/newest?q=AI+model"),
    ("Política", "https://feeds.bbci.co.uk/news/politics/rss.xml"),
}

_PADRAO = {
    "onboarding_ok": False,
    "fuso": "America/Sao_Paulo",
    "voz": "Charon",
    "wake": True,
    "face_lock": True,
    "privacidade": {
        "audio_nuvem": True,
        "camera": True,
    },
    # Câmera escolhida pelo nome (parte dele basta, ex. "Iriun"); vazio = a primeira que não for a virtual do OBS.
    "camera": {"nome": "", "segundos_por_quadro": 1, "minutos": 5},
    # "Acompanha minha tela": a janela de trabalho vai para a voz quando muda, até desligar sozinha.
    "tela": {"segundos_por_quadro": 2, "minutos": 10},
    # A ilha no entalhe do Mac (jarvis/ilha.py): ligada = existe; recolher_em_espera = a janela
    # vira ilha quando o Jarvis volta à espera (senão, só quando é fechada ou minimizada).
    "ilha": {"ligada": True, "recolher_em_espera": True},
    "gemini_api_key": "",
    "imap": {"host": "", "user": "", "password": "", "port": 993},
    "agenda_ics": "",
    "oura_token": "",
    "strava_token": "",
    "feeds": FEEDS,
    "widgets": {},
    "ultimo_briefing": "",
    "avisos": {
        "sistema": True,
        "ram": 99,
        "cpu": 95,
        "temp": 88,
        "gpu": 98,
    },
    "impressora": {"reservado": True},
    # Casa inteligente pelo Home Assistant (jarvis/casa.py). token: "Tokens de acesso de longa duração"
    # no perfil do Home Assistant. controle: entity_id do controle infravermelho; vazio = o único que houver.
    # url: o mesmo endereço que abre no navegador (o HAOS deste PC atende na porta 80; outros usam :8123).
    "casa": {"url": "http://homeassistant.local", "token": "", "controle": ""},
    "idioma": "Portuguese",
    "chaves": {
        "google": "",
        "vertex": "",
        "openrouter": "",
        "openai": "",
        "anthropic": "",
        "elevenlabs": "",
        "jev": "",
    },
    "escolha": {
        "voz_modelo": "models/gemini-3.8-live",
        "cerebro_modelo": "gemini-3.8-flash",
        "eleven_voice": "",
        "nivel": "equilibrado",
    },
    # Painéis interativos no desktop. ativo=False volta à interface anterior (vale no próximo início).
    "paineis": {
        "ativo": True,
        "modelo": "gemini-3.8-flash",
        "modelo_leve": "gemini-3.5-flash-lite",
    },
    # Busca de documentos pelo conteúdo. As pastas são lidas e indexadas neste computador.
    "acervo": {
        "ativo": True,
        "pastas": [str(Path.home() / "Documents"), str(Path.home() / "Downloads")],
    },
    # Busca do momento em vídeos. A transcrição roda neste computador, no ambiente .venv-videos.
    # ignorar: nomes de subpastas que não valem a pena transcrever (gravações de jogo, por exemplo).
    "videos": {
        "ativo": True,
        "pastas": [str(Path.home() / "Videos")],
        "ignorar": [],
        "imagens": True,
        "modelo_visual": "google/siglip2-base-patch16-256",
        "modelo": "large-v3-turbo",
        "idioma": "",
        "device": "auto",
    },
    # Modo reunião (jarvis/reuniao.py): legenda, tradução e resposta pronta numa chamada.
    # contexto vai para as respostas sugeridas; vocabulario são nomes e termos para a transcrição
    # escrever certo; idiomas ajudam a transcrição; idioma_resposta é o da frase sugerida.
    "reuniao": {
        "bolinha": sys.platform in ("win32", "darwin"),
        "contexto": "",
        "vocabulario": [],
        "idiomas": ["en-US", "pt-BR"],
        "idioma_resposta": "English",
        "esconder_da_captura": True,
    },
    "lkm2": {
        "funcoes": True,
        "pensamentos": True,
        "criar_skills": True,
        "plugins": ["memory", "web"],
    },
    # Diagnósticos para investigar um problema; desligados no uso normal.
    # musica: estado do tocador e quem parou a trilha (em dados/jarvis.log).
    # palma: o que o microfone entrega ao detector de palmas (dados/palma.log).
    # palavra: notas da palavra "Jarvis" (dados/wake.log).
    "diagnostico": {"musica": False, "palma": False, "palavra": False},
    # O que só acontece depois de um clique seu na tela (jarvis/nucleo/confirmacao.py).
    # codigo: rodar programas e scripts; mensagens: enviar mensagem por um aplicativo.
    "confirmar": {"codigo": False, "mensagens": False},
    # Palavra que acorda o Jarvis. modelo: "jarvis" é o que vem no aplicativo; o caminho de um .onnx seu também vale.
    "palavra": {"modelo": "jarvis"},
}


def diagnostico(nome: str) -> bool:
    """Se o diagnóstico `nome` está ligado em dados/ajustes.json."""
    try:
        return bool((carregar().get("diagnostico") or {}).get(nome))
    except Exception:
        return False


def idioma() -> str:
    """Nome em inglês, que é o que o modelo obedece. Travado pela configuração."""
    nome = str(carregar().get("idioma") or "Portuguese").strip()
    return nome or "Portuguese"


def carregar(estrito: bool = False) -> dict:
    dados = deepcopy(_PADRAO)
    try:
        salvo = ler_json(ARQUIVO)
        if isinstance(salvo, dict):
            _misturar(dados, salvo)
    except Ilegivel:
        # Ler segue com o padrão. Gravar não: o padrão apagaria o que existe.
        if estrito:
            raise
    dados["feeds"] = _feeds_de_agora(dados.get("feeds"))
    if not dados.get("gemini_api_key"):
        dados["gemini_api_key"] = _chave_da_voz()
    google = str(dados["chaves"].get("google") or "")
    gemini = str(dados.get("gemini_api_key") or "")
    # As chaves AQ. do Gemini e da Vertex começam igual: cada uma vai para o campo do serviço dela.
    from jarvis.nucleo.servico import GEMINI, conhecido, e_vertex
    guardada = str(dados["chaves"].get("vertex") or "").strip()
    if guardada and conhecido(guardada) == GEMINI and (not google or e_vertex(google) or google == guardada):
        dados["chaves"]["vertex"], google = google if e_vertex(google) else "", guardada
    if e_vertex(google) and not dados["chaves"].get("vertex"):
        dados["chaves"]["vertex"] = google
        google = ""
    if e_vertex(gemini) and not dados["chaves"].get("vertex"):
        dados["chaves"]["vertex"] = gemini
    if e_vertex(google):
        google = ""
    if not google and gemini and not e_vertex(gemini):
        google = gemini
    if google.startswith("AQ.") and not dados["chaves"].get("vertex"):
        for campo, comeco in (("voz_modelo", "models/"), ("cerebro_modelo", "")):
            nome = str(dados["escolha"].get(campo) or "")
            if nome.startswith("vertex:"):
                dados["escolha"][campo] = comeco + nome.split(":", 1)[1]
    dados["chaves"]["google"] = google
    dados["gemini_api_key"] = google
    return dados


def _feeds_de_agora(feeds) -> list:
    """As fontes da pessoa, com as antigas de fábrica trocadas pela de agora do mesmo tema. As que ela escolheu ficam."""
    novas = {feed["tema"]: feed for feed in FEEDS}
    return [dict(novas[feed["tema"]]) if isinstance(feed, dict) and (feed.get("tema"), feed.get("url")) in _FEEDS_ANTIGOS
            else feed for feed in feeds or []]


def salvar(dados: dict) -> dict:
    with _TRAVA:
        return _salvar(dados)


def _salvar(dados: dict) -> dict:
    try:
        atual = carregar(estrito=True)
    except Ilegivel:
        # Estragado de verdade, não uma leitura no meio da troca. Guarda o que
        # sobrou para conserto manual e segue, senão nada mais seria salvo.
        try:
            ARQUIVO.replace(ARQUIVO.with_suffix(".json.corrompido"))
        except OSError:
            pass
        atual = carregar()
    _misturar(atual, dados or {})
    chave = str(atual.get("chaves", {}).get("google") or atual.get("gemini_api_key") or "").strip()
    vertex = str(atual.get("chaves", {}).get("vertex") or "").strip()
    voz = str(atual.get("escolha", {}).get("voz_modelo") or "")
    ativa = vertex if voz.startswith("vertex:") and vertex else chave or vertex
    if ativa:
        atual["gemini_api_key"] = ativa
        if chave and not voz.startswith("vertex:"):
            atual.setdefault("chaves", {})["google"] = chave
    gravar_json(ARQUIVO, atual)
    if ativa:
        _gravar_chaves_da_voz(ativa, vertex)
    return atual


def _misturar(base: dict, novo: dict) -> None:
    for k, v in novo.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _misturar(base[k], v)
        else:
            base[k] = v


def _chave_da_voz() -> str:
    from jarvis.nucleo import preferencias
    return preferencias.chave_gemini()


def _gravar_chaves_da_voz(ativa: str, vertex: str) -> None:
    from jarvis.nucleo import preferencias
    from jarvis.plataforma import MAC, WINDOWS
    campos = {"gemini_api_key": ativa}
    # Só um registro desta máquina (numa estação, a central não manda): quem decide o sistema é plataforma.py.
    if not str(preferencias.obter("os_system") or "").strip():
        campos["os_system"] = "windows" if WINDOWS else "mac" if MAC else "linux"
    if vertex:
        campos["vertex_api_key"] = vertex
        if str(preferencias.obter("vertex_location") or "").strip() in ("", "global"):
            campos["vertex_location"] = "us-central1"
    try:
        preferencias.gravar(**campos)
    except Exception as exc:
        print(f"[Ajustes] a chave ficou nos ajustes, mas não chegou às preferências da voz ({type(exc).__name__}).")
