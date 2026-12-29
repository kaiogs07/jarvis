"""O modelo e a chave com que ele pensa, escolhidos nos Ajustes."""

from __future__ import annotations


def credencial() -> dict:
    """Modelo e chave que o cérebro já usa. A chave não sai daqui para a tela."""
    from jarvis.ajustes import carregar
    from jarvis.nucleo.servico import e_vertex
    from jarvis.provedores.descobrir import modelo_cerebro

    cfg = carregar()
    chaves = cfg.get("chaves") or {}
    modelo = str(modelo_cerebro() or "").strip()
    provedor = "google"
    chave = ""

    if modelo.startswith("vertex:"):
        provedor = "vertex"
        modelo = modelo.split(":", 1)[1]
        chave = str(chaves.get("vertex") or "").strip()
    elif modelo.startswith("openrouter/"):
        provedor = "openrouter"
        chave = str(chaves.get("openrouter") or "").strip()
    elif modelo.startswith("gpt-"):
        provedor = "openai"
        chave = str(chaves.get("openai") or "").strip()
    elif modelo.startswith("claude"):
        provedor = "anthropic"
        chave = str(chaves.get("anthropic") or "").strip()
    else:
        google = str(chaves.get("google") or cfg.get("gemini_api_key") or "").strip()
        vertex = str(chaves.get("vertex") or "").strip()
        if e_vertex(google):
            vertex = vertex or google
            google = ""
        if google:
            chave = google
            provedor = "google"
        elif vertex:
            chave = vertex
            provedor = "vertex"

    if modelo.startswith("models/"):
        modelo = modelo.split("/", 1)[1]
    if modelo.startswith("vertex:"):
        modelo = modelo.split(":", 1)[1]
    return {"provedor": provedor, "modelo": modelo, "chave": chave}
