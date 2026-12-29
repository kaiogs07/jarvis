"""Configuração única do aplicativo.

Os caminhos que todos usam. As chaves e preferências da voz ficam em dados/chaves.json
(quem abre é jarvis/nucleo/preferencias.py) e a mente lê o TOML desta pasta.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

NOSSO = Path(__file__).resolve().parents[1]


def _programa() -> Path:
    try:
        return Path((NOSSO / "programa").read_text(encoding="utf-8").strip())
    except OSError:
        return NOSSO


# Onde está o que o instalador pôs (o Python, a biblioteca, o iniciar.py). É a mesma pasta do código, a não ser depois
# do botão Atualizar: aí o código novo mora na conta da pessoa, e o iniciar.py anota ao lado dele de onde o abriu.
PROGRAMA = _programa()
RAIZ = PROGRAMA.parent
BIBLIOTECA = RAIZ / "biblioteca"
CONFIG_MENTE = NOSSO / "config.toml"
# O instalador deixa este arquivo ao lado do código. Com ele, a pasta do programa é só leitura (uma versão nova a
# troca inteira) e o que é da pessoa mora na conta dela.
INSTALADO = (NOSSO / "instalado").is_file()


def _da_pessoa() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Jarvis"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Jarvis"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "jarvis"


DADOS = _da_pessoa() if INSTALADO else NOSSO / "dados"
# O que ele faz para a pessoa (documentos, sites, programas): num lugar que ela ache.
TRABALHOS = Path.home() / "Jarvis" if INSTALADO else NOSSO / "trabalhos"
CHAVES = DADOS / "chaves.json"
# De antes da reescrita: só para trazer, uma vez, o que a pessoa já tinha. Nunca gravar nem apagar.
CHAVES_LEGADAS = BIBLIOTECA / "principal" / "config" / "api_keys.json"
MEMORIA_LEGADA = BIBLIOTECA / "principal" / "memory" / "long_term.json"
# Extensões que o usuário escreve.
EXTENSOES = (DADOS if INSTALADO else NOSSO) / "extensoes"
OPENJARVIS_SRC = BIBLIOTECA / "OpenJarvis" / "src"
MOTOR = BIBLIOTECA / "hermes-agent"
CASA = DADOS / "lkm2"
# O motor foi absorvido. Estes nomes antigos só apontam para a casa do LKM2.
HERMES = MOTOR
HERMES_HOME = CASA
ICONE = NOSSO / "jarvis" / "recursos" / "jarvis.ico"
ICONE_PNG = ICONE.with_suffix(".png")


def preparar_ambiente() -> None:
    os.environ["OPENJARVIS_CONFIG"] = str(CONFIG_MENTE)
    src = str(OPENJARVIS_SRC)
    partes = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    if src not in partes:
        os.environ["PYTHONPATH"] = os.pathsep.join([src, *partes]) if partes else src
    chave = _chave_gemini()
    if chave and not os.environ.get("GEMINI_API_KEY"):
        os.environ["GEMINI_API_KEY"] = chave
    try:
        from jarvis.ajustes import carregar
        chaves = carregar().get("chaves") or {}
        if chaves.get("openrouter"):
            os.environ["OPENROUTER_API_KEY"] = str(chaves["openrouter"])
        if chaves.get("openai"):
            os.environ["OPENAI_API_KEY"] = str(chaves["openai"])
        if chaves.get("anthropic"):
            os.environ["ANTHROPIC_API_KEY"] = str(chaves["anthropic"])
    except Exception:
        pass


def _chave_gemini() -> str:
    from jarvis.nucleo import preferencias
    return preferencias.chave_gemini()
