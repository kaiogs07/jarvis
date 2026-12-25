"""Diagnóstico local sob demanda. As sondas não abrem fluxos de áudio ou vídeo."""

from __future__ import annotations

import ipaddress
import re
import socket
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path

from jarvis import parte
from jarvis.configuracao import DADOS, NOSSO

MODULOS = (
    ("voz", "Sessão de voz"),
    ("microfone", "Microfone"),
    ("audio", "Saída de áudio"),
    ("camera", "Câmera"),
    ("cpu", "Processador"),
    ("ram", "Memória RAM"),
    ("disco", "Armazenamento"),
    ("rede", "Rede local"),
    ("memoria", "Memória do Jarvis"),
    ("paineis", "Painéis"),
)

STATUS = {"ok": "OK", "atencao": "Atenção", "inativo": "Inativo", "indisponivel": "Indisponível"}
SCHEMA = {"type": "OBJECT", "properties": {}}
DESCRICAO = (
    "Executa o check-up do sistema e abre o diagnóstico animado em tela cheia no desktop. "
    "Use quando o usuário pedir 'system check', 'check-up do sistema' ou 'verifique o sistema'. "
    "Aguarde o resultado e diga um resumo curto após a apresentação, incluindo alertas e itens não verificados."
)


def pedido_direto(texto: str) -> bool:
    sem_acentos = "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))
    frase = re.sub(r"[^a-z0-9]+", " ", sem_acentos).strip()
    return bool(re.fullmatch(
        r"(?:jarvis )?(?:(?:faz|faca|rode|execute|abre|abra|inicia|inicie) (?:o |um )?)?"
        r"(?:system check|check ?up(?: do sistema)?|diagnostico do sistema|verificacao do sistema|verifi(?:que|ca) o sistema)"
        r"(?: jarvis)?", frase,
    ))


def _voz(estado: str, mudo: bool) -> tuple[str, str]:
    if estado in {"OFFLINE", "DISCONNECTED", "SHUTDOWN", "OFF"}:
        return "atencao", "Sessão desconectada"
    if estado == "INITIALISING":
        return "indisponivel", "Sessão iniciando"
    if estado == "SLEEPING":
        return "inativo", "Em espera pela palavra de ativação"
    if mudo or estado == "MUTED":
        return "inativo", "Microfone silenciado no Jarvis"
    if estado in {"LISTENING", "SPEAKING", "THINKING", "PROCESSING"}:
        return "ok", "Sessão ativa"
    return "indisponivel", "Estado da sessão desconhecido"


def _audio(tipo: str) -> tuple[str, str]:
    import sounddevice as sd

    try:
        dispositivo = sd.query_devices(kind=tipo)
    except sd.PortAudioError:
        if not sd.query_devices():
            return "atencao", "Nenhum dispositivo de áudio detectado"
        return "atencao", "Dispositivo padrão indisponível"
    return "ok", f"Padrão do sistema · {dispositivo['name']}"


def _camera() -> tuple[str, str]:
    from jarvis.ajustes import carregar

    if not (carregar().get("privacidade") or {}).get("camera", True):
        return "inativo", "Câmera desativada nos ajustes"
    from PySide6.QtMultimedia import QMediaDevices

    cameras = QMediaDevices.videoInputs()
    if not cameras:
        return "atencao", "Nenhuma câmera detectada"
    return "ok", cameras[0].description() if len(cameras) == 1 else f"{len(cameras)} câmeras detectadas"


def _uso(pct: float, grandeza: str) -> tuple[str, str]:
    return ("atencao" if pct >= 90 else "ok"), f"{pct:.0f}% {grandeza}"


def _rede(psutil) -> tuple[str, str]:
    interfaces = psutil.net_if_stats()
    ativas = 0
    for nome, enderecos in psutil.net_if_addrs().items():
        if nome not in interfaces or not interfaces[nome].isup:
            continue
        ips = (ipaddress.ip_address(e.address.split("%", 1)[0]) for e in enderecos
               if e.family in {socket.AF_INET, socket.AF_INET6})
        if any(not (ip.is_loopback or ip.is_unspecified) for ip in ips):
            ativas += 1
    if not ativas:
        return "atencao", "Sem interface ativa com endereço IP"
    return "ok", "1 interface com IP" if ativas == 1 else f"{ativas} interfaces com IP"


def _memoria(arquivo: Path) -> tuple[str, str]:
    if not arquivo.is_file():
        return "inativo", "Banco local ainda não inicializado"
    with closing(sqlite3.connect(arquivo.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("SELECT 1 FROM lembrancas LIMIT 1").fetchone()
    return "ok", "Banco local acessível"


def _paineis() -> tuple[str, str]:
    servico = parte("paineis.servico")
    if not servico.ligado():
        return "inativo", "Painéis desligados nos ajustes"
    if servico.disponivel():
        return "ok", "Gerenciador de painéis pronto"
    return "indisponivel", servico.motivo_indisponivel()


def _hardware(id_: str) -> tuple[str, str]:
    import psutil

    if id_ == "cpu":
        return _uso(psutil.cpu_percent(interval=0.25), "de uso na amostra")
    if id_ == "ram":
        return _uso(psutil.virtual_memory().percent, "em uso")
    if id_ == "disco":
        return _uso(psutil.disk_usage(str(NOSSO)).percent, "ocupado no volume do Jarvis")
    return _rede(psutil)


def verificar(estado: str, mudo: bool) -> list[dict]:
    sondas = {
        "voz": lambda: _voz(estado, mudo),
        "microfone": lambda: _audio("input"),
        "audio": lambda: _audio("output"),
        "camera": _camera,
        "cpu": lambda: _hardware("cpu"),
        "ram": lambda: _hardware("ram"),
        "disco": lambda: _hardware("disco"),
        "rede": lambda: _hardware("rede"),
        "memoria": lambda: _memoria(DADOS / "memoria" / "memoria.sqlite3"),
        "paineis": _paineis,
    }
    itens = []
    for id_, nome in MODULOS:
        if id_ == "paineis" and parte("paineis.servico") is None:
            continue
        try:
            status, detalhe = sondas[id_]()
        except Exception:
            status, detalhe = "indisponivel", "Falha ao consultar este módulo"
        itens.append({"id": id_, "nome": nome, "status": status, "detalhe": detalhe})
    return itens


def ferramenta(parameters: dict, player=None, session_memory=None) -> str:
    abrir = getattr(player, "checkup_sistema", None)
    if not callable(abrir):
        return "Interface de diagnóstico indisponível."
    try:
        itens = abrir()
    except TimeoutError:
        return "O diagnóstico ainda não devolveu resultados. Consulte o andamento na janela."
    problemas = [f"{item['nome']} ({STATUS[item['status']]})" for item in itens if item["status"] != "ok"]
    aprovados = len(itens) - len(problemas)
    base = f"Check-up concluído. {aprovados} de {len(itens)} módulos sem alertas."
    return f"{base} Outros estados: {', '.join(problemas)}." if problemas else base
