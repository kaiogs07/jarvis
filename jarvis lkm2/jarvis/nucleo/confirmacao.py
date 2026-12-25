"""Porteiro das ações sem volta: nada acontece até uma pessoa clicar no aviso da janela do Jarvis.

A ferramenta entrega a ação pronta em `pedir` e recebe a resposta para o modelo na hora.
A ação só roda quando o botão da janela chama `responder(True)`. Nenhuma ferramenta, rota
do celular ou parâmetro do modelo pode chamar `responder`: aceitar é só da pessoa.

Há um pedido por vez, com prazo, e só na memória: fechar o Jarvis esquece.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

PRAZO_S = 90.0
MAX_RESULTADO = 300        # o que a ação devolve, na linha do registro
CONFERIR_A_CADA = 1.0      # segundos; ao acordar o computador, o aviso vencido some logo


@dataclass(eq=False)
class _Pedido:
    chave: str
    titulo: str
    executar: Callable[[], str | None]
    saindo: bool = False                        # já respondido ou vencido, com o aviso sumindo da tela
    resolvido: threading.Event = field(default_factory=threading.Event)
    # Dois relógios: em alguns sistemas o monotônico para enquanto o computador dorme.
    limite: float = field(default_factory=lambda: time.monotonic() + PRAZO_S)
    limite_na_parede: float = field(default_factory=lambda: time.time() + PRAZO_S)

    def restante(self) -> float:
        return min(self.limite - time.monotonic(), self.limite_na_parede - time.time())


# Protege o pedido e avisa quando ele sai. Nunca fica presa durante uma chamada para fora.
_vaga = threading.Condition()
_atual: _Pedido | None = None
_mostrar: Callable[[str, str], None] | None = None
_esconder: Callable[[], None] | None = None
_log: Callable[[str], None] | None = None


def ligar(mostrar, esconder, log=None) -> None:
    """Diz como a janela mostra e esconde o aviso e onde ficam as linhas do registro. Pode ser trocado depois."""
    global _mostrar, _esconder, _log
    with _vaga:
        _mostrar, _esconder, _log = mostrar, esconder, log


def pedir(chave: str, titulo: str, detalhe: str, executar: Callable[[], str | None]) -> str:
    """Mostra o aviso e volta na hora, com a resposta em JSON para o modelo."""
    global _atual
    # Título vazio pareceria "nada pendente" para quem protege o mouse enquanto há aviso na tela.
    titulo = " ".join(str(titulo or "").split()) or "Confirmar esta ação"
    with _vaga:
        mostrar = _mostrar
        if mostrar is None:
            return _recusa("sem_tela", "Isto precisa de um clique na janela do Jarvis, e ela não está disponível. "
                                       "A ação não foi feita.")
        if not callable(executar):
            return _recusa("falha", "Não consegui abrir o pedido de confirmação. A ação não foi feita.")
        # Entre a resposta e o sumiço do aviso passa um instante; mostrar outro ali o faria sumir junto.
        _vaga.wait_for(lambda: _atual is None or not _atual.saindo, timeout=1.0)
        anterior = _atual
        if anterior is not None and (anterior.saindo or anterior.restante() > 0):
            return _recusa("ja_ha_confirmacao", f"Já há outro aviso esperando resposta na janela do Jarvis: "
                                                f"{anterior.titulo}. Ele vem primeiro; esta ação não foi feita.",
                           confirmar=anterior.titulo)
        pedido = _atual = _Pedido(str(chave or "acao"), titulo, executar)
    if anterior is not None:
        _fechar_aviso()
        _dar_por_vencido(anterior)
    try:
        mostrar(titulo, str(detalhe or ""))
    except Exception as erro:
        _liberar(pedido)
        _registrar(f"ERR: O aviso de confirmação não abriu ({titulo}): {_motivo(erro)}")
        return _recusa("falha", "Não consegui mostrar o aviso de confirmação. A ação não foi feita.")
    _registrar(f"SYS: Esperando confirmação: {titulo}")
    threading.Thread(target=_vigiar, args=(pedido,), name="confirmacao-prazo", daemon=True).start()
    return json.dumps({
        "ok": True, "situacao": "esperando_confirmacao", "confirmar": titulo,
        "aviso": "Ainda não foi feito. Só a pessoa pode confirmar, com um clique na janela do Jarvis; você não pode "
                 "confirmar por ela.",
        "detalhe": f"Está parado, esperando o seu clique na janela do Jarvis: {titulo}.",
    }, ensure_ascii=False)


def responder(aceitou: bool) -> None:
    """O clique da pessoa. Só o botão da janela chama isto; volta na hora, porque roda na thread dela."""
    pedido = _encerrar()
    if pedido is None:
        _fechar_aviso()
    elif pedido.restante() <= 0:
        _dar_por_vencido(pedido)
    elif aceitou is not True:
        _registrar(f"SYS: Cancelado: {pedido.titulo}")
    else:
        threading.Thread(target=_executar, args=(pedido,), name=f"confirmacao-{pedido.chave}", daemon=True).start()


def cancelar(chave: str) -> bool:
    """Retira o pedido com esta chave, sem executar. Falso se ele não está esperando."""
    pedido = _encerrar(lambda p: p.chave == chave)
    if pedido is not None:
        _registrar(f"SYS: Cancelado: {pedido.titulo}")
    return pedido is not None


def titulo_pendente() -> str:
    """O título do aviso que espera resposta, ou "" se não há nenhum."""
    with _vaga:
        if _atual is None or _atual.saindo or _atual.restante() <= 0:
            return ""
        return _atual.titulo


def exige(assunto: str) -> bool:
    """Se o usuário quer confirmar este assunto na tela (`confirmar` em ajustes.json: codigo, mensagens)."""
    from jarvis import ajustes
    try:
        return bool((ajustes.carregar(estrito=True).get("confirmar") or {}).get(assunto))
    except Exception:
        return True        # sem conseguir ler a escolha, perguntar é o erro que não custa nada


# ---------------------------------------------------------------- por dentro

def _encerrar(serve=lambda pedido: True) -> _Pedido | None:
    """Tira o pedido em aberto e o aviso da tela. Quem chega primeiro leva; os outros recebem None."""
    with _vaga:
        pedido = _atual
        if pedido is None or pedido.saindo or not serve(pedido):
            return None
        pedido.saindo = True
    _fechar_aviso()
    _liberar(pedido)
    return pedido


def _liberar(pedido: _Pedido) -> None:
    """Abre lugar para o próximo pedido."""
    global _atual
    with _vaga:
        pedido.resolvido.set()
        if _atual is pedido:
            _atual = None
        _vaga.notify_all()


def _vigiar(pedido: _Pedido) -> None:
    """Faz o aviso sumir da tela quando o prazo acaba sem resposta."""
    while (falta := pedido.restante()) > 0:
        if pedido.resolvido.wait(min(falta, CONFERIR_A_CADA)):
            return
    if _encerrar(lambda p: p is pedido) is not None:
        _dar_por_vencido(pedido)


def _dar_por_vencido(pedido: _Pedido) -> None:
    pedido.resolvido.set()
    _registrar(f"SYS: Prazo vencido, nada foi feito: {pedido.titulo}")


def _executar(pedido: _Pedido) -> None:
    try:
        resultado = " ".join(str(pedido.executar() or "feito").split())
    except (Exception, SystemExit) as erro:
        _registrar(f"ERR: {pedido.titulo}: {_motivo(erro)}")
    else:
        _registrar(f"SYS: {pedido.titulo}: {resultado[:MAX_RESULTADO]}")


def _fechar_aviso() -> None:
    if _esconder is None:
        return
    try:
        _esconder()
    except Exception as erro:
        print(f"[confirmacao] o aviso não fechou: {_motivo(erro)}")


def _registrar(linha: str) -> None:
    if _log is None:
        return
    try:
        _log(linha)
    except Exception as erro:
        print(f"[confirmacao] linha fora do registro: {_motivo(erro)}")


def _motivo(erro: BaseException) -> str:
    return (str(erro).strip() or type(erro).__name__)[:MAX_RESULTADO]


def _recusa(situacao: str, detalhe: str, **campos) -> str:
    return json.dumps({"ok": False, "situacao": situacao, "detalhe": detalhe, **campos}, ensure_ascii=False)
