"""O que os testes da voz usam no lugar do mundo: Gemini, placa de som, tela, celular, memória e relógio.

`Caso` monta tudo em pasta temporária. O laço destes testes não espera de verdade: quando não há nada
pronto nem thread trabalhando, o relógio dele pula para a próxima tarefa marcada.
"""

import asyncio
import contextlib
import functools
import io
import json
import selectors
import sys
import tempfile
import threading
import time
import types as tipos_do_python
import unittest
from collections import deque
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace as Coisa
from unittest import mock

import numpy as np
from google.genai import types

from jarvis import ajustes, aplicativo, camera, completo, configuracao, janela_ativa, lembretes, parte, tokens
from jarvis import ferramentas as pacote_das_ferramentas, memoria as pacote_da_memoria
from jarvis.nucleo import confirmacao, desfazer, dispositivos, ia, palavra, preferencias
from jarvis.nucleo.ferramental import Ferramenta
from jarvis.radar import perfil
from jarvis.voz import motor as modulo_do_motor, relogio

sexta, tela_ao_vivo, contas = parte("sexta"), parte("tela_ao_vivo"), parte("mente.contas")
paineis, remoto = parte("paineis.servico"), parte("remoto.servidor")
CHAVE = "AIza" "Sy-chave-de-mentira-dos-testes-0001"
TRAVOU = 8.0        # segundos de verdade


# ── o tempo ──────────────────────────────────────────────────────────────────────

class _Seletor(selectors.DefaultSelector):
    """Em vez de dormir até a próxima tarefa marcada, adianta o relógio do laço."""
    laco = None

    def select(self, timeout=None):
        prontos = super().select(0)
        if prontos or timeout == 0:
            return prontos
        laco = self.laco
        limite = time.monotonic() + TRAVOU
        while laco.em_voo or not laco._scheduled:
            prontos = super().select(0.002)
            if prontos:
                return prontos
            if time.monotonic() > limite:
                raise RuntimeError("o teste travou: uma thread não termina ou ninguém tem mais o que fazer")
        laco.adiantar(laco._scheduled[0]._when - laco.time())
        return []


class Laco(asyncio.SelectorEventLoop):
    def __init__(self):
        seletor = _Seletor()
        super().__init__(seletor)
        seletor.laco = self
        self.em_voo = 0             # threads pedidas por to_thread que ainda trabalham

    def time(self):
        return getattr(self, "_hora", 1000.0)

    def adiantar(self, segundos):
        self._hora = self.time() + max(0.0, segundos)

    def run_in_executor(self, executor, func, *args):
        futuro = super().run_in_executor(executor, func, *args)
        self.em_voo += 1
        futuro.add_done_callback(self._pousou)
        return futuro

    def _pousou(self, _futuro):
        self.em_voo -= 1

    async def shutdown_default_executor(self, timeout=None):
        """O prazo do asyncio é no relógio do laço, que pula: aqui se espera pelas threads de verdade."""
        if self._default_executor is not None:
            self._default_executor.shutdown(wait=True)


def no_laco(teste):
    """Um teste escrito com async, no laço que não espera."""
    @functools.wraps(teste)
    def rodar(self):
        with asyncio.Runner(loop_factory=lambda: self.laco) as corredor:
            corredor.run(teste(self))
    return rodar


# ── o Gemini ─────────────────────────────────────────────────────────────────────

class ErroDaApi(Exception):
    """Com os campos que o SDK põe em google.genai.errors.APIError."""

    def __init__(self, code, status=None, message=""):
        super().__init__(f"{code} {status}. {message}")
        self.code, self.status, self.message = code, status, message


COTA = ErroDaApi(429, "RESOURCE_EXHAUSTED", "You exceeded your current quota")
CHAVE_RECUSADA = ErroDaApi(1007, None, "API key not valid. Please pass a valid API key.")
ARGUMENTO = ErroDaApi(1007, "INVALID_ARGUMENT", "Request contains an invalid argument.")
CODIGO_RECUSADO = ErroDaApi(1008, None, "Requested entity was not found: session resumption handle")


def sem_internet():
    return OSError(8, "nodename nor servname provided, or not known")


