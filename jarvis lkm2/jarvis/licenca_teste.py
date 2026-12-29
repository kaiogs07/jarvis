"""A chave de teste: vale em um computador só, com internet, e quem convidou pode cortar.

Colar a chave prende ela a este computador no site, que devolve um passe assinado por um dia. O Jarvis renova o passe
sozinho; sem um passe em dia, ele abre na versão grátis. Nada é apagado: com o passe de volta, tudo volta.
As chaves de quem comprou não passam por aqui.

Para o site vai a chave e uma marca deste computador, que não diz qual ele é nem de quem.
"""

from __future__ import annotations

import binascii
import hashlib
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import HTTPError

from jarvis.arquivo import Ilegivel, gravar_json, ler_json

_CONTEXTO = b"jarvis-passe-1\n"
_FOLGA = 600               # segundos que o relógio deste computador pode estar atrás do relógio do site
_ESPERA_AO_ABRIR = 6
_DE_NOVO = 60              # ao abrir, os vários processos do Jarvis não repetem a pergunta que acabou de falhar
INTERVALO, SEM_PASSE = 3 * 3600, 15 * 60

_trava = threading.RLock()
_parar = threading.Event()
_thread: threading.Thread | None = None


class Recusada(Exception):
    """O site disse não. O texto é para mostrar à pessoa."""


class Fora(Exception):
    """Não deu para falar com o site."""


