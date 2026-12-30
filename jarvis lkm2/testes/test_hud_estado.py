"""A janela principal sem janela: o nível do som, o quiz, as ações da página e a fachada JarvisUI.

Os métodos de MainWindow rodam com um objeto simples no lugar da janela. As preferências e os ajustes
ficam em pasta temporária; nada de som, rede ou programa de verdade.
"""

import contextlib
import io
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from jarvis import ajustes, configuracao
from jarvis.interface import hud
from jarvis.nucleo import palavra, preferencias

CHAVE = "AIza-de-mentira-1234567890"
CHAVE_VERTEX = "AQ.de-mentira-1234567890"
Janela = hud.MainWindow


class ComPreferencias(unittest.TestCase):
    """Preferências, ajustes e console só do teste."""

    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        console = contextlib.redirect_stdout(io.StringIO())
        console.__enter__()
        self.addCleanup(console.__exit__, None, None, None)
        self.trocar(configuracao, "CHAVES", self.pasta / "chaves.json")
        self.trocar(configuracao, "CHAVES_LEGADAS", self.pasta / "legadas.json")
        self.trocar(ajustes, "ARQUIVO", self.pasta / "ajustes.json")

    def trocar(self, onde, nome, por=mock.DEFAULT):
        troca = mock.patch.object(onde, nome, por)
        self.addCleanup(troca.stop)
        return troca.start()

    def guardado(self) -> dict:
        return json.loads((self.pasta / "chaves.json").read_text(encoding="utf-8"))

    def no_painel(self) -> dict:
        return json.loads((self.pasta / "ajustes.json").read_text(encoding="utf-8"))


class Registro(list):
    append_log = list.append


def janela(**campos) -> SimpleNamespace:
    """O bastante de uma MainWindow para os métodos dela rodarem, com os ganchos soltos e o que ela mandou à página."""
    falsa = SimpleNamespace(**dict.fromkeys(hud._GANCHOS), mandadas=[], _log=Registro(), _muted=False,
                            _baixando_wake=False, _quiz=None, _confirmacao=None, _assistant_name="JARVIS",
                            hud=SimpleNamespace(muted=False, state="LISTENING"))
    falsa.mandar = falsa.mandadas.append
    for nome, valor in campos.items():
        setattr(falsa, nome, valor)
    return falsa


def com_metodos(falsa, *nomes):
    """Liga à janela de mentira os métodos de verdade que o método testado chama."""
    for nome in nomes:
        setattr(falsa, nome, getattr(Janela, nome).__get__(falsa))
    return falsa


def na_hora(alvo=None, args=(), **_resto):
    """Um Thread que roda no start: o teste não espera por ele."""
    return SimpleNamespace(start=lambda: alvo(*args))


class SemEspera(ComPreferencias):
    def setUp(self):
        super().setUp()
        self.trocar(hud.threading, "Thread", lambda target=None, args=(), **k: na_hora(target, args, **k))


