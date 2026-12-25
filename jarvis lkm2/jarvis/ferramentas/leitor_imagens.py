"""Imagens: contar o que mostram, ler o que está escrito, redimensionar, converter e comprimir."""

from __future__ import annotations

import io
import tempfile
from functools import partial
from pathlib import Path

from jarvis import plataforma
from jarvis.ferramentas import arquivos
from jarvis.ferramentas.arquivos import Recusa
from jarvis.ferramentas.leitor_base import (Acao, Tipo, Trabalho, abrindo, anexo, entregar, numero, perguntar, qualidade,
                                            rodar_programa, saida)

_LADO_PARA_O_MODELO = 3072
_BYTES_PARA_O_MODELO = 8 * 1024 * 1024
_MAX_LADO = 20_000
_HEIC = frozenset({"heic", "heif"})
_FORMATOS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP", "bmp": "BMP", "tiff": "TIFF", "tif": "TIFF",
             "gif": "GIF", "ico": "ICO", "pdf": "PDF"}
_SEM_TRANSPARENCIA = frozenset({"JPEG", "BMP", "PDF"})
_GUARDAM_PERFIL = frozenset({"JPEG", "PNG", "WEBP", "TIFF"})
_CORES = {"RGB": "colorida", "RGBA": "colorida com transparência", "L": "tons de cinza", "LA": "cinza com transparência",
          "P": "paleta de cores", "CMYK": "cores de impressão", "1": "preto e branco"}
_ROTACAO = 0x0112      # etiqueta em que a câmera anota como o aparelho estava virado


# ---------------------------------------------------------------- abrir e gravar

def _abrir(t: Trabalho):
    """A imagem na posição em que foi tirada, com o formato original em `format`."""
    if t.extensao not in _HEIC:
        return _carregar(t, t.arquivo)
    conversor = plataforma.achar_programa("sips") if plataforma.MAC else ""
    if not conversor:
        raise Recusa(f"Não abro {t.nome}: fotos em HEIC só consigo abrir no Mac. Salve como jpg e me mande de novo.")
    with tempfile.TemporaryDirectory(prefix="jarvis_foto_") as pasta:
        copia = Path(pasta) / "foto.png"
        feito = rodar_programa([conversor, "-s", "format", "png", t.arquivo.resolve(), "--out", copia], 60)
        if feito.returncode or not copia.exists():
            raise Recusa(f"Não consegui abrir {t.nome}. O arquivo parece estar com defeito.")
        imagem = _carregar(t, copia)
    imagem.format = "HEIC"
    return imagem


def _carregar(t: Trabalho, arquivo: Path):
    with abrindo(t, "Pillow"):
        from PIL import Image, ImageOps
        try:
            with Image.open(arquivo) as crua:
                crua.load()
                if getattr(crua, "n_frames", 1) > 1:
                    t.notas.append("Ela tem vários quadros, e usei só o primeiro.")
                virada = ImageOps.exif_transpose(crua)
                virada.format = crua.format
                return virada
        except Image.DecompressionBombError:
            raise Recusa(f"{t.nome} tem pixels demais para eu abrir com segurança.") from None


def _transparente(imagem) -> bool:
    return imagem.mode in ("RGBA", "LA", "PA") or "transparency" in imagem.info


def _sobre_branco(imagem):
    from PIL import Image
    if not _transparente(imagem):
        return imagem.convert("RGB")
    camada = imagem.convert("RGBA")
    fundo = Image.new("RGB", camada.size, "white")
    fundo.paste(camada, mask=camada.getchannel("A"))
    return fundo


def _codificar(imagem, destino, formato: str, **opcoes) -> None:
    """Grava no formato pedido, com o que ele aceita: sem transparência no JPEG e com o perfil de cor quando cabe."""
    perfil = imagem.info.get("icc_profile") if imagem.mode in ("RGB", "RGBA") else None
    if formato in _SEM_TRANSPARENCIA:
        imagem = _sobre_branco(imagem)
    elif imagem.mode not in ("RGB", "RGBA", "L", "LA", "P", "1"):
        imagem = imagem.convert("RGB")
    if perfil and formato in _GUARDAM_PERFIL:
        opcoes["icc_profile"] = perfil
    try:
        imagem.save(destino, formato, **opcoes)
    except (ValueError, KeyError) as erro:
        print(f"[Leitor] a Pillow não gravou {formato}: {str(erro)[:160]}")
        raise Recusa(f"Não consegui gravar esta imagem em {formato}. Ela pode ser grande demais para o formato.") from None


# ---------------------------------------------------------------- perguntas ao modelo

def _para_o_modelo(t: Trabalho) -> tuple[bytes, str]:
    """Os bytes que o modelo recebe: os do arquivo, se servem, ou uma cópia menor num formato que ele lê."""
    imagem = _abrir(t)
    tipo = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}.get(imagem.format)
    if tipo and max(imagem.size) <= _LADO_PARA_O_MODELO and t.arquivo.stat().st_size <= _BYTES_PARA_O_MODELO \
            and not _estava_virada(t.arquivo):
        return t.arquivo.read_bytes(), tipo
    from PIL import Image
    if imagem.mode == "P":
        imagem = imagem.convert("RGBA")
    imagem.thumbnail((_LADO_PARA_O_MODELO, _LADO_PARA_O_MODELO), Image.Resampling.LANCZOS)
    memoria = io.BytesIO()
    _codificar(imagem, memoria, "JPEG", quality=90)
    return memoria.getvalue(), "image/jpeg"


