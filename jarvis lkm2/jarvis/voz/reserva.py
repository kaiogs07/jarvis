"""Voz local de reserva, usada quando a sessão na nuvem não fala."""

from __future__ import annotations

import subprocess
import threading

from jarvis import plataforma


def falar(texto: str) -> None:
    texto = " ".join((texto or "").split())
    if texto:
        threading.Thread(target=_sapi, args=(texto[:700],), daemon=True).start()


def _sapi(texto: str) -> None:
    seguro = texto.replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.Speak('{seguro}')"
    )
    try:
        subprocess.run(("powershell", "-NoProfile", "-Command", script), capture_output=True, timeout=40,
                       creationflags=plataforma.flags_sem_janela())
    except Exception:
        pass
