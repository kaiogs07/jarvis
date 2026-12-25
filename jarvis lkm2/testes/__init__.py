"""Os testes. Os da parte paga moram em pago/testes, e os do que não foi lançado, em laboratorio/testes.

Todos rodam como `python -m unittest testes.test_tal`, com a parte paga aberta quando ela existe, com ou sem chave:
quem testa não precisa de licença. JARVIS_TESTES=gratis testa a versão grátis nesta mesma pasta.
"""

import os
import unittest
from pathlib import Path

import jarvis

if os.environ.get("JARVIS_TESTES") == "gratis":
    del jarvis.__path__[1:]
else:
    jarvis.abrir_pago()
    __path__.extend(str(p) for onde in ("pago", "laboratorio")
                    if (p := Path(__file__).resolve().parents[1] / onde / "testes").is_dir())


def so_com(*partes: str):
    """O teste só faz sentido com estas partes pagas: `@so_com("sexta")`."""
    return unittest.skipUnless(all(map(jarvis.parte, partes)), "só na versão completa")