class NivelDoSom(unittest.TestCase):
    def setUp(self):
        self.agora = 1000.0
        troca = mock.patch.object(hud.time, "time", lambda: self.agora)
        troca.start()
        self.addCleanup(troca.stop)
        self.estado = hud._EstadoHud()

    def test_guarda_o_maior_ate_o_tique(self):
        for nivel in (0.3, 0.8, 0.1):
            self.estado.set_audio_level(nivel)
        self.assertEqual(self.estado._live_amp, 0.8)

    def test_nivel_estranho_nao_derruba(self):
        for nivel in ("x", None, [], -1, float("nan"), 10 ** 400):
            self.estado.set_audio_level(nivel)
        self.assertEqual(self.estado._live_amp, 0.0)
        self.estado.set_audio_level(7)
        self.assertEqual(self.estado._live_amp, 1.0)

    def test_comeca_ouvindo_ninguem(self):
        self.assertEqual((self.estado.state, self.estado.muted, self.estado.speaking), ("INITIALISING", False, False))

    def test_a_agenda_sobe_na_hora_em_que_o_som_toca(self):
        self.estado.push_visemes([(0.5,), (0.9,)], 0.02, self.agora)
        self.assertAlmostEqual(self.estado.passo(), 0.5 * 0.74 * 0.70)
        self.agora += 0.02
        self.estado.passo()
        self.assertAlmostEqual(self.estado._live_amp, 0.9 * 0.74)

    def test_o_tique_atrasado_nao_perde_o_pico(self):
        self.estado.push_visemes([(0.1,), (0.9,), (0.2,), (0.1,)], 0.02, self.agora)
        self.estado.passo()
        self.agora += 0.05
        self.estado.passo()
        self.assertAlmostEqual(self.estado._live_amp, 0.9 * 0.74)

    def test_antes_da_hora_nada_sobe(self):
        self.estado.push_visemes([(0.9,)], 0.02, self.agora + 1)
        self.assertEqual(self.estado.passo(), 0.0)
        self.assertIsNotNone(self.estado._visemes)

    def test_lotes_seguidos_viram_uma_agenda(self):
        self.estado.push_visemes([(0.1,)] * 10, 0.02, self.agora)
        self.estado.push_visemes([(0.2,)] * 10, 0.02, self.agora + 0.2)
        niveis, inicio, passo = self.estado._visemes
        self.assertEqual((niveis, inicio, passo), ([0.1] * 10 + [0.2] * 10, 1000.0, 0.02))

    def test_lote_que_volta_um_pouco_substitui_o_resto(self):
        self.estado.push_visemes([(0.1,)] * 10, 0.02, self.agora)
        self.estado.push_visemes([(0.2,)] * 3, 0.02, self.agora + 0.101)
        self.assertEqual(self.estado._visemes[0], [0.1] * 5 + [0.2] * 3)

    def test_passo_diferente_ou_buraco_troca_a_agenda(self):
        self.estado.push_visemes([(0.1,)] * 10, 0.02, self.agora)
        self.estado.push_visemes([(0.2,)] * 4, 0.01, self.agora + 0.2)
        self.assertEqual(self.estado._visemes, ([0.2] * 4, 1000.2, 0.01))
        self.estado.push_visemes([(0.3,)], 0.01, self.agora + 5)
        self.assertEqual(self.estado._visemes, ([0.3], 1005.0, 0.01))

    def test_lote_ruim_nao_muda_nada(self):
        self.estado.push_visemes([(0.4,)], 0.02, self.agora)
        antes = self.estado._visemes
        for lote, passo, instante in (([], 0.02, 1.0), (None, 0.02, 1.0), ([(0.5,)], 0.02, "x"), ([(0.5,)], None, 1.0),
                                      ([()], 0.02, 1.0), ([3], 0.02, 1.0), ([(0.5,)], 0.02, float("nan")), (7, 0.02, 1.0)):
            self.estado.push_visemes(lote, passo, instante)
            self.assertIs(self.estado._visemes, antes, (lote, passo, instante))

    def test_passo_minimo_e_nivel_ilegivel(self):
        self.estado.push_visemes([("x",), (4,), (0.5,)], 0, self.agora)
        self.assertEqual(self.estado._visemes, ([0.0, 1.0, 0.5], 1000.0, 0.001))

    def test_no_fim_a_agenda_some_e_o_nivel_cai(self):
        self.estado.push_visemes([(0.9,)] * 3, 0.02, self.agora)
        self.estado.passo()
        self.agora += 1
        cair = [self.estado.passo() for _ in range(12)]
        self.assertIsNone(self.estado._visemes)
        self.assertIsNone(self.estado._vis_i)
        self.assertEqual(cair[2:], sorted(cair[2:], reverse=True))
        self.assertLess(cair[-1], 0.05)

    def test_resposta_longa_nao_guarda_o_que_ja_tocou(self):
        for lote in range(100):
            self.estado.push_visemes([(0.5,)] * 10, 0.02, 1000.0 + lote * 0.2)
            self.agora = 1000.0 + lote * 0.2
            self.estado.passo()
        niveis, inicio, _passo = self.estado._visemes
        self.assertLess(len(niveis), 100)
        self.assertAlmostEqual(inicio + len(niveis) * 0.02, 1020.0, places=3)
        self.assertAlmostEqual(self.estado._live_amp / 0.74, 0.5, delta=0.01)

    def test_voz_e_janela_ao_mesmo_tempo(self):
        erros = []

        def empurrar():
            try:
                for i in range(400):
                    self.estado.push_visemes([(0.5,)] * 5, 0.02, 1000.0 + i * 0.1)
            except Exception as exc:
                erros.append(exc)
        voz = threading.Thread(target=empurrar)
        voz.start()
        while voz.is_alive():
            self.agora += 0.05
            self.estado.passo()
        voz.join()
        self.assertEqual(erros, [])


