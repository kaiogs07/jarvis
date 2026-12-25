"""Cache por chave com uma única coleta simultânea, sem bloquear o Qt."""
from __future__ import annotations
import copy
import threading
import time

_lock = threading.RLock()
_dados = {}
_andamento = {}

def obter(chave, coleta, ttl=60, forcar=False):
    with _lock:
        atual = _dados.get(chave)
        if atual and not forcar and time.monotonic() - atual[0] < ttl:
            return copy.deepcopy(atual[1])
        evento = _andamento.get(chave)
        lider = evento is None
        if lider:
            evento = _andamento[chave] = threading.Event()
    if not lider:
        if not evento.wait(35):
            raise TimeoutError("Coleta ainda em andamento")
        with _lock:
            atual = _dados.get(chave)
            if atual:
                return copy.deepcopy(atual[1])
        raise RuntimeError("Coleta indisponível")
    try:
        valor = coleta()
        with _lock:
            _dados[chave] = (time.monotonic(), copy.deepcopy(valor))
        return valor
    finally:
        with _lock:
            _andamento.pop(chave, None)
            evento.set()

def invalidar(prefixo=""):
    with _lock:
        for chave in list(_dados):
            if str(chave).startswith(prefixo):
                _dados.pop(chave, None)
