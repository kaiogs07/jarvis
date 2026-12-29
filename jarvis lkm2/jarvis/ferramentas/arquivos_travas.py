"""Onde ficam as pastas da pessoa e no que o Jarvis não mexe.

Entende o caminho como ele foi dito ("mesa/notas/a.md") e responde se dá para ler ou gravar ali.
As travas olham para onde o caminho vai dar de verdade: atalho simbólico, "..", maiúsculas e
outro nome do mesmo disco não passam por cima delas.
"""

from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Iterable, Iterator
from pathlib import Path

from jarvis import configuracao, plataforma


class Recusa(Exception):
    """O pedido não vai ser atendido. O texto é a frase que o usuário ouve."""


# ---------------------------------------------------------------- onde ficam as coisas

# Como se fala, nome no disco, nome no XDG do Linux e apelidos aceitos (sem acento).
_PASTAS = (
    ("Downloads", "Downloads", "DOWNLOAD", ("downloads",)),
    ("Documentos", "Documents", "DOCUMENTS", ("documents", "documentos")),
    ("Imagens", "Pictures", "PICTURES", ("pictures", "imagens")),
    ("Músicas", "Music", "MUSIC", ("music", "musicas")),
    ("Vídeos", "Videos", "VIDEOS", ("videos",)),
)


def _pastas_da_pessoa() -> dict[str, tuple[Path, tuple[str, ...]]]:
    """As pastas que toda conta tem: nome falado -> (caminho, apelidos)."""
    casa = Path.home()
    pastas = {"pessoal": (casa, ("home", "pasta pessoal")),
              "Mesa": (plataforma.pasta_mesa(), ("desktop", "mesa", "area de trabalho"))}
    for falado, no_disco, no_xdg, apelidos in _PASTAS:
        if plataforma.MAC and falado == "Vídeos":
            no_disco = "Movies"
        achada = _pasta_do_linux(no_xdg) if plataforma.LINUX else None
        pastas[falado] = (achada or casa / no_disco, apelidos)
    return pastas


def _pasta_do_linux(nome: str) -> Path | None:
    """A pasta que a pessoa escolheu, pela variável ou pelo arquivo em que o ambiente gráfico a anota."""
    casa = Path.home()
    anotada = None
    try:
        lista = Path(os.environ.get("XDG_CONFIG_HOME") or casa / ".config") / "user-dirs.dirs"
        anotada = re.search(rf'^\s*XDG_{nome}_DIR="(.+)"', lista.read_text(encoding="utf-8"), re.MULTILINE)
    except (OSError, ValueError):
        pass
    for opcao in (os.environ.get(f"XDG_{nome}_DIR", ""), anotada[1] if anotada else ""):
        if opcao and Path(opcao.replace("$HOME", str(casa))).is_dir():
            return Path(opcao.replace("$HOME", str(casa)))
    return None


def resolver(caminho: str) -> Path:
    """O caminho completo do que foi dito: atalho, `~`, aspas em volta, barra de qualquer lado.

    Vazio é a mesa, e relativo vale a partir da pasta pessoal. Não consulta trava nem exige que exista.
    """
    dito = str(caminho or "").strip().strip("\"'").strip()
    if Path(dito).is_absolute():
        return Path(dito)
    inicio, _, resto = so_barras(dito).partition("/")
    resto = resto.strip("/")
    if inicio == "~":
        return Path.home() / resto
    apelido = " ".join(sem_acento(inicio).split()) or "mesa"
    for pasta, apelidos in _pastas_da_pessoa().values():
        if apelido in apelidos:
            return pasta / resto
    return Path.home() / so_barras(dito)


def sem_acento(palavras: str) -> str:
    solto = unicodedata.normalize("NFD", palavras.casefold())
    return "".join(letra for letra in solto if not unicodedata.combining(letra))


def so_barras(caminho: str) -> str:
    return caminho.replace("\\", "/")


def onde(pasta: Path) -> str:
    """A pasta como se fala: "pasta Documentos", "pasta pessoal"."""
    for falado, (caminho, _) in _pastas_da_pessoa().items():
        if partes(caminho) == partes(pasta) or partes(real(caminho)) == partes(pasta):
            return f"pasta {falado}"
    return f"pasta {pasta.name or pasta}"


# ---------------------------------------------------------------- comparar caminhos

def real(alvo: Path) -> Path:
    """Onde o caminho vai dar, com atalhos simbólicos e ".." resolvidos."""
    try:
        return alvo.resolve()
    except (OSError, RuntimeError, ValueError):
        raise Recusa("Não consegui entender esse caminho.") from None