class MudoEInterromper(unittest.TestCase):
    def test_o_gancho_so_ouve_as_mudancas(self):
        ouvidos, estados = [], []
        falsa = janela(on_mute=ouvidos.append, _apply_state=estados.append)
        for _ in range(2):
            Janela._set_muted(falsa, True)
        self.assertEqual((ouvidos, estados), ([True], ["MUTED"]))
        self.assertTrue(falsa.hud.muted)
        Janela._set_muted(falsa, False)
        self.assertEqual((ouvidos, falsa.hud.muted), ([True, False], False))

    def test_so_o_botao_avisa_que_a_pessoa_abriu_o_microfone(self):
        aberto = mock.Mock()
        falsa = com_metodos(janela(on_mic_aberto=aberto, _apply_state=lambda _e: None), "_set_muted")
        Janela._toggle_mute(falsa)
        aberto.assert_not_called()
        Janela._toggle_mute(falsa)
        aberto.assert_called_once_with()
        falsa._set_muted(True)
        falsa._set_muted(False)
        aberto.assert_called_once_with()

    def test_janela_e_estado_iguais_antes_do_resto(self):
        vistos = []
        falsa = janela()
        falsa._apply_state = lambda _e: vistos.append((falsa._muted, falsa.hud.muted))
        Janela._set_muted(falsa, True)
        self.assertEqual(vistos, [(True, True)])

    def test_interromper(self):
        falsa = janela()
        Janela._do_interrupt(falsa)
        self.assertEqual(falsa._log, [])
        falsa.on_interrupt = mock.Mock(side_effect=RuntimeError("sem voz"))
        Janela._do_interrupt(falsa)
        self.assertRegex(falsa._log[0], r"^ERR: .*sem voz")


class PalavraDeAtivacao(SemEspera):
    def test_vale_o_que_a_voz_diz(self):
        falsa = janela(wake_get_state=lambda: {"ready": 1})
        self.assertEqual(Janela._wake_state(falsa), {"ready": True, "enabled": False, "awake": False})

    def test_sem_a_voz_vale_o_disco(self):
        preferencias.definir_palavra(False)
        for gancho in (None, mock.Mock(side_effect=RuntimeError), lambda: None):
            with mock.patch.object(palavra, "pronto", return_value=True):
                self.assertEqual(Janela._wake_state(janela(wake_get_state=gancho)),
                                 {"ready": True, "enabled": False, "awake": True})
        with mock.patch.object(palavra, "pronto", side_effect=OSError):
            self.assertEqual(Janela._wake_state(janela()), {"ready": False, "enabled": False, "awake": True})

    def test_a_consulta_do_comeco_sempre_avisa(self):
        avisos = []
        falsa = janela(_wake_state=lambda: None, _wake_btns_sig=SimpleNamespace(emit=lambda: avisos.append(1)))
        Janela._aquecer_palavra(falsa)
        self.assertEqual(avisos, [1])
        falsa._wake_btns_sig.emit = mock.Mock(side_effect=RuntimeError("janela destruída"))
        Janela._aquecer_palavra(falsa)

    def test_interruptor_com_o_modelo_pronto(self):
        pedidos = []
        falsa = janela(_wake_state=lambda: {"ready": True, "enabled": True, "awake": True},
                       on_wake_toggle=pedidos.append)
        with mock.patch.object(palavra, "instalar") as instalar:
            Janela._toggle_wake_word(falsa)
        self.assertEqual(pedidos, [False])
        instalar.assert_not_called()

    def test_dois_cliques_instalam_uma_vez(self):
        esperando, pedidos, fins = [], [], []
        self.trocar(hud.threading, "Thread",
                    lambda target=None, **_k: SimpleNamespace(start=lambda: esperando.append(target)))
        falsa = janela(_wake_state=lambda: {"ready": False, "enabled": False, "awake": True},
                       on_wake_toggle=pedidos.append, _log_sig=SimpleNamespace(emit=lambda _t: None),
                       _wake_dl_sig=SimpleNamespace(emit=lambda *a: fins.append(a)))
        for _ in range(2):
            Janela._toggle_wake_word(falsa)
        with mock.patch.object(palavra, "instalar", return_value=(True, "pronta")) as instalar:
            for rodar in esperando:
                rodar()
        self.assertEqual((instalar.call_count, pedidos, fins), (1, [True], [(True, "pronta")]))

    def test_instalacao_que_falha(self):
        fins, controles = [], []
        falsa = janela(_wake_state=lambda: {"ready": False, "enabled": False, "awake": True},
                       on_wake_toggle=mock.Mock(), _enviar_controles=lambda: controles.append(1),
                       _wake_dl_sig=SimpleNamespace(emit=lambda *a: fins.append(a)))
        with mock.patch.object(palavra, "instalar", side_effect=OSError("disco cheio")):
            Janela._toggle_wake_word(falsa)
        falsa.on_wake_toggle.assert_not_called()
        self.assertEqual(fins, [(False, "disco cheio")])
        Janela._on_wake_install_done(falsa, *fins[0])
        self.assertFalse(falsa._baixando_wake)
        self.assertRegex(falsa._log[0], r"^ERR: .*disco cheio")
        self.assertEqual(controles, [1])

    def test_dormir_ou_acordar_pelo_botao(self):
        falsa = janela(on_wake_manual=mock.Mock(side_effect=RuntimeError("sem sessão")), controles=lambda: "estado real")
        self.assertEqual(Janela._acao_controle(falsa, {"nome": "wake_manual"}), "estado real")
        falsa.on_wake_manual.assert_called_once_with()


