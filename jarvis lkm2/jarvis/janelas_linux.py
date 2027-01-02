"""Janelas de outros programas no Linux, pelo X11 (EWMH, o combinado entre programas e gerenciadores de janela).

É o que janelas_windows.py e janelas_mac.py fazem nos outros sistemas: listar as janelas, ler e mudar posição e
tamanho, trazer para a frente, achar a que está debaixo de um ponto, fotografar e saber onde estão os monitores.

No Wayland nenhum programa vê nem move as janelas dos outros. Ali `disponivel()` é falso e `motivo()` diz por quê:
quem chama avisa a pessoa em vez de quebrar.

Coordenadas em pixels, origem no canto de cima à esquerda, y para baixo. Um retângulo é [esquerda, topo, direita,
baixo] e conta a moldura da janela, sem a sombra que alguns programas desenham em volta.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

_PELO_USUARIO = 2                       # nos pedidos ao gerenciador: quem pede fala pela pessoa, e ele não recusa o foco
_TIRAR, _POR = 0, 1
_ESTATICA = 10                          # StaticGravity: posição e tamanho são os da janela, sem a moldura
_MINIMIZADA = 3                         # IconicState
_MENOR = 60                             # janelas menores que isso (px) são ícones, balões e afins
_FORA = {"_NET_WM_WINDOW_TYPE_" + tipo for tipo in
         ("DESKTOP", "DOCK", "TOOLBAR", "MENU", "SPLASH", "DROPDOWN_MENU", "POPUP_MENU", "TOOLTIP", "NOTIFICATION", "COMBO", "DND")}

_trava = threading.RLock()              # uma ligação só com o X11, usada por uma thread de cada vez
_ligacao = None


# ---------------------------------------------------------------- a ligação
def no_wayland() -> bool:
    return os.environ.get("XDG_SESSION_TYPE", "").strip().lower() == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def _tela():
    global _ligacao
    if _ligacao is None:
        from Xlib.display import Display
        _ligacao = Display()
    return _ligacao


def disponivel() -> bool:
    if no_wayland():
        return False
    try:
        with _trava:
            return _ler(_tela().screen().root, "_NET_SUPPORTED") is not None
    except Exception:
        return False


def motivo() -> str:
    """Por que não dá para mexer nas janelas daqui, ou "" se dá."""
    if no_wayland():
        return ("Este Linux está usando o Wayland, que não deixa um programa ver nem mover as janelas dos outros. "
                "Se a tela de entrada do sistema oferecer a sessão X11 (ou Xorg), entre por ela. Os Ubuntu mais novos não têm essa opção.")
    return "" if disponivel() else "Não consegui falar com o gerenciador de janelas deste Linux."


# ---------------------------------------------------------------- leitura
def _ler(janela, nome: str):
    """O valor de uma propriedade, ou None se a janela não a tem."""
    from Xlib import X
    dado = janela.get_full_property(_tela().intern_atom(nome), X.AnyPropertyType)
    return None if dado is None else dado.value


def _nomes(janela, nome: str) -> set[str]:
    return {_tela().get_atom_name(atomo) for atomo in (_ler(janela, nome) or ()) if atomo}


def _objeto(numero: int):
    return _tela().create_resource_object("window", int(numero))


def _titulo(janela) -> str:
    for nome in ("_NET_WM_NAME", "WM_NAME"):
        valor = _ler(janela, nome)
        if valor:
            return valor.decode("utf-8", "replace") if isinstance(valor, bytes) else str(valor)
    return ""


def _margens(janela, nome: str) -> tuple[int, int, int, int]:
    """(esquerda, direita, cima, baixo)"""
    valor = _ler(janela, nome)
    return tuple(int(v) for v in valor[:4]) if valor is not None and len(valor) >= 4 else (0, 0, 0, 0)


def _miolo(janela) -> tuple[int, int, int, int]:
    """(x, y, largura, altura) da janela na tela, sem a moldura do gerenciador."""
    medida = janela.get_geometry()
    canto = medida.root.translate_coords(janela, 0, 0)
    return int(canto.x), int(canto.y), int(medida.width), int(medida.height)


def _retangulo(janela) -> list[int]:
    x, y, largura, altura = _miolo(janela)
    fora, sombra = _margens(janela, "_NET_FRAME_EXTENTS"), _margens(janela, "_GTK_FRAME_EXTENTS")
    return [x - fora[0] + sombra[0], y - fora[2] + sombra[2],
            x + largura + fora[1] - sombra[1], y + altura + fora[3] - sombra[3]]


def _estado(janela) -> str:
    estados = _nomes(janela, "_NET_WM_STATE")
    if "_NET_WM_STATE_HIDDEN" in estados:
        return "minimizada"
    if "_NET_WM_STATE_FULLSCREEN" in estados:
        return "tela_cheia"
    if {"_NET_WM_STATE_MAXIMIZED_VERT", "_NET_WM_STATE_MAXIMIZED_HORZ"} <= estados:
        return "maximizada"
    return "normal"


def _programa(pid: int) -> tuple[str, list[str]]:
    """(executável, argumentos) do processo. Vazio quando o sistema não deixa ver."""
    try:
        exe = os.readlink(f"/proc/{pid}/exe").removesuffix(" (deleted)")
        partes = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return "", []
    return exe, [parte.decode("utf-8", "replace") for parte in partes[1:] if parte]


def _ficha(janela) -> dict | None:
    """A janela como o resto do Jarvis a conhece, ou None se não é uma janela de trabalho."""
    if _nomes(janela, "_NET_WM_WINDOW_TYPE") & _FORA or "_NET_WM_STATE_SKIP_TASKBAR" in _nomes(janela, "_NET_WM_STATE"):
        return None
    dono = _ler(janela, "_NET_WM_PID")
    pid = int(dono[0]) if dono is not None and len(dono) else 0
    ret = _retangulo(janela)
    if ret[2] - ret[0] < _MENOR or ret[3] - ret[1] < _MENOR:
        return None
    classe, tipos = janela.get_wm_class() or ("", ""), _nomes(janela, "_NET_WM_WINDOW_TYPE")
    exe, args = _programa(pid) if pid else ("", [])
    return {"hwnd": int(janela.id), "titulo": _titulo(janela), "classe": classe[1], "app": classe[1] or Path(exe).name,
            "pid": pid, "exe": exe, "args": args, "estado": _estado(janela), "rect": ret,
            "dialogo": "_NET_WM_WINDOW_TYPE_DIALOG" in tipos}


def janelas(minimizadas: bool = True, nossas: bool = False) -> list[dict]:
    """As janelas de programa abertas, da que está na frente para a de trás. As do próprio Jarvis, só com `nossas`."""
    if not disponivel():
        return []
    achadas = []
    with _trava:
        raiz = _tela().screen().root
        numeros = _ler(raiz, "_NET_CLIENT_LIST_STACKING")
        if numeros is None:
            numeros = _ler(raiz, "_NET_CLIENT_LIST")
        for numero in reversed(list(numeros if numeros is not None else ())):
            try:
                ficha = _ficha(_objeto(numero))
            except Exception:
                continue                # fechou enquanto era lida
            if ficha and (nossas or ficha["pid"] != os.getpid()) and (minimizadas or ficha["estado"] != "minimizada"):
                achadas.append(ficha)
    return sorted(achadas, key=lambda j: j["estado"] == "minimizada")


def janela(hwnd: int) -> dict | None:
    """Uma janela pelo número, ou None se ela já fechou."""
    try:
        with _trava:
            return _ficha(_objeto(hwnd))
    except Exception:
        return None


def da_frente() -> dict | None:
    """A janela com o teclado, seja de quem for."""
    try:
        with _trava:
            numero = _ler(_tela().screen().root, "_NET_ACTIVE_WINDOW")
            return _ficha(_objeto(numero[0])) if numero is not None and len(numero) and numero[0] else None
    except Exception:
        return None


def no_ponto(x: int, y: int, nossas: bool = False) -> dict | None:
    """A janela que está à vista naquele ponto."""
    return next((j for j in janelas(minimizadas=False, nossas=nossas)
                 if j["rect"][0] <= x < j["rect"][2] and j["rect"][1] <= y < j["rect"][3]), None)


# ---------------------------------------------------------------- mudanças
def _pedir(janela, nome: str, *dados: int) -> None:
    """Pedido ao gerenciador de janelas. Ele atende quando quiser: quem precisa saber confere depois."""
    from Xlib import X
    from Xlib.protocol.event import ClientMessage
    tela = _tela()
    evento = ClientMessage(window=janela, client_type=tela.intern_atom(nome), data=(32, (list(dados) + [0] * 5)[:5]))
    tela.screen().root.send_event(evento, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
    tela.flush()


def _mudar_estado(janela, por: bool, *nomes: str) -> None:
    atomos = [_tela().intern_atom("_NET_WM_STATE_" + nome) for nome in nomes]
    _pedir(janela, "_NET_WM_STATE", _POR if por else _TIRAR, *(atomos + [0])[:2], _PELO_USUARIO)


def _fazer(hwnd: int, acao) -> bool:
    try:
        with _trava:
            acao(_objeto(hwnd))
            _tela().sync()
        return True
    except Exception as erro:
        print(f"[Janelas] o X11 recusou: {type(erro).__name__}")
        return False


def maximizar(hwnd: int, sim: bool = True) -> bool:
    return _fazer(hwnd, lambda j: _mudar_estado(j, sim, "MAXIMIZED_VERT", "MAXIMIZED_HORZ"))


def tela_cheia(hwnd: int, sim: bool = True) -> bool:
    return _fazer(hwnd, lambda j: _mudar_estado(j, sim, "FULLSCREEN"))


def minimizar(hwnd: int) -> bool:
    return _fazer(hwnd, lambda j: _pedir(j, "WM_CHANGE_STATE", _MINIMIZADA))


def ativar(hwnd: int) -> bool:
    """Para a frente, com o teclado nela. Tira do minimizado."""
    return _fazer(hwnd, lambda j: _pedir(j, "_NET_ACTIVE_WINDOW", _PELO_USUARIO))


def erguer(hwnd: int) -> bool:
    """Por cima das outras, sem tirar o teclado de onde está. O gerenciador do Xfce não sabe separar: lá o teclado vai junto."""
    from Xlib import X

    def acao(j):
        if "_NET_RESTACK_WINDOW" in _nomes(_tela().screen().root, "_NET_SUPPORTED"):
            _pedir(j, "_NET_RESTACK_WINDOW", _PELO_USUARIO, 0, X.Above)
        else:
            j.configure(stack_mode=X.Above)
    return _fazer(hwnd, acao)


def mover(hwnd: int, x: int, y: int) -> bool:
    def acao(j):
        fora, sombra = _margens(j, "_NET_FRAME_EXTENTS"), _margens(j, "_GTK_FRAME_EXTENTS")
        _pedir(j, "_NET_MOVERESIZE_WINDOW", _ESTATICA | 0b0011 << 8 | _PELO_USUARIO << 12,
               (int(x) + fora[0] - sombra[0]) & 0xFFFFFFFF, (int(y) + fora[2] - sombra[2]) & 0xFFFFFFFF)
    return _fazer(hwnd, acao)


def colocar(hwnd: int, rect: list[int]) -> bool:
    """Põe a janela no retângulo, contando a moldura. Maximizada ou em tela cheia, ela precisa sair disso antes."""
    def acao(j):
        fora, sombra = _margens(j, "_NET_FRAME_EXTENTS"), _margens(j, "_GTK_FRAME_EXTENTS")
        x, y = int(rect[0]) + fora[0] - sombra[0], int(rect[1]) + fora[2] - sombra[2]
        largura = int(rect[2]) - int(rect[0]) - fora[0] - fora[1] + sombra[0] + sombra[1]
        altura = int(rect[3]) - int(rect[1]) - fora[2] - fora[3] + sombra[2] + sombra[3]
        _pedir(j, "_NET_MOVERESIZE_WINDOW", _ESTATICA | 0b1111 << 8 | _PELO_USUARIO << 12,
               x & 0xFFFFFFFF, y & 0xFFFFFFFF, max(1, largura), max(1, altura))
    return _fazer(hwnd, acao)


# ---------------------------------------------------------------- mouse, monitores e foto
def cursor() -> tuple[int, int]:
    with _trava:
        lugar = _tela().screen().root.query_pointer()
    return int(lugar.root_x), int(lugar.root_y)


def monitores() -> list[dict]:
    """Os monitores ligados: {rect, util, principal}. `util` é sem as barras do sistema."""
    try:
        with _trava:
            raiz = _tela().screen().root
            from Xlib.ext import randr  # noqa: F401  (registra get_monitors na janela)
            telas = [([m.x, m.y, m.x + m.width_in_pixels, m.y + m.height_in_pixels], bool(m.primary))
                     for m in raiz.xrandr_get_monitors().monitors]
            area, mesa = _ler(raiz, "_NET_WORKAREA"), _ler(raiz, "_NET_CURRENT_DESKTOP")
    except Exception:
        return []
    comeco = 4 * int(mesa[0]) if mesa is not None and len(mesa) else 0
    livre = [int(v) for v in area[comeco:comeco + 4]] if area is not None and len(area) >= comeco + 4 else None
    saida = []
    for ret, principal in telas:
        util = list(ret)
        if livre:                       # a área livre é uma só para todos os monitores: vale o pedaço que cai neste
            util = [max(ret[0], livre[0]), max(ret[1], livre[1]),
                    min(ret[2], livre[0] + livre[2]), min(ret[3], livre[1] + livre[3])]
            if util[2] <= util[0] or util[3] <= util[1]:
                util = list(ret)
        saida.append({"rect": ret, "util": util, "principal": principal})
    return saida


def imagem(hwnd: int):
    """A janela como imagem PIL, mesmo com outra por cima (onde há compositor). None se o X11 não entregou."""
    from PIL import Image
    from Xlib import X
    try:
        with _trava:
            alvo = _objeto(hwnd)
            _, _, largura, altura = _miolo(alvo)
            crua = alvo.get_image(0, 0, largura, altura, X.ZPixmap, 0xFFFFFFFF)
            sombra = _margens(alvo, "_GTK_FRAME_EXTENTS")
        if crua.depth not in (24, 32):
            return None
        foto = Image.frombuffer("RGB", (largura, altura), crua.data, "raw", "BGRX", 0, 1)
    except Exception:
        return None
    return foto.crop((sombra[0], sombra[2], largura - sombra[1], altura - sombra[3]))
