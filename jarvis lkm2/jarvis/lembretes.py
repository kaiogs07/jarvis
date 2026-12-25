"""Lembretes falados, por hora ("amanhã às 9", "daqui a 20 minutos") ou por situação ("quando eu abrir o e-mail").

As situações são da versão completa: moram em lembretes_situacao.py, na pasta paga, e aqui só se pergunta a elas.

Uma thread olha os gatilhos a cada 5 segundos. Disparado, o lembrete vai para a
voz (que o diz em uma frase) e para a bandeja do Windows, para não se perder
se o Jarvis estiver dormindo ou sem conexão. Os lembretes ficam em
dados/lembretes.json e sobrevivem a um reinício.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timedelta

from jarvis import parte
from jarvis.arquivo import Ilegivel, gravar_json, ler_json
from jarvis.configuracao import DADOS
from jarvis.texto import sem_acento

ARQUIVO = DADOS / "lembretes.json"
SITUACOES = ("abrir", "fechar", "terminar")
VALIDADE_SITUACAO = 12 * 3600   # lembrete por situação que nunca acontece some depois disso

_trava = threading.RLock()
_parar = threading.Event()
_thread: threading.Thread | None = None
_falar = None           # fn(instrução) -> bool, posta pela voz; False quando não havia sessão para falar
_avisar = None          # fn(título, texto), a bandeja do Windows
_estado: dict[str, dict] = {}   # medições por lembrete, só na memória


def definir_saidas(falar=None, avisar=None) -> None:
    global _falar, _avisar
    if falar is not None:
        _falar = falar
    if avisar is not None:
        _avisar = avisar


def _ler() -> list[dict]:
    try:
        dados = ler_json(ARQUIVO)
    except Ilegivel:
        raise
    except Exception:
        return []
    itens = dados.get("lembretes") if isinstance(dados, dict) else None
    return [i for i in itens if isinstance(i, dict)] if isinstance(itens, list) else []


def _gravar(itens: list[dict]) -> None:
    ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
    gravar_json(ARQUIVO, {"lembretes": itens})


def _descrever(item: dict) -> str:
    g = item.get("gatilho")
    if g == "hora":
        quando = datetime.fromisoformat(item["quando"])
        hoje = datetime.now().date()
        dia = ("hoje" if quando.date() == hoje else "amanhã" if quando.date() == hoje + timedelta(days=1)
               else quando.strftime("%d/%m"))
        return f"{dia} às {quando:%H:%M}"
    programa = item.get("programa") or ("o render" if g == "terminar" else "o programa")
    return {"abrir": f"quando abrir {programa}", "fechar": f"quando fechar {programa}",
            "terminar": f"quando {programa} terminar o trabalho"}.get(g, g)


def criar(texto: str, gatilho: str = "hora", quando: str = "", minutos: float | None = None, programa: str = "") -> dict:
    texto = " ".join(str(texto or "").split())[:300]
    gatilho = str(gatilho or "hora").strip().lower()
    if not texto:
        return {"ok": False, "detalhe": "Faltou o que lembrar."}
    if gatilho in SITUACOES and parte("lembretes_situacao") is None:
        from jarvis.licenca import da_completa
        return {"ok": False, "detalhe": da_completa("Lembrar por situação") + " Por horário eu lembro."}
    if gatilho != "hora" and gatilho not in SITUACOES:
        return {"ok": False, "detalhe": f"Gatilho desconhecido: {gatilho}."}
    item = {"id": uuid.uuid4().hex[:8], "texto": texto, "gatilho": gatilho, "criado": datetime.now().isoformat(timespec="seconds")}
    if gatilho == "hora":
        alvo = None
        if minutos not in (None, ""):
            try:
                alvo = datetime.now() + timedelta(minutes=float(minutos))
            except (TypeError, ValueError):
                return {"ok": False, "detalhe": "Não entendi em quantos minutos."}
        elif quando:
            try:
                alvo = datetime.fromisoformat(str(quando).strip().replace("Z", ""))
            except ValueError:
                return {"ok": False, "detalhe": "Não entendi o horário. Use AAAA-MM-DDTHH:MM."}
            if alvo.tzinfo is not None:
                alvo = alvo.astimezone().replace(tzinfo=None)
        if alvo is None:
            return {"ok": False, "detalhe": "Faltou o horário."}
        if alvo <= datetime.now() - timedelta(seconds=30):
            return {"ok": False, "detalhe": f"{alvo:%d/%m %H:%M} já passou."}
        item["quando"] = alvo.isoformat(timespec="seconds")
    else:
        programa = " ".join(str(programa or "").split())[:80]
        if gatilho != "terminar" and not programa:
            return {"ok": False, "detalhe": "Faltou dizer qual programa."}
        item["programa"] = programa
    with _trava:
        itens = _ler()
        itens.append(item)
        _gravar(itens)
    iniciar()
    return {"ok": True, "id": item["id"], "detalhe": f"Vou lembrar {_descrever(item)}: {texto}"}


def listar() -> list[dict]:
    with _trava:
        itens = _ler()
    return [{"id": i["id"], "texto": i["texto"], "quando": _descrever(i)} for i in itens]


def pendentes() -> list[dict]:
    """Os lembretes ainda não disparados, como estão gravados (a ilha mostra o próximo)."""
    try:
        with _trava:
            return [dict(i) for i in _ler()]
    except Exception:
        return []


def cancelar(alvo: str) -> dict:
    alvo = str(alvo or "").strip()
    with _trava:
        itens = _ler()
        if alvo in ("todos", "tudo"):
            _gravar([])
            return {"ok": True, "detalhe": f"{len(itens)} lembrete(s) cancelado(s)."}
        palavras = sem_acento(alvo).split()
        achados = [i for i in itens if i["id"] == alvo
                   or (palavras and all(p in sem_acento(i["texto"] + " " + i.get("programa", "")) for p in palavras))]
        if not achados:
            return {"ok": False, "detalhe": "Não achei esse lembrete."}
        if len(achados) > 1 and not any(i["id"] == alvo for i in achados):
            return {"ok": False, "detalhe": "Mais de um lembrete combina com isso.",
                    "itens": [{"id": i["id"], "texto": i["texto"], "quando": _descrever(i)} for i in achados]}
        fora = {i["id"] for i in achados}
        _gravar([i for i in itens if i["id"] not in fora])
    return {"ok": True, "detalhe": f"Cancelado: {achados[0]['texto']}"}


# ---------------------------------------------------------------- vigia

def anunciar(titulo: str, texto: str, instrucao: str) -> bool:
    """Fala pela voz (se houver sessão) e mostra na bandeja. Outros módulos avisam por aqui."""
    falou = False
    try:
        falou = bool(_falar and _falar(instrucao))
    except Exception as exc:
        print(f"[Lembretes] a voz não falou: {exc}")
    try:
        if _avisar:
            _avisar(titulo, texto)
    except Exception:
        pass
    return falou


def _disparar(item: dict) -> None:
    texto = item["texto"]
    instrucao = (f"[LEMBRETE] Diga agora ao usuário, em uma frase curta e natural no idioma dele, este lembrete que ele "
                 f"mesmo pediu ({_descrever(item)}): {texto}. Não chame ferramentas.")
    falou = False
    try:
        falou = bool(_falar and _falar(instrucao))
    except Exception as exc:
        print(f"[Lembretes] a voz não falou: {exc}")
    try:
        if _avisar:
            _avisar("Lembrete", texto)
    except Exception:
        pass
    print(f"[Lembretes] {'falado' if falou else 'só na bandeja'}: {texto}")


def _verificar() -> None:
    with _trava:
        try:
            itens = _ler()
        except Ilegivel:
            return
    if not itens:
        return
    agora = datetime.now()
    situacao = parte("lembretes_situacao")
    precisa_ver = situacao and any(i["gatilho"] != "hora" for i in itens)
    foto = situacao.fotografia() if precisa_ver else None
    feitos: list[str] = []
    for item in itens:
        ident = item["id"]
        if item["gatilho"] == "hora":
            if agora >= datetime.fromisoformat(item["quando"]):
                feitos.append(ident)
        elif (agora - datetime.fromisoformat(item["criado"])).total_seconds() > VALIDADE_SITUACAO:
            print(f"[Lembretes] expirou sem acontecer: {item['texto']}")
            feitos.append(ident)
        elif foto and situacao.aconteceu(item, _estado.setdefault(ident, {}), foto):
            feitos.append(ident)
    if not feitos:
        return
    with _trava:
        try:
            atuais = _ler()
        except Ilegivel:
            return
        disparar = [i for i in atuais if i["id"] in feitos]
        _gravar([i for i in atuais if i["id"] not in feitos])
    for item in disparar:
        _estado.pop(item["id"], None)
        if item["gatilho"] == "hora" or (agora - datetime.fromisoformat(item["criado"])).total_seconds() <= VALIDADE_SITUACAO:
            _disparar(item)


def _rodar() -> None:
    while not _parar.wait(5):
        try:
            _verificar()
        except Exception as exc:
            print(f"[Lembretes] falhou: {exc}")


def iniciar() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    _parar.clear()
    _thread = threading.Thread(target=_rodar, daemon=True, name="lembretes")
    _thread.start()


def encerrar() -> None:
    _parar.set()


# ------------------------------------------------------------ ferramenta

DESCRICAO = (
    "Spoken reminders at a time of day. acao=criar with texto (what to remind, in the user's words) and minutos for "
    "'daqui a N minutos', or quando as local 'YYYY-MM-DDTHH:MM' (use the current date and time you were given). At that "
    "moment Jarvis says it out loud and shows it as a system notification. acao=listar lists pending reminders; "
    "acao=cancelar with alvo = id or words of the reminder ('todos' cancels all). Repeat the result's detalhe in one "
    "short sentence; never claim a reminder exists unless ok is true."
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "acao": {"type": "STRING", "enum": ["criar", "listar", "cancelar"]},
        "texto": {"type": "STRING", "description": "What to remind, in the user's words."},
        "quando": {"type": "STRING", "description": "Local date and time, YYYY-MM-DDTHH:MM."},
        "minutos": {"type": "NUMBER", "description": "Minutes from now, instead of quando."},
        "alvo": {"type": "STRING", "description": "For cancelar: id or words of the reminder, or 'todos'."},
    },
    "required": ["acao"],
}

if _completo := parte("lembretes_situacao"):
    DESCRICAO, SCHEMA = _completo.DESCRICAO, _completo.SCHEMA


def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    p = parameters or {}
    acao = str(p.get("acao") or "").strip().lower()
    try:
        if acao == "criar":
            saida = criar(str(p.get("texto") or ""), str(p.get("gatilho") or "hora"), str(p.get("quando") or ""),
                          p.get("minutos"), str(p.get("programa") or ""))
        elif acao == "listar":
            itens = listar()
            saida = {"ok": True, "itens": itens,
                     "detalhe": f"{len(itens)} lembrete(s) pendente(s)." if itens else "Nenhum lembrete pendente."}
        elif acao == "cancelar":
            saida = cancelar(str(p.get("alvo") or ""))
        else:
            saida = {"ok": False, "detalhe": "Ação desconhecida."}
    except Ilegivel:
        saida = {"ok": False, "detalhe": "O arquivo de lembretes não abriu agora. Nada foi mudado."}
    return json.dumps(saida, ensure_ascii=False)