class FolhaInicial(ComPreferencias):
    def salvar(self, **pedido):
        self.estados = []
        self.falsa = com_metodos(janela(_ready=False, _apply_state=self.estados.append,
                                        _titulo_da_persona=lambda: None), "_dar_nome")
        return Janela._acao_setup_salvar(self.falsa, pedido)

    def test_chave_vazia_ou_curta_e_recusada(self):
        for chave, frase in (("  ", "Cole a chave"), (None, "Cole a chave"), ("x" * 15, "incompleta")):
            with self.assertRaisesRegex(ValueError, frase):
                self.salvar(chave=chave, so="mac")
            self.assertFalse(self.falsa._ready)
            self.assertFalse((self.pasta / "chaves.json").exists())
            self.assertFalse((self.pasta / "ajustes.json").exists())

    def test_chave_boa(self):
        preferencias.gravar(assistant_name="Vega")
        with mock.patch.object(ajustes, "salvar"), \
                mock.patch.object(preferencias, "gravar", wraps=preferencias.gravar) as gravar:
            self.assertTrue(self.salvar(chave=f" {CHAVE} ", so="linux"))
        gravar.assert_called_once_with(gemini_api_key=CHAVE, os_system="linux")
        self.assertTrue(self.falsa._ready)
        self.assertEqual(self.estados, ["LISTENING"])
        self.assertEqual((self.falsa._assistant_name, self.falsa._log.nome_jarvis_lc), ("Vega", "vega"))
        self.assertIn("Vega no ar", self.falsa._log[-1])
        self.assertTrue(preferencias.configurado())

    def test_ganha_da_chave_que_o_painel_ja_tinha(self):
        ajustes.salvar({"chaves": {"google": "velha-1234567890-abcdef"}})
        self.salvar(chave=CHAVE)
        self.assertEqual(self.no_painel()["chaves"]["google"], CHAVE)
        self.assertEqual(preferencias.chave_gemini(), CHAVE)
        ajustes.salvar({"tema": "escuro"})      # o painel grava outra coisa depois: a chave nova continua valendo
        self.assertEqual(preferencias.chave_gemini(), CHAVE)

    def test_chave_da_vertex(self):
        ajustes.salvar({"chaves": {"google": CHAVE}})
        self.salvar(chave=CHAVE_VERTEX)
        chaves = self.no_painel()["chaves"]
        self.assertEqual((chaves["vertex"], chaves["google"]), (CHAVE_VERTEX, ""))
        self.assertEqual(preferencias.chave_gemini(), CHAVE_VERTEX)

    def test_avisa_quando_a_voz_usa_outra_chave(self):
        ajustes.salvar({"chaves": {"vertex": CHAVE_VERTEX}, "escolha": {"voz_modelo": "vertex:gemini-live"}})
        self.salvar(chave=CHAVE)
        self.assertTrue(self.falsa._ready)
        self.assertIn("Vertex", self.falsa._log[-1])
        self.assertNotIn(CHAVE, " ".join(self.falsa._log))

    def test_sem_o_sistema_vale_o_detectado(self):
        for so in (None, "", "amiga"):
            with mock.patch.multiple(hud.plataforma, WINDOWS=False, MAC=True, LINUX=False):
                self.salvar(chave=CHAVE, so=so)
            self.assertEqual(self.guardado()["os_system"], "mac")

    def test_disco_que_recusa_deixa_a_folha_aberta(self):
        with mock.patch.object(preferencias, "gravar", side_effect=PermissionError("negado")):
            with self.assertRaisesRegex(RuntimeError, "Não consegui guardar a chave"):
                self.salvar(chave=CHAVE)
        self.assertFalse(self.falsa._ready)
        self.assertEqual(self.estados, [])


