"""O app inteiro se encaixa: todo módulo importa, nada depende mais da biblioteca antiga e as listas batem."""
from __future__ import annotations

import ast
import importlib
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import jarvis  # noqa: E402

# Rodam em outro Python (o do Hermes, o dos vídeos, o da memória) ou só num sistema.
OUTRO_PYTHON = {"ponte_hermes", "ponte_contas", "ponte_rapida", "ponte_nous", "videos_worker", "videos_visual_worker",
                "vetores_worker", "runtime"}
PACOTES_ANTIGOS = {"actions", "core", "memory", "dashboard", "plugins", "agent", "config"}


def _arquivos():
    """Os módulos da pasta grátis e, quando a parte paga está aberta, os das outras."""
    return sorted(p for pasta in jarvis.__path__ for p in Path(pasta).rglob("*.py") if "__pycache__" not in p.parts)


def _modulo(arquivo: Path) -> str:
    pasta = next(p for p in map(Path, jarvis.__path__) if arquivo.is_relative_to(p))
    partes = arquivo.relative_to(pasta.parent).with_suffix("").parts
    return ".".join(partes[:-1] if partes[-1] == "__init__" else partes)


class Encaixe(unittest.TestCase):
    def test_todo_modulo_importa(self):
        falhas = []
        for arquivo in _arquivos():
            if arquivo.stem in OUTRO_PYTHON or arquivo.name == "__main__.py":
                continue
            if sys.platform != "darwin" and arquivo.stem.endswith("_mac"):
                continue
            try:
                importlib.import_module(_modulo(arquivo))
            except Exception as exc:
                falhas.append(f"{_modulo(arquivo)}: {type(exc).__name__}: {exc}")
        self.assertEqual(falhas, [])

    def test_ninguem_importa_a_biblioteca_antiga(self):
        achados = []
        for arquivo in [*_arquivos(), *RAIZ.glob("*.py")]:
            for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
                nomes = ([a.name for a in no.names] if isinstance(no, ast.Import)
                         else [no.module or ""] if isinstance(no, ast.ImportFrom) and not no.level else [])
                achados += [f"{arquivo.name}:{no.lineno} {nome}" for nome in nomes if nome.split(".")[0] in PACOTES_ANTIGOS]
        self.assertEqual(achados, [])

    def test_nenhuma_marca_antiga(self):
        marca = re.compile(r"mark[\s_-]*(lv|xl|50|55)\b|fatih", re.I)
        achados = []
        for arquivo in RAIZ.rglob("*"):
            if arquivo.suffix not in {".py", ".md", ".html", ".js", ".sh", ".cmd", ".ps1", ".toml", ".txt"}:
                continue
            if {".venv", "node_modules", "dados", "web", "__pycache__"} & set(arquivo.relative_to(RAIZ).parts):
                continue
            if arquivo.name.endswith(".min.js") or arquivo == Path(__file__).resolve():
                continue
            if marca.search(arquivo.read_text(encoding="utf-8", errors="replace")):
                achados.append(str(arquivo.relative_to(RAIZ)))
        self.assertEqual(achados, [])

    def test_o_registro_aceita_todas_as_ferramentas(self):
        """As do catálogo e as da voz, juntas, sem recusa nem nome repetido."""
        from jarvis.ferramentas import catalogo
        from jarvis.nucleo.ferramental import Registro
        from jarvis.plataforma import MAC
        from jarvis.voz.embutidas import EMBUTIDAS
        recusas: list[str] = []
        registro = Registro(log=lambda linha: recusas.append(linha) if "recusada" in linha else None)
        for ferramenta in EMBUTIDAS:
            registro.adicionar(ferramenta)
        catalogo.registrar(registro)
        self.assertEqual(recusas, [])
        # As da voz e as do catálogo. O laboratório soma a casa e, no Mac, o Versailles.
        do_laboratorio = (1 + MAC) if jarvis.parte("casa") else 0
        self.assertEqual(len(registro._ativas), 49 + do_laboratorio if jarvis.completo() else 29)


if __name__ == "__main__":
    unittest.main()
