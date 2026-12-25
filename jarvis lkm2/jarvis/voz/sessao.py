"""Sessão de voz do aplicativo.

Quem escuta, fala e roda as ferramentas é o motor. O que é da casa mora aqui: o bom dia, a janela que
abre e fecha, os painéis, a trava de rosto e o interruptor de privacidade.
"""

from __future__ import annotations

import asyncio
import math
import threading

from jarvis import parte
from jarvis.ajustes import carregar
from jarvis.aplicativo import na_interface
from jarvis.identidade.rosto import liberado
from jarvis.nucleo import palavra
from jarvis.voz import relogio
from jarvis.voz.motor import MotorDeVoz

_SAUDACAO_REPETIDA = 15.0        # segundos: o mesmo pedido chega pela transcrição parcial e no fim do turno
_RELER_PRIVACIDADE = 1.0
_VIROU_ILHA = 5.0                # a janela se recolhe 1,5 s depois de ele dormir
_CONEXAO_PARA_O_BOM_DIA = 60.0


def _pedido_bom_dia(texto: str) -> str:
    """Devolve a saudação pedida, ou vazio. Frase longa é conversa, não pedido."""
    bruto = "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in (texto or "").lower())
    baixo = " ".join(bruto.split())
    if len(baixo) > 48:
        return ""
    for saudacao in ("bom dia", "boa noite"):
        if saudacao in baixo:
            return saudacao.capitalize()
    return ""


def _abrir_estacoes_se_pediu(texto: str) -> bool:
    if "ativar monitor" not in (texto or "").lower():
        return False
    from jarvis.interface.camada import pedir_estacoes
    pedir_estacoes()
    return True


def _texto_exato(fala: str) -> str:
    return "Diga em voz alta exatamente este texto, e nada além dele: " + fala


