"""O botão Atualizar: traz só o que mudou, sem baixar o instalador de novo.

Um arquivo por versão, igual para Windows, Mac e Linux: uma linha que o identifica, uma ficha assinada (a versão, o tamanho e a
marca de tudo o que se baixa) e, depois dela, o código. O da grátis fica na página de versões do projeto; o da completa,
no site, para quem tem chave. A ficha só vale assinada por quem faz o Jarvis, e nada é aberto antes de conferir com ela.

O código novo vai para a conta da pessoa, e o iniciar.py o escolhe na próxima vez: o programa instalado não é tocado, e
as permissões que o macOS deu a ele continuam. Quando a versão pede outro Python ou outros pacotes (a base mudou), o mesmo
botão baixa o instalador inteiro e o abre.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError

import jarvis
from jarvis.arquivo import Ilegivel, gravar_json, ler_json
from jarvis.configuracao import DADOS, INSTALADO, NOSSO, PROGRAMA
from jarvis.nucleo.assinatura import confere
from jarvis.site import abrir, abrir_publico, endereco

CHAVE_PUBLICA = "DCsr4pqHzmPGk8lJrNXt2wdxlVd_fLdY-d8NFzr6DlA"        # só para atualizações; a das licenças é outra
LANCAMENTOS = "https://github.com/kaiogs07/jarvis/releases"
PACOTE = "Atualizacao.jarvis"              # o mesmo nome em toda versão: é por ele que se acha a mais nova
_MARCA, _CONTEXTO = "JARVISATU1", b"jarvis-atualizacao-1\n"
_FICHA_MAXIMA = 16 * 1024
_PEDACO = 256 * 1024
_TERMINA = {"windows": ".exe", "mac": ".dmg", "linux": ".deb"}
_NAO_ABRIU = 3                             # o mesmo limite do iniciar.py
_CONFIRMAR, _PRIMEIRA, _INTERVALO = 25, 90, 6 * 3600

VERSOES, BAIXADOS = DADOS / "versoes", DADOS / "baixados"
_ATUAL = VERSOES / "atual.json"

_trava = threading.RLock()
_parar = threading.Event()
_thread: threading.Thread | None = None
_estado = {"estado": "", "detalhe": "", "andamento": 0, "nova": "", "tamanho": 0}


class Falhou(Exception):
    """Não deu para atualizar. O texto é para mostrar à pessoa."""


@dataclass(frozen=True)
class Nova:
    versao: str
    base: str
    tamanho: int
    sha256: str
    comeco: int                            # onde o código começa no arquivo
    instaladores: dict


# ---------------------------------------------------------------- versões
def numero(versao: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,3}", versao):
        raise ValueError(f"versão estranha: {versao!r}")
    return tuple(int(parte) for parte in versao.split("."))


def minha() -> tuple[str, str]:
    """A versão aberta agora e a base dela. ('', '') quando roda pelo código do projeto."""
    if not INSTALADO:
        return "", ""
    linhas = [*(NOSSO / "instalado").read_text(encoding="utf-8").splitlines(), "", ""]
    return linhas[0].strip(), linhas[1].strip()


def _edicao() -> str:
    return "completa" if jarvis.tem_pago() else "gratis"


def _atual() -> dict:
    try:
        dito = ler_json(_ATUAL)
    except Ilegivel:
        dito = None
    return dito if isinstance(dito, dict) else {}


def _que_nao_abriu() -> str:
    """A última versão baixada, se ela tentou abrir e não conseguiu neste computador."""
    dito = _atual()
    return str(dito.get("versao") or "") if int(dito.get("tentativas") or 0) >= _NAO_ABRIU else ""


# ---------------------------------------------------------------- o arquivo
def ler_ficha(comeco: bytes, edicao: str, publica: str = "") -> Nova:
    """Confere a assinatura e lê a ficha. Levanta ValueError se não for uma atualização feita para esta edição."""
    marca, linha, *_ = comeco.split(b"\n", 2) if comeco.count(b"\n") >= 2 else (b"", b"")
    dados, _, assinatura = linha.partition(b".")
    if marca != _MARCA.encode():
        raise ValueError("não é uma atualização")
    dados, assinatura = (base64.urlsafe_b64decode(parte + b"=" * (-len(parte) % 4)) for parte in (dados, assinatura))
    chave = publica or CHAVE_PUBLICA
    if not confere(base64.urlsafe_b64decode(chave + "=" * (-len(chave) % 4)), _CONTEXTO + dados, assinatura):
        raise ValueError("a assinatura não confere")
    ficha = json.loads(dados)
    if ficha["edicao"] != edicao:
        raise ValueError("é de outra edição")
    numero(ficha["versao"])
    return Nova(ficha["versao"], ficha["base"], int(ficha["tamanho"]), ficha["sha256"], len(marca) + len(linha) + 2,
                ficha["instaladores"])


def _chave() -> str:
    from jarvis import licenca
    try:
        return str((ler_json(licenca.ARQUIVO) or {}).get("chave") or "")
    except Ilegivel:
        return ""


def _abrir(o_que: str, versao: str = "", de: int = 0, ate: int | None = None, espera: float = 15):
    """`o_que` é "atualizacao" ou o sistema de um instalador. Sem `versao`, é a mais nova."""
    faixa = {"Range": f"bytes={de}-{'' if ate is None else ate}"}
    if _edicao() == "completa":
        chave = _chave()
        if not chave:
            raise Falhou("Esta é a versão completa: ponha a sua chave em Ajustes › Ativação e tente de novo.")
        return abrir("atualizacao" if o_que == "atualizacao" else f"instalador/{o_que}", chave, None, espera, **faixa)
    onde = endereco("JARVIS_LANCAMENTOS", LANCAMENTOS)
    nome = PACOTE if o_que == "atualizacao" else _instalador(versao, o_que)
    return abrir_publico(f"{onde}/download/v{versao}/{nome}" if versao else f"{onde}/latest/download/{nome}", espera, **faixa)


def _instalador(versao: str, sistema: str) -> str:
    """O nome do instalador da grátis na página de versões. É o que o vender/montar.py dá."""
    return f"Jarvis-{versao}{'-Instalar' if sistema == 'windows' else ''}{_TERMINA[sistema]}"


def _explicar(erro: Exception) -> Falhou:
    if isinstance(erro, HTTPError) and erro.code in (401, 403):
        return Falhou("Sua chave não está liberada para baixar atualizações. Fale com o suporte.")
    if isinstance(erro, HTTPError) and erro.code == 404:
        return Falhou("Esta versão ainda não está pronta para baixar. Tente mais tarde.")
    return Falhou("Não consegui baixar. Confira a internet e tente de novo.")


def procurar() -> Nova | None:
    """A versão mais nova que a daqui, ou None. Só lê o começo do arquivo."""
    try:
        with _abrir("atualizacao", ate=_FICHA_MAXIMA - 1) as resposta:
            nova = ler_ficha(resposta.read(_FICHA_MAXIMA), _edicao())
    except HTTPError as erro:
        erro.close()
        if erro.code == 404:                # ainda não há nenhuma publicada
            return None
        raise _explicar(erro) from None
    except (ValueError, KeyError, TypeError):
        raise Falhou("O arquivo de atualização não passou na conferência. Avise o suporte.") from None
    except (OSError, HTTPException):
        raise Falhou("Não consegui procurar atualizações. Confira a internet e tente de novo.") from None
    # Uma versão pode sair para um sistema antes de sair para outro: sem instalador para este, o código também não serve.
    return nova if _sistema() in nova.instaladores and numero(nova.versao) > numero(minha()[0]) else None


def _baixar(o_que: str, nova: Nova, destino: Path, tamanho: int, sha256: str, comeco: int = 0) -> None:
    """Baixa e confere. Se a internet cair, a próxima vez continua de onde parou."""
    BAIXADOS.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(BAIXADOS).free < tamanho * 4:
        raise Falhou(f"Falta espaço no disco: libere pelo menos {max(1, tamanho * 4 // 10 ** 9)} GB e tente de novo.")
    parcial = destino.with_name(destino.name + ".parte")
    if parcial.is_file() and parcial.stat().st_size > tamanho:
        parcial.unlink()
    try:
        if (tem := parcial.stat().st_size if parcial.is_file() else 0) < tamanho:
            with _abrir(o_que, nova.versao, comeco + tem, comeco + tamanho - 1, 30) as resposta:
                if resposta.status != 206:       # mandou do começo: pula o que não é o código
                    tem = 0
                    resposta.read(comeco)
                with open(parcial, "ab" if tem else "wb") as arquivo:
                    while tem < tamanho and (pedaco := resposta.read(min(_PEDACO, tamanho - tem))):
                        arquivo.write(pedaco)
                        tem += len(pedaco)
                        _dizer(andamento=min(99, tem * 100 // tamanho))
        if tem < tamanho:
            raise OSError("a resposta acabou antes")
    except HTTPError as erro:
        erro.close()
        raise _explicar(erro) from None
    except (OSError, HTTPException) as erro:
        raise _explicar(erro) from None
    with open(parcial, "rb") as arquivo:
        if hashlib.file_digest(arquivo, "sha256").hexdigest() != sha256:
            arquivo.close()
            parcial.unlink()
            raise Falhou("O arquivo chegou com defeito e foi descartado. Tente de novo.")
    _trocar(parcial, destino)


def _trocar(de: Path, para: Path) -> None:
    """O antivírus do Windows segura por instantes o que acabou de ser gravado."""
    for vez in range(20):
        try:
            os.replace(de, para)
            return
        except PermissionError:
            if vez == 19:
                raise
            time.sleep(0.25)


# ---------------------------------------------------------------- só o código
def guardar_codigo(pacote: Path, nova: Nova) -> Path:
    """Abre o pacote na pasta das versões e o deixa escolhido para a próxima vez."""
    destino, obra = VERSOES / nova.versao, VERSOES / f".{nova.versao}"
    shutil.rmtree(obra, ignore_errors=True)
    obra.mkdir(parents=True)
    with zipfile.ZipFile(pacote) as junto:
        for item in junto.infolist():
            nome = PurePosixPath(item.filename)
            if nome.is_absolute() or ".." in nome.parts or "\\" in item.filename or ":" in item.filename:
                raise ValueError(f"caminho estranho no pacote: {item.filename}")
            feito = Path(junto.extract(item, obra))
            if os.name == "posix" and item.external_attr >> 16 & 0o111 and feito.is_file():
                feito.chmod(0o755)
    if (obra / "instalado").read_text(encoding="utf-8").split() != [nova.versao, nova.base]:
        raise ValueError("o pacote não é o da ficha")
    (obra / "programa").write_text(str(PROGRAMA), encoding="utf-8")
    shutil.rmtree(destino, ignore_errors=True)
    _trocar(obra, destino)
    gravar_json(_ATUAL, {"versao": nova.versao, "tentativas": 0})
    pacote.unlink(missing_ok=True)
    return destino


# ---------------------------------------------------------------- o instalador inteiro
_TROCAR_O_APP = """
n=0; while kill -0 "$PID" 2>/dev/null && [ $n -lt 150 ]; do sleep 0.2; n=$((n+1)); done; sleep 1
if mv "$APP" "$APP.antigo" && mv "$APP.novo" "$APP"; then rm -rf "$APP.antigo"
else
  [ -d "$APP" ] || mv "$APP.antigo" "$APP"
  rm -rf "$APP.novo"; open "$DMG"
