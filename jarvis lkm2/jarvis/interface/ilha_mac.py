"""O entalhe e o nível da ilha no Mac, pelo NSScreen e pelo NSWindow.

Entalhe: o NSScreen de um Mac com entalhe tem safeAreaInsets.top > 0 (a altura da
barra de menus ali) e as áreas auxiliares de cima, à esquerda e à direita dele. O
entalhe é o que sobra entre as duas. Tela sem entalhe (monitor externo, Mac antigo):
entalhe 0 e a altura da barra de menus do sistema.

Coordenadas: o NSScreen conta do canto de baixo à esquerda da tela principal, para
cima; o Qt, do canto de cima à esquerda, para baixo. A conversão usa a altura da
tela principal (a primeira de NSScreen.screens()).

Nível: acima da barra de menus, em todos os Espaços, mas não por cima de app em tela
cheia (lá a barra some e a ilha cobriria o vídeo). Painel que não ativa o app: passar
o mouse ou abrir a ilha não tira o foco de quem está trabalhando.
"""

from __future__ import annotations


def _medida(tela, primeira_altura: float) -> dict:
    quadro = tela.frame()
    x, y = float(quadro.origin.x), float(quadro.origin.y)
    largura, altura = float(quadro.size.width), float(quadro.size.height)
    topo_qt = primeira_altura - (y + altura)
    entalhe, barra, centro = 0.0, 0.0, x + largura / 2
    try:
        barra = float(tela.safeAreaInsets().top)
    except Exception:
        barra = 0.0
    if barra > 0:
        try:
            esq = tela.auxiliaryTopLeftArea()
            dir_ = tela.auxiliaryTopRightArea()
            inicio = float(esq.origin.x) + float(esq.size.width)
            fim = float(dir_.origin.x)
            if fim > inicio:
                entalhe = fim - inicio
                centro = (inicio + fim) / 2
        except Exception:
            entalhe = 0.0
    if not entalhe:
        visivel = tela.visibleFrame()
        # Barra de menus = o que falta em cima da área útil (0 se a barra se esconde sozinha).
        barra = max(0.0, (y + altura) - (float(visivel.origin.y) + float(visivel.size.height)))
        if not barra:
            try:
                from AppKit import NSStatusBar
                barra = float(NSStatusBar.systemStatusBar().thickness())
            except Exception:
                barra = 24.0
    return {"x": x, "y": topo_qt, "largura": largura, "altura": altura,
            "centro": centro, "entalhe": entalhe, "barra": barra}


def telas() -> list[dict]:
    """Todas as telas, em coordenadas do Qt, com entalhe (0 se não houver) e altura da barra."""
    try:
        from AppKit import NSScreen
        lista = list(NSScreen.screens() or [])
    except Exception:
        return []
    if not lista:
        return []
    primeira = float(lista[0].frame().size.height)
    saida = []
    for tela in lista:
        try:
            saida.append(_medida(tela, primeira))
        except Exception:
            continue
    return saida


def escolher(lista: list[dict]) -> dict | None:
    """A tela com entalhe; sem nenhuma, a da barra de menus (a primeira)."""
    for tela in lista:
        if tela.get("entalhe"):
            return tela
    return lista[0] if lista else None


def elevar(widget) -> bool:
    """Nível e comportamento da janela nativa da ilha (depois de criada). True se deu."""
    try:
        import objc
        from AppKit import (NSColor, NSMainMenuWindowLevel, NSWindowCollectionBehaviorCanJoinAllSpaces,
                            NSWindowCollectionBehaviorIgnoresCycle, NSWindowCollectionBehaviorStationary)
        vista = objc.objc_object(c_void_p=int(widget.winId()))
        janela = vista.window()
        if janela is None:
            return False
        if janela.isKindOfClass_(objc.lookUpClass("NSPanel")):
            janela.setStyleMask_(janela.styleMask() | (1 << 7))       # NSWindowStyleMaskNonactivatingPanel
            janela.setBecomesKeyOnlyIfNeeded_(True)
            janela.setFloatingPanel_(True)
        janela.setLevel_(NSMainMenuWindowLevel + 3)
        janela.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces
                                      | NSWindowCollectionBehaviorStationary
                                      | NSWindowCollectionBehaviorIgnoresCycle)
        janela.setHidesOnDeactivate_(False)
        janela.setIgnoresMouseEvents_(False)
        janela.setAcceptsMouseMovedEvents_(True)
        janela.setHasShadow_(False)
        janela.setOpaque_(False)
        janela.setBackgroundColor_(NSColor.clearColor())
        return True
    except Exception as exc:
        print(f"[Ilha] nível no Mac: {exc}")
        return False


def posicionar(widget, x: float, y: float, largura: float, altura: float) -> bool:
    """Põe o quadro nativo direto, em coordenadas do Qt. O setGeometry do Qt passa pelo
    macOS, que não deixa uma janela entrar na faixa da barra de menus e empurra a ilha
    para baixo dela; o setFrame do NSWindow não tem essa restrição."""
    try:
        import objc
        from AppKit import NSScreen
        from Foundation import NSMakeRect
        janela = objc.objc_object(c_void_p=int(widget.winId())).window()
        telas_ = NSScreen.screens()
        if janela is None or not telas_:
            return False
        primeira = float(telas_[0].frame().size.height)
        janela.setFrame_display_(NSMakeRect(x, primeira - (y + altura), largura, altura), True)
        return True
    except Exception as exc:
        print(f"[Ilha] posição no Mac: {exc}")
        return False


def trazer_jarvis_para_frente() -> None:
    """O Jarvis em segundo plano não se ativa sozinho (ativação cooperativa do macOS 14+):
    pela Acessibilidade, como em janelas_mac.a_frente; e pelo NSApp, que basta nas versões antigas."""
    import os
    try:
        from AppKit import NSApp
        NSApp.activateIgnoringOtherApps_(True)
    except Exception:
        pass
    try:
        import ApplicationServices as AS
        AS.AXUIElementSetAttributeValue(AS.AXUIElementCreateApplication(os.getpid()), "AXFrontmost", True)
    except Exception:
        pass
