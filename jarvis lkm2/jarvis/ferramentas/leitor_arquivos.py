"""Entender ou transformar o arquivo que a pessoa entregou, conforme o tipo dele.

O tipo sai da extensão, e cada um tem a sua tabela de ações nos módulos leitor_*. Aqui se acha o
arquivo, se conferem as travas e se escolhe a ação. O original nunca é alterado: o que se produz
vai para um arquivo novo ao lado dele.
"""

from __future__ import annotations

import json
from pathlib import Path

from jarvis import parte
from jarvis.ferramentas import arquivos
from jarvis.ferramentas import arquivos_travas as travas
from jarvis.ferramentas.arquivos import Recusa
from jarvis.ferramentas.leitor_base import Acao, Tipo, Trabalho
from jarvis.ferramentas.leitor_codigo import CODIGO, DESCONHECIDO, JSON, XML
from jarvis.ferramentas.leitor_compactados import COMPACTADO
from jarvis.ferramentas.leitor_documentos import APRESENTACAO, PDF, TEXTO, WORD
from jarvis.ferramentas.leitor_imagens import IMAGEM
from jarvis.ferramentas.leitor_midia import AUDIO, VIDEO
from jarvis.ferramentas.leitor_tabelas import TABELA

DESCRICAO = (
    "Reads, answers questions about or transforms a file: PDF, Word, text, slides, spreadsheet, image, audio, video, "
    "code, zip. With no file_path it uses the file the user last dropped on the window, so call it right away when they "
    "talk about it ('resume esse PDF', 'transcreve essa reunião', 'o que diz essa foto?', 'comprime esse vídeo'); never "
    "ask them for an action name. Put a free request in instruction, in the user's words ('separa os gastos por mês'), "
    "and leave action empty when none below fits; with both empty, each type does its usual job. Actions by type. PDF: "
    "summarize, analyze, reformat, translate_hint, extract_text, to_word, info. Word and text: summarize, analyze, "
    "reformat, to_bullet, fix, translate_hint, word_count, extract_text. Slides: summarize, analyze, extract_text. "
    "Spreadsheet and CSV: analyze, info, stats, filter, sort, convert. JSON and XML: analyze, summarize, extract, "
    "validate, format, and to_csv for JSON. Code: explain, review, summarize, test, fix, optimize, document, info, run "
    "(Python only). Image: describe, ocr, read (keeps the layout), analyze, resize, convert, compress, info. Audio: "
    "transcribe, info, convert, trim. Video: info, trim, extract_audio, extract_frame, compress, convert, transcribe. "
    "Zip and tar: list, extract. The original is never changed: the result goes to a new file beside it. Tell the user "
    "what detalhe says and answer from texto; if situacao is em_andamento, say it has started and that you will tell "
    "them when it is ready. Never say something was done unless ok is true. To move, rename or delete files use "
    "file_controller."
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "file_path": {"type": "STRING", "description": "Full path. Empty: the last file the user gave."},
        "action": {"type": "STRING", "description": "One of the actions of that file type. Empty: the usual one."},
        "instruction": {"type": "STRING", "description": "What the user wants from the file, in their own words."},
        "save": {"type": "BOOLEAN", "description": "false: do not save the text written about the file (default true)."},
        "format": {"type": "STRING",
                   "description": "convert: image jpg, png, webp, bmp, tiff, gif, ico, pdf; spreadsheet csv, xlsx, json; "
                                  "audio mp3, wav, m4a, aac, flac, ogg, opus, wma; video mp4, m4v, mov, mkv, webm, avi."},
        "quality": {"type": "INTEGER", "description": "compress: 1-100, higher looks better."},
        "width": {"type": "INTEGER", "description": "resize: pixels. Alone, the height follows the proportion."},
        "height": {"type": "INTEGER", "description": "resize: pixels. Alone, the width follows the proportion."},
        "scale": {"type": "NUMBER", "description": "resize: factor, 0.5 is half the size."},
        "start": {"type": "STRING", "description": "trim: seconds or HH:MM:SS. Empty: from the beginning."},
        "end": {"type": "STRING", "description": "trim: seconds or HH:MM:SS. Empty: to the end."},
        "timestamp": {"type": "STRING", "description": "extract_frame: seconds or HH:MM:SS (default 1 second)."},
        "vocabulary": {"type": "STRING",
                       "description": "transcribe: names, brands and jargon the user mentioned, separated by commas."},
        "language": {"type": "STRING",
                     "description": "transcribe: spoken language, such as pt-BR or en-US. Empty: detect it."},
        "column": {"type": "STRING", "description": "filter, sort: column name."},
        "value": {"type": "STRING", "description": "filter: what to compare with."},
        "condition": {"type": "STRING", "enum": ["equals", "contains", "gt", "lt"],
                      "description": "filter: default equals; gt and lt compare numbers."},
        "ascending": {"type": "BOOLEAN", "description": "sort: default true."},
        "destination": {"type": "STRING", "description": "extract: folder to open it in. Empty: beside the file."},
    },
}

