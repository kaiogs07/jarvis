"""Lista modelos por chave, voz primeiro e texto depois, do mais capaz ao mais leve."""

from __future__ import annotations

import json
from urllib.request import Request, urlopen

from jarvis.ajustes import carregar

_VOZ_GOOGLE = (
    "models/gemini-3.8-live",
    "models/gemini-3.8-live-extended-thinking",
    "models/gemini-3.1-flash-live-preview",
    "models/gemini-2.5-flash-native-audio-latest",
)
_TEXTO_GOOGLE = (
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.1-pro-preview",
    "gemini-3.5-flash-lite",
    "gemini-2.5-pro",
    "gemini-2.5-flash",
)
_VOZ_OPENAI = ("gpt-live-1", "gpt-realtime-2.1")
_TEXTO_OPENAI = ("gpt-6-sol", "gpt-6-luna", "gpt-5.6-terra", "gpt-5.6-luna")
_TEXTO_ANTHROPIC = (
    "claude-opus-4-8",
    "claude-sonnet-5-5",
    "claude-haiku-4-5",
)


def chave_google() -> str:
    cfg = carregar()
    return str(cfg.get("chaves", {}).get("google") or cfg.get("gemini_api_key") or "").strip()


def modelo_live() -> str:
    nome = str(carregar().get("escolha", {}).get("voz_modelo") or "").strip()
    if nome.startswith("vertex:"):
        nome = nome.split(":", 1)[1]
    if not nome or nome.startswith("gpt-") or nome.startswith("openrouter/"):
        return "models/gemini-3.8-live"
    if not nome.startswith("models/"):
        nome = "models/" + nome
    return nome


def chave_da_voz() -> str:
    cfg = carregar()
    chaves = cfg.get("chaves") or {}
    voz = str(cfg.get("escolha", {}).get("voz_modelo") or "")
    if voz.startswith("vertex:"):
        return str(chaves.get("vertex") or "").strip()
    return str(chaves.get("google") or cfg.get("gemini_api_key") or chaves.get("vertex") or "").strip()


def tem_chave_de_voz() -> bool:
    """Se já dá para conversar: a voz ao vivo aceita uma chave do Gemini ou da Vertex, esteja onde estiver."""
    from jarvis.nucleo import preferencias
    return len(chave_da_voz() or preferencias.chave_gemini()) > 15


def modelo_cerebro() -> str:
    nome = str(carregar().get("escolha", {}).get("cerebro_modelo") or "gemini-3.8-flash").strip()
    if nome.startswith("vertex:"):
        return nome.split(":", 1)[1]
    return nome or "gemini-3.8-flash"


def nivel() -> str:
    nome = str(carregar().get("escolha", {}).get("nivel") or "equilibrado").strip()
    return nome if nome in ("leve", "equilibrado", "maximo") else "equilibrado"


def listar() -> dict:
    cfg = carregar()
    chaves = cfg.get("chaves") or {}
    voz: list[dict] = []
    texto: list[dict] = []
    eleven: list[dict] = []
    if chave_google():
        vivos = _google(chave_google())
        voz += [{"provedor": "google", "id": n} for n in vivos["voz"]]
        texto += [{"provedor": "google", "id": n} for n in vivos["texto"]]
    if str(chaves.get("openai") or "").strip():
        voz += [{"provedor": "openai", "id": n} for n in _VOZ_OPENAI]
        texto += [{"provedor": "openai", "id": n} for n in _openai_texto(str(chaves["openai"]))]
    if str(chaves.get("vertex") or "").strip():
        vivos = _vertex(str(chaves["vertex"]))
        voz += [{"provedor": "vertex", "id": "vertex:" + n.split("/")[-1]} for n in vivos["voz"]]
        texto += [{"provedor": "vertex", "id": "vertex:" + n} for n in vivos["texto"]]
    if str(chaves.get("openrouter") or "").strip():
        texto += _openrouter(str(chaves["openrouter"]))
    if str(chaves.get("anthropic") or "").strip():
        texto += [{"provedor": "anthropic", "id": n} for n in _TEXTO_ANTHROPIC]
    if str(chaves.get("elevenlabs") or "").strip():
        eleven += _eleven(str(chaves["elevenlabs"]))
    return {"voz": voz, "texto": texto, "eleven": eleven}


