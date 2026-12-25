"""Janelas de outros programas no Mac, pela Acessibilidade (AXUIElement).

É o que no Windows é o user32 (EnumWindows, Get/SetWindowPlacement, SetWindowPos):
listar as janelas, ler e mudar posição e tamanho, trazer para a frente, achar a
janela debaixo de um ponto e saber onde estão os monitores. Os modos
(jarvis/modos_mac.py) e as mãos no PC (jarvis/maos_pc.py) usam daqui.

Precisa da permissão Acessibilidade (Ajustes do Sistema › Privacidade e
Segurança). Sem ela a lista vem vazia e mover não faz nada.

Coordenadas em pontos, origem no canto de cima à esquerda da tela principal,
y para baixo: as mesmas do Quartz e do AXPosition. Um retângulo é
[esquerda, topo, direita, baixo], como o RECT do Windows.

Cada janela ganha um número ("hwnd") para caber nas mesmas estruturas do
Windows; o número aponta para o AXUIElement guardado aqui.
"""

from __future__ import annotations

import os
import threading

_elementos: dict[int, object] = {}
_trava = threading.Lock()

# Programas que não são janelas de trabalho do usuário.
_FORA_APPS = {"com.apple.dock", "com.apple.systemuiserver", "com.apple.controlcenter",
              "com.apple.notificationcenterui", "com.apple.WindowManager", "com.apple.loginwindow"}


def _ax():
    import ApplicationServices as AS
    return AS


def pode_controlar() -> bool:
    """Acessibilidade liberada para este app (sem abrir o pedido)."""
    try:
        return bool(_ax().AXIsProcessTrusted())
    except Exception:
        return False


def pedir_acessibilidade() -> bool:
    """Abre o pedido do macOS e devolve se já está liberada."""
    try:
        AS = _ax()
        from Foundation import NSDictionary
        opcoes = NSDictionary.dictionaryWithDictionary_({AS.kAXTrustedCheckOptionPrompt: True})
        return bool(AS.AXIsProcessTrustedWithOptions(opcoes))
    except Exception:
        return False


def _ler(elemento, atributo: str):
    erro, valor = _ax().AXUIElementCopyAttributeValue(elemento, atributo, None)
    return valor if erro == 0 else None


def _ponto(valor) -> tuple[float, float] | None:
    AS = _ax()
    if valor is None:
        return None
    ok, p = AS.AXValueGetValue(valor, AS.kAXValueCGPointType, None)
    return (float(p.x), float(p.y)) if ok else None


def _tamanho(valor) -> tuple[float, float] | None:
    AS = _ax()
    if valor is None:
        return None
    ok, s = AS.AXValueGetValue(valor, AS.kAXValueCGSizeType, None)
    return (float(s.width), float(s.height)) if ok else None


def _numero(elemento) -> int:
    """Um número estável para a janela (o mesmo AXUIElement dá o mesmo hash)."""
    n = hash(elemento) & 0x7FFFFFFF
    try:
        # App travado não trava o Jarvis (as mãos mexem na janela 30 vezes por segundo).
        _ax().AXUIElementSetMessagingTimeout(elemento, 0.5)
    except Exception:
        pass
    with _trava:
        if len(_elementos) > 4000:
            _elementos.clear()
        _elementos[n] = elemento
    return n


def elemento(hwnd: int):
    with _trava:
        return _elementos.get(int(hwnd))


def limites(el) -> list[int] | None:
    """[esquerda, topo, direita, baixo] da janela, ou None."""
    p = _ponto(_ler(el, "AXPosition"))
    s = _tamanho(_ler(el, "AXSize"))
    if not p or not s:
        return None
    return [round(p[0]), round(p[1]), round(p[0] + s[0]), round(p[1] + s[1])]


def _apps(nossos: set[int]):
    """Os apps com janela. Os donos vêm da lista do Quartz, que é sempre atual: a do NSWorkspace só se
    atualiza pelo laço principal do Cocoa, e um app recém-aberto (modo ativando) não apareceria nela."""
    import Quartz as Q
    from AppKit import NSApplicationActivationPolicyRegular, NSRunningApplication
    pids = []
    for w in Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionAll, Q.kCGNullWindowID) or []:
        pid = int(w.get("kCGWindowOwnerPID") or 0)
        if int(w.get("kCGWindowLayer", 1)) == 0 and pid and pid not in nossos and pid not in pids:
            pids.append(pid)
    for pid in pids:
        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if app is None or app.activationPolicy() != NSApplicationActivationPolicyRegular:
            continue
        if str(app.bundleIdentifier() or "") in _FORA_APPS:
            continue
        yield app


