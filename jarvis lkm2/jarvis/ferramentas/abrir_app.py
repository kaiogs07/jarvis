"""Abrir um programa pelo nome que a pessoa falou.

O nome é comparado com a lista de programas que o próprio sistema informa, sempre por
palavras inteiras: "xcode" não é o Visual Studio Code. O que se abre é o identificador que
veio dessa lista; o texto falado nunca vira caminho nem comando. Na dúvida entre dois
programas, pergunta em vez de escolher.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from jarvis import parte, plataforma
from jarvis.ferramentas import controle_janelas as janelas
from jarvis.ferramentas.controle_comum import Recusa, anotar, campo, parametros, registrar, responder, rodar, simples
from jarvis.nucleo import entrada

DESCRICAO = (
    "Opens a program installed on this computer by the name the user said: any app or game, including Steam and Epic "
    "('abre o Premiere', 'abre a calculadora'). Pass only the name. Tell the user what situacao and detalhe say, never "
    "what you meant to do: aberto = it opened; ja_estava_aberto = it was already open; abrindo = the system accepted "
    "but nothing showed up yet; site = there is no program, so it opened in the browser; falhou = it did not open. "
    "When opcoes comes back, ask which one. To open a website use browser_control; to do things inside a program, "
    "computer_control."
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "app_name": {"type": "STRING", "description": "Only the program name, as the user said it: no 'abrir', no "
                                                      "path, no command-line options."},
    },
    "required": ["app_name"],
}

VALE_POR_S = 600           # a lista de programas
REFAZER_APOS_S = 60        # não achou: pode ter sido instalado agora
PRAZO_DA_LISTA = 20.0      # o PowerShell, num notebook lento, leva mais de 10 s só para subir
PRAZO_DE_ABRIR = 8.0
PRAZO_DE_APARECER = 8.0
PRAZO_DE_VIR = 1.0         # para a frente, quem já estava aberto


@dataclass(frozen=True)
class Programa:
    nomes: tuple[str, ...]                 # o primeiro é o que se fala
    comando: tuple[str, ...] = ()          # vazio: `alvo` vai pelo programa padrão do sistema
    alvo: str = ""
    pacote: str = ""                       # Mac: a pasta .app, para achar o processo
    processos: frozenset[str] = frozenset()
    so_janela: bool = False                # sempre há um Explorador, um Finder ou um console rodando: só a janela conta
    console: bool = False


# ---------------------------------------------------------------- nomes que cada sistema chama de um jeito

_GENERICOS = {
    "arquivos": ("arquivos", "meus arquivos", "explorador", "explorador de arquivos", "gerenciador de arquivos",
                 "windows explorer", "file explorer", "explorer", "files", "finder"),
    "ajustes": ("configuracoes", "ajustes", "configuracoes do sistema", "ajustes do sistema", "settings",
                "configuracoes do windows", "preferencias do sistema", "system settings", "system preferences"),
    "tarefas": ("gerenciador de tarefas", "monitor de atividade", "task manager", "activity monitor",
                "monitor do sistema"),
    "prompt": ("prompt", "prompt de comando", "cmd", "command prompt"),
    "powershell": ("powershell", "windows powershell"),
    "terminal": ("terminal", "linha de comando"),
    "calculadora": ("calculadora", "calculator", "calc"),
    "notas": ("bloco de notas", "notepad", "editor de texto", "editor de texto simples", "text editor", "textedit"),
    "navegador": ("navegador", "navegador de internet", "browser", "web browser", "internet"),
}
_GENERICO_DE = {nome: tipo for tipo, nomes in _GENERICOS.items() for nome in nomes}
_FALADO = {"arquivos": "Arquivos", "ajustes": "Ajustes do sistema", "tarefas": "Gerenciador de tarefas",
           "prompt": "Prompt de comando", "powershell": "PowerShell", "terminal": "Terminal",
           "calculadora": "Calculadora", "notas": "Editor de texto"}
_NO_MAC = {"ajustes": "com.apple.systempreferences", "tarefas": "com.apple.ActivityMonitor",
           "terminal": "com.apple.Terminal", "prompt": "com.apple.Terminal", "powershell": "com.apple.Terminal",
           "calculadora": "com.apple.calculator", "notas": "com.apple.TextEdit"}
_NO_LINUX = {"ajustes": ("gnome-control-center", "systemsettings", "xfce4-settings-manager"),
             "tarefas": ("gnome-system-monitor", "plasma-systemmonitor", "ksysguard", "xfce4-taskmanager"),
             "calculadora": ("gnome-calculator", "kcalc", "mate-calc", "galculator"),
             "notas": ("gnome-text-editor", "gedit", "kate", "kwrite", "mousepad", "xed")}

_APELIDOS = {"vscode": "visual studio code", "vs code": "visual studio code", "code": "visual studio code",
             "zap": "whatsapp", "epic": "epic games launcher", "epic games": "epic games launcher"}
_SITES = {"netflix": "https://www.netflix.com", "youtube": "https://www.youtube.com",
          "instagram": "https://www.instagram.com", "tiktok": "https://www.tiktok.com",
          "whatsapp": "https://web.whatsapp.com", "telegram": "https://web.telegram.org",
          "gmail": "https://mail.google.com", "spotify": "https://open.spotify.com", "discord": "https://discord.com/app"}
_SO_EXISTE_EM = {"macOS": {"safari", "xcode", "final cut", "final cut pro", "logic pro", "imovie", "garageband",
                           "keynote", "pages", "numbers", "facetime"},
                 "Windows": {"paint", "wordpad", "xbox", "microsoft store", "notepad++"}}
_NO_LIBREOFFICE = {"word": "writer", "excel": "calc", "powerpoint": "impress"}
_FINAIS_DE_SITE = {"com", "br", "net", "org", "io", "app", "dev", "gov", "edu", "tv", "me", "co", "ai", "us", "pt",
                   "info", "online", "site", "store", "shop", "blog", "news", "gg", "uk", "de", "fr", "es", "it"}
_FABRICANTES = {"adobe", "google", "microsoft", "mozilla", "apple", "jetbrains", "libreoffice", "autodesk"}
_NAO_E_PROGRAMA = re.compile(r"\b(un ?install(er)?|desinstala(r|dor)|leia ?me|read ?me|help|ajuda|manual|"
                             r"release notes|website)\b")


def abrir(nome: str) -> dict:
    """Abre e confere. Devolve ok, detalhe e situacao, ou opcoes quando precisa perguntar."""
    try:
        return {"ok": True, **_atender(nome)}
    except Recusa as recusa:
        return {"ok": False, **recusa.campos, "detalhe": str(recusa)}
    except (Exception, SystemExit) as erro:
        anotar("open_app", erro)
        return {"ok": False, "situacao": "falhou", "detalhe": "Não consegui abrir: o sistema deu um erro."}


def _atender(nome) -> dict:
    dito = str(nome or "").strip()
    if not dito:
        raise Recusa("Qual programa devo abrir?")
    if len(dito) > 100 or re.search(r"[\r\n]", dito):
        raise Recusa("Isso é grande demais para um nome de programa. Diga só o nome.")
    if re.match(r"https?://\S+$", dito, re.IGNORECASE):
        return _abrir_site(dito, "Abri o endereço no navegador.")
    # "Halo: Infinite" é nome de jogo; "ms-msdt:/id" e "steam:" são comandos disfarçados.
    if re.search(r"[/\\]", dito) or re.match(r"[a-z][a-z0-9+.-]*:(?!\s)", dito, re.IGNORECASE):
        raise Recusa("Só abro programa pelo nome, não por caminho nem por comando.")
    limpo = _sem_apoio(dito)
    pedido = simples(limpo)
    if not pedido:
        raise Recusa("Qual programa devo abrir?")
    sexta = parte("sexta")
    if sexta and sexta.e_o_nome_dela(pedido) and pedido != _meu_nome():
        return {"app": sexta.ajustes()["nome"], "situacao": "aberto", "detalhe": sexta.abrir()["detalhe"]}
    if pedido in (_meu_nome(), "jarvis"):
        return {"app": "Jarvis", "situacao": "ja_estava_aberto", "detalhe": "Já estou aberto."}
    if pedido in _GENERICO_DE:
        return _abrir_generico(_GENERICO_DE[pedido])
    pedido = _APELIDOS.get(pedido, pedido)
    return _abrir_programa(_procurar(pedido, limpo)) if _site_de(limpo) is None else _programa_ou_site(pedido, limpo)


def _meu_nome() -> str:
    from jarvis.nucleo import preferencias
    return simples(preferencias.nome_assistente())


def _sem_apoio(dito: str) -> str:
    """O nome sem aspas, sem extensão e sem "o aplicativo" na frente."""
    nome = dito.strip(" \"'“”‘’`")
    nome = re.sub(r"\.(exe|app)$", "", nome, flags=re.IGNORECASE)
    apoio = r"^((o|a)\s+(aplicativo|app|programa|jogo)|aplicativo|programa|jogo|o|a)\s+(?=\S)"
    return re.sub(apoio, "", nome, flags=re.IGNORECASE).strip()


# ---------------------------------------------------------------- achar

def _procurar(pedido: str, dito: str) -> Programa:
    """O programa que combina com o pedido, ou Recusa com os nomes parecidos."""
    # O nome de um serviço conhecido não é erro de grafia: "gmail" se parece com Mail, e não é ele.
    achado = _nos_instalados(pedido, _pelo_nome if pedido in _SITES else _mais_parecido)
    if achado is not None:
        return achado
    if pedido in _SITES:
        return Programa((dito,), alvo=_SITES[pedido])
    raise _nao_achei(pedido, dito)


def _nos_instalados(pedido: str, escolher) -> Programa | None:
    achado = escolher(pedido, _instalados())
    if achado is None and _idade_da_lista() > REFAZER_APOS_S:
        achado = escolher(pedido, _instalados(refazer=True))
    return achado


def _mais_parecido(pedido: str, lista: list[Programa]) -> Programa | None:
    return _pelo_nome(pedido, lista) or _quase_igual(pedido, lista)


def _pelo_nome(pedido: str, lista: list[Programa]) -> Programa | None:
    """O nome igual ou, se não há, o que traz todas as palavras do pedido com menos palavras a mais."""
    for programa in lista:
        if pedido in map(simples, programa.nomes):
            return programa
    palavras = set(pedido.split())
    candidatos: list[tuple[int, str, tuple, Programa]] = []
    for programa in lista:
        for nome in map(simples, programa.nomes):
            if palavras <= set(nome.split()):
                sem_versao, versao = _separar_versao(nome)
                sobra = len(set(sem_versao.split()) - palavras)
                candidatos.append((sobra, sem_versao, versao, programa))
    if not candidatos:
        return None
    menor = min(sobra for sobra, *_ in candidatos)
    melhores = [c for c in candidatos if c[0] == menor]
    if len({sem_versao for _, sem_versao, _, _ in melhores}) > 1 and len({c[3] for c in melhores}) > 1:
        raise _duvida([c[3] for c in melhores])
    return max(melhores, key=lambda c: c[2])[3]        # versões do mesmo programa: a mais nova


def _separar_versao(nome: str) -> tuple[str, tuple[int, ...]]:
    """"adobe photoshop 2026" é "adobe photoshop", versão (2026,)."""
    numeros = [palavra for palavra in nome.split() if re.fullmatch(r"v?\d+", palavra)]
    return " ".join(p for p in nome.split() if p not in numeros), tuple(int(n.lstrip("v")) for n in numeros)


def _quase_igual(pedido: str, lista: list[Programa]) -> Programa | None:
    """Erro de grafia ou de audição ("spotfy"). Só vale quando há um candidato e nenhuma dúvida."""
    achados = {programa for programa in lista
               if any(_semelhanca(pedido, simples(nome)) >= 0.85 and _sinais(pedido) == _sinais(nome)
                      for nome in programa.nomes)}
    if len(achados) > 1:
        raise _duvida(achados)
    return next(iter(achados), None)


def _semelhanca(um: str, outro: str) -> float:
    return SequenceMatcher(None, um, outro).ratio()


def _sinais(nome: str) -> list[str]:
    return re.findall(r"[+#]", nome)


def _duvida(programas: Iterable[Programa]) -> Recusa:
    nomes = sorted({p.nomes[0] for p in programas})[:5]
    return Recusa(f"Há mais de um programa com esse nome: {', '.join(nomes)}. Qual deles?", opcoes=nomes)


def _nao_achei(pedido: str, dito: str) -> Recusa:
    lista = _instalados()
    for sistema, nomes in _SO_EXISTE_EM.items():
        if pedido in nomes and sistema != plataforma.NOME:
            return Recusa(f"{dito} só existe no {sistema}; este computador usa {plataforma.NOME}.")
    if plataforma.LINUX:
        for palavra, par in _NO_LIBREOFFICE.items():
            if palavra in pedido.split():
                pares = [p.nomes[0] for p in lista if {"libreoffice", par} <= set(simples(p.nomes[0]).split())]
                return Recusa(f"O {dito} não existe para Linux." + (f" Aqui há o {pares[0]}. Quer esse?" if pares else ""),
                              **({"opcoes": pares[:5]} if pares else {}))
    palavras = {palavra for palavra in pedido.split() if len(palavra) > 2}
    # Só pelo nome que a pessoa ouve: "chrome" se parece com Home, que no Mac em português é a Casa.
    notas = {nome: _semelhanca(pedido, simples(nome)) + bool(palavras & set(simples(nome).split()))
             for nome in (p.nomes[0] for p in lista)}
    parecidos = sorted((nome for nome, nota in notas.items() if nota >= 0.65), key=lambda nome: -notas[nome])[:5]
    return Recusa(f"Não achei {dito} entre os programas instalados."
                  + (f" Parecidos: {', '.join(parecidos)}." if parecidos else ""),
                  **({"opcoes": parecidos} if parecidos else {}))


# ---------------------------------------------------------------- sites

def _site_de(dito: str) -> str | None:
    """O endereço, se o que a pessoa disse tem forma de domínio ("globo.com")."""
    dominio = re.fullmatch(r"(?:[a-z0-9-]+\.)+([a-z]{2,})", dito.lower())
    return f"https://{dito.lower()}" if dominio and dominio[1] in _FINAIS_DE_SITE else None


def _programa_ou_site(pedido: str, dito: str) -> dict:
    """zoom.us e Paint.NET são programas com nome de site: o instalado vem primeiro."""
    programa = _nos_instalados(pedido, _pelo_nome)
    return _abrir_programa(programa) if programa else _abrir_site(_site_de(dito), f"Abri {dito} no navegador.")


def _abrir_site(endereco: str, detalhe: str, **campos) -> dict:
    plataforma.abrir(endereco)
    return {**campos, "situacao": "site", "detalhe": detalhe}


# ---------------------------------------------------------------- a lista do sistema

_trava = threading.Lock()
_lista: list[Programa] = []
_feita_em: float | None = None


def _idade_da_lista() -> float:
    return float("inf") if _feita_em is None else time.monotonic() - _feita_em


def _instalados(refazer: bool = False) -> list[Programa]:
    global _lista, _feita_em
    with _trava:
        if refazer or _idade_da_lista() > VALE_POR_S:
            ler = _do_windows if plataforma.WINDOWS else _do_mac if plataforma.MAC else _do_linux
            try:
                nova = [p for p in ler() if not _NAO_E_PROGRAMA.search(simples(p.nomes[0]))]
            except (OSError, ValueError) as erro:
                anotar("open_app", erro)
                nova = []
            # Lista vazia é leitura que falhou: a de antes ainda serve.
            _lista, _feita_em = nova or _lista, time.monotonic()
        return list(_lista)


def _do_windows() -> Iterator[Programa]:
    """Tudo o que está no menu Iniciar, inclusive da Loja e atalhos de jogos.

    Pergunta direto ao Windows, na hora. O PowerShell, que traz a mesma lista, é lento e há computador que o bloqueia;
    sem os dois, sobram os atalhos das pastas do menu, que não trazem os da Loja.
    """
    for ler in (_da_pasta_de_aplicativos, _do_powershell):
        try:
            itens = ler()
        except Exception as erro:              # cada um falha do seu jeito, e ainda há outro para tentar
            anotar("open_app", erro)
            continue
        achados = [Programa((nome,), ("explorer.exe", f"shell:AppsFolder\\{numero}"),
                            processos=_nomes_de_processo(nome, _executavel(numero)))
                   for nome, numero in itens
                   if nome and numero and not numero.lower().startswith(("http:", "https:"))]
        if achados:
            yield from achados
            return
    yield from _dos_atalhos_do_windows()


def _da_pasta_de_aplicativos() -> list[tuple[str, str]]:
    """(nome, identificador) de cada item da pasta de aplicativos do Windows."""
    import comtypes
    from comtypes.client import CreateObject
    comtypes.CoInitialize()
    try:
        return _itens_da_pasta(CreateObject("Shell.Application", dynamic=True))
    finally:
        comtypes.CoUninitialize()


def _itens_da_pasta(sistema) -> list[tuple[str, str]]:
    # Numa função à parte: os objetos do Windows precisam sumir antes do CoUninitialize, ou o processo cai.
    itens = sistema.NameSpace("shell:AppsFolder").Items()
    return [(str(item.Name or ""), str(item.Path or "")) for item in map(itens.Item, range(itens.Count))]


def _do_powershell() -> list[tuple[str, str]]:
    saida = rodar(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                   "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                  PRAZO_DA_LISTA)
    saida = (saida or "").lstrip("\ufeff").strip()
    itens = json.loads(saida) if saida else []
    return [(str(item.get("Name") or ""), str(item.get("AppID") or ""))
            for item in (itens if isinstance(itens, list) else [itens])]


def _dos_atalhos_do_windows() -> Iterator[Programa]:
    for base in filter(None, (os.environ.get("APPDATA"), os.environ.get("PROGRAMDATA"))):
        for atalho in sorted((Path(base) / "Microsoft/Windows/Start Menu/Programs").rglob("*")):
            if atalho.suffix.lower() in (".lnk", ".appref-ms"):
                yield Programa((atalho.stem,), alvo=str(atalho), processos=_nomes_de_processo(atalho.stem))


def _executavel(identificador: str) -> str:
    """O programa dentro do identificador: "{…}\\Pasta\\Photoshop.exe", "Microsoft.Office.WINWORD.EXE.15" ou
    "com.squirrel.Discord.Discord"."""
    com_exe = re.search(r"([^\\.]+)\.exe\b", identificador, re.IGNORECASE)
    return com_exe[1] if com_exe else identificador.partition("!")[0].rpartition(".")[2]


def _do_mac() -> Iterator[Programa]:
    for base in (Path("/Applications"), Path("/System/Applications"), Path.home() / "Applications"):
        for pacote in _pacotes(base, 2):
            mostrado = _nome_mostrado(pacote)
            yield Programa(tuple(dict.fromkeys((mostrado or pacote.stem, pacote.stem))), ("open", str(pacote)),
                           pacote=str(pacote), processos=_nomes_de_processo(mostrado, pacote.stem))


def _pacotes(pasta: Path, descer: int) -> Iterator[Path]:
    try:
        dentro = sorted(pasta.iterdir())
    except OSError:
        return
    for item in dentro:
        if item.name.startswith("."):
            continue
        if item.suffix == ".app":
            yield item
        elif descer and item.is_dir():
            yield from _pacotes(item, descer - 1)


def _nome_mostrado(pacote: Path) -> str:
    """O nome traduzido, que é o que aparece no Finder ("Calculadora")."""
    try:
        from Foundation import NSFileManager
        return str(NSFileManager.defaultManager().displayNameAtPath_(str(pacote))).removesuffix(".app")
    except Exception:
        return ""


def _do_linux() -> Iterator[Programa]:
    vistos: set[str] = set()
    for numero, arquivo in _atalhos_do_linux():
        if numero in vistos:
            continue
        vistos.add(numero)                 # o do usuário vem antes e esconde o do sistema, mesmo quando oculto
        dados = _ler_atalho(arquivo)
        nomes = tuple(dict.fromkeys(filter(None, (dados.get("Name[pt_BR]"), dados.get("Name[pt]"), dados.get("Name")))))
        if not nomes or dados.get("Type", "Application") != "Application" or "true" in (
                dados.get("NoDisplay", "").lower(), dados.get("Hidden", "").lower()):
            continue
        yield Programa(nomes, ("gtk-launch", numero), alvo=str(arquivo),
                       processos=_nomes_de_processo(nomes[-1], dados.get("StartupWMClass", ""), numero.rpartition(".")[2]))


def _atalhos_do_linux() -> Iterator[tuple[str, Path]]:
    do_usuario = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    do_sistema = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    bases = dict.fromkeys([do_usuario, *map(Path, filter(None, do_sistema)),
                           Path.home() / ".local/share/flatpak/exports/share", Path("/var/lib/flatpak/exports/share"),
                           Path("/var/lib/snapd/desktop")])
    for base in bases:
        pasta = base / "applications"
        for arquivo in sorted(pasta.rglob("*.desktop")):
            yield "-".join(arquivo.relative_to(pasta).with_suffix("").parts), arquivo


def _ler_atalho(arquivo: Path) -> dict[str, str]:
    """Só a primeira seção do .desktop; as outras são ações do menu de contexto."""
    dados: dict[str, str] = {}
    try:
        linhas = arquivo.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return dados
    for linha in map(str.strip, linhas):
        if linha.startswith("[") and linha != "[Desktop Entry]":
            break
        chave, igual, valor = linha.partition("=")
        if igual and not linha.startswith("#"):
            dados[chave.strip()] = valor.strip()
    return dados


def _nomes_de_processo(nome: str, *outros: str) -> frozenset[str]:
    """Como o processo pode se chamar: "Google Chrome" roda como chrome, "Adobe Photoshop 2026" como photoshop."""
    sem_versao = _separar_versao(simples(nome))[0].split()
    sem_fabricante = sem_versao[1:] if len(sem_versao) > 1 and sem_versao[0] in _FABRICANTES else sem_versao
    formas = ["".join(sem_versao), "".join(sem_fabricante), *(simples(outro).replace(" ", "") for outro in outros)]
    return frozenset(filter(None, formas))


# ---------------------------------------------------------------- os genéricos

def _abrir_generico(tipo: str) -> dict:
    if tipo == "navegador":
        return _abrir_site("https://www.google.com", "Abri o navegador.", app="Navegador")
    montar = _generico_no_windows if plataforma.WINDOWS else _generico_no_mac if plataforma.MAC else _generico_no_linux
    programa = montar(tipo)
    if programa is None:
        raise Recusa(f"Não achei {_FALADO[tipo]} neste computador.")
    return _abrir_programa(programa)


def _generico_no_windows(tipo: str) -> Programa:
    if tipo == "terminal" and not plataforma.achar_programa("wt"):
        tipo = "powershell"
    if tipo in ("ajustes", "tarefas"):
        # O Gerenciador de Tarefas pode pedir elevação, e aí criar o processo direto falha.
        alvo, processo = {"ajustes": ("ms-settings:", "systemsettings"), "tarefas": ("taskmgr.exe", "taskmgr")}[tipo]
        return Programa((_FALADO[tipo],), alvo=alvo, processos=frozenset({processo}))
    comando, processo = {"arquivos": ("explorer.exe", "explorer"), "prompt": ("cmd.exe", "cmd"),
                         "powershell": ("powershell.exe", "powershell"), "terminal": ("wt.exe", "windowsterminal"),
                         "calculadora": ("calc.exe", "calculatorapp"), "notas": ("notepad.exe", "notepad")}[tipo]
    console = tipo in ("prompt", "powershell")
    # Os outros nomes servem para o título: a Calculadora, que é da Loja, e o console não dizem o programa.
    return Programa((_FALADO[tipo],), (comando,), processos=_nomes_de_processo(processo, *_GENERICOS[tipo]),
                    so_janela=console or tipo == "arquivos", console=console)


def _generico_no_mac(tipo: str) -> Programa:
    if tipo == "arquivos":
        return Programa(("Finder",), ("open", str(Path.home())), processos=frozenset({"finder"}), so_janela=True)
    pacote = _pacote_de(_NO_MAC[tipo])
    nome = (_nome_mostrado(Path(pacote)) if pacote else "") or _FALADO[tipo]
    return Programa((nome,), ("open", "-b", _NO_MAC[tipo]), pacote=pacote, processos=_nomes_de_processo(nome))


def _pacote_de(identificador: str) -> str:
    try:
        from AppKit import NSWorkspace
        lugar = NSWorkspace.sharedWorkspace().URLForApplicationWithBundleIdentifier_(identificador)
        return str(lugar.path()) if lugar is not None else ""
    except Exception:
        return ""


def _generico_no_linux(tipo: str) -> Programa | None:
    if tipo == "arquivos":
        return Programa((_FALADO[tipo],), alvo=str(Path.home()), so_janela=True,
                        processos=frozenset({"nautilus", "orgnomenautilus", "dolphin", "thunar", "nemo", "caja"}))
    if tipo in ("terminal", "prompt", "powershell"):
        padrao = plataforma.achar_programa("x-terminal-emulator")
        if padrao:
            return Programa((_FALADO["terminal"],), (padrao,))
        return next((p for p in _instalados() if "TerminalEmulator" in
                     _ler_atalho(Path(p.alvo)).get("Categories", "").split(";")), None)
    for nome in _NO_LINUX[tipo]:
        if caminho := plataforma.achar_programa(nome):
            return Programa((_FALADO[tipo],), (caminho,), processos=_nomes_de_processo(nome))
    return None


# ---------------------------------------------------------------- abrir e conferir

def _abrir_programa(programa: Programa) -> dict:
    nome = programa.nomes[0]
    if programa.alvo.startswith("https://"):
        return _abrir_site(programa.alvo, f"O programa {nome} não está instalado, então abri o site.", app=nome)
    antes = _janelas_de(programa)
    if (antes or _rodando(programa)) and not programa.so_janela:
        veio = _chamar_para_a_frente(programa, antes)
        return {"app": nome, "situacao": "ja_estava_aberto",
                "detalhe": f"{nome} já estava aberto" + (" e veio para a frente." if veio else ".")}
    _mandar_abrir(programa)
    limite = time.monotonic() + PRAZO_DE_APARECER
    conhecidas = {j["id"] for j in antes}
    while time.monotonic() < limite:
        time.sleep(0.5)
        agora = _janelas_de(programa)
        na_frente = janelas.frente()
        veio = bool(na_frente and na_frente["id"]) and _e_dele(programa, na_frente)
        if any(j["id"] not in conhecidas for j in agora) or (not programa.so_janela and _rodando(programa)) or (
                veio and not antes):
            return {"app": nome, "situacao": "aberto", "detalhe": f"Abri {nome}."}
        if veio:
            return {"app": nome, "situacao": "ja_estava_aberto",
                    "detalhe": f"{nome} já estava aberto e veio para a frente."}
    return {"app": nome, "situacao": "abrindo",
            "detalhe": f"Mandei abrir {nome}, e o sistema aceitou, mas ainda não apareceu. Pode ser um programa pesado."}


def _chamar_para_a_frente(programa: Programa, abertas: list[dict]) -> bool:
    """Traz a janela dele e diz se ela veio mesmo. No Mac, e para quem está só na bandeja, é abrindo de novo."""
    if abertas and not plataforma.MAC:
        with entrada.TRAVA:
            return janelas.trazer(abertas[0]) is True
    _mandar_abrir(programa)
    limite = time.monotonic() + PRAZO_DE_VIR
    while not _e_dele(programa, janelas.frente()):
        if time.monotonic() >= limite:
            return False
        time.sleep(0.1)
    return True


def _mandar_abrir(programa: Programa) -> None:
    """Solto do Jarvis: fechar o Jarvis não fecha o programa. Recusa quando o sistema não aceita."""
    try:
        if not programa.comando:
            plataforma.abrir(programa.alvo)
        elif plataforma.WINDOWS:
            _soltar(programa.comando, programa.console)
        elif programa.comando[0] == "gtk-launch":
            if not (_aceitou("gtk-launch", programa.comando[1]) or _aceitou("gio", "launch", programa.alvo)):
                raise _falhou(programa)
        elif programa.comando[0] == "open":
            if not _aceitou(*programa.comando):
                raise _falhou(programa)
        else:
            _soltar(programa.comando)
    except OSError as erro:
        anotar("open_app", erro)
        raise _falhou(programa) from erro


def _falhou(programa: Programa) -> Recusa:
    nome = programa.nomes[0]
    return Recusa(f"O sistema não abriu {nome}. Ele pode ter sido removido ou estar bloqueado.",
                  app=nome, situacao="falhou")


def _soltar(comando: tuple[str, ...], console: bool = False) -> None:
    if plataforma.WINDOWS:
        # Prompt e PowerShell são o próprio console: sem um novo, ficariam invisíveis.
        solto = {"creationflags": 0x10 if console else 0x200 | plataforma.flags_sem_janela()}
    else:
        solto = {"start_new_session": True}
    saida = {} if console else {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    subprocess.Popen(list(comando), close_fds=True, **saida, **solto)


def _aceitou(*comando: str) -> bool:
    """O lançador do sistema entrega o programa e sai. A saída vai fora: presa a ela, a espera duraria até ele fechar."""
    try:
        return subprocess.run(list(comando), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=PRAZO_DE_ABRIR, start_new_session=True).returncode == 0
    except (OSError, subprocess.SubprocessError) as erro:
        anotar("open_app", erro)
        return False


def _rodando(programa: Programa) -> bool:
    try:
        import psutil
        processos = list(psutil.process_iter(["name", "exe"]))
    except Exception:
        return False
    if programa.pacote:
        # Pelo caminho: um ajudante guardado no mesmo pacote não é o programa aberto. A pasta de antes pode variar,
        # porque o Safari roda de um lugar que não é /Applications.
        dentro = f"/{Path(programa.pacote).name}/Contents/MacOS/"
        return any(dentro in str(processo.info.get("exe") or "") for processo in processos)
    nomes = (re.sub(r"\.exe$", "", processo.info.get("name") or "", flags=re.IGNORECASE) for processo in processos)
    return any(simples(nome).replace(" ", "") in programa.processos for nome in nomes)


def _janelas_de(programa: Programa) -> list[dict]:
    try:
        return [j for j in janelas.abertas() if _e_dele(programa, j)]
    except Recusa:
        return []              # Linux sem o wmctrl: sobra conferir pelo processo


def _e_dele(programa: Programa, janela: dict | None) -> bool:
    """A janela é do programa? O fim do título costuma ser o nome dele: "Documento 1 - Word"."""
    if not janela:
        return False
    if simples(janela["programa"]).replace(" ", "") in programa.processos:
        return True
    if programa.console:
        # No Windows 11 quem mostra o console é o Terminal, e o título começa sendo o caminho do programa.
        caminho = re.search(r"([^\\/]+)\.exe\b", janela["titulo"], re.IGNORECASE)
        if caminho and simples(caminho[1]).replace(" ", "") in programa.processos:
            return True
    fim = re.split(r"\s[-–—]\s", janela["titulo"])[-1]
    return not plataforma.MAC and bool(_nomes_de_processo(fim) & programa.processos)


# ---------------------------------------------------------------- ferramenta

def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    nome = campo(parametros(parameters), "app_name")
    registrar(player, f"abrir programa: {' '.join(nome.split())[:60]}")
    feito = abrir(nome)
    return responder(feito.pop("ok"), feito.pop("detalhe"), **feito)
