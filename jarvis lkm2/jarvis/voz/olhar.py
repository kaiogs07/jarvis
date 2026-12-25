"""As imagens que o usuário pede para o Jarvis ver: a janela, os monitores e a câmera.

A ferramenta só fotografa e responde "a imagem vai junto"; a imagem segue logo depois da resposta,
como uma mensagem do usuário, dizendo de onde veio. A câmera e a tela acompanhada ficam abertas
para as perguntas seguintes, e é `rondas.py` quem manda os quadros.
"""

from __future__ import annotations

import asyncio

from jarvis import janela_ativa, parte
from jarvis.voz import relogio
from jarvis.voz.embutidas import resposta

_DESCANSO = 4.0          # o modelo às vezes pede a mesma foto duas vezes seguidas
_CAMERA, _TELA = "camera", "tela"
_ORIGENS = {
    _CAMERA: "A imagem acima é da câmera: mostra o usuário e o que está diante dele.",
    _TELA: "O que está acima é a captura do computador do usuário, não uma foto dele.",
}
_VAI_JUNTO = ("Foto tirada; ela chega logo depois deste resultado. Responda uma vez só, pelo que der para ver nela.")


class Olhar:
    def __init__(self, motor) -> None:
        self._motor = motor
        self.recomecar()

    def recomecar(self) -> None:
        self._pendente: tuple[list, str, str] | None = None      # (imagens, origem, pergunta)
        self._fotografando = False
        self._livre_em = 0.0

    @property
    def imagem_pendente(self) -> bool:
        return self._pendente is not None

    def esquecer(self) -> None:
        self._pendente = None

    # ── foto ─────────────────────────────────────────────────────────────────────

    async def fotografar(self, angulo: str, monitor: str, pergunta: str) -> str:
        if self._fotografando or self._pendente or relogio.agora() < self._livre_em:
            return resposta(False, "A foto anterior já está a caminho. Responda por ela, sem pedir outra.")
        self._fotografando = True
        try:
            if angulo == "camera":
                return await self._foto_da_camera(pergunta)
            return await self._foto_da_tela(angulo or "window", monitor, pergunta)
        finally:
            self._fotografando = False

    async def _foto_da_tela(self, angulo: str, monitor: str, pergunta: str) -> str:
        from jarvis.ferramentas import captura
        try:
            janela = await asyncio.to_thread(janela_ativa.fotografar) if angulo == "window" else None
            if janela:
                imagens = [janela]
            else:
                # Sem janela de trabalho anotada, vale o monitor onde está o mouse.
                qual = "active" if angulo == "window" else monitor or "all"
                imagens = await asyncio.to_thread(captura.telas, qual)
        except captura.SemTela as motivo:
            return resposta(False, f"{motivo} Não descreva nenhuma imagem.")
        self._guardar(imagens, _TELA, pergunta)
        return resposta(True, _VAI_JUNTO, imagens=len(imagens))

    async def _foto_da_camera(self, pergunta: str) -> str:
        from jarvis import camera
        motivo, nomes = await asyncio.to_thread(camera.pendencia)
        if motivo:
            return _perguntar_camera(motivo, nomes, camera.preferida())
        if tela := parte("tela_ao_vivo"):
            tela.ao_vivo.parar()                     # um fluxo de vídeo por vez
        self._motor.ui.start_camera_stream()
        try:
            jpeg, mime, nome = await asyncio.to_thread(camera.ao_vivo.foto)
        except camera.SemCamera as erro:
            self._motor.ui.stop_camera_stream()
            return resposta(False, f"{erro} Diga isso ao usuário e não descreva nenhuma imagem.")
        self._guardar([(jpeg, mime, "")], _CAMERA, pergunta)
        return resposta(True, _VAI_JUNTO + " A câmera continua aberta, e você segue recebendo a imagem dela.",
                        camera=nome)

    def _guardar(self, imagens: list, origem: str, pergunta: str) -> None:
        self._pendente = (imagens, origem, pergunta or "O que você vê?")
        self._livre_em = relogio.agora() + _DESCANSO

    async def entregar(self) -> None:
        """Manda a imagem que uma ferramenta deixou pronta, com o rótulo de cada uma antes dela."""
        if self._pendente is None:
            return
        (imagens, origem, pergunta), self._pendente = self._pendente, None
        partes: list[dict] = []
        for dados, mime, rotulo in imagens:
            if rotulo:
                partes.append({"text": f"[{rotulo}]"})
            partes.append({"inline_data": {"data": dados, "mime_type": mime}})
        texto = _ORIGENS[origem]
        if len(imagens) > 1:
            texto += (f" São {len(imagens)} monitores, um em cada imagem. Responda sobre aquele de que o usuário fala; "
                      "na dúvida, sobre o que não mostra a sua própria janela.")
        partes.append({"text": f"{texto}\n\n{pergunta}"})
        self._livre_em = relogio.agora() + _DESCANSO
        await self._motor.mandar(partes)

    # ── câmera ───────────────────────────────────────────────────────────────────

    def fechar_camera(self) -> str:
        from jarvis import camera
        if not (camera.ao_vivo.ativa() and camera.ao_vivo.para_voz):
            return resposta(True, "A câmera já estava fechada.")
        self._motor.ui.stop_camera_stream()
        return resposta(True, "Câmera fechada.")

    async def listar_cameras(self) -> str:
        from jarvis import camera
        motivo, nomes = await asyncio.to_thread(camera.pendencia)
        if not nomes:
            return resposta(False, "Não há câmera ligada a este computador.")
        desligada = " A câmera está desligada na privacidade do Jarvis." if motivo == "desligada" else ""
        return resposta(True, f"A favorita é {camera.preferida() or 'nenhuma ainda'}.{desligada} Conte em poucas "
                              "palavras; se o usuário quiser trocar, chame choose_camera com action='set'.",
                        cameras=_lista_de_cameras(nomes))

    async def definir_camera(self, escolha: str, pergunta: str) -> str:
        from jarvis import camera
        motivo, _nomes = await asyncio.to_thread(camera.pendencia)
        try:
            nome = await asyncio.to_thread(camera.definir, escolha)
        except camera.SemCamera as erro:
            return resposta(False, f"{erro} Pergunte de novo qual câmera usar.")
        if motivo == "desligada":
            self._motor.ui.write_log(f"SYS: A câmera foi ligada de novo na privacidade: {nome}.")
        self._pendente, self._livre_em = None, 0.0        # a escolha é parte do pedido que ficou esperando
        return await self.fotografar("camera", "", pergunta)

    # ── tela acompanhada ─────────────────────────────────────────────────────────

    async def acompanhar(self, alvo: str) -> str:
        from jarvis import aplicativo
        from jarvis.ferramentas import captura
        tela_ao_vivo = parte("tela_ao_vivo")
        try:
            await asyncio.to_thread(captura.exigir_gravacao_de_tela)
        except captura.SemTela as motivo:                 # sem a permissão, "acompanhar" não mostraria nada
            return resposta(False, str(motivo))
        self.fechar_camera()                              # um fluxo de vídeo por vez
        segundos, minutos = await asyncio.to_thread(tela_ao_vivo.ritmo)
        tela_ao_vivo.ao_vivo.iniciar(alvo)
        try:
            quadro = await asyncio.to_thread(tela_ao_vivo.ao_vivo.quadro, forcar=True)
        except Exception:
            tela_ao_vivo.ao_vivo.parar()                  # sem o aviso abaixo, ela não pode ficar ligada
            raise
        aplicativo.notificar(self._motor.nome, f"Acompanhando a tela por {minutos:g} minutos. "
                                               "Diga \"para de olhar a tela\" para parar.")
        combinado = (f"Acompanhando a tela por {minutos:g} minutos. As imagens chegam a cada {segundos:g} segundos, "
                     "só quando a tela muda.")
        if quadro is None:
            return resposta(True, f"{combinado} Avise o usuário em uma frase curta.")
        self._guardar([(quadro[0], "image/jpeg", quadro[1])], _TELA, "O que o usuário está fazendo agora?")
        return resposta(True, f"{combinado} A primeira chega logo depois deste resultado: responda uma vez, em poucas "
                              "palavras, pelo que der para ver nela.")

    def parar_de_acompanhar(self) -> str:
        from jarvis import aplicativo
        tela_ao_vivo = parte("tela_ao_vivo")
        if not tela_ao_vivo.ao_vivo.parar():
            return resposta(True, "Eu não estava acompanhando a tela.")
        aplicativo.notificar(self._motor.nome, "Parei de acompanhar a tela.")
        return resposta(True, "Parei de acompanhar a tela.")