if parte("ferramentas.codigo") is None:
    DESCRICAO = DESCRICAO.replace("document, info, run (Python only).", "document, info.")

_TIPOS = (PDF, WORD, TEXTO, APRESENTACAO, TABELA, JSON, XML, CODIGO, IMAGEM, AUDIO, VIDEO, COMPACTADO)
_POR_EXTENSAO = {extensao: tipo for tipo in _TIPOS for extensao in tipo.extensoes}
_PASSA_DE_SEGUNDOS = 5.0      # quanto a voz espera por um trabalho que costuma levar minutos


def _arquivo_pedido(p: dict, player) -> Path:
    pedido = arquivos.texto(p, "file_path") or str(getattr(player, "current_file", None) or "").strip()
    if not pedido:
        raise Recusa("Não recebi nenhum arquivo. Arraste um para a janela do Jarvis.")
    alvo = arquivos.resolver(pedido)
    if arquivos.sensivel(alvo):
        raise Recusa(travas.GUARDA_SENHAS)
    if not alvo.exists():
        raise Recusa(f"Não encontrei {alvo.name}. Ele pode ter mudado de lugar ou sido apagado; me mande de novo.")
    if alvo.is_dir():
        raise Recusa(f"{alvo.name} é uma pasta, e aqui eu cuido de um arquivo por vez. Para ver o que há nela, use "
                     "file_controller.")
    if not alvo.is_file():
        raise Recusa(f"{alvo.name} não é um arquivo comum, então não dá para ler.")
    return alvo


def _escolher(tipo: Tipo, acao: str, instrucao: str) -> Acao:
    """Sem ação, vale o pedido livre ou, sem ele, o costume do tipo. Ação fora da tabela também é um pedido livre."""
    if not acao and not instrucao:
        acao = tipo.padrao
    return tipo.acoes.get(acao, tipo.livre)


def _atender(p: dict, player) -> dict | str:
    arquivo = _arquivo_pedido(p, player)
    tipo = _POR_EXTENSAO.get(arquivo.suffix.lstrip(".").lower(), DESCONHECIDO)
    acao, instrucao = arquivos.texto(p, "action").lower(), arquivos.texto(p, "instruction")
    como = _escolher(tipo, acao, instrucao)
    # Uma ação fora da tabela é texto do usuário, e isso não vai para o registro.
    dita = acao if acao in tipo.acoes else "pedido livre" if acao or instrucao else tipo.padrao or "descobrir"
    arquivos.anotar(player, f"leitor, {dita}: {arquivo.name} ({tipo.nome})")
    trabalho = Trabalho(arquivo, p, como, acao, instrucao)
    return arquivos.com_prazo(lambda: como.fazer(trabalho), f"o trabalho com {arquivo.name}", player,
                              _PASSA_DE_SEGUNDOS if como.demorada else arquivos.RESPOSTA_S)


def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    p = parameters if isinstance(parameters, dict) else {}
    resposta = arquivos.tentar(lambda: _atender(p, player))
    # O pedido de confirmação já vem pronto para a voz.
    return resposta if isinstance(resposta, str) else json.dumps(resposta, ensure_ascii=False)
