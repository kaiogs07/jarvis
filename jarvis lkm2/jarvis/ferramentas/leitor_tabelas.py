"""Planilhas e CSV, como o brasileiro salva: ponto e vírgula entre as colunas e vírgula nos decimais."""

from __future__ import annotations

import csv
import io
import json
import re
import statistics
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time
from functools import partial
from pathlib import Path

from jarvis.ferramentas import arquivos
from jarvis.ferramentas.arquivos import Recusa
from jarvis.ferramentas.arquivos_travas import sem_acento
from jarvis.ferramentas.leitor_base import (Acao, Tipo, Trabalho, abrindo, em_portugues, entregar, perguntar,
                                            saida)

_MAX_CSV = 100 * 1024 * 1024
_MAX_LINHAS_EXCEL = 1_048_576
_MAX_COLUNAS_CITADAS = 40
_DO_EXCEL = frozenset({"xlsx", "xlsm"})
_ANTIGOS = frozenset({"xls", "ods"})


@dataclass
class Tabela:
    colunas: list[str]
    linhas: list[list]
    separador: str = ","
    abas: list[str] = field(default_factory=list)

    @property
    def brasileira(self) -> bool:
        """Com ponto e vírgula entre as colunas, "1.234" é mil duzentos e trinta e quatro."""
        return self.separador == ";"


# ---------------------------------------------------------------- abrir

def _abrir(t: Trabalho, so_cabecalho_serve: bool = False) -> Tabela:
    if t.extensao in _ANTIGOS:
        raise Recusa(f"Não abro arquivos {t.extensao}. Salve {t.nome} como xlsx e me mande de novo.")
    with abrindo(t, "openpyxl"):
        if t.extensao in _DO_EXCEL:
            linhas, abas = _linhas_do_excel(t.arquivo)
            separador = ","
        else:
            conteudo, abas = _texto_do_csv(t), []
            separador, conteudo = _separador(conteudo, t.extensao)
            linhas = list(csv.reader(io.StringIO(conteudo, newline=""), delimiter=separador))
    linhas = [linha for linha in linhas if any(not _vazia(celula) for celula in linha)]
    if not linhas:
        raise Recusa(f"{t.nome} está vazia: não achei nenhuma linha preenchida.")
    tabela = _montar(linhas, separador, abas)
    if not tabela.linhas and not so_cabecalho_serve:
        raise Recusa(f"{t.nome} só tem o cabeçalho, nenhuma linha de dados.")
    if len(abas) > 1:
        t.notas.append(f"Trabalhei na primeira aba, {abas[0]}. As outras são: {', '.join(abas[1:11])}.")
    return tabela


def _montar(linhas: list[list], separador: str, abas: list[str]) -> Tabela:
    largura = max(map(len, linhas))
    primeira = [*linhas[0], *[None] * (largura - len(linhas[0]))]
    colunas = [" ".join(_dito(nome).split()) or f"coluna {ordem}" for ordem, nome in enumerate(primeira, 1)]
    return Tabela(colunas, [[*linha, *[None] * (largura - len(linha))] for linha in linhas[1:]], separador, abas)


def _linhas_do_excel(arquivo: Path) -> tuple[list[list], list[str]]:
    """As linhas da primeira aba, com os valores calculados no lugar das fórmulas."""
    import openpyxl
    livro = openpyxl.load_workbook(arquivo, read_only=True, data_only=True)
    try:
        aba = livro.worksheets[0]
        aba.reset_dimensions()      # há programas que gravam o tamanho errado, e a leitura pararia antes
        return [_sem_sobra(linha) for linha in aba.iter_rows(values_only=True)], [aba.title for aba in livro.worksheets]
    finally:
        livro.close()


def _sem_sobra(linha: tuple) -> list:
    celulas = list(linha)
    while celulas and celulas[-1] is None:
        celulas.pop()
    return celulas


