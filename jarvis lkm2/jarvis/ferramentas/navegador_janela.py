"""A janela que o Jarvis comanda: um navegador de verdade, visível, dirigido pelo Playwright.

Cada janela tem uma thread com o próprio laço de eventos, porque os objetos do Playwright só valem onde
nasceram. As duas vivem juntas: fechada a janela, pelo Jarvis ou pela pessoa, a thread acaba. Os pedidos
chegam de qualquer thread por `pedir` e são atendidos um de cada vez, na ordem.

Este é o único arquivo que importa o Playwright, e só quando uma janela nasce: sem o pacote, abrir sites no
navegador da pessoa continua funcionando.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import re
import threading
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from jarvis import plataforma
from jarvis.ferramentas.navegador_enderecos import PORTAS_DO_JARVIS, ErroDoNavegador, e_do_jarvis
from jarvis.ferramentas.navegador_instalados import Programa, falado

PREPARAR_S = 20
ABRIR_S = 25
NAVEGAR_S = 30
FECHAR_S = 10
ASSENTAR_S = 0.4         # tempo para a página reagir a um clique antes de contar o que mudou
TEXTO_MINIMO_S = 2.0     # `texto_sossegado` nunca devolve antes disso
TEXTO_PARADO_S = 1.0     # sem crescer por este tempo, o texto está completo
_ENTRE_LEITURAS_S = 0.25

DEMOROU = "A página não respondeu a tempo, então desisti desse pedido."
FECHADA = "A janela que eu controlava foi fechada."
_PAINEL = "Não mexo nas telas do próprio Jarvis pela janela que eu controlo."
_NAO_NASCEU = "Não consegui abrir a janela do navegador que eu controlo."
_FALTA_NAVEGADOR = "Para mexer nas páginas eu preciso do Google Chrome. Instale o Chrome e peça de novo."
_CAIXA = "A página abriu uma caixa de aviso ou confirmação, e eu recusei."
_ARQUIVO = ("O site mandou um arquivo, mas ele não ficou guardado; para baixar, abra o site na sua própria janela.")
_ABA_NOVA = "Abriu uma aba nova, e é nela que eu estou agora."

_ENDERECO_VIGIADO = re.compile(
    rf"^(?:https?|wss?)://[^/?#]*:(?:{'|'.join(map(str, PORTAS_DO_JARVIS))})(?:[/?#]|$)", re.I)


def registrar_causa(onde: str, erro: BaseException) -> None:
    """A causa técnica vai para o console sem o texto do erro: o Playwright repete nele o que foi digitado."""
    codigo = re.search(r"net::\w+", str(erro))
    print(f"[Navegador] {onde}: {type(erro).__name__}{' ' + codigo[0] if codigo else ''}")


def demorou(erro: BaseException) -> bool:
    return "Timeout" in type(erro).__name__


class Prazo:
    """O tempo que resta para um pedido.

    Cada passo recebe o menor entre o próprio teto e o que sobrou. Assim o navegador desiste sozinho antes
    da resposta, e nenhum clique acontece depois que a pessoa ouviu que não deu.
    """

    def __init__(self, segundos: float):
        self._fim = time.monotonic() + segundos

    def ate(self, segundos: float) -> Prazo:
        menor = Prazo(segundos)
        menor._fim = min(menor._fim, self._fim)
        return menor

    def segundos(self, teto: float) -> float:
        resta = min(teto, self._fim - time.monotonic())
        if resta <= 0:
            raise ErroDoNavegador(DEMOROU)
        return resta

    def ms(self, teto: float) -> float:
        return self.segundos(teto) * 1000


# ---------------------------------------------------------------- o navegador de verdade
@contextlib.asynccontextmanager
async def abrir_contexto(programa: Programa, perfil: Path):
    """Um navegador aberto com o perfil do Jarvis; fecha ao sair. Os testes trocam esta função por uma falsa."""
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        raise ErroDoNavegador("Só consigo abrir sites: falta instalar o Playwright, o componente que mexe "
                              "nas páginas.") from None
    gerente = async_playwright()
    try:
        try:
            playwright = await asyncio.wait_for(gerente.start(), PREPARAR_S)
        except Exception as erro:
            registrar_causa("preparo", erro)
            raise ErroDoNavegador("O controle do navegador não ficou pronto. Tente de novo.") from None
        contexto = await _lancar(playwright.chromium, programa, perfil)
        try:
            yield contexto
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(contexto.close(), FECHAR_S * 0.7)
    finally:
        # Encerrar o Playwright também derruba um navegador que não quis fechar.
        with contextlib.suppress(Exception):
            await asyncio.wait_for(gerente.__aexit__(None, None, None), FECHAR_S * 0.2)


async def _lancar(chromium, programa: Programa, perfil: Path):
    if programa.nome == "chromium" and not Path(chromium.executable_path).is_file():
        raise ErroDoNavegador(_FALTA_NAVEGADOR)
    # As perguntas de primeira execução e de navegador padrão e os aplicativos do Chrome o Playwright já dispensa.
    opcoes = {
        "headless": False, "no_viewport": True, "timeout": ABRIR_S * 1000,
        # Sem a segunda opção, alguns sites pedem verificação de robô à própria pessoa.
        "args": ["--start-maximized", "--disable-blink-features=AutomationControlled"],
    }
    try:
        contexto = await _pelo_canal(chromium, programa, perfil, opcoes)
        if contexto is None:
            contexto = await chromium.launch_persistent_context(
                perfil, executable_path=programa.executavel or None, **opcoes)
    except Exception as erro:
        registrar_causa(f"abrir o {programa.nome}", erro)
        if _perfil_preso(perfil, erro):
            raise ErroDoNavegador(f"Uma janela antiga do {falado(programa.nome)}, que eu controlava, continua aberta. "
                                  "Feche aquela janela e peça de novo.") from None
        raise ErroDoNavegador(_NAO_NASCEU) from None
    if plataforma.MAC:
        await _maximizar(contexto)
    return contexto


async def _pelo_canal(chromium, programa: Programa, perfil: Path, opcoes: dict):
    """None quando o Playwright não acha o programa: ele só procura no lugar de fábrica."""
    if not programa.canal:
        return None
    try:
        return await chromium.launch_persistent_context(perfil, channel=programa.canal, **opcoes)
    except Exception as erro:
        if "is not found" in str(erro):
            return None
        raise


async def _maximizar(contexto) -> None:
    """No Mac, o Chrome ignora --start-maximized."""
    with contextlib.suppress(Exception):
        sessao = await contexto.new_cdp_session(contexto.pages[0])
        janela = await sessao.send("Browser.getWindowForTarget")
        await sessao.send("Browser.setWindowBounds",
                          {"windowId": janela["windowId"], "bounds": {"windowState": "maximized"}})
        await sessao.detach()


def _perfil_preso(perfil: Path, erro: Exception) -> bool:
    """Outra janela segura este perfil? O aviso do Chrome vem no idioma do sistema, então vale olhar a trava dele."""
    if re.search(r"ProcessSingleton|existing browser session|already in use", str(erro)):
        return True
    if plataforma.WINDOWS:
        return (perfil / "lockfile").exists()
    try:
        dono = (perfil / "SingletonLock").readlink().name.rpartition("-")[2]
        import psutil
        return psutil.pid_exists(int(dono))
    except (OSError, ValueError, ImportError):
        return False


def _pasta_do_perfil(nome: str) -> Path:
    """Os logins feitos na janela controlada moram aqui. O caminho não muda: quem já entrou continua dentro."""
    pasta = Path.home() / ".jarvis_profiles" / nome
    try:
        pasta.parent.mkdir(mode=0o700, exist_ok=True)
        pasta.mkdir(mode=0o700, exist_ok=True)
    except OSError as erro:
        registrar_causa("pasta do perfil", erro)
        raise ErroDoNavegador(_NAO_NASCEU) from None
    return pasta


async def _vigiar(rota) -> None:
    if await asyncio.to_thread(e_do_jarvis, rota.request.url):
        await rota.abort("blockedbyclient")
    else:
        await rota.continue_()


# ---------------------------------------------------------------- a janela
class Janela:
    """Uma janela controlada e a thread dela. Nasce ao ser criada; `aberta` fica falso quando ela acaba."""

    def __init__(self, programa: Programa, anterior: Janela | None = None):
        self.nome = programa.nome
        self.programa = programa
        self.atendeu: set[str] = set()       # navegadores que a pessoa usa ou pediu e esta janela atendeu
        self.aberta = True
        self.comeco = anterior.endereco_final if anterior else ""   # onde a pessoa estava ao fechar a anterior
        self.endereco_final = ""
        self.pagina = None
        self._anterior = anterior
        self._contexto = None
        self._avisos: list[str] = []
        self._de_proposito = False           # a última aba está sendo fechada a pedido
        self._motivo = FECHADA               # o que dizer a quem ficou na fila quando ela acabou
        self._porta = threading.Lock()       # ninguém entra na fila depois que a janela decidiu acabar
        self._laco = asyncio.new_event_loop()
        self._vez = asyncio.Lock()
        self._pronta = self._laco.create_future()
        self._vida: asyncio.Task | None = None
        self._thread = threading.Thread(target=self._rodar, name=f"navegador-{self.nome}", daemon=True)
        self._thread.start()

    # -- de qualquer thread
    def pedir(self, trabalho: Callable[[Janela, Prazo], Awaitable], limite: float):
        """Faz `trabalho(janela, prazo)` quando chegar a vez e devolve o resultado. Só levanta ErroDoNavegador."""
        with self._porta:
            if not self.aberta:
                raise ErroDoNavegador(self._motivo)
            # A folga deixa o navegador desistir antes de quem espera.
            futuro = asyncio.run_coroutine_threadsafe(self._atender(trabalho, Prazo(limite * 0.95)), self._laco)
        try:
            return futuro.result(limite)
        except concurrent.futures.TimeoutError:
            futuro.cancel()
            raise ErroDoNavegador(DEMOROU) from None
        except concurrent.futures.CancelledError:
            raise ErroDoNavegador(self._motivo) from None

    def fechar(self, esperar_vez: float = 25, limite: float = FECHAR_S) -> bool:
        """Fecha depois do que já estava na fila. Falso se a janela não quis fechar."""
        async def despedida(_janela, _prazo):
            self._acabar()
        with contextlib.suppress(ErroDoNavegador):
            self.pedir(despedida, esperar_vez)
        self.mandar_fechar()
        return self.esperar_fim(limite)

    def mandar_fechar(self) -> None:
        """Fecha já, sem esperar ninguém."""
        with contextlib.suppress(RuntimeError):   # o laço já acabou
            self._laco.call_soon_threadsafe(self._acabar)

    def esperar_fim(self, limite: float) -> bool:
        self._thread.join(limite)
        return not self._thread.is_alive()

    # -- a vida da janela, na thread dela
    def _rodar(self) -> None:
        self._vida = self._laco.create_task(self._viver())
        try:
            self._laco.run_until_complete(self._vida)
        except asyncio.CancelledError:
            pass
        finally:
            self._laco.close()

    async def _viver(self) -> None:
        try:
            await self._esperar_a_anterior()
            async with abrir_contexto(self.programa, _pasta_do_perfil(self.nome)) as contexto:
                await self._receber(contexto)
                self._pronta.set_result(None)
                await asyncio.Event().wait()   # até `_acabar`
        except ErroDoNavegador as erro:
            self._motivo = str(erro)
        except Exception as erro:
            registrar_causa(f"janela do {self.nome}", erro)
            if not self._pronta.done():
                self._motivo = _NAO_NASCEU
        finally:
            with self._porta:
                self.aberta = False
            if not self._pronta.done():
                self.endereco_final = self.comeco   # a próxima tentativa parte do mesmo lugar
            await self._dispensar_a_fila()

    async def _esperar_a_anterior(self) -> None:
        """Dois navegadores não dividem o mesmo perfil: a janela que está saindo precisa sair."""
        fim = self._laco.time() + FECHAR_S
        while self._anterior is not None and self._anterior._thread.is_alive() and self._laco.time() < fim:
            await asyncio.sleep(0.05)
        self._anterior = None

    async def _dispensar_a_fila(self) -> None:
        await asyncio.sleep(0)   # quem entrou por último vira tarefa agora
        fila = asyncio.all_tasks() - {asyncio.current_task()}
        for tarefa in fila:
            tarefa.cancel()
        await asyncio.gather(*fila, return_exceptions=True)

    def _acabar(self) -> None:
        if self.aberta:
            with self._porta:
                self.aberta = False
            self._vida.cancel()

    def _sumiu(self) -> None:
        """Acabou sem ninguém ter pedido: guarda onde estava, para continuar dali."""
        if self.aberta and not self._de_proposito:
            self.endereco_final = self.endereco or self.comeco
            self._acabar()

    async def _receber(self, contexto) -> None:
        self._contexto = contexto
        contexto.on("page", self._chegou_aba)
        contexto.on("close", lambda *_: self._sumiu())
        contexto.on("dialog", self._recusar_caixa)
        contexto.on("download", lambda *_: self._avisos.append(_ARQUIVO))
        await contexto.route(_ENDERECO_VIGIADO, _vigiar)
        if not contexto.pages:
            await contexto.new_page()
        for pagina in contexto.pages:
            self._acompanhar(pagina)
        self.pagina = contexto.pages[0]

    # -- o que a página faz por conta própria
    def _acompanhar(self, pagina) -> None:
        # Fechar a janela fecha as abas uma a uma: conferir só depois diz em qual a pessoa estava.
        pagina.on("close", lambda *_: self._laco.call_later(ASSENTAR_S, self._conferir_abas))

    def _chegou_aba(self, pagina) -> None:
        self._acompanhar(pagina)
        self.pagina = pagina

    async def _recusar_caixa(self, caixa) -> None:
        saindo = caixa.type == "beforeunload"   # recusar esta prenderia a página onde está
        if not saindo:
            self._avisos.append(_CAIXA)
        with contextlib.suppress(Exception):
            await (caixa.accept() if saindo else caixa.dismiss())

    def _abas(self) -> list:
        return [aba for aba in self._contexto.pages if not aba.is_closed()]

    def _conferir_abas(self) -> None:
        abas = self._abas()
        if not abas:
            self._sumiu()
        elif self.pagina.is_closed():
            self.pagina = abas[-1]

    def com_avisos(self, frase: str) -> str:
        """A frase mais o que a página fez no meio: caixa recusada, arquivo perdido, aba nova."""
        return " ".join(dict.fromkeys([frase, *self._avisos]))

    # -- a fila
    async def _atender(self, trabalho: Callable[[Janela, Prazo], Awaitable], prazo: Prazo):
        await asyncio.shield(self._pronta)
        async with self._vez:
            self._conferir_abas()
            if not self.aberta:
                raise ErroDoNavegador(FECHADA)
            self._avisos.clear()
            try:
                return await trabalho(self, prazo)
            except ErroDoNavegador as erro:
                raise ErroDoNavegador(self.com_avisos(str(erro))) from None
            except asyncio.CancelledError:
                self._sumiu()   # o navegador ainda faria o que já recebeu, e a pessoa já ouviu que falhou
                raise
            except Exception as erro:
                registrar_causa("pedido", erro)
                frase = DEMOROU if demorou(erro) else "Não consegui fazer isso no navegador."
                raise ErroDoNavegador(self.com_avisos(frase) if self.aberta else FECHADA) from None

    # -- o que se faz com ela (só de dentro de um trabalho)
    @property
    def endereco(self) -> str:
        """Onde está; "" numa aba em branco ou na página de erro do navegador."""
        atual = self.pagina.url if self.pagina is not None else ""
        return atual if atual.startswith(("http://", "https://")) else ""

    @property
    def em_branco(self) -> bool:
        return self.pagina.url in ("", "about:blank")

    async def agir(self, fazer: Callable[[Janela, dict, Prazo], Awaitable[dict]], pedido: dict, prazo: Prazo,
                   mexe: bool) -> dict:
        """Executa uma ação na página em uso e conta o que veio junto. `mexe`: a página pode reagir a ela."""
        await self._sair_do_jarvis()
        antes = self._abas()
        resposta = await fazer(self, pedido, prazo)
        if self.aberta and mexe:
            await asyncio.sleep(ASSENTAR_S)
            novas = [aba for aba in self._abas() if aba not in antes]
            if novas:
                self.pagina = novas[-1]
                self._avisos.append(_ABA_NOVA)
                with contextlib.suppress(Exception):
                    await self.pagina.wait_for_load_state("domcontentloaded", timeout=prazo.ms(5))
            await self._sair_do_jarvis()
        return {**resposta, "detalhe": self.com_avisos(resposta["detalhe"])}

    async def ir(self, endereco: str, prazo: Prazo) -> None:
        """Leva a página em uso até o endereço. Levanta ErroDoNavegador se ela não chegou lá."""
        if await asyncio.to_thread(e_do_jarvis, endereco):
            raise ErroDoNavegador(_PAINEL)
        falha = await self._navegar(endereco, prazo)
        if falha and self.em_branco:
            # Uma aba recém-nascida às vezes ignora o primeiro endereço; outra aba resolve.
            presa = self.pagina
            self.pagina = await self._contexto.new_page()
            with contextlib.suppress(Exception):
                await presa.close()
            falha = await self._navegar(endereco, prazo)
        if falha:
            raise ErroDoNavegador(falha)
        await self._sair_do_jarvis()
        self.comeco = ""

    async def _navegar(self, endereco: str, prazo: Prazo) -> str:
        """"" se abriu; senão, a frase do que deu errado."""
        antes = self.pagina.url
        try:
            await self.pagina.goto(endereco, wait_until="domcontentloaded", timeout=prazo.ms(NAVEGAR_S))
        except ErroDoNavegador:
            raise
        except Exception as erro:
            if demorou(erro) and self.endereco and self.pagina.url != antes:
                return ""   # a página é outra; o que falta é imagem ou anúncio
            registrar_causa("navegação", erro)
            return _porque_nao_abriu(erro)
        return "" if self.endereco else "Esse site não abriu."

    async def abrir_aba(self, endereco: str, prazo: Prazo) -> None:
        """Aba nova, que vira a página em uso. Se o endereço não abrir, volta para a de antes."""
        anterior = self.pagina
        self.pagina = await self._contexto.new_page()
        if not endereco:
            return
        try:
            await self.ir(endereco, prazo)
        except ErroDoNavegador:
            perdida, self.pagina = self.pagina, anterior
            with contextlib.suppress(Exception):
                await perdida.close()
                await anterior.bring_to_front()
            raise

    async def com_teto(self, gesto: Awaitable, segundos: float):
        """Para o que o Playwright faz sem prazo próprio. Se travar, o gesto ainda poderia acontecer mais tarde:
        a janela é descartada."""
        try:
            return await asyncio.wait_for(gesto, segundos)
        except asyncio.TimeoutError:
            self._sumiu()
            raise ErroDoNavegador(DEMOROU) from None

    async def fechar_aba(self, prazo: Prazo) -> bool:
        """Fecha a aba em uso. Verdadeiro se era a última, e a janela foi junto."""
        self._de_proposito = len(self._abas()) == 1
        try:
            await asyncio.wait_for(self.pagina.close(), prazo.segundos(5))
        finally:
            self._de_proposito = False
        abas = self._abas()
        if not abas:
            self._acabar()
            return True
        self.pagina = abas[-1]
        with contextlib.suppress(Exception):
            await self.pagina.bring_to_front()
        return False

    async def _sair_do_jarvis(self) -> None:
        """`_vigiar` não vê redirecionamento, só o primeiro endereço; por isso a página também é conferida."""
        if await asyncio.to_thread(e_do_jarvis, self.pagina.url):
            with contextlib.suppress(Exception):
                await self.pagina.goto("about:blank", timeout=5000)
            raise ErroDoNavegador(_PAINEL)

    async def texto(self, prazo: Prazo) -> str:
        """O texto visível da página em uso."""
        return (await self.pagina.locator("body").inner_text(timeout=prazo.ms(10))).strip()

    async def texto_sossegado(self, espera: float, prazo: Prazo) -> str:
        """O texto depois que para de crescer: preços e listas chegam aos poucos."""
        inicio = cresceu_em = self._laco.time()
        texto = ""
        while True:
            novo = await self.texto(prazo)
            agora = self._laco.time()
            if len(novo) > len(texto):
                cresceu_em = agora
            texto = novo
            parou = texto and agora - cresceu_em >= TEXTO_PARADO_S and agora - inicio >= TEXTO_MINIMO_S
            if parou or agora - inicio >= espera:
                return texto
            await asyncio.sleep(_ENTRE_LEITURAS_S)


def _porque_nao_abriu(erro: Exception) -> str:
    motivo = str(erro)
    if demorou(erro):
        return "O site não respondeu a tempo."
    if "ERR_NAME_NOT_RESOLVED" in motivo:
        return "Não achei esse site: o endereço não existe ou está escrito errado."
    if "ERR_INTERNET_DISCONNECTED" in motivo or "ERR_NETWORK" in motivo:
        return "Não abriu: parece que estamos sem internet."
    if "ERR_BLOCKED_BY_CLIENT" in motivo:
        return _PAINEL
    if "Download is starting" in motivo:
        return "Esse endereço é um arquivo, não uma página."
    return "Esse site não abriu."
