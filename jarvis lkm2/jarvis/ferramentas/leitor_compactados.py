"""Compactados: dizer o que há dentro e abrir, sempre numa pasta nova ou vazia.

Um compactado pode ter sido preparado para gravar fora da pasta de destino ou para encher o disco.
Nomes e tamanhos são conferidos antes de abrir, e o que falha no meio não deixa resto.
"""

from __future__ import annotations

import bz2
import gzip
import lzma
import os
import re
import shutil
import stat
import tarfile
import zipfile
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

from jarvis.ferramentas import arquivos
from jarvis.ferramentas import arquivos_travas as travas
from jarvis.ferramentas.arquivos import Recusa
from jarvis.ferramentas.leitor_base import Acao, Tipo, Trabalho, ocupar, primeiro_livre

_MAX_BYTES = 5 * 1024 ** 3
_MAX_ENTRADAS = 20_000
_PRIMEIROS = 30
_UM_ARQUIVO = {"gz": gzip.open, "bz2": bz2.open, "xz": lzma.open}
_NAO_ABRO = frozenset({"rar", "7z"})
_ARMADILHA = ("Esse compactado tem itens que gravariam fora da pasta de destino ou que não são arquivos comuns. "
              "Por segurança, não abri.")
_COM_DEFEITO = (zipfile.BadZipFile, tarfile.TarError, EOFError, zlib.error, lzma.LZMAError, gzip.BadGzipFile)


class Entrada(NamedTuple):
    nome: str
    tamanho: int
    aponta_para: str = ""      # atalho simbólico


# ---------------------------------------------------------------- um jeito só de ver zip, tar e arquivo sozinho

class _Zip:
    def __init__(self, t: Trabalho):
        self._zip = zipfile.ZipFile(t.arquivo)
        self._nome = t.nome
        for item in self._zip.infolist():
            item.filename = _nome_certo(item)
        self.fechar = self._zip.close

    def entradas(self) -> Iterator[Entrada]:
        for item in self._zip.infolist():
            alvo = ""
            if self._e_atalho(item) and not item.flag_bits & 1:
                alvo = self._zip.read(item)[:4096].decode("utf-8", "replace") if item.file_size <= 4096 else "/"
            yield Entrada(item.filename, item.file_size, alvo)

    def extrair(self, pasta: Path) -> int:
        """Quantos atalhos ficaram de fora: o zipfile os gravaria como arquivos de texto."""
        itens = self._zip.infolist()
        if any(item.flag_bits & 1 for item in itens):
            raise Recusa(f"{self._nome} está protegido por senha, então não consigo abrir.")
        comuns = [item for item in itens if not self._e_atalho(item)]
        self._zip.extractall(pasta, comuns)
        return len(itens) - len(comuns)

    @staticmethod
    def _e_atalho(item: zipfile.ZipInfo) -> bool:
        return stat.S_ISLNK(item.external_attr >> 16)


def _nome_certo(item: zipfile.ZipInfo) -> str:
    """Sem a marca de UTF-8, o Python lê o nome como cp437; o Mac grava UTF-8 e o Windows daqui, cp850."""
    if item.flag_bits & 0x800:
        return item.filename
    try:
        cru = item.filename.encode("cp437")
    except UnicodeEncodeError:
        return item.filename
    for escrita in ("utf-8", "cp850"):
        try:
            return cru.decode(escrita)
        except UnicodeDecodeError:
            continue
    return item.filename


class _Tar:
    def __init__(self, t: Trabalho):
        self._tar = tarfile.open(t.arquivo)
        self.fechar = self._tar.close

    def entradas(self) -> Iterator[Entrada]:
        return (Entrada(item.name, item.size) for item in self._tar)

    def extrair(self, pasta: Path) -> int:
        # O filtro recusa atalho que aponta para fora e dispositivo; sem ele, o Python grava os dois.
        self._tar.extractall(pasta, filter="data")
        return 0