class Identidade(ComPreferencias):
    def salvar(self, **pedido):
        self.falsa = com_metodos(janela(on_voice_change=mock.Mock(), _titulo_da_persona=lambda: None,
                                        config_web=lambda: {"nome": self.falsa._assistant_name}), "_dar_nome")
        return Janela._acao_identidade_salvar(self.falsa, pedido)

    def test_guarda_tudo_e_avisa_a_voz(self):
        self.assertEqual(self.salvar(nome="Vega", usuario=" Ana ", voz="Kore", acento="#12AB34"), {"nome": "Vega"})
        self.assertEqual((preferencias.nome_assistente(), preferencias.nome_usuario(), preferencias.voz(),
                          preferencias.obter("ui_color")), ("Vega", "Ana", "Kore", "#12ab34"))
        self.falsa.on_voice_change.assert_called_once_with()

    def test_mesma_voz_e_valores_ruins(self):
        preferencias.definir_voz("Puck")
        for voz in ("Puck", "Inventada", None):
            self.salvar(nome="", voz=voz, acento="vermelho")
            self.falsa.on_voice_change.assert_not_called()
        self.assertEqual(preferencias.voz(), "Puck")
        self.assertIsNone(preferencias.obter("ui_color"))
        self.assertEqual(preferencias.nome_assistente().upper(), "JARVIS")

    def test_a_cor_estranha_vira_a_padrao(self):
        for cor in (None, 7, "", "#58dce8", "azul", "#12", ["#112233"]):
            self.assertEqual(hud._acento(cor), hud.tema.ACENTO, cor)
        self.assertRegex(hud._acento("#0800FF"), r"^#[0-9a-f]{6}$")