def _conteudo(**campos):
    return types.LiveServerMessage(server_content=types.LiveServerContent(**campos))


def voz(bytes_de_som):
    dados = bytes_de_som if isinstance(bytes_de_som, bytes) else tom(bytes_de_som)
    parte = types.Part(inline_data=types.Blob(data=dados, mime_type="audio/pcm;rate=24000"))
    return _conteudo(model_turn=types.Content(role="model", parts=[parte]))


def legenda(texto):
    return _conteudo(output_transcription=types.Transcription(text=texto))


def ouvido(texto):
    return _conteudo(input_transcription=types.Transcription(text=texto))


def fim():
    return _conteudo(turn_complete=True)


def interrompido():
    return _conteudo(interrupted=True)


def codigo(valor, retomavel=True):
    return types.LiveServerMessage(session_resumption_update=types.LiveServerSessionResumptionUpdate(
        new_handle=valor, resumable=retomavel))


def vai_fechar(prazo):
    return types.LiveServerMessage(go_away=types.LiveServerGoAway(time_left=prazo))


def consumo(total):
    return types.LiveServerMessage(usage_metadata=types.UsageMetadata(total_token_count=total))


def chamada(ident, nome, **parametros):
    return types.FunctionCall(id=ident, name=nome, args=parametros)


def chama(*chamadas):
    return types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=list(chamadas)))


def cancela(*ids):
    return types.LiveServerMessage(tool_call_cancellation=types.LiveServerToolCallCancellation(ids=list(ids)))


def tom(quantos_bytes, taxa=24_000, forca=9000):
    """Som contínuo, em int16."""
    n = quantos_bytes // 2
    return (np.sin(np.arange(n) * 2 * np.pi * 220 / taxa) * forca).astype(np.int16).tobytes()


class Conexao:
    def __init__(self, caso):
        self._caso = caso
        self._chegando = asyncio.Queue()
        self.textos = []            # (texto, pede resposta)
        self.partes = []            # as mensagens inteiras
        self.sons = []
        self.videos = []
        self.respostas = []         # um item por envio, cada um com a lista de respostas
        self.ordem = []
        self.falha_ao_enviar = None

    def chega(self, *mensagens):
        for mensagem in mensagens:
            self._chegando.put_nowait(mensagem)

    def cai(self, erro=None):
        self._chegando.put_nowait(erro or ConnectionResetError("a rede caiu"))

    async def receive(self):
        while True:
            mensagem = await self._chegando.get()
            if isinstance(mensagem, BaseException):
                raise mensagem
            yield mensagem
            if mensagem.server_content and mensagem.server_content.turn_complete:
                return

    async def send_realtime_input(self, *, audio=None, video=None):
        self._conferir()
        if audio is not None:
            self.sons.append(audio)
        if video is not None:
            self.videos.append(video)

    async def send_client_content(self, *, turns, turn_complete=True):
        self._conferir()
        partes = turns["parts"]
        self.partes.append(partes)
        self.textos.append(("".join(p.get("text", "") for p in partes), turn_complete))
        self.ordem.append("texto")

    async def send_tool_response(self, *, function_responses):
        self._conferir()
        self.respostas.append(list(function_responses))
        self.ordem.append("resposta")

    def _conferir(self):
        if self.falha_ao_enviar:
            raise self.falha_ao_enviar

    def resultado(self, envio=-1, qual=0):
        """O JSON que a ferramenta devolveu ao modelo."""
        return json.loads(self.respostas[envio][qual].response["result"])