def _ordem_na_tela() -> dict[tuple[int, int, int, int, int], int]:
    """(pid, x, y, largura, altura) -> posição de frente para trás, pela lista do Quartz."""
    import Quartz as Q
    ordem = {}
    lista = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements,
                                         Q.kCGNullWindowID) or []
    for i, w in enumerate(lista):
        if int(w.get("kCGWindowLayer", 1)) != 0:
            continue
        b = w.get("kCGWindowBounds") or {}
        chave = (int(w.get("kCGWindowOwnerPID") or 0), round(b.get("X", 0)), round(b.get("Y", 0)),
                 round(b.get("Width", 0)), round(b.get("Height", 0)))
        ordem.setdefault(chave, i)
    return ordem


def janelas(minimizadas: bool = True) -> list[dict]:
    """As janelas de programa abertas, da que está na frente para a de trás. Fora as do próprio Jarvis.
    {hwnd, titulo, pid, app, bundle, exe, estado, rect}. exe é o caminho do .app."""
    if not pode_controlar():
        return []
    AS = _ax()
    nossos = {os.getpid(), os.getppid()}
    ordem = _ordem_na_tela()
    achadas = []
    for app in _apps(nossos):
        pid = int(app.processIdentifier())
        lista = _ler(AS.AXUIElementCreateApplication(pid), "AXWindows") or []
        for el in lista:
            if _ler(el, "AXRole") != "AXWindow":
                continue                      # a mesa do Finder vem como AXScrollArea
            minimizada = bool(_ler(el, "AXMinimized"))
            if minimizada and not minimizadas:
                continue
            # Diálogos, painéis flutuantes e folhas ficam de fora. Minimizada, a janela do Finder diz AXDialog.
            if _ler(el, "AXSubrole") not in ("AXStandardWindow", None) and not minimizada:
                continue
            rect = limites(el)
            if not rect or rect[2] - rect[0] < 60 or rect[3] - rect[1] < 60:
                continue
            tela_cheia = bool(_ler(el, "AXFullScreen"))
            estado = "minimizada" if minimizada else "tela_cheia" if tela_cheia else "normal"
            url = app.bundleURL()
            achadas.append({
                "hwnd": _numero(el), "titulo": str(_ler(el, "AXTitle") or ""), "pid": pid,
                "app": str(app.localizedName() or ""), "bundle": str(app.bundleIdentifier() or ""),
                "exe": str(url.path()) if url is not None else "", "estado": estado, "rect": rect,
                "_ordem": ordem.get((pid, rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1]), 10_000),
            })
    achadas.sort(key=lambda j: (j["estado"] == "minimizada", j["_ordem"]))
    for j in achadas:
        j.pop("_ordem")
    return achadas


def _valor_ponto(x: float, y: float):
    import Quartz as Q
    AS = _ax()
    return AS.AXValueCreate(AS.kAXValueCGPointType, Q.CGPoint(x, y))


def _valor_tamanho(largura: float, altura: float):
    import Quartz as Q
    AS = _ax()
    return AS.AXValueCreate(AS.kAXValueCGSizeType, Q.CGSize(largura, altura))


def mover(el, x: float, y: float) -> bool:
    return _ax().AXUIElementSetAttributeValue(el, "AXPosition", _valor_ponto(x, y)) == 0


def redimensionar(el, largura: float, altura: float) -> bool:
    return _ax().AXUIElementSetAttributeValue(el, "AXSize", _valor_tamanho(largura, altura)) == 0


def colocar(el, rect: list[int]) -> bool:
    """Põe a janela no retângulo. Posição antes e depois do tamanho: o macOS limita o tamanho
    pela tela em que a janela está, então ela vai primeiro para o monitor certo."""
    x, y, largura, altura = rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1]
    ok = mover(el, x, y)
    if _ajustavel(el, "AXSize"):        # Calculadora e afins têm tamanho fixo: só a posição vale
        ok = redimensionar(el, largura, altura) and ok
        ok = mover(el, x, y) and ok
    return ok


