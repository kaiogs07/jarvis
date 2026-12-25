"""CPU, memória, rede e disco. A rede e o disco são a diferença entre duas leituras."""

from __future__ import annotations

import time

_antes = {"quando": 0.0, "rede": None, "disco": None}


def ler() -> dict:
    from jarvis.texto import t

    try:
        import psutil
    except Exception:
        return {"texto": t("hw_off"), "aneis": []}
    cpu = float(psutil.cpu_percent(interval=0.05))
    ram = float(psutil.virtual_memory().percent)
    agora = time.monotonic()
    rede = psutil.net_io_counters()
    io = psutil.disk_io_counters()
    bytes_rede = (rede.bytes_sent + rede.bytes_recv) if rede else 0
    bytes_disco = ((io.read_bytes + io.write_bytes) if io else 0)
    decorrido = agora - _antes["quando"] if _antes["quando"] else 0.0
    rede_kb = 0.0
    disco_kb = 0.0
    if decorrido > 0.2 and _antes["rede"] is not None:
        rede_kb = max(0.0, (bytes_rede - _antes["rede"]) / decorrido / 1024)
        disco_kb = max(0.0, (bytes_disco - _antes["disco"]) / decorrido / 1024)
    _antes["quando"] = agora
    _antes["rede"] = bytes_rede
    _antes["disco"] = bytes_disco
    aneis = [
        {"id": "cpu", "nome": "CPU", "pct": cpu, "texto": f"{cpu:.0f}%"},
        {"id": "ram", "nome": "RAM", "pct": ram, "texto": f"{ram:.0f}%"},
        {"id": "rede", "nome": t("hw_rede"), "pct": min(100.0, rede_kb / 20.0), "texto": f"{rede_kb:.0f} KB/s"},
        {"id": "disco", "nome": t("hw_disco"), "pct": min(100.0, disco_kb / 40.0), "texto": f"{disco_kb:.0f} KB/s"},
    ]
    return {
        "cpu": cpu,
        "ram": ram,
        "rede_kb": round(rede_kb, 1),
        "disco_kb": round(disco_kb, 1),
        "aneis": aneis,
        "texto": "  ".join(f"{a['nome']} {a['texto']}" for a in aneis),
    }
