"""A ilha: o Jarvis recolhido no topo da tela enquanto espera a palavra "Jarvis".

Calado por um tempo, o Jarvis já volta à espera (motor.WAKE_SLEEP_TIMEOUT). Com a
ilha ligada, a janela principal também sai da frente: fica só uma pílula preta colada
ao entalhe do Mac, com o orbe do estado, e "Jarvis" (ou um clique nela) traz a janela
de volta. Passando o mouse, ela abre e mostra o que está acontecendo no computador:
a janela em uso, o clima, o próximo compromisso e o próximo lembrete.

Nada disso vai para a IA: são dados que o Jarvis já tem localmente. A tela só entra
na conversa quando você chama o Jarvis, como sempre.

Aqui fica a parte sem Qt (ajustes, tamanhos e o resumo), que os testes exercitam.
A janela é jarvis/interface/ilha.py; o entalhe e o nível da janela no Mac,
jarvis/interface/ilha_mac.py.
"""

from __future__ import annotations

import sys
from datetime import datetime

# Medidas em pontos (px lógicos do Qt).
ASA = 46               # de cada lado do entalhe, na forma compacta
ASA_OUVINDO = 96       # mais larga ao ouvir, para caber "Ouvindo" e as ondas
SEM_ENTALHE = 120      # largura do "vão" numa tela sem entalhe (monitor externo, Mac antigo)
LARGURA_ABERTA = 420
CORPO_ABERTA = 118     # altura abaixo da barra de menus, na forma aberta
CORPO_AVISO = 84
BARRA_PADRAO = 32      # altura da barra de menus sem entalhe

FORMAS = ("compacta", "aberta", "ouvindo", "aviso")


def _cfg() -> dict:
    try:
        from jarvis.ajustes import carregar
        cfg = carregar().get("ilha")
    except Exception:
        cfg = None
    return cfg if isinstance(cfg, dict) else {}


def disponivel() -> bool:
    """Por enquanto só no Mac: o entalhe e o nível acima da barra de menus são do macOS."""
    return sys.platform == "darwin"


def ligada() -> bool:
    return disponivel() and bool(_cfg().get("ligada", True))


def recolher_em_espera() -> bool:
    """Se a janela principal sai da frente quando o Jarvis volta à espera (e não só ao ser fechada)."""
    return bool(_cfg().get("recolher_em_espera", True))


def tamanhos(entalhe: float, barra: float) -> dict[str, dict[str, int]]:
    """Largura e altura de cada forma. entalhe=0 numa tela sem entalhe."""
    entalhe = max(0.0, float(entalhe or 0))
    barra = float(barra or 0) or BARRA_PADRAO
    vao = entalhe or SEM_ENTALHE
    compacta = vao + 2 * ASA
    aberta = max(LARGURA_ABERTA, compacta + 40)
    medidas = {
        "compacta": (compacta, barra),
        "ouvindo": (vao + 2 * ASA_OUVINDO, barra),
        "aberta": (aberta, barra + CORPO_ABERTA),
        "aviso": (aberta, barra + CORPO_AVISO),
    }
    return {nome: {"w": int(round(w)), "h": int(round(h))} for nome, (w, h) in medidas.items()}


def _clima(pacote: dict) -> tuple[str, str]:
    dados = pacote.get("clima_dados") if isinstance(pacote, dict) else None
    if not isinstance(dados, dict) or not dados.get("ok"):
        return "", ""
    atual = dados.get("atual")
    try:
        graus = f"{round(float(atual))}°"
    except (TypeError, ValueError):
        return "", ""
    return graus, str(dados.get("cidade") or "")


def _proximo_compromisso(pacote: dict, agora: datetime) -> str:
    """O primeiro item de hoje que ainda não começou. A agenda chega como "HH:MM  Título"."""
    itens = pacote.get("agenda") if isinstance(pacote, dict) else None
    hora_agora = agora.strftime("%H:%M")
    for item in itens or []:
        texto = str(item or "")
        hora, _, titulo = texto.partition("  ")
        if len(hora) == 5 and hora[2] == ":" and hora >= hora_agora:
            return f"{hora} {titulo.strip()}".strip()
    return ""


def _proximo_lembrete(lembretes: list[dict], agora: datetime, horas: float = 12) -> str:
    """O lembrete com hora mais próximo nas próximas horas. Os outros gatilhos (abrir um programa) não têm hora."""
    melhor = None
    for item in lembretes or []:
        if not isinstance(item, dict) or item.get("gatilho") != "hora":
            continue
        try:
            quando = datetime.fromisoformat(str(item.get("quando")))
        except (TypeError, ValueError):
            continue
        falta = (quando - agora).total_seconds()
        if 0 <= falta <= horas * 3600 and (melhor is None or quando < melhor[0]):
            melhor = (quando, str(item.get("texto") or ""))
    if melhor is None:
        return ""
    quando, texto = melhor
    dia = "" if quando.date() == agora.date() else "amanhã "
    return f"{dia}{quando:%H:%M} {texto}".strip()


def _encurtar(texto: str, limite: int) -> str:
    texto = " ".join(str(texto or "").split())
    return texto if len(texto) <= limite else texto[: limite - 1].rstrip() + "…"


def resumo(*, pacote: dict | None = None, janela: dict | None = None, lembretes: list[dict] | None = None,
           nome: str = "Jarvis", acento: str = "", agora: datetime | None = None) -> dict:
    """O que a ilha mostra ao abrir. Só dados locais: nada aqui vai para a IA."""
    agora = agora or datetime.now()
    pacote = pacote if isinstance(pacote, dict) else {}
    janela = janela if isinstance(janela, dict) else {}
    app = _encurtar(janela.get("processo") or "", 40)
    titulo = _encurtar(janela.get("titulo") or "", 90)
    if titulo == app:
        titulo = ""
    clima, cidade = _clima(pacote)
    return {
        "tipo": "resumo",
        "nome": nome or "Jarvis",
        "acento": acento,
        "app": app,
        "titulo": titulo,
        "clima": clima,
        "cidade": cidade,
        "proximo": _encurtar(_proximo_compromisso(pacote, agora), 48),
        "lembrete": _encurtar(_proximo_lembrete(lembretes or [], agora), 48),
        "dica": f"Diga “{nome or 'Jarvis'}” ou clique para abrir",
    }