def _texto_do_csv(t: Trabalho) -> str:
    if t.arquivo.stat().st_size > _MAX_CSV:
        raise Recusa(f"{t.nome} é grande demais para eu abrir: tem {t.tamanho}.")
    dados = t.arquivo.read_bytes()
    if dados[:2] in (b"\xff\xfe", b"\xfe\xff"):      # "Texto Unicode" do Excel
        return dados.decode("utf-16", "replace")
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", "replace")


def _separador(conteudo: str, extensao: str) -> tuple[str, str]:
    """O separador e o conteúdo sem a linha "sep=;", que alguns programas põem no começo."""
    aviso = re.match(r"sep=(.)\r?\n", conteudo, re.IGNORECASE)
    if aviso:
        return aviso[1], conteudo[aviso.end():]
    if extensao == "tsv":
        return "\t", conteudo
    amostra = conteudo[:20_000].splitlines(keepends=True)[:30]

    def encaixe(separador: str) -> tuple[int, int]:
        """Quantas linhas têm tantas colunas quanto o cabeçalho, e quantas colunas são."""
        larguras = [len(linha) for linha in csv.reader(amostra, delimiter=separador) if linha]
        return (larguras.count(larguras[0]), larguras[0]) if larguras and larguras[0] > 1 else (0, 0)
    return max((",", ";", "\t", "|"), key=encaixe), conteudo


# ---------------------------------------------------------------- valores

_COM_VIRGULA = re.compile(r"[+-]?(\d{1,3}(\.\d{3})+|\d+),\d+")
_MILHAR_BR = re.compile(r"[+-]?\d{1,3}(\.\d{3})+")
_COM_PONTO = re.compile(r"[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?([eE][+-]?\d+)?")
_DIA = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b|(\d{4})-(\d{2})-(\d{2})\b")


def _vazia(celula) -> bool:
    return celula is None or (isinstance(celula, str) and not celula.strip())


def _numero_escrito(escrito: str, brasileiro: bool) -> float | None:
    if _COM_VIRGULA.fullmatch(escrito) or (brasileiro and _MILHAR_BR.fullmatch(escrito)):
        return float(escrito.replace(".", "").replace(",", "."))
    return float(escrito.replace(",", "")) if _COM_PONTO.fullmatch(escrito) else None


def _numero(celula, brasileiro: bool) -> float | None:
    """O número da célula, também quando vem escrito, com ou sem moeda; None se não é número."""
    if isinstance(celula, bool) or celula is None:
        return None
    if isinstance(celula, (int, float)):
        return celula
    if not isinstance(celula, str):
        return None
    return _numero_escrito(re.sub(r"R\$|US\$|[$€%\s\xa0]", "", celula), brasileiro)


def _dito(celula) -> str:
    """A célula como texto, com datas do jeito brasileiro."""
    if celula is None:
        return ""
    if isinstance(celula, bool):
        return "VERDADEIRO" if celula else "FALSO"
    if isinstance(celula, float) and celula.is_integer() and abs(celula) < 1e15:
        return str(int(celula))
    if isinstance(celula, datetime):
        return celula.strftime("%d/%m/%Y" if celula.time() == time() else "%d/%m/%Y %H:%M")
    if isinstance(celula, date):
        return celula.strftime("%d/%m/%Y")
    return str(celula)


def _com_tipo(celula, brasileiro: bool):
    """Número escrito vira número. Código continua texto: CPF, CEP e telefone perderiam os zeros do começo."""
    if not isinstance(celula, str):
        return celula
    escrito = celula.strip()
    achado = _numero_escrito(escrito, brasileiro)
    digitos = re.sub(r"\D", "", escrito)
    if achado is None or len(digitos) > 15 or escrito.startswith("+") or re.match(r"-?0\d", escrito):
        return celula if escrito else None
    return int(achado) if achado.is_integer() and "," not in escrito and "e" not in escrito.lower() else achado


