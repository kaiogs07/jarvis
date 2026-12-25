"""Vídeo na tela do Jarvis, no lugar da esfera: abrir, pausar, pular, ligar o som e fechar.

Arquivo e endereço de mídia abrem na hora. Link de página e pedido em palavras precisam de alguns
segundos de rede: a resposta sai logo e uma thread termina o trabalho. Quem pediu por último ganha.

O endereço de transmissão do YouTube traz o IP da pessoa e uma assinatura. Ele só vai do `resolver`
para a tela; resposta, registro e fala usam a página do vídeo.
"""

from __future__ import annotations

import ipaddress
import math
import re
import socket
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qs, unquote, urlsplit
from urllib.request import url2pathname

from jarvis import parte, plataforma
from jarvis.ferramentas import youtube
from jarvis.ferramentas.controle_comum import Recusa, atender, campo, nome_da_acao, parametros, registrar, responder
from jarvis.ferramentas.midia_comum import (abrir_pagina, anotar, com_esquema, com_prazo, dizer, endereco_web, relogio,
                                            sem_internet)

PRAZO_RESOLVER_S = 25
ESPERA_NA_HORA_S = 1.5      # quanto a janela tem para mostrar um arquivo antes de a resposta dizer que não deu
ESPERA_DEPOIS_S = 5.0       # o mesmo para o que abre em segundo plano, quando ninguém espera a resposta
PULO_S = 10.0
MAIS_LONGE_S = 24 * 3600    # a janela recebe milissegundos num inteiro de 32 bits
MAX_TITULO = 80

VIDEOS = {".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".mpg", ".mpeg", ".wmv", ".ogv", ".3gp"}
AUDIOS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".wma"}

DESCRICAO = (
    "Plays a video on Jarvis's own display, in place of the sphere, and controls the one that is there. action=play with "
    "source = a file, a link or the video in the user's words ('toca o trailer de Duna', 'passa esse vídeo do YouTube na "
    "tela', 'mostra o viagem.mp4'). When they ask for YouTube or the browser itself ('abre no YouTube'), it is "
    "youtube_video; a song is musica. "
    "The video always starts muted: say so if it matters, and use unmute only when the user asks for the sound ('liga o "
    "som'), never on your own. estado=abrindo means it is on its way and shows up by itself in a few seconds: tell the "
    "user that and do not call play again. "
    "While a video is on the display it also pauses and moves it: "
    "action='pause' ('pausa', 'para aí'), 'resume' ('continua', 'dá play'), "
    "'forward' / 'back' with seconds ('avança 30 segundos', 'volta um "
    "pouco' = 10) and 'seek' with seconds counted from the start ('vai "
    "para o minuto 2' = 120). "
    "'mute' silences it and 'stop' closes it ('fecha o vídeo'). Say it is playing only when the result says ok."
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "action": {"type": "STRING", "enum": ["play", "stop", "mute", "unmute", "pause", "resume", "forward", "back", "seek"]},
        "source": {"type": "STRING", "description": "play: file path, link, or what to look for, in the user's words."},
        "seconds": {"type": "NUMBER", "description": "forward and back: how many seconds, default 10. seek: the position, "
                                                     "in seconds from the start of the video."},
    },
    "required": ["action"],
}


# ---------------------------------------------------------------- o que está abrindo e o que está na tela

@dataclass(eq=False)
class _Abertura:
    """Um pedido de vídeo a caminho. Até a entrega, som e ponto de partida ainda podem mudar."""
    mudo: bool = True
    inicio_ms: int = 0
    entregue: bool = False      # a janela já recebeu o vídeo, mas ainda não confirmou


_trava = threading.Lock()
_abrindo: _Abertura | None = None
_ultimo = ("", "")              # fonte e página do último vídeo que saiu daqui


def pagina_atual(player) -> str:
    """O link público do vídeo que este módulo pôs na tela, ou vazio se já não é ele que está lá."""
    with _trava:
        fonte, pagina = _ultimo
    ler_fonte = getattr(player, "video_source", None)
    return pagina if fonte and callable(ler_fonte) and ler_fonte() == fonte else ""


