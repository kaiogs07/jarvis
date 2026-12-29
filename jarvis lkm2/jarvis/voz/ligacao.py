"""A conexão com o modelo: abrir, perceber por que caiu e decidir quando e como abrir de novo.

Cada tentativa monta tudo do zero, então o que o usuário mudou no painel vale na próxima. O que passa
de uma para outra é pouco: o código que retoma a conversa, as opções que este modelo já recusou e
quanto esperar.
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass, replace

from google.genai import types

from jarvis import parte
from jarvis.nucleo import ia, preferencias, servico
from jarvis.voz import conversa, relogio
from jarvis.voz.conversa import Opcoes, PedidoDeReconexao, SemChave
from jarvis.voz.som import SemAparelho

MODELO_RESERVA = "models/gemini-3.1-flash-live-preview"

_ESCADA = (3.0, 6.0, 12.0, 24.0, 48.0, 60.0)
_CONEXAO_BOA = 30.0             # segundos no ar que devolvem a escada ao começo
_ESPERA_SEM_VAGA = 15.0
_FOLGA_DO_FIM = 2.0
_OLHAR_A_CHAVE = 1.0


@dataclass
class _Tentativa:
    cliente: object
    modelo: str
    destino: str                # o mesmo modelo, com o nome que o serviço da chave espera
    config: object
    escolha: tuple[str, int]    # (modelo pedido, marca da chave): a quem pertencem as recusas


class Ligacao:
    def __init__(self, motor) -> None:
        self._motor = motor
        self.conectando = False
        self._trava = threading.Lock()
        self._pedido = asyncio.Event()             # há uma reconexão pedida e ainda não cumprida
        self._limpa = False                        # e ela quer uma conversa nova
        self._sala_nova = False
        self._fim: float | None = None             # instante em que o servidor vai encerrar
        self._quedas = 0
        self._desde: float | None = None           # desde quando esta conexão está no ar
        self._abertura_feita = False
        self._recomecar_escolhas()

    def _recomecar_escolhas(self) -> None:
        self._opcoes = Opcoes()
        self._opcoes_de: tuple[str, int] | None = None
        self._recusado: tuple[str, int] | None = None     # o modelo escolhido que nem simples foi aceito
        self._sem_vaga: set[str] = set()

    # ── pedidos, de qualquer thread ──────────────────────────────────────────────

    def pedir(self, manter_conversa: bool = True, sala_nova: bool = False) -> None:
        """Vários pedidos valem por um, e basta um deles querer a conversa limpa."""
        with self._trava:
            self._limpa = self._limpa or not manter_conversa
            self._sala_nova = self._sala_nova or sala_nova
        laco = self._motor.laco
        if laco is None:                           # a primeira conexão ainda vai ser montada
            self._pedido.set()
        else:
            laco.call_soon_threadsafe(self._pedido.set)

    def fim_anunciado(self, segundos: float) -> None:
        """O servidor avisou que vai encerrar: melhor sair num momento de silêncio do que no meio de uma frase."""
        self._fim = relogio.agora() + max(0.0, segundos - _FOLGA_DO_FIM)

    # ── o laço ───────────────────────────────────────────────────────────────────

    async def manter(self) -> None:
        """Não volta: só o cancelamento sai daqui."""
        while True:
            retomando = False
            tentativa = None
            try:
                self._mostrar(conectando=True)
                self._cumprir_pedido()
                retomando = self._motor.conversa.retomada is not None
                tentativa = await asyncio.to_thread(self._preparar)
                await self._conversar(tentativa)
                erro: BaseException = ConnectionError("a conversa terminou sem aviso")
            except asyncio.CancelledError:
                raise
            except Exception as falha:             # inclusive grupos: um cancelamento sozinho não entra aqui
                erro = falha
            espera = await asyncio.to_thread(self._decidir, erro, tentativa, retomando)
            self._mostrar(conectando=espera == 0)
            if espera != 0:
                self._motor.ao_celular({"type": "status", "state": "sleeping"})
            if espera is None:
                await self._esperar_chave()
            elif espera:
                await asyncio.sleep(espera)

    def _mostrar(self, conectando: bool) -> None:
        self.conectando = conectando
        self._motor.mostrar_estado()

    def _cumprir_pedido(self) -> None:
        with self._trava:
            limpa, self._limpa = self._limpa, False
            self._pedido.clear()
        if limpa:
            self._motor.conversa.retomada = None

    def _preparar(self) -> _Tentativa:
        """Fora do laço: lê ajustes, chave e memória do disco."""
        from jarvis.provedores import descobrir
        motor = self._motor
        chave = descobrir.chave_da_voz() or preferencias.chave_gemini()
        if not chave:
            raise SemChave("não há chave do Gemini")
        servico.descobrir(chave)                   # uma vez por chave AQ.: decide para onde a conversa vai
        escolha = (ia.modelo_ao_vivo(), hash(chave))
        if self._recusado != escolha:
            self._recusado = None
        modelo = MODELO_RESERVA if self._recusado else escolha[0]
        if self._opcoes_de != (modelo, escolha[1]):
            self._opcoes, self._opcoes_de = Opcoes(), (modelo, escolha[1])
        motor.nome = conversa.nome_do_assistente()
        instrucao = conversa.montar_instrucao(motor)
        config = conversa.montar_config(motor, instrucao, motor.conversa.retomada, self._opcoes)
        motor.despacho.paralelas = {d["name"] for d in motor.registro.declaracoes()
                                    if d.get("behavior") == "NON_BLOCKING"}
        # O áudio proativo só existe na versão de prévia da API.
        versao = "v1alpha" if config.proactivity else "v1beta"
        cliente = ia.novo_cliente(chave, http_options={"api_version": versao})
        return _Tentativa(cliente, modelo, ia.nome_no_destino(modelo, chave), config, escolha)

    async def _conversar(self, tentativa: _Tentativa) -> None:
        motor = self._motor
        retomada = motor.conversa.retomada
        async with tentativa.cliente.aio.live.connect(model=tentativa.destino, config=tentativa.config) as conexao:
            if self._pedido.is_set():              # chegou com a configuração já montada: refaz com a nova
                raise PedidoDeReconexao
            self._desde, self._fim = relogio.agora(), None
            with self._trava:
                sala_nova, self._sala_nova = self._sala_nova, False
            self.conectando = False
            motor.conectou(conexao, recuperada=retomada is not None, sala_nova=sala_nova)
            try:
                async with asyncio.TaskGroup() as tarefas:
                    for tarefa in (motor.conversa.receber(conexao), self._mandar_microfone(conexao),
                                   motor.som.ouvir(), motor.som.tocar(), motor.despacho.rodar(),
                                   motor.rondas.espera(), motor.rondas.camera(), motor.rondas.tela(),
                                   motor.rondas.som_do_celular(), self._vigiar_pedido(), self._vigiar_fim()):
                        tarefas.create_task(tarefa)
                    motor.em_fundo(self._abrir_o_dia())
            finally:
                motor.desconectou()

    async def _mandar_microfone(self, conexao) -> None:
        fila = self._motor.som.fila_do_microfone
        while True:
            await conexao.send_realtime_input(audio=types.Blob(**await fila.get()))

    async def _abrir_o_dia(self) -> None:
        motor = self._motor
        if self._abertura_feita or not motor.acordado or not await asyncio.to_thread(_tem_abertura):
            return
        if not self._abertura_feita:               # outra conexão pode ter chegado aqui durante a leitura
            self._abertura_feita = True
            await motor.abertura_do_dia()

    async def _vigiar_pedido(self) -> None:
        await self._pedido.wait()
        raise PedidoDeReconexao

    async def _vigiar_fim(self) -> None:
        motor = self._motor
        while self._fim is None or (relogio.agora() < self._fim and (
                motor.falando or motor.despacho.ocupado or motor.conversa.turno_aberto)):
            await asyncio.sleep(0.2)
        raise PedidoDeReconexao

    # ── a queda ──────────────────────────────────────────────────────────────────

    def _decidir(self, erro: BaseException, tentativa: _Tentativa | None, retomando: bool) -> float | None:
        """Quantos segundos esperar antes da próxima; None = até haver uma chave nova."""
        conectou = self._desde is not None
        if conectou and relogio.agora() - self._desde >= _CONEXAO_BOA:
            self._quedas = 0
            self._sem_vaga.clear()
        self._desde = None
        tipo = conversa.classificar(erro, retomando=retomando, conectou=conectou)
        if tipo == "pedido":
            return 0.0
        self._registrar(tipo, erro)
        if tipo == "retomada":
            self._motor.conversa.retomada = None
            self._dizer("SYS: Não deu para recuperar a conversa anterior. Começando uma nova.")
            return 0.0
        if tipo == "chave":
            return None
        if tentativa is not None and (ia.falhou_ao_vivo(tentativa.modelo, erro) or tipo == "cota"):
            return self._trocar_de_modelo(tentativa)
        if tipo == "opcao" and tentativa is not None and self._simplificar(tentativa):
            return 0.0
        return self._subir_a_escada(erro, tipo, conectou)

    def _trocar_de_modelo(self, tentativa: _Tentativa) -> float:
        self._sem_vaga.add(_curto(tentativa.modelo))
        novo = ia.modelo_ao_vivo()
        if _curto(novo) in self._sem_vaga:         # todos descansando: insistir já só repetiria a recusa
            self._sem_vaga.clear()
            self._dizer("SYS: Nenhum modelo de voz tem vaga agora. Tento de novo em instantes.")
            return _ESPERA_SEM_VAGA
        self._dizer(f"SYS: O modelo de voz anterior chegou ao limite. Agora uso {_curto(novo)}.")
        return 0.0

    def _simplificar(self, tentativa: _Tentativa) -> bool:
        """Tira uma coisa por vez, da mais dispensável para a menos. Falso quando não há mais o que tirar."""
        if conversa.tem_ajuste_fino(tentativa.config):
            self._opcoes = replace(self._opcoes, ajuste_fino=False)
            print("[Voz] o modelo recusou a configuração; tentando sem o ajuste fino")
        elif tentativa.config.proactivity:
            self._opcoes = replace(self._opcoes, proativo=False)
            print("[Voz] o modelo recusou a configuração; tentando sem o áudio proativo")
        elif self._recusado != tentativa.escolha and tentativa.escolha[0] != MODELO_RESERVA:
            self._recusado = tentativa.escolha
            self._dizer(f"SYS: O modelo de voz escolhido não aceitou a conversa. Usando {_curto(MODELO_RESERVA)}.")
        else:
            return False
        return True

    def _subir_a_escada(self, erro: BaseException, tipo: str, conectou: bool) -> float:
        espera = _ESCADA[min(self._quedas, len(_ESCADA) - 1)]
        self._quedas += 1
        aparelho = next((e for e in conversa.erros_de(erro) if isinstance(e, SemAparelho)), None)
        if aparelho is not None:
            motivo = str(aparelho)
        elif conectou:
            motivo = "A conexão com a conversa caiu."
        elif tipo == "rede":
            motivo = "Não consegui conectar. Confira a internet."
        else:
            motivo = "Não consegui abrir a conversa."
        self._dizer(f"NET: {motivo} Tento de novo em {espera:.0f} segundos.")
        return espera

    async def _esperar_chave(self) -> None:
        ui = self._motor.ui
        self._dizer("ERR: A chave do Gemini ou da Vertex está faltando ou não foi aceita. Confira em Ajustes.")
        ui.prompt_reconfig()
        while True:
            await asyncio.sleep(_OLHAR_A_CHAVE)
            if getattr(getattr(ui, "_win", None), "_ready", False):
                break
        self._recomecar_escolhas()
        self._quedas = 0

    def _registrar(self, tipo: str, erro: BaseException) -> None:
        for dentro in conversa.erros_de(erro):
            print(f"[Voz] conexão ({tipo}): {type(dentro).__name__}: {self._motor.sem_segredo(dentro)}")

    def _dizer(self, linha: str) -> None:
        self._motor.ui.write_log(linha)


def _tem_abertura() -> bool:
    sexta = parte("sexta")
    return preferencias.briefing_ligado() and not (sexta and sexta.ativa())


def _curto(modelo: str) -> str:
    return modelo.rsplit("/", 1)[-1]
