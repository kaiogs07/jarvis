"""O Jarvis como aplicativo do Mac.

Cria ~/Applications/Jarvis.app: um pacote pequeno cujo executável é um script
que abre o iniciar.py com a .venv deste projeto. O Info.plist leva os textos de
permissão (microfone, câmera, automação); sem eles o macOS nega o microfone em
silêncio. Não copia o projeto: o .app só aponta para esta pasta.

Quem recebeu o Jarvis pelo instalador já tem o .app inteiro, com o código e o Python dentro; quem o monta é
vender/montar.py, com o mesmo Info.plist e o mesmo lançador daqui.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
from pathlib import Path

from jarvis import NOME
from jarvis.configuracao import ICONE_PNG, INSTALADO, NOSSO, PROGRAMA

IDENTIFICADOR = "br.lkm2.jarvis"

_INFO = {
    "CFBundleName": NOME,
    "CFBundleDisplayName": NOME,
    "CFBundleIdentifier": IDENTIFICADOR,
    "CFBundleExecutable": NOME,
    "CFBundleIconFile": "jarvis",
    "CFBundlePackageType": "APPL",
    "CFBundleShortVersionString": "1.0",
    "CFBundleVersion": "1",
    "LSMinimumSystemVersion": "12.0",
    "NSHighResolutionCapable": True,
    "NSMicrophoneUsageDescription": "O Jarvis ouve a sua voz para atender os pedidos.",
    "NSCameraUsageDescription": "O Jarvis usa a câmera para o holograma e para reconhecer você.",
    "NSAppleEventsUsageDescription": "O Jarvis controla outros aplicativos quando você pede.",
    "NSSpeechRecognitionUsageDescription": "O Jarvis transcreve o que você fala.",
    "NSLocalNetworkUsageDescription": "O Jarvis conversa com o Jarvis do seu outro computador e com o celular.",
    # Modo reunião (jarvis/som_do_mac.py): sem este texto o tap do Core Audio só entrega silêncio.
    "NSAudioCaptureUsageDescription": "No modo reunião, o Jarvis ouve o som da chamada para legendar e traduzir o outro lado.",
}


def _script() -> str:
    pasta = str(NOSSO).replace('"', '\\"')
    return (
        "#!/bin/bash\n"
        "# Gerado pelo Jarvis (jarvis/mac.py). Aponta para a pasta do projeto.\n"
        f'cd "{pasta}" || exit 1\n'
        "export JARVIS_SEM_CONSOLE=1\n"
        "export PYTHONUNBUFFERED=1\n"
        'PY="$PWD/.venv/bin/python3"\n'
        '[ -x "$PY" ] || PY="$(command -v python3)"\n'
        # Sem exec: o Python vira filho deste processo, que segue sendo o Jarvis.app. O macOS
        # atribui Rede Local, Microfone e Câmera ao processo responsável; com exec ele vira o
        # Python.app do Homebrew e a permissão dada ao Jarvis não vale (central: "No route to host").
        '"$PY" "$PWD/iniciar.py" &\n'
        "FILHO=$!\n"
        "trap 'kill -TERM \"$FILHO\" 2>/dev/null' TERM INT HUP\n"
        'wait "$FILHO"\n'
        'wait "$FILHO" 2>/dev/null\n'
        "exit $?\n"
    )


def _lancador_c(embutido: bool = False) -> str:
    """Lançador nativo do Jarvis.app (Mach-O). O macOS não mostra o pedido de Rede Local para
    um pacote cujo executável é um script: o Jarvis nunca aparecia em Privacidade › Rede Local
    e a central dava "No route to host". Com um executável de verdade o pedido sai em nome do
    Jarvis, e o Python (filho, não exec) herda as permissões dele.

    Com `embutido`, a pasta do programa é a que está dentro do próprio .app, onde quer que ele esteja."""
    pasta = "" if embutido else str(NOSSO).replace("\\", "\\\\").replace('"', '\\"')
    return r"""
#include <errno.h>
#include <libgen.h>
#include <mach-o/dyld.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;
static char PASTA[4096] = "%PASTA%";
static volatile pid_t filho = 0;

static void repassar(int sinal) { if (filho > 0) kill(filho, sinal); }

