"""Ler e transformar documentos: PDF, Word, texto corrido e apresentação."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing
from functools import partial

from jarvis import plataforma
from jarvis.ferramentas import arquivos
from jarvis.ferramentas.arquivos import Recusa
from jarvis.ferramentas.leitor_base import (Acao, Tipo, Trabalho, abrindo, anexo, contagem, em_portugues, entregar,
                                            gravar_texto, ler_texto, perguntar, previa, responder_sobre, rodar_programa,
                                            saida)

_SEM_LIMITE = 1 << 62
_PDF_PARA_O_MODELO = 20 * 1024 * 1024      # maior que isto não cabe num pedido
_CONTROLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")      # o que o XML do Word não aceita

_RESUMO = "Resuma: o essencial, em poucas linhas, para quem não vai ler o documento."
_ANALISE = ("Faça uma leitura crítica: o que o documento defende ou informa, em que se apoia, o que falta ou não fecha, e "
            "o que merece atenção de quem vai decidir algo com base nele.")
_OUTRA_LINGUA = ("O documento está em outra língua. Diga qual é e explique o conteúdo na língua do usuário. Não é preciso "
                 "traduzir palavra por palavra.")
_ARRUMAR = ("Devolva o conteúdo completo, arrumado para leitura: parágrafos refeitos, títulos e listas claros, sem quebras "
            "no meio das frases. Não resuma, não corte e não acrescente nada.")


def _juntar(pedacos: Iterable[str], limite: int) -> tuple[str, bool]:
    """Junta até passar do limite, sem gastar tempo com o resto do documento."""
    juntos, total = [], 0
    for pedaco in pedacos:
        juntos.append(pedaco)
        total += len(pedaco) + 2
        if total > limite + 2:
            break
    conteudo = "\n\n".join(juntos)
    return conteudo[:limite], len(conteudo) > limite


def _perguntar_com(extrair: Callable[[Trabalho, int], tuple[str, bool]], t: Trabalho) -> dict:
    return responder_sobre(t, *extrair(t, t.como.limite))


def _extrair_para_arquivo(extrair: Callable[[Trabalho, int], tuple[str, bool]], sufixo: str, vazio: str,
                          t: Trabalho) -> dict:
    conteudo, _ = extrair(t, _SEM_LIMITE)
    if not conteudo.strip():
        raise Recusa(vazio.format(nome=t.nome))
    destino = gravar_texto(t, sufixo, ".txt", conteudo)
    return t.pronto(f"Tirei o texto de {t.nome} e guardei em {destino.name}.", arquivo=str(destino), **previa(conteudo))


# ---------------------------------------------------------------- PDF

_DIGITALIZADO = "Não achei texto em {nome}. Deve ser um documento digitalizado, em que cada página é uma foto."


def _abrir_pdf(t: Trabalho):
    """O documento, com `pages` e `close`, seja qual for a biblioteca instalada."""
    protegido = Recusa(f"{t.nome} está protegido por senha. Salve uma cópia sem senha e me mande.")
    try:
        import pdfplumber
    except ImportError:
        from pypdf import PdfReader
        pdf = PdfReader(t.arquivo)
        if pdf.is_encrypted and not pdf.decrypt(""):
            raise protegido from None
        return pdf
    try:
        return pdfplumber.open(t.arquivo)
    except Exception as erro:
        if any("Password" in type(causa).__name__ for causa in (erro, *erro.args)):
            raise protegido from None
        raise


def _texto_do_pdf(t: Trabalho, limite: int) -> tuple[str, bool]:
    with abrindo(t, "pdfplumber"), closing(_abrir_pdf(t)) as pdf:
        return _juntar(_paginas(pdf), limite)


def _paginas(pdf) -> Iterator[str]:
    for pagina in pdf.pages:
        texto = (pagina.extract_text() or "").strip()
        if hasattr(pagina, "flush_cache"):
            pagina.flush_cache()      # num PDF de mil páginas, guardar todas esgota a memória
        if texto:
            yield texto


def _perguntar_sobre_pdf(t: Trabalho) -> dict:
    conteudo, cortado = _texto_do_pdf(t, t.como.limite)
    if conteudo.strip():
        return responder_sobre(t, conteudo, cortado)
    if t.arquivo.stat().st_size > _PDF_PARA_O_MODELO:
        raise Recusa(f"{_DIGITALIZADO.format(nome=t.nome)} E é grande demais para eu ler as fotos.")
    t.notas.append("É um documento digitalizado, então li as páginas como fotos.")
    return entregar(t, perguntar(t, anexos=[anexo(t.arquivo.read_bytes(), "application/pdf")]))


def _pdf_em_word(t: Trabalho) -> dict:
    conteudo, _ = _texto_do_pdf(t, _SEM_LIMITE)
    if not conteudo.strip():
        raise Recusa(_DIGITALIZADO.format(nome=t.nome))
    try:
        import docx
    except ImportError:
        raise Recusa("Para criar um arquivo do Word, falta instalar o componente python-docx.") from None
    documento = docx.Document()
    documento.add_heading(_CONTROLE.sub("", t.arquivo.stem), level=0)
    for bloco in re.split(r"\n\s*\n", _CONTROLE.sub("", conteudo)):
        documento.add_paragraph(bloco.strip())
    with saida(t, "converted", ".docx") as destino:
        documento.save(destino)
    return t.pronto(f"Passei {t.nome} para o Word: {destino.name}. Vai só o texto, sem as imagens.", arquivo=str(destino))


def _informar_pdf(t: Trabalho) -> dict:
    try:
        with abrindo(t, "pdfplumber"), closing(_abrir_pdf(t)) as pdf:
            paginas = len(pdf.pages)
    except Recusa as motivo:
        return t.pronto(f"{t.nome} tem {t.tamanho}. {motivo}", dados={"tamanho": t.tamanho})
    contagem = "1 página" if paginas == 1 else f"{paginas} páginas"
    return t.pronto(f"{t.nome} tem {contagem} e {t.tamanho}.", dados={"paginas": paginas, "tamanho": t.tamanho})


_do_pdf = partial(Acao, _perguntar_sobre_pdf, limite=50_000, gravar_acima=600)

PDF = Tipo("pdf", frozenset({"pdf"}), "summarize", {
    "summarize": _do_pdf(tarefa=_RESUMO, sufixo="summarize"),
    "analyze": _do_pdf(tarefa=_ANALISE, sufixo="analyze"),
    "translate_hint": _do_pdf(tarefa=_OUTRA_LINGUA, sufixo="translate_hint"),
    "reformat": _do_pdf(tarefa=_ARRUMAR, sufixo="reformat", inteiro=True),
    "extract_text": Acao(partial(_extrair_para_arquivo, _texto_do_pdf, "text", _DIGITALIZADO)),
    "to_word": Acao(_pdf_em_word),
    "info": Acao(_informar_pdf),
}, _do_pdf())


# ---------------------------------------------------------------- Word e texto

_VAZIO = "{nome} está vazio."


def _texto_do_word(t: Trabalho, limite: int) -> tuple[str, bool]:
    if t.extensao == "doc":
        conteudo = _word_antigo(t)
        return conteudo[:limite], len(conteudo) > limite
    with abrindo(t, "python-docx"):
        import docx
        return _juntar(_blocos_do_word(docx.Document(t.arquivo)), limite)


def _blocos_do_word(documento) -> Iterator[str]:
    """Parágrafos e tabelas na ordem em que aparecem; cada linha de tabela vira uma linha de texto."""
    for bloco in documento.iter_inner_content():
        if hasattr(bloco, "rows"):
            yield "\n".join(_linha_de_tabela(linha.cells) for linha in bloco.rows)
        elif bloco.text.strip():
            yield bloco.text


def _linha_de_tabela(celulas) -> str:
    vistas = []
    for celula in celulas:
        if not vistas or celula != vistas[-1]:      # célula mesclada aparece repetida
            vistas.append(celula)
    return " | ".join(" ".join(celula.text.split()) for celula in vistas)


def _word_antigo(t: Trabalho) -> str:
    conversor = plataforma.achar_programa("textutil") if plataforma.MAC else ""
    if not conversor:
        raise Recusa(f"{t.nome} está no formato antigo do Word. Salve como docx e me mande de novo.")
    feito = rodar_programa([conversor, "-convert", "txt", "-encoding", "UTF-8", "-stdout", t.arquivo.resolve()], 60)
    if feito.returncode:
        raise Recusa(f"Não consegui abrir {t.nome}. Salve como docx e me mande de novo.")
    return feito.stdout.decode("utf-8", "ignore")


def _contar_palavras(t: Trabalho) -> dict:
    if t.extensao in _WORD:
        contas = contagem([_texto_do_word(t, _SEM_LIMITE)[0]])
    else:
        with t.arquivo.open(encoding="utf-8-sig", errors="ignore") as aberto:
            contas = contagem(iter(lambda: aberto.read(1 << 20), ""))
    palavras, caracteres, linhas = (em_portugues(conta) for conta in contas.values())
    return t.pronto(f"{t.nome} tem {palavras} palavras, {caracteres} caracteres e {linhas} linhas.", dados=contas)


def _devolver_texto(t: Trabalho) -> dict:
    conteudo, cortado = ler_texto(t.arquivo, arquivos.TETO_TEXTO)
    if not conteudo.strip():
        raise Recusa(_VAZIO.format(nome=t.nome))
    return t.pronto(f"Li {t.nome}." if not cortado else f"Li o começo de {t.nome}.", texto=conteudo, cortado=cortado)


def _acoes_de_escrita(extrair: Callable[[Trabalho, int], tuple[str, bool]]) -> tuple[dict[str, Acao], Acao]:
    """O que se faz com um texto corrido, venha ele do Word ou de um arquivo simples."""
    com_modelo = partial(Acao, partial(_perguntar_com, extrair), limite=40_000, gravar_acima=600)
    return {
        "summarize": com_modelo(tarefa=_RESUMO, sufixo="summarize"),
        "analyze": com_modelo(tarefa=_ANALISE, sufixo="analyze"),
        "reformat": com_modelo(tarefa=_ARRUMAR, sufixo="reformat", inteiro=True),
        "to_bullet": com_modelo(tarefa="Passe o conteúdo para tópicos curtos, na ordem em que as ideias aparecem.",
                                sufixo="to_bullet"),
        "fix": com_modelo(tarefa="Revise ortografia, gramática e pontuação na língua em que o texto está. Devolva o texto "
                                 "inteiro, com o mesmo sentido e a mesma voz de quem escreveu, sem comentar as mudanças.",
                          sufixo="fix", inteiro=True),
        "translate_hint": com_modelo(tarefa=_OUTRA_LINGUA, sufixo="translate_hint", limite=10_000),
        "word_count": Acao(_contar_palavras),
    }, com_modelo()


_WORD = frozenset({"docx", "doc"})
_acoes_do_word, _livre_do_word = _acoes_de_escrita(_texto_do_word)
_acoes_do_texto, _livre_do_texto = _acoes_de_escrita(lambda t, limite: ler_texto(t.arquivo, limite))

WORD = Tipo("Word", _WORD, "summarize", {
    **_acoes_do_word,
    "extract_text": Acao(partial(_extrair_para_arquivo, _texto_do_word, "extracted", _VAZIO)),
}, _livre_do_word)
TEXTO = Tipo("texto", frozenset({"txt", "md", "rst", "log"}), "summarize", {
    **_acoes_do_texto, "extract_text": Acao(_devolver_texto),
}, _livre_do_texto)


# ---------------------------------------------------------------- apresentação

_SEM_TEXTO_NOS_SLIDES = "Nenhum slide de {nome} tem texto."


def _texto_dos_slides(t: Trabalho, limite: int) -> tuple[str, bool]:
    if t.extensao == "ppt":
        raise Recusa(f"{t.nome} está no formato antigo do PowerPoint. Salve como pptx e me mande de novo.")
    with abrindo(t, "python-pptx"):
        from pptx import Presentation
        conteudo, cortado = _juntar(_slides(Presentation(str(t.arquivo))), limite)
    if not conteudo:
        raise Recusa(_SEM_TEXTO_NOS_SLIDES.format(nome=t.nome))
    return conteudo, cortado


def _slides(apresentacao) -> Iterator[str]:
    for ordem, slide in enumerate(apresentacao.slides, 1):
        dentro = [texto for forma in slide.shapes for texto in _textos_da_forma(forma)]
        if dentro:
            yield "\n".join([f"Slide {ordem}", *dentro])


def _textos_da_forma(forma) -> Iterator[str]:
    if hasattr(forma, "shapes"):      # um grupo de formas
        for de_dentro in forma.shapes:
            yield from _textos_da_forma(de_dentro)
    elif getattr(forma, "has_table", False):
        yield from (_linha_de_tabela(linha.cells) for linha in forma.table.rows)
    elif getattr(forma, "has_text_frame", False) and forma.text_frame.text.strip():
        yield forma.text_frame.text.strip()


_dos_slides = partial(Acao, partial(_perguntar_com, _texto_dos_slides), limite=30_000)

APRESENTACAO = Tipo("apresentação", frozenset({"pptx", "ppt"}), "summarize", {
    "summarize": _dos_slides(tarefa=_RESUMO),
    "analyze": _dos_slides(tarefa="Avalie a apresentação: a linha de raciocínio, o que cada parte acrescenta, o que está "
                                  "fraco ou sobrando e o que ela deixa sem responder."),
    "extract_text": Acao(partial(_extrair_para_arquivo, _texto_dos_slides, "text", _SEM_TEXTO_NOS_SLIDES)),
}, _dos_slides())
