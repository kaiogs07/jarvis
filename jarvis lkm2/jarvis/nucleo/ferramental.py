"""A lista única do que o Jarvis sabe fazer: o que declarar ao Gemini, o que executar e o que a tela mostra.

Uma declaração errada, ou um nome repetido, faz o Gemini recusar a sessão inteira e o Jarvis
fica mudo. Por isso toda ferramenta é conferida ao entrar. A recusada não derruba as outras:
fica guardada com o motivo, que aparece na folha Plugins.

As extensões são arquivos .py que o usuário põe em `extensoes/`. Abrir uma já executa o código
dela, com os poderes do usuário e mesmo que esteja desligada: aqui só se lê essa pasta, nada é
baixado nem instalado. O formato está em `extensoes/_modelo.py`.
"""

from __future__ import annotations

import copy
import importlib
import importlib.util
import inspect
import json
import re
import sys
import threading
import time
import traceback
import types
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from jarvis.nucleo import preferencias

MAX_MOTIVO = 200
DEMORA_S = 1.0             # extensão que leva mais que isto para abrir atrasa o Jarvis: vai para o log

_NOME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_TIPOS = ("STRING", "NUMBER", "INTEGER", "BOOLEAN", "ARRAY", "OBJECT")
_ESTRUTURA = {"type", "enum", "properties", "required", "items"}
# As demais chaves de esquema que o Gemini aceita, com o tipo Python e o nome dele para a mensagem.
_SIMPLES = {
    "description": (str, "um texto"), "format": (str, "um texto"), "nullable": (bool, "True ou False"),
    "minimum": ((int, float), "um número"), "maximum": ((int, float), "um número"),
}
_COMPORTAMENTOS = ("BLOCKING", "NON_BLOCKING")
_AGENDAS = ("WHEN_IDLE", "SILENT", "INTERRUPT")

_PACOTE = "extensoes"
_DO_JARVIS = {"jarvis", "core", "memory", "actions", "plugins"}


@dataclass
class Ferramenta:
    nome: str
    descricao: str
    parametros: dict
    executar: Callable | None
    origem: str = ""                    # "jarvis/musica" ou, nas extensões, o nome do arquivo
    ajustes: dict | None = None         # seção na folha de ajustes; só extensões
    comportamento: str | None = None    # BLOCKING | NON_BLOCKING
    agenda: str | None = None           # WHEN_IDLE | SILENT | INTERRUPT
    valida: bool = True
    erro: str = ""
    embutida: bool = False              # parte do Jarvis: não se desliga nem aparece na folha Plugins

    @property
    def extensao(self) -> bool:
        return self.origem.endswith(".py") and "/" not in self.origem


class Recusada(ValueError):
    """Por que a ferramenta não entra. O texto vai para a folha Plugins e precisa se entender sozinho."""


# ---------------------------------------------------------------- registro

