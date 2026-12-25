"""Que vídeo do YouTube está aberto no navegador da pessoa."""

from __future__ import annotations

import re
import threading


def _url_do_navegador(hwnd: int) -> str:
    """O endereço na barra do navegador (acessibilidade do Windows). Vazio se não deu."""
    resposta = [""]

    def rodar():
        try:
            import comtypes
            import comtypes.client
            comtypes.CoInitialize()
            try:
                try:
                    from comtypes.gen import UIAutomationClient as UIA
                except ImportError:
                    comtypes.client.GetModule("UIAutomationCore.dll")
                    from comtypes.gen import UIAutomationClient as UIA
                uia = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
                janela = uia.ElementFromHandle(hwnd)
                condicao = uia.CreatePropertyCondition(UIA.UIA_ControlTypePropertyId, UIA.UIA_EditControlTypeId)
                campos = janela.FindAll(UIA.TreeScope_Descendants, condicao)
                for i in range(min(campos.Length, 8)):
                    campo = campos.GetElement(i)
                    try:
                        valor = campo.GetCurrentPattern(UIA.UIA_ValuePatternId).QueryInterface(UIA.IUIAutomationValuePattern)
                        texto = str(valor.CurrentValue or "")
                    except Exception:
                        continue
                    if "youtube.com" in texto or "youtu.be" in texto:
                        resposta[0] = texto if texto.startswith("http") else "https://" + texto
                        return
            finally:
                comtypes.CoUninitialize()
        except Exception:
            pass

    t = threading.Thread(target=rodar, daemon=True, name="youtube-url")
    t.start()
    t.join(4.0)
    return resposta[0]


def video_aberto() -> dict | None:
    """O vídeo do YouTube aberto agora: a janela do navegador com 'YouTube' no título, da frente para trás."""
    try:
        from jarvis.ferramentas import controle_janelas
        janelas = controle_janelas.abertas()
    except Exception:
        return None
    from jarvis.ferramentas import youtube
    for j in janelas:
        titulo = j.get("titulo") or ""
        if "youtube" not in titulo.lower():
            continue
        nome = re.sub(r"\s*[-–—]\s*YouTube.*$", "", titulo, flags=re.I).strip()
        nome = re.sub(r"^\(\d+\)\s*", "", nome)          # "(3) Título" = notificações
        url = _url_do_navegador(j["id"])
        if not youtube.id_do_video(url) and nome:
            # Sem a barra de endereço: procura o vídeo pelo título (o primeiro resultado costuma ser ele).
            url = youtube.primeiro_video(nome)
        if youtube.id_do_video(url):
            return {"url": url, "titulo": nome}
    return None
