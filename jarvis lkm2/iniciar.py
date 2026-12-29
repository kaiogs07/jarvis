"""Abre o aplicativo Jarvis.

O botão Atualizar não mexe no programa instalado: ele guarda o código novo na conta da pessoa, e é aqui que se escolhe
qual dos dois abrir. Uma versão baixada que não abre é deixada de lado, e o Jarvis volta à que veio no instalador.
"""

from __future__ import annotations

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

NOSSO = Path(__file__).resolve().parent
TENTATIVAS = 3


def _ficha(pasta: Path) -> tuple[tuple[int, ...], str]:
    """A versão e a base (o Python e os pacotes que ela espera encontrar) escritas no arquivo `instalado`."""
    linhas = (pasta / "instalado").read_text(encoding="utf-8").splitlines()
    return tuple(int(parte) for parte in linhas[0].split(".")), linhas[1] if len(linhas) > 1 else ""


def escolher() -> tuple[Path, Path | None]:
    """A pasta do código e, se for a baixada, o arquivo que conta as vezes em que ela tentou abrir."""
    if not (NOSSO / "instalado").is_file():
        return NOSSO, None
    try:
        versoes = Path(runpy.run_path(str(NOSSO / "jarvis" / "configuracao.py"))["DADOS"]) / "versoes"
        atual = versoes / "atual.json"
        dito = json.loads(atual.read_text(encoding="utf-8"))
        pasta, vezes = versoes / Path(dito["versao"]).name, int(dito.get("tentativas") or 0)
        (nova, base), (minha, minha_base) = _ficha(pasta), _ficha(NOSSO)
        if vezes >= TENTATIVAS or nova <= minha or not base or base != minha_base:
            return NOSSO, None
        programa = pasta / "programa"      # a pessoa pode ter mudado o Jarvis de lugar
        if not programa.is_file() or programa.read_text(encoding="utf-8") != str(NOSSO):
            programa.write_text(str(NOSSO), encoding="utf-8")
        contar(atual, vezes + 1)
        return pasta, atual
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return NOSSO, None


def contar(atual: Path, vezes: int) -> None:
    dito = json.loads(atual.read_text(encoding="utf-8"))
    novo = atual.with_suffix(".novo")
    novo.write_text(json.dumps({**dito, "tentativas": vezes}), encoding="utf-8")
    os.replace(novo, atual)


def principal() -> None:
    pasta, atual = escolher()
    sys.path[:] = [str(pasta), *(p for p in sys.path if p not in (str(pasta), str(NOSSO)))]
    try:
        from jarvis.aplicacao import rodar
        rodar()
    except Exception:
        # Depois de abrir bem, o Jarvis zera a conta: aí um erro é um erro, e não motivo para voltar.
        if atual is None or not json.loads(atual.read_text(encoding="utf-8")).get("tentativas"):
            raise
        import traceback
        traceback.print_exc()
        contar(atual, TENTATIVAS)
        de_novo = [sys.executable, str(Path(__file__).resolve())]
        if os.name == "posix":
            os.execv(sys.executable, de_novo)
        raise SystemExit(subprocess.call(de_novo))


if __name__ == "__main__":
    principal()
