"""Modo aplicativo no Windows.

O Jarvis deixa de ser um script que um .cmd chama: ganha identidade própria na
barra de tarefas, ícone, bandeja do sistema e atalhos no Desktop e no menu
Iniciar. Fechar a janela passa a recolher para a bandeja, porque quem fecha a
janela quer sumir com ela, não desligar o assistente.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from jarvis import NOME
from jarvis.configuracao import DADOS, ICONE, INSTALADO, PROGRAMA

APP_ID = "Jarvis.LKM2.Assistente"

_bandeja = None
_sair_mesmo = False
_mutex = None


def identidade() -> None:
    """Sem isto o Windows agrupa a janela sob o ícone do Python."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def _icone():
    from PySide6.QtGui import QIcon
    return QIcon(str(ICONE)) if ICONE.is_file() else QIcon()


_NOME_MUTEX = r"Local\Jarvis.LKM2.Assistente"
_NOME_PEDIDO = r"Local\Jarvis.LKM2.Mostrar"
_PID = DADOS / "jarvis.pid"


def _kernel32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = wintypes.HANDLE
    k.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    k.CreateEventW.restype = wintypes.HANDLE
    k.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    for nome in ("SetEvent", "ResetEvent", "CloseHandle"):
        getattr(k, nome).argtypes = [wintypes.HANDLE]
    return k


def unico() -> bool:
    """Um Jarvis por vez. O segundo clique só traz a janela que já existe.

    O mutex é do processo: se ele morre, o Windows solta sozinho. O erro vem por
    get_last_error; lido por windll.GetLastError ele pode chegar zerado, e aí
    subia um segundo Jarvis com microfone, palma e trilha próprios. A janela
    antiga também não é mais mostrada por fora do Qt: ela aparecia, mas a
    sessão continuava achando que estava fechada e não ouvia.
    """
    if os.name != "nt":
        return _unico_posix()
    import ctypes
    k = _kernel32()
    global _mutex
    for _tentativa in range(2):
        ctypes.set_last_error(0)
        _mutex = k.CreateMutexW(None, False, _NOME_MUTEX)
        if _mutex and ctypes.get_last_error() != 183:
            _anotar_pid()
            _escutar_pedidos()
            return True
        if _mutex:
            k.CloseHandle(_mutex)
            _mutex = None
        if _pedir_janela(k):
            return False
        # Existe, mas não atende: travou. Sai da frente e esta abertura assume.
        if not _derrubar_anterior(k):
            return False
    return False


def _pedir_janela(k) -> bool:
    """Avisa o Jarvis aberto. True se ele atendeu."""
    import time
    evento = k.CreateEventW(None, True, False, _NOME_PEDIDO)
    if not evento:
        return False
    try:
        k.SetEvent(evento)
        limite = time.monotonic() + 4
        while time.monotonic() < limite:
            time.sleep(0.1)
            if k.WaitForSingleObject(evento, 0) != 0:
                return True
        k.ResetEvent(evento)
        return False
    finally:
        k.CloseHandle(evento)


_ui_pedidos = None
_pedido_guardado = False
_escuta_ligada = False


def _escutar_pedidos() -> None:
    """Atende a segunda abertura desde o primeiro instante.

    A interface leva segundos para subir. Sem resposta nesse intervalo, quem clicou de novo
    concluía que este Jarvis tinha travado e o derrubava. O pedido que chega antes da janela
    fica guardado e é atendido por vigiar_pedidos."""
    global _escuta_ligada
    if _escuta_ligada:
        return
    if os.name != "nt":
        _escuta_ligada = True
        _escutar_pedidos_posix()
        return
    _escuta_ligada = True
    import threading

    def _escutar() -> None:
        global _pedido_guardado
        k = _kernel32()
        evento = k.CreateEventW(None, True, False, _NOME_PEDIDO)
        if not evento:
            return
        while True:
            if k.WaitForSingleObject(evento, 0xFFFFFFFF) != 0:
                return
            k.ResetEvent(evento)
            ui = _ui_pedidos
            if ui is None:
                _pedido_guardado = True
                continue
            try:
                ui.abrir_janela()
            except Exception:
                pass

    threading.Thread(target=_escutar, name="pedido-janela", daemon=True).start()