def proprio(alvo: Path) -> Path:
    """O lugar do próprio item: resolve a pasta onde ele está, mas não segue o item se ele é um atalho."""
    return real(alvo) if alvo.name in ("", "..") else real(alvo.parent) / alvo.name


def partes(caminho: Path) -> tuple[str, ...]:
    """O caminho como o disco compara: sem ligar para maiúsculas, para a forma do acento nem para ponto no fim."""
    return tuple(unicodedata.normalize("NFC", unicodedata.normalize("NFC", parte).casefold()).rstrip(". ") or parte
                 for parte in caminho.parts)


def identidade(caminho: Path) -> tuple[int, int] | None:
    try:
        ficha = os.lstat(caminho)
    except (OSError, ValueError):
        return None
    return (ficha.st_dev, ficha.st_ino) if ficha.st_ino else None


def dentro(alvo: Path, pasta: Path) -> bool:
    """Se `alvo` é a pasta ou está abaixo dela. Os dois já vêm resolvidos.

    Compara os nomes e também a identidade no disco: o mesmo lugar pode ter outro caminho, como
    /System/Volumes/Data/Users no Mac.
    """
    nomes = partes(pasta)
    if partes(alvo)[:len(nomes)] == nomes:
        return True
    marca = identidade(pasta)
    return marca is not None and any(identidade(acima) == marca for acima in (alvo, *alvo.parents))


def _formas(lugares: Iterable[Path]) -> Iterator[Path]:
    """Cada lugar pelo nome dele e, se for um atalho, também pelo lugar para onde aponta."""
    for lugar in lugares:
        yield from {proprio(lugar), real(lugar)}


def _em(alvo: Path, lugares: Iterable[Path]) -> bool:
    return any(dentro(alvo, forma) for forma in _formas(lugares))


def contem(pasta: Path, lugares: Iterable[Path]) -> bool:
    return any(dentro(forma, pasta) for forma in _formas(lugares))


# ---------------------------------------------------------------- travas

FORA_DA_AREA = "Só mexo em arquivos da sua pasta pessoal."
GUARDA_SENHAS = "Esse lugar guarda senhas, então não mexo nele."
E_DO_JARVIS = "Essa pasta é do próprio Jarvis; ali eu só leio."
RODA_SOZINHO = "O que fica nesse lugar o computador executa sozinho, então não mexo nele."

_NOME_DE_SEGREDO = re.compile(
    r"\.env(\..*|rc)?|.+\.env|id_(rsa|dsa|ecdsa|ed25519)(?!.*\.pub$).*|.+\.(pem|p12|pfx|kdbx|ppk)"
    r"|api_keys\.json|\.netrc|\.git-credentials", re.IGNORECASE)

# Relativos à pasta pessoal.
_COM_SEGREDO = (
    ".ssh", ".gnupg", ".aws", ".config/gcloud", ".password-store",
    # Mac: Chaves e navegadores
    "Library/Keychains", "Library/Safari", "Library/Cookies", "Library/Containers/com.apple.Safari",
    *(f"Library/Application Support/{perfil}" for perfil in (
        "gcloud", "Google/Chrome", "Chromium", "BraveSoftware", "Microsoft Edge", "Firefox", "Arc", "Vivaldi", "Comet",
        "com.operasoftware.Opera")),
    # Windows: credenciais e navegadores
    *(f"AppData/{ramo}/Microsoft/{cofre}" for ramo in ("Roaming", "Local")
      for cofre in ("Credentials", "Protect", "Vault")),
    *(f"AppData/Local/{perfil}" for perfil in (
        "Google/Chrome", "Chromium", "BraveSoftware", "Microsoft/Edge", "Vivaldi", "Perplexity/Comet")),
    "AppData/Roaming/gcloud", "AppData/Roaming/Mozilla", "AppData/Roaming/Opera Software",
    # Linux: chaveiro e navegadores
    ".local/share/keyrings", ".mozilla",
    *(f".config/{perfil}" for perfil in (
        "google-chrome", "chromium", "BraveSoftware", "microsoft-edge", "vivaldi", "opera")),
)
_QUE_EXECUTAM = (
    "Library/LaunchAgents", ".config/autostart", ".config/systemd", ".config/fish",
    "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup",
)
_INICIO_DO_TERMINAL = re.compile(
    r"\.(zshrc|zshenv|zprofile|zlogin|zlogout|bashrc|bash_profile|bash_login|bash_logout|bash_aliases|profile"
    r"|kshrc|cshrc|tcshrc|login)|(microsoft\.powershell_)?profile\.ps1", re.IGNORECASE)


def _na_pasta_pessoal(relativos: Iterable[str]) -> list[Path]:
    casa = Path.home()
    return [casa / relativo for relativo in relativos]


