"""Onde o Jarvis está rodando e o que muda de um sistema para outro.

O resto do código pergunta aqui em vez de olhar `os.name` por conta própria:
caminho do Python de cada ambiente, abrir arquivo com o programa padrão,
pastas do usuário e o que cada sistema ainda não tem.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"
LINUX = sys.platform.startswith("linux")
NOME = "Windows" if WINDOWS else "macOS" if MAC else "Linux"

# Recursos que dependem da API do Windows e ainda não têm versão para o Mac.
# Quem usa um deles pergunta `tem(recurso)` e avisa em vez de quebrar.
_SO_WINDOWS = {
    "iriun",            # abre o Iriun Webcam sozinho
    "atalho_inicio",    # chave Run do registro
}

# Recursos que veem ou movem as janelas dos outros: no Linux, só numa sessão X11 (jarvis/janelas_linux.py).
_NAS_JANELAS = {
    "janela_ativa",     # foto e título da janela da frente (Mac: jarvis/janela_ativa_mac.py)
    "modos",            # posiciona janelas dos programas de um modo (Mac: modos_mac.py, janelas_mac.py)
    "maos_pc",          # punho move janelas, palma ativa modo (Mac: maos_pc_mac.py, janelas_mac.py)
    "cursor_maos",      # cursor desenhado por cima de tudo (Mac: interface/cursor_maos_mac.py)
    "aprendizado",      # grava e repete mouse/teclado por janela (Mac: aprendizado_mac.py)
}


def tem(recurso: str) -> bool:
    if recurso in _NAS_JANELAS:
        if not LINUX:
            return True
        from jarvis import janelas_linux
        return janelas_linux.disponivel()
    return WINDOWS or recurso not in _SO_WINDOWS


def aviso_indisponivel(recurso: str) -> str:
    if LINUX and recurso in _NAS_JANELAS:
        from jarvis import janelas_linux
        return janelas_linux.motivo()
    return f"Isso ainda não funciona no {NOME}; por enquanto só no Windows."


def python_do_ambiente(pasta: Path, sem_console: bool = False) -> Path:
    """O interpretador de uma venv, ou do Python inteiro que o instalador põe no lugar dela.

    No Windows há o pythonw (sem janela preta), e só a venv guarda os dois em Scripts."""
    pasta = Path(pasta)
    if WINDOWS:
        casa = pasta if (pasta / "python.exe").is_file() else pasta / "Scripts"
        if sem_console and (casa / "pythonw.exe").is_file():
            return casa / "pythonw.exe"
        return casa / "python.exe"
    for nome in ("python3", "python"):
        alvo = pasta / "bin" / nome
        if alvo.exists():
            return alvo
    return pasta / "bin" / "python3"


def sem_console(python: Path | str) -> Path:
    """O mesmo Python, mas sem console quando o sistema tem essa distinção."""
    python = Path(python)
    if WINDOWS:
        irmao = python.with_name("pythonw.exe")
        return irmao if irmao.is_file() else python
    return python


def flags_sem_janela() -> int:
    """creationflags para subprocessos não abrirem console no Windows; 0 nos outros."""
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if WINDOWS else 0


def abrir(caminho: str | os.PathLike) -> None:
    """Abre arquivo, pasta ou endereço com o programa padrão do sistema."""
    alvo = str(caminho)
    if WINDOWS:
        os.startfile(alvo)  # type: ignore[attr-defined]
    elif MAC:
        subprocess.Popen(["open", alvo])
    else:
        subprocess.Popen(["xdg-open", alvo])


def revelar(caminho: str | os.PathLike) -> None:
    """Mostra o arquivo selecionado no Explorer/Finder."""
    alvo = str(caminho)
    if WINDOWS:
        subprocess.Popen(["explorer", "/select,", alvo])
    elif MAC:
        subprocess.Popen(["open", "-R", alvo])
    else:
        subprocess.Popen(["xdg-open", str(Path(alvo).parent)])


def pasta_downloads() -> Path:
    return Path.home() / "Downloads"


def pasta_mesa() -> Path:
    """A área de trabalho que a pessoa vê: o OneDrive e o idioma mudam o lugar e o nome dela."""
    casa = Path.home()
    for texto in _mesas_do_sistema():
        # No Linux, "a mesa é a pasta pessoal" é o jeito de dizer que não há mesa.
        if texto and Path(texto) != casa and Path(texto).is_dir():
            return Path(texto)
    for candidato in (casa / "Desktop", casa / "OneDrive" / "Desktop", casa / "Área de Trabalho"):
        if candidato.is_dir():
            return candidato
    return casa / "Desktop"


def _mesas_do_sistema() -> Iterator[str]:
    """Onde o sistema diz que a mesa está, da resposta mais confiável para a menos."""
    if WINDOWS:
        yield _mesa_pelo_shell()
        yield _mesa_pelo_registro()
    elif LINUX:
        yield os.environ.get("XDG_DESKTOP_DIR", "")
        yield _mesa_pelo_xdg()


def _mesa_pelo_shell() -> str:
    try:
        import ctypes
        import uuid
        # Identificador público da pasta "Desktop" no Windows.
        pasta = uuid.UUID("b4bfcc3a-db2c-424c-b029-7fe99a87c641").bytes_le
        resposta = ctypes.c_wchar_p()
        ctypes.windll.shell32.SHGetKnownFolderPath(pasta, 0, None, ctypes.byref(resposta))  # type: ignore[attr-defined]
        try:
            return resposta.value or ""
        finally:
            ctypes.windll.ole32.CoTaskMemFree(resposta)  # type: ignore[attr-defined]
    except Exception:
        return ""


def _mesa_pelo_registro() -> str:
    try:
        import winreg
        pastas = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, pastas) as aberta:
            return os.path.expandvars(str(winreg.QueryValueEx(aberta, "Desktop")[0]))
    except Exception:
        return ""


def _mesa_pelo_xdg() -> str:
    casa = Path.home()
    arquivo = Path(os.environ.get("XDG_CONFIG_HOME") or casa / ".config") / "user-dirs.dirs"
    try:
        linha = re.search(r'^\s*XDG_DESKTOP_DIR="(.*)"', arquivo.read_text(encoding="utf-8"), re.MULTILINE)
    except (OSError, ValueError):
        return ""
    return linha[1].replace("$HOME", str(casa)) if linha else ""


def achar_programa(nome: str) -> str:
    """Caminho completo do programa, ou "" se não achar.

    Aberto pelo Jarvis.app, o processo não recebe o PATH do terminal: o que veio do
    Homebrew só aparece olhando também nas pastas dele.
    """
    achado = shutil.which(nome)
    if not achado and not WINDOWS:
        achado = shutil.which(nome, path="/opt/homebrew/bin:/usr/local/bin")
    return achado or ""


def desligar_computador(segundos: int = 0) -> None:
    """Desliga a máquina. Só chamar depois do clique da pessoa (nucleo/confirmacao.py).

    O Windows conta os `segundos` e ainda aceita `cancelar_desligamento`; o Mac e o Linux
    não têm essa contagem e começam na hora. Recusa do sistema vira RuntimeError com a frase.
    """
    if WINDOWS:
        comando = ["shutdown", "/s", "/t", str(max(0, int(segundos)))]
        recusa = "O Windows não aceitou desligar o computador."
    elif MAC:
        comando = ["osascript", "-e", 'tell application "System Events" to shut down']
        recusa = ("O Mac não deixou o Jarvis desligar o computador. Libere em Ajustes do Sistema, "
                  "Privacidade e Segurança, Automação: Jarvis, System Events.")
    else:
        comando = ["systemctl", "poweroff", "--no-ask-password"]
        recusa = "O Linux não deixou o Jarvis desligar o computador sem a senha de administrador."
    if not _deu_certo(comando, prazo=60):   # no Mac, a primeira vez espera a pessoa responder ao pedido de permissão
        raise RuntimeError(recusa)


def cancelar_desligamento() -> bool:
    """Interrompe a contagem do Windows. Falso quando não havia o que cancelar, como no Mac e no Linux."""
    return WINDOWS and _deu_certo(["shutdown", "/a"], prazo=10)


def _deu_certo(comando: list[str], prazo: int) -> bool:
    try:
        return subprocess.run(comando, capture_output=True, timeout=prazo,
                              creationflags=flags_sem_janela()).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def nome_da_maquina() -> str:
    """Nome que aparece para o usuário (no Mac, o de Ajustes › Geral › Sobre)."""
    if MAC:
        try:
            saida = subprocess.run(["scutil", "--get", "ComputerName"],
                                   capture_output=True, text=True, timeout=5).stdout.strip()
            if saida:
                return saida
        except Exception:
            pass
    import platform
    return platform.node() or NOME


def processo_rodando(nome: str) -> bool:
    """Há um processo com esse nome (sem .exe)? Usa psutil quando existe."""
    alvo = nome.lower().removesuffix(".exe")
    try:
        import psutil
        for p in psutil.process_iter(["name"]):
            atual = (p.info.get("name") or "").lower().removesuffix(".exe")
            if atual == alvo:
                return True
        return False
    except Exception:
        pass
    try:
        if WINDOWS:
            saida = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {alvo}.exe", "/NH"],
                                   capture_output=True, text=True, timeout=10,
                                   creationflags=flags_sem_janela()).stdout
            return f"{alvo}.exe" in saida.lower()
        return subprocess.run(["pgrep", "-ix", alvo], capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False


def encerrar_processo(nome: str) -> None:
    alvo = nome.removesuffix(".exe")
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/IM", f"{alvo}.exe"], capture_output=True, timeout=10,
                           creationflags=flags_sem_janela())
        else:
            subprocess.run(["pkill", "-x", alvo], capture_output=True, timeout=10)
    except Exception:
        pass