class Registro:
    """As ferramentas na ordem em que chegaram. Voz, tela e extensões usam ao mesmo tempo, cada uma na sua thread."""

    def __init__(self, log=print, avisar=None) -> None:
        self._log, self._avisar = log, avisar
        self._trava = threading.Lock()
        self._todas: list[Ferramenta] = []          # válidas e recusadas
        self._ativas: dict[str, Ferramenta] = {}

    def adicionar(self, ferramenta: Ferramenta) -> bool:
        """Confere e guarda. Falso se foi recusada; nunca levanta erro."""
        guardada = self._guardar(ferramenta, self._log)
        if not guardada.valida:
            _dizer(self._log, f"Ferramenta recusada: {guardada.nome or 'sem nome'}: {guardada.erro}")
            if guardada.embutida:
                _dizer(self._avisar, f"A ferramenta {guardada.nome or 'sem nome'} não carregou e ficou de fora.")
        return guardada.valida

    def _guardar(self, ferramenta: Ferramenta, log) -> Ferramenta:
        """Guarda e devolve a cópia conferida ou, se algo não serve, a recusada. Contar a recusa é de quem chamou."""
        try:
            nova = _conferida(ferramenta, log)
        except Recusada as erro:
            nova = _recusada(ferramenta, str(erro))
        except Exception as erro:
            nova = _recusada(ferramenta, f"A definição da ferramenta está errada: {_motivo(erro)}")
        with self._trava:
            dona = self._dona(nova) if nova.valida else None
            if dona is not None:
                nova = _recusada(nova, f'O nome "{nova.nome}" já é da extensão {dona.origem}.' if dona.extensao else
                                 f'O nome "{nova.nome}" já é de uma ferramenta do Jarvis. Escolha outro.')
            self._todas.append(nova)
            if nova.valida:
                self._ativas[nova.nome] = nova
        return nova

    def _dona(self, nova: Ferramenta) -> Ferramenta | None:
        """Quem já usa o nome. A do Jarvis que não carregou não cede o lugar a uma extensão."""
        for outra in self._todas:
            if outra.nome == nova.nome and (outra.valida or (nova.extensao and not outra.extensao)):
                return outra
        return None

    def tem(self, nome: str) -> bool:
        """Verdadeiro também para a que o usuário desligou."""
        with self._trava:
            return nome in self._ativas

    def nomes(self) -> list[str]:
        with self._trava:
            return list(self._ativas)

    def agenda(self, nome: str) -> str | None:
        """Quando o modelo trata do resultado. Vai na resposta da ferramenta, não na declaração."""
        with self._trava:
            ferramenta = self._ativas.get(nome)
        return ferramenta.agenda if ferramenta else None

    def declaracoes(self) -> list[dict]:
        """O que a sessão do Gemini recebe em `function_declarations`: só as ligadas."""
        lista = []
        for f in self._copia():
            if f.valida and _ligada(f):
                lista.append({"name": f.nome, "description": f.descricao, "parameters": copy.deepcopy(f.parametros),
                              **({"behavior": f.comportamento} if f.comportamento else {})})
        return lista

    def executar(self, nome: str, parametros: dict | None, player=None, falar=None) -> str:
        """Roda a ferramenta até o fim e devolve sempre texto, porque outra coisa derruba a conexão da voz."""
        with self._trava:
            ferramenta = self._ativas.get(nome)
        if ferramenta is None or ferramenta.executar is None:
            return _resposta(False, f'A ferramenta "{nome}" não está disponível.')
        if not _ligada(ferramenta):
            return _resposta(False, f'A ferramenta "{nome}" está desligada. Ela pode ser ligada em Plugins.')
        try:
            opcionais = _que_ela_aceita(ferramenta.executar, {
                "player": player, "session_memory": None, "falar": falar or (lambda texto: None)})
            return _em_texto(ferramenta.executar(copy.deepcopy(dict(parametros or {})), **opcionais))
        except (Exception, SystemExit) as erro:      # um sys.exit() lá dentro fecharia o Jarvis
            _dizer(self._log, f"{nome} falhou:\n{_rastro(erro)}")
            _dizer(self._avisar, f"{nome} falhou: {_motivo(erro)}")
            return _resposta(False, f"{nome} falhou: {_motivo(erro)}")

    def para_tela(self) -> list[dict]:
        """A folha Plugins: tudo que não é embutido, inclusive o recusado."""
        lista = [f for f in self._copia() if not f.embutida]
        usados = {f.nome for f in lista if f.valida}
        itens = []
        for f in lista:
            nome = f.nome
            if not f.valida:
                nome = _nome_livre(Path(f.origem).stem if f.extensao else f.nome or "sem nome", usados)
                usados.add(nome)
            itens.append({"name": nome, "description": f.descricao if f.valida else "", "file": f.origem,
                          "valid": f.valida, "error": f.erro, "enabled": f.valida and _ligada(f)})
        return itens

    def ajustes_para_tela(self) -> list[dict]:
        """A folha de ajustes: uma seção por `namespace`, a da primeira ferramenta que o declarou."""
        secoes: dict[str, dict] = {}
        for f in self._copia():
            if not f.valida or not f.ajustes or not _ligada(f) or f.ajustes["namespace"] in secoes:
                continue
            espaco = f.ajustes["namespace"]
            secoes[espaco] = {**f.ajustes, "fields": [dict(campo) for campo in f.ajustes["fields"]],
                              "values": dict(preferencias.ajustes_extensao(espaco))}
        return list(secoes.values())

    def _copia(self) -> list[Ferramenta]:
        with self._trava:
            return list(self._todas)


def _ligada(ferramenta: Ferramenta) -> bool:
    """Lida na hora, para o botão da folha Plugins valer já."""
    return ferramenta.embutida or preferencias.extensao_ligada(ferramenta.nome)


def _que_ela_aceita(funcao: Callable, opcionais: dict) -> dict:
    """Só os argumentos que a função declara; quem tem **kw recebe todos."""
    try:
        declarados = list(inspect.signature(funcao).parameters.values())
    except (TypeError, ValueError):
        return {}
    if any(a.kind is a.VAR_KEYWORD for a in declarados):
        aceitos = set(opcionais)
    else:
        aceitos = {a.name for a in declarados if a.kind in (a.POSITIONAL_OR_KEYWORD, a.KEYWORD_ONLY)}
    if declarados:
        aceitos.discard(declarados[0].name)      # o primeiro lugar é dos parâmetros do modelo, seja qual for o nome
    return {nome: valor for nome, valor in opcionais.items() if nome in aceitos}


