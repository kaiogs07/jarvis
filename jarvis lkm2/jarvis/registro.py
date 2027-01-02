"""Registro do aplicativo: sem console (pythonw, Jarvis.cmd), o que o Jarvis escreve vai para dados/jarvis.log.

Sem isto as mensagens e os erros das ferramentas sumiam. Aberto pelo Iniciar.cmd (com
console), nada muda: tudo continua no terminal. Passando de LIMITE, o arquivo atual vira
jarvis.log.1 e um novo começa; quedas nativas (Qt, ctypes) também ficam registradas.
"""

from __future__ import annotations

import faulthandler
import os
import sys
import threading
import time
from pathlib import Path

from jarvis.configuracao import DADOS, INSTALADO

ARQUIVO = DADOS / "jarvis.log"
LIMITE = 5_000_000


class _Saida:
    """Um arquivo para stdout e stderr, com a hora no começo de cada linha."""

    encoding = "utf-8"
    errors = "replace"

    def __init__(self, caminho: Path):
        self._caminho = caminho
        self._trava = threading.Lock()
        self._inicio_linha = True
        self._f = None
        self._tamanho = 0
        self._abrir()

    def _abrir(self) -> None:
        antigo = self._f
        self._caminho.parent.mkdir(parents=True, exist_ok=True)
        if antigo is not None:
            antigo.flush()
        if self._caminho.exists() and (antigo is not None or self._caminho.stat().st_size > LIMITE):
            if antigo is not None:
                antigo.close()
                antigo = None
            self._caminho.replace(self._caminho.with_suffix(".log.1"))
        self._f = open(self._caminho, "a", encoding="utf-8", errors="replace", buffering=1)
        self._tamanho = self._caminho.stat().st_size
        faulthandler.enable(self._f)
        if antigo is not None:
            antigo.close()

    def write(self, texto) -> int:
        texto = str(texto or "")
        if not texto:
            return 0
        with self._trava:
            try:
                partes = []
                for linha in texto.splitlines(keepends=True):
                    if self._inicio_linha:
                        partes.append(time.strftime("%H:%M:%S "))
                    partes.append(linha)
                    self._inicio_linha = linha.endswith("\n")
                bloco = "".join(partes)
                self._f.write(bloco)
                self._tamanho += len(bloco.encode("utf-8", "replace"))
                if self._tamanho > LIMITE:
                    self._abrir()
            except Exception:
                pass
        return len(texto)

    def flush(self) -> None:
        try:
            self._f.flush()
        except Exception:
            pass

    def isatty(self) -> bool:
        return False

    def fileno(self) -> int:
        return self._f.fileno()

    def reconfigure(self, **_kw) -> None:
        """Quem troca a codificação do console pode chamar; aqui já é UTF-8."""


def _console_em_utf8() -> None:
    """No Windows de outra região, imprimir um acento num console que não o conhece derrubava quem imprimiu."""
    for saida in (sys.stdout, sys.stderr):
        try:
            saida.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass


def _pelo_menu_do_linux() -> bool:
    """Aberto pelo menu ou com a sessão, o stdout existe, mas ninguém o lê."""
    return INSTALADO and sys.platform.startswith("linux") and not (sys.stdout and sys.stdout.isatty())


def ligar() -> bool:
    """Liga o registro só quando não há console. Devolve True se passou a gravar no arquivo."""
    # No Mac o Jarvis.app sobe com JARVIS_SEM_CONSOLE=1: o stdout existe, mas não vai a lugar nenhum.
    sem_console = (Path(sys.executable).name.lower() == "pythonw.exe"
                   or os.environ.get("JARVIS_SEM_CONSOLE") == "1" or _pelo_menu_do_linux())
    if not sem_console and sys.stdout is not None and sys.stderr is not None:
        _console_em_utf8()
        return False
    try:
        saida = _Saida(ARQUIVO)
    except OSError:
        return False
    sys.stdout = sys.stderr = saida
    print(f"===== Jarvis aberto em {time.strftime('%Y-%m-%d %H:%M:%S')} =====")
    return True
