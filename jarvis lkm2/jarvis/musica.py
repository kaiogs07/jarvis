"""Tocar música a pedido: as faixas internas do Jarvis e as da pasta Música do Windows.

Toca no mesmo tocador da trilha do HUD. Enquanto o Jarvis fala, a música
abaixa e volta depois; ao acabar uma faixa, entra outra. Para com "para a
música" ou com a janela do Jarvis fechada.
"""

from __future__ import annotations

import json
import random

from jarvis.voz import trilha

DESCRICAO = (
    "Plays music on this computer through Jarvis's own player: its built-in tracks plus the user's Music folder. "
    "acao=tocar when the user asks for music ('toca uma música', 'coloca uma música de fundo', 'toca Skyfall'); "
    "pass faixa only when they named a song or artist, otherwise a random one plays. acao=proxima skips, "
    "acao=parar stops, acao=volume with nivel 0-100 ('mais baixo' about 15, 'mais alto' about 45), acao=listar "
    "tells which songs exist. After tocar say at most one short sentence with the song name. Never open Spotify "
    "or YouTube for this unless the user asks for them by name, and never say a song is playing unless the "
    "result says ok."
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "acao": {"type": "STRING", "enum": ["tocar", "proxima", "parar", "volume", "listar"]},
        "faixa": {"type": "STRING", "description": "tocar: song or artist the user named, if any."},
        "nivel": {"type": "INTEGER", "description": "volume: 0-100."},
    },
    "required": ["acao"],
}


def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    p = parameters or {}
    acao = str(p.get("acao") or "").strip().lower()
    todas = trilha.faixas()
    if acao == "listar":
        return json.dumps({"ok": True, "musicas": [trilha.nome(f) for f in todas]}, ensure_ascii=False)
    if player is None or not hasattr(player, "musica"):
        return json.dumps({"ok": False, "detalhe": "Esta interface do Jarvis não tem tocador de música."},
                          ensure_ascii=False)
    if acao == "tocar":
        if not todas:
            return json.dumps({"ok": False, "detalhe": "Não achei nenhuma música: as faixas internas sumiram "
                                                       "de Downloads e a pasta Música está vazia."}, ensure_ascii=False)
        pedido = str(p.get("faixa") or "").strip()
        faixa = trilha.achar(pedido) if pedido else random.choice(todas)
        if faixa is None:
            return json.dumps({"ok": False, "detalhe": f"Não tenho \"{pedido}\".",
                               "musicas": [trilha.nome(f) for f in todas]}, ensure_ascii=False)
        estado = player.musica("tocar", str(faixa))
        if not estado.get("janela_visivel"):
            return json.dumps({"ok": False, "detalhe": "A janela do Jarvis está fechada; a música só toca com ela "
                                                       "aberta."}, ensure_ascii=False)
        return json.dumps({"ok": True, "tocando": trilha.nome(faixa)}, ensure_ascii=False)
    if acao == "proxima":
        antes = player.musica("proxima")
        if not antes.get("tocando"):
            return json.dumps({"ok": False, "detalhe": "Não havia música tocando. Use acao=tocar."}, ensure_ascii=False)
        return json.dumps({"ok": True, "detalhe": "Pulei para a próxima."}, ensure_ascii=False)
    if acao == "parar":
        antes = player.musica("parar")
        return json.dumps({"ok": True, "detalhe": "Música parada." if antes.get("tocando") else
                           "Não havia música tocando."}, ensure_ascii=False)
    if acao == "volume":
        try:
            nivel = min(100, max(2, int(p.get("nivel"))))
        except (TypeError, ValueError):
            return json.dumps({"ok": False, "detalhe": "Diga o volume de 0 a 100."}, ensure_ascii=False)
        player.musica("volume", "", nivel / 100)
        return json.dumps({"ok": True, "volume": nivel}, ensure_ascii=False)
    return json.dumps({"ok": False, "detalhe": f"Ação desconhecida: {acao}."}, ensure_ascii=False)
