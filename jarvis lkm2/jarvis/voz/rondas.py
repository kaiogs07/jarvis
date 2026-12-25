"""O que acontece sem o usuário falar: voltar à espera, mandar quadros da câmera e da tela, avisar da
máquina e dos temas acompanhados, e atender o celular e o outro computador.

Uma ronda que falha registra e tenta de novo na volta seguinte; nenhuma derruba a conversa.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from datetime import datetime

from google.genai import types

from jarvis import parte
from jarvis.voz import relogio

_CONFERIR_ESPERA = 5.0
_RITMO_DA_MAQUINA = 60.0
_CALADO_PARA_A_MAQUINA = 10.0
_PRIMEIRA_VEZ_DOS_TEMAS = 5 * 60.0
_RITMO_DOS_TEMAS = 30 * 60.0
_CALADO_PARA_OS_TEMAS = 30.0
_ENTRE_TEMAS = 6.0
_ESPERA_CONEXAO = 8.0
_VEZ_NA_REDE = 10.0
_RESPOSTA_NA_REDE = 75.0
_LIMITE_DA_REDE = 100.0
_DEPOIS_DE_FALHAR = 1.0
_SEM_RESULTADO = "Recebi o pedido, mas a conexão caiu no meio. Confira se ele foi feito."


class Rondas:
    def __init__(self, motor) -> None:
        self._motor = motor
        self._pedido_da_rede = None                # a EsperaRede em aberto
        self._vez_da_rede = asyncio.Lock()

    # ── por conexão ──────────────────────────────────────────────────────────────

    async def espera(self) -> None:
        """Calado por muito tempo, o Jarvis volta a esperar pela palavra."""
        while True:
            await asyncio.sleep(_CONFERIR_ESPERA)
            self._motor.dormir_se_calado()

    async def camera(self) -> None:
        await self._olhar_sempre("câmera", self._um_quadro_da_camera)

    async def tela(self) -> None:
        if parte("tela_ao_vivo"):
            await self._olhar_sempre("tela", self._um_quadro_da_tela)

    async def _olhar_sempre(self, de_onde: str, um_quadro: Callable[[], Awaitable[None]]) -> None:
        while True:
            try:
                await um_quadro()
            except Exception as erro:
                print(f"[Olhar] o quadro da {de_onde} não foi: {self._motor.sem_segredo(erro)}")
                await asyncio.sleep(_DEPOIS_DE_FALHAR)

    async def _um_quadro_da_camera(self) -> None:
        """Com a câmera aberta, a voz recebe um quadro a cada poucos instantes, além da foto da pergunta.

        É o que deixa perguntar "e isso?" ou "o que eu estou apontando?" sem tirar
        outra foto: o modelo responde do quadro mais recente. A câmera fecha sozinha
        depois de alguns minutos, porque cada quadro custa tokens.
        """
        from jarvis import camera
        intervalo, minutos = await asyncio.to_thread(camera.ritmo)
        await asyncio.sleep(intervalo)
        if not camera.ao_vivo.ativa() or not camera.ao_vivo.para_voz:
            return              # aberta só para o holograma: a mão não custa tokens
        if relogio.agora() - camera.ao_vivo.aberta_em > minutos * 60:
            print(f"[Olhar] câmera fechada depois de {minutos:g} min aberta")
            self._motor.ui.stop_camera_stream()
        elif self._motor.atendendo:
            await self._mandar_quadro(await asyncio.to_thread(camera.ao_vivo.recente))

    async def _um_quadro_da_tela(self) -> None:
        """Com "acompanha minha tela" ligado, a voz recebe a janela de trabalho quando ela muda.

        Mesmo caminho dos quadros da câmera: vídeo em tempo real, que o modelo usa
        como o que está vendo agora. Desliga sozinho depois de alguns minutos.
        """
        tela_ao_vivo = parte("tela_ao_vivo")
        intervalo, minutos = await asyncio.to_thread(tela_ao_vivo.ritmo)
        await asyncio.sleep(intervalo)
        if not tela_ao_vivo.ao_vivo.ativa():
            return
        if relogio.agora() - tela_ao_vivo.ao_vivo.aberta_em > minutos * 60:
            print(f"[Olhar] parei de acompanhar a tela depois de {minutos:g} min")
            self._motor.olhar.parar_de_acompanhar()
        elif self._motor.atendendo and not self._motor.olhar.imagem_pendente:
            quadro = await asyncio.to_thread(tela_ao_vivo.ao_vivo.quadro)
            await self._mandar_quadro(quadro[0] if quadro else None)

    async def _mandar_quadro(self, jpeg: bytes | None) -> None:
        conexao = self._motor.conexao
        if jpeg and conexao is not None and self._motor.atendendo:
            await conexao.send_realtime_input(video=types.Blob(data=jpeg, mime_type="image/jpeg"))

    async def som_do_celular(self) -> None:
        motor, som = self._motor, self._motor.som
        if motor.servidor is None:
            return
        while True:
            pedaco = await motor.servidor.audio_celular.get()
            voltou = not som.celular_na_vez()
            som.celular_falou()
            if motor.mudo or not motor.pode_ouvir("celular"):
                continue
            if voltou and not motor.acordado:
                motor.acordar("o celular começou a falar")
            if motor.acordado and not motor.falando and not som.em_cauda():
                som.enfileirar(pedaco["data"])

    # ── por processo ─────────────────────────────────────────────────────────────

    async def maquina(self) -> None:
        from jarvis.ferramentas.vigia_sistema import Vigia
        vigia = await asyncio.to_thread(Vigia)      # um só: é ele que lembra do que já avisou
        while True:
            await asyncio.sleep(_RITMO_DA_MAQUINA)
            try:
                aviso = await asyncio.to_thread(vigia.conferir, registrar=False)
                if aviso and self._motor.pode_interromper(_CALADO_PARA_A_MAQUINA) \
                        and await self._motor.entregar_texto(aviso):
                    # Só agora o aviso conta como dado; o que não saiu volta na próxima leitura.
                    await asyncio.to_thread(vigia.confirmar)
            except Exception as erro:
                print(f"[Aviso] a leitura da máquina falhou: {erro}")

    async def temas(self) -> None:
        espera = _PRIMEIRA_VEZ_DOS_TEMAS
        while True:
            await asyncio.sleep(espera)
            espera = _RITMO_DOS_TEMAS
            try:
                await self._avisar_temas()
            except Exception as erro:
                print(f"[Aviso] a conferência dos temas falhou: {erro}")

    async def _avisar_temas(self) -> None:
        from jarvis.ajustes import idioma
        from jarvis.ferramentas import monitores
        if not self._motor.pode_interromper(_CALADO_PARA_OS_TEMAS):
            return
        for vez, aviso in enumerate(await asyncio.to_thread(monitores.conferir, registrar=False)):
            if vez:
                await asyncio.sleep(_ENTRE_TEMAS)
            pedido = f"{aviso}\nConte essa novidade ao usuário em uma frase. Idioma: {idioma()}."
            if not self._motor.pode_interromper(_CALADO_PARA_OS_TEMAS) or not await self._motor.entregar_texto(pedido):
                return                              # o que ficou volta na próxima conferência
            await asyncio.to_thread(monitores.confirmar, aviso)

    async def comandos_do_celular(self) -> None:
        motor = self._motor
        while True:
            texto = str(await motor.servidor.comandos.get() or "").strip()
            if not texto:
                continue
            if not await motor.esperar_conexao(_ESPERA_CONEXAO):
                motor.ao_celular({"type": "sys", "text": "O Jarvis está sem conexão agora. Tente de novo em instantes."})
                continue
            motor.acordar("comando pelo celular")
            motor.usuario_falou()
            motor.lembrar("user", texto, "texto-remoto")
            motor.ui.write_log(f"[Web]: {texto}")
            await motor.entregar_texto(texto)

    # ── pedido do outro computador ───────────────────────────────────────────────

    def pedido_da_rede(self, texto: str, de: str) -> str:
        """Chamado de outra thread (servidor ou conexão da estação). Bloqueia até a resposta.

        Um erro daqui passa o pedido à mente. Depois de enviado ao modelo isso faria a ação duas vezes:
        aí volta sempre um texto.
        """
        enviado = threading.Event()
        futuro = asyncio.run_coroutine_threadsafe(self._atender_a_rede(texto, de, enviado), self._motor.laco)
        try:
            return futuro.result(timeout=_LIMITE_DA_REDE)
        except Exception:
            if enviado.is_set():
                return _SEM_RESULTADO
            raise

    async def _atender_a_rede(self, texto: str, de: str, enviado: threading.Event) -> str:
        from jarvis.voz.espera_rede import EsperaRede
        motor = self._motor
        try:
            await asyncio.wait_for(self._vez_da_rede.acquire(), _VEZ_NA_REDE)
        except asyncio.TimeoutError:
            raise RuntimeError("a voz está atendendo outro pedido") from None
        try:
            if not await motor.esperar_conexao(_ESPERA_CONEXAO):
                raise RuntimeError("a voz está sem conexão")
            motor.acordar(f"pedido de {de}")
            motor.usuario_falou()
            motor.ui.write_log(f"[{de}]: {texto}")
            espera = self._pedido_da_rede = EsperaRede(motor.laco)
            if not await motor.entregar_texto(
                    f"(Pedido que o usuário fez no Jarvis de {de}. Agora são {datetime.now():%H:%M de %d/%m/%Y}. "
                    f"Faça aqui, neste computador, sem anunciar antes: use as ferramentas primeiro e só depois "
                    f"responda, em uma ou duas frases, com o resultado. Se não der, diga por quê.) {texto}"):
                raise RuntimeError("o pedido não chegou a sair")
            enviado.set()
            return await espera.resposta(_RESPOSTA_NA_REDE)
        finally:
            self._pedido_da_rede = None
            self._vez_da_rede.release()

    def conexao_caiu(self) -> None:
        """Sem ferramenta trabalhando, a resposta que se esperava não vem mais."""
        espera = self._pedido_da_rede
        if espera is not None and espera.aberta() and not self._motor.despacho.ocupado:
            espera.futuro.set_result(" ".join(espera.textos) or _SEM_RESULTADO)

    def resposta_da_rede(self, texto: str) -> None:
        if self._pedido_da_rede is not None and self._pedido_da_rede.aberta():
            self._pedido_da_rede.turno(texto)

    def ferramenta_da_rede_comecou(self, dito: str) -> None:
        if self._pedido_da_rede is not None and self._pedido_da_rede.aberta():
            self._pedido_da_rede.ferramenta_comecou(dito)

    def ferramenta_da_rede_terminou(self) -> None:
        if self._pedido_da_rede is not None and self._pedido_da_rede.aberta():
            self._pedido_da_rede.ferramenta_terminou()