@contextmanager
def _aberto(t: Trabalho) -> Iterator[_Zip | _Tar | None]:
    """O pacote, ou None se é um arquivo só, comprimido sem pacote."""
    if t.extensao in _NAO_ABRO:
        raise Recusa(f"Não abro arquivos {t.extensao}. Abro zip e tar.")
    pacote = None
    try:
        if t.extensao == "zip":
            pacote = _Zip(t)
        elif t.extensao not in _UM_ARQUIVO or tarfile.is_tarfile(t.arquivo):
            pacote = _Tar(t)
        yield pacote
    except NotImplementedError:
        raise Recusa(f"{t.nome} foi comprimido de um jeito que eu não sei abrir.") from None
    except (*_COM_DEFEITO, OSError) as erro:
        # O bz2 estragado chega como erro do sistema, mas sem código; disco cheio e permissão têm código.
        if isinstance(erro, OSError) and erro.errno is not None:
            raise
        print(f"[Leitor] o compactado não abriu: {type(erro).__name__}")
        raise Recusa(f"Não consegui abrir {t.nome}. O arquivo parece estar com defeito.") from None
    finally:
        if pacote:
            pacote.fechar()


# ---------------------------------------------------------------- conferir

def _conferir(entradas: Iterator[Entrada]) -> int:
    """Quantas entradas são. Recusa o que sairia da pasta de destino e o que encheria o disco."""
    quantas = bytes_ = 0
    for entrada in entradas:
        quantas += 1
        bytes_ += entrada.tamanho
        if quantas > _MAX_ENTRADAS:
            raise Recusa(f"Esse compactado tem mais de {_MAX_ENTRADAS // 1000} mil itens, então não abro.")
        if bytes_ > _MAX_BYTES:
            raise Recusa(f"Aberto, esse compactado passaria de {arquivos.tamanho(_MAX_BYTES)}, então não abro.")
        if _sai_da_pasta(entrada.nome) or (entrada.aponta_para and _sai_da_pasta(entrada.aponta_para, entrada.nome)):
            raise Recusa(_ARMADILHA)
    return quantas


def _sai_da_pasta(caminho: str, a_partir_de: str = "") -> bool:
    """Se o caminho é absoluto ou, para um nome, tem ".."; para o alvo de um atalho, se sobe além da raiz."""
    caminho = travas.so_barras(caminho)
    if caminho.startswith("/") or re.match(r"[A-Za-z]:", caminho):
        return True
    if not a_partir_de:
        return ".." in caminho.split("/")
    fim = os.path.normpath(f"{os.path.dirname(travas.so_barras(a_partir_de)) or '.'}/{caminho}")
    return travas.so_barras(fim).split("/")[0] == ".."


# ---------------------------------------------------------------- destino

def _radical(t: Trabalho) -> str:
    """fotos.tar.gz vira fotos."""
    nome = t.arquivo.stem
    if nome.lower().endswith(".tar"):
        nome = nome[:-4]
    return nome if nome.strip(". ") else "compactado"      # "..zip" viraria ".", que é a própria pasta


def _pasta_pedida(t: Trabalho) -> Path | None:
    """O `destination` conferido em todas as travas; None se não veio."""
    pedida = arquivos.texto(t.p, "destination")
    if not pedida:
        return None
    destino = travas.real(arquivos.resolver(pedida))
    if not travas.na_area(destino) and not travas.dentro(destino, travas.real(t.arquivo.parent)):
        raise Recusa("Só abro compactados na sua pasta pessoal ou na pasta em que eles estão.")
    return destino


def _exigir_livre_de_trava(destino: Path) -> None:
    motivo = travas.por_que_nao(destino)
    if motivo:
        raise Recusa(motivo)
    if travas.guarda_lugar_reservado(destino):
        raise Recusa(travas.RODA_SOZINHO)


def _pasta_vazia(pasta: Path) -> Path:
    """Cria a pasta ou aproveita uma vazia. Com algo dentro, é como se o nome estivesse ocupado."""
    _exigir_livre_de_trava(pasta)
    try:
        pasta.mkdir(parents=True)
    except FileExistsError:
        if not pasta.is_dir() or os.listdir(pasta):
            raise
    return pasta


