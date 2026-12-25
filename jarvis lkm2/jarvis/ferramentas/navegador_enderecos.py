"""Do que a pessoa disse ao endereço que pode ser aberto.

O texto vem do modelo, que pode ter lido uma página maliciosa. Por isso só sai daqui http ou https:
um endereço qualquer entregue ao Windows pode executar um programa, e um texto começado por hífen
vira opção na linha de comando do navegador.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import unicodedata
from urllib.parse import quote, urlsplit


class ErroDoNavegador(Exception):
    """O que impediu o pedido, já na frase que a pessoa vai ouvir."""


BUSCADORES = {
    "google": ("Google", "https://www.google.com/search?q="),
    "bing": ("Bing", "https://www.bing.com/search?q="),
    "duckduckgo": ("DuckDuckGo", "https://duckduckgo.com/?q="),
    "yandex": ("Yandex", "https://yandex.com/search/?text="),
}
PORTAS_DO_JARVIS = (8765, 8000, 8001)   # o painel e as duas do servidor do celular

_NAO_E_PAGINA = "Só abro páginas da internet, e isso não é o endereço de uma."
_PROTOCOLO = re.compile(r"[a-z][a-z0-9+.-]*:", re.I)
# "localhost:8123" parece protocolo; só números até a barra ou o fim querem dizer porta.
_NOME_E_PORTA = re.compile(r"[^\s/?#:@\\]+:\d+(?=[/?#]|$)")
_MAQUINA = re.compile(r"(\[[0-9a-f:.]+\]|[\w-]+(?:\.[\w-]+)*)\.?(:\d+)?", re.I)


def pesquisa(termo: str, motor: str = "") -> tuple[str, str]:
    """O nome do buscador e o endereço da pesquisa. Buscador desconhecido vira Google."""
    nome, comeco = BUSCADORES.get(motor.strip().lower(), BUSCADORES["google"])
    return nome, comeco + quote(termo, safe="")


def completar(dito: str) -> str:
    """O endereço que a pessoa quis dizer; "" quando ela não disse nenhum. O que não é página é recusado."""
    texto = dito.strip()
    if texto.lower() in ("", "about:blank"):
        return ""
    if any(unicodedata.category(letra) == "Cc" for letra in texto):
        raise ErroDoNavegador(_NAO_E_PAGINA)
    if not re.match(r"https?://", texto, re.I):
        outro_protocolo = _PROTOCOLO.match(texto) and not _NOME_E_PORTA.match(texto)
        if outro_protocolo or texto[0] in "-/\\~.":
            raise ErroDoNavegador(_NAO_E_PAGINA)
        if re.search(r"\s", texto):
            return pesquisa(texto)[1]
        texto = _com_protocolo(texto)
    return _conferido(texto)


def _com_protocolo(texto: str) -> str:
    maquina = re.split(r"[/?#]", texto, maxsplit=1)[0]
    achada = _MAQUINA.fullmatch(maquina)
    if not achada:
        raise ErroDoNavegador(_NAO_E_PAGINA)
    nome, porta = achada[1].lower(), achada[2]
    if _como_ip(nome.strip("[]")) or nome == "localhost" or nome.endswith((".localhost", ".local")):
        return f"http://{texto}"
    if "." in nome:
        return f"https://{texto}"
    if porta:
        return f"http://{texto}"   # uma máquina da casa chamada pelo nome
    return f"https://{nome}.com{texto[len(maquina):]}"


def _conferido(endereco: str) -> str:
    try:
        partes = urlsplit(endereco)
        partes.port   # porta impossível só aparece quando alguém pergunta por ela
    except ValueError:
        raise ErroDoNavegador(_NAO_E_PAGINA) from None
    if partes.scheme not in ("http", "https") or not partes.hostname or re.search(r'[\s"<>\\]', partes.netloc):
        raise ErroDoNavegador(_NAO_E_PAGINA)
    # Uma aspa solta fecharia o argumento quando o Windows monta a linha de comando do navegador.
    return re.sub(r'[\s"<>`]', lambda sinal: quote(sinal[0]), endereco)


def site(endereco: str) -> str:
    """O nome curto do site, do jeito que se fala."""
    return (urlsplit(endereco).hostname or endereco).removeprefix("www.")


# ---------------------------------------------------------------- o próprio Jarvis
def e_do_jarvis(endereco: str) -> bool:
    """O endereço é do painel ou do servidor do celular desta máquina, por qualquer nome que ela tenha?

    O painel aceita pedidos vindos da própria página: comandado pela automação, um texto malicioso
    lido em outro site chegaria até os ajustes. Pode consultar o DNS, então pode demorar.
    """
    try:
        partes = urlsplit(endereco)
        if partes.port not in PORTAS_DO_JARVIS:
            return False
    except ValueError:
        return False
    nome = (partes.hostname or "").rstrip(".")
    if nome == "localhost" or nome.endswith(".localhost"):
        return True
    return any(_desta_maquina(ip) for ip in _ips(nome))


def _como_ip(nome: str):
    try:
        return ipaddress.ip_address(nome.partition("%")[0])
    except ValueError:
        return None


def _ips(nome: str) -> list:
    direto = _como_ip(nome)
    if direto:
        return [direto]
    try:
        achados = {resposta[4][0] for resposta in socket.getaddrinfo(nome, None)}
    except (OSError, UnicodeError):
        return []
    return [ip for ip in map(_como_ip, achados) if ip]


def _desta_maquina(ip) -> bool:
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.is_loopback or ip.is_unspecified:
        return True
    # O sistema só deixa ocupar uma porta num endereço que seja dele. Nada sai para a rede.
    with socket.socket(socket.AF_INET6 if ip.version == 6 else socket.AF_INET, socket.SOCK_DGRAM) as teste:
        try:
            teste.bind((str(ip), 0))
            return True
        except OSError:
            return False
