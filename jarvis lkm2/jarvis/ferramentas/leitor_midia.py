"""Áudio e vídeo pelo ffmpeg: informar, cortar, converter, comprimir, tirar o som ou um quadro, e transcrever.

O ffmpeg pode dizer que deu certo e deixar um arquivo sem imagem nem som. Por isso toda saída é
aberta de novo antes de o Jarvis dizer que está pronta.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import NamedTuple

from jarvis import plataforma
from jarvis.ferramentas import arquivos
from jarvis.ferramentas.arquivos import Recusa
from jarvis.ferramentas.leitor_base import (Acao, Tipo, Trabalho, em_portugues, nome_limpo, numero, qualidade, responder_sobre,
                                            rodar_programa, saida)
from jarvis.ferramentas.leitor_transcricao import contar, ouvir

_FALTA_FFMPEG = "Para mexer em áudio e vídeo, falta instalar o ffmpeg."
_LER = ("-protocol_whitelist", "file")      # um arquivo disfarçado de vídeo não pode mandar abrir endereço da internet
_CONSULTA_S = 10
_LONGO_S = 1800

# Como gravar em cada formato, com qualidade alta.
_SOM = {
    "mp3": ("-c:a", "libmp3lame", "-q:a", "2"),
    "wav": ("-c:a", "pcm_s16le"),
    "m4a": ("-c:a", "aac", "-b:a", "192k"),
    "aac": ("-c:a", "aac", "-b:a", "192k"),
    "flac": ("-c:a", "flac"),
    "ogg": ("-c:a", "libopus", "-b:a", "128k"),
    "opus": ("-c:a", "libopus", "-b:a", "128k"),
    "wma": ("-c:a", "wmav2", "-b:a", "192k"),
}
_H264 = ("-c:v", "libx264", "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:a", "aac", "-b:a", "160k")
_IMAGEM = {
    **dict.fromkeys(("mp4", "m4v", "mov"), (*_H264, "-crf", "20", "-movflags", "+faststart")),
    "mkv": (*_H264, "-crf", "20"),
    "webm": ("-c:v", "libvpx-vp9", "-crf", "31", "-b:v", "0", "-row-mt", "1", "-cpu-used", "4", "-c:a", "libopus", "-b:a", "128k"),
    "avi": ("-c:v", "mpeg4", "-q:v", "4", "-c:a", "libmp3lame", "-q:a", "3"),
}


# ---------------------------------------------------------------- conhecer o arquivo

class Ficha(NamedTuple):
    duracao: float | None
    video: dict | None
    audio: dict | None


def _examinar(arquivo: Path) -> Ficha | None:
    """O que o ffprobe conta do arquivo; None se ele falta ou não entendeu."""
    ffprobe = plataforma.achar_programa("ffprobe")
    if not ffprobe:
        return None
    try:
        feito = rodar_programa([ffprobe, "-v", "error", *_LER, "-of", "json", "-show_format", "-show_streams",
                                arquivo.resolve()], _CONSULTA_S)
        lido = json.loads(feito.stdout or b"{}")
    except (Recusa, OSError, ValueError):
        return None
    if feito.returncode or not isinstance(lido, dict):
        return None
    trilhas = lido.get("streams") or []

    def primeira(tipo: str) -> dict | None:
        # A capa de um disco também aparece como vídeo.
        return next((trilha for trilha in trilhas if trilha.get("codec_type") == tipo
                     and not (trilha.get("disposition") or {}).get("attached_pic")), None)
    return Ficha(numero((lido.get("format") or {}).get("duration")), primeira("video"), primeira("audio"))


def _exigir(t: Trabalho, trilha: str) -> Ficha:
    """A ficha de um arquivo em que há com o que trabalhar. Sem ffprobe, segue às cegas."""
    ficha = _examinar(t.arquivo)
    if ficha is None:
        if plataforma.achar_programa("ffprobe"):
            raise Recusa(f"Não consegui abrir {t.nome}. O arquivo parece estar com defeito.")
        return Ficha(None, None, None)
    if getattr(ficha, trilha) is None:
        raise Recusa(f"{t.nome} não tem {'som' if trilha == 'audio' else 'imagem'}.")
    return ficha


def _dito_em_tempo(segundos: float) -> str:
    minutos, resto = divmod(round(segundos), 60)
    horas, minutos = divmod(minutos, 60)
    partes = [f"{quanto} {nome}{'s' if quanto > 1 else ''}" for quanto, nome in
              ((horas, "hora"), (minutos, "minuto"), (resto, "segundo")) if quanto]
    if not partes:
        return "menos de 1 segundo"
    return " e ".join([", ".join(partes[:-1]), partes[-1]] if len(partes) > 1 else partes)


def _informar(t: Trabalho) -> dict:
    ficha = _examinar(t.arquivo)
    if ficha is None:
        return t.pronto(f"{t.nome} tem {t.tamanho}. Não consegui ver a duração nem o formato.", dados={"tamanho": t.tamanho})
    dados: dict = {"tamanho": t.tamanho}
    detalhes = []
    if ficha.duracao:
        dados["duracao_s"] = round(ficha.duracao, 2)
        detalhes.append(_dito_em_tempo(ficha.duracao))
    if ficha.video:
        medidas = _dados_da_imagem(ficha.video)
        dados |= medidas
        detalhes.append(f"{medidas['largura']} por {medidas['altura']} pixels")
        if "quadros_por_segundo" in medidas:
            detalhes.append(f"{em_portugues(medidas['quadros_por_segundo'])} quadros por segundo")
    if ficha.audio:
        dados |= {"canais": ficha.audio.get("channels"), "taxa_hz": int(numero(ficha.audio.get("sample_rate")) or 0)}
        if not ficha.video:
            canais = {1: "mono", 2: "estéreo"}.get(dados["canais"], f"{dados['canais']} canais")
            detalhes += [canais, f"{em_portugues(dados['taxa_hz'])} Hz"]
    elif ficha.video:
        detalhes.append("sem som")
    return t.pronto(f"{t.nome}: {', '.join([*detalhes, t.tamanho])}.", dados=dados)


def _dados_da_imagem(trilha: dict) -> dict:
    largura, altura = trilha.get("width") or 0, trilha.get("height") or 0
    giros = [numero(dado.get("rotation")) or 0 for dado in trilha.get("side_data_list") or []]
    if any(giro % 180 for giro in giros):      # o celular grava deitado e anota que é para girar
        largura, altura = altura, largura
    dados = {"largura": largura, "altura": altura}
    cima, _, baixo = str(trilha.get("avg_frame_rate") or "").partition("/")
    if numero(cima) and numero(baixo or 1):
        dados["quadros_por_segundo"] = round(numero(cima) / numero(baixo or 1), 2)
    return dados


# ---------------------------------------------------------------- tempos

_TEMPO = re.compile(r"(?:(?:(\d+):)?(\d+):)?(\d+(?:\.\d+)?)s?")


def _instante(t: Trabalho, campo: str) -> float | None:
    """Os segundos pedidos: 90, 90.5, 1:30 ou 00:01:30. None se não veio."""
    dito = arquivos.texto(t.p, campo).lower()
    if not dito:
        return None
    lido = _TEMPO.fullmatch(dito.replace(",", "."))
    if not lido:
        raise Recusa(f'Não entendi o tempo "{dito[:30]}". Diga em segundos, ou como 1:30.')
    horas, minutos, segundos = (float(parte or 0) for parte in lido.groups())
    return horas * 3600 + minutos * 60 + segundos


def _intervalo(t: Trabalho, duracao: float | None) -> tuple[float, float | None]:
    """Começo e fim do corte. O fim só fica em aberto quando não se sabe a duração."""
    comeco, fim = _instante(t, "start") or 0.0, _instante(t, "end")
    if not comeco and fim is None:
        raise Recusa("Diga de onde até onde devo cortar.")
    if duracao and comeco >= duracao:
        raise Recusa(f"{t.nome} só tem {_dito_em_tempo(duracao)}, e o corte começaria depois disso.")
    if fim is not None and fim <= comeco:
        raise Recusa("O fim do corte precisa vir depois do começo.")
    return comeco, min(fim or duracao, duracao) if duracao else fim


def _trecho(comeco: float, fim: float | None) -> list:
    """As opções do corte, para pôr antes da entrada: ali o ffmpeg pula direto para o ponto, sem ler tudo até lá."""
    return ["-ss", f"{comeco:.3f}", *(["-t", f"{fim - comeco:.3f}"] if fim is not None else [])]


# ---------------------------------------------------------------- produzir

def _produzir(t: Trabalho, sufixo: str, extensao: str, opcoes: list, prazo_s: float, trilha: str, antes: list = ()) -> Path:
    """Roda o ffmpeg e só entrega um arquivo que tem mesmo a trilha esperada."""
    ffmpeg = _exigir_ffmpeg()
    with saida(t, sufixo, extensao) as destino:
        feito = rodar_programa([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", *_LER, *antes, "-i",
                                t.arquivo.resolve(), *opcoes, "-y", destino.resolve()], prazo_s)
        if feito.returncode or not _aproveitavel(destino, trilha):
            raise Recusa(_por_que_falhou(t, feito.stderr or b""))
    return destino


def _exigir_ffmpeg() -> str:
    ffmpeg = plataforma.achar_programa("ffmpeg")
    if not ffmpeg:
        raise Recusa(_FALTA_FFMPEG)
    return ffmpeg


def _aproveitavel(destino: Path, trilha: str) -> bool:
    if not destino.stat().st_size:
        return False
    if trilha == "quadro" or not plataforma.achar_programa("ffprobe"):
        return True
    ficha = _examinar(destino)
    return bool(ficha and ficha.duracao and getattr(ficha, trilha))


def _por_que_falhou(t: Trabalho, erro: bytes) -> str:
    dito = erro.decode("utf-8", "replace")
    print(f"[Leitor] o ffmpeg falhou: {dito.replace(str(t.arquivo.resolve().parent), '')[-160:].strip()}")
    for pista, frase in (("No space left", "O disco encheu no meio do trabalho, então não deixei nada pela metade."),
                         ("Unknown encoder", "O ffmpeg deste computador não grava nesse formato."),
                         ("Invalid data found", f"Não consegui ler {t.nome} até o fim. O arquivo parece estar com defeito.")):
        if pista in dito:
            return frase
    return f"O ffmpeg não conseguiu fazer isso com {t.nome}, então não gravei nada."


# ---------------------------------------------------------------- áudio

def _cortar_audio(t: Trabalho) -> dict:
    _exigir_ffmpeg()
    comeco, fim = _intervalo(t, _exigir(t, "audio").duracao)
    ate = f"{int(fim)}s" if fim is not None else "fim"
    destino = _produzir(t, f"trim_{int(comeco)}s_{ate}", t.arquivo.suffix, ["-map", "0:a:0", *_SOM[t.extensao]], _LONGO_S,
                        "audio", _trecho(comeco, fim))
    return t.pronto(f"Cortei {t.nome}: o trecho está em {destino.name}.", arquivo=str(destino))


def _converter_audio(t: Trabalho) -> dict:
    return _converter_para(t, "mp3", _SOM, "audio")


def _converter_para(t: Trabalho, padrao: str, formatos: dict[str, tuple], trilha: str) -> dict:
    pedido = arquivos.texto(t.p, "format").lower().lstrip(".") or padrao
    if pedido not in formatos:
        raise Recusa(f"Não converto para {pedido[:20]}. Os formatos que faço são {', '.join(formatos)}.")
    _exigir_ffmpeg()
    if pedido in _SOM:
        trilha = "audio"
    _exigir(t, trilha)
    mapa = ["-map", "0:a:0"] if trilha == "audio" else _TODAS_AS_TRILHAS
    destino = _produzir(t, "converted", f".{pedido}", [*mapa, *formatos[pedido]], _LONGO_S, trilha)
    return t.pronto(f"Converti {t.nome} para {destino.name}.", arquivo=str(destino))


# ---------------------------------------------------------------- vídeo

# "V" maiúsculo deixa de fora a capa; a interrogação aceita vídeo sem som.
_TODAS_AS_TRILHAS = ["-map", "0:V:0", "-map", "0:a?"]


def _cortar_video(t: Trabalho) -> dict:
    _exigir_ffmpeg()
    comeco, fim = _intervalo(t, _exigir(t, "video").duracao)
    destino = _produzir(t, "trim", t.arquivo.suffix, [*_TODAS_AS_TRILHAS, "-map", "0:s?", "-c", "copy"], 600,
                        "video", _trecho(comeco, fim))
    if comeco:
        t.notas.append("O começo pode variar um pouco do ponto que você pediu, porque cortei sem perder qualidade.")
    return t.pronto(f"Cortei {t.nome}: o trecho está em {destino.name}.", arquivo=str(destino))


def _tirar_som(t: Trabalho) -> dict:
    _exigir_ffmpeg()
    _exigir(t, "audio")
    destino = _produzir(t, "audio", ".mp3", ["-map", "0:a:0", "-c:a", "libmp3lame", "-q:a", "0"], 300, "audio")
    return t.pronto(f"Tirei o som de {t.nome}. Está em {destino.name}.", arquivo=str(destino))


def _tirar_quadro(t: Trabalho) -> dict:
    _exigir_ffmpeg()
    duracao = _exigir(t, "video").duracao
    pedido = _instante(t, "timestamp")
    if pedido is None:
        pedido = min(1.0, duracao / 2) if duracao else 1.0
    if duracao and pedido >= duracao:
        raise Recusa(f"{t.nome} só tem {_dito_em_tempo(duracao)}; não há quadro nesse ponto.")
    escrito = nome_limpo(arquivos.texto(t.p, "timestamp")) or "1"
    # Sem -update, um "%" no nome do vídeo seria lido como numeração de quadros.
    destino = _produzir(t, f"frame_{escrito}", ".jpg", ["-map", "0:V:0", "-frames:v", "1", "-update", "1", "-q:v", "2"], 30,
                        "quadro", _trecho(pedido, None))
    return t.pronto(f"Guardei o quadro de {t.nome} em {destino.name}.", arquivo=str(destino))


def _comprimir(t: Trabalho) -> dict:
    _exigir_ffmpeg()
    _exigir(t, "video")
    # No x264 a escala é ao contrário: 18 é quase o original e 40 é ruim.
    crf = round(40 - (qualidade(t.p, 60) - 1) * 22 / 99)
    destino = _produzir(t, "compressed", ".mp4", [*_TODAS_AS_TRILHAS, *_H264, "-crf", crf, "-movflags", "+faststart"],
                        _LONGO_S, "video")
    antes, depois = t.tamanho, arquivos.tamanho(destino.stat().st_size)
    if destino.stat().st_size >= t.arquivo.stat().st_size:
        t.notas.append("Não ficou menor: o original já estava bem comprimido.")
    return t.pronto(f"O vídeo foi de {antes} para {depois}, em {destino.name}.", arquivo=str(destino), antes=antes,
                    depois=depois)


# ---------------------------------------------------------------- fala

def _transcrever(e_video: bool, t: Trabalho) -> dict:
    """A transcrição e, se veio um pedido junto, a resposta a ele a partir do que foi dito."""
    if e_video:
        _exigir_ffmpeg()
    ficha = _examinar(t.arquivo)
    if ficha and not ficha.audio:
        raise Recusa(f"{t.nome} não tem som.")
    feita, guardado = ouvir(t, e_video)      # um áudio que o ffprobe não entende ainda pode servir ao modelo
    if not t.instrucao:
        return contar(t, feita, guardado)
    if guardado:
        t.notas.append(f"A transcrição está em {guardado.name}.")
    fala = feita.texto
    try:
        resposta = responder_sobre(t, fala[:t.como.limite], len(fala) > t.como.limite)
    except Recusa as motivo:
        raise Recusa(f"{motivo} A transcrição ficou pronta, em {guardado.name}." if guardado else str(motivo)) from None
    return {"modelo": feita.modelo, **({"arquivo": str(guardado)} if guardado else {}), **resposta}


def _so_com_pedido(e_video: bool, oferta: str, t: Trabalho) -> dict:
    if not t.instrucao:
        raise Recusa(f"Não sei fazer isso com {t.nome}. Posso {oferta}.")
    return _transcrever(e_video, t)


def _acoes_de_fala(e_video: bool, oferta: str) -> tuple[Acao, Acao]:
    com_modelo: Callable[..., Acao] = partial(Acao, limite=200_000, demorada=True)
    return (com_modelo(partial(_transcrever, e_video), tarefa="Atenda ao pedido do usuário a partir desta transcrição."),
            com_modelo(partial(_so_com_pedido, e_video, oferta)))


_transcrever_audio, _livre_do_audio = _acoes_de_fala(
    False, "transcrever, cortar, converter ou dizer a duração. Também respondo a uma pergunta sobre o que foi dito")
_transcrever_video, _livre_do_video = _acoes_de_fala(
    True, "transcrever, cortar, comprimir, converter, tirar o som, tirar um quadro ou dizer a duração. Também respondo a "
          "uma pergunta sobre o que foi dito")

AUDIO = Tipo("áudio", frozenset(_SOM), "transcribe", {
    "transcribe": _transcrever_audio,
    "info": Acao(_informar),
    "convert": Acao(_converter_audio, demorada=True),
    "trim": Acao(_cortar_audio),
}, _livre_do_audio)

VIDEO = Tipo("vídeo", frozenset("mp4 m4v mov mkv avi webm wmv flv 3gp mts m2ts".split()), "info", {
    "info": Acao(_informar),
    "trim": Acao(_cortar_video),
    "extract_audio": Acao(_tirar_som),
    "extract_frame": Acao(_tirar_quadro),
    "compress": Acao(_comprimir, demorada=True),
    "convert": Acao(lambda t: _converter_para(t, "mp4", {**_IMAGEM, **_SOM}, "video"), demorada=True),
    "transcribe": _transcrever_video,
}, _livre_do_video)
