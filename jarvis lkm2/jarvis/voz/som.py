"""O microfone e a caixa da conversa ao vivo.

O microfone entrega um bloco a cada 64 ms, na thread da placa de som. Quem decide para onde ele
vai é `destino_do_bloco`: a nuvem só recebe o que sobra depois de todas as recusas. A voz do
Jarvis chega em pedaços, espera numa fila curta de cortar e sai com a boca e a guarda de eco
sabendo a que horas cada trecho soa.
"""

from __future__ import annotations

import asyncio
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from jarvis.nucleo import dispositivos, preferencias, visemas
from jarvis.nucleo.eco import GuardaDeEco
from jarvis.voz import relogio

TAXA_MICROFONE = 16_000
TAXA_VOZ = 24_000
BLOCO = 1024

_FILA_DO_MICROFONE = 200        # blocos: quase 13 s
_PEDACO = 2400                  # bytes, 50 ms de voz: é o tamanho do atraso de um corte
_ESCRITA_MAXIMA = 9600          # bytes, 200 ms por entrega à placa
_PASSO_DA_BOCA = 0.02           # segundos
_ESPERA_POR_VOZ = 0.1
_CONFERIR_APARELHO = 2.0
_SILENCIO_QUE_ENCERRA = 4.0
_LATENCIA_PADRAO = 0.20
_CAUDA = 0.25
_CAUDA_POR_SILENCIO = 0.6
_FOLGA_DA_LINHA = 0.15
_VEZ_DO_CELULAR = 1.0

_NOMES = {"input": "microfone", "output": "alto-falante"}
_SEM_ESCOLHA = {"", dispositivos.PADRAO_DO_SISTEMA.casefold(), "system default"}    # o último ficou gravado em inglês


class SemAparelho(RuntimeError):
    """Nem o aparelho padrão do sistema abriu. O texto é para o usuário."""


@dataclass(frozen=True)
class Situacao:
    """O que se sabe na hora em que chega um bloco. As duas perguntas só são feitas se chegar a vez delas."""
    janela: bool = True
    recolhida: bool = False                 # a janela virou ilha porque o Jarvis dormiu
    falando: bool = False
    calado: bool = False                    # mudo ou dormindo
    cauda: bool = False                     # a fala acabou, mas ainda ecoa na sala
    tecla_solta: bool = False               # "segurar para falar" ligado e nada segurado
    celular: bool = False                   # o celular está mandando som
    pode_ouvir: Callable[[], bool] = lambda: True
    do_usuario: Callable[[], bool] = lambda: False


def destino_do_bloco(s: Situacao) -> str:
    """Para onde vai o bloco do microfone: "palmas", "palavra", "palmas e palavra", "eco", "envio" ou "nada"."""
    if not s.janela:
        return "palmas e palavra" if s.recolhida and not (s.falando or s.cauda) else "palmas"
    if s.falando:
        return "eco"
    if s.calado:
        # O próprio nome saindo da caixa abriria o microfone, e ele responderia a si mesmo.
        return "nada" if s.cauda else "palavra"
    if not s.pode_ouvir():
        return "nada"
    if s.cauda and not s.do_usuario():
        return "nada"
    if s.tecla_solta or s.celular:
        return "nada"
    return "envio"