def _lista_de_cameras(nomes: list[str]) -> list[str]:
    from jarvis import camera
    linhas = []
    for i, nome in enumerate(nomes, 1):
        nota = (" (o celular do usuário, pelo aplicativo Iriun)" if "iriun" in nome.lower()
                else " (virtual: só mostra o que o OBS está transmitindo)" if camera.virtual(nome)
                else "")
        linhas.append(f"{i}. {nome}{nota}")
    return linhas


def _perguntar_camera(motivo: str, nomes: list[str], favorita: str) -> str:
    """O que a voz diz quando a câmera não pode abrir direto: perguntar qual usar, nunca escolher sozinha."""
    if motivo == "sem_camera":
        return resposta(False, "Não há câmera ligada a este computador. Diga isso em uma frase curta e não descreva "
                               "nenhuma imagem.")
    if motivo == "desligada":
        porque = (f"A câmera está desligada na privacidade do Jarvis. A favorita é {favorita or 'nenhuma ainda'}. "
                  "Pergunte se é para ligar com ela ou com outra da lista.")
    elif motivo == "favorita_sumiu":
        porque = (f"A câmera favorita, {favorita}, não está ligada agora. Diga isso e pergunte qual das outras usar.")
    else:
        porque = "O usuário ainda não escolheu a câmera favorita. Pergunte qual usar, citando as opções."
    return resposta(False, f"A câmera não abriu. {porque} Quando ele responder, chame choose_camera com action='set', "
                           "camera com a escolha dele e text com o que ele queria ver. Não escolha por ele, não abra "
                           "nenhum programa de câmera e não descreva nenhuma imagem.",
                    cameras=_lista_de_cameras(nomes))