def _vertex(chave: str) -> dict:
    try:
        from jarvis.nucleo import ia
        cliente = ia.novo_cliente(chave, prazo_ms=15_000)   # sem nome, o Python o recolhe no meio da listagem
        nomes = [getattr(m, "name", "") or "" for m in cliente.models.list()]
        nomes = [n for n in nomes if n]
    except Exception:
        nomes = []
    if not nomes:
        nomes = list(_VOZ_GOOGLE) + list(_TEXTO_GOOGLE)
    return _google_nomes(nomes)


def _google(chave: str) -> dict:
    try:
        from google import genai
        nomes = [getattr(m, "name", "") or "" for m in genai.Client(api_key=chave).models.list()]
        nomes = [n for n in nomes if n]
    except Exception:
        nomes = list(_VOZ_GOOGLE) + [f"models/{n}" for n in _TEXTO_GOOGLE]
    return _google_nomes(nomes)


def _google_nomes(nomes: list[str]) -> dict:
    voz, texto = [], []
    for n in nomes:
        baixo = n.lower()
        if any(p in baixo for p in ("image", "embed", "lyria", "banana", "tts", "transcribe")):
            continue
        if any(p in baixo for p in ("live", "native-audio", "realtime")):
            voz.append(n if n.startswith("models/") else "models/" + n)
        elif "gemini" in baixo:
            texto.append(n.split("/", 1)[-1])
    return {"voz": _ordenar(voz, _VOZ_GOOGLE), "texto": _ordenar(texto, _TEXTO_GOOGLE)}


def _openrouter(chave: str) -> list[dict]:
    preferidos = (
        "anthropic/claude-opus-4.1",
        "anthropic/claude-sonnet-4.5",
        "google/gemini-3.8-flash",
        "google/gemini-2.5-pro",
        "openai/gpt-5",
        "deepseek/deepseek-r1",
    )
    try:
        req = Request(
            "https://openrouter.ai/api/v1/models",
            headers={"Authorization": f"Bearer {chave}"},
        )
        with urlopen(req, timeout=8) as resp:
            dados = json.loads(resp.read().decode("utf-8"))
        ids = [m.get("id", "") for m in dados.get("data") or [] if m.get("id")]
    except Exception:
        ids = list(preferidos)
    ordenados = _ordenar(ids, preferidos)[:16]
    return [{"provedor": "openrouter", "id": "openrouter/" + n} for n in ordenados]


def _openai_texto(chave: str) -> list[str]:
    try:
        req = Request(
            "https://api.openai.com/v1/models",
            headers={"Authorization": f"Bearer {chave}"},
        )
        with urlopen(req, timeout=8) as resp:
            dados = json.loads(resp.read().decode("utf-8"))
        ids = [m.get("id", "") for m in dados.get("data") or []]
        uteis = [i for i in ids if i.startswith("gpt-") and "audio" not in i and "realtime" not in i and "live" not in i]
        if uteis:
            return _ordenar(uteis, _TEXTO_OPENAI)[:12]
    except Exception:
        pass
    return list(_TEXTO_OPENAI)


def _eleven(chave: str) -> list[dict]:
    try:
        req = Request(
            "https://api.elevenlabs.io/v1/voices",
            headers={"xi-api-key": chave},
        )
        with urlopen(req, timeout=8) as resp:
            dados = json.loads(resp.read().decode("utf-8"))
        return [
            {"provedor": "elevenlabs", "id": v.get("voice_id", ""), "nome": v.get("name", "")}
            for v in (dados.get("voices") or [])[:20]
            if v.get("voice_id")
        ]
    except Exception:
        return []


def _ordenar(achados: list[str], preferencia: tuple[str, ...]) -> list[str]:
    vistos = []
    for item in preferencia:
        curto = item.split("/")[-1]
        for achado in achados:
            if achado == item or achado.endswith(curto) or achado == curto:
                if achado not in vistos:
                    vistos.append(achado)
    for achado in achados:
        if achado not in vistos:
            vistos.append(achado)
    return vistos