def _comecar(inicio_ms: int = 0) -> _Abertura:
    """Passa a vez para um pedido novo; o que estava abrindo perde a dele."""
    global _abrindo
    with _trava:
        _abrindo = _Abertura(inicio_ms=inicio_ms)
        return _abrindo


def _terminar(vez: _Abertura) -> bool:
    """Encerra a abertura. Falso se ela já tinha perdido a vez, e aí nada mais deve acontecer por ela."""
    global _abrindo
    with _trava:
        if _abrindo is not vez:
            return False
        _abrindo = None
        return True


def _entregar(player, vez: _Abertura, fonte: str, titulo: str, pagina: str = "", som: str = "",
              espera: float = ESPERA_NA_HORA_S) -> bool:
    """Põe na tela, se ainda for a vez deste pedido, e confere se o vídeo ficou lá."""
    global _ultimo
    with _trava:
        if _abrindo is not vez:
            return False
        try:
            player.show_video(fonte, titulo[:MAX_TITULO], muted=vez.mudo, audio_source=som, start_ms=vez.inicio_ms)
        except Exception as erro:
            anotar("tocador", erro)
            return False
        vez.entregue = True
        _ultimo = (fonte, pagina)
    limite = time.monotonic() + espera
    while _abrindo is vez:
        if _e_esta_na_tela(player, fonte):
            return True
        if time.monotonic() >= limite:
            break
        time.sleep(0.03)
    return False


def _e_esta_na_tela(player, fonte: str) -> bool:
    ler_fonte = getattr(player, "video_source", None)
    return bool(player.video_is_playing()) and (not callable(ler_fonte) or ler_fonte() == fonte)


# ---------------------------------------------------------------- entender o que foi pedido

_COMECO_DE_CAMINHO = re.compile(r"[~\\/]|\.{1,2}[\\/]|[a-z]:[\\/]", re.I)
_NA_REDE = re.compile(r"[\\/]{2}")
_ESQUEMA = re.compile(r"[a-z][a-z0-9+.-]*:(?=\S)", re.I)


class _Pedido(NamedTuple):
    fonte: str              # arquivo ou endereço que a janela já abre; vazio se ainda falta resolver
    titulo: str = ""
    alvo: str = ""          # o link ou as palavras a resolver
    pagina: str = ""        # o que se abre no navegador se a tela não der conta
    inicio_ms: int = 0


def _entender(pedido: str) -> _Pedido:
    if pedido.lower().startswith("file:"):
        pedido = _caminho_do_link(pedido)
    if _COMECO_DE_CAMINHO.match(pedido) or _nome_de_arquivo(pedido):
        arquivo = _arquivo_dito(pedido)
        return _Pedido(str(arquivo), arquivo.name)
    pedido = com_esquema(pedido)
    if not _ESQUEMA.match(pedido):
        return _Pedido("", alvo=pedido, pagina=youtube.pagina_da_busca(pedido))
    if not pedido.lower().startswith(("http://", "https://")):
        if "://" in pedido or not re.search(r"\s", pedido):
            raise Recusa("Esse tipo de link eu não abro. Serve um arquivo, um endereço da internet ou o nome do vídeo.")
        return _Pedido("", alvo=pedido, pagina=youtube.pagina_da_busca(pedido))       # "Duna:Parte 2 trailer" é um título
    if not endereco_web(pedido):
        raise Recusa("Esse endereço está escrito de um jeito que não dá para abrir.")
    partes = urlsplit(pedido)
    if _e_desta_maquina(partes.hostname):
        raise Recusa("Esse endereço é deste próprio computador, e daí eu não abro vídeo.")
    if Path(partes.path).suffix.lower() in VIDEOS | AUDIOS | {".m3u8"}:
        return _Pedido(pedido, unquote(partes.path.rsplit("/", 1)[-1]), pagina=pedido)
    return _Pedido("", alvo=pedido, pagina=pedido, inicio_ms=_comeco_no_link(pedido))


def _caminho_do_link(link: str) -> str:
    partes = urlsplit(link)
    if partes.netloc:
        raise Recusa("Esse link é de um arquivo em outro computador, e esses eu não abro.")
    return url2pathname(partes.path)


