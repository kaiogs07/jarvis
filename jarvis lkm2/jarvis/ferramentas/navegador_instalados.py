"""Os navegadores deste computador: quais há, qual é o de sempre e como abrir um na janela da pessoa.

Aqui o Jarvis só manda abrir; depois disso não enxerga nem comanda essa janela. Também sai daqui qual
programa pode atender quando é preciso mexer na página (ver `para_controlar`).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import webbrowser
from collections.abc import Iterator
from pathlib import Path, PureWindowsPath
from typing import NamedTuple

from jarvis import plataforma
from jarvis.ferramentas.navegador_enderecos import ErroDoNavegador

ABRIR_S = 10


class Conhecido(NamedTuple):
    falado: str
    windows: str = ""              # nome do programa
    mac: str = ""                  # nome do aplicativo
    linux: tuple[str, ...] = ()    # comandos, do mais comum para o menos
    anonima: str = ""              # opção de janela anônima; vazio quando não há
    apelidos: tuple[str, ...] = ()


CONHECIDOS = {
    "comet": Conhecido("Comet", "comet.exe", "Comet", apelidos=("perplexitycomet",)),
    "chrome": Conhecido("Chrome", "chrome.exe", "Google Chrome",
                        ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"), "--incognito"),
    "edge": Conhecido("Edge", "msedge.exe", "Microsoft Edge", ("microsoft-edge", "microsoft-edge-stable"),
                      "--inprivate", ("msedge",)),
    "firefox": Conhecido("Firefox", "firefox.exe", "Firefox", ("firefox",), "-private-window", ("mozillafirefox",)),
    "opera": Conhecido("Opera", "opera.exe", "Opera", ("opera", "opera-stable"), "--private"),
    "operagx": Conhecido("Opera GX", "opera.exe", "Opera GX", anonima="--private"),
    "brave": Conhecido("Brave", "brave.exe", "Brave Browser", ("brave", "brave-browser"), "--incognito"),
    "vivaldi": Conhecido("Vivaldi", "vivaldi.exe", "Vivaldi", ("vivaldi", "vivaldi-stable"), "--incognito"),
    "safari": Conhecido("Safari", mac="Safari"),
}
SO_NA_JANELA_DA_PESSOA = ("comet", "firefox", "safari")   # o Playwright não os comanda; o Chrome atende por eles
_CANAIS = {"chrome": "chrome", "edge": "msedge"}

# Nem todo navegador se registra no Windows com o caminho certo; estes têm pasta conhecida.
_PASTAS_WINDOWS = {
    "comet": (("PROGRAMFILES", "Perplexity/Comet/Application"), ("LOCALAPPDATA", "Perplexity/Comet/Application")),
    "opera": (("LOCALAPPDATA", "Programs/Opera"), ("PROGRAMFILES", "Opera"), ("PROGRAMFILES(X86)", "Opera")),
    "operagx": (("LOCALAPPDATA", "Programs/Opera GX"), ("PROGRAMFILES", "Opera GX"),
                ("PROGRAMFILES(X86)", "Opera GX")),
}
# O Safari dos Macs atuais mora fora de /Applications, numa parte do sistema.
_APLICATIVOS_MAC = (Path("/Applications"), Path("/System/Cryptexes/App/System/Applications"))


def _junto(texto: str) -> str:
    return re.sub(r"[\W_]+", "", texto.lower())


_NOMES = {apelido: nome for nome, dados in CONHECIDOS.items()
          for apelido in (nome, _junto(dados.falado), _junto(dados.mac), *dados.apelidos)}


def identificar(dito: str) -> str:
    """O id do navegador que a pessoa citou ("Google Chrome", "ms-edge"); "" se não é nenhum da tabela."""
    return _NOMES.get(_junto(dito), "")


def falado(nome: str) -> str:
    """Como chamar o navegador numa frase."""
    return CONHECIDOS[nome].falado if nome in CONHECIDOS else nome.capitalize()


# ---------------------------------------------------------------- o de sempre
class Padrao(NamedTuple):
    nome: str       # "" quando é um navegador fora da tabela
    caminho: str    # "" quando o sistema não diz onde ele está


def padrao() -> Padrao:
    """O navegador que a pessoa escolheu no sistema."""
    if plataforma.WINDOWS:
        return _padrao_windows()
    if plataforma.MAC:
        return _padrao_mac()
    return _padrao_linux()


def _pelo_pedaco(registro: str) -> str:
    """Reconhece "OperaGXStable", "MSEdgeHTM" ou "google-chrome.desktop" pelo nome que vem no meio."""
    junto = _junto(registro)
    return next((nome for nome in ("operagx", *CONHECIDOS) if nome in junto), "")


def _padrao_windows() -> Padrao:
    registro = ""
    for protocolo in ("https", "http"):
        registro = _registro("HKEY_CURRENT_USER", r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations"
                                                  rf"\{protocolo}\UserChoice", "ProgId")
        if registro:
            programa = _programa_da_linha(_registro("HKEY_CLASSES_ROOT", rf"{registro}\shell\open\command"))
            if programa:
                return Padrao(_pelo_pedaco(registro), programa)
    return Padrao(_pelo_pedaco(registro) or "chrome", "")


def _padrao_mac() -> Padrao:
    try:
        from AppKit import NSWorkspace
        from Foundation import NSURL
        pagina = NSURL.URLWithString_("https://example.com")
        caminho = str(NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(pagina).path())
    except Exception:   # sem pyobjc, ou o sistema não soube dizer
        return Padrao("safari", "")
    return Padrao(identificar(Path(caminho).stem), caminho)


def _padrao_linux() -> Padrao:
    try:
        saida = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True,
                               timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        saida = ""
    return Padrao(_pelo_pedaco(saida) or "chrome", "")


# ---------------------------------------------------------------- onde está cada um
def achar(nome: str) -> str:
    """O caminho do programa (no Mac, o do aplicativo), ou "" se ele não está neste computador."""
    dados = CONHECIDOS.get(nome)
    if dados is None:
        return ""
    if plataforma.WINDOWS:
        return _achar_windows(nome, dados.windows) if dados.windows else ""
    if plataforma.MAC:
        pastas = (*_APLICATIVOS_MAC, Path.home() / "Applications")
        return next((str(p / f"{dados.mac}.app") for p in pastas if (p / f"{dados.mac}.app").is_dir()), "")
    return next(filter(None, map(shutil.which, dados.linux)), "")


def _achar_windows(nome: str, programa: str) -> str:
    for caminho in _candidatos_windows(nome, programa):
        # O Opera e o Opera GX são "opera.exe": só a pasta diz qual é qual.
        certo = programa != "opera.exe" or ("opera gx" in caminho.lower()) == (nome == "operagx")
        if certo and PureWindowsPath(caminho).name.lower() == programa and Path(caminho).is_file():
            return caminho
    return ""


def _candidatos_windows(nome: str, programa: str) -> Iterator[str]:
    raizes = ("HKEY_LOCAL_MACHINE", "HKEY_CURRENT_USER")
    yield shutil.which(programa) or ""
    for raiz in raizes:
        yield _programa_da_linha(_registro(raiz, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{programa}"))
    instalados = r"SOFTWARE\Clients\StartMenuInternet"
    for raiz in raizes:
        for chave in _subchaves(raiz, instalados):
            yield _programa_da_linha(_registro(raiz, rf"{instalados}\{chave}\shell\open\command"))
    for variavel, pasta in _PASTAS_WINDOWS.get(nome, ()):
        if os.environ.get(variavel):
            yield str(Path(os.environ[variavel], pasta, programa))
    yield _padrao_windows().caminho


def _registro(raiz: str, chave: str, valor: str = "") -> str:
    """Um texto do registro do Windows; sem `valor`, o padrão da chave. "" se não existe ou não dá para ler."""
    try:
        import winreg
        with winreg.OpenKey(getattr(winreg, raiz), chave) as aberta:
            return str(winreg.QueryValueEx(aberta, valor)[0] or "")
    except (ImportError, OSError):
        return ""


def _subchaves(raiz: str, chave: str) -> list[str]:
    nomes: list[str] = []
    try:
        import winreg
        with winreg.OpenKey(getattr(winreg, raiz), chave) as aberta:
            while True:
                nomes.append(winreg.EnumKey(aberta, len(nomes)))
    except (ImportError, OSError):   # OSError também é o jeito de dizer que a lista acabou
        return nomes


def _programa_da_linha(linha: str) -> str:
    """Só o programa de uma linha de comando do registro, se o arquivo existir."""
    linha = os.path.expandvars(linha).strip()
    achado = re.match(r'"([^"]+)"|(.+?\.exe)(?=\s|$)', linha, re.I)
    caminho = (achado[1] or achado[2]) if achado else linha
    return caminho if caminho and Path(caminho).is_file() else ""


# ---------------------------------------------------------------- abrir na janela da pessoa
class Abertura(NamedTuple):
    navegador: str     # o que atendeu; "" se está fora da tabela
    faltou: bool       # o pedido não existe aqui e o de sempre abriu no lugar


def abrir(pedido: str, endereco: str, anonima: bool = False) -> Abertura:
    """Abre no navegador `pedido`, ou no de sempre se vier vazio ou não estiver instalado. Sem endereço, só a janela."""
    nome = identificar(pedido)
    if nome:
        if anonima:
            _exigir_anonima(nome)
        if _abrir_este(nome, endereco, anonima):
            return Abertura(nome, faltou=False)
    de_sempre = padrao()
    if anonima:
        _exigir_anonima(de_sempre.nome)
        abriu = _abrir_este(de_sempre.nome, endereco, anonima)
    elif endereco:
        abriu = _pelo_sistema(endereco)
    else:
        abriu = _so_a_janela(de_sempre)
    if not abriu:
        raise ErroDoNavegador("Não consegui abrir nenhum navegador neste computador.")
    return Abertura(de_sempre.nome, faltou=bool(pedido))


def _exigir_anonima(nome: str) -> None:
    if nome not in CONHECIDOS:
        raise ErroDoNavegador("Não sei abrir janela anônima no seu navegador, então não abri nada.")
    if not CONHECIDOS[nome].anonima:
        raise ErroDoNavegador(f"No {falado(nome)} não consigo abrir janela anônima, então não abri nada.")


def _abrir_este(nome: str, endereco: str, anonima: bool = False) -> bool:
    dados = CONHECIDOS[nome]
    pagina = [endereco] if endereco else []
    if plataforma.MAC:
        if anonima:
            return _rodar(["open", "-na", dados.mac, "--args", dados.anonima, *pagina])
        return _rodar(["open", "-a", dados.mac, *pagina])
    programa = achar(nome)
    return bool(programa) and _soltar([programa, *([dados.anonima] if anonima else []), *pagina])


def _pelo_sistema(endereco: str) -> bool:
    try:
        if plataforma.MAC:
            if _rodar(["open", endereco]):
                return True
        else:
            plataforma.abrir(endereco)
            return True
    except OSError:
        pass
    try:
        return webbrowser.open(endereco)
    except webbrowser.Error:
        return False


def _so_a_janela(de_sempre: Padrao) -> bool:
    if de_sempre.caminho:
        comando = [de_sempre.caminho]
        if _rodar(["open", "-a", *comando]) if plataforma.MAC else _soltar(comando):
            return True
    return any(_abrir_este(nome, "") for nome in dict.fromkeys((de_sempre.nome, "chrome")) if nome)


def _rodar(comando: list[str]) -> bool:
    try:
        return subprocess.run(comando, capture_output=True, timeout=ABRIR_S).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _soltar(comando: list[str]) -> bool:
    """Roda solto: o navegador continua aberto se o Jarvis fechar, e ninguém espera por ele."""
    calado = subprocess.DEVNULL
    try:
        subprocess.Popen(comando, stdin=calado, stdout=calado, stderr=calado, start_new_session=True,
                         creationflags=plataforma.flags_sem_janela())
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- quem atende na janela controlada
class Programa(NamedTuple):
    nome: str
    canal: str = ""         # como o Playwright chama os navegadores que ele mesmo sabe achar
    executavel: str = ""


def para_controlar(nome: str) -> Programa:
    """O navegador que vai atender quando é preciso mexer na página e a pessoa usa (ou pediu) `nome`."""
    fila = ["chrome", "edge"]
    if nome in CONHECIDOS and nome not in SO_NA_JANELA_DA_PESSOA:
        fila.insert(0, nome)
    for candidato in fila:
        executavel = _executavel(candidato)
        if executavel:
            return Programa(candidato, _CANAIS.get(candidato, ""), executavel)
    return Programa("chromium")   # o que o Playwright baixa, se tiver baixado


def _executavel(nome: str) -> str:
    achado = achar(nome)
    if not (achado and plataforma.MAC):
        return achado
    import plistlib
    dentro = Path(achado, "Contents")
    try:
        with open(dentro / "Info.plist", "rb") as ficha:
            programa = dentro / "MacOS" / plistlib.load(ficha)["CFBundleExecutable"]
    except Exception:   # a ficha pode faltar, estar cortada ou não dizer o programa
        return ""
    return str(programa) if programa.is_file() else ""