def _coluna(tabela: Tabela, pedida: str) -> int:
    nomes = [nome.casefold() for nome in tabela.colunas]
    procurado = " ".join(pedida.split()).casefold()
    if procurado in nomes:
        return nomes.index(procurado)
    raise Recusa(f"Não há coluna chamada {pedida}. As que existem são: {_citar(tabela.colunas)}.")


def _citar(colunas: list[str]) -> str:
    sobra = len(colunas) - _MAX_COLUNAS_CITADAS
    return ", ".join(colunas[:_MAX_COLUNAS_CITADAS]) + (f" e mais {sobra}" if sobra > 0 else "")


# ---------------------------------------------------------------- gravar

def _gravar_csv(tabela: Tabela, destino: Path) -> None:
    # Com a marca do UTF-8 no começo, o Excel abre os acentos certos.
    with destino.open("w", encoding="utf-8-sig", newline="") as aberto:
        saida_csv = csv.writer(aberto, delimiter=tabela.separador)
        saida_csv.writerow(tabela.colunas)
        saida_csv.writerows([_dito(celula) for celula in linha] for linha in tabela.linhas)


def _gravar_excel(tabela: Tabela, destino: Path) -> None:
    try:
        import openpyxl
        from openpyxl.cell import WriteOnlyCell
        from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    except ImportError:
        raise Recusa("Para gravar uma planilha do Excel, falta instalar o componente openpyxl.") from None
    if len(tabela.linhas) >= _MAX_LINHAS_EXCEL:
        raise Recusa("São linhas demais para uma planilha do Excel. Posso converter para csv.")
    livro = openpyxl.Workbook(write_only=True)
    aba = livro.create_sheet("Planilha1")

    def celula(valor):
        valor = _com_tipo(valor, tabela.brasileira)
        if not isinstance(valor, str):
            return valor
        pronta = WriteOnlyCell(aba, ILLEGAL_CHARACTERS_RE.sub("", valor)[:32_767])
        pronta.data_type = "s"      # texto que começa com "=" não pode virar fórmula
        return pronta

    for linha in (tabela.colunas, *tabela.linhas):
        aba.append([celula(valor) for valor in linha])
    livro.save(destino)