fi
open -n "$APP"
"""


def _abrir_instalador(instalador: Path) -> None:
    if sys.platform == "win32":
        subprocess.Popen([str(instalador), "/ATUALIZAR"], creationflags=0x00000008 | 0x00000200, close_fds=True)
        return
    if sys.platform != "darwin":
        _instalar_deb(instalador)
        return
    from jarvis.mac import app_instalado
    app, ponto = app_instalado(), BAIXADOS / "disco"
    novo = app.with_name(app.name + ".novo")
    ponto.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["/usr/bin/hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(ponto), str(instalador)],
                       check=True, capture_output=True, timeout=300)
        try:
            shutil.rmtree(novo, ignore_errors=True)
            subprocess.run(["/usr/bin/ditto", str(ponto / "Jarvis.app"), str(novo)], check=True, capture_output=True, timeout=900)
            subprocess.run(["/usr/bin/codesign", "--verify", str(novo)], check=True, capture_output=True, timeout=300)
        finally:
            subprocess.run(["/usr/bin/hdiutil", "detach", "-force", str(ponto)], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        shutil.rmtree(novo, ignore_errors=True)
        subprocess.Popen(["/usr/bin/open", str(instalador)])
        raise Falhou("O macOS não deixou trocar o Jarvis sozinho. Abri o instalador: feche o Jarvis e arraste o novo "
                     "para Aplicativos.") from None
    subprocess.Popen(["/bin/sh", "-c", _TROCAR_O_APP], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     env={**os.environ, "PID": str(os.getpid()), "APP": str(app), "DMG": str(instalador)})


_ABRIR_DE_NOVO = 'n=0; while kill -0 "$PID" 2>/dev/null && [ $n -lt 150 ]; do sleep 0.2; n=$((n+1)); done; exec /usr/bin/jarvis'


def _instalar_deb(pacote: Path) -> None:
    """Pelo apt, que traz junto o que faltar. Quem pede a senha de administrador é o próprio Linux."""
    try:
        feito = subprocess.run(["pkexec", "/usr/bin/apt-get", "install", "--yes", str(pacote)], capture_output=True, timeout=1800)
    except (OSError, subprocess.SubprocessError):
        feito = None
    if feito is None or feito.returncode:
        guardado = Path.home() / pacote.name               # fora da pasta de downloads do Jarvis, que é apagada sozinha
        shutil.copy2(pacote, guardado)
        raise Falhou(f"O Linux não deixou instalar a versão nova. Deixei o instalador em {guardado}: feche o Jarvis e abra-o.")
    subprocess.Popen(["/bin/sh", "-c", _ABRIR_DE_NOVO], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, "PID": str(os.getpid())})


# ---------------------------------------------------------------- o botão
def _dizer(**novo) -> None:
    with _trava:
        _estado.update(novo)


def _achou(nova: Nova | None) -> None:
    if nova is None:
        _dizer(estado="em_dia", nova="", tamanho=0, detalhe="Você está com a versão mais nova.")
        return
    inteiro = _pede_instalador(nova)
    tamanho = int(nova.instaladores[_sistema()]["tamanho"]) if inteiro else nova.tamanho
    _dizer(estado="tem_nova", nova=nova.versao, tamanho=tamanho, detalhe=f"A versão {nova.versao} está pronta para baixar.")


def _sistema() -> str:
    return {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")


def _pede_instalador(nova: Nova) -> bool:
    return not nova.base or nova.base != minha()[1] or nova.versao == _que_nao_abriu() or _mudou_o_linux(nova)


def _mudou_o_linux(nova: Nova) -> bool:
    """O Linux tem peças só dele no instalador. A marca delas é a terceira linha do `instalado` que veio no pacote."""
    if _sistema() != "linux":
        return False
    linhas = [*(PROGRAMA / "instalado").read_text(encoding="utf-8").splitlines(), "", "", ""]
    return nova.instaladores["linux"].get("base") != linhas[2].strip()


def situacao() -> dict:
    """O que a página mostra."""
    with _trava:
        dito = dict(_estado)
    ruim = _que_nao_abriu()
    if not INSTALADO:
        dito.update(estado="codigo", detalhe="Este Jarvis roda pela pasta do projeto e não se atualiza por aqui.")
    elif ruim and ruim != minha()[0] and dito["estado"] in ("", "tem_nova"):
        dito["detalhe"] = f"A versão {ruim} não abriu neste computador e eu voltei para a anterior. Atualizar de novo baixa o instalador inteiro."
    return {"versao": minha()[0], **dito, "ocupado": dito["estado"] in ("procurando", "baixando", "instalando")}


def olhar() -> dict:
    """Procura agora, sem baixar."""
    if not INSTALADO or situacao()["ocupado"]:
        return situacao()
    _dizer(estado="procurando", detalhe="Procurando uma versão nova…")
    try:
        _achou(procurar())
    except Falhou as motivo:
        _dizer(estado="falhou", detalhe=str(motivo))
    return situacao()


def atualizar() -> dict:
    """Procura, baixa, troca e reinicia, por trás. A página acompanha pela `situacao`."""
    with _trava:
        if INSTALADO and not situacao()["ocupado"]:
            _dizer(estado="procurando", andamento=0, detalhe="Procurando uma versão nova…")
            threading.Thread(target=_atualizar, daemon=True, name="atualizar").start()
    return situacao()


def _atualizar() -> None:
    from jarvis import aplicativo
    try:
        nova = procurar()
        _achou(nova)
        if nova is None:
            return
        inteiro = _pede_instalador(nova)
        _dizer(estado="baixando", andamento=0, detalhe=f"Baixando a versão {nova.versao}…")
        if inteiro:
            ficha = nova.instaladores[_sistema()]
            arquivo = BAIXADOS / f"Jarvis-{nova.versao}{_TERMINA[_sistema()]}"
            _baixar(_sistema(), nova, arquivo, int(ficha["tamanho"]), ficha["sha256"])
        else:
            arquivo = BAIXADOS / f"{nova.versao}.zip"
            _baixar("atualizacao", nova, arquivo, nova.tamanho, nova.sha256, nova.comeco)
        _dizer(estado="instalando", andamento=100, detalhe="Instalando. O Jarvis vai fechar e abrir de novo.")
        if inteiro:
            _abrir_instalador(arquivo)
        else:
            guardar_codigo(arquivo, nova)
        print(f"[Atualização] {minha()[0]} → {nova.versao}")
        time.sleep(1.5)                     # o tempo de a página mostrar o que vai acontecer
        aplicativo.fechar() if inteiro else aplicativo.reiniciar()
    except Falhou as motivo:
        _dizer(estado="falhou", detalhe=str(motivo))
    except Exception as erro:
        print(f"[Atualização] parou: {type(erro).__name__}: {erro}")
        _dizer(estado="falhou", detalhe="Não consegui instalar a atualização. O Jarvis continua como estava; tente de novo.")


# ---------------------------------------------------------------- com o Jarvis aberto
def abriu_bem() -> None:
    """Esta versão abriu: zera a conta do iniciar.py."""
    dito = _atual()
    if _baixada() and dito.get("versao") == _baixada() and dito.get("tentativas"):
        gravar_json(_ATUAL, {**dito, "tentativas": 0})


def _baixada() -> str:
    """A pasta da versão aberta, se ela veio pelo botão. '' na que veio no instalador."""
    return NOSSO.name if INSTALADO and NOSSO != PROGRAMA else ""


def arrumar() -> None:
    """Apaga as versões baixadas que não servem mais e o que sobrou dos downloads."""
    aqui, dito, ruim = _baixada(), _atual(), _que_nao_abriu()
    if not aqui and dito and ruim in ("", minha()[0]):       # um instalador mais novo passou por cima
        _ATUAL.unlink(missing_ok=True)
    if VERSOES.is_dir():
        for pasta in VERSOES.iterdir():
            if pasta.is_dir() and re.fullmatch(r"\.?[\d.]+", pasta.name) and pasta.name != aqui:
                shutil.rmtree(pasta, ignore_errors=True)
    shutil.rmtree(BAIXADOS, ignore_errors=True)


def _rodar() -> None:
    if _parar.wait(_CONFIRMAR):
        return
    avisada = _que_nao_abriu()
    try:
        abriu_bem()
        if not situacao()["ocupado"]:
            arrumar()
    except OSError as erro:
        print(f"[Atualização] não consegui arrumar as versões: {erro}")
    espera = _PRIMEIRA
    while not _parar.wait(espera):
        espera = _INTERVALO
        dito = olhar()
        if dito["estado"] == "tem_nova" and dito["nova"] != avisada:
            avisada = dito["nova"]
            from jarvis.aplicativo import notificar
            notificar("Atualização do Jarvis", f"A versão {avisada} está pronta. Abra Ajustes › Atualização e clique em Atualizar.")


def iniciar() -> None:
    global _thread
    if not INSTALADO or _thread and _thread.is_alive():
        return
    _parar.clear()
    _thread = threading.Thread(target=_rodar, daemon=True, name="atualizacao")
    _thread.start()


def encerrar() -> None:
    _parar.set()
