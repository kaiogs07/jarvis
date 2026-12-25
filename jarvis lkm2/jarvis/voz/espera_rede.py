"""A resposta de um pedido que veio do outro computador (jarvis/rede/pedidos.py).

Um pedido com ferramenta passa por vários fins de turno: o Jarvis anuncia ("vou listar os
arquivos"), usa a ferramenta, às vezes outra, e só então responde. Fechar no primeiro turno
devolvia o anúncio no lugar do resultado. Aqui a resposta só fecha quando há texto, nenhuma
ferramenta está rodando e passou um instante sem nada novo; o que foi dito antes da última
ferramenta é anúncio e não vai. Tudo na thread do laço da voz.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata

ASSENTAR = 3.0        # s sem nada novo depois de um turno com texto
PROMESSA = 12.0       # s a mais quando o texto só promete fazer e nenhuma ferramenta foi usada

_PROMESSA = re.compile(r"^(?:(?:certo|claro|ok|okay|pois nao|perfeito|entendido|sim|senhor)[, .!]+)*"
                       r"(?:ja )?(?:vou|irei|deixa|deixe|estou (?:verificando|procurando|listando|buscando|abrindo)|"
                       r"verificando|procurando|buscando|um momento|um instante|so um|i'll|i will|let me|one moment)\b")


def promete(texto: str) -> bool:
    limpo = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return bool(_PROMESSA.match(limpo.strip()))


class EsperaRede:
    def __init__(self, laco: asyncio.AbstractEventLoop):
        self.laco = laco
        self.futuro: asyncio.Future = laco.create_future()
        self.textos: list[str] = []
        self.usou = False
        self._rodando = 0
        self._anuncio = ""
        self._relogio: asyncio.TimerHandle | None = None

    def aberta(self) -> bool:
        return not self.futuro.done()

    def _parar(self) -> None:
        if self._relogio is not None:
            self._relogio.cancel()
            self._relogio = None

    def ferramenta_comecou(self, dito: str = "") -> None:
        """dito: o que já foi falado neste turno, que o fim de turno ainda vai repetir."""
        self._parar()
        self._rodando += 1
        self.usou = True
        self.textos.clear()
        self._anuncio = dito.strip() or self._anuncio

    def ferramenta_terminou(self) -> None:
        self._rodando = max(0, self._rodando - 1)

    def turno(self, texto: str) -> None:
        texto = texto.strip()
        if self._anuncio and texto.startswith(self._anuncio):
            texto = texto[len(self._anuncio):].strip()
        if texto:
            self._anuncio = ""
            if texto not in self.textos:
                self.textos.append(texto)
        if not self.textos or self._rodando or not self.aberta():
            return
        self._parar()
        espera = PROMESSA if not self.usou and promete(self.textos[-1]) else ASSENTAR
        self._relogio = self.laco.call_later(espera, self._fechar)

    def _fechar(self) -> None:
        self._relogio = None
        if self.aberta() and self.textos and not self._rodando:
            self.futuro.set_result(" ".join(self.textos))

    async def resposta(self, tempo: float) -> str:
        try:
            return await asyncio.wait_for(asyncio.shield(self.futuro), timeout=tempo)
        except asyncio.TimeoutError:
            if self._rodando:
                return "Recebi e ainda estou fazendo."
            if self.textos:
                return " ".join(self.textos)
            return ("Usei as ferramentas, mas a resposta não veio." if self.usou
                    else "Recebi e comecei, mas ainda não terminei.")
        finally:
            self._parar()
            self.futuro.cancel()
