"""Jarvis — o aplicativo. Voz, mente e ferramentas numa estrutura só.

O que é grátis mora nesta pasta. A parte paga mora em pago/jarvis, e o que ainda não foi lançado, em
laboratorio/jarvis, com os mesmos nomes de pacote. Com uma chave de ativação válida (jarvis/licenca.py) as duas
entram no caminho, e `from jarvis import sexta` encontra o módulo lá. Sem a chave, ou sem a pasta, ele não existe:
quem está aqui e precisa de algo de lá pergunta antes, com `parte("sexta")`.
"""

from importlib import import_module
from pathlib import Path

__version__ = "0.1.0"
NOME = "Jarvis"           # o nome do produto; o que a pessoa dá a ele fica nas preferências

_PASTAS = [Path(__file__).resolve().parents[1] / onde / "jarvis" for onde in ("pago", "laboratorio")]


def tem_pago() -> bool:
    """A parte paga veio neste instalador, com ou sem chave."""
    return _PASTAS[0].is_dir()


def completo() -> bool:
    """A parte paga está aberta agora."""
    return str(_PASTAS[0]) in __path__


def abrir_pago() -> None:
    """Põe a parte paga no caminho. Só vale para o que ainda não foi importado: é a primeira coisa que acontece."""
    __path__.extend(str(pasta) for pasta in _PASTAS if pasta.is_dir() and str(pasta) not in __path__)


def parte(nome: str):
    """O módulo da parte paga (`parte("mente.contas")`) ou None sem ela. Se ele existe e não carrega, o erro aparece."""
    inteiro = f"jarvis.{nome}"
    try:
        return import_module(inteiro)
    except ModuleNotFoundError as falta:
        if f"{inteiro}.".startswith(f"{falta.name}."):
            return None
        raise


def _ligar() -> None:
    if tem_pago():
        from jarvis import licenca
        if licenca.vale():
            abrir_pago()


_ligar()