def _estava_virada(arquivo: Path) -> bool:
    from PIL import Image
    with Image.open(arquivo) as crua:
        return crua.getexif().get(_ROTACAO, 1) != 1


def _olhar(t: Trabalho) -> dict:
    return entregar(t, perguntar(t, anexos=[anexo(*_para_o_modelo(t))]))


# ---------------------------------------------------------------- transformar

def _medida(t: Trabalho, campo: str, nome: str) -> float | None:
    """A medida pedida. Zero é o mesmo que não pedir: é o que o modelo manda quando não tem o que mandar."""
    if not arquivos.texto(t.p, campo):
        return None
    valor = numero(t.p.get(campo))
    if valor is None or valor < 0:
        raise Recusa(f"Não entendi {nome}: preciso de um número maior que zero.")
    return valor or None


def _novo_tamanho(t: Trabalho, largura: int, altura: int) -> tuple[int, int]:
    escala, l, a = (_medida(t, *par) for par in (("scale", "a escala"), ("width", "a largura"), ("height", "a altura")))
    if escala:
        l, a = largura * escala, altura * escala
    elif not l and not a:
        raise Recusa("Diga a largura, a altura ou a escala que você quer.")
    l, a = l or largura * a / altura, a or altura * l / largura
    if max(l, a) > _MAX_LADO:
        raise Recusa(f"Fica grande demais: vou até {_MAX_LADO // 1000} mil pixels de lado.")
    return max(1, round(l)), max(1, round(a))


def _redimensionar(t: Trabalho) -> dict:
    imagem = _abrir(t)
    largura, altura = _novo_tamanho(t, *imagem.size)
    from PIL import Image
    if imagem.mode in ("P", "1"):      # cores de paleta não se misturam: a redução sairia serrilhada
        imagem = imagem.convert("RGBA" if _transparente(imagem) else "RGB")
    menor = imagem.resize((largura, altura), Image.Resampling.LANCZOS)
    formato = _FORMATOS.get(t.extensao, "JPEG")
    extensao = t.arquivo.suffix if t.extensao in _FORMATOS else ".jpg"
    with saida(t, f"resized_{largura}x{altura}", extensao) as destino:
        _codificar(menor, destino, formato, **_BOA_QUALIDADE.get(formato, {}))
    return t.pronto(f"Pronto: {destino.name}, com {largura} por {altura} pixels.", arquivo=str(destino))


_BOA_QUALIDADE = {"JPEG": {"quality": 92}, "WEBP": {"quality": 92}}


def _converter(t: Trabalho) -> dict:
    pedido = arquivos.texto(t.p, "format").lower().lstrip(".") or "png"
    if pedido not in _FORMATOS:
        raise Recusa(f"Não converto imagem para {pedido}. Os formatos que faço são jpg, png, webp, bmp, tiff, gif, ico "
                     "e pdf.")
    imagem = _abrir(t)
    with saida(t, "converted", f".{pedido}") as destino:
        _codificar(imagem, destino, _FORMATOS[pedido], **_BOA_QUALIDADE.get(_FORMATOS[pedido], {}))
    return t.pronto(f"Converti {t.nome} para {destino.name}.", arquivo=str(destino))


def _comprimir(t: Trabalho) -> dict:
    imagem, nota = _abrir(t), qualidade(t.p, 70)
    with saida(t, f"compressed_q{nota}", ".jpg") as destino:
        _codificar(imagem, destino, "JPEG", quality=nota, optimize=True)
    antes, depois = t.tamanho, arquivos.tamanho(destino.stat().st_size)
    if destino.stat().st_size >= t.arquivo.stat().st_size:
        t.notas.append("Não ficou menor: a original já estava bem comprimida.")
    return t.pronto(f"A imagem foi de {antes} para {depois}, em {destino.name}.", arquivo=str(destino), antes=antes,
                    depois=depois)


def _informar(t: Trabalho) -> dict:
    imagem = _abrir(t)
    largura, altura = imagem.size
    cor = _CORES.get(imagem.mode, imagem.mode)
    return t.pronto(f"{t.nome} é {imagem.format}, com {largura} por {altura} pixels, {cor}, e tem {t.tamanho}.",
                    dados={"formato": imagem.format, "largura": largura, "altura": altura, "modo_de_cor": cor,
                           "tamanho": t.tamanho})


_do_modelo = partial(Acao, _olhar, gravar_acima=500, sufixo="result")
_so_o_texto = _do_modelo(tarefa="Copie todo o texto que aparece na imagem, exatamente como está escrito, sem comentar nem "
                                "corrigir. Se não houver texto, diga isso.")

IMAGEM = Tipo("imagem", _HEIC | (_FORMATOS.keys() - {"pdf"}), "describe", {
    "describe": _do_modelo(tarefa="Conte o que esta imagem mostra, do mais importante para os detalhes."),
    "ocr": _so_o_texto,
    "extract_text": _so_o_texto,
    "read": _do_modelo(tarefa="Copie todo o texto da imagem, sem comentar, mantendo a disposição: colunas, tabelas e recuos "
                              "no lugar em que estão. Se não houver texto, diga isso."),
    "analyze": _do_modelo(tarefa="Estude esta imagem a fundo: o que há nela, como foi feita (luz, enquadramento, cores, "
                                 "técnica), o que comunica e o que chama atenção."),
    "resize": Acao(_redimensionar),
    "convert": Acao(_converter),
    "compress": Acao(_comprimir),
    "info": Acao(_informar),
}, _do_modelo())