def _abrir_lugar(t: Trabalho) -> Path:
    destino = _pasta_pedida(t)
    if destino is None:
        return ocupar(t, lambda pasta, vez: _pasta_vazia(pasta / f"{_radical(t)}{vez}"))
    if travas.protegida(destino):
        destino /= _radical(t)      # "abre na mesa": dentro dela, numa pasta própria
    return primeiro_livre(destino.parent, lambda pasta, vez: _pasta_vazia(pasta / f"{destino.name}{vez}"))


# ---------------------------------------------------------------- ações

def _listar(t: Trabalho) -> dict:
    nomes, quantas = [], 0
    with _aberto(t) as pacote:
        for entrada in pacote.entradas() if pacote else [Entrada(_radical(t), 0)]:
            quantas += 1
            if quantas <= _PRIMEIROS:
                nomes.append({"nome": entrada.nome})
    if not quantas:
        return t.pronto(f"{t.nome} está vazio.", itens=[], total=0)
    detalhe = f"{t.nome} tem {quantas} {'item' if quantas == 1 else 'itens'} dentro."
    if quantas > len(nomes):
        detalhe += f" Listei os {len(nomes)} primeiros."
    return t.pronto(detalhe, itens=nomes, total=quantas)


def _extrair(t: Trabalho) -> dict:
    with _aberto(t) as pacote:
        if pacote is None:
            return _abrir_um_arquivo(t)
        quantas = _conferir(pacote.entradas())
        pasta = _abrir_lugar(t)
        try:
            atalhos = pacote.extrair(pasta)
        except BaseException as erro:
            shutil.rmtree(pasta, ignore_errors=True)
            if isinstance(erro, tarfile.FilterError):
                raise Recusa(_ARMADILHA) from None
            raise
    arquivos.guardar_volta_do_novo(pasta)
    if atalhos:
        t.notas.append(f"Deixei de fora {atalhos} {'atalho' if atalhos == 1 else 'atalhos'}.")
    return t.pronto(f"Abri {t.nome} na {travas.onde(pasta)}, que fica na {travas.onde(pasta.parent)}.", arquivo=str(pasta),
                    total=quantas - atalhos)


def _abrir_um_arquivo(t: Trabalho) -> dict:
    """Um .gz, .bz2 ou .xz sem pacote é um arquivo só: sai com o nome dele, ao lado ou em `destination`."""
    dentro = Path(_radical(t))
    pedida = _pasta_pedida(t)

    def criar(pasta: Path, vez: str) -> Path:
        novo = pasta / f"{dentro.stem}{vez}{dentro.suffix}"
        _exigir_livre_de_trava(novo)
        novo.touch(exist_ok=False)
        return novo
    if pedida and not pedida.is_dir():
        _exigir_livre_de_trava(pedida)
        pedida.mkdir(parents=True)
    novo = primeiro_livre(pedida, criar) if pedida else ocupar(t, criar)
    try:
        with _UM_ARQUIVO[t.extensao](t.arquivo) as origem, novo.open("wb") as destino:
            _copiar_ate(origem, destino, _MAX_BYTES)
    except BaseException:
        novo.unlink(missing_ok=True)
        raise
    arquivos.guardar_volta_do_novo(novo)
    return t.pronto(f"Abri {t.nome}: é {novo.name}, na {travas.onde(novo.parent)}.", arquivo=str(novo), total=1)


def _copiar_ate(origem, destino, limite: int) -> None:
    """Aqui o tamanho só se descobre abrindo, então a conta é feita durante a cópia."""
    copiados = 0
    while pedaco := origem.read(1 << 20):
        copiados += len(pedaco)
        if copiados > limite:
            raise Recusa(f"Aberto, esse compactado passaria de {arquivos.tamanho(limite)}, então não abro.")
        destino.write(pedaco)


def _fora_da_tabela(t: Trabalho) -> dict:
    if t.acao:
        raise Recusa("Com um compactado, posso listar o que há dentro ou abrir numa pasta.")
    return _listar(t)      # só veio um pedido livre, que aqui não tem modelo para atender


COMPACTADO = Tipo("compactado", frozenset({"zip", "tar", "tgz", "tbz2", "tbz", "txz", *_UM_ARQUIVO, *_NAO_ABRO}), "list", {
    "list": Acao(_listar),
    "extract": Acao(_extrair),
}, Acao(_fora_da_tabela))