def _em_texto(retorno) -> str:
    if retorno is None or (isinstance(retorno, str) and not retorno.strip()):
        return _resposta(True, "Terminou, sem devolver detalhes.")
    if isinstance(retorno, (dict, list)):
        try:
            return json.dumps(retorno, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            pass
    return str(retorno)


def _nome_livre(nome: str, usados: set[str]) -> str:
    """A página usa o nome como chave da linha: repetido, ganha um número."""
    livre, vez = nome, 2
    while livre in usados:
        livre, vez = f"{nome} ({vez})", vez + 1
    return livre


# ---------------------------------------------------------------- conferência

def _conferida(ferramenta: Ferramenta, log) -> Ferramenta:
    """Uma cópia limpa, pronta para declarar. Levanta Recusada com o que está errado."""
    if not ferramenta.valida:
        raise Recusada(ferramenta.erro or "Não pôde ser carregada.")
    if not isinstance(ferramenta.nome, str) or not _NOME.fullmatch(ferramenta.nome):
        raise Recusada(f"O nome {str(ferramenta.nome)[:80]!r} não serve: use de 1 a 64 letras sem acento, números ou "
                       "_, sem começar por número.")
    descricao = ferramenta.descricao.strip() if isinstance(ferramenta.descricao, str) else ""
    if not descricao:
        raise Recusada("Falta a descrição, o texto que diz ao Jarvis quando usar a ferramenta (DESCRICAO).")
    executar = ferramenta.executar
    if not callable(executar) and not (executar is None and ferramenta.embutida):
        raise Recusada("Falta a função que faz o trabalho (ferramenta).")
    if inspect.iscoroutinefunction(executar) or inspect.isasyncgenfunction(executar):
        raise Recusada("A função da ferramenta precisa ser comum, sem async.")
    parametros = _esquema_da_raiz(ferramenta.parametros)
    ajustes, problema = _secao_de_ajustes(ferramenta)
    if problema:
        _dizer(log, f"{ferramenta.nome} ficou sem folha de ajustes: {problema}")
    return replace(ferramenta, descricao=descricao, parametros=parametros, ajustes=ajustes, erro="",
                   comportamento=_opcao(ferramenta.comportamento, _COMPORTAMENTOS),
                   agenda=_opcao(ferramenta.agenda, _AGENDAS))


def _recusada(ferramenta, motivo: str) -> Ferramenta:
    nome = getattr(ferramenta, "nome", "")
    return Ferramenta(nome=nome if isinstance(nome, str) else str(nome), descricao="", parametros={}, executar=None,
                      origem=str(getattr(ferramenta, "origem", "") or ""), valida=False, erro=motivo,
                      embutida=getattr(ferramenta, "embutida", False) is True)


def _opcao(valor, aceitas: tuple[str, ...]) -> str | None:
    texto = valor.strip().upper() if isinstance(valor, str) else ""
    return texto if texto in aceitas else None


def _secao_de_ajustes(ferramenta: Ferramenta) -> tuple[dict | None, str]:
    """A seção com as chaves que a tela lê e, se o que veio não serve, o porquê."""
    bruto = ferramenta.ajustes
    if bruto is None:
        return None, ""
    if not isinstance(bruto, dict):
        return None, "AJUSTES precisa ser um dicionário."
    if not isinstance(bruto.get("fields"), list):
        return None, "falta a lista fields em AJUSTES."
    acao = bruto.get("action")
    if not isinstance(acao, dict) or not callable(acao.get("run")):
        acao = None
    return {
        "plugin": ferramenta.nome,
        "namespace": str(bruto.get("namespace") or ferramenta.nome),
        "title": str(bruto.get("title") or ferramenta.nome),
        "fields": [dict(campo) for campo in bruto["fields"] if isinstance(campo, dict)],
        "action": {"label": str(acao.get("label") or "Testar"), "run": acao["run"]} if acao else None,
    }, ""


def _esquema_da_raiz(bruto) -> dict:
    esquema = _esquema(bruto or {"type": "OBJECT"}, "")
    if esquema["type"] != "OBJECT":
        raise Recusada("O esquema dos parâmetros (SCHEMA) precisa ser do tipo OBJECT.")
    esquema.setdefault("properties", {})
    return esquema


def _esquema(bruto, caminho: str) -> dict:
    """Cópia com os tipos em maiúsculas, conferida até o último nível. `caminho` é o parâmetro: "nos[].id"."""
    def falha(problema: str) -> Recusada:
        return Recusada(f'No parâmetro "{caminho}": {problema}' if caminho else f"No SCHEMA: {problema}")

    if not isinstance(bruto, dict):
        raise falha("a definição precisa ser um dicionário.")
    tipo = bruto.get("type")
    tipo = tipo.strip().upper() if isinstance(tipo, str) else tipo
    if tipo not in _TIPOS:
        raise falha(f"falta o tipo, ou ele não existe. Use um destes: {', '.join(_TIPOS)}.")
    limpo = {"type": tipo}
    for chave, valor in bruto.items():
        if chave in _SIMPLES:
            esperado, nome_do_esperado = _SIMPLES[chave]
            if not isinstance(valor, esperado) or (chave != "nullable" and isinstance(valor, bool)):
                raise falha(f"{chave} precisa ser {nome_do_esperado}.")
            limpo[chave] = valor
        elif chave not in _ESTRUTURA:
            raise falha(f"o Gemini não aceita {chave}.")

    if "enum" in bruto:
        opcoes = bruto["enum"]
        if tipo != "STRING":
            raise falha("enum só vale para o tipo STRING.")
        if not isinstance(opcoes, (list, tuple)) or not opcoes \
                or not all(isinstance(o, str) and o.strip() for o in opcoes):
            raise falha("enum precisa ser uma lista de textos, sem nenhum vazio.")
        limpo["enum"] = list(opcoes)
    if tipo == "ARRAY" and "items" not in bruto:
        raise falha("falta items, que diz o que vai dentro da lista.")
    if "items" in bruto:
        limpo["items"] = _esquema(bruto["items"], f"{caminho}[]")
    if "properties" in bruto:
        campos = bruto["properties"]
        if not isinstance(campos, dict) or not all(isinstance(nome, str) and nome for nome in campos):
            raise falha("properties precisa ser um dicionário com o nome de cada campo.")
        limpo["properties"] = {nome: _esquema(campo, f"{caminho}.{nome}" if caminho else nome)
                               for nome, campo in campos.items()}
    if "required" in bruto:
        exigidos = bruto["required"]
        if not isinstance(exigidos, (list, tuple)):
            raise falha("required precisa ser uma lista de nomes.")
        sobrando = [str(nome) for nome in exigidos if nome not in limpo.get("properties", {})]
        if sobrando:
            raise falha(f'required pede "{sobrando[0]}", que não está em properties.')
        limpo["required"] = list(exigidos)
    return limpo


# ---------------------------------------------------------------- extensões

def carregar_extensoes(pasta, registro: Registro, log=print, avisar=None) -> int:
    """Abre os .py da pasta, em ordem alfabética, e devolve quantos ficaram ativos. O erro de um fica nele."""
    pasta = Path(pasta)
    try:
        # Com _ na frente é modelo ou arquivo de apoio; com ponto, sobra que o Mac cria ao copiar de um pendrive.
        arquivos = sorted((a for a in pasta.iterdir() if a.suffix == ".py" and a.name[0] not in "_." and a.is_file()),
                          key=lambda a: (a.name.casefold(), a.name))
    except OSError as erro:
        _dizer(log, f"Extensões: pasta indisponível ({type(erro).__name__}): {pasta}")
        return 0
    _abrir_pacote(pasta)
    ativas = 0
    for arquivo in arquivos:
        inicio, rastro = time.perf_counter(), ""
        try:
            ferramenta = _ler_extensao(arquivo)
        except (Exception, SystemExit) as erro:
            rastro = "" if isinstance(erro, Recusada) else "\n" + _rastro(erro)
            ferramenta = Ferramenta(arquivo.stem, "", {}, None, origem=arquivo.name, valida=False,
                                    erro=_por_que_nao_abriu(erro, arquivo))
        demora = time.perf_counter() - inicio
        guardada = registro._guardar(ferramenta, log)
        ativas += guardada.valida
        _dizer(log, f"Extensão {arquivo.name}: " + (f"ativa como {guardada.nome}." if guardada.valida else
                                                    f"recusada. {guardada.erro}{rastro}"))
        if demora > DEMORA_S:
            _dizer(log, f"Extensão {arquivo.name} levou {demora:.1f} s para abrir e atrasa a abertura do Jarvis.")
    _dizer(log, f"Extensões: {ativas} de {len(arquivos)} ativas.")
    recusadas = len(arquivos) - ativas
    if recusadas:
        _dizer(avisar, ("1 extensão não carregou" if recusadas == 1 else f"{recusadas} extensões não carregaram")
               + ". O motivo está em Plugins.")
    return ativas


def preparar_pasta(pasta: Path, modelo: Path, log=print) -> None:
    """Quem instalou o Jarvis acha a pasta criada, com o modelo dentro. O que a pessoa mudou nele fica como está."""
    try:
        destino = pasta / modelo.name
        if modelo.is_file() and not destino.exists():
            pasta.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(modelo.read_bytes())
    except OSError as erro:
        _dizer(log, f"Extensões: não criei a pasta ({type(erro).__name__}): {pasta}")


def _abrir_pacote(pasta: Path) -> None:
    """Faz `from extensoes import _apoio` procurar nesta pasta, e não na de uma carga anterior."""
    for nome in [n for n in sys.modules if n.split(".")[0] == _PACOTE]:
        del sys.modules[nome]
    pacote = types.ModuleType(_PACOTE)
    pacote.__path__ = [str(pasta)]
    sys.modules[_PACOTE] = pacote
    importlib.invalidate_caches()


def _ler_extensao(arquivo: Path) -> Ferramenta:
    nome = f"{_PACOTE}.{arquivo.stem}"
    spec = importlib.util.spec_from_file_location(nome, arquivo)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nome] = modulo
    try:
        spec.loader.exec_module(modulo)
    except BaseException:
        sys.modules.pop(nome, None)
        raise
    if not hasattr(modulo, "ferramenta") and hasattr(modulo, "PLUGIN"):
        raise Recusada("É uma extensão do formato antigo. Para voltar a funcionar, precisa ser adaptada pelo modelo, "
                       "o arquivo _modelo.py da pasta de extensões.")
    return Ferramenta(nome=getattr(modulo, "NOME", None) or arquivo.stem, descricao=getattr(modulo, "DESCRICAO", ""),
                      parametros=getattr(modulo, "SCHEMA", None), executar=getattr(modulo, "ferramenta", None),
                      origem=arquivo.name, ajustes=getattr(modulo, "AJUSTES", None),
                      comportamento=getattr(modulo, "COMPORTAMENTO", None), agenda=getattr(modulo, "AGENDA", None))