class FolhasDeAjuste(ComPreferencias):
    def test_extensao_liga_e_desliga(self):
        nome = "mercado"
        antes = preferencias.extensao_ligada(nome)
        for esperado in (not antes, antes):
            self.assertEqual(Janela._acao_plugin_alternar(janela(), {"nome": nome}), {"nome": nome, "ligado": esperado})
            self.assertEqual(preferencias.extensao_ligada(nome), esperado)

    def test_plugins_sem_a_voz(self):
        self.assertEqual(Janela._acao_plugins(janela(), {}), [])
        self.assertEqual(Janela._acao_ajustes_plugins(janela(), {}), [])

    def test_ajustes_da_extensao(self):
        secao = {"namespace": "mercado", "title": "Mercado", "values": {"cep": "01310"},
                 "fields": [{"key": "cep"}, {"key": "loja", "default": "centro"}]}
        falsa = janela(get_plugin_settings=lambda: [secao])
        tela = Janela._acao_ajustes_plugins(falsa, {})[0]
        self.assertEqual((tela["ns"], tela["valores"]), ("mercado", {"cep": "01310", "loja": "centro"}))
        Janela._acao_ajustes_plugins_salvar(falsa, {"ns": "mercado", "valores": {"loja": "sul"}})
        self.assertEqual(preferencias.ajustes_extensao("mercado")["loja"], "sul")

    def test_aparelhos_de_som(self):
        falsa = janela(on_audio_device_change=mock.Mock())
        self.assertEqual(Janela._acao_audio_aplicar(falsa, {"entrada": "Microfone USB", "saida": "Fone"}), {"mudou": True})
        self.assertEqual((preferencias.microfone(), preferencias.alto_falante()), ("Microfone USB", "Fone"))
        self.assertEqual(Janela._acao_audio_aplicar(falsa, {"entrada": "Microfone USB", "saida": "Fone"}), {"mudou": False})
        falsa.on_audio_device_change.assert_called_once_with()

    def test_lista_de_aparelhos(self):
        with mock.patch.object(hud.dispositivos, "listar", side_effect=lambda tipo: [tipo]):
            dados = Janela._acao_audio(janela(), {})
        self.assertEqual((dados["entradas"], dados["saidas"]), (["input"], ["output"]))
        self.assertEqual(dados["padrao"], hud.dispositivos.PADRAO_DO_SISTEMA)

    def test_segurar_para_falar(self):
        montados = []
        falsa = janela(on_push_to_talk=lambda liga: "window" if liga else "off", _apply_ptt_shortcut=montados.append)
        Janela._toggle_ptt(falsa)
        self.assertEqual((preferencias.segurar_para_falar(), montados), (True, [True]))
        Janela._toggle_ptt(falsa)
        self.assertEqual((preferencias.segurar_para_falar(), montados), (False, [True, False]))

    def test_segurar_para_falar_que_a_voz_recusa(self):
        montados = []
        falsa = janela(on_push_to_talk=mock.Mock(side_effect=RuntimeError("sem permissão")),
                       _apply_ptt_shortcut=montados.append)
        Janela._toggle_ptt(falsa)
        self.assertEqual((preferencias.segurar_para_falar(), montados), (False, [False]))
        self.assertRegex(falsa._log[0], r"^ERR: .*sem permissão")

    def test_acesso_remoto(self):
        with self.assertRaisesRegex(RuntimeError, "não está rodando"):
            Janela._gerar_remoto(janela())
        with self.assertRaisesRegex(RuntimeError, "gerar a chave"):
            Janela._gerar_remoto(janela(on_remote_clicked=lambda: None))
        falsa = janela(on_remote_clicked=lambda: ("http://10.0.0.2", "segredo-1", "http://10.0.0.2/a", "10.0.0.2"))
        self.assertEqual(Janela._gerar_remoto(falsa)["chave"], "segredo-1")
        self.assertNotIn("segredo-1", " ".join(falsa._log))


class Confirmacao(unittest.TestCase):
    def test_o_pedido_traz_a_janela_para_a_frente(self):
        frente = []
        falsa = janela(_abrir_pela_voz=lambda: frente.append(1))
        Janela._show_confirm_banner(falsa, "Desligar?", "Fecha tudo")
        self.assertEqual(falsa.mandadas, [{"tipo": "alerta", "titulo": "Desligar?", "detalhe": "Fecha tudo"}])
        self.assertEqual(frente, [1])

    def test_so_o_sim_de_verdade_confirma(self):
        for resposta, esperado in ((True, True), (False, False), ("true", False), (1, False), (None, False)):
            falsa = com_metodos(janela(_confirmacao={"titulo": "x", "detalhe": ""}), "_hide_confirm_banner")
            with mock.patch.object(hud.confirmacao, "responder") as responder:
                Janela._acao_confirmar(falsa, {"sim": resposta})
            responder.assert_called_once_with(esperado)
            self.assertEqual(falsa.mandadas, [{"tipo": "alerta_fechar"}])

    def test_acao_que_falha_vai_para_o_registro(self):
        falsa = com_metodos(janela(), "_hide_confirm_banner")
        with mock.patch.object(hud.confirmacao, "responder", side_effect=RuntimeError("recusado")):
            self.assertTrue(Janela._acao_confirmar(falsa, {"sim": True}))
        self.assertRegex(falsa._log[0], r"^ERR: .*recusado")