def lugares_com_segredo() -> list[Path]:
    return [configuracao.DADOS, configuracao.CHAVES_LEGADAS, *_na_pasta_pessoal(_COM_SEGREDO)]


def _abertas_em_dados() -> list[Path]:
    """O que está em dados/ e é da pessoa, não do programa."""
    return [configuracao.DADOS / "uploads", configuracao.DADOS / "reunioes"]


def _oficinas() -> list[Path]:
    """Onde se pode gravar dentro da pasta do Jarvis."""
    return [configuracao.DADOS / "uploads", configuracao.TRABALHOS, configuracao.RAIZ / "trabalhos"]


def _pastas_do_jarvis() -> list[Path]:
    pastas = [configuracao.NOSSO, configuracao.PROGRAMA, configuracao.BIBLIOTECA]
    # Se o Jarvis foi posto solto na mesa, a pasta de fora é a mesa, e ela é da pessoa.
    if not contem(real(configuracao.RAIZ), (caminho for caminho, _ in _pastas_da_pessoa().values())):
        pastas.append(configuracao.RAIZ)
    return pastas


def _nome_de_segredo(nome: str) -> bool:
    # O Windows abre o mesmo arquivo com ponto ou espaço no fim do nome, ou com ":" e um fluxo depois.
    limpo = nome.split(":")[0].rstrip(". ")
    return bool(_NOME_DE_SEGREDO.fullmatch(nome) or _NOME_DE_SEGREDO.fullmatch(limpo))


def sensivel(alvo: Path) -> bool:
    """Se é lugar que guarda senha ou chave: ninguém lê nem altera. Na dúvida, é."""
    try:
        alvo = Path(alvo).expanduser()
        aqui, la = proprio(alvo), real(alvo)
        if (_nome_de_segredo(aqui.name) or _nome_de_segredo(la.name)) and not la.is_dir():
            return True
        return any(_em(caminho, lugares_com_segredo()) and not _em(caminho, _abertas_em_dados())
                   for caminho in {aqui, la})
    except (Recusa, OSError, RuntimeError, ValueError, TypeError):
        return True


def pode_gravar(alvo: Path) -> bool:
    """Se dá para criar, alterar ou tirar algo ali sem tocar em senha, no próprio Jarvis nem no que roda sozinho.

    Não confere se está na pasta pessoal: isso cada ferramenta decide.
    """
    return not por_que_nao(alvo)


def por_que_nao(alvo: Path) -> str:
    """O motivo para não gravar ali, ou "" quando pode."""
    if sensivel(alvo):
        return GUARDA_SENHAS
    alvo = Path(alvo).expanduser()
    for caminho in {proprio(alvo), real(alvo)}:
        if _em(caminho, _pastas_do_jarvis()) and not _em(caminho, _oficinas()):
            return E_DO_JARVIS
        if _INICIO_DO_TERMINAL.fullmatch(caminho.name) or _no_git(caminho) \
                or _em(caminho, _na_pasta_pessoal(_QUE_EXECUTAM)):
            return RODA_SOZINHO
    return ""


def _no_git(caminho: Path) -> bool:
    """O miolo de um repositório: os ganchos, e a configuração que diz onde eles ficam."""
    nomes = partes(caminho)
    return ".git" in nomes or any(nome.endswith(".git") and "hooks" in nomes[i:] for i, nome in enumerate(nomes))


def guarda_lugar_reservado(pasta: Path) -> bool:
    """Se algum lugar com senha ou que executa sozinho fica dentro da pasta, exista ele ou não."""
    return contem(real(pasta), (*lugares_com_segredo(), *_na_pasta_pessoal(_QUE_EXECUTAM)))


def nuvens() -> list[Path]:
    """No Mac, o iCloud Drive e os outros discos de nuvem ficam dentro de Library, mas são arquivos da pessoa."""
    return _na_pasta_pessoal(("Library/Mobile Documents/com~apple~CloudDocs", "Library/CloudStorage"))


def protegida(alvo: Path) -> bool:
    """Pasta de que a conta ou o Jarvis dependem, ou que tem uma delas dentro: não sai do lugar nem muda de nome."""
    fixas = [caminho for caminho, _ in _pastas_da_pessoa().values()]
    fixas += _na_pasta_pessoal(("Library", "AppData")) + nuvens() + _oficinas()
    return contem(proprio(alvo), (*fixas, configuracao.RAIZ, configuracao.NOSSO, configuracao.PROGRAMA))


def na_area(alvo: Path) -> bool:
    """Se o caminho, já resolvido, está na pasta pessoal."""
    return dentro(alvo, real(Path.home()))
