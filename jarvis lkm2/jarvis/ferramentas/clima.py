"""Como está e como vai ficar o tempo numa cidade, com os números do Open-Meteo.

Sem cidade dita, vale o lugar onde o computador está. O que se consulta é sempre a previsão inteira da
cidade, guardada por dez minutos; o dia pedido é escolhido depois, contado pelo calendário de lá.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date, timedelta
from typing import NamedTuple
from urllib.parse import urlencode

from jarvis.ferramentas.controle_comum import Recusa, atender, campo, parametros, registrar, simples
from jarvis.ferramentas.midia_comum import abrir_pagina, anotar, sem_internet

PRAZO_LUGAR_S = 6
PRAZO_PREVISAO_S = 8
VALIDADE_S = 600
MAX_DIAS = 16
CIDADE_GRANDE = 100_000     # habitantes para a cidade do país da pessoa ganhar de uma xará maior lá fora

DESCRICAO = (
    "Weather now and in the next 16 days, with numbers: temperature, how it feels, humidity, wind, minimum, maximum and "
    "chance of rain, in °C, km/h and % ('como está o tempo em São Paulo?', 'vai chover amanhã?', 'e no fim de semana em Santos?'). Leave "
    "city out when the user did not name one: the place where this computer is will be used. Always say the city that "
    "came in the result, so that a wrong one is noticed, and answer with the numbers that matter to the question. If "
    "ok is false, say what detalhe says and never guess the weather."
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "city": {"type": "STRING", "description": "City, with state or country if the user said it: 'Santos, SP', "
                                                  "'Paris, França'. Omit it when no city was named."},
        "time": {"type": "STRING", "description": "When: hoje, agora, amanhã, depois de amanhã, a weekday, fim de semana, "
                                                  "semana, or a date as YYYY-MM-DD. Omit for today."},
    },
    "required": [],
}


# ---------------------------------------------------------------- o serviço

def _baixar(servico: str, prazo_s: float, **campos) -> dict:
    """A única porta para o Open-Meteo: `servico` é "lugar" ou "previsao". Trocar de fonte é mexer aqui e em `_colher`."""
    from urllib.request import urlopen
    endereco = {"lugar": "https://geocoding-api.open-meteo.com/v1/search",
                "previsao": "https://api.open-meteo.com/v1/forecast"}[servico]
    with urlopen(f"{endereco}?{urlencode(campos)}", timeout=prazo_s) as resposta:
        return json.loads(resposta.read().decode("utf-8"))


def previsao(cidade: str = "", dias: int = 7) -> dict:
    """cidade, estado, pais, agora, dias (de hoje em diante, até 16) e fonte.

    Levanta Recusa quando não sabe que lugar é, e o erro da rede quando o serviço não responde.
    """
    from jarvis.rotina.cache import obter
    cidade = " ".join(str(cidade or "").split())
    completa = obter(f"clima:{simples(cidade)}", lambda: _colher(cidade), ttl=VALIDADE_S)
    return {**completa, "dias": completa["dias"][:max(1, min(int(dias), MAX_DIAS))]}


def _colher(cidade: str) -> dict:
    lugar = _achar_cidade(cidade) if cidade else _aqui()
    bruto = _baixar("previsao", PRAZO_PREVISAO_S, latitude=lugar.pop("latitude"), longitude=lugar.pop("longitude"),
                    current="temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
                    daily="temperature_2m_min,temperature_2m_max,precipitation_probability_max,weather_code",
                    timezone="auto", forecast_days=MAX_DIAS)
    agora, diario = bruto["current"], bruto["daily"]
    colunas = (diario[nome] for nome in ("time", "temperature_2m_min", "temperature_2m_max",
                                         "precipitation_probability_max", "weather_code"))
    dias = [{"data": dia, "minima": minima, "maxima": maxima, "chuva": chuva, "descricao": _descricao(codigo)}
            for dia, minima, maxima, chuva, codigo in zip(*colunas) if minima is not None and maxima is not None]
    if not dias:
        raise ValueError("a previsão veio sem nenhum dia")
    return {**lugar, "dias": dias, "fonte": "Open-Meteo",
            "agora": {"temperatura": agora.get("temperature_2m"), "sensacao": agora.get("apparent_temperature"),
                      "umidade": agora.get("relative_humidity_2m"), "vento": agora.get("wind_speed_10m"),
                      "descricao": _descricao(agora.get("weather_code"))}}


# O código que a Open-Meteo manda (tabela da Organização Meteorológica Mundial), em palavras.
TEMPO = {0: "céu limpo", 1: "quase limpo", 2: "parcialmente nublado", 3: "nublado", 45: "neblina", 48: "neblina",
         51: "garoa fraca", 53: "garoa", 55: "garoa forte", 61: "chuva fraca", 63: "chuva", 65: "chuva forte",
         71: "neve fraca", 73: "neve", 75: "neve forte", 80: "pancadas fracas", 81: "pancadas", 82: "pancadas fortes",
         95: "trovoada", 96: "trovoada com granizo", 99: "trovoada com granizo"}


def _descricao(codigo) -> str:
    return "" if codigo is None else TEMPO.get(int(codigo), "")


# ---------------------------------------------------------------- que cidade é

_ESTADOS = {
    "ac": "acre", "al": "alagoas", "ap": "amapa", "am": "amazonas", "ba": "bahia", "ce": "ceara", "df": "distrito federal",
    "es": "espirito santo", "go": "goias", "ma": "maranhao", "mt": "mato grosso", "ms": "mato grosso do sul",
    "mg": "minas gerais", "pa": "para", "pb": "paraiba", "pr": "parana", "pe": "pernambuco", "pi": "piaui",
    "rj": "rio de janeiro", "rn": "rio grande do norte", "rs": "rio grande do sul", "ro": "rondonia", "rr": "roraima",
    "sc": "santa catarina", "sp": "sao paulo", "se": "sergipe", "to": "tocantins",
}


def _aqui() -> dict:
    from jarvis.rotina.clima import _lugar
    latitude, longitude, cidade = _lugar()
    if latitude is None:
        raise Recusa("Não consegui descobrir onde este computador está. De que cidade você quer saber o tempo?")
    return {"cidade": cidade, "estado": "", "pais": "", "latitude": latitude, "longitude": longitude}


def _achar_cidade(dita: str) -> dict:
    nome, *filtros = [parte.strip() for parte in re.split(r"[,/]| - ", dita) if parte.strip()] or [dita]
    lugares = _baixar("lugar", PRAZO_LUGAR_S, name=nome, count=10, language="pt", format="json").get("results") or []
    for filtro in filtros:
        lugares = _filtrar(lugares, simples(filtro))
    if not lugares:
        raise Recusa(f'Não achei a cidade "{dita}". Diga o nome dela com o estado ou o país.')
    escolhido = max(lugares, key=_habitantes)
    if not filtros:
        from jarvis.ferramentas.busca import _regiao_busca
        pais = _regiao_busca()[:2].upper()
        daqui = [lugar for lugar in lugares if lugar.get("country_code") == pais and _habitantes(lugar) > CIDADE_GRANDE]
        escolhido = max(daqui, key=_habitantes, default=escolhido)
    return {"cidade": escolhido["name"], "estado": escolhido.get("admin1") or "", "pais": escolhido.get("country") or "",
            "latitude": escolhido["latitude"], "longitude": escolhido["longitude"]}


def _habitantes(lugar: dict) -> int:
    return lugar.get("population") or 0


def _filtrar(lugares: list[dict], filtro: str) -> list[dict]:
    """Os que ficam nesse estado ou país. "ES" é Espírito Santo antes de ser o código da Espanha."""
    if filtro in _ESTADOS:
        do_estado = [lugar for lugar in lugares if lugar.get("country_code") == "BR"
                     and simples(lugar.get("admin1")) == _ESTADOS[filtro]]
        if do_estado:
            return do_estado
    return [lugar for lugar in lugares
            if filtro in (simples(lugar.get(chave)) for chave in ("admin1", "country", "country_code"))]


# ---------------------------------------------------------------- quando

class _Quando(NamedTuple):
    rotulo: str                                         # em português: vai na pesquisa do navegador
    periodo: Callable[[date], tuple[date, date]]        # do hoje da cidade ao primeiro e ao último dia pedidos
    entendido: bool = True


def _daqui_a(primeiro: int, ultimo: int | None = None) -> Callable:
    return lambda hoje: (hoje + timedelta(primeiro), hoje + timedelta(primeiro if ultimo is None else ultimo))


def _proximo(dia_da_semana: int) -> Callable:
    def achar(hoje: date) -> tuple[date, date]:
        dia = hoje + timedelta((dia_da_semana - hoje.weekday()) % 7)
        return dia, dia
    return achar


def _semana_que_vem(hoje: date) -> tuple[date, date]:
    segunda = hoje + timedelta(7 - hoje.weekday())
    return segunda, segunda + timedelta(6)


def _fim_de_semana(hoje: date) -> tuple[date, date]:
    domingo = _proximo(6)(hoje)[0]
    return max(hoje, domingo - timedelta(1)), domingo


_DIAS = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")
# Vale a primeira linha que bater: "depois de amanhã" contém "amanhã", e "fim de semana" contém "semana".
_MOMENTOS = tuple((re.compile(rf"\b(?:{sinal})\b"), _Quando(rotulo, periodo)) for sinal, rotulo, periodo in (
    ("depois de amanha|day after tomorrow", "depois de amanhã", _daqui_a(2)),
    ("amanha|tomorrow", "amanhã", _daqui_a(1)),
    ("(?:fim|final|fins) de semana|weekend", "no fim de semana", _fim_de_semana),
    *((f"{portugues}|{ingles}", _DIAS[i], _proximo(i)) for i, (portugues, ingles) in enumerate((
        ("segunda", "monday"), ("terca", "tuesday"), ("quarta", "wednesday"), ("quinta", "thursday"),
        ("sexta", "friday"), ("sabado", "saturday"), ("domingo", "sunday")))),
    ("semana que vem|proxima semana|next week", "na próxima semana", _semana_que_vem),
    ("semana|week|proximos dias|next days", "nesta semana", _daqui_a(0, 6)),
    ("hoje|agora|now|today|tonight", "hoje", _daqui_a(0)),
))


def _entender(dito: str) -> _Quando:
    if not dito:
        return _Quando("hoje", _daqui_a(0))
    if escrita := re.match(r"\d{4}-\d\d-\d\d", dito):
        try:
            dia = date.fromisoformat(escrita[0])
            return _Quando(f"{dia:%d/%m/%Y}", lambda _hoje: (dia, dia))
        except ValueError:
            pass
    procurado = simples(dito)
    return next((quando for sinal, quando in _MOMENTOS if sinal.search(procurado)),
                _Quando("hoje", _daqui_a(0), entendido=False))


# ---------------------------------------------------------------- a frase

def _nome_do_dia(dia: date, hoje: date) -> str:
    distancia = (dia - hoje).days
    return ("hoje", "amanhã")[distancia] if distancia < 2 else f"{_DIAS[dia.weekday()]}, {dia:%d/%m}"


def _frase(onde: str, agora: dict, dias: list[dict], hoje: date) -> str:
    frases = []
    if agora:
        partes = [f"{round(agora['temperatura'])} graus"] if agora["temperatura"] is not None else []
        if agora["sensacao"] is not None:
            partes.append(f"sensação de {round(agora['sensacao'])}")
        if agora["descricao"]:
            partes.append(agora["descricao"])
        if partes:
            frases.append(f"Agora em {onde}: {', '.join(partes)}.")
    if len(dias) > 2:
        minimas, maximas = [d["minima"] for d in dias], [d["maxima"] for d in dias]
        pontas = [_nome_do_dia(date.fromisoformat(dia["data"]), hoje) for dia in (dias[0], dias[-1])]
        lugar = "" if frases else f" em {onde}"
        frase = (f"De {pontas[0]} até {pontas[1]}{lugar}, mínimas de {round(min(minimas))} a {round(max(minimas))} graus e "
                 f"máximas de {round(min(maximas))} a {round(max(maximas))}")
        molhado = max(dias, key=lambda d: d["chuva"] or 0)
        if molhado["chuva"]:
            frase += (f"; a maior chance de chuva é {_nome_do_dia(date.fromisoformat(molhado['data']), hoje)}, "
                      f"com {molhado['chuva']:.0f}%")
        return " ".join((*frases, f"{frase}."))
    for dia in dias:
        quando = _nome_do_dia(date.fromisoformat(dia["data"]), hoje).capitalize()
        lugar = "" if frases else f" em {onde}"
        chuva = f" e chance de chuva de {dia['chuva']:.0f}%" if dia["chuva"] is not None else ""
        ceu = f", {dia['descricao']}" if dia["descricao"] else ""
        frases.append(f"{quando}{lugar}: de {round(dia['minima'])} a {round(dia['maxima'])} graus{ceu}{chuva}.")
    return " ".join(frases)


# ---------------------------------------------------------------- ferramenta

def _responder(cidade: str, quando: _Quando) -> dict:
    try:
        tudo = previsao(cidade, MAX_DIAS)
    except Recusa:
        raise
    except Exception as erro:
        anotar("clima", erro)
        raise _sem_previsao(cidade, quando, erro) from erro
    datas = [date.fromisoformat(dia["data"]) for dia in tudo["dias"]]
    primeiro, ultimo = quando.periodo(datas[0])
    dias = [dia for data, dia in zip(datas, tudo["dias"]) if primeiro <= data <= ultimo]
    if not dias:
        raise Recusa("Esse dia já passou." if ultimo < datas[0] else
                     f"A previsão só vai até {_nome_do_dia(datas[-1], datas[0])}.", cidade=tudo["cidade"])
    agora = tudo.pop("agora") if primeiro == datas[0] else {}
    regiao = tudo["estado"] if tudo["pais"] == "Brasil" else tudo["pais"]
    # Quando o serviço de localização não sabe o nome, a cidade vem como "aqui".
    onde = "sua região" if tudo["cidade"] == "aqui" else ", ".join(filter(None, (tudo["cidade"], regiao)))
    detalhe = _frase(onde, agora, dias, datas[0])
    if not quando.entendido:
        detalhe += " Não entendi para quando era, então respondi sobre hoje."
    resposta = {chave: tudo[chave] for chave in ("cidade", "estado", "pais", "fonte")}
    return {**resposta, **({"agora": agora} if agora else {}), "dias": dias, "detalhe": detalhe}


def _sem_previsao(cidade: str, quando: _Quando, erro: Exception) -> Recusa:
    if sem_internet(erro):
        return Recusa("Não consegui a previsão: estou sem conexão com a internet.")
    if not cidade:
        return Recusa("O serviço de previsão do tempo não respondeu agora. Tente de novo em instantes.")
    pesquisa = "https://www.google.com/search?" + urlencode({"q": f"tempo em {cidade} {quando.rotulo}"})
    if abrir_pagina(pesquisa):
        return Recusa("O serviço de previsão não respondeu, então abri no navegador uma pesquisa do tempo em "
                      f"{cidade}.", aberto_no_navegador=True)
    return Recusa("O serviço de previsão não respondeu, e o navegador também não abriu.", aberto_no_navegador=False)


def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    p = parametros(parameters)
    cidade = " ".join(campo(p, "city").split())
    registrar(player, f"Tempo: {cidade or 'onde este computador está'}"[:120])
    return atender("previsao", _responder, cidade, _entender(campo(p, "time")))