def _gravar_json(tabela: Tabela, destino: Path) -> None:
    def valor(celula):
        celula = _com_tipo(celula, tabela.brasileira)
        return celula.isoformat() if isinstance(celula, (date, time)) else celula
    itens = [{nome: valor(celula) for nome, celula in zip(tabela.colunas, linha)} for linha in tabela.linhas]
    destino.write_text(json.dumps(itens, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


_GRAVAR: dict[str, Callable[[Tabela, Path], None]] = {"csv": _gravar_csv, "xlsx": _gravar_excel, "json": _gravar_json}
_APELIDOS = {"excel": "xlsx", "xls": "xlsx", "planilha": "xlsx"}


def _gravar(t: Trabalho, tabela: Tabela, sufixo: str, formato: str) -> Path:
    with saida(t, sufixo, f".{formato}") as destino:
        _GRAVAR[formato](tabela, destino)
    return destino


# ---------------------------------------------------------------- ações

def _informar(t: Trabalho) -> dict:
    tabela = _abrir(t, so_cabecalho_serve=True)
    dados = {"linhas": len(tabela.linhas), "colunas": len(tabela.colunas), "nomes": tabela.colunas[:100],
             "tamanho": t.tamanho}
    return t.pronto(f"{t.nome} tem {em_portugues(len(tabela.linhas))} linhas de dados e {len(tabela.colunas)} colunas: "
                    f"{_citar(tabela.colunas)}.", dados=dados)


def _perguntar(quantas: int, t: Trabalho) -> dict:
    """Leva ao modelo um retrato da tabela: as colunas, o total e as primeiras linhas."""
    tabela = _abrir(t)
    retrato = io.StringIO()
    escrita = csv.writer(retrato, delimiter=tabela.separador)
    escrita.writerow(tabela.colunas)
    escrita.writerows([_dito(celula)[:500] for celula in linha] for linha in tabela.linhas[:quantas])
    if len(tabela.linhas) > quantas:
        t.notas.append(f"Olhei as {quantas} primeiras linhas, de {em_portugues(len(tabela.linhas))}.")
    abertura = (f"Tabela com {len(tabela.linhas)} linhas de dados e {len(tabela.colunas)} colunas. "
                f"Abaixo, o cabeçalho e as primeiras {min(quantas, len(tabela.linhas))} linhas.\n")
    return entregar(t, perguntar(t, abertura + retrato.getvalue()[:t.como.limite]))


def _estatisticas(t: Trabalho) -> dict:
    tabela = _abrir(t)
    dados = {}
    for ordem, nome in enumerate(tabela.colunas[:_MAX_COLUNAS_CITADAS]):
        cheias = [linha[ordem] for linha in tabela.linhas if not _vazia(linha[ordem])]
        dados[nome if nome not in dados else f"{nome} ({ordem + 1})"] = _resumir(cheias, tabela) | {
            "vazios": len(tabela.linhas) - len(cheias)}
    if len(tabela.colunas) > _MAX_COLUNAS_CITADAS:
        t.notas.append(f"Calculei só as {_MAX_COLUNAS_CITADAS} primeiras colunas.")
    linhas = [f"{nome}: " + ", ".join(f"{rotulo} {em_portugues(valor)}" for rotulo, valor in conta.items())
              for nome, conta in dados.items()]
    escrito = "\n".join(linhas)
    return t.pronto(f"Calculei as estatísticas de {t.nome}: {em_portugues(len(tabela.linhas))} linhas.", dados=dados,
                    texto=escrito[:2000], cortado=len(escrito) > 2000)


def _resumir(cheias: list, tabela: Tabela) -> dict[str, float]:
    conta = {"contagem": len(cheias), "distintos": len({_dito(celula).strip().casefold() for celula in cheias})}
    numeros = [_numero(celula, tabela.brasileira) for celula in cheias]
    if numeros and None not in numeros:
        conta |= {"minimo": min(numeros), "maximo": max(numeros), "media": round(statistics.fmean(numeros), 4),
                  "mediana": statistics.median(numeros),
                  "desvio": round(statistics.stdev(numeros), 4) if len(numeros) > 1 else 0}
    return conta


def _filtrar(t: Trabalho) -> dict:
    tabela = _abrir(t)
    if not arquivos.texto(t.p, "column"):
        raise Recusa(f"Diga por qual coluna devo filtrar. As que existem são: {_citar(tabela.colunas)}.")
    ordem = _coluna(tabela, arquivos.texto(t.p, "column"))
    passa = _condicao(arquivos.texto(t.p, "condition").lower(), arquivos.texto(t.p, "value"), tabela.brasileira)
    escolhidas = [linha for linha in tabela.linhas if passa(linha[ordem])]
    if not escolhidas:
        return t.pronto(f"Nenhuma das {em_portugues(len(tabela.linhas))} linhas de {t.nome} passou no filtro, então não "
                        "gravei arquivo.", linhas=0)
    tabela.linhas = escolhidas
    destino = _gravar(t, tabela, "filtered", "csv")
    quantas = "1 linha passou" if len(escolhidas) == 1 else f"{em_portugues(len(escolhidas))} linhas passaram"
    return t.pronto(f"{quantas} no filtro. Estão em {destino.name}.", linhas=len(escolhidas), arquivo=str(destino))


def _condicao(qual: str, valor: str, brasileiro: bool) -> Callable[[object], bool]:
    limite = _numero(valor, brasileiro)
    if qual in ("gt", "lt"):
        if limite is None:
            raise Recusa("Para comparar maior ou menor, preciso de um número.")
        sinal = 1 if qual == "gt" else -1

        def alem(celula) -> bool:
            achado = _numero(celula, brasileiro)
            return achado is not None and (achado - limite) * sinal > 0
        return alem
    if qual == "contains":
        return lambda celula: valor.casefold() in _dito(celula).casefold()

    def igual(celula) -> bool:
        achado = _numero(celula, brasileiro) if limite is not None else None
        return achado == limite if achado is not None else _dito(celula).strip() == valor
    return igual


def _ordenar(t: Trabalho) -> dict:
    tabela = _abrir(t)
    pedida = arquivos.texto(t.p, "column")
    ordem = _coluna(tabela, pedida) if pedida else 0
    crescente = arquivos.logico(t.p, "ascending", True)
    cheias = [linha for linha in tabela.linhas if not _vazia(linha[ordem])]
    vazias = [linha for linha in tabela.linhas if _vazia(linha[ordem])]
    cheias.sort(key=lambda linha: _posicao(linha[ordem], tabela.brasileira), reverse=not crescente)
    tabela.linhas = cheias + vazias
    formato = "xlsx" if t.extensao in _DO_EXCEL else "csv"
    if formato == "xlsx":
        t.notas.append("A cópia leva só os valores, sem as cores e as fórmulas.")
    with saida(t, "sorted", ".xlsx" if formato == "xlsx" else t.arquivo.suffix) as destino:
        _GRAVAR[formato](tabela, destino)
    sentido = "crescente" if crescente else "decrescente"
    return t.pronto(f"Ordenei {t.nome} por {tabela.colunas[ordem]}, em ordem {sentido}: {destino.name}.",
                    arquivo=str(destino))


def _posicao(celula, brasileiro: bool) -> tuple:
    """Números primeiro, depois datas, depois textos."""
    valor = _numero(celula, brasileiro)
    if valor is not None:
        return 0, valor
    if isinstance(celula, date):
        return 1, celula.strftime("%Y%m%d%H%M%S")
    dia = _DIA.match(_dito(celula).strip())
    if dia:
        d, m, a = (dia[1], dia[2], dia[3]) if dia[3] else (dia[6], dia[5], dia[4])
        return 1, f"{a}{int(m):02}{int(d):02}{_dito(celula).strip()[dia.end():]}"
    return 2, sem_acento(_dito(celula).strip())


def _converter(t: Trabalho, fixo: str = "") -> dict:
    pedido = fixo or arquivos.texto(t.p, "format").lower().lstrip(".") or "csv"
    formato = _APELIDOS.get(pedido, pedido)
    if formato not in _GRAVAR:
        raise Recusa(f"Não converto planilha para {pedido}. Os formatos que faço são csv, xlsx e json.")
    tabela = _abrir(t)
    if formato == "json":
        _exigir_nomes_unicos(tabela)
    destino = _gravar(t, tabela, "converted", formato)
    return t.pronto(f"Converti {t.nome} para {destino.name}.", arquivo=str(destino))


def _exigir_nomes_unicos(tabela: Tabela) -> None:
    """Num objeto JSON, uma coluna com nome repetido apagaria a outra."""
    vezes: Counter = Counter()
    for ordem, nome in enumerate(tabela.colunas):
        vezes[nome] += 1
        if vezes[nome] > 1:
            tabela.colunas[ordem] = f"{nome} ({vezes[nome]})"


TABELA = Tipo("planilha", frozenset({"csv", "tsv"}) | _DO_EXCEL | _ANTIGOS, "analyze", {
    "analyze": Acao(partial(_perguntar, 50), limite=30_000,
                    tarefa="Analise esta tabela: o que ela registra, os números que se destacam, tendências e o que parece "
                           "errado ou faltando. As conclusões valem só para as linhas mostradas."),
    "info": Acao(_informar),
    "stats": Acao(_estatisticas),
    "filter": Acao(_filtrar),
    "sort": Acao(_ordenar),
    "convert": Acao(_converter),
    "to_csv": Acao(partial(_converter, fixo="csv")),
    "to_excel": Acao(partial(_converter, fixo="xlsx")),
    "to_json": Acao(partial(_converter, fixo="json")),
}, Acao(partial(_perguntar, 30), limite=30_000))
