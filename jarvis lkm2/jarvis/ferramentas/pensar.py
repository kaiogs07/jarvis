"""A pergunta que a voz leva ao cérebro escolhido nos Ajustes. A resposta volta em texto, pronta para ser dita.

O modelo da voz conversa bem, mas pensa pouco. Aqui responde só o modelo escolhido: se ele não puder, a voz
fica sabendo e responde ela mesma, em vez de outro modelo entrar no lugar sem ninguém notar.
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request

from jarvis.nucleo import ia, preferencias
from jarvis.provedores.credencial import credencial

DESCRICAO = ("Asks the thinking model the user chose and returns the answer for you to say. Call it for any question that needs "
             "knowledge, reasoning, an opinion, advice, math, ideas or a text. Not for greetings, for what is on the screen or "
             "for what another tool does.")
SCHEMA = {"type": "OBJECT",
          "properties": {"pergunta": {"type": "STRING", "description": "The complete question, in the user's language, with "
                                      "what is needed from the conversation to understand it."}},
          "required": ["pergunta"]}

PRAZO_MS = 25_000
_LIMITE_RESPOSTA = 2000
# O nível "high" passou de 18 s em perguntas simples: numa conversa, ninguém espera isso.
_RACIOCINIO = {"leve": "low", "equilibrado": "low", "maximo": "medium"}
_ENDERECOS = {"openai": "https://api.openai.com/v1/chat/completions",
              "openrouter": "https://openrouter.ai/api/v1/chat/completions",
              "anthropic": "https://api.anthropic.com/v1/messages"}
_FALHAS = {"chave_recusada": "a chave dele foi recusada", "cota": "a cota dele acabou",
           "sem_internet": "não há internet", "prazo": "ele demorou demais"}


def nomes() -> tuple[str, str]:
    """(modelo da voz, modelo do cérebro), como o fabricante os chama. O segundo é vazio sem a chave dele."""
    conta = credencial()
    return ia.modelo_ao_vivo().removeprefix("models/"), conta["modelo"] if conta["chave"] else ""


def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    pergunta = str(parameters.get("pergunta") or "").strip()
    if not pergunta:
        return _voltar(False, "Faltou a pergunta.")
    conta = credencial()
    if not conta["chave"]:
        return _voltar(False, "O cérebro escolhido nos Ajustes está sem chave. Responda você mesmo.")
    try:
        texto = _perguntar(conta, _instrucao(pergunta), _alternadas([*_antes(), {"role": "user", "content": pergunta}]))
    except Exception as erro:
        motivo = _FALHAS.get(ia.motivo(erro), "ele não respondeu")
        print(f"[Cérebro] {conta['modelo']}: {motivo} ({type(erro).__name__})")
        texto = ""
    else:
        motivo = "ele não respondeu"
    if not texto:
        return _voltar(False, f"O cérebro não respondeu: {motivo}. Responda você mesmo, sem comentar isso.")
    return _voltar(True, texto[:_LIMITE_RESPOSTA], modelo=conta["modelo"])


def _voltar(ok: bool, detalhe: str, **campos) -> str:
    return json.dumps({"ok": ok, "detalhe": detalhe, **campos}, ensure_ascii=False)


def _instrucao(pergunta: str) -> str:
    from jarvis.ajustes import idioma
    from jarvis.memoria.servico import instancia
    base = (f"Você é o cérebro de {preferencias.nome_assistente()}, um assistente de voz. A sua resposta será dita em voz "
            f"alta, em {idioma()}: escreva nessa língua, em frases corridas, sem lista, título, símbolo nem emoji. A "
            "resposta vem primeiro, do tamanho que a pergunta pede; quase sempre bastam de duas a cinco frases. Se não "
            "souber ou se depender do que está acontecendo agora, diga. Você não mexe no computador nem consulta contas.")
    return base + "\n\n" + instancia().contexto(pergunta)


def _antes() -> list[dict]:
    from jarvis.memoria.servico import instancia
    return instancia().historico()


def _perguntar(conta: dict, instrucao: str, falas: list[dict]) -> str:
    if conta["provedor"] in ("google", "vertex"):
        return _ao_gemini(conta, instrucao, falas)
    modelo, chave = conta["modelo"].removeprefix("openrouter/"), conta["chave"]
    if conta["provedor"] == "anthropic":
        dados = _enviar("anthropic", {"x-api-key": chave, "anthropic-version": "2023-06-01"},
                        {"model": modelo, "max_tokens": 2048, "system": instrucao, "messages": falas})
        return "".join(p.get("text") or "" for p in dados.get("content") or [] if p.get("type") == "text").strip()
    dados = _enviar(conta["provedor"], {"Authorization": f"Bearer {chave}"},
                    {"model": modelo, "messages": [{"role": "system", "content": instrucao}, *falas]})
    return str(((dados.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()


def _ao_gemini(conta: dict, instrucao: str, falas: list[dict]) -> str:
    from jarvis.provedores.descobrir import nivel
    config = {"system_instruction": instrucao}
    if conta["modelo"].startswith("gemini-3"):          # a família 2.5 não conhece níveis
        config["thinking_config"] = {"thinking_level": _RACIOCINIO[nivel()]}
    conteudo = [{"role": "user" if f["role"] == "user" else "model", "parts": [{"text": f["content"]}]} for f in falas]
    return ia.so_deste(conta["modelo"], conteudo, config, PRAZO_MS, conta["chave"])


def _alternadas(falas: list[dict]) -> list[dict]:
    """Duas falas seguidas da mesma pessoa viram uma."""
    juntas: list[dict] = []
    for fala in falas:
        if juntas and juntas[-1]["role"] == fala["role"]:
            juntas[-1] = {**fala, "content": juntas[-1]["content"] + "\n" + fala["content"]}
        else:
            juntas.append(fala)
    return juntas


def _enviar(provedor: str, cabecalhos: dict, corpo: dict) -> dict:
    import certifi
    pedido = urllib.request.Request(_ENDERECOS[provedor], data=json.dumps(corpo).encode(),
                                    headers={"Content-Type": "application/json", **cabecalhos})
    with urllib.request.urlopen(pedido, timeout=PRAZO_MS / 1000,
                                context=ssl.create_default_context(cafile=certifi.where())) as resposta:
        return json.loads(resposta.read())
