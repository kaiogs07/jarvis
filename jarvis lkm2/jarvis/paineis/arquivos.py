"""Os arquivos compilados das telas (interface-web). Cada versão tem os seus; o que é igual nas duas fica só na grátis."""

from __future__ import annotations

from pathlib import Path

from jarvis import paineis


def achar(caminho: str) -> Path | None:
    """O arquivo da tela pedida, na versão que está aberta. Nada fora das pastas web."""
    for pasta in reversed(list(paineis.__path__)):  # a completa antes da grátis
        raiz = (Path(pasta) / "web").resolve()
        alvo = (raiz / caminho).resolve()
        if alvo.is_relative_to(raiz) and alvo.is_file():
            return alvo
    return None


def prontos() -> bool:
    return achar("hud.html") is not None
