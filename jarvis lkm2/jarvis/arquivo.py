"""JSON em disco sem meia gravação.

Painel, voz e HUD gravam os mesmos arquivos. Com write_text direto, quem lia no
meio da gravação via um arquivo cortado, caía no padrão e salvava o padrão por
cima: era assim que conta ligada e plugin escolhido sumiam.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path


class Ilegivel(Exception):
    """O arquivo existe, mas não abriu. Quem chamou não deve gravar por cima."""


def ler_json(caminho: Path, tentativas: int = 4):
    """None se o arquivo não existe. Ilegivel se existe e não abre."""
    caminho = Path(caminho)
    erro: Exception | None = None
    for i in range(tentativas):
        if not caminho.is_file():
            return None
        try:
            texto = caminho.read_text(encoding="utf-8")
            if texto.strip():
                return json.loads(texto)
            erro = ValueError("vazio")
        except Exception as exc:
            erro = exc
        time.sleep(0.05 * (i + 1))
    raise Ilegivel(f"{caminho.name}: {erro}")


def gravar_json(caminho: Path, dados, indent: int = 2) -> None:
    """Grava ao lado e troca de uma vez. O leitor vê o antigo ou o novo, inteiro."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{caminho.stem}-", suffix=".tmp", dir=caminho.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        for i in range(6):
            try:
                os.replace(tmp, caminho)
                return
            except PermissionError:
                # Antivírus ou outro leitor segurando o arquivo por um instante.
                time.sleep(0.05 * (i + 1))
        os.replace(tmp, caminho)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
