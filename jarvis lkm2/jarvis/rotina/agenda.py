"""Compromissos do dia a partir de um iCal (link do Google Agenda ou arquivo)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from urllib.request import urlopen

from jarvis import parte
from jarvis.ajustes import carregar


def _conta_recusada(slug: str) -> bool:
    salvas = parte("mente.contas")
    contas = (salvas._ler().get("contas") or {}) if salvas else {}
    item = contas.get(slug) if isinstance(contas, dict) else None
    return isinstance(item, dict) and not item.get("ok")


def consultar() -> dict:
    from jarvis.rotina.fontes import contas
    bloco = contas().get("agenda")
    if bloco:
        hoje = str(bloco.get("hoje") or datetime.now().date().isoformat())
        eventos = bloco.get("eventos", [])
        itens = []
        for evento in eventos:
            quando = str(evento.get("quando") or "")
            if quando.startswith(hoje):
                hora = quando[11:16] if "T" in quando else "Dia inteiro"
                itens.append(f"{hora}  {evento.get('titulo', 'Compromisso')}")
        return {**bloco, "itens": itens, "eventos": eventos}
    if _conta_recusada("googlecalendar"):
        return {"status": "reautorizar", "itens": [], "eventos": []}
    origem = str(carregar().get("agenda_ics") or "").strip()
    if not origem:
        return {"status": "nao_configurada", "itens": []}
    try:
        if origem.lower().startswith("http"):
            with urlopen(origem, timeout=8) as resp:
                texto = resp.read().decode("utf-8", errors="replace")
        else:
            texto = Path(origem).read_text(encoding="utf-8", errors="replace")
    except Exception:
        return {"status": "indisponivel", "itens": []}
    hoje = datetime.now().strftime("%Y%m%d")
    eventos = []
    bloco = ""
    for linha in texto.splitlines():
        if linha.startswith("BEGIN:VEVENT"):
            bloco = ""
        bloco += linha + "\n"
        if linha.startswith("END:VEVENT"):
            item = _evento(bloco, hoje)
            if item:
                eventos.append(item)
    return {"status": "conectada", "itens": eventos[:8]}


def do_dia() -> list[str]:
    return consultar()["itens"]


def _evento(bloco: str, hoje: str) -> str:
    resumo = ""
    quando = ""
    for linha in bloco.splitlines():
        if linha.startswith("SUMMARY:"):
            resumo = linha.split(":", 1)[1].strip()
        elif linha.startswith("DTSTART"):
            quando = linha.split(":", 1)[-1].strip()
    if hoje not in quando.replace("-", ""):
        return ""
    hora = quando[9:13] if len(quando) >= 13 else ""
    if len(hora) == 4 and hora.isdigit():
        hora = hora[:2] + ":" + hora[2:]
    return f"{hora}  {resumo}".strip()