class Gemini:
    """O serviço: anota cada tentativa e segue o roteiro, um item por conexão (erro ou None)."""

    def __init__(self, caso):
        self._caso = caso
        self.tentativas = []
        self.conexoes = []
        self.roteiro = deque()
        self.ao_conectar = None

    def cliente(self, chave="", prazo_ms=None, http_options=None):
        versao = (http_options or {}).get("api_version")

        def conectar(*, model, config):
            self.tentativas.append(Coisa(modelo=model, config=config, versao=versao, chave=chave,
                                         quando=self._caso.laco.time()))
            return self._conexao()
        return Coisa(aio=Coisa(live=Coisa(connect=conectar)))

    @contextlib.asynccontextmanager
    async def _conexao(self):
        passo = self.roteiro.popleft() if self.roteiro else None
        if self.ao_conectar is not None:
            self.ao_conectar()
        if isinstance(passo, BaseException):
            raise passo
        conexao = Conexao(self._caso)
        self.conexoes.append(conexao)
        yield conexao

    def esperas(self):
        """Quanto tempo passou entre uma tentativa e a seguinte."""
        horas = [t.quando for t in self.tentativas]
        return [round(b - a, 1) for a, b in zip(horas, horas[1:])]

    def codigos(self):
        return [t.config.session_resumption.handle for t in self.tentativas]


# ── a placa de som ───────────────────────────────────────────────────────────────

class Fluxo:
    def __init__(self, placa, tipo, opcoes):
        self._placa, self.tipo, self.opcoes = placa, tipo, opcoes
        self.latency = placa.latencia
        self.active = False
        self.fechado = False
        self.escritas = []

    def start(self):
        if (self.tipo, self.opcoes["device"]) in self._placa.recusa:
            raise RuntimeError("Error opening stream: Invalid device [PaErrorCode -9996]")
        self.active = True
        self._placa.abertos.append(self)

    def close(self):
        self.active, self.fechado = False, True

    def write(self, lote):
        """Bloqueia enquanto o som toca, como a placa."""
        self.escritas.append(bytes(lote))
        self._placa.caso.laco.adiantar(len(lote) / 2 / self.opcoes["samplerate"])

    def entrega(self, bloco):
        self.opcoes["callback"](bloco, len(bloco), None, None)


class Placa(tipos_do_python.ModuleType):
    def __init__(self, caso):
        super().__init__("sounddevice")
        self.caso = caso
        self.recusa = set()             # {("input", None)...}: o que não abre
        self.latencia = 0.1
        self.abertos = []

    def InputStream(self, **opcoes):
        return Fluxo(self, "input", opcoes)

    def RawOutputStream(self, **opcoes):
        return Fluxo(self, "output", opcoes)

    def _ultimo(self, tipo):
        return next(f for f in reversed(self.abertos) if f.tipo == tipo)

    @property
    def microfone(self):
        return self._ultimo("input")

    @property
    def caixa(self):
        return self._ultimo("output")

    def tocado(self):
        return b"".join(lote for f in self.abertos if f.tipo == "output" for lote in f.escritas)


def bloco(valor=1000):
    """Um bloco do microfone como a placa entrega: matriz de uma coluna."""
    return np.full((1024, 1), valor, dtype=np.int16)


# ── a tela, o celular e o resto ──────────────────────────────────────────────────

class Tela:
    def __init__(self):
        self.muted = False
        self._win = None
        self.on_text_command = None
        self.estados = []
        self.linhas = []
        self.chamadas = []

    def set_state(self, estado):
        self.estados.append(estado)

    def write_log(self, linha):
        self.linhas.append(linha)

    def abrir_microfone(self):
        self.muted = False
        self.chamadas.append(("abrir_microfone",))

    def prompt_reconfig(self):
        self._win._ready = False
        self.chamadas.append(("prompt_reconfig",))

    def __getattr__(self, nome):
        if nome.startswith("on_") or nome.startswith("_"):
            raise AttributeError(nome)
        return lambda *a, **k: self.chamadas.append((nome, *a))

    def vezes(self, *chamada):
        return sum(c[:len(chamada)] == chamada for c in self.chamadas)

    def tem_linha(self, trecho):
        return any(trecho.casefold() in linha.casefold() for linha in self.linhas)


class Sinal:
    """O sinal do Qt que o HUD liga de volta à voz."""

    def __init__(self, ao_emitir):
        self.emit = ao_emitir


class Janela:
    def __init__(self):
        self._ready = True
        self._cedeu = False
        self._ilha = None
        self.titulos = []
        self.filtros = []
        self._wake_hit_sig = Sinal(lambda: self._ao_wake())
        self._palma_hit_sig = Sinal(lambda: self._ao_palma())

    def setWindowTitle(self, titulo):
        self.titulos.append(titulo)

    def installEventFilter(self, filtro):
        self.filtros.append(filtro)


