"""As janelas abertas, para quem vai digitar, clicar ou trazer um programa para a frente.

Windows e Mac respondem quem está na frente, quem está debaixo de um ponto e qual foi a
última janela de trabalho. No Linux não há como saber: a resposta é None, e quem pergunta
segue sem essa conferência.

Uma janela é {id, pid, programa, titulo, minimizada}; as que estão à vista trazem também
`ret`, [esquerda, topo, direita, baixo], e no Windows a `classe`.
"""

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from functools import lru_cache
from pathlib import Path

from jarvis import janela_ativa, janela_ativa_mac, janelas_mac, janelas_windows, plataforma
from jarvis.ferramentas.controle_comum import Recusa, rodar

MINIMIZAR, RESTAURAR = 6, 9        # SW_MINIMIZE, SW_RESTORE
RAIZ = 2                   # GA_ROOT: do botão ou painel para a janela que o contém
# Vários aplicativos da Loja aparecem com este mesmo processo: o nome dele não diz qual é o programa.
_PROCESSO_GENERICO = "applicationframehost"
# Ao encaixar uma janela de um lado, o Windows 11 põe esta na frente, perguntando qual vai do outro. O Alt+Tab e a
# Visão de Tarefas são da mesma classe.
_ESCOLHA = "XamlExplorerHostIslandWindow"
# Entre uma janela e outra, esta fica na frente por um instante. Não é de ninguém.
_DE_PASSAGEM = "ForegroundStaging"
_ANDAM_NA_ESCOLHA = frozenset({"enter", "return", "esc", "escape", "tab", "up", "down", "left", "right"})


