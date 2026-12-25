"""Medidor de tokens por ferramenta.

Cada parte do Jarvis que fala com um modelo passa por aqui: a voz do Gemini
Live, o pensamento da mente, o Jev que escolhe a rota e as ferramentas que
geram texto. O valor fica em dados/tokens.json para sobreviver ao reinício.

Os preços são por milhão de tokens e estão num só lugar de propósito — quando
a tabela do fornecedor mudar, muda aqui e o painel inteiro acompanha.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import date

from jarvis.configuracao import DADOS

ARQUIVO = DADOS / "tokens.json"

ROTULOS = {
    "voz": "Voz (Gemini Live)",
    "cerebro": "Pensamento (mente)",
    "jev": "Jev (roteador)",
    "ferramentas": "Ferramentas",
    "painel": "Testes do painel",
    "interface": "Interface generativa",
}

# Dólares por milhão de tokens. Fonte: ai.google.dev/gemini-api/docs/pricing
_PRECOS = {
    "voz": {"texto_in": 0.75, "texto_out": 4.50, "audio_in": 3.00, "audio_out": 12.00},
    "cerebro": {"texto_in": 0.30, "texto_out": 2.50, "audio_in": 1.00, "audio_out": 0.00},
    "jev": {"texto_in": 0.30, "texto_out": 2.50, "audio_in": 0.00, "audio_out": 0.00},
    # A saída em áudio, com o preço da voz, é dos pedidos que caem na API ao vivo: ela só responde falando.
    "ferramentas": {"texto_in": 0.30, "texto_out": 2.50, "audio_in": 1.00, "audio_out": 12.00},
    "painel": {"texto_in": 0.30, "texto_out": 2.50, "audio_in": 0.00, "audio_out": 0.00},
    "interface": {"texto_in": 0.75, "texto_out": 3.75, "audio_in": 0.00, "audio_out": 0.00},
}

# Dólares por milhão, por modelo. É o que vale quando a chamada informa o
# modelo e o uso: entrada em cache e raciocínio entram com a tarifa própria.
# Fonte: ai.google.dev/gemini-api/docs/pricing, lida em 08/10/2026. O 3.8 Flash
# dobra em 01/01/2027; ajustes.json pode sobrepor em "tarifas".
_TARIFAS = {
    "gemini-3.8-flash": {"entrada": 0.75, "saida": 3.75, "cache": 0.075},
    "gemini-3.5-flash-lite": {"entrada": 0.30, "saida": 2.50, "cache": 0.03},
    # Transcrição de arquivos (ferramentas/leitor_arquivos.py). Transcribe 1 lido na
    # página de preços em 11/12/2026; o 3.5 custava 37,5% mais, segundo o anúncio.
    "gemini-transcribe-1": {"entrada": 1.25, "saida": 7.50},
    "gemini-3.5-transcribe": {"entrada": 2.00, "saida": 12.00},
}

_CAMPOS = ("texto_in", "texto_out", "audio_in", "audio_out")
# Contadores que não são tokens de uma modalidade. custo_medido só existe onde
# a chamada trouxe modelo e uso; sem ele o custo é estimativa pela tabela acima.
_EXTRAS = ("chamadas", "cache_in", "raciocinio", "tentativas")
_DIAS_GUARDADOS = 400

_trava = threading.Lock()
_estado: dict | None = None
_ultima_gravacao = 0.0

# O Live manda o uso em toda mensagem, às vezes somado na sessão e às vezes
# só do turno. Guardamos o que já foi visto para contar apenas o que cresceu.
_live_visto = {c: 0 for c in _CAMPOS}


def _vazio() -> dict:
    return {c: 0 for c in _CAMPOS} | {c: 0 for c in _EXTRAS} | {"custo_medido": 0.0}


def _lido(valores: dict) -> dict:
    limpo = _vazio()
    for campo in (*_CAMPOS, *_EXTRAS):
        limpo[campo] = int(valores.get(campo) or 0)
    limpo["custo_medido"] = float(valores.get("custo_medido") or 0.0)
    return limpo


def _novo() -> dict:
    hoje = date.today().isoformat()
    return {
        "inicio": hoje,
        "dia": hoje,
        "total": {k: _vazio() for k in ROTULOS},
        "hoje": {k: _vazio() for k in ROTULOS},
        # Dias já fechados, para o histórico. Começa vazio: o que foi gasto
        # antes desta versão só existe somado em "total".
        "dias": {},
    }


def _virar_dia(dados: dict) -> None:
    hoje = date.today().isoformat()
    if dados["dia"] == hoje:
        return
    usados = {k: v for k, v in dados["hoje"].items() if any(v.get(c) for c in (*_CAMPOS, "chamadas"))}
    if usados:
        dados["dias"][dados["dia"]] = usados
        for velho in sorted(dados["dias"])[:-_DIAS_GUARDADOS]:
            dados["dias"].pop(velho, None)
    dados["dia"] = hoje
    dados["hoje"] = {k: _vazio() for k in ROTULOS}


def _carregar() -> dict:
    global _estado
    if _estado is not None:
        return _estado
    dados = _novo()
    if ARQUIVO.is_file():
        try:
            salvo = json.loads(ARQUIVO.read_text(encoding="utf-8"))
            if isinstance(salvo, dict):
                dados["inicio"] = str(salvo.get("inicio") or dados["inicio"])
                dados["dia"] = str(salvo.get("dia") or dados["dia"])
                for bloco in ("total", "hoje"):
                    guardado = salvo.get(bloco)
                    if not isinstance(guardado, dict):
                        continue
                    for nome, valores in guardado.items():
                        if nome in dados[bloco] and isinstance(valores, dict):
                            dados[bloco][nome] = _lido(valores)
                dias = salvo.get("dias")
                if isinstance(dias, dict):
                    for dia, bloco in dias.items():
                        if isinstance(bloco, dict):
                            dados["dias"][str(dia)] = {n: _lido(v) for n, v in bloco.items()
                                                       if n in ROTULOS and isinstance(v, dict)}
        except Exception:
            pass
    _virar_dia(dados)
    _estado = dados
    return _estado


def _gravar(forcar: bool = False) -> None:
    """Grava no máximo a cada cinco segundos: a voz chama isto o tempo todo."""
    global _ultima_gravacao
    agora = time.monotonic()
    if not forcar and agora - _ultima_gravacao < 5.0:
        return
    _ultima_gravacao = agora
    try:
        ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
        ARQUIVO.write_text(json.dumps(_estado, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def registrar(ferramenta: str, texto_in: int = 0, texto_out: int = 0,
              audio_in: int = 0, audio_out: int = 0, chamadas: int = 1,
              cache_in: int = 0, raciocinio: int = 0, tentativas: int = 0,
              custo_medido: float = 0.0) -> None:
    nome = ferramenta if ferramenta in ROTULOS else "ferramentas"
    parcela = {
        "texto_in": max(0, int(texto_in or 0)),
        "texto_out": max(0, int(texto_out or 0)),
        "audio_in": max(0, int(audio_in or 0)),
        "audio_out": max(0, int(audio_out or 0)),
        "chamadas": max(0, int(chamadas or 0)),
        "cache_in": max(0, int(cache_in or 0)),
        "raciocinio": max(0, int(raciocinio or 0)),
        "tentativas": max(0, int(tentativas or 0)),
    }
    medido = max(0.0, float(custo_medido or 0.0))
    if not any(parcela.values()) and not medido:
        return
    with _trava:
        dados = _carregar()
        _virar_dia(dados)
        for bloco in ("total", "hoje"):
            alvo = dados[bloco].setdefault(nome, _vazio())
            for campo, valor in parcela.items():
                alvo[campo] = int(alvo.get(campo) or 0) + valor
            alvo["custo_medido"] = float(alvo.get("custo_medido") or 0.0) + medido
        _gravar()


def tarifa(modelo: str) -> dict | None:
    """Preço do modelo, com o que o usuário sobrepôs em ajustes. None se desconhecido."""
    nome = str(modelo or "").split("/")[-1].removeprefix("vertex:")
    tabela = dict(_TARIFAS.get(nome) or {})
    try:
        from jarvis.ajustes import carregar
        proprio = (carregar().get("tarifas") or {}).get(nome)
        if isinstance(proprio, dict):
            tabela.update({k: float(v) for k, v in proprio.items() if k in ("entrada", "saida", "cache")})
    except Exception:
        pass
    return tabela if {"entrada", "saida"} <= tabela.keys() else None


def custo_modelo(modelo: str, entrada: int, saida: int, cache: int = 0, raciocinio: int = 0) -> float | None:
    """Custo de uma chamada. entrada inclui a parte em cache; raciocínio é cobrado como saída."""
    preco = tarifa(modelo)
    if preco is None:
        return None
    cache = min(max(0, cache), max(0, entrada))
    return ((entrada - cache) * preco["entrada"] + cache * preco.get("cache", preco["entrada"])
            + (saida + raciocinio) * preco["saida"]) / 1_000_000


def registrar_modelo(ferramenta: str, modelo: str, usage, tentativas: int = 1) -> dict:
    """Uma chamada com modelo conhecido: conta tokens e o custo pela tarifa dele.

    Cada tentativa que respondeu é registrada por quem a fez, então o custo de
    refazer entra sozinho. Devolve o que foi contado, para quem quiser medir.
    """
    entrada = int(getattr(usage, "prompt_token_count", 0) or 0)
    saida = int(getattr(usage, "candidates_token_count", 0) or 0)
    cache = int(getattr(usage, "cached_content_token_count", 0) or 0)
    raciocinio = int(getattr(usage, "thoughts_token_count", 0) or 0)
    valor = custo_modelo(modelo, entrada, saida, cache, raciocinio)
    registrar(ferramenta, texto_in=entrada, texto_out=saida + raciocinio, cache_in=cache,
              raciocinio=raciocinio, tentativas=max(0, tentativas - 1), custo_medido=valor or 0.0)
    return {"modelo": modelo, "entrada": entrada, "saida": saida, "cache": cache, "raciocinio": raciocinio,
            "custo": valor, "estimado": valor is None}


def _modalidades(detalhes) -> dict[str, int]:
    saida: dict[str, int] = {}
    for item in detalhes or []:
        modo = str(getattr(item, "modality", "") or "").lower()
        chave = "audio" if "audio" in modo else "texto"
        saida[chave] = saida.get(chave, 0) + int(getattr(item, "token_count", 0) or 0)
    return saida


def _partir(usage) -> dict[str, int]:
    """Separa o uso em texto e áudio, de entrada e de saída."""
    entrada = int(getattr(usage, "prompt_token_count", 0) or 0)
    saida = int(getattr(usage, "response_token_count", 0)
                or getattr(usage, "candidates_token_count", 0) or 0)
    det_in = _modalidades(getattr(usage, "prompt_tokens_details", None))
    det_out = _modalidades(getattr(usage, "response_tokens_details", None))
    audio_in = min(entrada, det_in.get("audio", 0))
    audio_out = min(saida, det_out.get("audio", 0))
    return {
        "texto_in": max(0, entrada - audio_in),
        "texto_out": max(0, saida - audio_out),
        "audio_in": audio_in,
        "audio_out": audio_out,
    }


def registrar_usage(ferramenta: str, usage) -> None:
    """Uso de uma chamada avulsa, como a de uma ferramenta que gera texto."""
    if usage is None:
        return
    partes = _partir(usage)
    if not any(partes.values()):
        return
    registrar(ferramenta, **partes)


def registrar_live(usage) -> None:
    """Uso do Gemini Live, que chega repetido. Conta só o que cresceu."""
    if usage is None:
        return
    partes = _partir(usage)
    if not any(partes.values()):
        return
    with _trava:
        novos = {}
        for campo in _CAMPOS:
            visto = _live_visto[campo]
            valor = partes[campo]
            # Um número menor que o anterior não é recuo: o servidor começou a
            # contar o turno seguinte do zero, e aí o valor inteiro é novo.
            novos[campo] = valor - visto if valor >= visto else valor
            _live_visto[campo] = valor
    # As chamadas da voz são contadas em turno_voz(), no fim de cada turno: o
    # uso chega em várias mensagens por turno e contar aqui inflaria o número.
    registrar("voz", chamadas=0, **novos)


def turno_voz() -> None:
    """Um turno de conversa fechou. É a 'chamada' que a voz tem."""
    registrar("voz", chamadas=1)


def nova_sessao_voz() -> None:
    """A sessão Live caiu e voltou. A contagem do servidor começa de novo."""
    with _trava:
        for campo in _CAMPOS:
            _live_visto[campo] = 0


def estimar(ferramenta: str, pedido: str = "", resposta: str = "") -> None:
    """Sem usage_metadata, quatro caracteres por token é o que sobra."""
    registrar(
        ferramenta,
        texto_in=len(pedido or "") // 4,
        texto_out=len(resposta or "") // 4,
    )


def medido(ferramenta: str, valores: dict) -> bool:
    """A categoria tem custo calculado por modelo e tarifa, e não pela tabela geral?"""
    return ferramenta == "interface" or float(valores.get("custo_medido") or 0.0) > 0


def custo(ferramenta: str, valores: dict) -> float:
    if medido(ferramenta, valores):
        return float(valores.get("custo_medido") or 0.0)
    tabela = _PRECOS.get(ferramenta) or _PRECOS["ferramentas"]
    total = 0.0
    for campo in _CAMPOS:
        total += int(valores.get(campo) or 0) / 1_000_000 * float(tabela.get(campo) or 0.0)
    return total


def _linha(nome: str, valores: dict) -> dict:
    tokens = sum(int(valores.get(c) or 0) for c in _CAMPOS)
    return {
        "id": nome,
        "rotulo": ROTULOS.get(nome, nome),
        "tokens": tokens,
        "custo": round(custo(nome, valores), 6),
        "chamadas": int(valores.get("chamadas") or 0),
        "texto_in": int(valores.get("texto_in") or 0),
        "texto_out": int(valores.get("texto_out") or 0),
        "audio_in": int(valores.get("audio_in") or 0),
        "audio_out": int(valores.get("audio_out") or 0),
        "cache_in": int(valores.get("cache_in") or 0),
        "raciocinio": int(valores.get("raciocinio") or 0),
        "tentativas": int(valores.get("tentativas") or 0),
        # Sem modelo e tarifa por chamada, o valor sai da tabela geral da categoria.
        "estimado": not medido(nome, valores),
    }


def _bloco(dados: dict, qual: str) -> dict:
    linhas = [_linha(nome, dados[qual].get(nome) or _vazio()) for nome in ROTULOS]
    linhas.sort(key=lambda l: l["custo"], reverse=True)
    return {
        "ferramentas": linhas,
        "tokens": sum(l["tokens"] for l in linhas),
        "custo": round(sum(l["custo"] for l in linhas), 6),
        "chamadas": sum(l["chamadas"] for l in linhas),
    }


def resumo() -> dict:
    with _trava:
        dados = _carregar()
        geral = _bloco(dados, "total")
        geral["hoje"] = _bloco(dados, "hoje")
        geral["inicio"] = dados["inicio"]
        geral["dia"] = dados["dia"]
        return geral


def historico(dias: int = 14) -> list[dict]:
    """Um ponto por dia, do mais antigo ao de hoje. Dia sem uso entra zerado."""
    from datetime import timedelta
    dias = max(1, min(int(dias or 14), _DIAS_GUARDADOS))
    with _trava:
        dados = _carregar()
        _virar_dia(dados)
        hoje = date.today()
        pontos = []
        for recuo in range(dias - 1, -1, -1):
            dia = (hoje - timedelta(days=recuo)).isoformat()
            bloco = dados["hoje"] if recuo == 0 else dados["dias"].get(dia) or {}
            linhas = [_linha(nome, valores) for nome, valores in bloco.items() if nome in ROTULOS]
            pontos.append({
                "dia": dia,
                "custo": round(sum(l["custo"] for l in linhas), 6),
                "tokens": sum(l["tokens"] for l in linhas),
                "chamadas": sum(l["chamadas"] for l in linhas),
                "interface": round(sum(l["custo"] for l in linhas if l["id"] == "interface"), 6),
            })
        return pontos


def zerar() -> None:
    global _estado
    with _trava:
        _estado = _novo()
        _gravar(forcar=True)


def ligar_gemini() -> None:
    """Conta como "ferramentas" o consumo de todo pedido avulso que passa por nucleo/ia.py."""
    from jarvis.nucleo import ia
    ia.ao_usar(lambda _modelo, uso: registrar_usage("ferramentas", uso))