class Celular:
    """No lugar do DashboardServer."""

    def __init__(self):
        self.comandos = asyncio.Queue()
        self.audio_celular = asyncio.Queue()
        self.app = object()
        self.recebeu = []
        self.ouviu = []

    def set_connect_callback(self, fn):
        self.conectou = fn

    def set_wake_callback(self, fn):
        self.acordar = fn

    async def serve(self):
        await asyncio.Event().wait()

    async def broadcast(self, mensagem):
        self.recebeu.append(mensagem)

    def enviar_audio(self, pcm):
        self.ouviu.append(pcm)

    def new_key(self):
        return "chave-do-celular"

    def get_url(self):
        return "https://192.168.0.2:8765"

    def get_manual_url(self):
        return "https://192.168.0.2:8765/entrar"

    def get_urls_extras(self):
        return ["https://100.64.0.2:8765"]

    def link_pareamento(self, chave):
        return f"jarvis://{chave}"

    def situacoes(self):
        return [m["state"] for m in self.recebeu if m["type"] == "status"]


class Detector:
    """No lugar da palavra de ativação."""

    def __init__(self, ao_ouvir, log=print, avisar=None):
        self.ouviu, self.log, self.avisar = ao_ouvir, log, avisar
        self.pronto = False
        self.carrega = True
        self.pode_carregar = threading.Event()
        self.pode_carregar.set()
        self.blocos = 0

    def iniciar(self):
        self.pode_carregar.wait(TRAVOU)
        self.pronto = self.carrega
        return self.carrega

    def alimentar(self, _bloco):
        self.blocos += 1


class Palmas:
    def __init__(self, ao_ouvir):
        self.ouviu = ao_ouvir
        self.blocos = 0

    def feed(self, _bloco):
        self.blocos += 1


class Tecla:
    alcance = "window"
    rotulo = "Ctrl+Espaço"

    def __init__(self, ao_mudar):
        self._ao_mudar = ao_mudar
        self.segurada = False

    def iniciar(self):
        return self.alcance

    def parar(self):
        self.segurada = False

    def segurar(self, valor):
        if valor != self.segurada:
            self.segurada = valor
            self._ao_mudar(valor)


class NaHora:
    """No lugar da thread que grava em disco: faz na mesma hora, na ordem pedida."""

    def submit(self, funcao):
        futuro = Future()
        try:
            futuro.set_result(funcao())
        except Exception as erro:
            futuro.set_exception(erro)
        return futuro


class Memoria:
    def __init__(self):
        self.falas = []
        self.compactou = 0

    def registrar(self, papel, texto, canal="voz"):
        self.falas.append((papel, texto, canal))

    def compactar(self):
        self.compactou += 1


class Olho:
    """A câmera ou a tela ao vivo."""

    def __init__(self, caso):
        self._caso = caso
        self._ativa = False
        self.para_voz = True
        self.aberta_em = 0.0
        self.imagem = (b"jpeg", "Janela: Figma")
        self.paradas = 0

    def ativa(self):
        return self._ativa

    def iniciar(self, modo="janela"):
        self.modo, self._ativa, self.aberta_em = modo, True, self._caso.laco.time()

    def parar(self):
        estava, self._ativa = self._ativa, False
        self.paradas += estava
        return estava

    # câmera
    def foto(self):
        if isinstance(self.imagem, Exception):
            raise self.imagem
        return self.imagem[0], "image/jpeg", "FaceTime HD"

    def recente(self):
        return self.imagem[0]

    # tela
    def quadro(self, forcar=False):
        if isinstance(self.imagem, Exception):
            raise self.imagem
        return self.imagem


class SemTela(RuntimeError):
    pass


def ferramenta(nome, executar, **campos):
    return Ferramenta(nome=nome, descricao=campos.pop("descricao", f"Does {nome}."),
                      parametros={"type": "OBJECT", "properties": {"texto": {"type": "STRING"}}},
                      executar=executar, origem="jarvis/teste", embutida=True, **campos)