def _por_que_nao_abriu(erro: BaseException, arquivo: Path) -> str:
    """O motivo em português do dia a dia; o nome do erro e o rastro ficam só no log."""
    if isinstance(erro, Recusada):
        return str(erro)
    if isinstance(erro, SyntaxError):
        onde = Path(erro.filename).name if erro.filename else arquivo.name
        return f"O Python não entendeu a linha {erro.lineno or 1} de {onde}. Confira o que está escrito ali."
    if isinstance(erro, SystemExit):
        return "O arquivo falhou ao abrir: mandou fechar o programa."
    if isinstance(erro, ImportError):
        raiz = (erro.name or "").split(".")[0]
        if raiz == _PACOTE:
            falta = _apoio_ausente(erro, arquivo.parent)
            if falta:
                return (f"Falta o arquivo {falta}. Coloque-o na pasta {arquivo.parent.name}, junto com a extensão, e "
                        "abra o Jarvis de novo.")
        elif raiz in _DO_JARVIS:
            return ("Não combina com esta versão do Jarvis: usa uma parte dele que não existe aqui, e instalar algo não "
                    "resolve.")
        elif isinstance(erro, ModuleNotFoundError) and raiz:
            return f'Usa a biblioteca "{raiz}", que não vem com o Jarvis. Fale com quem fez a extensão.'
    return f"O arquivo falhou ao abrir: {_motivo(erro)}"


def _apoio_ausente(erro: ImportError, pasta: Path) -> str:
    """O arquivo da pasta que a extensão pediu e não está lá, ou "" se o problema é outro."""
    pedido = (erro.name or "").split(".")[1:2] or [getattr(erro, "name_from", None) or ""]
    if not pedido[0] or (pasta / f"{pedido[0]}.py").is_file() or (pasta / pedido[0]).is_dir():
        return ""
    return f"{pedido[0]}.py"


# ---------------------------------------------------------------- mensagens

def _dizer(destino, texto: str) -> None:
    """Escreve no log ou no HUD. Um destino com defeito não pode parar quem trabalha."""
    if destino is None:
        return
    try:
        destino(texto)
    except Exception:
        pass


def _motivo(erro: BaseException) -> str:
    return (" ".join(str(erro).split()) or type(erro).__name__)[:MAX_MOTIVO]


def _rastro(erro: BaseException) -> str:
    return "".join(traceback.format_exception(erro)).rstrip()


def _resposta(ok: bool, detalhe: str) -> str:
    return json.dumps({"ok": ok, "detalhe": detalhe}, ensure_ascii=False)
