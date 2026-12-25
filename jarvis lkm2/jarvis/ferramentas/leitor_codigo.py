"""Ler e transformar o que é escrito para máquinas: JSON, XML e código. E tentar entender o formato desconhecido."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections.abc import Callable
from functools import partial
from pathlib import Path

from jarvis import parte
from jarvis.ferramentas import arquivos
from jarvis.ferramentas.arquivos import Recusa
from jarvis.ferramentas.leitor_base import (Acao, Tipo, Trabalho, conferir_conteudo, contagem, em_portugues, gravar_texto,
                                            ler_texto, perguntar, previa, responder_sobre, saida)
from jarvis.licenca import da_completa
from jarvis.nucleo import confirmacao

# ---------------------------------------------------------------- JSON e XML

_RAIZES = {dict: "um objeto", list: "uma lista", str: "um texto", bool: "um verdadeiro ou falso", int: "um número",
           float: "um número", type(None): "um valor nulo"}


class _Invalido(Recusa):
    """O conteúdo não segue o formato. Guarda onde está o erro."""

    def __init__(self, t: Trabalho, formato: str, linha: int, coluna: int):
        super().__init__(f"{t.nome} não é um {formato} válido: o erro está na linha {linha}, coluna {coluna}.")
        self.lugar = {"valido": False, "linha": linha, "coluna": coluna}


def _ler_json(t: Trabalho):
    try:
        return json.loads(t.arquivo.read_bytes())
    except json.JSONDecodeError as erro:
        raise _Invalido(t, "JSON", erro.lineno, erro.colno) from None
    except (UnicodeDecodeError, RecursionError):
        raise Recusa(f"Não consegui ler {t.nome}: o texto não está num formato que o JSON aceite.") from None


def _json_arrumado(t: Trabalho) -> str:
    return json.dumps(_ler_json(t), ensure_ascii=False, indent=2)


def _ler_xml(t: Trabalho):
    from xml.parsers.expat import ExpatError
    try:
        from defusedxml import DefusedXmlException, minidom
    except ImportError:
        raise Recusa("Para abrir XML, falta instalar o componente defusedxml.") from None
    try:
        return minidom.parseString(t.arquivo.read_bytes())
    except ExpatError as erro:
        raise _Invalido(t, "XML", erro.lineno, erro.offset + 1) from None
    except DefusedXmlException:
        raise Recusa(f"{t.nome} usa entidades, que podem puxar outros arquivos. Por segurança, não abro.") from None
    except (LookupError, ValueError):
        raise Recusa(f"Não consegui ler {t.nome}: ele diz usar uma codificação de texto que eu não conheço.") from None


def _xml_arrumado(t: Trabalho) -> str:
    documento = _ler_xml(t)
    _tirar_recuos(documento)
    return documento.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


def _tirar_recuos(no) -> None:
    """Tira o espaço que só servia de recuo; sem isso, arrumar de novo dobraria as linhas em branco."""
    filhos = list(no.childNodes)
    escrito = any(filho.nodeType == filho.TEXT_NODE and filho.data.strip() for filho in filhos)
    for filho in filhos:
        if filho.nodeType == filho.TEXT_NODE and len(filhos) > 1 and not escrito:
            no.removeChild(filho)
        else:
            _tirar_recuos(filho)


def _perguntar_sobre_dados(arrumar: Callable[[Trabalho], str], t: Trabalho) -> dict:
    try:
        conteudo = arrumar(t)
        cortado = len(conteudo) > t.como.limite
    except _Invalido as defeito:
        t.notas.append(str(defeito))
        conteudo, cortado = ler_texto(t.arquivo, t.como.limite)
    return responder_sobre(t, conteudo[:t.como.limite], cortado)


def _validar(ler: Callable[[Trabalho], object], formato: str, t: Trabalho) -> dict:
    try:
        lido = ler(t)
    except _Invalido as defeito:
        return t.pronto(str(defeito), dados=defeito.lugar)
    if formato == "XML":
        raiz = lido.documentElement.tagName
    else:
        quantos = f" com {len(lido)} {'item' if len(lido) == 1 else 'itens'}" if isinstance(lido, (list, dict)) else ""
        raiz = f"{_RAIZES[type(lido)]}{quantos}"
    return t.pronto(f"{t.nome} é um {formato} válido. A raiz é {raiz}. Tem {t.tamanho}.",
                    dados={"valido": True, "raiz": raiz, "tamanho": t.tamanho})


def _formatar(arrumar: Callable[[Trabalho], str], t: Trabalho) -> dict:
    conteudo = arrumar(t)
    destino = gravar_texto(t, "formatted", f".{'json' if t.extensao == 'json' else 'xml'}", conteudo)
    return t.pronto(f"Arrumei {t.nome} em {destino.name}.", arquivo=str(destino))


def _json_em_csv(t: Trabalho) -> dict:
    lido = _ler_json(t)
    if not isinstance(lido, list) or not lido or not all(isinstance(item, dict) for item in lido):
        raise Recusa(f"Só dá para passar para CSV uma lista de objetos, e {t.nome} tem outra forma.")
    colunas = list(dict.fromkeys(chave for item in lido for chave in item))
    with saida(t, "converted", ".csv") as destino, destino.open("w", encoding="utf-8-sig", newline="") as aberto:
        tabela = csv.writer(aberto)
        tabela.writerow(colunas)
        tabela.writerows([_em_celula(item.get(coluna)) for coluna in colunas] for item in lido)
    return t.pronto(f"Passei {t.nome} para CSV: {destino.name}, com {len(lido)} linhas.", arquivo=str(destino))


def _em_celula(valor):
    return json.dumps(valor, ensure_ascii=False) if isinstance(valor, (dict, list)) else valor


def _sem_csv(t: Trabalho) -> dict:
    raise Recusa("Não passo XML para CSV. Posso conferir, arrumar ou explicar o conteúdo.")


def _acoes_de_dados(arrumar: Callable[[Trabalho], str], ler: Callable[[Trabalho], object], formato: str,
                    em_csv: Callable[[Trabalho], dict]) -> tuple[dict[str, Acao], Acao]:
    com_modelo = partial(Acao, partial(_perguntar_sobre_dados, arrumar), limite=8000)
    return {
        "analyze": com_modelo(tarefa="Explique o que estes dados guardam, como estão organizados e o que chama atenção."),
        "summarize": com_modelo(tarefa="Resuma em poucas linhas o que há nestes dados."),
        "extract": com_modelo(tarefa="Tire destes dados as informações que interessam a uma pessoa e liste-as com clareza."),
        "validate": Acao(partial(_validar, ler, formato)),
        "format": Acao(partial(_formatar, arrumar)),
        "to_csv": Acao(em_csv),
    }, com_modelo()


JSON = Tipo("JSON", frozenset({"json"}), "analyze", *_acoes_de_dados(_json_arrumado, _ler_json, "JSON", _json_em_csv))
XML = Tipo("XML", frozenset({"xml", "svg"}), "analyze", *_acoes_de_dados(_xml_arrumado, _ler_xml, "XML", _sem_csv))


# ---------------------------------------------------------------- código

_LINGUAGENS = frozenset(
    "py pyw js mjs cjs jsx ts tsx c h cc cpp cxx hpp cs java kt kts swift go rs rb php lua r m mm html htm css scss sql yaml yml "
    "toml sh bash zsh fish ps1 psm1 bat cmd".split())
_CERCADO = re.compile(r"^(`{3,}|~{3,})[^\n]*\n(.*?)^\1[ \t]*$", re.M | re.S)
_RODAR_S = 30


def _perguntar_sobre_texto(t: Trabalho) -> dict:
    return responder_sobre(t, *ler_texto(t.arquivo, t.como.limite))


def _nova_versao(t: Trabalho) -> dict:
    conteudo, cortado = ler_texto(t.arquivo, t.como.limite)
    conferir_conteudo(t, conteudo, cortado)
    cerca = "~~~~" if "```" in conteudo else "```"
    t.instrucao = f"{t.instrucao}\nDevolva o arquivo completo, num único bloco cercado por {cerca}.".strip()
    codigo = _primeiro_bloco(t, perguntar(t, conteudo))
    if not t.grava_texto:
        return t.pronto(f"A nova versão de {t.nome} está pronta. Não gravei nada e não testei o código.", **previa(codigo))
    destino = gravar_texto(t, t.como.sufixo, t.arquivo.suffix, codigo)
    return t.pronto(f"Pus a nova versão em {destino.name}. O original ficou como estava, e eu não testei o código.",
                    arquivo=str(destino), **previa(codigo))


def _primeiro_bloco(t: Trabalho, resposta: str) -> str:
    achado = _CERCADO.search(resposta)
    if achado:
        return achado[2]
    if re.search(r"^(```|~~~)", resposta, re.M):      # abriu e não fechou
        raise Recusa(f"{t.nome} é grande demais: a resposta veio cortada, então não gravei nada.")
    return f"{resposta}\n"


def _informar_codigo(t: Trabalho) -> dict:
    with t.arquivo.open(encoding="utf-8-sig", errors="ignore") as aberto:
        contas = contagem(iter(lambda: aberto.read(1 << 20), ""))
    dados = {"linhas": contas["linhas"], "palavras": contas["palavras"], "tamanho": t.tamanho}
    return t.pronto(f"{t.nome} tem {em_portugues(dados['linhas'])} linhas, {em_portugues(dados['palavras'])} palavras e "
                    f"{t.tamanho}.", dados=dados)


def _executar(t: Trabalho) -> dict | str:
    alvo = t.arquivo.resolve()
    if alvo.suffix.lower() != ".py":
        raise Recusa("Só executo arquivos Python, os que terminam em py.")
    if parte("ferramentas.codigo") is None:
        raise Recusa(da_completa("Rodar programas"))
    marca = _marca(alvo)
    if not confirmacao.exige("codigo"):
        return _rodar(alvo, marca)

    def depois_do_clique() -> str:
        arquivos.avisar_fim(f"executar {alvo.name}", arquivos.tentar(lambda: _rodar(alvo, marca)))
        return "terminou, e o resultado foi contado pela voz"
    caminho = "".join(letra if letra.isprintable() else "?" for letra in str(alvo))
    return confirmacao.pedir("file_processor", f"Executar {alvo.name}", f"Vou executar no seu computador: {caminho}",
                             depois_do_clique)


def _marca(alvo: Path) -> str:
    return hashlib.sha256(alvo.read_bytes()).hexdigest()


def _rodar(alvo: Path, marca: str) -> dict:
    codigo = parte("ferramentas.codigo")
    if _marca(alvo) != marca:
        raise Recusa(f"{alvo.name} mudou depois do seu pedido, então não executei. Peça de novo.")
    fim = codigo.executar_arquivo(alvo, prazo_s=_RODAR_S, pasta=alvo.parent)
    impresso, erro = (fim.get(canal) or "" for canal in ("saida", "erro"))
    if fim.get("estourou"):
        return _resultado(False, f"{alvo.name} não terminou em {_RODAR_S} segundos, então encerrei.", impresso, erro)
    if not fim.get("ok"):
        numero = fim.get("codigo_saida")
        como = f"terminou com erro, código {numero}" if numero is not None else "não chegou a rodar"
        return _resultado(False, f"{alvo.name} {como}.", impresso, erro)
    if not impresso.strip():
        return _resultado(True, f"{alvo.name} terminou sem escrever nada, com código de saída {fim.get('codigo_saida')}.",
                          "", erro)
    return _resultado(True, f"{alvo.name} rodou e terminou bem.", impresso, "")


def _resultado(ok: bool, detalhe: str, impresso: str, erro: str) -> dict:
    """Até 2000 caracteres: do que foi impresso vale o começo; do erro, o fim, que é onde está a causa."""
    erro = erro.strip()[-1500:]
    impresso = impresso.strip()
    cabe = 2000 - len(erro) - 20 if erro else 2000
    partes = [impresso[:cabe]] if impresso else []
    if erro:
        partes.append(f"Saída de erro:\n{erro}")
    campos = {"texto": "\n".join(partes), "cortado": len(impresso) > cabe} if partes else {}
    return {"ok": ok, "detalhe": detalhe, **campos}


_do_codigo = partial(Acao, _perguntar_sobre_texto, limite=30_000)
_que_regrava = partial(Acao, _nova_versao, limite=30_000, inteiro=True)

CODIGO = Tipo("código", _LINGUAGENS, "explain", {
    "explain": _do_codigo(tarefa="Explique como este código funciona, da ideia geral às partes que importam."),
    "review": _do_codigo(tarefa="Revise este código: aponte erros, falhas de segurança e pontos frágeis, do mais grave ao "
                                "menos grave, dizendo onde está cada um e como resolver."),
    "summarize": _do_codigo(tarefa="Diga em poucas linhas para que serve este código."),
    "test": _do_codigo(tarefa="Escreva testes de unidade para este código, com os casos comuns, os limites e os erros.",
                       extensa=True, sufixo="test"),
    "fix": _que_regrava(tarefa="Corrija os erros deste código, sem mudar o que ele se propõe a fazer.", sufixo="fix"),
    "optimize": _que_regrava(tarefa="Melhore a velocidade e a clareza deste código, mantendo o mesmo resultado.",
                             sufixo="optimize"),
    "document": _que_regrava(tarefa="Documente este código com comentários e descrições úteis, sem mudar o que ele faz.",
                             sufixo="document"),
    "info": Acao(_informar_codigo),
    "run": Acao(_executar),
}, _do_codigo())


# ---------------------------------------------------------------- tipo desconhecido

def _descobrir(t: Trabalho) -> dict:
    with t.arquivo.open("rb") as aberto:
        if b"\0" in aberto.read(8192):
            raise Recusa(f"Não conheço o formato de {t.nome}, então não consigo ler o que há nele.")
    return _perguntar_sobre_texto(t)


DESCONHECIDO = Tipo("desconhecido", frozenset(), "", {}, Acao(_descobrir, limite=10_000))
