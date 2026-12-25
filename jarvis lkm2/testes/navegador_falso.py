"""Um navegador de mentira para os testes: páginas em memória com a mesma interface do Playwright.

Cada chamada é conferida com a assinatura do Playwright instalado, para o teste não passar com um método ou
parâmetro que não existe lá.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import inspect
from dataclasses import dataclass, field


class TimeoutError(Exception):   # noqa: A001 - o do Playwright tem este nome e não é o do Python
    pass


@functools.cache
def assinatura(classe: str, metodo: str):
    """A do Playwright instalado; None sem ele."""
    try:
        from playwright import async_api
    except ImportError:
        return None
    return inspect.signature(getattr(getattr(async_api, classe), metodo))


def como_no_playwright(classe: str):
    def decorar(funcao):
        @functools.wraps(funcao)
        def chamar(self, *args, **kw):
            verdadeira = assinatura(classe, funcao.__name__)
            if verdadeira:
                verdadeira.bind(self, *args, **kw)
            return funcao(self, *args, **kw)
        return chamar
    return decorar


_da_pagina, _do_alvo, _do_contexto = map(como_no_playwright, ("Page", "Locator", "BrowserContext"))


@dataclass
class Elemento:
    texto: str = ""
    papel: str = ""
    nome: str = ""               # nome acessível
    placeholder: str = ""
    rotulo: str = ""
    alt: str = ""
    title: str = ""
    css: tuple[str, ...] = ()
    visivel: bool = True
    foco: bool = False
    aceita: bool = True          # falso: o clique ou o preenchimento estoura o prazo
    ao_clicar: object = None     # função(página), que pode ser corrotina
    valor: str = ""
    eventos: list = field(default_factory=list)


@dataclass
class Conteudo:
    titulo: str = ""
    texto: str = ""              # ou função() -> texto, para página que cresce
    elementos: list = field(default_factory=list)


class Mundo:
    """A internet do teste e tudo o que os navegadores fizeram nela."""

    def __init__(self):
        self.paginas: dict[str, Conteudo] = {}
        self.desvios: dict[str, str] = {}          # endereço -> para onde redireciona
        self.falhas: dict[str, object] = {}        # endereço -> exceção, ou função(página) que age e levanta
        self.idas: list[str] = []
        self.contextos: list[Contexto] = []
        self.nao_nasce: list[Exception] = []       # uma por tentativa de abrir
        self.ao_fechar: dict[str, object] = {}     # navegador -> corrotina rodada no fechamento
        self.pedidos: list[tuple] = []             # (programa, perfil) de cada janela

    @contextlib.asynccontextmanager
    async def abrir_contexto(self, programa, perfil):
        """Entra no lugar de navegador_janela.abrir_contexto."""
        self.pedidos.append((programa, perfil))
        if self.nao_nasce:
            raise self.nao_nasce.pop(0)
        contexto = Contexto(self, programa.nome)
        self.contextos.append(contexto)
        try:
            yield contexto
        finally:
            if programa.nome in self.ao_fechar:
                await self.ao_fechar[programa.nome]()
            await contexto.close()


class Contexto:
    def __init__(self, mundo: Mundo, nome: str):
        self.mundo, self.nome = mundo, nome
        self.fechado = False
        self.vigias: list[tuple] = []
        self.ouvintes: dict[str, list] = {}
        self.pages: list[Pagina] = [Pagina(self)]
        self.laco = asyncio.get_running_loop()

    @_do_contexto
    def on(self, event, f):
        self.ouvintes.setdefault(event, []).append(f)

    @_do_contexto
    async def route(self, url, handler):
        self.vigias.append((url, handler))

    @_do_contexto
    async def new_page(self):
        pagina = Pagina(self)
        self.pages.append(pagina)
        self.avisar("page", pagina)
        return pagina

    @_do_contexto
    async def close(self):
        if not self.fechado:
            self.fechado = True
            for pagina in list(self.pages):
                pagina.fechar_ja()
            self.avisar("close", self)

    def avisar(self, evento, *args):
        _emitir(self.ouvintes, evento, *args)

    def pessoa_fecha(self, navegador_termina=True):
        """A pessoa fecha a janela no X. No Mac o navegador continua vivo, sem janela nenhuma."""
        async def fechar():
            if navegador_termina:
                await self.close()
            else:
                for pagina in list(self.pages):
                    pagina.fechar_ja()
        asyncio.run_coroutine_threadsafe(fechar(), self.laco).result(2)


def _emitir(ouvintes, evento, *args):
    for f in ouvintes.get(evento, []):
        saida = f(*args)
        if inspect.isawaitable(saida):
            asyncio.ensure_future(saida)


class Caixa:
    def __init__(self, tipo):
        self.type, self.resposta = tipo, ""
        self.respondida = asyncio.Event()

    async def accept(self):
        self.resposta = "aceita"
        self.respondida.set()

    async def dismiss(self):
        self.resposta = "recusada"
        self.respondida.set()


class Pagina:
    def __init__(self, contexto: Contexto):
        self.contexto = contexto
        self.historico, self.aqui = ["about:blank"], 0
        self.fechada = False
        self.gestos: list[tuple] = []
        self.ouvintes: dict[str, list] = {}
        self.keyboard, self.mouse = Teclado(self), Mouse(self)

    @property
    def url(self):
        return self.historico[self.aqui]

    def mudar(self, endereco):
        self.historico[self.aqui + 1:] = [endereco]
        self.aqui += 1

    def fechar_ja(self):
        if not self.fechada:
            self.fechada = True
            self.contexto.pages.remove(self)
            _emitir(self.ouvintes, "close", self)

    async def perguntar(self, tipo):
        """Mostra uma caixa, que prende a página até alguém responder."""
        caixa = Caixa(tipo)
        self.contexto.avisar("dialog", caixa)
        await caixa.respondida.wait()
        return caixa.resposta

    @property
    def conteudo(self) -> Conteudo:
        return self.contexto.mundo.paginas.get(self.url, Conteudo())

    def _alvo(self, serve):
        return Alvo(self, lambda: [e for e in self.conteudo.elementos if serve(e)])

    # -- a interface do Playwright
    @_da_pagina
    def on(self, event, f):
        self.ouvintes.setdefault(event, []).append(f)

    @_da_pagina
    def is_closed(self):
        return self.fechada

    @_da_pagina
    async def goto(self, url, *, wait_until=None, timeout=None):
        assert timeout and timeout > 0, "sem prazo, o Playwright espera para sempre"
        mundo = self.contexto.mundo
        mundo.idas.append(url)
        falha = mundo.falhas.get(url)
        if callable(falha):
            saida = falha(self)
            if inspect.isawaitable(saida):
                await saida
        elif falha:
            raise falha
        self.mudar(mundo.desvios.get(url, url))

    async def _andar(self, passo):
        if not 0 <= self.aqui + passo < len(self.historico):
            return None
        self.aqui += passo
        return object()

    @_da_pagina
    async def go_back(self, *, wait_until=None, timeout=None):
        return await self._andar(-1)

    @_da_pagina
    async def go_forward(self, *, wait_until=None, timeout=None):
        return await self._andar(+1)

    @_da_pagina
    async def reload(self, *, wait_until=None, timeout=None):
        self.gestos.append(("reload",))

    @_da_pagina
    async def close(self):
        self.fechar_ja()

    @_da_pagina
    async def bring_to_front(self):
        self.gestos.append(("frente",))

    @_da_pagina
    async def wait_for_load_state(self, state=None, *, timeout=None):
        pass

    @_da_pagina
    async def title(self):
        return self.conteudo.titulo

    @_da_pagina
    async def evaluate(self, expression):
        return [1000, 600]

    @_da_pagina
    async def screenshot(self, *, type=None, timeout=None):
        return f"imagem {type}".encode()

    @_da_pagina
    def get_by_role(self, role, *, name=None, exact=None):
        return self._alvo(lambda e: e.papel == role and e.visivel and (name is None or _igual(e.nome, name, exact)))

    @_da_pagina
    def get_by_text(self, text, *, exact=None):
        return self._alvo(lambda e: _igual(e.texto, text, exact))

    @_da_pagina
    def get_by_placeholder(self, text, *, exact=None):
        return self._alvo(lambda e: _igual(e.placeholder, text, exact))

    @_da_pagina
    def get_by_label(self, text, *, exact=None):
        return self._alvo(lambda e: _igual(e.rotulo, text, exact))

    @_da_pagina
    def get_by_alt_text(self, text, *, exact=None):
        return self._alvo(lambda e: _igual(e.alt, text, exact))

    @_da_pagina
    def get_by_title(self, text, *, exact=None):
        return self._alvo(lambda e: _igual(e.title, text, exact))

    @_da_pagina
    def locator(self, selector):
        if selector == "body":
            return Corpo(self)
        if selector == ":focus":
            return self._alvo(lambda e: e.foco)
        pedidos = {parte.strip() for parte in selector.split(",")}
        return self._alvo(lambda e: pedidos & set(e.css))


def _igual(valor, pedido, exato):
    if exato:
        return valor == pedido
    return bool(valor) and pedido.casefold() in valor.casefold()


class Corpo:
    def __init__(self, pagina):
        self.pagina = pagina

    async def inner_text(self, *, timeout=None):
        texto = self.pagina.conteudo.texto
        return texto() if callable(texto) else texto


class Alvo:
    """Um localizador: só procura na página quando alguém usa."""

    def __init__(self, pagina, achar):
        self.pagina, self.achar = pagina, achar

    @property
    def first(self):
        return Alvo(self.pagina, lambda: self.achar()[:1])

    @property
    def last(self):
        return Alvo(self.pagina, lambda: self.achar()[-1:])

    @_do_alvo
    def filter(self, *, visible=None):
        return Alvo(self.pagina, lambda: [e for e in self.achar() if e.visivel == visible])

    @_do_alvo
    def or_(self, locator):
        return Alvo(self.pagina, lambda: [e for e in self.pagina.conteudo.elementos
                                          if e in self.achar() or e in locator.achar()])

    @_do_alvo
    def and_(self, locator):
        return Alvo(self.pagina, lambda: [e for e in self.achar() if e in locator.achar()])

    @_do_alvo
    async def count(self):
        return len(self.achar())

    def _um(self, timeout) -> Elemento:
        assert timeout and timeout > 0
        achados = self.achar()
        if not achados or not achados[0].visivel or not achados[0].aceita:
            raise TimeoutError(f"Timeout {timeout}ms exceeded.")
        return achados[0]

    @_do_alvo
    async def click(self, *, timeout=None):
        elemento = self._um(timeout)
        if elemento.ao_clicar:
            saida = elemento.ao_clicar(self.pagina)
            if inspect.isawaitable(saida):
                await saida
        elemento.eventos.append("clique")

    @_do_alvo
    async def fill(self, value, *, timeout=None):
        try:
            elemento = self._um(timeout)
        except TimeoutError as erro:
            raise TimeoutError(f'{erro} Call log: fill("{value}")') from None   # o de verdade repete o valor
        elemento.valor = value
        elemento.eventos.append(f"preencheu {len(value)}")

    @_do_alvo
    async def press_sequentially(self, text, *, delay=None, timeout=None):
        elemento = self._um(timeout)
        elemento.valor += text
        elemento.eventos.append(f"teclou {len(text)}")

    @_do_alvo
    async def focus(self, *, timeout=None):
        for outro in self.pagina.conteudo.elementos:
            outro.foco = False
        self._um(timeout).foco = True


class Teclado:
    def __init__(self, pagina):
        self.pagina = pagina

    @como_no_playwright("Keyboard")
    async def press(self, key):
        if len(key) > 1 and key not in ("Enter", "Escape", "F5", "Control+A"):
            raise Exception(f'Unknown key: "{key}"')
        self.pagina.gestos.append(("tecla", key))

    @como_no_playwright("Keyboard")
    async def insert_text(self, text):
        for elemento in self.pagina.conteudo.elementos:
            if elemento.foco:
                elemento.valor += text
                elemento.eventos.append(f"colou {len(text)}")


class Mouse:
    def __init__(self, pagina):
        self.pagina = pagina

    @como_no_playwright("Mouse")
    async def move(self, x, y):
        pass

    @como_no_playwright("Mouse")
    async def wheel(self, delta_x, delta_y):
        self.pagina.gestos.append(("roda", delta_y))
