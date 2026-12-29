"""Comandos rápidos deste computador: som, brilho, tema, janelas, abas, teclas, texto, tela e energia.

Cada chamada faz uma coisa só. Quem entende a fala é o modelo da voz, que manda o nome da ação;
a frase livre só é olhada quando esse nome falta ou veio errado, e com regras fixas, sem IA.

A resposta só diz "feito" do que foi conferido. Tecla não tem como conferir: aí ela diz que o
comando foi enviado. Desligar, reiniciar e mexer no Wi-Fi esperam o clique da pessoa na tela.
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import re
import subprocess
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from jarvis import janelas_mac, parte, plataforma
from jarvis.ferramentas import controle_janelas as janelas
from jarvis.ferramentas import navegador_instalados
from jarvis.licenca import da_completa
from jarvis.nucleo import confirmacao, desfazer, entrada

PRAZO = 5.0                # segundos para qualquer comando do sistema
PRAZO_WIFI_WINDOWS = 10.0
PASSO = 10                 # pontos de volume ou de brilho por vez
FOLGA = 4                  # há saída de som e tela que só anda em degraus e para perto do pedido
MAX_RECARGAS = 10
RODA_PADRAO, RODA_MAXIMA = 500, 5000      # na escala do Windows, em que um dente da rodinha vale 120
MAX_TECLA_A_TECLA = 800    # caracteres; a 0,03 s cada um, mais que isso passaria do tempo de uma resposta

_SEM_TECLADO = "Não consigo usar o teclado automático neste computador agora."
_MOUSE_NO_CANTO = ("O mouse está no canto da tela, que é a trava de emergência do teclado automático. "
                   "Tire o mouse de lá e peça de novo.")
_SEM_ACESSIBILIDADE = ("Falta a permissão Acessibilidade para o Jarvis "
                       "(Ajustes do Sistema › Privacidade e Segurança).")
_SEM_AUTOMACAO = ("O Mac não deixou o Jarvis dar essa ordem ao sistema. Libere em Ajustes do Sistema › "
                  "Privacidade e Segurança › Automação: Jarvis, System Events.")
_CLIQUE_NA_JANELA = "A janela da frente é a do Jarvis. Clique na janela que você quer controlar e peça de novo."
_ESCOLHA_ABERTA = ("O Windows está mostrando as janelas para você escolher, e não consegui voltar para a sua. Escolha "
                   "uma, ou aperte Esc, e peça de novo.")
_SEM_BRILHO = "Este monitor não aceita ajuste de brilho pelo sistema."


class _Falha(RuntimeError):
    """A ação não aconteceu. O texto é a frase que a voz pode dizer."""


@dataclass(frozen=True)
class _Pedido:
    acao: str
    valor: str = ""
    enter: bool = False
    player: object = None


# ------------------------------------------------------- entender o pedido

_SINONIMOS = {
    "fullscreen": "full_screen", "play_pause": "pause_video", "reload": "refresh_page",
    "refresh_n": "reload_n", "reload_page_n": "reload_n", "screen_off": "sleep_display",
    "type": "type_text", "write": "type_text", "write_on_screen": "type_text",
}

# Estas nunca saem de um nome escrito errado: só do nome certo ou de uma expressão da lista abaixo.
_SO_COM_CERTEZA = {"close_app", "close_window", "close_tab", "cut", "type_text", "press_key",
                   "restart", "shutdown", "toggle_wifi"}

# (ação, valor que vai junto, jeitos de pedir). Escritos como se fala: _essencia iguala as variações.
_FALAS = (
    ("volume_set", "", "ajusta o volume | define o volume | set volume"),
    ("volume_up", "", "aumenta o volume | aumenta o som | mais alto | volume up | louder | turn up the volume | "
                      "turn the volume up | increase the volume"),
    ("volume_down", "", "abaixa o volume | abaixa o som | mais baixo | volume down | quieter | "
                        "turn down the volume | turn the volume down | lower the volume | decrease the volume"),
    ("mute", "", "muta | tira o som | desliga o som | no mudo | sem som | volume off | sound off"),
    ("unmute", "", "volta o som | volta com o som | liga o som | tira do mudo | tira o som do mudo | desmuta | "
                   "unmute | sound on"),
    ("toggle_mute", "", "liga ou desliga o som | toggle mute"),
    ("brightness_up", "", "aumenta o brilho | mais claro | mais brilho | brightness up | brighter | "
                          "increase the brightness | turn up the brightness"),
    ("brightness_down", "", "abaixa o brilho | mais escuro | menos brilho | brightness down | dimmer | "
                            "decrease the brightness | turn down the brightness"),
    ("dark_mode", "on", "modo escuro | tema escuro | liga o modo escuro | liga o tema escuro | desliga o modo claro | "
                        "dark mode | dark theme | turn on dark mode"),
    ("dark_mode", "off", "modo claro | tema claro | liga o modo claro | liga o tema claro | desliga o modo escuro | "
                         "tira o modo escuro | sai do modo escuro | light mode | light theme | turn off dark mode"),
    ("dark_mode", "", "troca o tema | liga ou desliga o modo escuro | toggle dark mode"),
    ("sleep_display", "", "apaga a tela | desliga a tela | apaga o monitor | desliga o monitor | "
                          "turn off the screen | turn the screen off"),
    ("lock_screen", "", "bloqueia a tela | bloqueia o computador | lock the screen | lock the computer"),
    ("screenshot", "", "tira um print | print da tela | tira uma captura | captura a tela | captura de tela | "
                       "take a screenshot"),
    ("close_window", "", "fecha a janela | fecha isso | fecha isto | close the window | close this"),
    ("close_app", "", "fecha o programa | encerra o programa | close the program | quit the program"),
    ("full_screen", "", "tela cheia | full screen"),
    ("maximize", "", "maximiza"),
    ("minimize", "", "minimiza"),
    ("snap_left", "", "janela na esquerda | janela para a esquerda | metade esquerda"),
    ("snap_right", "", "janela na direita | janela para a direita | metade direita"),
    ("switch_window", "", "troca de janela | troca a janela | próxima janela | switch windows"),
    ("show_desktop", "", "mostra a área de trabalho | mostra a mesa | show the desktop"),
    ("new_tab", "", "abre uma aba | abre outra aba | nova aba | open a tab"),
    ("close_tab", "", "fecha a aba | close the tab"),
    ("next_tab", "", "próxima aba | aba seguinte"),
    ("prev_tab", "", "aba anterior | previous tab"),
    ("go_back", "", "volta a página | página anterior | go back"),
    ("go_forward", "", "avança a página | go forward"),
    ("refresh_page", "", "atualiza a página | refresh the page | reload the page"),
    ("focus_search", "", "barra de endereço | address bar"),
    ("find_on_page", "", "procura na página | find on the page"),
    ("zoom_in", "", "aumenta o zoom | amplia a página"),
    ("zoom_out", "", "diminui o zoom"),
    ("zoom_reset", "", "zoom normal | reset the zoom"),
    ("scroll_up", "", "rola para cima | sobe a página"),
    ("scroll_down", "", "rola para baixo | desce a página"),
    ("scroll_top", "", "topo da página | começo da página | top of the page"),
    ("scroll_bottom", "", "fim da página | final da página | bottom of the page"),
    ("pause_video", "", "pausa o vídeo | continua o vídeo | play the video"),
    ("copy", "", "copia isso | copia a seleção | copy this"),
    ("cut", "", "recorta isso | recorta a seleção | cut this"),
    ("paste", "", "cola isso | cola aqui | paste here"),
    ("select_all", "", "seleciona tudo"),
    ("save", "", "salva o arquivo | salva o documento | save the file"),
    ("undo", "", "ctrl z | control z"),
    ("redo", "", "ctrl y | control y | refaz"),
    ("enter", "", "aperta enter | press enter"),
    ("escape", "", "aperta esc | press escape"),
    ("file_explorer", "", "explorador de arquivos | gerenciador de arquivos | abre o explorador | abre o finder"),
    ("open_settings", "", "abre as configurações | abre os ajustes | configurações do sistema | "
                          "ajustes do sistema | system settings"),
    ("task_manager", "", "gerenciador de tarefas | monitor de atividade | task manager | activity monitor"),
    ("open_run", "", "caixa executar | abre o executar | run dialog"),
    ("restart", "", "reinicia o computador | restart the computer | reboot the computer"),
    ("shutdown", "", "desliga o computador | shut down the computer | shutdown the computer | "
                     "turn off the computer | turn the computer off"),
    ("toggle_wifi", "on", "liga o wifi | liga a internet | wifi on | turn on the wifi"),
    ("toggle_wifi", "off", "desliga o wifi | desliga a internet | wifi off | turn off the wifi"),
    ("toggle_wifi", "", "liga ou desliga o wifi | liga ou desliga a internet | toggle wifi"),
)

_SEM_PESO = {"o", "a", "os", "as", "um", "uma", "esse", "essa", "este", "esta", "meu", "minha", "the", "an", "my"}

_MESMA_COISA = {variante: palavra for palavra, variantes in {
    "aumenta": "aumentar aumente sobe subir suba eleva elevar eleve",
    "abaixa": "abaixar abaixe baixa baixar baixe diminui diminuir diminua reduz reduzir reduza desce descer desca",
    "liga": "ligar ligue ativa ativar ative",
    "desliga": "desligar desligue desativa desativar desative",
    "muta": "mutar mute silencia silenciar silencie",
    "tira": "tirar tire", "volta": "voltar volte", "ajusta": "ajustar ajuste", "define": "definir defina",
    "troca": "trocar troque alterna alternar alterne", "apaga": "apagar apague",
    "bloqueia": "bloquear bloqueie tranca trancar tranque trava travar trave",
    "abre": "abrir abra", "fecha": "fechar feche", "encerra": "encerrar encerre", "mostra": "mostrar mostre",
    "maximiza": "maximizar maximize", "minimiza": "minimizar minimize", "captura": "capturar capture",
    "atualiza": "atualizar atualize recarrega recarregar recarregue", "rola": "rolar role",
    "avanca": "avancar avance", "amplia": "ampliar amplie", "procura": "procurar procure busca buscar busque",
    "pausa": "pausar pause", "continua": "continuar continue", "copia": "copiar copie", "cola": "colar cole",
    "recorta": "recortar recorte", "seleciona": "selecionar selecione", "salva": "salvar salve",
    "aperta": "apertar aperte", "refaz": "refazer refaca", "reinicia": "reiniciar reinicie",
    "computador": "computer pc mac maquina notebook laptop", "programa": "program aplicativo app application",
    "tela": "display screen", "para": "pra pro",
}.items() for variante in variantes.split()}

# Viram o pedido do avesso. "Desbloqueia a tela" também: o contrário não está na lista de ações.
_AVESSO = {"nao", "nunca", "jamais", "nem", "not", "never", "unlock", "desbloqueia", "desbloquear", "desbloqueie",
           "destranca", "destrancar", "destranque"}
_PERGUNTA = re.compile(
    r"\b(qual|quanto|quantos|sera|what|how)\b"
    r"|\b(esta|estao|ta|is|are)( \w+)? (ligad|desligad|ativ|desativ|mud[oa]\b|on\b|off\b|muted|enabled)"
    r"|\b(tema|modo|theme|mode)( \w+)? (esta|ta|is)\b")
_VOLUME = {"volume", "som", "sound"}
_DIRECOES = (("volume_up", {"aumenta", "increase", "raise", "up"}),
             ("volume_down", {"abaixa", "decrease", "lower", "reduce", "down"}))


def _texto(valor: object) -> str:
    return "" if valor is None else str(valor)


def _simples(texto: str) -> str:
    """Minúsculas e sem acento."""
    solto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in solto if unicodedata.category(c) != "Mn")


def _palavras(texto: str) -> list[str]:
    limpo = re.sub(r"n['’]t\b", " not", _simples(texto))
    limpo = re.sub(r"\bwi[\s-]?fi\b", "wifi", limpo.replace("_", " "))
    return re.findall(r"[a-z0-9]+", limpo)


def _essencia(palavras: list[str]) -> str:
    """'Abaixe o volume' e 'diminuir volume' viram a mesma frase."""
    return " ".join(_MESMA_COISA.get(p, p) for p in palavras if p not in _SEM_PESO)


_EXPRESSOES = {_essencia(_palavras(fala)): (acao, valor)
               for acao, valor, falas in _FALAS for fala in falas.split("|")}


def _entender(p: dict) -> tuple[str, str, list[str]]:
    """(ação, valor que a frase trouxe, sugestões). Sem ação, nada pode ser executado."""
    nome = re.sub(r"[\s-]+", "_", _texto(p.get("action")).strip().lower())
    if nome in _NOMES:
        return _NOMES[nome], "", []
    frases = [f for f in (_texto(p.get("action")), _texto(p.get("description"))) if f.strip()]
    for frase in frases:
        palavras = _palavras(frase)
        if _AVESSO & set(palavras) or _e_pergunta(frase, palavras):
            return "", "", []        # sugerir uma ação aqui seria convidar a fazer o que não foi pedido
        achado = _pelo_volume(palavras) or _pela_expressao(palavras) or _pelo_nome(palavras)
        if achado:
            return *achado, []
    return "", "", _parecidas(frases[0]) if frases else []


def _e_pergunta(frase: str, palavras: list[str]) -> bool:
    # Com acento de propósito: em "fecha esta janela?" a palavra é outra, e o pedido vale.
    return bool(_PERGUNTA.search(" ".join(palavras))
                or ("?" in frase and re.search(r"\b(está|estão|tá|is|are)\b", frase.lower())))


def _pelo_volume(palavras: list[str]) -> tuple[str, str] | None:
    """'Volume em 20' é um nível; 'abaixa o volume em 20' é quanto mudar."""
    essencia = _essencia(palavras)
    if not _VOLUME & set(palavras):
        return None
    achado = (re.search(r"\b(em|by|para|to|at) (\d{1,3})\b", essencia) or re.search(r"\b()(\d{1,3})\b", essencia))
    if not achado:
        return None
    if achado[1] in ("em", "by"):
        for acao, verbos in _DIRECOES:
            if verbos & set(essencia.split()):
                return acao, achado[2]
    return "volume_set", achado[2]


def _pela_expressao(palavras: list[str]) -> tuple[str, str] | None:
    frase = f" {_essencia(palavras)} "
    cabem = [e for e in _EXPRESSOES if f" {e} " in frase]
    return _EXPRESSOES[max(cabem, key=len)] if cabem else None


def _pelo_nome(palavras: list[str]) -> tuple[str, str] | None:
    """O nome da ação escrito com espaços ou com erro de grafia."""
    nome = "_".join(palavras)
    if nome in _NOMES:
        return _NOMES[nome], ""
    parecido = max(_NOMES, key=lambda n: _semelhanca(nome, n))
    acao = _NOMES[parecido]
    if _semelhanca(nome, parecido) < 0.72 or acao in _SO_COM_CERTEZA:
        return None
    # "screen_on" é quase "screen_off" no todo e o contrário na palavra que decide.
    partes = parecido.split("_")
    if len(partes) == len(palavras) and min(map(_semelhanca, palavras, partes)) < 0.5:
        return None
    return acao, ""


def _parecidas(frase: str) -> list[str]:
    nome, notas = "_".join(_palavras(frase)), {}
    for candidato, acao in _NOMES.items():
        notas[acao] = max(notas.get(acao, 0.0), _semelhanca(nome, candidato))
    return [a for a in sorted(notas, key=notas.get, reverse=True) if notas[a] >= 0.3][:5]


def _semelhanca(um: str, outro: str) -> float:
    return SequenceMatcher(None, um, outro).ratio()


def _numero(texto: str) -> int | None:
    achado = re.fullmatch(r"\s*([+-]?\d{1,9}(?:[.,]\d{1,9})?)\s*(?:%|por cento)?\s*", texto)
    return round(float(achado[1].replace(",", "."))) if achado else None


def _ligado(texto: str, sim: Sequence[str] = (), nao: Sequence[str] = ()) -> bool | None:
    """Ligar, desligar ou None, que é 'não disse'."""
    palavra = _simples(texto).strip()
    if palavra in ("on", "true", "1", "yes", "sim", "ligado", *sim):
        return True
    if palavra in ("off", "false", "0", "no", "nao", "desligado", *nao):
        return False
    return None


def _limitar(n: int, menor: int, maior: int) -> int:
    return max(menor, min(maior, n))


# --------------------------------------------------- comandos do sistema

def _rodar(*comando: str, prazo: float = PRAZO, recusa: str = "O sistema não aceitou esse comando.",
           demora: str = "O sistema demorou demais para responder.") -> str:
    """Roda sem shell e devolve o que o comando escreveu. Qualquer coisa fora do normal é _Falha."""
    # A saída é lida aqui, e num Linux em português ela viria traduzida.
    ambiente = {**os.environ, "LC_ALL": "C"} if plataforma.LINUX else None
    try:
        feito = subprocess.run(comando, capture_output=True, text=True, errors="replace", timeout=prazo,
                               stdin=subprocess.DEVNULL, env=ambiente, creationflags=plataforma.flags_sem_janela())
    except FileNotFoundError:
        raise _Falha(f"Falta o programa {comando[0]} neste computador.") from None
    except subprocess.TimeoutExpired:
        raise _Falha(demora) from None
    except OSError:
        raise _Falha(recusa) from None
    if feito.returncode != 0:
        raise _Falha(recusa)
    return feito.stdout or ""


def _system_events(ordem: str) -> str:
    # Na primeira vez o comando fica parado enquanto o macOS pergunta: demora e recusa têm o mesmo conserto.
    return _rodar("osascript", "-e", f'tell application "System Events" to {ordem}',
                  recusa=_SEM_AUTOMACAO, demora=_SEM_AUTOMACAO)


def _powershell(roteiro: str, **opcoes) -> str:
    """`roteiro` é sempre texto deste arquivo; de fora, só entram nele números já limitados."""
    return _rodar("powershell", "-NoProfile", "-NonInteractive", "-Command",
                  "$ErrorActionPreference = 'Stop'; " + roteiro, **opcoes)


def _instalados(comandos: Sequence[tuple[str, ...]], falta: str) -> list[tuple[str, ...]]:
    achados = [c for c in comandos if plataforma.achar_programa(c[0])]
    if not achados:
        raise _Falha(falta)
    return achados


def _esperar(condicao: Callable[[], bool], segundos: float, intervalo: float = 0.05) -> bool:
    for _ in range(round(segundos / intervalo)):
        if condicao():
            return True
        time.sleep(intervalo)
    return condicao()


# ---------------------------------------------------------- teclado e alvo

def _user32():
    """Uma cópia só nossa da user32: a de `ctypes.windll` é a mesma para todos os módulos."""
    from ctypes import wintypes as w
    u = ctypes.WinDLL("user32")  # type: ignore[attr-defined]
    u.GetForegroundWindow.restype = w.HWND
    u.ShowWindowAsync.argtypes = [w.HWND, ctypes.c_int]
    u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    u.IsWindow.argtypes = u.IsWindowVisible.argtypes = [w.HWND]
    u.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPCWSTR, w.UINT, w.UINT, ctypes.c_void_p]
    return u


def _garantir_alvo(*teclas: str) -> None:
    """Deixa na frente uma janela que não seja a do Jarvis, ou desiste antes de qualquer tecla."""
    if plataforma.WINDOWS:
        _alvo_no_windows(teclas)
    elif plataforma.MAC:
        _alvo_no_mac()
    elif confirmacao.titulo_pendente():
        # No Linux não dá para saber quem está na frente, e um Enter no aviso valeria como o clique da pessoa.
        raise _Falha("Há um pedido esperando o seu clique na janela do Jarvis. Responda a ele antes de eu usar "
                     "o teclado.")


def _alvo_no_windows(teclas: tuple[str, ...]) -> None:
    frente = janelas.frente()
    escolha = janelas.escolha_na_frente(frente, teclas)
    if frente and not escolha and not janelas.do_jarvis(frente):
        janelas.anotar_trabalho()
        return
    trabalho = janelas.ultima_de_trabalho()
    if trabalho is None or janelas.trazer(trabalho) is False:
        raise _Falha(_ESCOLHA_ABERTA if escolha else _CLIQUE_NA_JANELA)


def _alvo_no_mac() -> None:
    _exigir_acessibilidade()
    frente = janelas_mac.pid_da_frente()
    if frente and frente not in (os.getpid(), os.getppid()):
        return
    # O número que janela_ativa dá no Mac é o do Quartz, que janelas_mac não conhece: a lista vem daqui.
    janela = next(iter(janelas_mac.janelas(minimizadas=False)), None)
    elemento = janelas_mac.elemento(janela["hwnd"]) if janela else None
    if elemento is None:
        raise _Falha(_CLIQUE_NA_JANELA)
    janelas_mac.a_frente(elemento, ativar=True)
    if not _esperar(lambda: janelas_mac.pid_da_frente() == janela["pid"], 0.5):
        raise _Falha(_CLIQUE_NA_JANELA)


def _exigir_acessibilidade() -> None:
    if plataforma.MAC and not janelas_mac.pode_controlar():
        janelas_mac.pedir_acessibilidade()
        raise _Falha(_SEM_ACESSIBILIDADE)


def _teclado(*teclas: str, com_alvo: bool = True):
    """O teclado pronto e, com `com_alvo`, a janela certa na frente para essas teclas. Chame com a entrada.TRAVA na mão."""
    pg = entrada.preparar()
    if pg is None:
        raise _Falha(_SEM_TECLADO + (" No Linux ele precisa de uma sessão X11." if plataforma.LINUX else ""))
    _exigir_acessibilidade()
    if com_alvo:
        _garantir_alvo(*teclas)
    return pg


def _enviar(*teclas: str) -> None:
    if not entrada.atalho(*teclas):
        raise _Falha(_por_que_nao_foi())


def _por_que_nao_foi() -> str:
    """`entrada` só diz que nada foi enviado; o motivo que a pessoa consegue resolver é o mouse no canto."""
    try:
        pg = entrada.preparar()
        if tuple(pg.position()) in [tuple(canto) for canto in pg.FAILSAFE_POINTS]:
            return _MOUSE_NO_CANTO
    except Exception:
        pass
    return "O computador não aceitou o comando de teclado."


# (teclas no Windows e no Linux, teclas no Mac, o que o atalho faz)
_ATALHOS = {
    "close_app": (("alt", "f4"), ("command", "q"), "fechar o programa da frente"),
    "close_window": (("ctrl", "w"), ("command", "w"), "fechar a janela ou a aba da frente"),
    "full_screen": (("f11",), ("ctrl", "command", "f"), "entrar na tela cheia ou sair dela"),
    "switch_window": (("alt", "tab"), ("command", "tab"), "trocar de janela"),
    "show_desktop": (("win", "d"), ("fn", "f11"), "mostrar a área de trabalho"),
    "new_tab": (("ctrl", "t"), ("command", "t"), "abrir uma aba"),
    "close_tab": (("ctrl", "w"), ("command", "w"), "fechar a aba"),
    "next_tab": (("ctrl", "tab"), ("ctrl", "tab"), "ir para a próxima aba"),
    "prev_tab": (("ctrl", "shift", "tab"), ("ctrl", "shift", "tab"), "ir para a aba anterior"),
    "go_back": (("alt", "left"), ("command", "left"), "voltar uma página"),
    "go_forward": (("alt", "right"), ("command", "right"), "avançar uma página"),
    "refresh_page": (("f5",), ("command", "r"), "atualizar a página"),
    "focus_search": (("ctrl", "l"), ("command", "l"), "ir para a barra de endereço"),
    "find_on_page": (("ctrl", "f"), ("command", "f"), "procurar na página"),
    "zoom_in": (("ctrl", "="), ("command", "="), "ampliar a página"),
    "zoom_out": (("ctrl", "-"), ("command", "-"), "reduzir a página"),
    "zoom_reset": (("ctrl", "0"), ("command", "0"), "voltar a página ao tamanho normal"),
    "scroll_top": (("ctrl", "home"), ("command", "up"), "ir para o começo da página"),
    "scroll_bottom": (("ctrl", "end"), ("command", "down"), "ir para o fim da página"),
    "page_up": (("pageup",), ("pageup",), "subir uma tela"),
    "page_down": (("pagedown",), ("pagedown",), "descer uma tela"),
    "pause_video": (("space",), ("space",), "pausar ou continuar o vídeo"),
    "copy": (("ctrl", "c"), ("command", "c"), "copiar a seleção"),
    "cut": (("ctrl", "x"), ("command", "x"), "recortar a seleção"),
    "paste": (("ctrl", "v"), ("command", "v"), "colar"),
    "select_all": (("ctrl", "a"), ("command", "a"), "selecionar tudo"),
    "save": (("ctrl", "s"), ("command", "s"), "salvar"),
    "undo": (("ctrl", "z"), ("command", "z"), "desfazer no programa da frente"),
    "redo": (("ctrl", "y"), ("command", "shift", "z"), "refazer no programa da frente"),
    "enter": (("enter",), ("enter",), "apertar Enter"),
    "escape": (("esc",), ("esc",), "apertar Esc"),
}
# Trazer outra janela antes faria a troca voltar para o Jarvis.
_SEM_ALVO = {"switch_window", "show_desktop"}


def _teclas_de(acao: str) -> tuple[str, ...]:
    pc, mac, _ = _ATALHOS[acao]
    return mac if plataforma.MAC else pc


def _atalho(p: _Pedido) -> str:
    with entrada.TRAVA:
        teclas = _teclas_de(p.acao)
        _teclado(*teclas, com_alvo=p.acao not in _SEM_ALVO)
        _enviar(*teclas)
    return _feito(p, f"Enviei o comando para {_ATALHOS[p.acao][2]}.")


# No Windows, Ctrl+W só fecha onde há abas, e aí é ela que sai: o X levaria todas junto.
_COM_ABAS = {dados.windows.lower().removesuffix(".exe") for dados in navegador_instalados.CONHECIDOS.values()
             if dados.windows} | {"explorer", "notepad", "notepad++", "code", "cursor"}


def _fechar_janela(p: _Pedido) -> str:
    if not plataforma.WINDOWS:
        return _atalho(p)
    with entrada.TRAVA:
        _garantir_alvo()
        janela = janelas.frente()
        if not janela:
            raise _Falha("Não há nenhuma janela na frente para fechar.")
        if janela.get("programa", "").lower() in _COM_ABAS:
            return _atalho(p)
        u, numero = _user32(), janela["id"]
        # WM_CLOSE é o mesmo que clicar no X: o programa ainda pode perguntar se é para salvar.
        if not u.PostMessageW(numero, 0x0010, 0, 0):
            raise _Falha("O Windows não deixou fechar essa janela. O programa pode estar aberto como administrador.")
    if _esperar(lambda: not u.IsWindow(numero) or not u.IsWindowVisible(numero), 1.5):
        return _feito(p, "Fechei a janela da frente.")
    return _feito(p, "Mandei fechar a janela da frente, mas ela continua aberta. Ela pode estar perguntando se é para "
                     "salvar.")


def _recarregar(p: _Pedido) -> str:
    vezes = _limitar(_numero(p.valor) or 1, 1, MAX_RECARGAS)
    with entrada.TRAVA:
        for vez in range(vezes):
            if vez:
                time.sleep(0.8)
            _teclado()          # de novo a cada vez: nesse meio tempo a janela da frente pode ter mudado
            _enviar(*_teclas_de("refresh_page"))
    return _feito(p, f"Enviei o comando para atualizar a página {_n(vezes, 'vez', 'vezes')}.")


def _rolar(p: _Pedido) -> str:
    pedido = _numero(p.valor)
    roda = RODA_PADRAO if pedido is None else min(abs(pedido), RODA_MAXIMA)
    # Cada sistema conta a rodinha de um jeito: o Mac em linhas e o Linux em cliques.
    quanto = max(1, round(roda / (40 if plataforma.MAC else 100 if plataforma.LINUX else 1)))
    with entrada.TRAVA:
        pg = _teclado()
        try:
            pg.scroll(quanto if p.acao == "scroll_up" else -quanto)
        except Exception:
            raise _Falha(_por_que_nao_foi()) from None
    return _feito(p, f"Enviei a rolagem para {'cima' if p.acao == 'scroll_up' else 'baixo'}.")


# ----------------------------------------------------------- texto e tecla

_APELIDOS = {
    "espaco": "space", "apagar": "backspace", "seta para cima": "up", "seta para baixo": "down",
    "seta para esquerda": "left", "seta para a esquerda": "left", "seta para direita": "right",
    "seta para a direita": "right",
}


def _digitar(p: _Pedido) -> str:
    texto = p.valor.strip()
    if not texto:
        raise _Falha("Diga o texto que devo digitar.")
    with entrada.TRAVA:
        pg = _teclado()
        if _area_de_transferencia():
            enviado = entrada.colar(texto)
        elif texto.isascii() and len(texto) <= MAX_TECLA_A_TECLA:
            enviado = _tecla_a_tecla(pg, texto)
        else:
            raise _Falha("Falta o programa da área de transferência (no Linux, o xclip). Sem ele só consigo "
                         "digitar textos curtos e sem acento.")
        if not enviado:
            raise _Falha(_por_que_nao_foi())
        if p.enter:
            time.sleep(0.1)
            try:
                _enviar("enter")
            except _Falha as erro:
                raise _Falha(f"O texto foi enviado, mas o Enter não. {erro}") from None
    return _feito(p, f"Enviei {_n(len(texto), 'caractere', 'caracteres')} para a janela da frente"
                     + (" e apertei Enter." if p.enter else "."))


def _area_de_transferencia() -> bool:
    try:
        import pyperclip
        pyperclip.paste()
        return True
    except Exception:
        return False


def _tecla_a_tecla(pg, texto: str) -> bool:
    try:
        pg.write(texto, interval=0.03)
        return True
    except Exception:
        return False


def _apertar(p: _Pedido) -> str:
    pedida = " ".join(_simples(p.valor).split())
    if not pedida:
        raise _Falha("Diga qual tecla devo apertar.")
    if "+" in pedida and len(pedida) > 1:
        raise _Falha("Aqui só dá para apertar uma tecla por vez. " + (
            "Para uma combinação, use computer_control com action hotkey." if parte("ferramentas.controle_pc")
            else da_completa("Apertar uma combinação de teclas")))
    tecla = _APELIDOS.get(pedida, pedida)
    with entrada.TRAVA:
        pg = _teclado(com_alvo=False)
        if not pg.isValidKey(tecla):
            raise _Falha("Essa tecla não existe neste computador.")
        _garantir_alvo(tecla)
        _enviar(tecla)
    return _feito(p, "Enviei a tecla para a janela da frente.")


# --------------------------------------------------------------------- som

@dataclass(frozen=True)
class _Som:
    nivel: int
    mudo: bool


def _volume(p: _Pedido) -> str:
    numero = _numero(p.valor)
    if p.acao == "volume_set" and numero is None:
        raise _Falha("Diga o nível do volume, de 0 a 100.")
    antes = _ler_som()
    if p.acao == "volume_set":
        nivel = _limitar(numero, 0, 100)
    else:
        nivel = PASSO if numero is None else _limitar(abs(numero), 1, 100)
    if antes is None:
        return _som_sem_leitura(p, nivel)
    if p.acao == "volume_set":
        alvo, parado = _Som(nivel, antes.mudo and nivel == 0), f"O volume já estava em {nivel}%."
    elif p.acao == "volume_up":
        # No Linux o nível pode já passar de 100: aumentar não pode acabar abaixando.
        alvo = _Som(max(antes.nivel, min(100, antes.nivel + nivel)), False)
        parado = "O volume já está no máximo."
    else:
        alvo = _Som(_limitar(antes.nivel - nivel, 0, 100), antes.mudo)
        parado = "O volume já está no mínimo."
    if alvo == antes:
        return _feito(p, parado, valor=min(100, antes.nivel))
    return _mudar_som(p, antes, alvo)


def _mudo(p: _Pedido) -> str:
    antes = _ler_som()
    if antes is None:
        return _som_sem_leitura(p)
    mudo = not antes.mudo if p.acao == "toggle_mute" else p.acao == "mute"
    if mudo == antes.mudo:
        return _feito(p, "O som já estava mudo." if mudo else "O som já estava ligado.", valor=min(100, antes.nivel))
    return _mudar_som(p, antes, _Som(antes.nivel, mudo))


def _mudar_som(p: _Pedido, antes: _Som, alvo: _Som) -> str:
    _gravar_som(alvo.nivel if alvo.nivel != antes.nivel else None, alvo.mudo)
    depois = _ler_som() or alvo
    if depois == antes or not _som_chegou(alvo, depois):
        raise _Falha("A saída de som atual não aceitou a mudança.")
    if depois.nivel != antes.nivel:
        rotulo = f"volume de {antes.nivel}% para {depois.nivel}%"
    else:
        rotulo = "som no mudo" if depois.mudo else "som fora do mudo"
    desfazer.registrar(rotulo, lambda: _restaurar_som(antes))
    if depois.mudo:
        detalhe = f"Volume em {depois.nivel}%, com o som ainda mudo." if antes.mudo else "O som ficou mudo."
    else:
        detalhe = ("O som voltou. " if antes.mudo else "") + f"Volume em {depois.nivel}%."
    return _feito(p, detalhe, valor=min(100, depois.nivel))


def _restaurar_som(antes: _Som) -> str:
    _gravar_som(antes.nivel, antes.mudo)
    agora = _ler_som()
    if agora is None or not _som_chegou(antes, agora):
        raise _Falha(f"A saída de som não aceitou voltar para {antes.nivel}%.")
    return f"O volume voltou para {antes.nivel}%" + (", no mudo." if antes.mudo else ".")


def _som_chegou(alvo: _Som, lido: _Som) -> bool:
    # Em volume zero, há aparelho que se declara mudo sozinho.
    return abs(alvo.nivel - lido.nivel) <= FOLGA and (alvo.mudo == lido.mudo or alvo.nivel == 0)


def _ler_som() -> _Som | None:
    """O nível e o mudo de agora. None no Windows e no Linux quando não há leitura; no Mac, é falha."""
    if plataforma.WINDOWS:
        return _com_volume_do_windows(
            lambda v: _Som(round(v.GetMasterVolumeLevelScalar() * 100), bool(v.GetMute())))
    if plataforma.MAC:
        lido = _rodar("osascript", "-e", "get volume settings", recusa="O Mac não informou o volume.")
        nivel = re.search(r"output volume:(\d+)", lido)
        if not nivel:
            raise _Falha("A saída de som atual não tem volume ajustável pelo computador, como acontece com HDMI.")
        return _Som(int(nivel[1]), "output muted:true" in lido)
    try:
        nivel = re.search(r"(\d+)%", _pactl("get-sink-volume"))
        mudo = _pactl("get-sink-mute")
    except _Falha:
        return None
    return _Som(int(nivel[1]), "yes" in mudo) if nivel else None


def _gravar_som(nivel: int | None, mudo: bool) -> None:
    """`nivel` None não mexe no nível. O mudo vai sempre: no Mac, mudar o nível pode tirar o som do mudo."""
    if plataforma.WINDOWS:
        def gravar(volume) -> bool:
            if nivel is not None:
                volume.SetMasterVolumeLevelScalar(nivel / 100, None)
            volume.SetMute(int(mudo), None)
            return True
        if not _com_volume_do_windows(gravar):
            raise _Falha("O Windows não deixou mexer no volume agora.")
    elif plataforma.MAC:
        ordens = [f"set volume output volume {nivel}"] if nivel is not None else []
        ordens.append(f"set volume output muted {str(mudo).lower()}")
        _rodar("osascript", *(parte for ordem in ordens for parte in ("-e", ordem)),
               recusa="O Mac não aceitou a mudança de volume.")
    else:
        if nivel is not None:
            _pactl("set-sink-volume", f"{nivel}%")
        _pactl("set-sink-mute", str(int(mudo)))


def _som_sem_leitura(p: _Pedido, nivel: int = 0) -> str:
    """Windows e Linux sem o estado do som: vai o que der para fazer às cegas, sem conferir nem desfazer."""
    sobe, desce = p.acao == "volume_up", p.acao == "volume_down"
    if plataforma.WINDOWS:
        tecla = {"volume_up": "volumeup", "volume_down": "volumedown", "toggle_mute": "volumemute"}.get(p.acao)
        if not tecla:
            raise _Falha("O Windows não deixou mexer no volume agora.")
        toques = math.ceil(nivel / 2) if sobe or desce else 1       # cada toque da tecla vale 2 pontos
        with entrada.TRAVA:
            pg = _teclado(com_alvo=False)
            try:
                pg.press(tecla, presses=toques)
            except Exception:
                raise _Falha(_por_que_nao_foi()) from None
    elif sobe or desce:
        _pactl("set-sink-volume", f"{'+' if sobe else '-'}{nivel}%")
        if sobe:
            _pactl("set-sink-mute", "0")
    elif p.acao == "volume_set":
        _pactl("set-sink-volume", f"{nivel}%")
        if nivel:
            _pactl("set-sink-mute", "0")
    else:
        _pactl("set-sink-mute", {"mute": "1", "unmute": "0"}.get(p.acao, "toggle"))
    return _feito(p, "Enviei o comando de som, mas o computador não informou o nível em que ficou.")


def _pactl(ordem: str, *resto: str) -> str:
    return _rodar("pactl", ordem, "@DEFAULT_SINK@", *resto, recusa="O Linux não aceitou a mudança de volume.")


def _com_volume_do_windows(usar: Callable):
    """O que `usar(volume)` devolver, ou None se o Windows não entregou o controle de volume."""
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    except Exception:
        return None
    try:
        comtypes.CoInitialize()
        ligado = True
    except OSError:
        ligado = False         # esta thread já usa o COM de outro modo, que também serve
    try:
        aparelho = AudioUtilities.GetSpeakers()
        # A biblioteca nova entrega o volume pronto; a antiga, só o aparelho, para ativar.
        volume = getattr(aparelho, "EndpointVolume", None)
        if volume is None:
            volume = aparelho.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(
                IAudioEndpointVolume)
        return usar(volume)
    except Exception:
        return None
    finally:
        aparelho = volume = None        # soltar um objeto COM depois do CoUninitialize derruba o processo
        if ligado:
            comtypes.CoUninitialize()


# ------------------------------------------------------------ brilho e tela

@dataclass(frozen=True)
class _Brilho:
    """Um jeito de ler e gravar o brilho: um número de 0 a 100 por monitor."""
    ler: Callable[[], list[int]]
    gravar: Callable[[list[int]], object]
    minimo: int = 0


def _brilho(p: _Pedido) -> str:
    sobe = p.acao == "brightness_up"
    aviso = " O brilho anda um passo por vez, sem nível exato." if _numero(p.valor) is not None else ""
    if plataforma.MAC:
        _exigir_acessibilidade()
        _system_events(f"key code {144 if sobe else 145}")
        return _feito(p, f"Enviei a tecla de {'aumentar' if sobe else 'diminuir'} o brilho.{aviso}")
    meio, antes = _brilho_de_agora()
    if sobe:
        alvo = [min(100, n + PASSO) for n in antes]
    else:
        alvo = [max(min(n, meio.minimo), n - PASSO) for n in antes]
    if alvo == antes:
        return _feito(p, f"O brilho já está no {'máximo' if sobe else 'mínimo'}.{aviso}", valor=antes[0])
    meio.gravar(alvo)
    depois = meio.ler()
    if depois == antes:
        raise _Falha(_SEM_BRILHO)
    desfazer.registrar(f"brilho de {_porcentos(antes)} para {_porcentos(depois)}",
                       lambda: _restaurar_brilho(meio, antes))
    return _feito(p, f"Brilho em {_porcentos(depois)}.{aviso}", valor=depois[0])


def _restaurar_brilho(meio: _Brilho, antes: list[int]) -> str:
    meio.gravar(antes)
    agora = meio.ler()
    if len(agora) != len(antes) or any(abs(a - b) > FOLGA for a, b in zip(agora, antes)):
        raise _Falha(f"O monitor não aceitou voltar o brilho para {_porcentos(antes)}.")
    return f"O brilho voltou para {_porcentos(antes)}."


def _brilho_de_agora() -> tuple[_Brilho, list[int]]:
    """O primeiro meio que consegue ler o brilho, com o que ele leu."""
    if plataforma.WINDOWS:
        return _BRILHO_WINDOWS, _BRILHO_WINDOWS.ler()
    falha = _Falha("Falta o programa brightnessctl para mexer no brilho no Linux.")
    for programa, meio in _BRILHO_LINUX.items():
        if plataforma.achar_programa(programa):
            try:
                return meio, meio.ler()
            except _Falha as erro:
                falha = erro
    raise falha


def _ler_brilho_windows() -> list[int]:
    lido = _powershell("Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | "
                       "Sort-Object InstanceName | ForEach-Object { $_.CurrentBrightness }", recusa=_SEM_BRILHO)
    niveis = [int(n) for n in lido.split() if n.isdigit()]
    if not niveis:
        raise _Falha(_SEM_BRILHO)
    return niveis


def _gravar_brilho_windows(niveis: list[int]) -> None:
    # Os dois lados ordenam os monitores pelo mesmo nome, então a posição na lista basta para achar cada um.
    _powershell("$telas = @(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
                f"Sort-Object InstanceName); $niveis = @({','.join(str(int(n)) for n in niveis)}); "
                "if ($telas.Count -ne $niveis.Count) { exit 1 }; "
                "for ($i = 0; $i -lt $telas.Count; $i++) { Invoke-CimMethod -InputObject $telas[$i] "
                "-MethodName WmiSetBrightness -Arguments @{Timeout = [uint32]0; Brightness = [byte]$niveis[$i]} "
                "| Out-Null }; Start-Sleep -Milliseconds 200", recusa=_SEM_BRILHO)


def _ler_brightnessctl() -> list[int]:
    # Sem -c, num computador sem tela embutida ele pegaria a luz do teclado.
    nivel = re.search(r"(\d+)%", _rodar("brightnessctl", "-c", "backlight", "-m", "info", recusa=_SEM_BRILHO))
    if not nivel:
        raise _Falha(_SEM_BRILHO)
    return [int(nivel[1])]


def _monitor_do_xrandr() -> tuple[str, int]:
    """(nome, brilho) do monitor principal, ou do primeiro ligado."""
    blocos = [b for b in re.split(r"^(?=\S)", _rodar("xrandr", "--verbose"), flags=re.MULTILINE)
              if " connected" in b.split("\n", 1)[0] and "Brightness:" in b]
    if not blocos:
        raise _Falha(_SEM_BRILHO)
    bloco = next((b for b in blocos if " connected primary" in b), blocos[0])
    nivel = re.search(r"Brightness:\s*(\d+(?:\.\d+)?)", bloco)
    if not nivel:
        raise _Falha(_SEM_BRILHO)
    return bloco.split()[0], round(float(nivel[1]) * 100)


_BRILHO_WINDOWS = _Brilho(_ler_brilho_windows, _gravar_brilho_windows)
_BRILHO_LINUX = {
    "brightnessctl": _Brilho(_ler_brightnessctl, lambda niveis: _rodar(
        "brightnessctl", "-c", "backlight", "set", f"{niveis[0]}%", recusa=_SEM_BRILHO)),
    # Este só escurece a imagem: em zero a tela fica preta.
    "xrandr": _Brilho(lambda: [_monitor_do_xrandr()[1]], lambda niveis: _rodar(
        "xrandr", "--output", _monitor_do_xrandr()[0], "--brightness", f"{niveis[0] / 100:.2f}",
        recusa=_SEM_BRILHO), minimo=10),
}


def _apagar_tela(p: _Pedido) -> str:
    if plataforma.WINDOWS:
        # WM_SYSCOMMAND, SC_MONITORPOWER, 2 = desligar. Post não espera a resposta de cada janela.
        if not _user32().PostMessageW(0xFFFF, 0x0112, 0xF170, 2):
            raise _Falha("O Windows não aceitou apagar a tela.")
    elif plataforma.MAC:
        _rodar("pmset", "displaysleepnow", recusa="O Mac não aceitou apagar a tela.")
    else:
        _rodar("xset", "dpms", "force", "off", recusa="O Linux não aceitou apagar a tela.")
    return _feito(p, "Mandei apagar a tela. Ela volta com o mouse ou o teclado.")


# -------------------------------------------------------------------- tema

_CHAVE_DO_TEMA = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_VALORES_DO_TEMA = ("AppsUseLightTheme", "SystemUsesLightTheme")
_TEMA_LINUX = ("org.gnome.desktop.interface", "color-scheme")


def _tema(p: _Pedido) -> str:
    antes = _ler_tema()
    pedido = _ligado(p.valor, sim=("dark", "escuro"), nao=("light", "claro"))
    escuro = not _e_escuro(antes) if pedido is None else pedido
    if escuro == _e_escuro(antes):
        return _feito(p, f"O tema já estava {_cor(escuro)}.")
    if plataforma.WINDOWS:
        alvo = (0, 0) if escuro else (1, 1)
    elif plataforma.MAC:
        alvo = escuro
    else:
        alvo = "prefer-dark" if escuro else "default"
    _gravar_tema(alvo)
    if _e_escuro(_ler_tema()) != escuro:
        raise _Falha("O computador não aceitou a troca do tema.")
    desfazer.registrar(f"tema de {_cor(not escuro)} para {_cor(escuro)}", lambda: _restaurar_tema(antes))
    return _feito(p, f"O tema agora está {_cor(escuro)}.")


def _restaurar_tema(antes) -> str:
    _gravar_tema(antes)
    if _ler_tema() != antes:
        raise _Falha(f"O computador não aceitou voltar para o tema {_cor(_e_escuro(antes))}.")
    return f"O tema {_cor(_e_escuro(antes))} está de volta."


def _ler_tema():
    """O estado como o sistema guarda: (aplicativos, sistema) no Windows, bool no Mac, texto no Linux."""
    if plataforma.WINDOWS:
        import winreg
        return tuple(_valor_do_tema(winreg, nome) for nome in _VALORES_DO_TEMA)
    if plataforma.MAC:
        return "true" in _system_events("tell appearance preferences to get dark mode")
    return _rodar("gsettings", "get", *_TEMA_LINUX,
                  recusa="Este Linux não tem o ajuste de tema escuro do GNOME.").strip().strip("'")


def _valor_do_tema(winreg, nome: str) -> int:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CHAVE_DO_TEMA) as chave:
            return int(winreg.QueryValueEx(chave, nome)[0])
    except (OSError, TypeError, ValueError):
        return 1                # nunca escolhido vale como claro


def _e_escuro(tema) -> bool:
    if plataforma.WINDOWS:
        return tema[0] == 0
    return tema if plataforma.MAC else tema == "prefer-dark"


def _gravar_tema(tema) -> None:
    recusa = "O computador não aceitou a troca do tema."
    if plataforma.WINDOWS:
        import winreg
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _CHAVE_DO_TEMA, 0, winreg.KEY_SET_VALUE) as chave:
                for nome, valor in zip(_VALORES_DO_TEMA, tema):
                    winreg.SetValueEx(chave, nome, 0, winreg.REG_DWORD, valor)
        except OSError:
            raise _Falha(recusa) from None
        # WM_SETTINGCHANGE para todas as janelas; 2 = não esperar por quem está travado.
        _user32().SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 2, 100, None)
    elif plataforma.MAC:
        _system_events(f"tell appearance preferences to set dark mode to {str(tema).lower()}")
    else:
        _rodar("gsettings", "set", *_TEMA_LINUX, tema, recusa=recusa)


def _cor(escuro: bool) -> str:
    return "escuro" if escuro else "claro"


# ------------------------------------------------------- bloqueio e captura

def _trancar(p: _Pedido) -> str:
    if plataforma.WINDOWS:
        if not _user32().LockWorkStation():
            raise _Falha("O Windows não aceitou bloquear a tela.")
    elif plataforma.MAC:
        try:
            # Os dois modificadores na mesma ordem: um Command+Q solto fecharia o programa da frente.
            _exigir_acessibilidade()
            _system_events('keystroke "q" using {control down, command down}')
        except _Falha as erro:
            _rodar("pmset", "displaysleepnow", recusa=str(erro))
            raise _Falha("Não consegui bloquear o Mac, então só apaguei a tela. Ela só tranca se o Mac estiver "
                         f"configurado para pedir senha ao acordar. {erro}") from None
    else:
        _o_que_der_certo([("loginctl", "lock-session"), ("xdg-screensaver", "lock"),
                          ("gnome-screensaver-command", "--lock")],
                         falta="Falta um programa para bloquear a tela, como o xdg-screensaver.",
                         recusa="O Linux não aceitou bloquear a tela.")
    return _feito(p, "Mandei bloquear a tela.")


def _capturar(p: _Pedido) -> str:
    if plataforma.LINUX:
        arquivo = _pasta_de_imagens() / f"captura-{time.strftime('%Y-%m-%d-%H%M%S')}.png"
        _o_que_der_certo([("gnome-screenshot", "-f", str(arquivo)), ("scrot", str(arquivo)),
                          ("import", "-window", "root", str(arquivo))],
                         falta="Falta um programa de captura. Instale o gnome-screenshot ou o scrot.",
                         recusa="O Linux não conseguiu salvar a captura.", conferir=arquivo.is_file)
        return _feito(p, f"Captura salva em {arquivo}.")
    if plataforma.MAC:
        teclas, detalhe = ("command", "shift", "3"), ("Enviei o atalho de captura. O Mac salva a imagem na pasta de "
                                                      "capturas dele, que de fábrica é a Mesa.")
    else:
        teclas, detalhe = ("win", "shift", "s"), "Enviei o comando do recorte de tela. Falta você escolher a área."
    with entrada.TRAVA:
        _teclado(com_alvo=False)
        _enviar(*teclas)
    return _feito(p, detalhe)


def _pasta_de_imagens() -> Path:
    casa = Path.home()
    return next((casa / nome for nome in ("Imagens", "Pictures") if (casa / nome).is_dir()), casa)


def _o_que_der_certo(comandos: Sequence[tuple[str, ...]], falta: str, recusa: str,
                     conferir: Callable[[], bool] = lambda: True) -> None:
    for comando in _instalados(comandos, falta):
        try:
            _rodar(*comando)
        except _Falha:
            continue
        if conferir():
            return
    raise _Falha(recusa)


# ---------------------------------------------------------- lugar da janela

def _arrumar_janela(p: _Pedido) -> str:
    """maximize, minimize, snap_left e snap_right."""
    with entrada.TRAVA:
        if plataforma.MAC:
            _garantir_alvo()
            _arrumar_no_mac(p.acao)
        elif plataforma.WINDOWS:
            _arrumar_no_windows(p.acao)
        else:
            _arrumar_no_linux(p.acao)
    return _feito(p, {"maximize": "Mandei maximizar a janela da frente.",
                      "minimize": "Mandei minimizar a janela da frente.",
                      "snap_left": "Mandei a janela da frente para a metade esquerda.",
                      "snap_right": "Mandei a janela da frente para a metade direita."}[p.acao])


def _arrumar_no_windows(acao: str) -> None:
    if acao in ("snap_left", "snap_right"):
        _teclado()
        # Já encaixada de um lado, a janela só iria para o meio, ou para o outro monitor: antes ela volta ao normal.
        u = _user32()
        u.ShowWindowAsync(u.GetForegroundWindow(), 9)       # SW_RESTORE
        time.sleep(0.3)
        _enviar("win", "left" if acao == "snap_left" else "right")
        return
    _garantir_alvo()
    u = _user32()
    u.ShowWindowAsync(u.GetForegroundWindow(), 3 if acao == "maximize" else 6)    # SW_MAXIMIZE, SW_MINIMIZE


def _arrumar_no_mac(acao: str) -> None:
    frente = janelas_mac.pid_da_frente()
    janela = next((j for j in janelas_mac.janelas(minimizadas=False) if j["pid"] == frente), None)
    elemento = janelas_mac.elemento(janela["hwnd"]) if janela else None
    if elemento is None:
        raise _Falha("O programa da frente não tem uma janela para arrumar.")
    if janela["estado"] == "tela_cheia":
        raise _Falha("A janela está em tela cheia. Peça para sair da tela cheia primeiro.")
    if acao == "minimize":
        if not janelas_mac.minimizar(elemento):
            _teclado()
            _enviar("command", "m")
        return
    esquerda, topo, direita, baixo = janela["rect"]
    monitor = janelas_mac.monitor_do_ponto((esquerda + direita) / 2, (topo + baixo) / 2)
    if not monitor or not janelas_mac.colocar(elemento, _parte_da_area(monitor["area"], acao)):
        raise _Falha("Essa janela não deixa mudar o tamanho.")


def _arrumar_no_linux(acao: str) -> None:
    if acao == "minimize":
        if plataforma.achar_programa("xdotool"):
            _rodar("xdotool", "getactivewindow", "windowminimize", recusa="O Linux não aceitou minimizar a janela.")
        else:
            _teclado()
            _enviar("win", "h")
        return
    ativa = ("wmctrl", "-r", ":ACTIVE:")
    recusa = "O Linux não aceitou arrumar a janela."
    _instalados([ativa], "Falta o programa wmctrl para arrumar janelas no Linux.")
    if acao == "maximize":
        _rodar(*ativa, "-b", "add,maximized_vert,maximized_horz", recusa=recusa)
        return
    esquerda, topo, direita, baixo = _parte_da_area(_area_no_linux(), acao)
    # Maximizada, a janela ignora posição e tamanho.
    _rodar(*ativa, "-b", "remove,maximized_vert,maximized_horz", recusa=recusa)
    _rodar(*ativa, "-e", f"0,{esquerda},{topo},{direita - esquerda},{baixo - topo}", recusa=recusa)


def _parte_da_area(area: Sequence[int], acao: str) -> list[int]:
    esquerda, topo, direita, baixo = area
    meio = (esquerda + direita) // 2
    return {"maximize": [esquerda, topo, direita, baixo], "snap_left": [esquerda, topo, meio, baixo],
            "snap_right": [meio, topo, direita, baixo]}[acao]


def _area_no_linux() -> list[int]:
    """O monitor em que a janela está, sem o que as barras do sistema ocupam."""
    monitores = []
    for principal, largura, altura, x, y in re.findall(
            r"^ *\d+: \+(\*?)\S+ (\d+)/\d+x(\d+)/\d+\+(\d+)\+(\d+)", _rodar("xrandr", "--listactivemonitors"),
            flags=re.MULTILINE):
        monitores.append((principal == "*", [int(x), int(y), int(x) + int(largura), int(y) + int(altura)]))
    if not monitores:
        raise _Falha("Não consegui descobrir o tamanho do monitor.")
    centro = _centro_da_janela_no_linux()
    area = next((m for _, m in monitores if centro and m[0] <= centro[0] < m[2] and m[1] <= centro[1] < m[3]),
                max(monitores, key=lambda m: m[0])[1])
    util = re.search(r"^\d+ +\*.*WA: (\d+),(\d+) (\d+)x(\d+)", _rodar("wmctrl", "-d"), flags=re.MULTILINE)
    if util:
        x, y, largura, altura = map(int, util.groups())
        livre = [max(area[0], x), max(area[1], y), min(area[2], x + largura), min(area[3], y + altura)]
        if livre[0] < livre[2] and livre[1] < livre[3]:      # há sistema que só informa a área de um dos monitores
            return livre
    return area


def _centro_da_janela_no_linux() -> tuple[int, int] | None:
    try:
        lido = dict(re.findall(r"^(\w+)=(-?\d+)$", _rodar("xdotool", "getactivewindow", "getwindowgeometry",
                                                          "--shell"), flags=re.MULTILINE))
        return int(lido["X"]) + int(lido["WIDTH"]) // 2, int(lido["Y"]) + int(lido["HEIGHT"]) // 2
    except (_Falha, KeyError):
        return None             # sem o xdotool, vale o monitor principal


# ---------------------------------------------------- programas do sistema

_AJUSTES_NO_LINUX = (("gnome-control-center",), ("xfce4-settings-manager",), ("systemsettings",))
_TAREFAS_NO_LINUX = (("gnome-system-monitor",), ("xfce4-taskmanager",))
# O htop não tem janela própria: solto, ele abriria sem aparecer.
_TERMINAIS = (("x-terminal-emulator", "-e", "htop"), ("gnome-terminal", "--", "htop"), ("konsole", "-e", "htop"),
              ("xterm", "-e", "htop"))


def _abrir_arquivos(p: _Pedido) -> str:
    _abrir(str(Path.home()))
    return _feito(p, "Abri a sua pasta pessoal.")


def _abrir_ajustes(p: _Pedido) -> str:
    if plataforma.WINDOWS:
        _abrir("ms-settings:")
    elif plataforma.MAC:
        _rodar("open", "-b", "com.apple.systempreferences", recusa="O Mac não abriu os Ajustes do Sistema.")
    else:
        _iniciar(_AJUSTES_NO_LINUX, "Falta o programa de configurações deste Linux, como o gnome-control-center.")
    return _feito(p, "Abri os ajustes do sistema.")


def _abrir_tarefas(p: _Pedido) -> str:
    if plataforma.WINDOWS:
        _abrir("taskmgr.exe")   # criar o processo direto falha quando o Windows pede elevação
    elif plataforma.MAC:
        _rodar("open", "-b", "com.apple.ActivityMonitor", recusa="O Mac não abriu o Monitor de Atividade.")
    else:
        com_htop = _TERMINAIS if plataforma.achar_programa("htop") else ()
        _iniciar((*_TAREFAS_NO_LINUX, *com_htop), "Falta um monitor de tarefas. Instale o gnome-system-monitor.")
    return _feito(p, "Abri o gerenciador de tarefas.")


def _abrir_executar(p: _Pedido) -> str:
    if not plataforma.WINDOWS:
        raise _Falha("A caixa Executar só existe no Windows.")
    with entrada.TRAVA:
        _teclado(com_alvo=False)
        _enviar("win", "r")
    return _feito(p, "Enviei o comando para abrir a caixa Executar.")


def _abrir(alvo: str) -> None:
    try:
        plataforma.abrir(alvo)
    except OSError:
        raise _Falha("O computador não conseguiu abrir isso."
                     + (" No Linux é preciso ter o xdg-open." if plataforma.LINUX else "")) from None


def _iniciar(comandos: Sequence[tuple[str, ...]], falta: str) -> None:
    """Abre o primeiro que existir e não espera: quem fecha é a pessoa."""
    try:
        subprocess.Popen(_instalados(comandos, falta)[0], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        raise _Falha("O computador não conseguiu abrir o programa.") from None


# ------------------------------------------------- o que espera o clique

def _energia(p: _Pedido) -> str:
    _exigir_vez()
    desligar = p.acao == "shutdown"
    quando = "O Windows ainda conta 10 segundos depois do clique." if plataforma.WINDOWS else \
             "Começa assim que você clicar, sem contagem."
    return _pedir_clique(p, "Desligar o computador" if desligar else "Reiniciar o computador",
                         f"O que estiver aberto sem salvar pode se perder. {quando}",
                         _desligar if desligar else _reiniciar)


def _desligar() -> str:
    plataforma.desligar_computador(10)
    return "O computador desliga em 10 segundos." if plataforma.WINDOWS else "O computador está desligando."


def _reiniciar() -> str:
    if plataforma.WINDOWS:
        _rodar("shutdown", "/r", "/t", "10", recusa="O Windows não aceitou reiniciar o computador.")
        return "O computador reinicia em 10 segundos."
    if plataforma.MAC:
        _system_events("restart")
    else:
        _rodar("systemctl", "reboot", "--no-ask-password",
               recusa="O Linux não deixou o Jarvis reiniciar o computador sem a senha de administrador.")
    return "O computador está reiniciando."


def _wifi(p: _Pedido) -> str:
    _exigir_vez()
    agora, pedido = _ler_wifi(), _ligado(p.valor)
    if pedido is not None and pedido == agora:
        return _feito(p, f"O Wi-Fi já está {_estado(agora)}.")
    if pedido is None:
        titulo = f"Trocar o estado do Wi-Fi, que agora está {_estado(agora)}"
    else:
        titulo = f"{_verbo(pedido).capitalize()} o Wi-Fi"
    detalhe = ("Liga o Wi-Fi deste computador." if pedido else
               "Com o Wi-Fi desligado e sem cabo de rede, o Jarvis fica fora do ar, e você precisa religar à mão.")
    return _pedir_clique(p, titulo, detalhe, lambda: _trocar_wifi(pedido))


def _trocar_wifi(pedido: bool | None) -> str:
    agora = _ler_wifi()             # de novo: entre o pedido e o clique podem passar 90 segundos
    ligar = not agora if pedido is None else pedido
    if ligar == agora:
        return f"O Wi-Fi já estava {_estado(agora)}."
    recusa = f"O computador não deixou {_verbo(ligar)} o Wi-Fi."
    if plataforma.WINDOWS:
        recusa += " No Windows isso só funciona com o Jarvis aberto como administrador."
        _powershell(f"{_ADAPTADOR_WIFI} | {'Enable' if ligar else 'Disable'}-NetAdapter -Confirm:$false",
                    prazo=PRAZO_WIFI_WINDOWS, recusa=recusa)
    elif plataforma.MAC:
        _rodar("networksetup", "-setairportpower", _interface_wifi(), "on" if ligar else "off", recusa=recusa)
    else:
        _rodar("nmcli", "radio", "wifi", "on" if ligar else "off", recusa=recusa)
    if not _esperar(lambda: _ler_wifi() == ligar, 2.0, intervalo=0.5):
        raise _Falha(recusa)
    return f"O Wi-Fi está {_estado(ligar)}."


# Desativado, o adaptador às vezes deixa de informar o tipo; aí vale o nome dele.
_ADAPTADOR_WIFI = ("Get-NetAdapter -Physical | Where-Object { $_.NdisPhysicalMedium -eq 9 -or "
                   "($_.Name + ' ' + $_.InterfaceDescription) -match 'Wi-?Fi|Wireless|WLAN|802\\.11' }")


def _ler_wifi() -> bool:
    if plataforma.WINDOWS:
        lido = _powershell(f"{_ADAPTADOR_WIFI} | ForEach-Object {{ [int]$_.InterfaceAdminStatus }}",
                           prazo=PRAZO_WIFI_WINDOWS, recusa="O Windows não informou o estado do Wi-Fi.").split()
        ligado = "1" in lido if lido else None
    elif plataforma.MAC:
        lido = _rodar("networksetup", "-getairportpower", _interface_wifi(), recusa="Este Mac não tem Wi-Fi.")
        ligado = True if lido.strip().endswith(": On") else False if lido.strip().endswith(": Off") else None
    else:
        tem = "wifi" in _rodar("nmcli", "-t", "-f", "TYPE", "device",
                               recusa="O Linux não informou o estado do Wi-Fi.").split()
        ligado = _rodar("nmcli", "radio", "wifi").strip() == "enabled" if tem else None
    if ligado is None:
        raise _Falha("Este computador não tem Wi-Fi.")
    return ligado


def _interface_wifi() -> str:
    portas = _rodar("networksetup", "-listallhardwareports", recusa="O Mac não informou as placas de rede.")
    achada = re.search(r"Hardware Port: (?:Wi-Fi|AirPort)\s+Device: (\w+)", portas)
    return achada[1] if achada else "en0"


def _exigir_vez() -> None:
    aberto = confirmacao.titulo_pendente()
    if aberto:
        raise _Falha(f"Já há um pedido esperando o seu clique na janela do Jarvis: {aberto}. "
                     "Responda a ele primeiro.")


def _pedir_clique(p: _Pedido, titulo: str, detalhe: str, fazer: Callable[[], str]) -> str:
    def executar() -> str:
        try:
            return fazer()
        except RuntimeError as erro:
            motivo = str(erro)
        except Exception as erro:
            print(f"[ajustes_pc] {p.acao}: {type(erro).__name__}")
            motivo = "O computador não aceitou o comando."
        _falar(p.player, motivo)
        return motivo
    return confirmacao.pedir(p.acao, titulo[:120], detalhe[:300], executar)


# --------------------------------------------------------------- respostas

def _feito(p: _Pedido, detalhe: str, **campos) -> str:
    return _resposta(True, detalhe, acao=p.acao, **campos)


def _resposta(ok: bool, detalhe: str, **campos) -> str:
    return json.dumps({"ok": ok, **campos, "detalhe": detalhe}, ensure_ascii=False)


def _falar(player, motivo: str) -> None:
    if player is None or not hasattr(player, "request_say"):
        return
    try:
        player.request_say("Tell the user, in one short sentence in their own language: " + motivo)
    except Exception:
        pass


def _anotar_na_tela(player, acao: str) -> None:
    """Só o nome da ação. O texto digitado e a tecla podem ser uma senha."""
    try:
        player.write_log(f"SYS: {acao}")
    except Exception:
        pass


def _n(quantidade: int, um: str, varios: str) -> str:
    return f"{quantidade} {um if quantidade == 1 else varios}"


def _porcentos(niveis: list[int]) -> str:
    return " e ".join(f"{n}%" for n in niveis)


def _verbo(ligar: bool) -> str:
    return "ligar" if ligar else "desligar"


def _estado(ligado: bool) -> str:
    return "ligado" if ligado else "desligado"


# -------------------------------------------------------------- ferramenta

_ACOES: dict[str, Callable[[_Pedido], str]] = {
    "volume_set": _volume, "volume_up": _volume, "volume_down": _volume,
    "mute": _mudo, "unmute": _mudo, "toggle_mute": _mudo,
    "brightness_up": _brilho, "brightness_down": _brilho, "dark_mode": _tema, "sleep_display": _apagar_tela,
    "lock_screen": _trancar, "screenshot": _capturar,
    **dict.fromkeys(_ATALHOS, _atalho), "close_window": _fechar_janela,
    "maximize": _arrumar_janela, "minimize": _arrumar_janela,
    "snap_left": _arrumar_janela, "snap_right": _arrumar_janela,
    "reload_n": _recarregar, "scroll_up": _rolar, "scroll_down": _rolar,
    "type_text": _digitar, "press_key": _apertar,
    "file_explorer": _abrir_arquivos, "open_settings": _abrir_ajustes, "task_manager": _abrir_tarefas,
    "open_run": _abrir_executar,
    "restart": _energia, "shutdown": _energia, "toggle_wifi": _wifi,
}
_NOMES = {**{acao: acao for acao in _ACOES}, **_SINONIMOS}

DESCRICAO = (
    "One quick command on this computer: volume, brightness, dark mode, windows, tabs, scrolling, typing, single "
    "keys, lock, power, Wi-Fi. Put the exact name in action; use description, with the user's own words, only when "
    "nothing in the list fits. One call does one thing: two changes are two calls. Not for these: volume of the "
    "music Jarvis plays is musica; the TV is casa; mouse, key combinations and finding things on screen are "
    "computer_control. action=undo is only Ctrl+Z in the program in front; to take back something Jarvis did, use "
    "the undo tool, which covers sound, dark mode and, except on a Mac, brightness. restart, shutdown and "
    "toggle_wifi do nothing by themselves: they put a question on the Jarvis window and only the user's own click "
    "there goes ahead. Say it is waiting for that click, never that it was done, and never offer to confirm for "
    "them; undo cannot revert these. ok=true for a shortcut means it was sent, not that you saw it work. When "
    "ok=false, tell the user what detalhe says."
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "action": {"type": "STRING", "enum": list(_ACOES), "description": "Which command to run."},
        "description": {"type": "STRING", "description": "The request in the user's words, only if no action fits."},
        "value": {"type": "STRING", "description": (
            "volume_set: final level, 0-100. volume_up, volume_down: how many points to move (default 10), never the "
            "final level. dark_mode, toggle_wifi: on or off; leave empty to flip. type_text: the text. press_key: "
            "one key name. reload_n: how many times, up to 10. scroll_up, scroll_down: wheel amount, default 500. "
            "Brightness ignores it and always moves one step.")},
        "press_enter": {"type": "BOOLEAN", "description": "type_text: press Enter after the text. Default false."},
    },
}


def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    try:
        return _atender(parameters if isinstance(parameters, dict) else {}, player)
    except Exception as erro:
        # Só o tipo: a mensagem do erro pode trazer o texto que era para digitar.
        print(f"[ajustes_pc] {type(erro).__name__}")
        return _resposta(False, "Não consegui fazer isso neste computador.")


def _atender(parametros: dict, player) -> str:
    acao, valor_da_frase, sugestoes = _entender(parametros)
    if not acao:
        return _resposta(False, "Não entendi qual comando usar, e nada foi feito. Eu mexo em volume, brilho, tema, "
                                "janelas, abas, rolagem, teclas, bloqueio da tela, energia e Wi-Fi.",
                         sugestoes=sugestoes)
    outro_nome = {"type_text": "text", "press_key": "key"}.get(acao, "value")
    valores = (_texto(parametros.get("value")), _texto(parametros.get(outro_nome)), valor_da_frase)
    pedido = _Pedido(acao, next((v for v in valores if v.strip()), ""),
                     _ligado(_texto(parametros.get("press_enter"))) is True, player)
    if player is not None:
        _anotar_na_tela(player, acao)
    try:
        return _ACOES[acao](pedido)
    except _Falha as erro:
        return _resposta(False, str(erro), acao=acao)