# ---------------------------------------------------------------- este computador
def _identidade() -> str:
    if sys.platform == "darwin":
        saida = subprocess.run(["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture_output=True,
                               text=True, timeout=10, check=True).stdout
        return next((linha.split('"')[3] for linha in saida.splitlines() if '"IOPlatformUUID"' in linha), "")
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as aberta:
            return str(winreg.QueryValueEx(aberta, "MachineGuid")[0])
    return Path("/etc/machine-id").read_text(encoding="utf-8")


def computador() -> str:
    """A marca deste computador, ou '' se ele não se identifica."""
    try:
        quem = _identidade().strip().lower()
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return ""
    return hashlib.sha256(f"jarvis-computador\n{quem}".encode()).hexdigest() if quem else ""


# ---------------------------------------------------------------- o passe
def _passe_serve(passe, numero: str) -> bool:
    from jarvis import licenca
    try:
        prefixo, dados, assinatura = str(passe or "").split(".")
        dados, assinatura = licenca._do_texto(dados), licenca._do_texto(assinatura)
        if prefixo != "PASSE1" or not licenca._confere(dados, assinatura, _CONTEXTO):
            return False
        campos = json.loads(dados)
        return (campos["i"] == numero and campos["de"] - _FOLGA <= time.time() <= campos["ate"]
                and campos["c"] == computador())
    except (ValueError, KeyError, TypeError, binascii.Error):
        return False


def _guardado() -> dict:
    from jarvis import licenca
    try:
        dados = ler_json(licenca.ARQUIVO)
    except Ilegivel:
        dados = None
    return dados if isinstance(dados, dict) else {}


def aberta(numero: str) -> bool:
    """O passe guardado abre a versão completa agora. Só olha o arquivo."""
    return _passe_serve(_guardado().get("passe"), numero)


def recusa() -> str:
    return str(_guardado().get("recusa") or "")


def _pedir_passe(chave: str, numero: str, espera: float) -> str:
    from jarvis.site import pedir
    quem = computador()
    if not quem:
        raise Recusada("Não consegui identificar este computador para ativar a chave de teste.")
    try:
        passe = pedir("ativar", chave, {"computador": quem}, espera).get("passe")
    except HTTPError as erro:
        try:
            motivo = json.loads(erro.read(4096)).get("recusa") if erro.code == 403 else None
        except (OSError, ValueError, AttributeError):
            motivo = None
        finally:
            erro.close()
        if motivo:
            raise Recusada(" ".join(str(motivo).split())[:200]) from None
        raise Fora from None
    except (OSError, ValueError, AttributeError):
        raise Fora from None
    if not _passe_serve(passe, numero):
        raise Recusada("A data ou a hora deste computador parecem erradas. Acerte o relógio e tente de novo.")
    return passe


def ativar(chave: str, numero: str) -> dict:
    """O que guardar ao lado da chave recém-colada. Levanta Recusada ou Fora."""
    return {"passe": _pedir_passe(chave, numero, 12)}


def renovar(espera: float = 12) -> None:
    """Troca o passe guardado por um novo. Uma recusa o apaga; sem internet, o que há continua até acabar."""
    from jarvis import licenca
    chave = _guardado().get("chave")

    def guardar(novo: dict) -> None:
        with _trava:
            if _guardado().get("chave") == chave:         # a pessoa pode ter colado outra chave no meio
                gravar_json(licenca.ARQUIVO, novo)

    try:
        passe = _pedir_passe(chave, licenca.ler(chave).numero, espera)
    except Recusada as motivo:
        guardar({"chave": chave, "recusa": str(motivo)})
        raise
    except Fora:
        guardar({**_guardado(), "tentado": int(time.time())})
        raise
    guardar({"chave": chave, "passe": passe})


def abrir(numero: str) -> bool:
    """Ao abrir o Jarvis: com o passe em dia não usa a internet; sem ele, tenta um novo, sem demorar."""
    if aberta(numero):
        return True
    if 0 <= time.time() - float(_guardado().get("tentado") or 0) < _DE_NOVO:
        return False
    try:
        renovar(_ESPERA_AO_ABRIR)
    except (Recusada, Fora, OSError):
        return False
    return True


# ---------------------------------------------------------------- com o Jarvis aberto
def _avisar(texto: str) -> None:
    from jarvis import lembretes
    lembretes.anunciar("Chave de teste", texto, "[AVISO] Diga agora ao usuário, em uma frase curta e natural no idioma "
                       f"dele: {json.dumps(texto, ensure_ascii=False)} Não chame ferramentas.")


def _voltar_para_a_gratis(motivo: str) -> None:
    _avisar(f"{motivo} Vou reiniciar na versão grátis. Nada seu foi apagado.")
    if not _parar.wait(20):
        from jarvis.aplicativo import reiniciar
        reiniciar()


def verificar(faltas: int = 0) -> int:
    """Uma rodada. Devolve quantas seguidas ficaram sem passe e sem site: uma só pode ser o computador acordando."""
    import jarvis
    from jarvis import licenca
    minha = licenca.guardada()
    if minha is None or not minha.teste:
        return 0
    antes = aberta(minha.numero)
    try:
        if minha.vencida():
            raise Recusada("A chave de teste venceu.")
        renovar()
    except Recusada as motivo:
        if jarvis.completo():
            _voltar_para_a_gratis(str(motivo))
        return 0
    except Fora:
        if aberta(minha.numero):
            return 0
        if faltas and jarvis.completo():
            _voltar_para_a_gratis("Faz mais de um dia que não consigo confirmar a chave de teste pela internet.")
        return faltas + 1
    if not antes and not jarvis.completo() and jarvis.tem_pago():
        _avisar("Sua chave de teste foi confirmada. Reinicie o Jarvis para voltar à versão completa.")
    return 0


def _rodar() -> None:
    from jarvis import licenca
    faltas, espera = 0, SEM_PASSE
    while not _parar.wait(espera):
        try:
            faltas = verificar(faltas)
            minha = licenca.guardada()
            espera = INTERVALO if minha is None or not minha.teste or aberta(minha.numero) else SEM_PASSE
        except Exception as erro:
            print(f"[Licença] não consegui verificar a chave de teste: {type(erro).__name__}")
            espera = SEM_PASSE


def iniciar() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    _parar.clear()
    _thread = threading.Thread(target=_rodar, daemon=True, name="chave-de-teste")
    _thread.start()


def encerrar() -> None:
    _parar.set()
