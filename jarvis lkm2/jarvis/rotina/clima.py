"""Previsão local: geolocalização aproximada e Open-Meteo."""

from __future__ import annotations

import json
from urllib.request import Request, urlopen


def agora() -> dict:
    from jarvis.texto import t

    lat, lon, cidade = _lugar()
    if lat is None:
        return {"ok": False, "texto": t("clima_sem_lugar")}
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,wind_speed_10m"
        "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max"
        "&timezone=auto&forecast_days=1"
    )
    try:
        with urlopen(url, timeout=8) as resp:
            dados = json.loads(resp.read().decode("utf-8"))
        dia = dados["daily"]
        minima = dia["temperature_2m_min"][0]
        maxima = dia["temperature_2m_max"][0]
        chuva = dia["precipitation_probability_max"][0]
        vento = (dados.get("current") or {}).get("wind_speed_10m")
        if vento is None:
            vento = dia.get("wind_speed_10m_max", [None])[0]
        atual = (dados.get("current") or {}).get("temperature_2m")
    except Exception:
        from jarvis.texto import t
        return {"ok": False, "texto": t("clima_off")}
    from jarvis.texto import t
    texto = t("clima_linha").format(
        cidade=cidade, minima=f"{minima:.0f}", maxima=f"{maxima:.0f}", chuva=f"{chuva:.0f}",
    )
    if vento is not None:
        texto += " " + t("vento_sufixo").format(vento=f"{float(vento):.0f}")
    return {
        "ok": True,
        "cidade": cidade,
        "minima": minima,
        "maxima": maxima,
        "chuva": chuva,
        "vento": vento,
        "atual": atual,
        "texto": texto,
    }


def _lugar() -> tuple[float | None, float | None, str]:
    try:
        req = Request("http://ip-api.com/json/?fields=status,city,lat,lon", headers={"User-Agent": "jarvis-lkm2"})
        with urlopen(req, timeout=6) as resp:
            dados = json.loads(resp.read().decode("utf-8"))
        if dados.get("status") != "success":
            return None, None, ""
        return float(dados["lat"]), float(dados["lon"]), str(dados.get("city") or "aqui")
    except Exception:
        return None, None, ""
