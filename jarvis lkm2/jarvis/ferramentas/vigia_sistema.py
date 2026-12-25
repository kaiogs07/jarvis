"""A saúde da máquina: responder "como está o computador?" e avisar quando algo aperta.

O aviso sai quando a situação muda, não quando o relógio bate: depois de avisar, a medida
precisa cair bem abaixo do limite para poder avisar de novo. Uma máquina que vive no limite
é avisada uma vez só. Memória cheia, que é o dia a dia de muita gente, tem ainda duas travas:
um aviso por dia e um por execução do Jarvis.

Quem fala é a voz. `conferir(registrar=False)` entrega o texto e só `confirmar()` conta o
aviso como dado; o que não pôde ser dito volta na conferência seguinte.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterable
from datetime import date
from pathlib import Path

from jarvis import ajustes, configuracao, plataforma
from jarvis.arquivo import Ilegivel, gravar_json, ler_json

# Na ordem em que entram no texto do aviso.
LIMITES = {"cpu": 95.0, "ram": 99.0, "temp": 88.0, "gpu": 98.0}
FOLGAS = {"cpu": 8.0, "ram": 30.0, "temp": 8.0, "gpu": 8.0}
DESCANSO_S = 1800
SEGUIDAS_DO_PROCESSADOR = 3
AMOSTRA_DO_VIGIA_S = 1.0
AMOSTRA_DA_RESPOSTA_S = 0.2
GB = 1024 ** 3

_CABECALHO = ("[SYSTEM_ALERT] Aviso automático deste computador; não é fala da pessoa. Diga cada item abaixo em uma frase "
              "curta, no idioma da conversa, e depois não insista no assunto.")
_RECADOS = {
    "cpu": "Processador em {:.0f}%, e isso já dura alguns minutos. Diga o valor e dê uma sugestão prática para baixar.",
    "ram": "Memória em {:.0f}%. Diga só o valor; depois o assunto está encerrado até a pessoa perguntar.",
    "temp": "Temperatura em {:.0f} °C. Diga o valor, que é alto demais para a máquina, e dê uma sugestão prática para "
            "esfriar.",
    "gpu": "Placa de vídeo em {:.0f}%. Diga o valor só como informação, sem conselho.",
}


# ---------------------------------------------------------------- sensores

class _SemSensor(Exception):
    """Falta biblioteca, driver ou permissão: não adianta tentar de novo nesta execução."""


_SENSORES_NO_LINUX = ("coretemp", "k10temp", "zenpower", "cpu_thermal")
_sem_sensor: set[str] = set()


def _medir(nome: str, sensor: Callable[[], object]):
    """O que o sensor leu, ou None. A falha de um não derruba os outros."""
    if nome in _sem_sensor:
        return None
    try:
        return sensor()
    except _SemSensor as erro:
        _sem_sensor.add(nome)
        print(f"[vigia] {nome}: sem leitura nesta execução ({erro})")
    except Exception:
        pass
    return None


def _processador(amostra: float) -> float:
    import psutil
    # Amostra fechada: sem ela o psutil mede "desde a última chamada" desta thread, e a primeira vem zero.
    return float(psutil.cpu_percent(interval=amostra))


def _memoria():
    import psutil
    return psutil.virtual_memory()


def _temperatura() -> float | None:
    if plataforma.WINDOWS:
        return _temperatura_no_windows()
    if plataforma.LINUX:
        import psutil
        sensores = {nome: leituras for nome, leituras in psutil.sensors_temperatures().items() if leituras}
        escolhido = next((nome for nome in _SENSORES_NO_LINUX if nome in sensores), next(iter(sensores), None))
        return _mais_quente(leitura.current for leitura in sensores.get(escolhido, ()))
    return None


def _temperatura_no_windows() -> float | None:
    try:
        import pythoncom
        pythoncom.CoInitialize()
    except Exception as erro:
        raise _SemSensor(type(erro).__name__) from erro
    try:
        import wmi          # já fala com o COM ao ser importada
        # Sem guardar as zonas em variável: elas precisam sumir antes do CoUninitialize.
        return _mais_quente(zona.CurrentTemperature / 10 - 273.15
                            for zona in wmi.WMI(namespace="root/wmi").MSAcpi_ThermalZoneTemperature())
    except Exception as erro:
        raise _SemSensor(type(erro).__name__) from erro
    finally:
        pythoncom.CoUninitialize()


def _mais_quente(graus: Iterable[float | None]) -> float | None:
    return max((float(g) for g in graus if g is not None and 1 <= g <= 125), default=None)


def _placa_de_video() -> float | None:
    if plataforma.MAC:
        return None
    try:
        import pynvml
        pynvml.nvmlInit()
    except Exception as erro:
        raise _SemSensor(type(erro).__name__) from erro
    try:
        return float(pynvml.nvmlDeviceGetUtilizationRates(pynvml.nvmlDeviceGetHandleByIndex(0)).gpu)
    finally:
        pynvml.nvmlShutdown()


# ---------------------------------------------------------------- a resposta na hora

def estado_do_sistema() -> str:
    """Uma leitura de agora, em JSON. O que não deu para ler vem nulo."""
    memoria = _medir("ram", _memoria)
    return json.dumps({
        "processador_pct": _uma_casa(_medir("cpu", lambda: _processador(AMOSTRA_DA_RESPOSTA_S))),
        "memoria_pct": _uma_casa(memoria and memoria.percent),
        "memoria_usada_gb": _uma_casa(memoria and memoria.used / GB),
        "memoria_total_gb": _uma_casa(memoria and memoria.total / GB),
        "temperatura_c": _uma_casa(_medir("temp", _temperatura)),
        "placa_video_pct": _uma_casa(_medir("gpu", _placa_de_video)),
        "ligado_ha": _medir("ligado_ha", _ligado_ha),
        "processos": _medir("processos", _quantos_processos),
    }, ensure_ascii=False)


def _uma_casa(valor) -> float | None:
    return None if valor is None else round(float(valor), 1)


def _ligado_ha() -> str:
    import psutil
    minutos = int(max(0.0, time.time() - psutil.boot_time()) // 60)      # o relógio pode ter sido atrasado
    return f"{minutos // 60}h {minutos % 60}m"


def _quantos_processos() -> int:
    import psutil
    return len(psutil.pids())


# ---------------------------------------------------------------- ajustes e memória do dia

def _avisos_dos_ajustes() -> dict:
    try:
        avisos = ajustes.carregar().get("avisos")
    except Exception:
        avisos = None
    return avisos if isinstance(avisos, dict) else {}


def _limite(valor, padrao: float) -> float:
    try:
        numero = padrao if isinstance(valor, bool) else float(valor)
    except (TypeError, ValueError, OverflowError):
        return padrao
    return numero if 1 <= numero <= 150 else padrao


def _arquivo() -> Path:
    return configuracao.DADOS / "monitor.json"


def _do_dia() -> dict:
    try:
        dados = ler_json(_arquivo())
    except (Ilegivel, OSError):
        dados = None
    return dados if isinstance(dados, dict) else {}


def _memoria_ja_dita_hoje() -> bool:
    return _do_dia().get("ram") == date.today().isoformat()


def _anotar_memoria_dita() -> None:
    try:
        gravar_json(_arquivo(), {**_do_dia(), "ram": date.today().isoformat()})
    except Exception as erro:       # a trava por execução já evita a repetição
        print(f"[vigia] não gravei o aviso de memória: {type(erro).__name__}")


# ---------------------------------------------------------------- o vigia

class Vigia:
    """Um só por execução. `limites` e `ligado` em None vêm dos ajustes a cada conferência."""

    def __init__(self, limites: dict | None = None, ligado: bool | None = None):
        self._limites, self._ligado = limites, ligado
        self._trava = threading.Lock()
        self._dito_em: dict[str, float] = {}         # medida -> relógio do último aviso dado
        self._altas: set[str] = set()                # já avisadas, esperando cair
        self._processador_seguidas = 0
        self._memoria_dita = False
        self._pendentes: list[str] = []
        # Quem ouviu o aviso hoje não precisa ouvir de novo só porque o Jarvis reiniciou.
        if _memoria_ja_dita_hoje():
            self._altas.add("ram")

    def conferir(self, registrar: bool = True) -> str | None:
        """O texto para mandar ao modelo, ou None. Com registrar=False, só `confirmar` conta o aviso como dado."""
        try:
            return self._conferir(registrar)
        except Exception as erro:
            print(f"[vigia] conferência falhou: {type(erro).__name__}")
            return None

    def confirmar(self) -> None:
        """O último texto devolvido foi falado."""
        with self._trava:
            self._dar_por_ditas()

    def _conferir(self, registrar: bool) -> str | None:
        avisos = _avisos_dos_ajustes()
        if not self._esta_ligado(avisos):
            with self._trava:
                self._pendentes = []
            return None
        pedidos = avisos if self._limites is None else self._limites
        limites = {medida: _limite(pedidos.get(medida), padrao) for medida, padrao in LIMITES.items()}
        leituras = _leituras()
        with self._trava:
            self._soltar_quem_caiu(leituras, limites)
            self._contar_processador(leituras["cpu"], limites["cpu"])
            self._pendentes = [medida for medida in LIMITES
                               if leituras[medida] is not None and leituras[medida] >= limites[medida]
                               and self._pode_avisar(medida)]
            itens = [_RECADOS[medida].format(leituras[medida]) for medida in self._pendentes]
            if registrar:
                self._dar_por_ditas()
        return "\n".join([_CABECALHO, *itens]) if itens else None

    def _esta_ligado(self, avisos: dict) -> bool:
        if self._ligado is not None:
            return bool(self._ligado)
        sistema = avisos.get("sistema")
        return sistema is None or bool(sistema)

    def _soltar_quem_caiu(self, leituras: dict, limites: dict) -> None:
        """Roda em toda conferência: é com a medida baixa que esta conta importa."""
        self._altas -= {medida for medida, valor in leituras.items()
                        if valor is not None and valor < limites[medida] - FOLGAS[medida]}

    def _contar_processador(self, valor: float | None, limite: float) -> None:
        if valor is not None:
            self._processador_seguidas = self._processador_seguidas + 1 if valor >= limite else 0

    def _pode_avisar(self, medida: str) -> bool:
        if medida in self._altas:
            return False
        dito_em = self._dito_em.get(medida)
        if dito_em is not None and time.monotonic() - dito_em <= DESCANSO_S:
            return False
        if medida == "cpu":
            return self._processador_seguidas >= SEGUIDAS_DO_PROCESSADOR
        if medida == "ram":
            return not self._memoria_dita and not _memoria_ja_dita_hoje()
        return True

    def _dar_por_ditas(self) -> None:
        for medida in self._pendentes:
            self._dito_em[medida] = time.monotonic()
            self._altas.add(medida)
            if medida == "cpu":
                self._processador_seguidas = 0
            elif medida == "ram":
                self._memoria_dita = True
                _anotar_memoria_dita()
        self._pendentes = []


def _leituras() -> dict[str, float | None]:
    memoria = _medir("ram", _memoria)
    return {"cpu": _medir("cpu", lambda: _processador(AMOSTRA_DO_VIGIA_S)),
            "ram": memoria and float(memoria.percent),
            "temp": _medir("temp", _temperatura),
            "gpu": _medir("gpu", _placa_de_video)}
