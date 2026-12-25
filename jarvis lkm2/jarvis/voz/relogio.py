"""As horas que a voz usa para contar prazos, num lugar só. Os testes trocam estas funções e não esperam de verdade."""

from __future__ import annotations

import time


def agora() -> float:
    """Para medir quanto tempo passou. É o mesmo relógio do laço do asyncio."""
    return time.monotonic()


def hora() -> float:
    """A hora do computador, que é a que a tela usa para casar a boca com o som."""
    return time.time()