_TRAVA = DADOS / "jarvis.lock"
_SOQUETE = DADOS / "jarvis.sock"
_trava_arquivo = None


def _atender_pedido() -> None:
    global _pedido_guardado
    ui = _ui_pedidos
    if ui is None:
        _pedido_guardado = True
        return
    try:
        ui.abrir_janela()
    except Exception:
        pass


def _unico_posix() -> bool:
    """No Mac a trava é um flock (o sistema solta quando o processo morre) e o
    pedido de 'mostra a janela' vai por um soquete local, como o evento do Windows."""
    import fcntl
    import signal
    import time
    global _trava_arquivo
    _TRAVA.parent.mkdir(parents=True, exist_ok=True)
    for _tentativa in range(2):
        arquivo = open(_TRAVA, "a+")
        try:
            fcntl.flock(arquivo.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            arquivo.close()
            if _pedir_janela_posix():
                return False
            # Existe, mas não atende: travou. Derruba e esta abertura assume.
            try:
                pid = int(_PID.read_text(encoding="utf-8").strip())
            except Exception:
                return False
            if pid == os.getpid():
                return False
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
            time.sleep(1.5)
            continue
        _trava_arquivo = arquivo   # segurar a referência segura a trava
        _anotar_pid()
        _escutar_pedidos()
        return True
    return False


def _pedir_janela_posix() -> bool:
    import socket
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(4)
            s.connect(str(_SOQUETE))
            s.sendall(b"mostrar\n")
            return s.recv(8).startswith(b"ok")
    except OSError:
        return False


def _escutar_pedidos_posix() -> None:
    import socket
    import threading
    try:
        _SOQUETE.unlink()
    except OSError:
        pass
    servidor = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        servidor.bind(str(_SOQUETE))
        servidor.listen(4)
    except OSError as exc:
        print(f"[Jarvis] pedido de segunda abertura indisponível: {exc}")
        servidor.close()
        return

    def _escutar() -> None:
        while True:
            try:
                conexao, _ = servidor.accept()
            except OSError:
                return
            with conexao:
                try:
                    conexao.settimeout(2)
                    if conexao.recv(32).startswith(b"mostrar"):
                        _atender_pedido()
                        conexao.sendall(b"ok\n")
                except OSError:
                    pass

    threading.Thread(target=_escutar, name="pedido-janela", daemon=True).start()


def vigiar_pedidos(ui) -> None:
    """Entrega a janela à escuta de segunda abertura e atende o pedido que chegou antes dela."""
    global _ui_pedidos, _pedido_guardado
    _ui_pedidos = ui
    _escutar_pedidos()
    if _pedido_guardado:
        _pedido_guardado = False
        try:
            ui.abrir_janela()
        except Exception:
            pass


def _anotar_pid() -> None:
    try:
        _PID.parent.mkdir(parents=True, exist_ok=True)
        _PID.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass


def _anteriores() -> list[int]:
    """Quem mais está rodando este iniciar.py. O pid anotado vem primeiro; a
    busca cobre o Jarvis que subiu antes de existir a anotação."""
    nossos = {os.getpid(), os.getppid()}   # o pythonw da .venv é pai deste
    achados: list[int] = []
    try:
        achados.append(int(_PID.read_text(encoding="utf-8").strip()))
    except Exception:
        pass
    roteiro = str(PROGRAMA / "iniciar.py").replace("'", "''")
    comando = (
        "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
        f"Where-Object {{ $_.CommandLine -like '*{roteiro}*' -or "
        f"($_.CommandLine -like '*iniciar.py*' -and $_.ExecutablePath -like '{str(PROGRAMA).replace(chr(39), chr(39) * 2)}*') }} | "
        "ForEach-Object { $_.ProcessId }"
    )
    try:
        saida = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", comando],
            capture_output=True, text=True, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        achados += [int(linha) for linha in saida.split() if linha.isdigit()]
    except Exception:
        pass
    return [pid for pid in dict.fromkeys(achados) if pid not in nossos]


def _derrubar_anterior(k) -> bool:
    pids = _anteriores()
    if not pids:
        return False
    for pid in pids:
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F", "/FI", "IMAGENAME eq python*"],
                capture_output=True, timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            continue
    for pid in pids:
        processo = k.OpenProcess(0x00100000, False, pid)
        if processo:
            k.WaitForSingleObject(processo, 5000)
            k.CloseHandle(processo)
    return True


def _fechar_o_que_abri() -> None:
    """O navegador controlado e os programas em teste são outros processos: o os._exit não os leva junto."""
    for modulo in ("navegador", "codigo"):
        aberto = sys.modules.get("jarvis.ferramentas." + modulo)
        try:
            if aberto is not None:
                aberto.encerrar()
        except Exception as exc:
            print(f"[Jarvis] {modulo} não fechou direito: {type(exc).__name__}")


def encerrar() -> None:
    """Sair é sair. O loop do Qt acabar não bastava: as threads de áudio e do
    painel seguravam o processo, e ele seguia ouvindo e tocando sem janela."""
    try:
        if _bandeja is not None:
            _bandeja[0].hide()
    except Exception:
        pass
    _fechar_o_que_abri()
    for arquivo in (_PID, _SOQUETE):
        try:
            arquivo.unlink()
        except OSError:
            pass
    os._exit(0)


def vestir(app, janela) -> None:
    """Ícone na janela, na barra de tarefas e no alt-tab."""
    try:
        icone = _icone()
        if app is not None:
            app.setWindowIcon(icone)
        if janela is not None:
            janela.setWindowIcon(icone)
            janela.setWindowTitle(NOME)
    except Exception:
        pass


_ponte_qt = None


def preparar_ponte_qt() -> None:
    """Chamada uma vez na thread da interface, antes de a voz começar."""
    global _ponte_qt
    from PySide6.QtCore import QObject, Signal

    class _Ponte(QObject):
        pedir = Signal(object)

    _ponte_qt = _Ponte()
    _ponte_qt.pedir.connect(lambda fn: fn())


def na_interface(fn) -> None:
    """Roda fn na thread do Qt. Widget, filtro de eventos e QObject com pai só podem nascer lá;
    criados na thread da voz, o Qt recusa em silêncio (só um aviso no console)."""
    import threading
    if _ponte_qt is None or threading.current_thread() is threading.main_thread():
        fn()
    else:
        _ponte_qt.pedir.emit(fn)


def notificar(titulo: str, texto: str) -> None:
    """Balão na bandeja do Windows. Pode ser chamado de qualquer thread; sem bandeja, não faz nada.
    Com a ilha no topo (Mac, janela recolhida), o aviso também aparece nela."""
    if _bandeja and len(_bandeja) > 2:
        _bandeja[2].mostrar.emit(str(titulo), str(texto))
    try:
        from jarvis.interface import ilha
        ilha.avisar(str(titulo), str(texto))
    except Exception:
        pass


def bandeja(app, janela, ui) -> None:
    """Ícone na bandeja com o que se faz sem abrir a janela."""
    global _bandeja
    try:
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QMenu, QSystemTrayIcon
    except Exception:
        return
    if app is None or janela is None or not QSystemTrayIcon.isSystemTrayAvailable():
        return

    # Recolher para a bandeja esconde a última janela, e o padrão do Qt é
    # encerrar nessa hora. Seria desligar o assistente ao tentar guardá-lo.
    app.setQuitOnLastWindowClosed(False)

    icone = QSystemTrayIcon(_icone(), app)
    icone.setToolTip(NOME)
    menu = QMenu()

    def _mostrar() -> None:
        janela.showNormal()
        janela.raise_()
        janela.activateWindow()

    def _mudo() -> None:
        alternar = getattr(janela, "_toggle_mute", None)
        if callable(alternar):
            alternar()

    def _estacoes() -> None:
        from jarvis.interface.camada import pedir_estacoes
        pedir_estacoes()

    def _plugins() -> None:
        try:
            from jarvis.interface.ajustes_janela import abrir
            abrir("plugins", _icone())
            return
        except Exception as exc:
            print(f"[Jarvis] ajustes em janela própria indisponível: {exc}")
        import webbrowser
        from jarvis.painel.servidor import url
        webbrowser.open(url().rstrip("/") + "/#plugins")

    def _atualizar() -> None:
        from jarvis.interface.ajustes_janela import abrir
        abrir("atualizacao", _icone())

    def _sair() -> None:
        sair()

    for rotulo, acao in (("Abrir o Jarvis", _mostrar), ("Mudo", _mudo),
                         ("Plugins", _plugins), ("Abrir estações", _estacoes), ("Atualizar", _atualizar), ("Sair", _sair)):
        item = QAction(rotulo, menu)
        item.triggered.connect(acao)
        menu.addAction(item)
        if rotulo == "Abrir estações":
            menu.addSeparator()

    icone.setContextMenu(menu)
    icone.activated.connect(
        lambda motivo: _mostrar() if motivo == QSystemTrayIcon.ActivationReason.DoubleClick else None)
    icone.show()

    from PySide6.QtCore import QObject, Signal

    class _Aviso(QObject):
        # Sinal: qualquer thread emite, o balão sai na thread da interface, como o Qt exige.
        mostrar = Signal(str, str)

    aviso = _Aviso(app)
    aviso.mostrar.connect(lambda titulo, texto: icone.showMessage(titulo, texto, _icone(), 15000))
    _bandeja = (icone, menu, aviso)   # o Qt descarta o menu se nada o segurar

    _recolher_no_fechar(janela, icone)
    _sair_pelo_sistema(app)


def sair() -> None:
    """Encerra o Jarvis por completo: botão Encerrar (HUD e ilha) e Sair da barra de menus.
    Na thread do Qt. Se algo segurar o encerramento, o processo termina sozinho em 5 s."""
    global _sair_mesmo
    _sair_mesmo = True
    print("[Jarvis] encerrando.")
    import threading
    reserva = threading.Timer(5.0, encerrar)
    reserva.daemon = True
    reserva.start()
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
    except Exception:
        app = None
    if app is None:
        encerrar()
        return
    QTimer.singleShot(0, app.quit)


def saindo() -> bool:
    """O Jarvis está encerrando (Sair da bandeja, Cmd+Q, Encerrar no Dock, fim de sessão)."""
    return _sair_mesmo


def _sair_pelo_sistema(app) -> None:
    """Cmd+Q, Encerrar no Dock e o fim de sessão chegam ao app como Quit. Fechar a janela só
    recolhe; sair pelo sistema é sair. Sem isto o HUD recusava o fechamento, a ilha aparecia no
    lugar dele, e o Qt desistia de encerrar porque ainda havia uma janela à vista."""
    from PySide6.QtCore import QTimer

    def _pediram() -> None:
        global _sair_mesmo
        if not _sair_mesmo:
            _sair_mesmo = True
            # Se algo ainda recusar (a tela da Sentinela cobrindo o Mac), fechar volta a recolher.
            QTimer.singleShot(3000, _desistiu)

    def _desistiu() -> None:
        global _sair_mesmo
        _sair_mesmo = False

    app.ao_pedir_saida = _pediram


def _recolher_no_fechar(janela, icone) -> None:
    """No Windows, fechar a janela recolhe para a bandeja. No Mac, fechar encerra o Jarvis: quem
    quer o Jarvis recolhido minimiza, ou deixa ele calado, e ele vira a ilha no entalhe."""
    from PySide6.QtCore import QEvent, QObject, QTimer
    from PySide6.QtWidgets import QApplication

    class _Filtro(QObject):
        def eventFilter(self, obj, ev):
            global _sair_mesmo
            if ev.type() == QEvent.Type.Close and not _sair_mesmo and sys.platform == "darwin":
                _sair_mesmo = True
                print("[Jarvis] janela fechada: encerrando.")
                app = QApplication.instance()
                if app is not None:
                    QTimer.singleShot(0, app.quit)
                return False
            if ev.type() == QEvent.Type.Close and not _sair_mesmo:
                ev.ignore()
                janela.hide()
                aviso = getattr(janela, "_ao_recolher", None)
                if callable(aviso):
                    aviso()
                icone.showMessage(NOME, "Janela fechada. Duas palmas me abrem.", _icone(), 3000)
                return True
            return False

    janela._filtro_bandeja = _Filtro(janela)
    janela.installEventFilter(janela._filtro_bandeja)


def _pythonw() -> Path:
    from jarvis.plataforma import python_do_ambiente
    alvo = python_do_ambiente(PROGRAMA / ".venv", sem_console=True)
    return alvo if alvo.exists() else Path(sys.executable)


def _pastas_atalho() -> list[Path]:
    saida = []
    casa = Path.home()
    for candidato in (casa / "Desktop", casa / "OneDrive" / "Desktop"):
        if candidato.is_dir():
            saida.append(candidato)
            break
    dados = os.environ.get("APPDATA")
    if dados:
        menu = Path(dados) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        if menu.is_dir():
            saida.append(menu)
    return saida


def instalar() -> list[str]:
    """Cria os atalhos do aplicativo. Devolve onde cada um ficou."""
    if sys.platform == "darwin":
        from jarvis.mac import instalar_app
        return instalar_app()
    if os.name != "nt":
        return []
    alvo = _pythonw()
    roteiro = PROGRAMA / "iniciar.py"
    feitos = []
    for pasta in _pastas_atalho():
        atalho = pasta / f"{NOME}.lnk"
        comando = (
            "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}'); "
            "$s.TargetPath = '{alvo}'; "
            "$s.Arguments = '\"{roteiro}\"'; "
            "$s.WorkingDirectory = '{casa}'; "
            "$s.IconLocation = '{icone}'; "
            "$s.Description = 'Jarvis — assistente pessoal'; "
            "$s.Save()"
        ).format(lnk=atalho, alvo=alvo, roteiro=roteiro, casa=PROGRAMA,
                 icone=ICONE if ICONE.is_file() else alvo)
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", comando],
                check=True, capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            feitos.append(str(atalho))
        except Exception as exc:
            print(f"[Jarvis] atalho em {pasta} não saiu: {exc}")
    return feitos


def reiniciar() -> None:
    """Fecha este processo e abre o Jarvis de novo, já com a configuração nova."""
    pythonw = str(_pythonw())
    pasta = str(PROGRAMA)
    script = str(PROGRAMA / "iniciar.py")
    # Espera este processo sair de fato. Com um intervalo fixo o novo podia
    # chegar antes e esbarrar na trava de instância única.
    if os.name != "nt":
        abrir = [pythonw, script]
        if INSTALADO and sys.platform == "darwin":
            # Pelo .app, e não pelo Python: as permissões de microfone e câmera são dadas a ele.
            from jarvis.mac import app_instalado
            abrir = ["/usr/bin/open", "-n", str(app_instalado())]
        codigo = (
            "import os, time, subprocess\n"
            "fim = time.time() + 20\n"
            "while time.time() < fim:\n"
            "    try:\n"
            f"        os.kill({os.getpid()}, 0)\n"
            "    except OSError:\n"
            "        break\n"
            "    time.sleep(0.2)\n"
            "time.sleep(0.5)\n"
            f"subprocess.Popen({abrir!r}, cwd={pasta!r}, start_new_session=True)\n"
        )
    else:
        codigo = None
    codigo = codigo or (
        "import ctypes, time, subprocess\n"
        "from ctypes import wintypes\n"
        "k = ctypes.WinDLL('kernel32')\n"
        "k.OpenProcess.restype = wintypes.HANDLE\n"
        "k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]\n"
        "k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]\n"
        f"h = k.OpenProcess(0x00100000, False, {os.getpid()})\n"
        "k.WaitForSingleObject(h, 20000) if h else time.sleep(2)\n"
        "time.sleep(0.5)\n"
        f"subprocess.Popen([{pythonw!r}, {script!r}], cwd={pasta!r})\n"
    )
    flags = 0
    if os.name == "nt":
        flags = 0x00000008 | 0x00000200 | 0x08000000
    subprocess.Popen(
        [pythonw, "-c", codigo],
        cwd=pasta,
        creationflags=flags,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    fechar()


def fechar() -> None:
    """Encerra o Jarvis. Pode ser chamado de qualquer thread."""
    global _sair_mesmo
    _sair_mesmo = True
    try:
        from PySide6.QtCore import Qt, QMetaObject
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
    except Exception:
        app = None
    if app is None:
        _fechar_o_que_abri()
        os._exit(0)
    QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)