class Quiz(SemEspera):
    PERGUNTAS = [{"question": "Capital da França?", "answer": "Paris", "options": ["Paris", "Roma"], "note": "Sena"},
                 {"question": "Quem escreveu Dom Casmurro?", "answer": "Machado de Assis"}]

    def abrir(self, corretor=None, perguntas=None):
        self.ditos = []
        self.falsa = com_metodos(janela(on_text_command=self.ditos.append), "_desenhar_quiz", "_hide_quiz")
        Janela._show_quiz(self.falsa, "Geral", self.PERGUNTAS if perguntas is None else perguntas, corretor)

    def test_uma_rodada_inteira(self):
        self.abrir(lambda pergunta, dada: dada == pergunta["answer"])
        tela = self.falsa.mandadas[-1]["dados"]
        self.assertEqual((tela["i"], tela["total"], tela["opcoes"], tela["respondida"]), (0, 2, ["Paris", "Roma"], False))
        primeira = Janela._acao_quiz_responder(self.falsa, {"resposta": "Paris"})
        self.assertEqual(primeira, {"correto": True, "esperado": "Paris", "nota": "Sena", "ultima": False})
        self.assertIsNone(Janela._acao_quiz_responder(self.falsa, {"resposta": "Roma"}))
        self.assertEqual(Janela._acao_quiz_proxima(self.falsa, {}), {"fim": False})
        self.assertEqual(self.falsa.mandadas[-1]["dados"]["opcoes"], [])
        self.assertTrue(Janela._acao_quiz_responder(self.falsa, {"resposta": "Bandeira"})["ultima"])
        self.assertEqual(Janela._acao_quiz_proxima(self.falsa, {}), {"fim": True})
        self.assertIsNone(self.falsa._quiz)
        self.assertEqual(self.falsa.mandadas[-1], {"tipo": "quiz_fechar"})
        recado, = self.ditos
        self.assertTrue(recado.startswith("[QUIZ_DONE]"))
        self.assertIn("1 de 2", recado)
        self.assertEqual(len(re.findall(r"^\d\) ", recado, re.MULTILINE)), 2)
        self.assertNotIn("Roma", recado)
        self.assertIsNone(Janela._acao_quiz_proxima(self.falsa, {}))

    def test_sem_nota_o_modelo_corrige(self):
        for corretor in (None, lambda *_: None, mock.Mock(side_effect=RuntimeError)):
            self.abrir(corretor, self.PERGUNTAS[1:])
            self.assertIsNone(Janela._acao_quiz_responder(self.falsa, {"resposta": "Machado"})["correto"])
            Janela._acao_quiz_proxima(self.falsa, {})
            self.assertIn("sem nota: 1", self.ditos[0])
            self.assertIn("SEM NOTA", self.ditos[0])

    def test_perguntas_ruins_nao_abrem_nada(self):
        for perguntas in ([], None, ["texto"]):
            falsa = janela()
            Janela._show_quiz(falsa, "x", perguntas)
            self.assertIsNone(falsa._quiz)
            self.assertEqual(falsa.mandadas, [])


class ArquivoEntregue(SemEspera):
    def test_o_jarvis_fica_sabendo(self):
        nota = self.pasta / "contas de luz.PDF"
        nota.write_bytes(b"x" * 2048)
        ditos = []
        falsa = janela(_drop_zone=hud._ArquivoAtual(), on_text_command=ditos.append)
        Janela._on_file_selected(falsa, str(nota))
        self.assertEqual(falsa._drop_zone.current_file(), str(nota))
        self.assertEqual(falsa.mandadas, [{"tipo": "arquivo", "nome": nota.name, "tamanho": "2.0 KB", "extensao": "pdf"}])
        self.assertTrue(ditos[0].startswith("[FILE_UPLOADED]"))
        for parte in (str(nota), nota.name, "pdf", "2.0 KB"):
            self.assertIn(parte, ditos[0])

    def test_arquivo_que_sumiu(self):
        falsa = janela(_drop_zone=hud._ArquivoAtual(), on_text_command=self.fail)
        Janela._on_file_selected(falsa, str(self.pasta / "sumiu.txt"))
        self.assertIsNone(falsa._drop_zone.current_file())
        self.assertRegex(falsa._log[0], r"^ERR: .*sumiu.txt")


class Sinal:
    def __init__(self):
        self.emitidos = []

    def emit(self, *valores):
        self.emitidos.append(valores)


class JanelaDeSinais:
    """Uma janela em que todo `_..._sig` existe e só anota o que recebeu."""

    _ready = True

    def __getattr__(self, nome):
        if not nome.endswith("_sig"):
            raise AttributeError(nome)
        sinal = self.__dict__[nome] = Sinal()
        return sinal