int main(void) {
    if (PASTA[0] == 0) {
        char eu[4096], real[4096];
        uint32_t cabe = sizeof eu;
        if (_NSGetExecutablePath(eu, &cabe) != 0 || realpath(eu, real) == NULL) return 1;
        snprintf(PASTA, sizeof PASTA, "%s/../Resources/app", dirname(real));
        if (realpath(PASTA, eu) == NULL) return 1;
        strlcpy(PASTA, eu, sizeof PASTA);
        setenv("PYTHONDONTWRITEBYTECODE", "1", 1);   // escrever dentro do .app desfaria a assinatura dele
    }
    if (chdir(PASTA) != 0) return 1;
    setenv("JARVIS_SEM_CONSOLE", "1", 1);
    setenv("PYTHONUNBUFFERED", "1", 1);
    char py[4096], script[4096];
    if (snprintf(py, sizeof py, "%s/.venv/bin/python3", PASTA) >= (int)sizeof py) return 1;
    if (access(py, X_OK) != 0) snprintf(py, sizeof py, "%s", "/usr/bin/python3");
    if (snprintf(script, sizeof script, "%s/iniciar.py", PASTA) >= (int)sizeof script) return 1;
    char *args[] = {py, script, NULL};
    signal(SIGTERM, repassar);
    signal(SIGINT, repassar);
    signal(SIGHUP, repassar);
    pid_t pid;
    if (posix_spawn(&pid, py, NULL, NULL, args, environ) != 0) return 1;
    filho = pid;
    int estado = 0;
    while (waitpid(pid, &estado, 0) < 0) {
        if (errno != EINTR) return 1;
    }
    return WIFEXITED(estado) ? WEXITSTATUS(estado) : 1;
}
""".replace("%PASTA%", pasta)


def _compilar_lancador(destino: Path, embutido: bool = False) -> bool:
    clang = shutil.which("clang") or "/usr/bin/clang"
    if not Path(clang).exists():
        return False
    fonte = destino.with_suffix(".c")
    try:
        fonte.write_text(_lancador_c(embutido), encoding="utf-8")
        r = subprocess.run([clang, "-O2", "-mmacosx-version-min=12.0", "-o", str(destino), str(fonte)],
                           capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            print(f"[Jarvis] lançador nativo não compilou; usando o script: {r.stderr.strip()[:300]}")
            return False
        return True
    except Exception as exc:
        print(f"[Jarvis] lançador nativo não compilou; usando o script: {exc}")
        return False
    finally:
        try:
            fonte.unlink()
        except OSError:
            pass


def _icone(destino: Path) -> None:
    """jarvis.png -> jarvis.icns com as ferramentas que vêm no macOS (sips e iconutil)."""
    png = ICONE_PNG
    if not png.is_file() or not shutil.which("iconutil"):
        return
    conjunto = destino.parent / "jarvis.iconset"
    shutil.rmtree(conjunto, ignore_errors=True)
    conjunto.mkdir(parents=True)
    try:
        for lado in (16, 32, 128, 256, 512):
            for escala in (1, 2):
                px = lado * escala
                nome = f"icon_{lado}x{lado}{'@2x' if escala == 2 else ''}.png"
                subprocess.run(["sips", "-z", str(px), str(px), str(png), "--out", str(conjunto / nome)],
                               capture_output=True, check=True, timeout=30)
        subprocess.run(["iconutil", "-c", "icns", str(conjunto), "-o", str(destino)],
                       capture_output=True, check=True, timeout=30)
    except Exception as exc:
        print(f"[Jarvis] ícone do app não saiu: {exc}")
    finally:
        shutil.rmtree(conjunto, ignore_errors=True)


def app_instalado() -> Path:
    """O .app que está rodando, quando veio do instalador: o código mora em Contents/Resources/app."""
    return PROGRAMA.parents[2]


def instalar_app(pasta: Path | None = None) -> list[str]:
    """Cria (ou refaz) o Jarvis.app. Devolve onde ficou."""
    if INSTALADO:
        return [str(app_instalado())]
    pasta = pasta or (Path.home() / "Applications")
    app = pasta / f"{NOME}.app"
    conteudo = app / "Contents"
    (conteudo / "MacOS").mkdir(parents=True, exist_ok=True)
    (conteudo / "Resources").mkdir(parents=True, exist_ok=True)
    with open(conteudo / "Info.plist", "wb") as f:
        plistlib.dump(_INFO, f)
    executavel = conteudo / "MacOS" / NOME
    try:
        executavel.unlink()
    except OSError:
        pass
    if not _compilar_lancador(executavel):
        executavel.write_text(_script(), encoding="utf-8")
    os.chmod(executavel, 0o755)
    _icone(conteudo / "Resources" / "jarvis.icns")
    # Assinatura local ("ad hoc"): sem ela o Gatekeeper estranha o pacote recém-criado.
    if shutil.which("codesign"):
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)],
                       capture_output=True, timeout=60)
    # Avisa o Finder/Launchpad que o pacote mudou (ícone novo).
    subprocess.run(["touch", str(app)], capture_output=True)
    return [str(app)]


def entrar_ao_ligar(ligar: bool) -> bool:
    """Abre o Jarvis quando a sessão do Mac começa (LaunchAgent do usuário)."""
    agente = Path.home() / "Library" / "LaunchAgents" / f"{IDENTIFICADOR}.plist"
    if not ligar:
        subprocess.run(["launchctl", "unload", str(agente)], capture_output=True)
        try:
            agente.unlink()
        except OSError:
            pass
        return False
    app = app_instalado() if INSTALADO else Path.home() / "Applications" / f"{NOME}.app"
    if not app.exists():
        instalar_app()
    agente.parent.mkdir(parents=True, exist_ok=True)
    with open(agente, "wb") as f:
        plistlib.dump({"Label": IDENTIFICADOR, "ProgramArguments": ["/usr/bin/open", "-a", str(app)],
                       "RunAtLoad": True}, f)
    return True


def entra_ao_ligar() -> bool:
    return (Path.home() / "Library" / "LaunchAgents" / f"{IDENTIFICADOR}.plist").is_file()