def _nome_de_arquivo(texto: str) -> bool:
    """Se é nome ou caminho de um vídeo daqui, e não palavras para procurar: caminho nenhum vai para um buscador."""
    if "://" in texto or com_esquema(texto) != texto:
        return False
    extensao = Path(texto).suffix.lower()
    return extensao in VIDEOS or (extensao in AUDIOS and bool(re.search(r"[\\/]", texto)))


def _arquivo_dito(dito: str) -> Path:
    # Só olhar um caminho de rede já entrega, no Windows, a credencial da pessoa ao outro computador.
    if _NA_REDE.match(dito):
        raise Recusa("Esse arquivo está em outro computador da rede, e esses eu não abro.")
    tem_caminho = bool(_COMECO_DE_CAMINHO.match(dito))
    try:
        arquivo = Path(dito).expanduser() if tem_caminho else _procurar_nas_pastas(dito)
        existe = arquivo is not None and arquivo.is_file()
    except (OSError, RuntimeError, ValueError):
        existe = False
    if not existe:
        raise Recusa("Não há arquivo nesse caminho." if tem_caminho else
                     "Não achei um arquivo com esse nome em Downloads, na área de trabalho nem nas pastas de vídeos.")
    if arquivo.suffix.lower() not in VIDEOS | AUDIOS:
        raise Recusa("Esse arquivo não é de vídeo nem de áudio.")
    return arquivo.absolute()


def _procurar_nas_pastas(nome: str) -> Path | None:
    videos = parte("videos")
    alvo = _comparavel(nome)
    casa = Path.home()
    das_pessoas = [casa / "Movies"] if plataforma.MAC else [casa / "Videos", casa / "Vídeos"]
    for pasta in (plataforma.pasta_downloads(), plataforma.pasta_mesa(), *das_pessoas,
                  *(videos.pastas() if videos else ())):
        try:
            achado = next((item for item in pasta.iterdir() if _comparavel(item.name) == alvo), None)
        except OSError:
            continue
        if achado:
            return achado
    return None


def _comparavel(nome: str) -> str:
    # O Mac pode guardar o acento separado da letra.
    return unicodedata.normalize("NFC", nome).casefold()


def _e_desta_maquina(maquina: str) -> bool:
    maquina = maquina.rstrip(".").lower()
    if maquina == "localhost" or maquina.endswith(".localhost"):
        return True
    try:
        numero = ipaddress.ip_address(maquina)
    except ValueError:
        try:
            numero = ipaddress.IPv4Address(socket.inet_aton(maquina))      # "127.1" e "2130706433" também são ela
        except (OSError, ValueError):
            return False
    numero = getattr(numero, "ipv4_mapped", None) or numero
    return numero.is_loopback or numero.is_unspecified


def _comeco_no_link(link: str) -> int:
    """Os milissegundos do `t=` ou `start=` de um link do YouTube: "120", "120s" ou "1h2m3s"."""
    if not youtube.id_do_video(link):
        return 0
    partes = urlsplit(link)
    dito = {**parse_qs(partes.fragment), **parse_qs(partes.query)}
    ponto = re.fullmatch(r"(?:(\d{1,2})h)?(?:(\d{1,4})m)?(?:(\d{1,6})s?)?", (dito.get("t") or dito.get("start") or [""])[0])
    horas, minutos, segundos = (int(parte or 0) for parte in ponto.groups()) if ponto else (0, 0, 0)
    return min(horas * 3600 + minutos * 60 + segundos, MAIS_LONGE_S) * 1000


# ---------------------------------------------------------------- do link ou das palavras para um endereço que toca