class Fachada(unittest.TestCase):
    def setUp(self):
        self.ui = hud.JarvisUI.__new__(hud.JarvisUI)
        self.win = self.ui._win = JanelaDeSinais()

    def test_textos_cortados(self):
        self.ui.show_confirm("a" * 500, "b" * 500)
        self.ui.show_content("t" * 100, "c" * 5000)
        self.assertEqual([len(v) for v in self.win._confirm_sig.emitidos[0]], [120, 300])
        self.assertEqual([len(v) for v in self.win._content_sig.emitidos[0]], [48, 4000])

    def test_nulos_viram_vazio(self):
        self.ui.show_confirm(None, None)
        self.ui.show_content(None, None)
        self.ui.show_review("t", None, None)
        self.ui.show_quiz(None, None)
        self.ui.show_camera_frame(None)
        self.ui.show_video(None, None, audio_source=None, start_ms=None)
        self.assertEqual(self.win._confirm_sig.emitidos, [("", "")])
        self.assertEqual(self.win._content_sig.emitidos, [("", "")])
        self.assertEqual(self.win._review_sig.emitidos, [("t", "", [], [])])
        self.assertEqual(self.win._quiz_sig.emitidos, [("", [], None)])
        self.assertEqual(self.win._camera_sig.emitidos, [(b"",)])
        self.assertEqual(self.win._video_open_sig.emitidos, [("", "", True, "")])

    def test_so_pedem(self):
        for pedir, sinal, valores in (
                (lambda: self.ui.set_state("THINKING"), "_estado_sig", ("THINKING",)),
                (self.ui.hide_confirm, "_confirm_hide_sig", ()), (self.ui.hide_quiz, "_quiz_hide_sig", ()),
                (lambda: self.ui.pause_video(False), "_video_pause_sig", (False,)),
                (lambda: self.ui.set_video_muted(True), "_video_mudo_sig", (True,)),
                (lambda: self.ui.usar_tecla_na_janela(1), "_tecla_sig", (True,)),
                (lambda: setattr(self.ui, "muted", 1), "_mic_sig", (True,))):
            pedir()
            self.assertEqual(getattr(self.win, sinal).emitidos, [valores], sinal)

    def test_o_registro_sobrevive_ao_diario(self):
        with mock.patch("jarvis.diario.anotar", side_effect=OSError) as anotar:
            self.ui.write_log("You: oi")
            self.ui.write_log(None)
        self.assertEqual(anotar.call_args_list, [mock.call("You: oi"), mock.call("")])
        self.assertEqual(self.win._log_sig.emitidos, [("You: oi",), ("",)])

    def test_chave_recusada_segura_a_voz_ate_a_nova(self):
        self.ui.prompt_reconfig()
        self.assertFalse(self.win._ready)
        self.assertEqual(self.win._reconfig_sig.emitidos, [()])
        voz = threading.Thread(target=self.ui.wait_for_api_key, daemon=True)
        voz.start()
        voz.join(0.15)
        self.assertTrue(voz.is_alive())
        self.win._ready = True
        voz.join(2)
        self.assertFalse(voz.is_alive())

    def test_ganchos_e_atributos_que_ela_nao_conhece(self):
        def funcao():
            return 1
        for gancho in hud._GANCHOS:
            setattr(self.ui, gancho, funcao)
            self.assertIs(getattr(self.win, gancho), funcao)
            self.assertIs(getattr(self.ui, gancho), funcao)
        self.ui.request_say = funcao
        self.assertIs(self.ui.request_say, funcao)
        self.assertFalse(hasattr(self.win, "request_say"))


class Texto(unittest.TestCase):
    def test_a_etiqueta_de_cada_linha(self):
        registro = hud._Registro(SimpleNamespace(mandar_seguro=lambda _m: None), "Vega")
        for texto, tag in (("You: oi", "voce"), ("Vega: olá", "jarvis"), ("FILE: a.pdf", "arquivo"),
                           ("ERR: falhou", "erro"), ("SYS: no ar", "sistema")):
            registro.append_log(texto)
            self.assertEqual(registro.historico()[-1]["tag"], tag, texto)

    def test_nada_do_nome_antigo(self):
        for modulo in ("hud.py", "sistema.py"):
            texto = Path(hud.__file__).with_name(modulo).read_text(encoding="utf-8")
            self.assertNotRegex(texto, r"(?i)\bmark\s+[lx]")
            self.assertNotRegex(texto, r"\bfrom (core|memory|actions)\b")


if __name__ == "__main__":
    unittest.main()