# ── o caso ───────────────────────────────────────────────────────────────────────

class Caso(unittest.TestCase):
    """`self.motor` só existe depois de `montar()`; `await self.ligar()` monta, roda e espera a conexão."""

    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.laco = Laco()
        self.addCleanup(lambda: self.laco.is_closed() or self.laco.close())
        self.console = io.StringIO()
        saida = contextlib.redirect_stdout(self.console)
        saida.__enter__()
        self.addCleanup(saida.__exit__, None, None, None)

        self.gemini, self.placa, self.tela = Gemini(self), Placa(self), Tela()
        self.memoria = Memoria()
        self.camera, self.tela_viva = Olho(self), Olho(self)
        self.ferramentas = []                   # as do catálogo
        self.capturas = []                      # o que se pediu a captura.telas
        self.imagens = [(b"png1", "image/png", "Monitor 1 de 1")]
        self.motor = self.tarefa = None
        self._trocar_o_mundo()

    def _trocar_o_mundo(self):
        for nome in ("CHAVES", "CHAVES_LEGADAS", "MEMORIA_LEGADA", "EXTENSOES"):
            self.trocar(configuracao, nome, self.pasta / nome.lower())
        self.trocar(configuracao, "DADOS", self.pasta)
        self.trocar(ajustes, "ARQUIVO", self.pasta / "ajustes.json")
        self.trocar(relogio, "agora", self.laco.time)
        self.trocar(relogio, "hora", lambda: 1_700_000_000.0 + self.laco.time())
        self.trocar(ia, "novo_cliente", self.gemini.cliente)
        self.trocar(ia, "_agora", self.laco.time)
        self.trocar(ia, "_descansos", {})

        catalogo = tipos_do_python.ModuleType("jarvis.ferramentas.catalogo")
        catalogo.registrar = lambda registro: [registro.adicionar(f) for f in self.ferramentas]
        captura = tipos_do_python.ModuleType("jarvis.ferramentas.captura")
        captura.telas, captura.SemTela = self._telas, SemTela
        self.permissao = captura.exigir_gravacao_de_tela = mock.Mock()
        self.vigia = mock.Mock(**{"conferir.return_value": None})
        vigia = Coisa(Vigia=lambda: self.vigia, estado_do_sistema=lambda: '{"ok": true, "detalhe": "tudo bem"}')
        self.monitores = mock.Mock(**{"conferir.return_value": [], "listar.return_value": []})
        self.compat = Coisa(set_trim_notifier=mock.Mock(), format_memory_for_prompt=lambda: "[MEMÓRIA] gosta de café",
                            update_memory=mock.Mock(), search_memory=mock.Mock(return_value="Nenhuma lembrança."))
        servico = Coisa(instancia=lambda: self.memoria, limpar=lambda texto: str(texto or "").replace(CHAVE, "[omitida]").strip())
        self._comecar(mock.patch.dict("sys.modules", {"sounddevice": self.placa}))
        for pacote, falsos in (
                (pacote_das_ferramentas, {"catalogo": catalogo, "captura": captura, "vigia_sistema": vigia,
                                          "monitores": self.monitores}),
                (pacote_da_memoria, {"compat": self.compat, "servico": servico})):
            for nome, modulo in falsos.items():
                sys.modules[f"{pacote.__name__}.{nome}"] = modulo
                self.trocar(pacote, nome, modulo, create=True)

        self.trocar(dispositivos, "configurar", mock.Mock())
        self.trocar(dispositivos, "aquecer", mock.Mock())
        self.aparelhos = {}
        self.trocar(dispositivos, "resolver", lambda nome, _tipo: self.aparelhos.get(nome))
        self.trocar(palavra, "pronto", mock.Mock(return_value=False))
        self.trocar(palavra, "instalar", mock.Mock(return_value=(False, "sem rede")))
        self.trocar(palavra, "Detector", Detector)
        self.trocar(modulo_do_motor, "DetectorPalma", Palmas)
        self.trocar(modulo_do_motor, "SegurarParaFalar", Tecla)

        for nome in ("registrar_live", "turno_voz", "nova_sessao_voz"):
            self.trocar(tokens, nome, mock.Mock())

        self.trocar(aplicativo, "notificar", mock.Mock())
        self.trocar(aplicativo, "sair", mock.Mock())
        self.trocar(aplicativo, "na_interface", lambda fn: fn())
        self.trocar(lembretes, "definir_saidas", mock.Mock())
        self.trocar(janela_ativa, "iniciar", mock.Mock())
        self.trocar(janela_ativa, "fotografar", mock.Mock(return_value=(b"jan", "image/jpeg", "Janela: Figma")))
        self.trocar(camera, "ao_vivo", self.camera)
        self.trocar(camera, "ritmo", lambda: (1.0, 5.0))
        self.trocar(camera, "pendencia", mock.Mock(return_value=("", ["FaceTime HD"])))
        self.trocar(camera, "preferida", mock.Mock(return_value="FaceTime HD"))
        self.trocar(perfil, "contexto", lambda: "[PERFIL]")
        if completo():
            self._parte_paga()
        self.addCleanup(desfazer.limpar)
        self.addCleanup(confirmacao.cancelar, "teste")

        preferencias.gravar(gemini_api_key=CHAVE)
        ajustes.salvar({"wake": False, "face_lock": False})

    def _parte_paga(self):
        self.trocar(remoto, "DashboardServer", Celular)
        self.trocar(tela_ao_vivo, "ao_vivo", self.tela_viva)
        self.trocar(tela_ao_vivo, "ritmo", lambda: (2.0, 10.0))
        self.trocar(contas, "texto_para_voz", lambda: "")
        self.trocar(paineis, "disponivel", lambda: False)
        self.trocar(sexta, "ativa", mock.Mock(return_value=False))
        self.trocar(sexta, "ajustes", lambda: {"nome": "Sexta"})
        self.trocar(sexta, "bloco_prompt", lambda: "[SEXTA]")
        self.trocar(sexta, "ligar", mock.Mock())

    def _telas(self, qual="all"):
        self.capturas.append(qual)
        if isinstance(self.imagens, Exception):
            raise self.imagens
        return list(self.imagens)

    def _comecar(self, troca):
        troca.start()
        self.addCleanup(troca.stop)

    def trocar(self, onde, nome, valor, **opcoes):
        self._comecar(mock.patch.object(onde, nome, valor, **opcoes))

    # ── andar ────────────────────────────────────────────────────────────────────

    def criar(self):
        return modulo_do_motor.MotorDeVoz(self.tela)

    def montar(self):
        self.motor = self.criar()
        self.motor._escritor.shutdown()
        self.motor._escritor = NaHora()
        self.esperar_thread("palavra-preparar")
        return self.motor

    async def ligar(self):
        if self.motor is None:
            self.montar()
        self.tarefa = asyncio.create_task(self.motor.run())
        await self.ate(lambda: self.motor.conexao is not None)
        await self.passar()
        return self.conexao

    @property
    def conexao(self) -> Conexao:
        return self.gemini.conexoes[-1]

    @property
    def celular(self) -> Celular:
        return self.motor.servidor

    async def passar(self, segundos=0.01):
        """O tempo do laço só anda com todas as threads paradas: ao voltar, o que estava em curso assentou."""
        await asyncio.sleep(segundos)

    async def ate(self, condicao, prazo=400.0):
        limite = self.laco.time() + prazo
        while not condicao():
            if self.tarefa is not None and self.tarefa.done():
                self.tarefa.result()            # o motor morreu: melhor o erro dele que o prazo
            if self.laco.time() > limite:
                raise AssertionError("o que o teste esperava não aconteceu")
            await asyncio.sleep(0.01)

    async def dizer(self, *mensagens):
        self.conexao.chega(*mensagens)
        await self.passar()

    async def nova_conexao(self, quantas):
        await self.ate(lambda: len(self.gemini.conexoes) >= quantas and self.motor.conexao is self.conexao)
        await self.passar()

    @staticmethod
    def esperar_thread(nome):
        for thread in threading.enumerate():
            if thread.name == nome:
                thread.join(TRAVOU)