MOTIVOS = {
    "nada_encontrado": "não achei nenhum vídeo assim",
    "sem_componente": "falta no Jarvis o componente que abre vídeos da internet",
    "ao_vivo": "é uma transmissão ao vivo, que só passa no navegador",
    "sem_formato": "não há ali um vídeo que esta tela consiga abrir",
    "restrito": "o vídeo é privado, saiu do ar ou tem restrição de idade ou de país",
    "prazo": "o site demorou demais para responder",
    "sem_internet": "estou sem conexão com a internet",
    "recusado": "o site recusou o pedido",
    "tela": "o tocador deste computador não aceitou o vídeo",
}
# Como o yt_dlp conta cada caso. Vale a primeira linha que bater.
_SINAIS = tuple((motivo, re.compile(sinal, re.I)) for motivo, sinal in (
    ("restrito", r"private video|confirm your age|age.restricted|in your country|your location|video (?:is )?unavailable"
                 r"|members.only|has been removed"),
    ("ao_vivo", r"live event|premieres in|is offline|live ?stream"),
    ("sem_formato", r"no video formats|requested format is not available|\bdrm\b|unsupported url"),
    ("prazo", r"timed? ?out"),
))


def _extrair(alvo: str) -> dict:
    # Uma página de canal ou de lista tem centenas de vídeos: só o primeiro interessa.
    return youtube.consultar(alvo, format="bv*/b", playlist_items="1", retries=1, extractor_retries=1)


def resolver(pedido: str) -> dict:
    """De um link ou de palavras para {"ok", "video", "som", "titulo", "pagina", "duracao_s"}.

    `som` fica vazio quando vem junto com a imagem. Sem vídeo, {"ok": False, "motivo"}, com uma das chaves de MOTIVOS.
    """
    link = endereco_web(pedido)
    try:
        return _aproveitar(com_prazo(lambda: _extrair(link or f"ytsearch1:{pedido}"), PRAZO_RESOLVER_S,
                                     "tocador-procura"), link)
    except Exception as erro:
        anotar("tocador", erro)
        return {"ok": False, "motivo": _por_que(erro)}


def _aproveitar(ficha: dict | None, link: str) -> dict:
    while ficha and "entries" in ficha:
        ficha = next(filter(None, ficha["entries"] or []), None)
    if not ficha:
        return {"ok": False, "motivo": "nada_encontrado"}
    if ficha.get("is_live") or ficha.get("live_status") in ("is_live", "is_upcoming"):
        return {"ok": False, "motivo": "ao_vivo"}
    video, som = _escolher(ficha.get("formats") or [ficha])
    if not video:
        return {"ok": False, "motivo": "sem_formato"}
    return {"ok": True, "video": video, "som": som, "titulo": str(ficha.get("title") or "Vídeo"),
            "pagina": endereco_web(ficha.get("webpage_url")) or link, "duracao_s": int(ficha.get("duration") or 0)}


def _por_que(erro: Exception) -> str:
    if isinstance(erro, ImportError):
        return "sem_componente"
    if isinstance(erro, TimeoutError):
        return "prazo"
    if sem_internet(erro):
        return "sem_internet"
    return next((motivo for motivo, sinal in _SINAIS if sinal.search(str(erro))), "recusado")


def _escolher(formatos: list[dict]) -> tuple[str, str]:
    """(imagem, som) entre os formatos do yt_dlp; o som é vazio quando já vem com a imagem ou não existe."""
    # Os outros protocolos chegam em pedaços, e o Qt não os junta.
    juntos, so_imagem, so_som = [], [], []
    for formato in formatos:
        if formato.get("protocol") in ("http", "https") and _de_fora(formato.get("url")):
            tem_imagem, tem_som = formato.get("vcodec") != "none", formato.get("acodec") != "none"
            if tem_imagem:
                (juntos if tem_som else so_imagem).append(formato)
            elif tem_som:
                so_som.append(formato)

    if any(_linhas(f) <= 720 for f in juntos + so_imagem):
        juntos, so_imagem = ([f for f in grupo if _linhas(f) <= 720] for grupo in (juntos, so_imagem))
    original = max(map(_idioma, juntos + so_som), default=0)
    bons = [f for f in juntos if 480 <= _linhas(f) <= 720 and _idioma(f) == original]
    if not bons and so_imagem and so_som:
        return min(so_imagem, key=_ordem_da_imagem)["url"], max(so_som, key=_nota_do_som)["url"]
    candidatos = bons or juntos or so_imagem
    if not candidatos:
        return "", ""
    return min(candidatos, key=lambda f: (-_idioma(f), _ordem_da_imagem(f)))["url"], ""