def _ajustavel(el, atributo: str) -> bool:
    erro, pode = _ax().AXUIElementIsAttributeSettable(el, atributo, None)
    return erro == 0 and bool(pode)


def minimizar(el, sim: bool = True) -> bool:
    return _ax().AXUIElementSetAttributeValue(el, "AXMinimized", bool(sim)) == 0


def tela_cheia(el, sim: bool = True) -> bool:
    return _ax().AXUIElementSetAttributeValue(el, "AXFullScreen", bool(sim)) == 0


def esta_em_tela_cheia(el) -> bool:
    return bool(_ler(el, "AXFullScreen"))


def esta_minimizada(el) -> bool:
    return bool(_ler(el, "AXMinimized"))


def existe(el) -> bool:
    return _ler(el, "AXRole") is not None


def a_frente(el, ativar: bool = False) -> None:
    """Traz a janela para cima das outras do mesmo app; com ativar, o app também vem para a frente."""
    AS = _ax()
    AS.AXUIElementPerformAction(el, "AXRaise")
    if ativar:
        pid = pid_de(el)
        if pid:
            # Pela Acessibilidade: a ativação cooperativa do macOS ignora o activateWithOptions_ de um
            # app que não está na frente (o Jarvis, enquanto o usuário usa outro programa).
            AS.AXUIElementSetAttributeValue(AS.AXUIElementCreateApplication(pid), "AXFrontmost", True)
            from AppKit import NSRunningApplication
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            if app is not None and not app.isActive():
                app.activateWithOptions_(0)


def pid_da_frente() -> int:
    """O app da frente, sempre atual. O NSWorkspace só se atualiza pelo laço principal do Cocoa: numa
    thread (a execução de um aprendizado) ele seguia dizendo que o app de antes estava na frente."""
    AS = _ax()
    candidatos = []
    try:
        from AppKit import NSWorkspace
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is not None:
            candidatos.append(int(app.processIdentifier()))
    except Exception:
        pass
    import Quartz as Q
    for w in Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements,
                                         Q.kCGNullWindowID) or []:
        pid = int(w.get("kCGWindowOwnerPID") or 0)
        if int(w.get("kCGWindowLayer", 1)) == 0 and pid and pid not in candidatos:
            candidatos.append(pid)
    for pid in candidatos:
        if _ler(AS.AXUIElementCreateApplication(pid), "AXFrontmost"):
            return pid
    return candidatos[0] if candidatos else 0


def pid_de(el) -> int:
    erro, pid = _ax().AXUIElementGetPid(el, None)
    return int(pid) if erro == 0 else 0


def janela_no_ponto(x: float, y: float):
    """A janela de outro programa debaixo do ponto (coordenadas globais), ou None."""
    AS = _ax()
    erro, el = AS.AXUIElementCopyElementAtPosition(AS.AXUIElementCreateSystemWide(), float(x), float(y), None)
    if erro != 0 or el is None:
        return None
    if pid_de(el) in (os.getpid(), os.getppid()):
        return None
    janela = _ler(el, "AXWindow")
    if janela is None and _ler(el, "AXRole") == "AXWindow":
        janela = el
    if janela is None or _ler(janela, "AXRole") != "AXWindow" \
            or _ler(janela, "AXSubrole") not in ("AXStandardWindow", None):
        return None
    return janela


def numero_de(el) -> int:
    return _numero(el)


def monitores() -> list[dict]:
    """Os monitores em coordenadas do Quartz: {rect, area, principal}. area é sem a barra de menus e o Dock."""
    from AppKit import NSScreen
    telas = list(NSScreen.screens() or [])
    if not telas:
        return []
    altura_principal = float(telas[0].frame().size.height)   # NSScreen tem y para cima a partir da principal

    def _virar(r) -> list[int]:
        x, y, w, h = float(r.origin.x), float(r.origin.y), float(r.size.width), float(r.size.height)
        topo = altura_principal - (y + h)
        return [round(x), round(topo), round(x + w), round(topo + h)]

    return [{"rect": _virar(t.frame()), "area": _virar(t.visibleFrame()), "principal": i == 0,
             "escala": float(t.backingScaleFactor())} for i, t in enumerate(telas)]


def monitor_do_ponto(x: float, y: float) -> dict | None:
    lista = monitores()
    for m in lista:
        r = m["rect"]
        if r[0] <= x < r[2] and r[1] <= y < r[3]:
            return m
    return lista[0] if lista else None
