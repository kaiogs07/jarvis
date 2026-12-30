"""O Jarvis que escuta e fala: junta a conversa, o som, as ferramentas e a tela.

Este módulo guarda o estado (acordado, falando, interrompido) e atende quem chama de fora: a janela,
o detector da palavra, os lembretes e os outros módulos, cada um na sua thread. A conexão com o modelo
é de `ligacao.py`; o microfone e a caixa, de `som.py`; o que se diz e se ouve, de `conversa.py`.
`Sessao`, em `sessao.py`, é quem o aplicativo usa.
"""

from __future__ import annotations

import asyncio
import math
import threading
import time
from collections.abc import Callable, Coroutine
from concurrent.futures import Future, ThreadPoolExecutor

from jarvis import ajustes, configuracao, janela_ativa, parte
from jarvis.nucleo import confirmacao, dispositivos, palavra, preferencias
from jarvis.nucleo.ferramental import Registro, carregar_extensoes, preparar_pasta
from jarvis.nucleo.tecla import SegurarParaFalar
from jarvis.voz import relogio
from jarvis.voz.conversa import Conversa
from jarvis.voz.despacho import Despacho
from jarvis.voz.embutidas import EMBUTIDAS
from jarvis.voz.ligacao import Ligacao
from jarvis.voz.olhar import Olhar
from jarvis.voz.palma import DetectorPalma
from jarvis.voz.rondas import Rondas
from jarvis.voz.som import TAXA_MICROFONE, TAXA_VOZ, Som

PRAZO_DA_ESPERA = 120.0          # segundos sem o usuário falar até voltar a dormir

_REPETICAO_DA_PALAVRA = 2.5
_PRAZO_SEM_RESPOSTA = 8.0        # quanto valem o descarte e a licença para falar se o modelo não responder
_DESPEDIDA = 6.0
_FALAS_PARA_COMPACTAR = 3
_TETO_DO_REGISTRO = 1_000_000
_AVISOS_DO_APLICATIVO = ("[FILE_UPLOADED]", "[QUIZ_DONE]")
_SEMPRE = math.inf