def _de_fora(endereco) -> bool:
    return bool(endereco_web(endereco)) and not _e_desta_maquina(urlsplit(endereco).hostname)


def _linhas(formato: dict) -> int:
    return int(formato.get("height") or 0)


def _idioma(formato: dict) -> int:
    """A faixa original vale mais que a dublagem automática; a taxa de bits não distingue uma da outra."""
    valor = formato.get("language_preference")
    return -1 if valor is None else int(valor)


def _ordem_da_imagem(formato: dict) -> tuple:
    """A menor vence. Até 720 linhas, H.264 e depois a maior; passando disso, a que passa menos."""
    linhas = _linhas(formato)
    outro_codec = not (formato.get("ext") == "mp4" and str(formato.get("vcodec") or "").startswith(("avc", "h264")))
    taxa = -(formato.get("tbr") or 0)
    return (0, outro_codec, -linhas, taxa) if linhas <= 720 else (1, linhas, outro_codec, taxa)


def _nota_do_som(formato: dict) -> tuple:
    return _idioma(formato), formato.get("ext") == "m4a", formato.get("tbr") or 0


# ---------------------------------------------------------------- abrir

def _abrir(p: dict, player) -> dict:
    dito = campo(p, "source").strip("\"'“”‘’ ")
    if not dito:
        raise Recusa("O que você quer ver?")
    pedido = _entender(dito)
    vez = _comecar(pedido.inicio_ms)
    if not pedido.fonte:
        threading.Thread(target=_abrir_depois, args=(player, vez, pedido), daemon=True, name="tocador-abrir").start()
        return {"detalhe": "O vídeo está a caminho e aparece na tela em alguns segundos, sem som.", "estado": "abrindo"}
    ficou = _entregar(player, vez, pedido.fonte, pedido.titulo, pedido.pagina)
    if not _terminar(vez):
        raise Recusa("Esse vídeo foi trocado ou fechado antes de abrir.", estado=_estado(player))
    if not ficou:
        raise Recusa(f'Não consegui passar "{pedido.titulo}" na tela: {MOTIVOS["tela"]}.', estado=_estado(player))
    return {"detalhe": f'"{pedido.titulo}" está na tela, sem som.', "estado": "tocando", "titulo": pedido.titulo}


def _abrir_depois(player, vez: _Abertura, pedido: _Pedido) -> None:
    achado = resolver(pedido.alvo)
    motivo = achado.get("motivo", "")
    if not motivo and not _entregar(player, vez, achado["video"], achado["titulo"], achado["pagina"], achado["som"],
                                    ESPERA_DEPOIS_S):
        motivo = "tela"
    if not _terminar(vez) or not motivo:
        return
    abriu = "Abri a página dele no navegador." if endereco_web(pedido.alvo) else "Abri a busca do YouTube no navegador."
    no_navegador = abriu if abrir_pagina(pedido.pagina) else "O navegador também não abriu."
    dizer(player, "Tell the user, in one short sentence in their own language: não deu para passar o vídeo na tela do "
                  f"Jarvis, porque {MOTIVOS[motivo]}. {no_navegador}")


# ---------------------------------------------------------------- comandar

def _segundos(p: dict) -> float | None:
    try:
        valor = float(campo(p, "seconds").replace(",", "."))
    except ValueError:
        return None
    return max(-MAIS_LONGE_S, min(valor, MAIS_LONGE_S)) if math.isfinite(valor) else None


def _fechar(_p: dict, player) -> dict:
    global _abrindo
    with _trava:
        vez, _abrindo = _abrindo, None
        na_tela = _ha_video(player, vez)
        if na_tela:
            player.stop_video()
    if na_tela:
        outro = " e cancelei o que estava abrindo" if vez and not vez.entregue else ""
        return {"detalhe": f"Fechei o vídeo{outro}.", "estado": "fechado"}
    if vez:
        return {"detalhe": "Cancelei o vídeo antes de ele abrir.", "estado": "fechado"}
    raise Recusa("Não há vídeo na tela.", estado="nada")


