"""O que controle_pc, abrir_app e area_trabalho dividem, e as ferramentas de busca também usam.

A resposta em JSON, a frase de quando não deu certo, a linha no registro, a comparação de
nomes e o comando do sistema com prazo.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import unicodedata

from jarvis import plataforma

MOUSE_NO_CANTO = ("O mouse está no canto da tela, que é a trava de emergência: com ele ali eu não digito nem clico. "
                  "Tire o mouse do canto e peça de novo.")

_MOTIVOS_DA_IA = {
    "sem_chave": "falta configurar a chave do Gemini nos ajustes",
    "chave_recusada": "a chave do Gemini foi recusada; confira nos ajustes",
    "cota": "o limite de uso acabou por agora; tente mais tarde",
    "sem_internet": "estou sem conexão com a internet",
    "prazo": "a IA demorou demais; tente de novo em instantes",
    "indisponivel": "a IA está fora do ar; tente de novo em instantes",
}


class Recusa(Exception):
    """A ação não foi feita. O texto já é a frase para a voz; os campos vão junto na resposta."""

    def __init__(self, detalhe: str, **campos):
        super().__init__(detalhe)
        self.campos = campos


def responder(ok: bool, detalhe: str, **campos) -> str:
    return json.dumps({"ok": ok, **campos, "detalhe": detalhe}, ensure_ascii=False, default=str)


def atender(acao: str, fazer, *args) -> str:
    """Roda a ação, que devolve os campos da resposta, e escreve o JSON. Nenhum erro passa daqui."""
    try:
        campos = {"ok": True, "acao": acao, **fazer(*args)}
        return responder(campos.pop("ok"), campos.pop("detalhe"), **campos)
    except Recusa as recusa:
        return responder(False, str(recusa), acao=acao, **recusa.campos)
    except (Exception, SystemExit) as erro:
        if type(erro).__name__ == "FailSafeException":
            return responder(False, MOUSE_NO_CANTO, acao=acao)
        anotar(acao, erro)
        return responder(False, "Não consegui: o sistema recusou ou deu um erro no meio.", acao=acao)


def anotar(onde: str, erro: BaseException) -> None:
    # O texto completo de um erro de arquivo traz o caminho, e o nome de um arquivo pode dizer demais.
    motivo = getattr(erro, "strerror", None) or erro
    print(f"[{onde}] {type(erro).__name__}: {motivo}"[:160])


def registrar(player, linha: str) -> None:
    """Uma linha na tela. Só o nome da ação: texto digitado e dado da pessoa não passam por aqui."""
    try:
        if player is not None:
            player.write_log(f"SYS: {linha}")
    except Exception as erro:
        anotar("registro", erro)


def parametros(recebidos) -> dict:
    return recebidos if isinstance(recebidos, dict) else {}


def campo(p: dict, nome: str) -> str:
    """O parâmetro como texto, sem espaços nas pontas; nulo é o mesmo que ausente."""
    valor = p.get(nome)
    return "" if valor is None else str(valor).strip()


def nome_da_acao(p: dict) -> str:
    return re.sub(r"[\s-]+", "_", campo(p, "action").lower())


def simples(texto) -> str:
    """Para comparar nomes: sem acento, maiúscula, pontuação nem caractere invisível.

    O + e o # ficam, porque fazem parte do nome: "Notepad++" não é o Bloco de Notas.
    """
    aberto = unicodedata.normalize("NFKD", str(texto or "").casefold())
    visivel = "".join(c for c in aberto if unicodedata.category(c) not in ("Mn", "Cf"))
    return " ".join(re.sub(r"[^\w+#]|_", " ", visivel).split())


def motivo_da_ia() -> str:
    """Por que a última consulta não deu em nada, ou "" se a IA respondeu e a resposta é que não serviu."""
    from jarvis.nucleo import ia
    falha = ia.ultima_falha()
    return _MOTIVOS_DA_IA.get(falha, "não consegui a resposta da IA") if falha else ""


def quantos(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def rodar(comando: list[str], prazo: float = 5.0) -> str | None:
    """O que o comando escreveu, ou None se ele falta, falhou ou passou do prazo."""
    try:
        feito = subprocess.run(comando, stdin=subprocess.DEVNULL, capture_output=True, timeout=prazo,
                               encoding="utf-8", errors="replace", creationflags=plataforma.flags_sem_janela(),
                               # Saída sem tradução; o UTF-8 é para não perder os acentos de nomes e títulos.
                               env={**os.environ, "LC_ALL": "C.UTF-8"})
    except (OSError, subprocess.SubprocessError) as erro:
        anotar(comando[0], erro)
        return None
    return feito.stdout if feito.returncode == 0 else None