class MotorDeVoz:
    def __init__(self, ui) -> None:
        self.ui = ui
        self.laco: asyncio.AbstractEventLoop | None = None
        self.conexao = None                         # None = sem conversa aberta agora
        self.servidor = None                        # o do celular; None se não pôde subir
        self.nome = preferencias.nome_assistente()
        self.encerrando = False

        self._trava = threading.RLock()             # curta, e nunca segurada ao chamar a tela
        self._janela_aberta = True
        self._recolhida = False                     # virou ilha porque ele dormiu; ninguém a fechou
        self._falando = False
        self._ultima_fala = relogio.agora()
        self._dormiu_em = -_SEMPRE
        self._ouviu_em = -_SEMPRE
        self._descarte_ate = 0.0
        self._descarte_pedido = False
        self._licenca_ate = 0.0
        self._licenca_no_proximo = False
        self._digitado = ""
        self._falas = 0
        self._usa_tecla = False
        self._estado_na_tela = ""
        self._mostrando = False

        self._tarefas: set[asyncio.Task] = set()    # o asyncio só guarda referência fraca
        self._escritor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voz-memoria")
        self.som = Som(self)
        self.conversa = Conversa(self)
        self.olhar = Olhar(self)
        self.despacho = Despacho(self)
        self.rondas = Rondas(self)
        self.ligacao = Ligacao(self)

        janela_ativa.iniciar()                      # anota a janela em que o usuário trabalha
        from jarvis import lembretes
        lembretes.definir_saidas(falar=lambda instrucao: self.dizer(instrucao, mesmo_dormindo=True))
        self.registro = self._montar_registro()
        self._wake_enabled = self._ler_palavra()
        self._awake = not self._wake_enabled
        self.detector = palavra.Detector(self._ouviu_palavra, log=self._anotar_palavra,
                                         avisar=lambda aviso: self.ui.write_log(f"SYS: {aviso}"))
        self.palmas = DetectorPalma(self._ouviu_palmas)
        self.tecla = SegurarParaFalar(self._tecla_mudou)
        self._ligar_na_tela()
        self._religar_tecla()
        threading.Thread(target=self._preparar_palavra, daemon=True, name="palavra-preparar").start()

    def _montar_registro(self) -> Registro:
        registro = Registro(avisar=lambda aviso: self.ui.write_log(f"ERR: {aviso}"))
        for ferramenta in EMBUTIDAS:
            registro.adicionar(ferramenta)
        from jarvis.ferramentas import catalogo
        catalogo.registrar(registro)
        preparar_pasta(configuracao.EXTENSOES, configuracao.NOSSO / "extensoes" / "_modelo.py")
        carregar_extensoes(configuracao.EXTENSOES, registro, avisar=lambda aviso: self.ui.write_log(f"SYS: {aviso}"))
        return registro

    def _ler_palavra(self) -> bool:
        """`wake` de ajustes.json é quem manda; o valor em preferencias só o acompanha."""
        try:
            ligada = bool(ajustes.carregar().get("wake", True))
        except Exception as erro:
            print(f"[Palavra] ajustes ilegíveis: {erro}")
            return preferencias.palavra_ligada()
        try:
            if preferencias.palavra_ligada() != ligada:
                preferencias.definir_palavra(ligada)
        except Exception as erro:
            print(f"[Palavra] não acertei o espelho da escolha: {erro}")
        return ligada

    def _ligar_na_tela(self) -> None:
        ui = self.ui
        ui.on_text_command = self._texto_digitado
        ui.on_interrupt = self.interrupt
        ui.on_mute = self._mudou_o_mudo
        ui.on_mic_aberto = self._abriu_o_microfone
        ui.on_voice_change = self._trocou_de_voz
        ui.on_audio_device_change = self._trocou_de_aparelho
        ui.on_remote_clicked = self._abrir_acesso_remoto
        ui.on_push_to_talk = self._usar_tecla
        ui.ptt_hold = self._segurar
        ui.on_wake_toggle = self._ligar_palavra
        ui.on_wake_manual = self._alternar_espera
        ui.wake_get_state = self.estado_da_palavra
        ui.get_plugins = self.registro.para_tela
        ui.get_plugin_settings = self.registro.ajustes_para_tela
        ui.request_say = self.dizer
        janela = getattr(ui, "_win", None)
        if janela is not None:
            janela._ao_wake = self._aplicar_palavra
            janela._ao_palma = self._aplicar_palmas

    def _religar_tecla(self) -> None:
        try:
            if preferencias.segurar_para_falar():
                self.ui.usar_tecla_na_janela(self._usar_tecla(True) == "window")
        except Exception as erro:
            print(f"[Tecla] segurar para falar não ligou: {erro}")

    # ── a vida inteira ───────────────────────────────────────────────────────────

    async def run(self) -> None:
        """Não volta. Cancelada, fecha a conexão e o som antes de sair."""
        self.laco = asyncio.get_running_loop()
        await self._ligar_servicos()
        try:
            await self.ligacao.manter()
        finally:
            self.conexao = None
            restantes = list(self._tarefas)
            for tarefa in restantes:
                tarefa.cancel()
            if restantes:
                await asyncio.wait(restantes, timeout=2)

    async def _ligar_servicos(self) -> None:
        confirmacao.ligar(self.ui.show_confirm, self.ui.hide_confirm, self.ui.write_log)
        dispositivos.configurar(TAXA_MICROFONE, TAXA_VOZ)
        dispositivos.aquecer()
        try:
            pedidos = parte("rede.pedidos")
            if pedidos:
                pedidos.definir_executor(self.rondas.pedido_da_rede)
        except Exception as erro:
            print(f"[Rede] pedidos entre computadores indisponíveis: {erro}")
        try:
            from jarvis.memoria import compat
            await asyncio.to_thread(compat.set_trim_notifier, self.ui.write_log)
        except Exception as erro:
            print(f"[Memória] sem avisos de compactação: {erro}")
        try:
            remoto = parte("remoto.servidor")
            if remoto:
                self.servidor = remoto.DashboardServer()
                self.servidor.set_connect_callback(self._celular_conectou)
                self.servidor.set_wake_callback(self._acordar_pelo_celular)
                self.em_fundo(self.servidor.serve())
                self.em_fundo(self.rondas.comandos_do_celular())
        except Exception as erro:
            print(f"[Celular] o acesso pelo celular não subiu: {erro}")
            self.servidor = None
        self.em_fundo(self.rondas.maquina())
        self.em_fundo(self.rondas.temas())

    async def abertura_do_dia(self) -> None:
        """O bom dia, uma vez por abertura do programa. Quem sabe dar é a Sessao."""

    def em_fundo(self, trabalho: Coroutine) -> asyncio.Task:
        """No laço: roda sem ninguém esperar, e um erro vira uma linha no console."""
        tarefa = self.laco.create_task(trabalho)
        self._tarefas.add(tarefa)
        tarefa.add_done_callback(self._tarefa_acabou)
        return tarefa

    def _tarefa_acabou(self, tarefa: asyncio.Task) -> None:
        self._tarefas.discard(tarefa)
        if not tarefa.cancelled() and tarefa.exception() is not None:
            print(f"[Voz] uma tarefa de fundo parou: {self.sem_segredo(tarefa.exception())}")

    def _no_laco(self, funcao: Callable, *argumentos) -> bool:
        """De qualquer thread. Falso se a voz ainda não subiu ou já parou."""
        if self.laco is None:
            return False
        try:
            self.laco.call_soon_threadsafe(funcao, *argumentos)
            return True
        except RuntimeError:                        # o laço já fechou
            return False

    def em_ordem(self, funcao: Callable, *argumentos) -> Future:
        """O que grava em disco: fora do laço, um de cada vez, na ordem em que foi pedido."""
        def rodar():
            try:
                return funcao(*argumentos)
            except Exception as erro:
                print(f"[Voz] {funcao.__name__.strip('_')} falhou: {type(erro).__name__}")
                raise
        return self._escritor.submit(rodar)

    @staticmethod
    def sem_segredo(erro: object) -> str:
        """O erro do SDK pode trazer a chave no texto."""
        from jarvis.memoria.servico import limpar
        return " ".join(limpar(erro).split())[:300] or type(erro).__name__

    # ── a conexão abriu ou caiu (no laço) ────────────────────────────────────────

    def conectou(self, conexao, recuperada: bool, sala_nova: bool) -> None:
        self.som.recomecar()
        self.conversa.recomecar()
        self.despacho.recomecar()
        self.olhar.recomecar()
        if sala_nova:
            self.som.eco.zerar(sala=True)
        with self._trava:
            self._descarte_ate = self._licenca_ate = 0.0
            self._licenca_no_proximo = False
            if not self._janela_aberta:
                self._awake = False
            self.conexao = conexao
        from jarvis.tokens import nova_sessao_voz
        self.em_ordem(nova_sessao_voz)
        if recuperada:
            self.ui.write_log("SYS: Conversa recuperada. Seguimos de onde paramos.")
        self.ui.write_log(f"SYS: {self.nome} no ar. " + ("Estou ouvindo." if self._awake else
                                                         f"Em espera. {self._como_chamar()}"))
        self._contar_ao_celular()
        self.mostrar_estado()

    def desconectou(self) -> None:
        self.conexao = None
        self.esvaziar_saida()
        self.definir_fala(False)
        self.rondas.conexao_caiu()
        self._compactar_memoria()

    def _compactar_memoria(self) -> None:
        """A memória só compacta se passou do limite dela; aqui é só a hora de perguntar."""
        if self._falas >= _FALAS_PARA_COMPACTAR:
            from jarvis.memoria.servico import instancia
            self.em_ordem(lambda: instancia().compactar())

    def reconectar(self, manter_conversa: bool = True, motivo: str = "") -> None:
        """Vale também sem conexão: o pedido espera e a próxima o cumpre."""
        if motivo:
            self.ui.write_log(f"SYS: Reconectando: {motivo}.")
        self.ligacao.pedir(manter_conversa)

    async def esperar_conexao(self, prazo: float) -> bool:
        fim = relogio.agora() + prazo
        while self.conexao is None and relogio.agora() < fim:
            await asyncio.sleep(0.1)
        return self.conexao is not None

    # ── falar com o modelo ───────────────────────────────────────────────────────

    async def mandar(self, partes: list[dict], responder: bool = True) -> bool:
        """O único lugar por onde texto e imagem entram na conversa."""
        conexao = self.conexao
        if conexao is None:
            return False
        if responder:
            self.conversa.nova_troca()
        try:
            await conexao.send_client_content(turns={"role": "user", "parts": partes}, turn_complete=responder)
            return True
        except Exception as erro:
            print(f"[Voz] a mensagem não saiu: {self.sem_segredo(erro)}")
            return False

    async def entregar_texto(self, texto: str, responder: bool = True) -> bool:
        return await self.mandar([{"text": texto}], responder)

    def enviar_texto(self, texto: str, responder: bool = True) -> bool:
        """Sem `responder`, o texto entra no contexto e ele não comenta. Falso = não havia conexão."""
        if self.conexao is None:
            return False
        return self._no_laco(lambda: self.em_fundo(self.entregar_texto(texto, responder)))

    def dizer(self, instrucao: str, mesmo_dormindo: bool = False) -> bool:
        """Pede ao modelo uma fala. `mesmo_dormindo` deixa a resposta tocar em espera, e devolve se ela será ouvida."""
        if self.conexao is None:
            return False
        if mesmo_dormindo and (self.mudo or not (self._janela_aberta or self._recolhida)):
            return False
        with self._trava:
            if self._descarte_pedido:
                self._descarte_ate, self._descarte_pedido = 0.0, False
            if mesmo_dormindo:
                # Com uma resposta ainda aberta, a licença é da próxima: aquela não foi pedida agora.
                self._licenca_ate = relogio.agora() + _PRAZO_SEM_RESPOSTA
                self._licenca_no_proximo = self.conversa.turno_aberto
        return self.enviar_texto(instrucao)

    def lembrar(self, papel: str, texto: str, canal: str) -> None:
        if canal != "voz-ferramenta":               # é a mesma fala, adiantada
            self._falas += 1
        self.em_ordem(_registrar_na_memoria, papel, texto, canal)

    def fala_atual(self) -> str:
        return self.conversa.fala_do_usuario() or self._digitado

    # ── o que o modelo responde (no laço) ────────────────────────────────────────

    def resposta_comecou(self) -> None:
        with self._trava:
            if self.descartando:
                self._descarte_ate = _SEMPRE        # chegou a que era para calar: vai até o fim do turno
                self.conversa.descartado = True
            if self._com_licenca:
                self._licenca_ate = _SEMPRE
        self.som.comecar_resposta()

    def voz_chegou(self, pcm: bytes) -> None:
        with self._trava:
            licenca = self._com_licenca
            if self.descartando or not self.pode_tocar(licenca):
                return
        self.som.receber(pcm, licenca)
        if self.servidor is not None:
            self.servidor.enviar_audio(pcm)

    def turno_fechou(self) -> None:
        with self._trava:
            self._descarte_ate, self._descarte_pedido = 0.0, False
            if self._licenca_no_proximo:
                self._licenca_no_proximo = False
                self._licenca_ate = relogio.agora() + _PRAZO_SEM_RESPOSTA
            elif self._licenca_ate == _SEMPRE:
                self._licenca_ate = 0.0
        self._digitado = ""
        self.som.turno_fechado = True

    def interrompido_pelo_servidor(self) -> None:
        with self._trava:
            self._descarte_ate, self._descarte_pedido = 0.0, False
        self.esvaziar_saida()

    # ── fatos ────────────────────────────────────────────────────────────────────

    @property
    def falando(self) -> bool:
        return self._falando

    @property
    def acordado(self) -> bool:
        return self._awake

    @property
    def mudo(self) -> bool:
        return bool(self.ui.muted)

    @property
    def janela_aberta(self) -> bool:
        return self._janela_aberta

    @property
    def recolhida(self) -> bool:
        return self._recolhida

    @property
    def atendendo(self) -> bool:
        """Acordado e com a janela aberta: só assim câmera e tela mandam quadros."""
        return self._awake and self._janela_aberta

    @property
    def tecla_solta(self) -> bool:
        return self._usa_tecla and not self.tecla.segurada

    @property
    def descartando(self) -> bool:
        return relogio.agora() < self._descarte_ate

    @property
    def _com_licenca(self) -> bool:
        return not self._licenca_no_proximo and relogio.agora() < self._licenca_ate

    def pode_tocar(self, com_licenca: bool = False) -> bool:
        return com_licenca or (self.atendendo and not self.mudo)

    def pode_ouvir(self, origem: str = "computador") -> bool:
        """Se o som de "computador" ou "celular" pode ir para a nuvem. A Sessao olha a privacidade."""
        return True

    def pode_interromper(self, calado_ha: float) -> bool:
        """Se o programa pode puxar um aviso agora sem atropelar ninguém."""
        return (self.conexao is not None and self.atendendo and not self._falando and not self.despacho.ocupado
                and relogio.agora() - self._ultima_fala >= calado_ha)

    def usuario_falou(self) -> None:
        self._ultima_fala = relogio.agora()

    def estado_da_palavra(self) -> dict:
        return {"enabled": self._wake_enabled, "awake": self._awake,
                "ready": self.detector.pronto or palavra.pronto()}

    # ── o estado na tela ─────────────────────────────────────────────────────────

    def _estado(self) -> str:
        if not self.atendendo:
            return "SLEEPING"
        if self.ligacao.conectando or self.despacho.ocupado:
            return "THINKING"
        if self.conexao is None:
            return "OFFLINE"
        return "SPEAKING" if self._falando else "LISTENING"

    def mostrar_estado(self, de_novo: bool = False) -> None:
        """O único lugar que pinta o estado, e só quando ele muda. Uma thread por vez fala com a tela."""
        with self._trava:
            if de_novo:
                self._estado_na_tela = ""
            if self._mostrando:
                return                              # quem está mostrando confere de novo antes de sair
            self._mostrando = True
        while True:
            with self._trava:
                estado = self._estado()
                if estado == self._estado_na_tela:
                    self._mostrando = False
                    return
                self._estado_na_tela = estado
            try:
                self.ui.set_state(estado)
            except Exception as erro:
                print(f"[Voz] a tela não aceitou o estado {estado}: {erro}")

    def definir_fala(self, falando: bool) -> None:
        with self._trava:
            if falando == self._falando:
                return
            self._falando = falando
            self.som.marcar_fala(falando)
        self.ui.trilha("falar" if falando else "calar")
        self.mostrar_estado()

    # ── acordar, dormir, interromper ─────────────────────────────────────────────

    def acordar(self, motivo: str = "") -> None:
        self.esvaziar_saida()
        with self._trava:
            self._descarte_ate, self._descarte_pedido = 0.0, False
            ja_estava, self._awake = self._awake, True
            if not ja_estava:
                self._ultima_fala = relogio.agora()
        self.mostrar_estado()
        if not ja_estava:
            self.ui.write_log(f"SYS: Acordei{': ' + motivo if motivo else ''}.")
            self._contar_ao_celular()

    def dormir(self, motivo: str = "") -> None:
        with self._trava:
            estava_acordado, self._awake = self._awake, False
            if estava_acordado:
                self._dormiu_em = relogio.agora()
        self.interrupt(silencio=True)
        if estava_acordado:
            self.ui.write_log(f"SYS: Em espera{': ' + motivo if motivo else ''}. {self._como_chamar()}")
            self._contar_ao_celular()

    def dormir_se_calado(self) -> None:
        # Sem o detector no ar não haveria voz que o acordasse.
        if (self._wake_enabled and self._awake and self.detector.pronto and not self._falando
                and not self.despacho.ocupado and relogio.agora() - self._ultima_fala >= PRAZO_DA_ESPERA):
            self.dormir(f"{PRAZO_DA_ESPERA / 60:g} minutos sem conversa")

    def _como_chamar(self) -> str:
        return "Diga Jarvis para eu ouvir." if self._janela_aberta else "Abra a janela ou bata duas palmas."

    def interrupt(self, silencio: bool = False) -> None:
        """Cala agora e joga fora o resto desta resposta. A próxima toca normalmente."""
        self.esvaziar_saida()
        self.som.visemas.zerar()
        with self._trava:
            self._licenca_ate = 0.0
            if self.conversa.turno_aberto:          # com o turno fechado não vem mais nada para descartar
                self._descarte_ate, self._descarte_pedido = _SEMPRE, False
                self.conversa.descartado = True
        self.definir_fala(False)
        self.mostrar_estado()                       # quem dorme ou fecha a janela muda o estado mesmo sem fala
        if not silencio:
            self.ui.write_log("SYS: Interrompido.")

    def calar_resposta(self) -> None:
        """Descarta a resposta em curso ou, se ela ainda não começou, a que está para chegar."""
        self.esvaziar_saida()
        with self._trava:
            self._descarte_pedido = True
            if self.conversa.turno_aberto:
                self._descarte_ate = _SEMPRE
                self.conversa.descartado = True
            else:
                self._descarte_ate = relogio.agora() + _PRAZO_SEM_RESPOSTA
        self.definir_fala(False)

    def esvaziar_saida(self) -> int:
        return self.som.esvaziar()

    # ── a palavra e as palmas ────────────────────────────────────────────────────

    def ligar_detector(self) -> bool:
        """Carrega o modelo da palavra e começa a ouvir. Demora: nunca na thread da tela nem no laço."""
        return self.detector.iniciar()

    def _preparar_palavra(self) -> None:
        """Vale também com a espera desligada: dizer "Jarvis" abre um microfone mudo."""
        if palavra.pronto():
            self.ligar_detector()

    def _ouviu_palavra(self) -> None:
        """Na thread do detector. Quem mexe na janela é a thread dela: daqui, o Qt criaria outra."""
        agora = relogio.agora()
        if agora - self._ouviu_em < _REPETICAO_DA_PALAVRA:
            return
        self._ouviu_em = agora
        janela = getattr(self.ui, "_win", None)
        if janela is None:
            self._aplicar_palavra()
        else:
            janela._wake_hit_sig.emit()

    def _aplicar_palavra(self) -> None:
        """Acorda e abre o microfone, mesmo que ele esteja mudo ou a janela fechada."""
        if not self._janela_aberta:
            self.ui.abrir_janela()
        mutado = self.mudo
        if mutado:
            self.ui.abrir_microfone()
        if not self.acordado:
            self.acordar("você chamou")
        elif mutado:
            self.ui.write_log("SYS: Jarvis — microfone aberto.")

    def _ouviu_palmas(self) -> None:
        janela = getattr(self.ui, "_win", None)
        if janela is None:
            self._aplicar_palmas()
        else:
            janela._palma_hit_sig.emit()

    def _aplicar_palmas(self) -> None:
        if self._janela_aberta:
            return
        self.ui.write_log("SYS: Palma — abrindo.")
        self.ui.abrir_janela()
        if not self.acordado:
            self.acordar("duas palmas")

    def _ligar_palavra(self, ligar: bool) -> str:
        if not ligar:
            self._gravar_palavra(False)
            self.acordar("a espera pela palavra foi desligada")
            return "disabled"
        if not palavra.pronto():
            return "need_download"
        self._gravar_palavra(True)
        threading.Thread(target=self._dormir_quando_der, daemon=True, name="palavra-ligar").start()
        return "enabled"

    def _dormir_quando_der(self) -> None:
        if self.ligar_detector():
            if self._wake_enabled:                  # pode ter sido desligada enquanto carregava
                self.dormir("a palavra Jarvis está valendo")
            return
        self._gravar_palavra(False)
        self.ui.write_log("SYS: A palavra Jarvis não carregou. Continuo ouvindo direto.")

    def _gravar_palavra(self, ligada: bool) -> None:
        self._wake_enabled = ligada
        for gravar in (lambda: ajustes.salvar({"wake": ligada}), lambda: preferencias.definir_palavra(ligada)):
            try:
                gravar()
            except Exception as erro:
                print(f"[Palavra] a escolha não foi gravada: {erro}")

    def _anotar_palavra(self, linha: str) -> None:
        print(f"[Palavra] {linha}")
        # Para calibrar a palavra: só com "diagnostico": {"palavra": true} nos ajustes.
        if not linha.startswith("score") or not ajustes.diagnostico("palavra"):
            return
        arquivo = configuracao.DADOS / "wake.log"
        try:
            if arquivo.exists() and arquivo.stat().st_size > _TETO_DO_REGISTRO:
                arquivo.replace(arquivo.with_suffix(".log.1"))
            with arquivo.open("a", encoding="utf-8") as registro:
                registro.write(f"{time.strftime('%H:%M:%S')} {linha}\n")
        except OSError as erro:
            print(f"[Palavra] sem registro: {erro}")

    def _alternar_espera(self) -> None:
        if not self._wake_enabled:
            return
        if self.acordado:
            self.dormir("pedido na tela")
        else:
            self.acordar("pedido na tela")

    # ── segurar para falar ───────────────────────────────────────────────────────

    def _usar_tecla(self, ligar: bool) -> str:
        if not ligar:
            self._usa_tecla = False
            self.tecla.parar()
            return "off"
        alcance = self.tecla.iniciar()
        self._usa_tecla = True
        so_aqui = " Ela só vale com a janela do Jarvis na frente." if alcance == "window" else ""
        self.ui.write_log(f"SYS: Segure {self.tecla.rotulo} para falar.{so_aqui}")
        return alcance

    def _segurar(self, segurando: bool) -> None:
        """Da tecla da janela e da pinça na câmera. Com a função desligada é só um toque, que acorda."""
        if self._usa_tecla:
            self.tecla.segurar(bool(segurando))
        elif segurando:
            self.acordar("toque")

    def _tecla_mudou(self, segurando: bool) -> None:
        if segurando:
            self.acordar("tecla de falar")

    # ── o resto da tela ──────────────────────────────────────────────────────────

    def _texto_digitado(self, texto: str) -> None:
        """Quem chama já escreveu a linha "You:"."""
        texto = str(texto or "").strip()
        if not texto:
            return
        if not self.acordado:
            self.acordar("você escreveu")
        if self.conexao is None:
            self.ui.write_log("NET: Estou sem conexão. Mande de novo daqui a pouco.")
            return
        self.usuario_falou()
        if not texto.startswith(_AVISOS_DO_APLICATIVO):
            self._digitado = texto
            self.lembrar("user", texto, "texto")
        self.enviar_texto(texto)

    def _mudou_o_mudo(self, mudo: bool) -> None:
        if mudo:
            self.interrupt(silencio=True)
        else:
            self.esvaziar_saida()
        self.mostrar_estado(de_novo=True)           # a tela já pintou o dela ao clicar

    def _abriu_o_microfone(self) -> None:
        """A pessoa abriu o microfone no botão ou no F4: quer falar. Quem abre sozinho (o fim de um vídeo) não acorda."""
        if self._janela_aberta and not self.acordado:
            self.acordar("microfone aberto")

    def _trocou_de_voz(self) -> None:
        # Numa conversa retomada, a voz nova não é garantida.
        self.reconectar(manter_conversa=False, motivo="a voz mudou, e a conversa recomeça")

    def _trocou_de_aparelho(self) -> None:
        self.ui.write_log("SYS: Reconectando: o microfone ou o alto-falante mudou.")
        self.ligacao.pedir(sala_nova=True)

    # ── celular ──────────────────────────────────────────────────────────────────

    def ao_celular(self, mensagem: dict) -> None:
        if self.servidor is not None:
            self._no_laco(lambda: self.em_fundo(self.servidor.broadcast(mensagem)))

    def _contar_ao_celular(self) -> None:
        self.ao_celular({"type": "status", "state": "active" if self._awake else "sleeping"})

    def _celular_conectou(self) -> None:
        self.ui.write_log("SYS: Celular conectado.")
        self.ui.notify_phone_connected()

    def _acordar_pelo_celular(self) -> None:
        """O servidor também chama a cada comando: acordado, não há o que fazer."""
        if not self.acordado:
            self.acordar("pedido pelo celular")

    def _abrir_acesso_remoto(self) -> tuple | None:
        if self.servidor is None or self.servidor.app is None:
            self.ui.write_log('SYS: O acesso pelo celular não está no ar. Instale: pip install fastapi "uvicorn[standard]"')
            return None
        chave = self.servidor.new_key()
        for extra in self.servidor.get_urls_extras():
            self.ui.write_log(f"SYS: De fora de casa (Tailscale): {extra}")
        return self.servidor.get_url(), chave, self.servidor.link_pareamento(chave), self.servidor.get_manual_url()

    # ── encerrar ─────────────────────────────────────────────────────────────────

    def comecar_a_encerrar(self) -> None:
        """No laço, por ordem do usuário: a despedida sai inteira antes de o programa fechar."""
        self.encerrando = True
        self._compactar_memoria()
        self.em_fundo(self._encerrar())

    async def _encerrar(self) -> None:
        from jarvis import aplicativo
        fim, falou = relogio.agora() + _DESPEDIDA, False
        while relogio.agora() < fim and not (falou and not self._falando and not self.conversa.turno_aberto):
            await asyncio.sleep(0.1)
            falou = falou or self._falando
        # É ela que fecha painéis, acervo, vídeos, lembretes, finanças e memória em ordem.
        aplicativo.na_interface(aplicativo.sair)


def _registrar_na_memoria(papel: str, texto: str, canal: str) -> None:
    from jarvis.memoria.servico import instancia
    instancia().registrar(papel, texto, canal)