class Som:
    def __init__(self, motor) -> None:
        self._motor = motor
        self.eco = GuardaDeEco()
        self.visemas = visemas.FluxoDeVisemas()
        self.fila_do_microfone: asyncio.Queue = asyncio.Queue(maxsize=_FILA_DO_MICROFONE)
        self.turno_fechado = False
        self._saida: deque[tuple[bytes, bool]] = deque()     # (som, tocar mesmo com ele dormindo)
        self._chegou_voz = asyncio.Event()
        self._latencia = _LATENCIA_PADRAO
        self._fim_previsto = 0.0                             # hora em que o último lote acaba de soar
        self._cauda_ate = 0.0
        self._celular_ate = 0.0
        self._erros: set[str] = set()
        self._enviou = False

    def recomecar(self) -> None:
        """Conexão nova: nada do que era da anterior serve."""
        self.fila_do_microfone = asyncio.Queue(maxsize=_FILA_DO_MICROFONE)
        self.esvaziar()
        self.turno_fechado = False
        self._enviou = False

    # ── microfone ────────────────────────────────────────────────────────────────

    async def ouvir(self) -> None:
        """Abre o microfone e fica até ser cancelada. Só levanta erro se nem o padrão do sistema abrir."""
        while True:
            fluxo = await self._abrir("input")
            try:
                while fluxo.active:
                    await asyncio.sleep(_CONFERIR_APARELHO)
            finally:
                await _fechar(fluxo)
            self._motor.ui.write_log("SYS: O microfone parou ou foi desligado. Vou abrir de novo.")

    def _ao_ouvir(self, bloco, _quantas, _quando, _aviso) -> None:
        """Na thread da placa de som. Um erro que escapasse daqui fecharia o microfone sem ninguém saber."""
        try:
            self._encaminhar(bloco.copy())        # a placa reaproveita a memória do bloco
        except Exception as erro:
            tipo = type(erro).__name__
            if tipo not in self._erros:
                self._erros.add(tipo)
                print(f"[Som] erro ao tratar o som do microfone ({tipo}): {erro}")

    def _encaminhar(self, bloco) -> None:
        motor, cauda = self._motor, self.em_cauda()
        nivel = visemas.nivel(bloco)
        falando = motor.falando
        if not falando and not cauda:
            self.eco.zerar()

        def do_usuario() -> bool:
            if not self.eco.e_voz_do_usuario(bloco, TAXA_MICROFONE, nivel):
                return False
            self._cauda_ate = 0.0
            return True

        destino = destino_do_bloco(Situacao(
            janela=motor.janela_aberta, recolhida=motor.recolhida, falando=falando,
            calado=motor.mudo or not motor.acordado, cauda=cauda, tecla_solta=motor.tecla_solta,
            celular=self.celular_na_vez(), pode_ouvir=motor.pode_ouvir, do_usuario=do_usuario))
        if destino == "eco":
            # A resposta não importa: enquanto ele fala, a guarda só aprende como a sala devolve o som.
            self.eco.e_voz_do_usuario(bloco, TAXA_MICROFONE, nivel)
        if "palmas" in destino:
            motor.palmas.feed(bloco)
        if "palavra" in destino:
            motor.detector.alimentar(bloco)
        if destino == "envio":
            motor.ui.set_audio_level(nivel)
            motor.laco.call_soon_threadsafe(self.enfileirar, bloco.tobytes())

    def enfileirar(self, pcm: bytes) -> None:
        """No laço. Cheia, a fila perde o mais antigo: o que acabou de ser dito vale mais."""
        fila = self.fila_do_microfone
        if fila.full():
            fila.get_nowait()
        fila.put_nowait({"data": pcm, "mime_type": f"audio/pcm;rate={TAXA_MICROFONE}"})
        if not self._enviou:
            self._enviou = True
            print("[Som] o microfone está mandando som para a conversa")

    # ── a vez do celular ─────────────────────────────────────────────────────────

    def celular_falou(self) -> None:
        self._celular_ate = relogio.agora() + _VEZ_DO_CELULAR

    def celular_na_vez(self) -> bool:
        return relogio.agora() < self._celular_ate

    # ── a voz que chega ──────────────────────────────────────────────────────────

    def receber(self, pcm: bytes, mesmo_dormindo: bool = False) -> None:
        for inicio in range(0, len(pcm), _PEDACO):
            self._saida.append((pcm[inicio:inicio + _PEDACO], mesmo_dormindo))
        self._chegou_voz.set()

    def esvaziar(self) -> int:
        """Joga fora o que falta tocar e devolve quantos pedaços eram. Pode ser chamada de qualquer thread."""
        jogados = 0
        while self._saida:
            try:
                self._saida.popleft()
            except IndexError:          # o tocador levou o último
                break
            jogados += 1
        self._fim_previsto = 0.0
        return jogados

    def comecar_resposta(self) -> None:
        self.turno_fechado = False
        self.visemas.zerar()            # a boca não herda a sobra da resposta anterior

    async def tocar(self) -> None:
        """Abre a caixa e fica até ser cancelada. Só levanta erro se nem o padrão do sistema abrir."""
        while True:
            fluxo = await self._abrir("output")
            escrita = threading.Lock()
            try:
                self._latencia = _latencia_de(fluxo)
                await self._tocar_nela(fluxo, escrita)
            finally:
                await _fechar(fluxo, escrita)
            self._motor.ui.write_log("SYS: O alto-falante parou ou foi desligado. Vou abrir de novo.")

    async def _tocar_nela(self, fluxo, escrita: threading.Lock) -> None:
        """Volta quando o aparelho deixa de responder."""
        ultimo_som = conferido = relogio.agora()
        while True:
            lote = await self._proximo_lote()
            agora = relogio.agora()
            if agora - conferido >= _CONFERIR_APARELHO:
                conferido = agora
                if not fluxo.active:
                    return
            if not lote:
                self._talvez_encerrar(agora - ultimo_som)
                continue
            if not self._motor.falando:
                self._motor.definir_fala(True)
            self._mostrar(lote)
            try:
                await asyncio.to_thread(_escrever, fluxo, escrita, lote)
            except Exception as erro:
                print(f"[Som] a caixa recusou o som: {erro}")
                return
            ultimo_som = relogio.agora()

    async def _proximo_lote(self) -> bytes:
        """O que houver na fila, até 200 ms de som; vazio se nada chegou por um instante."""
        if not self._saida:
            self._chegou_voz.clear()
            try:
                await asyncio.wait_for(self._chegou_voz.wait(), _ESPERA_POR_VOZ)
            except asyncio.TimeoutError:
                return b""
        lote = bytearray()
        while self._saida and len(lote) + _PEDACO <= _ESCRITA_MAXIMA:
            try:
                pedaco, mesmo_dormindo = self._saida.popleft()
            except IndexError:
                break
            if self._motor.pode_tocar(mesmo_dormindo):
                lote += pedaco
        return bytes(lote[:len(lote) // 2 * 2])

    def _talvez_encerrar(self, sem_som: float) -> None:
        # A espera é generosa de propósito: entre duas frases de uma resposta longa o Live fica
        # segundos calado, e abrir o microfone no meio fazia o Jarvis ouvir a própria voz e se
        # interromper. Quatro segundos de silêncio é pausa de quem terminou, não de quem respira.
        if not self._motor.falando or not (self.turno_fechado or sem_som >= _SILENCIO_QUE_ENCERRA):
            return
        self._motor.definir_fala(False)
        if not self.turno_fechado:
            self._cauda_ate += _CAUDA_POR_SILENCIO      # sem o fim do turno, o eco ainda pode estar no ar

    # ── boca, eco e linha do tempo ───────────────────────────────────────────────

    def _mostrar(self, lote: bytes) -> None:
        pcm = np.frombuffer(lote, dtype=np.int16)
        comeca = self._quando_soa(pcm.size / TAXA_VOZ)
        passos = visemas.analisar(pcm, TAXA_VOZ)
        quadros = self.visemas.quadros(passos, _PASSO_DA_BOCA) if passos else []
        nivel = max((passo[0] for passo in passos), default=0.0) if passos else visemas.nivel(pcm)
        if quadros:
            self._motor.ui.push_visemes(quadros, _PASSO_DA_BOCA, comeca)
        else:
            self._motor.ui.set_audio_level(nivel)
        self.eco.tocou(pcm, TAXA_VOZ, nivel)

    def _quando_soa(self, duracao: float) -> float:
        """A placa aceita o som antes de ele sair: cada lote começa onde o anterior termina, não na hora da entrega."""
        agora = relogio.hora()
        inicio = self._fim_previsto
        if 0 < agora - inicio < 1.0:
            # Para achar voz picotada pelo registro. De 1 s para cima é só a pausa entre duas frases.
            print(f"[Som] a voz ficou {(agora - inicio) * 1000:.0f} ms sem som")
        if inicio <= agora or inicio > agora + self._latencia + _FOLGA_DA_LINHA:
            inicio = agora + BLOCO / TAXA_VOZ
        self._fim_previsto = inicio + duracao
        return inicio

    def marcar_fala(self, falando: bool) -> None:
        """Começar a falar encerra a cauda da fala anterior; parar abre uma nova."""
        self._cauda_ate = 0.0 if falando else relogio.agora() + self._latencia + _CAUDA

    def em_cauda(self) -> bool:
        return relogio.agora() < self._cauda_ate

    # ── aparelhos ────────────────────────────────────────────────────────────────

    async def _abrir(self, tipo: str):
        """O aparelho escolhido pelo usuário ou, com aviso, o padrão do sistema."""
        nome, indice = await asyncio.to_thread(_escolhido, tipo)
        if indice is not None:
            try:
                return await self._abrir_em_fundo(tipo, indice)
            except Exception as erro:
                print(f"[Som] {nome} não abriu: {erro}")
        if nome:
            self._motor.ui.write_log(f"SYS: O {_NOMES[tipo]} {nome} não está disponível. Usando o padrão do sistema.")
        try:
            return await self._abrir_em_fundo(tipo, None)
        except Exception as erro:
            print(f"[Som] o {_NOMES[tipo]} padrão não abriu: {erro}")
            raise SemAparelho(f"Não encontrei nenhum {_NOMES[tipo]} que funcione. Confira se ele está ligado "
                              "e se o Jarvis tem permissão para usá-lo.") from erro

    async def _abrir_em_fundo(self, tipo: str, indice: int | None):
        abertura = asyncio.ensure_future(asyncio.to_thread(self._criar_fluxo, tipo, indice))
        try:
            return await asyncio.shield(abertura)
        except asyncio.CancelledError:
            # A thread vai até o fim: o aparelho que ela abrir precisa ser fechado por alguém.
            abertura.add_done_callback(lambda t: t.cancelled() or t.exception() or t.result().close())
            raise

    def _criar_fluxo(self, tipo: str, indice: int | None):
        import sounddevice as sd
        comum = {"device": indice, "channels": 1, "dtype": "int16", "blocksize": BLOCO}
        if tipo == "input":
            fluxo = sd.InputStream(samplerate=TAXA_MICROFONE, callback=self._ao_ouvir, **comum)
        else:
            fluxo = sd.RawOutputStream(samplerate=TAXA_VOZ, **comum)
        try:
            fluxo.start()
        except Exception:
            fluxo.close()
            raise
        return fluxo


def _escolhido(tipo: str) -> tuple[str, int | None]:
    """(nome salvo ou "", índice ou None). Com nome e sem índice, o aparelho escolhido não está lá."""
    nome = preferencias.microfone() if tipo == "input" else preferencias.alto_falante()
    if nome.strip().casefold() in _SEM_ESCOLHA:
        return "", None
    return nome, dispositivos.resolver(nome, tipo)


def _latencia_de(fluxo) -> float:
    try:
        latencia = float(fluxo.latency)
    except (AttributeError, TypeError, ValueError):
        return _LATENCIA_PADRAO
    return latencia if 0 < latencia < 1 else _LATENCIA_PADRAO


def _escrever(fluxo, escrita: threading.Lock, lote: bytes) -> None:
    with escrita:
        fluxo.write(lote)


async def _fechar(fluxo, escrita: threading.Lock | None = None) -> None:
    def fechar() -> None:
        with escrita or threading.Lock():       # fechar no meio de uma escrita derruba o PortAudio
            try:
                fluxo.close()
            except Exception as erro:
                print(f"[Som] erro ao fechar o aparelho: {erro}")
    await asyncio.shield(asyncio.to_thread(fechar))