@lru_cache(maxsize=1)
def user32():
    """Cópia própria da biblioteca: tipos declarados na compartilhada valem para o programa inteiro."""
    u = ctypes.WinDLL("user32")
    janela, numero = wintypes.HWND, wintypes.DWORD
    for nome, entrada, saida in (
            ("GetForegroundWindow", [], janela),
            ("WindowFromPoint", [wintypes.POINT], janela),
            ("GetAncestor", [janela, wintypes.UINT], janela),
            ("GetWindowThreadProcessId", [janela, ctypes.POINTER(numero)], numero),
            ("GetWindowRect", [janela, ctypes.POINTER(wintypes.RECT)], wintypes.BOOL),
            ("GetWindowTextW", [janela, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
            ("GetClassNameW", [janela, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
            ("IsIconic", [janela], wintypes.BOOL),
            ("ShowWindow", [janela, ctypes.c_int], wintypes.BOOL),
            ("BringWindowToTop", [janela], wintypes.BOOL),
            ("SetForegroundWindow", [janela], wintypes.BOOL),
            ("AttachThreadInput", [numero, numero, wintypes.BOOL], wintypes.BOOL),
            ("mouse_event", [numero, numero, numero, numero, ctypes.c_size_t], None),
            ("SystemParametersInfoW", [wintypes.UINT, wintypes.UINT, wintypes.LPCWSTR, wintypes.UINT], wintypes.BOOL)):
        funcao = getattr(u, nome)
        funcao.argtypes, funcao.restype = entrada, saida
    return u


# ---------------------------------------------------------------- perguntas

def do_jarvis(janela: dict | None) -> bool:
    # No Mac, o Jarvis.app é o processo pai do Python.
    nossos = {os.getpid(), os.getppid()} if plataforma.MAC else {os.getpid()}
    return bool(janela) and janela["pid"] in nossos


def escolha_na_frente(janela: dict | None, teclas: tuple[str, ...] = ()) -> bool:
    """É a pergunta do Windows, e não um programa? As teclas que servem para respondê-la ficam com ela."""
    return bool(janela) and janela.get("classe") == _ESCOLHA and not (teclas and _ANDAM_NA_ESCOLHA.issuperset(teclas))


def frente() -> dict | None:
    """A janela que está na frente. Um programa do Mac sem janela aberta volta com id 0."""
    if plataforma.WINDOWS:
        return _frente_no_windows()
    if plataforma.MAC:
        pid = janelas_mac.pid_da_frente()
        dele = janela_ativa_mac.janelas(pid) if pid else []
        if dele:
            return _do_quartz(dele[0])
        return {"id": 0, "pid": pid, "programa": "", "titulo": "", "minimizada": False} if pid else None
    return None


def _frente_no_windows(espera: float = 0.5) -> dict | None:
    limite = time.monotonic() + espera
    while True:
        hwnd = user32().GetForegroundWindow()
        janela = _pelo_hwnd(hwnd) if hwnd else None
        if not janela or janela["classe"] != _DE_PASSAGEM or time.monotonic() >= limite:
            return janela
        time.sleep(0.03)


def anotar_trabalho() -> None:
    """Guarda a janela em que o Jarvis vai mexer: se o Windows puser a pergunta na frente, é para ela que se volta."""
    if plataforma.WINDOWS:
        janela_ativa.anotar()


def no_ponto(x: int, y: int) -> dict | None:
    """A janela que receberia um clique naquele ponto."""
    if plataforma.WINDOWS:
        hwnd = user32().WindowFromPoint(wintypes.POINT(x, y))
        raiz = user32().GetAncestor(hwnd, RAIZ) if hwnd else 0
        return _pelo_hwnd(raiz) if raiz else None
    if plataforma.MAC:
        for janela in map(_do_quartz, janela_ativa_mac.janelas()):
            esquerda, topo, direita, baixo = janela["ret"]
            if esquerda <= x < direita and topo <= y < baixo:
                return janela
    return None


def abertas() -> list[dict]:
    """As janelas dos outros programas, da que está na frente para a de trás."""
    if plataforma.MAC:
        return [{"id": j["hwnd"], "pid": j["pid"], "programa": j["app"], "titulo": j["titulo"],
                 "minimizada": j["estado"] == "minimizada"} for j in janelas_mac.janelas()]
    if plataforma.WINDOWS:
        return [{"id": j["hwnd"], "pid": j["pid"], "programa": _programa(j["exe"]), "titulo": j["titulo"],
                 "minimizada": j["estado"] == "minimizada"} for j in janelas_windows.janelas()]
    return _pelo_wmctrl()


def ultima_de_trabalho() -> dict | None:
    """Onde o usuário estava antes de vir para a janela do Jarvis."""
    if plataforma.LINUX:
        return None
    anotada = janela_ativa.ultima()
    if plataforma.WINDOWS:
        if anotada:
            return {"id": anotada["hwnd"], "pid": anotada["pid"], "programa": anotada.get("processo", ""),
                    "titulo": anotada.get("titulo", ""), "minimizada": False}
        # O Jarvis abriu por cima, e desde então ninguém mais veio para a frente: vale a que está logo atrás dele.
        return next((j for j in abertas() if not j["minimizada"]), None)
    # O número que janela_ativa dá à janela não vale em janelas_mac: a ligação entre os dois é o processo.
    outras = [j for j in abertas() if not j["minimizada"]]
    do_mesmo = [j for j in outras if j["pid"] == anotada.get("pid")]
    com_o_titulo = [j for j in do_mesmo if j["titulo"] == anotada.get("titulo")]
    return next(iter(com_o_titulo or do_mesmo or outras), None)


# ---------------------------------------------------------------- trazer para a frente

def trazer(janela: dict, espera: float = 0.5) -> bool | None:
    """Põe a janela na frente, com o teclado nela, e confere. None no Linux, onde só dá para pedir."""
    if plataforma.LINUX:
        return None if _trazer_no_linux(janela) else False
    if plataforma.WINDOWS:
        _trazer_no_windows(janela["id"])
    else:
        _trazer_no_mac(janela)
    if _chegou(janela, espera):
        return True
    if not plataforma.WINDOWS:
        return False
    # Há programa que o Windows não deixa vir assim. Ao sair de minimizado ele sempre vem.
    user32().ShowWindow(janela["id"], MINIMIZAR)
    _trazer_no_windows(janela["id"])
    return _chegou(janela, espera)


def _chegou(janela: dict, espera: float) -> bool:
    limite = time.monotonic() + espera
    while not _esta_na_frente(janela):
        if time.monotonic() >= limite:
            return False
        time.sleep(0.05)
    return True


def _esta_na_frente(janela: dict) -> bool:
    if plataforma.WINDOWS:
        return user32().GetForegroundWindow() == janela["id"]
    return janelas_mac.pid_da_frente() == janela["pid"]


def _trazer_no_windows(hwnd: int) -> None:
    """O Windows só deixa trocar quem divide a entrada com a janela da frente; um Alt antes fecharia menus."""
    u = user32()
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, RESTAURAR)
    atual = u.GetForegroundWindow()
    dona = u.GetWindowThreadProcessId(atual, None) if atual else 0
    esta = ctypes.windll.kernel32.GetCurrentThreadId()
    ligada = dona not in (0, esta) and u.AttachThreadInput(esta, dona, True)
    try:
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
    finally:
        if ligada:
            u.AttachThreadInput(esta, dona, False)


def _trazer_no_mac(janela: dict) -> None:
    alvo = janelas_mac.elemento(janela["id"])
    if alvo is None:
        return
    if janela["minimizada"]:
        janelas_mac.minimizar(alvo, False)
    janelas_mac.a_frente(alvo, ativar=True)


def _trazer_no_linux(janela: dict) -> bool:
    tentativas = (("wmctrl", ["-i", "-a", janela["id"]]), ("xdotool", ["windowactivate", janela["id"]]))
    return any(rodar([programa, *resto]) is not None for nome, resto in tentativas
               if (programa := plataforma.achar_programa(nome)))


# ---------------------------------------------------------------- cada sistema

def _do_quartz(j: dict) -> dict:
    return {"id": j["hwnd"], "pid": j["pid"], "programa": j["processo"], "titulo": j["titulo"], "minimizada": False,
            "ret": [j["x"], j["y"], j["x"] + j["largura"], j["y"] + j["altura"]]}


def _pelo_hwnd(hwnd: int) -> dict:
    u = user32()
    pid, ret, titulo = wintypes.DWORD(), wintypes.RECT(), ctypes.create_unicode_buffer(512)
    classe = ctypes.create_unicode_buffer(256)
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    u.GetWindowRect(hwnd, ctypes.byref(ret))
    u.GetWindowTextW(hwnd, titulo, 512)
    u.GetClassNameW(hwnd, classe, 256)
    try:
        import psutil
        processo = psutil.Process(pid.value).name()
    except Exception:
        processo = ""          # programa aberto como administrador não se deixa consultar
    return {"id": hwnd, "pid": pid.value, "programa": _programa(processo), "titulo": titulo.value,
            "minimizada": False, "ret": [ret.left, ret.top, ret.right, ret.bottom], "classe": classe.value}


def _programa(exe: str) -> str:
    nome = Path(exe.replace("\\", "/")).stem
    return "" if nome.lower() == _PROCESSO_GENERICO else nome


def _pelo_wmctrl() -> list[dict]:
    programa = plataforma.achar_programa("wmctrl")
    if not programa:
        raise Recusa("Para achar janelas no Linux falta instalar o programa wmctrl.")
    saida = rodar([programa, "-l", "-p", "-x"])
    if saida is None:
        raise Recusa("O sistema não informou quais janelas estão abertas.")
    achadas = []
    for linha in saida.splitlines():
        colunas = linha.split(None, 5)         # número, mesa, processo, classe, máquina e título
        if len(colunas) >= 5 and int(colunas[2]) != os.getpid():
            achadas.append({"id": colunas[0], "pid": int(colunas[2]), "programa": colunas[3].rpartition(".")[2],
                            "titulo": colunas[5] if len(colunas) == 6 else "", "minimizada": False})
    return achadas
