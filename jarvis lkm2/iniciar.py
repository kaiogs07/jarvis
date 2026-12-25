"""Abre o aplicativo Jarvis."""

from __future__ import annotations

import sys
from pathlib import Path

NOSSO = Path(__file__).resolve().parent
if str(NOSSO) not in sys.path:
    sys.path.insert(0, str(NOSSO))

from jarvis.aplicacao import rodar

if __name__ == "__main__":
    rodar()