class Sessao(MotorDeVoz):
    def __init__(self, ui):
        self._briefing_fala = ""
        self._saudacao_em = -math.inf
        self._cena_pendente: list | None = None        # [cena, a fala dela já começou]
        self._ouvir_lido = -math.inf
        self._ouvir_audio = self._ouvir_rosto = False
        self._aviso_audio = False
        super().__init__(ui)
        self._ligar_conversa()
        try:
            if sexta := parte("sexta"):
                sexta.ligar(ui)  # a troca de persona pelo painel 8765 também reconecta a voz
        except Exception as erro:
            print(f"[Sexta] o painel não vai falar com a voz: {erro}")
        self._ligar_janela()
        self._preparar_espera()
        self._ligar_paineis()
        self._bom_dia = threading.Thread(target=self._bom_dia_local, daemon=True, name="bom-dia")
        self._bom_dia.start()

    def _ligar_conversa(self) -> None:
        ui, responder = self.ui, self.ui.on_text_command

        def _texto(texto: str) -> None:
            _abrir_estacoes_se_pediu(texto)
            saudacao = _pedido_bom_dia(texto)
            if saudacao:
                self._disparar_bom_dia(saudacao)
            else:
                responder(texto)

        def _fala(texto: str) -> None:
            if not _abrir_estacoes_se_pediu(texto):
                _fala_parcial(texto)

        def _fala_parcial(texto: str) -> None:
            # A transcrição chega antes de o modelo terminar de responder.
            # Esperar o fim do turno deixava ele dizer "bom dia, em que posso
            # ajudar" e só depois o briefing repetia a saudação.
            saudacao = _pedido_bom_dia(texto)
            if saudacao:
                self._disparar_bom_dia(saudacao)

        ui.on_text_command = _texto
        ui.on_fala = _fala
        ui.on_fala_parcial = _fala_parcial

    # ── painéis ──────────────────────────────────────────────────────────────────

    def _ligar_paineis(self) -> None:
        """A voz fica sabendo do que o usuário seleciona nos painéis e ouve os botões deles."""
        self._painel_contexto = ""
        self._painel_relogio = None
        try:
            estado, servico = parte("paineis.estado"), parte("paineis.servico")
            if servico is None or not servico.disponivel():
                return
        except Exception as erro:
            print(f"[Painéis] a voz não vai saber deles: {erro}")
            return

        def _mudou(_painel, motivo: str) -> None:
            if motivo not in ("selecao", "abriu", "fechou"):
                return
            # Vários cliques seguidos viram um aviso só.
            if self._painel_relogio is not None:
                self._painel_relogio.cancel()
            self._painel_relogio = threading.Timer(0.6, self._contar_paineis)
            self._painel_relogio.daemon = True
            self._painel_relogio.start()

        def _botao(painel, texto: str) -> bool:
            if self._wake_enabled and not self._awake:
                return False
            return self.enviar_texto(f"[No painel \"{painel.titulo}\" o usuário pediu]: {texto}")

        estado.ao_mudar(_mudou)
        servico.ao_agir(_botao)

    def _contar_paineis(self) -> None:
        texto = parte("paineis.estado").contexto() or "[PAINÉIS ABERTOS NO DESKTOP]\nNenhum painel aberto agora."
        if texto == self._painel_contexto:
            return
        # Entra no contexto da conversa sem pedir resposta nem interromper a fala.
        if self.enviar_texto(texto + "\n(Contexto de tela. Não responda a isto.)", responder=False):
            self._painel_contexto = texto

    # ── bom dia ──────────────────────────────────────────────────────────────────

    def _bom_dia_local(self) -> None:
        from jarvis.rotina.bomdia import apresentar, ja_foi_hoje, marcar_hoje

        if ja_foi_hoje():
            self.ui.write_log("SYS: O bom dia de hoje já foi dado. Peça 'bom dia' se quiser de novo.")
            return
        try:
            cena = apresentar()
        except Exception as exc:
            cena = {"fala": f"Bom dia. A rotina não fechou: {exc}", "prioridade": "Bom dia", "linhas": []}
        self._briefing_fala = cena.get("fala") or ""
        marcar_hoje()
        self.ui.trilha("briefing")
        self.ui.mostrar_briefing(cena)
        self.ui.write_log("Bom dia.")
        print("[Jarvis] Bom dia:\n" + self._briefing_fala)

    async def abertura_do_dia(self) -> None:
        await asyncio.to_thread(self._bom_dia.join)
        # Pedido em voz alta enquanto este era preparado, ele já foi dado por _repetir_bom_dia.
        if not self._briefing_fala or self._saudacao_em > -math.inf:
            return
        if await self.esperar_conexao(_CONEXAO_PARA_O_BOM_DIA):
            self.dizer(_texto_exato(self._briefing_fala))

    def _disparar_bom_dia(self, saudacao: str = "Bom dia") -> None:
        agora = relogio.agora()
        if agora - self._saudacao_em < _SAUDACAO_REPETIDA:
            return
        self._saudacao_em = agora
        self.usuario_falou()
        # Cala a resposta que o modelo já começou a dar à saudação. O fim desse
        # turno, ou a fala do briefing logo abaixo, devolve a voz.
        self.calar_resposta()
        threading.Thread(target=self._repetir_bom_dia, args=(saudacao,), daemon=True).start()

    def _repetir_bom_dia(self, saudacao: str = "Bom dia") -> None:
        from jarvis.rotina import bomdia
        with bomdia._trava:
            bomdia._cena = None
        try:
            cena = bomdia.apresentar(abrir_obsidian=True, saudacao=saudacao)
        except Exception as exc:
            cena = {"fala": f"{saudacao}. A rotina não fechou: {exc}", "prioridade": saudacao, "linhas": []}
        fala = self._briefing_fala = cena.get("fala") or ""
        self.ui.trilha("briefing")
        self.ui.mostrar_briefing(cena)
        nota = str(cena.get("nota_tarefas") or "")
        contexto = ""
        if nota:
            contexto = (
                f" [Contexto, não leia em voz alta: a nota de tarefas de hoje é '{nota}' no Obsidian. "
                "Se o usuário responder pedindo para colocar algo, use a ferramenta obsidian: leia a nota, "
                "e acrescente '- [ ] item' em 'Suas tarefas' passando a versão lida.]"
            )
        # O Obsidian abre quando a fala termina, que é onde ela o anuncia. Calado, não há fala para esperar.
        self._cena_pendente = [cena, False] if self.pode_tocar() else None
        if not (fala and self.dizer(_texto_exato(fala) + contexto)):
            self._cena_pendente = None
        if self._cena_pendente is None:
            bomdia.agir(cena)

    def definir_fala(self, falando: bool) -> None:
        super().definir_fala(falando)
        pendente = self._cena_pendente
        if not pendente:
            return
        if falando:
            pendente[1] = True
        elif pendente[1]:
            self._cena_pendente = None
            from jarvis.rotina import bomdia
            threading.Thread(target=bomdia.agir, args=(pendente[0],), daemon=True).start()

    # ── a espera pela palavra ────────────────────────────────────────────────────

    def _preparar_espera(self) -> None:
        # Ligado com a janela à vista: já ouve, como depois das palmas. A
        # palavra Jarvis fica para acordar depois que ele voltar à espera.
        self._awake = True
        if not self._wake_enabled:
            self.ui.write_log("SYS: Duas palmas abrem a janela. Diga Jarvis para abrir o microfone.")
            return
        self.ui.write_log("SYS: Ouvindo. Calado por um tempo, volto à espera; diga Jarvis ou bata palmas.")

    def _preparar_palavra(self) -> None:
        """Instala o que faltar e carrega. Enquanto isso ele ouve direto e não dorme sozinho."""
        if not self._wake_enabled:
            super()._preparar_palavra()
            return
        if not palavra.pronto():
            palavra.instalar(log=lambda linha: print(f"[Palavra] {linha}"),
                             avisar=lambda frase: self.ui.write_log(f"SYS: {frase}"))
        if self.ligar_detector():
            return
        self._wake_enabled = False
        self.ui.write_log("SYS: A palavra Jarvis ainda não tem modelo local. Ouvindo direto.")
        if self._janela_aberta and not self._awake:
            self.acordar("sem a palavra, não há como me chamar")

    # ── a janela ─────────────────────────────────────────────────────────────────

    def _ligar_janela(self) -> None:
        janela = getattr(self.ui, "_win", None)
        if janela is None:
            return
        camada = getattr(self.ui, "_camada_lkm2", None)

        def _na_thread_da_tela() -> None:
            # Título só na thread do Qt: daqui ele espera a tela segurando o GIL e,
            # se a tela estiver esperando um import, o app inteiro trava.
            titulo_da_persona = getattr(janela, "_titulo_da_persona", None)
            if titulo_da_persona is not None:
                titulo_da_persona()
            else:
                janela.setWindowTitle("Jarvis")
            if camada is not None:
                self._filtro = _Redimensiona(camada, janela)
                janela.installEventFilter(self._filtro)

        na_interface(_na_thread_da_tela)
        self._vigiar_janela(janela)

    def _vigiar_janela(self, janela) -> None:
        janela._ao_ocultar = self._ao_esconder
        janela._ao_exibir = self._ao_mostrar
        janela._ao_recolher = self._ao_esconder
        from PySide6.QtCore import QEvent, QObject, Qt

        sessao = self

        class _Olho(QObject):
            def eventFilter(self, obj, ev):
                tipo = ev.type()
                if tipo == QEvent.Type.Hide:
                    sessao._ao_esconder()
                elif tipo == QEvent.Type.Show:
                    minimizada = bool(obj.windowState() & Qt.WindowState.WindowMinimized)
                    if not minimizada:
                        sessao._ao_mostrar()
                elif tipo == QEvent.Type.WindowStateChange:
                    minimizada = bool(obj.windowState() & Qt.WindowState.WindowMinimized)
                    if minimizada:
                        sessao._ao_esconder()
                    elif bool(obj.isVisible()):
                        sessao._ao_mostrar()
                return False

        def _instalar_olho() -> None:
            janela._olho_lkm2 = _Olho(janela)
            janela.installEventFilter(janela._olho_lkm2)
        na_interface(_instalar_olho)

    def _ao_esconder(self) -> None:
        if not self._janela_aberta:
            return
        janela = getattr(self.ui, "_win", None)
        if getattr(janela, "_cedeu", False):
            return      # deu lugar a outro programa: segue ouvindo e falando pela ilha
        self._janela_aberta = False
        self.interrupt(silencio=True)
        self.ui.trilha("parar")
        if self._wake_enabled:
            # Virou ilha porque ele dormiu, e não porque alguém a fechou: "Jarvis" ainda a traz de volta.
            self._recolhida = (getattr(janela, "_ilha", None) is not None and not self._awake
                               and relogio.agora() - self._dormiu_em <= _VIROU_ILHA)
            self.dormir("janela fechada")
            return
        self._awake = False
        self.ui.write_log("SYS: Janela fechada. Parei de falar.")

    def _ao_mostrar(self) -> None:
        if self._janela_aberta:
            return
        self._janela_aberta, self._recolhida = True, False
        # Abrir a janela é chamar o Jarvis, como as palmas: ouve direto, sem
        # depender da palavra. A espera volta sozinha depois de um tempo calado.
        self.acordar("janela aberta")

    # ── privacidade ──────────────────────────────────────────────────────────────

    def pode_ouvir(self, origem: str = "computador") -> bool:
        do_celular = origem == "celular"
        if not (self._janela_aberta or do_celular):
            return False
        # Chamado pelo microfone a cada quadro: reler o arquivo ali custava dezenas de leituras
        # por segundo na thread de áudio. Uma mudança no painel passa a valer em até um segundo.
        agora = relogio.agora()
        if agora - self._ouvir_lido >= _RELER_PRIVACIDADE:
            cfg = carregar()
            self._ouvir_audio = bool((cfg.get("privacidade") or {}).get("audio_nuvem", True))
            self._ouvir_rosto = not cfg.get("face_lock") or liberado()
            self._ouvir_lido = agora
        if not self._ouvir_audio:
            if not self._aviso_audio:
                self._aviso_audio = True
                self.ui.write_log("SYS: O microfone não entra na conversa. Ligue o envio no painel.")
            return False
        self._aviso_audio = False
        # Quem está no celular já se identificou nele.
        return do_celular or self._ouvir_rosto


class _Redimensiona:
    def __new__(cls, camada, pai):
        from PySide6.QtCore import QEvent, QObject

        class _Filtro(QObject):
            def eventFilter(self, obj, ev):
                if ev.type() == QEvent.Type.Resize:
                    camada.resize_para()
                return False

        return _Filtro(pai)
