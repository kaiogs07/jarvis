"""Confere uma assinatura Ed25519 (RFC 8032) só com o Python.

A chave de ativação é conferida toda vez que o pacote abre, inclusive nos outros ambientes que o importam (o da
mente não tem a biblioteca cryptography). Aqui só se confere: quem assina é vender/gerar_chave.py, fora do aplicativo.
"""

from __future__ import annotations

import hashlib

_P = 2 ** 255 - 19                                                # o corpo em que a curva vive
_ORDEM = 2 ** 252 + 27742317777372353535851937790883648493       # quantos pontos o ponto base gera
_D = -121665 * pow(121666, -1, _P) % _P
_RAIZ_DE_MENOS_UM = pow(2, (_P - 1) // 4, _P)

# Um ponto é (X, Y, Z, T), com x = X/Z, y = Y/Z e x·y = T/Z.
_NEUTRO = (0, 1, 1, 0)


def _somar(a: tuple, b: tuple) -> tuple:
    m = (a[1] - a[0]) * (b[1] - b[0]) % _P
    n = (a[1] + a[0]) * (b[1] + b[0]) % _P
    t = 2 * a[3] * b[3] * _D % _P
    z = 2 * a[2] * b[2] % _P
    e, f, g, h = n - m, z - t, z + t, n + m
    return e * f % _P, g * h % _P, f * g % _P, e * h % _P


def _vezes(quanto: int, ponto: tuple) -> tuple:
    soma = _NEUTRO
    while quanto:
        if quanto & 1:
            soma = _somar(soma, ponto)
        ponto = _somar(ponto, ponto)
        quanto >>= 1
    return soma


def _iguais(a: tuple, b: tuple) -> bool:
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def _abrir(dados: bytes) -> tuple | None:
    """O ponto escrito em 32 bytes: o y e, no bit que sobra, se o x é ímpar. None se não está na curva."""
    y = int.from_bytes(dados, "little")
    impar, y = y >> 255, y & (1 << 255) - 1
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, -1, _P) % _P
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _RAIZ_DE_MENOS_UM % _P
    if (x * x - x2) % _P or (x == 0 and impar):
        return None
    if x & 1 != impar:
        x = _P - x
    return x, y, 1, x * y % _P


_BASE = _abrir((4 * pow(5, -1, _P) % _P).to_bytes(32, "little"))


def confere(publica: bytes, mensagem: bytes, assinatura: bytes) -> bool:
    """A assinatura é desta mensagem e de quem tem a metade secreta desta chave."""
    if len(publica) != 32 or len(assinatura) != 64:
        return False
    chave, r = _abrir(publica), _abrir(assinatura[:32])
    s = int.from_bytes(assinatura[32:], "little")
    if chave is None or r is None or s >= _ORDEM:
        return False
    resumo = hashlib.sha512(assinatura[:32] + publica + mensagem).digest()
    k = int.from_bytes(resumo, "little") % _ORDEM
    return _iguais(_vezes(s, _BASE), _somar(r, _vezes(k, chave)))
