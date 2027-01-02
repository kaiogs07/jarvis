"""A combinação de teclas com qualquer programa na frente, no Linux (X11).

Pergunta ao X11 quais teclas estão apertadas agora, como o GetAsyncKeyState do Windows. Não ouve o que a pessoa digita, e
uma tecla solta com a tela bloqueada não fica presa. No Wayland não há como: quem percebe a tecla é a janela do Jarvis.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

_NOMES = {"ctrl": ("Control_L", "Control_R"), "alt": ("Alt_L", "Alt_R"), "shift": ("Shift_L", "Shift_R"),
          "capslock": ("Caps_Lock",), "insert": ("Insert",), "f8": ("F8",), "f9": ("F9",), "f10": ("F10",)}


def vigiar(combinacao: tuple[str, ...]) -> tuple[Callable[[], bool], Callable[[], None]] | None:
    """(a combinação está apertada?, parar de vigiar), ou None onde não dá para vigiar essas teclas."""
    from jarvis import janelas_linux
    if janelas_linux.no_wayland() or combinacao == ("space",):      # a barra de espaço sozinha é de quem está escrevendo
        return None
    from Xlib import XK
    from Xlib.display import Display
    tela, trava = Display(), threading.Lock()
    grupos = []
    for tecla in combinacao:
        codigos = {codigo for nome in _NOMES.get(tecla, (tecla,))
                   for codigo, _ in tela.keysym_to_keycodes(XK.string_to_keysym(nome))}
        if not codigos:
            tela.close()
            return None
        grupos.append(codigos)
    fechada = False

    def apertadas() -> bool:
        with trava:
            if fechada:
                return False
            mapa = tela.query_keymap()
        return all(any(mapa[codigo // 8] >> codigo % 8 & 1 for codigo in codigos) for codigos in grupos)

    def soltar() -> None:
        nonlocal fechada
        with trava:
            if not fechada:
                fechada = True
                tela.close()

    return apertadas, soltar