def _ha_video(player, vez: _Abertura | None) -> bool:
    return bool(player.video_is_playing()) or bool(vez and vez.entregue)


def _comandar(acao: str, p: dict, player) -> dict:
    """Vale para o vídeo da tela, de quem quer que seja. Sem nenhum, som e posição ficam guardados para o que está abrindo."""
    segundos = _segundos(p)
    if acao == "seek" and segundos is None:
        raise Recusa("Para que ponto do vídeo? Diga o minuto.")
    with _trava:
        if _ha_video(player, _abrindo):
            return {**_mandar(acao, segundos, player), "estado": _estado(player, acao)}
        if _abrindo is None:
            raise Recusa("Não há vídeo na tela.", estado="nada")
        return {**_guardar(acao, segundos, _abrindo), "estado": "abrindo"}


def _mandar(acao: str, segundos: float | None, player) -> dict:
    if acao in ("mute", "unmute"):
        player.set_video_muted(acao == "mute")
        return {"detalhe": "Tirei o som do vídeo." if acao == "mute" else
                "Liguei o som do vídeo. Enquanto ele toca, o microfone fica fechado; pausar ou tirar o som devolve."}
    if acao in ("pause", "resume"):
        player.pause_video(acao == "pause")
        return {"detalhe": "Pausei o vídeo." if acao == "pause" else "O vídeo voltou a tocar."}
    if acao == "seek":
        ponto = max(0.0, segundos)
        player.seek_video(int(ponto * 1000), False)
        return {"detalhe": f"Fui para {relogio(ponto)}."}
    pulo = abs(segundos or 0) or PULO_S
    player.seek_video(int(pulo * 1000) * (1 if acao == "forward" else -1), True)
    quanto = f"{pulo:g} segundo{'' if pulo == 1 else 's'}".replace(".", ",")
    return {"detalhe": f"{'Avancei' if acao == 'forward' else 'Voltei'} {quanto}."}


def _guardar(acao: str, segundos: float | None, vez: _Abertura) -> dict:
    if acao in ("mute", "unmute"):
        vez.mudo = acao == "mute"
        return {"detalhe": f"O vídeo ainda está abrindo; ele entra {'sem' if vez.mudo else 'com'} som."
                           + ("" if vez.mudo else " Enquanto o som toca, o microfone fica fechado.")}
    if acao == "seek":
        ponto = max(0.0, segundos)
        vez.inicio_ms = int(ponto * 1000)
        return {"detalhe": f"O vídeo ainda está abrindo; ele vai começar em {relogio(ponto)}."}
    raise Recusa("O vídeo ainda está abrindo. Peça de novo quando ele aparecer.", estado="abrindo")


def _estado(player, acao: str = "") -> str:
    """O que está na tela. Depois de pausar ou retomar vale o que se mandou, que a janela demora a refletir."""
    if acao in ("pause", "resume"):
        return "pausado" if acao == "pause" else "tocando"
    if not acao and not player.video_is_playing():
        return "nada" if _abrindo is None else "abrindo"
    pausado = getattr(player, "video_is_paused", None)
    return "pausado" if callable(pausado) and pausado() else "tocando"


# ---------------------------------------------------------------- ferramenta

_SINONIMOS = {"": "play", "close": "stop", "hide": "stop", "sound_on": "unmute", "sound_off": "mute"}
_ACOES = tuple(SCHEMA["properties"]["action"]["enum"])


def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    p = parametros(parameters)
    dita = nome_da_acao(p)
    acao = _SINONIMOS.get(dita, dita)
    if not callable(getattr(player, "show_video", None)):
        return responder(False, "Aqui não há tela do Jarvis para passar vídeo.", estado="nada")
    if acao not in _ACOES:
        if not campo(p, "source"):
            return responder(False, f'Não conheço a ação "{dita}" no vídeo. As que existem são {", ".join(_ACOES)}.')
        acao = "play"
    registrar(player, f"Vídeo: {acao}")
    if acao == "play":
        return atender(acao, _abrir, p, player)
    if acao == "stop":
        return atender(acao, _fechar, p, player)
    return atender(acao, _comandar, acao, p, player)
