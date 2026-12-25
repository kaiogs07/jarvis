"""Preferências da voz (jarvis/nucleo/preferencias.py) e quem passa por elas: ajustes.py e configuracao.py.

Tudo em pasta temporária e com chaves de mentira; dados/ de verdade nunca é tocado.
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from jarvis import ajustes, configuracao
from jarvis.arquivo import Ilegivel, gravar_json
from jarvis.nucleo import preferencias

CHAVE = "x" * 20
RITMO_PADRAO = {"enabled": False, "silence_ms": 550, "prefix_ms": 150,
                "end_sensitivity": "high", "start_sensitivity": "default"}


class ComPasta(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.novo = self.pasta / "dados" / "chaves.json"
        self.antigo = self.pasta / "antigo" / "api_keys.json"
        self.ao_lado = self.novo.with_name("chaves.json.corrompido")
        self.console = io.StringIO()
        saida = contextlib.redirect_stdout(self.console)
        saida.__enter__()
        self.addCleanup(saida.__exit__, None, None, None)
        for nome, caminho in (("CHAVES", self.novo), ("CHAVES_LEGADAS", self.antigo)):
            troca = mock.patch.object(configuracao, nome, caminho)
            troca.start()
            self.addCleanup(troca.stop)

    def escrever(self, conteudo, caminho: Path | None = None, modo: int = 0o644) -> bytes:
        """Grava como alguém editando à mão: texto sai igual, o resto vira JSON."""
        caminho = caminho or self.novo
        caminho.parent.mkdir(parents=True, exist_ok=True)
        texto = conteudo if isinstance(conteudo, str) else json.dumps(conteudo)
        caminho.write_text(texto, encoding="utf-8")
        caminho.chmod(modo)
        return caminho.read_bytes()

    def no_disco(self) -> dict:
        return json.loads(self.novo.read_text(encoding="utf-8"))

    def avisos(self) -> list[str]:
        return self.console.getvalue().splitlines()


class Leitura(ComPasta):
    def test_sem_arquivo_valem_os_padroes_e_nada_e_criado(self):
        self.assertEqual(preferencias.ler(), {})
        self.assertFalse(preferencias.configurado())
        self.assertEqual(preferencias.chave_gemini(), "")
        self.assertEqual(preferencias.nome_assistente(), "JARVIS")
        self.assertEqual(preferencias.nome_usuario(), "")
        self.assertEqual(preferencias.voz(), "Charon")
        self.assertIs(preferencias.briefing_ligado(), True)
        self.assertIs(preferencias.audio_proativo(), True)
        self.assertIs(preferencias.palavra_ligada(), False)
        self.assertIs(preferencias.segurar_para_falar(), False)
        self.assertIs(preferencias.pensamento_ligado(), False)
        self.assertEqual(preferencias.resolucao_midia(), "medium")
        self.assertEqual(preferencias.ritmo_da_conversa(), RITMO_PADRAO)
        self.assertEqual((preferencias.microfone(), preferencias.alto_falante()), ("", ""))
        self.assertEqual(list(self.pasta.iterdir()), [])
        self.assertEqual(self.avisos(), [])

    def test_o_que_sai_e_copia(self):
        self.escrever({"futuro": {"a": [1]}})
        preferencias.ler()["futuro"]["a"].append(2)
        self.assertEqual(preferencias.ler(), {"futuro": {"a": [1]}})

    def test_mudanca_feita_por_fora_aparece_na_hora(self):
        self.escrever({"voice_name": "Kore"})
        self.assertEqual(preferencias.voz(), "Kore")
        self.escrever({"voice_name": "Puck"})
        self.assertEqual(preferencias.voz(), "Puck")

    def test_obter_entrega_o_valor_cru(self):
        self.escrever({"ui_color": 5, "vazio": None})
        self.assertEqual(preferencias.obter("ui_color"), 5)
        self.assertEqual(preferencias.obter("vazio", "x"), "x")
        self.assertIsNone(preferencias.obter("nao_existe"))

    def test_nome_em_branco_volta_ao_padrao(self):
        self.escrever({"assistant_name": "   "})
        self.assertEqual(preferencias.nome_assistente(), "JARVIS")
        self.assertEqual(preferencias.nome_usuario(), "")

    def test_booleanos_escritos_a_mao(self):
        for valor, esperado in (("false", False), (0, False), ("talvez", True), (None, True), (" NÃO ", False),
                                ("", False), ("Sim", True), (2, True), ([], True)):
            with self.subTest(valor=valor):
                self.escrever({"proactive_audio": valor})
                self.assertIs(preferencias.audio_proativo(), esperado)

    def test_tipo_errado_vale_como_ausente(self):
        self.escrever({"input_device": 5, "gemini_api_key": 12345678901234567, "user_name": ["Ana"],
                       "media_resolution": {}, "wake_word_enabled": {}})
        self.assertEqual(preferencias.microfone(), "")
        self.assertEqual(preferencias.chave_gemini(), "")
        self.assertFalse(preferencias.configurado())
        self.assertEqual(preferencias.nome_usuario(), "")
        self.assertEqual(preferencias.resolucao_midia(), "medium")
        self.assertIs(preferencias.palavra_ligada(), False)

    def test_voz_guardada_fora_da_lista(self):
        for valor, esperado in (("Robô", "Charon"), (" Kore ", "Kore"), (["Kore"], "Charon"), ("kore", "Charon")):
            with self.subTest(valor=valor):
                antes = self.escrever({"voice_name": valor})
                self.assertEqual(preferencias.voz(), esperado)
                self.assertEqual(self.novo.read_bytes(), antes)


class Gravacao(ComPasta):
    def test_chave_sem_espacos_nas_pontas(self):
        preferencias.salvar_chave("  " + CHAVE + "\n")
        self.assertEqual(preferencias.chave_gemini(), CHAVE)
        self.assertTrue(preferencias.configurado())

    def test_chave_vazia_nao_apaga_a_que_existe(self):
        preferencias.salvar_chave(CHAVE)
        for vazia in ("   ", "", None):
            with self.assertRaisesRegex(ValueError, "chave"):
                preferencias.salvar_chave(vazia)
        self.assertEqual(preferencias.chave_gemini(), CHAVE)

    def test_configurado_olha_so_o_tamanho_da_chave(self):
        for tamanho, esperado in ((15, False), (16, True)):
            self.escrever({"gemini_api_key": "x" * tamanho})
            self.assertIs(preferencias.configurado(), esperado)

    def test_campo_desconhecido_sobrevive(self):
        self.escrever({"futuro": {"a": [1]}})
        preferencias.definir_voz("Kore")
        self.assertEqual(self.no_disco(), {"futuro": {"a": [1]}, "voice_name": "Kore"})

    def test_voz_desconhecida_grava_a_padrao(self):
        for nome in ("Robô", "", None):
            preferencias.definir_voz("Kore")
            preferencias.definir_voz(nome)
            self.assertEqual(self.no_disco()["voice_name"], "Charon")

    def test_varios_campos_numa_gravacao_so(self):
        with mock.patch.object(preferencias, "gravar_json", wraps=gravar_json) as grava:
            preferencias.gravar(assistant_name="Zé", user_name="Ana", ui_color="#aabbcc")
        self.assertEqual(grava.call_count, 1)
        self.assertEqual((preferencias.nome_assistente(), preferencias.nome_usuario()), ("Zé", "Ana"))
        self.assertIn("Zé", self.novo.read_text(encoding="utf-8"))

    def test_sem_mudanca_nao_regrava(self):
        self.escrever({"voice_name": "Kore", "wake_word_enabled": 1})
        with mock.patch.object(preferencias, "gravar_json", wraps=gravar_json) as grava:
            preferencias.gravar()
            preferencias.definir_voz("Kore")
            self.assertEqual(grava.call_count, 0)
            preferencias.definir_palavra(True)   # 1 vira true de verdade
        self.assertIs(self.no_disco()["wake_word_enabled"], True)

    def test_valor_que_o_json_nao_representa(self):
        antes = self.escrever({"gemini_api_key": CHAVE})
        with self.assertRaises(TypeError):
            preferencias.gravar(x=object())
        self.assertEqual(self.novo.read_bytes(), antes)
        self.assertEqual([p.name for p in self.novo.parent.iterdir()], ["chaves.json"])

    def test_nulo_vale_como_ausente(self):
        preferencias.gravar(voice_name=None)
        self.assertIsNone(self.no_disco()["voice_name"])
        self.assertEqual(preferencias.voz(), "Charon")

    def test_interruptores_gravam_booleano_de_verdade(self):
        pares = ((preferencias.definir_palavra, preferencias.palavra_ligada, "wake_word_enabled"),
                 (preferencias.definir_segurar_para_falar, preferencias.segurar_para_falar, "push_to_talk_enabled"),
                 (preferencias.definir_briefing, preferencias.briefing_ligado, "morning_brief_enabled"),
                 (preferencias.definir_pensamento, preferencias.pensamento_ligado, "thinking_enabled"),
                 (preferencias.definir_audio_proativo, preferencias.audio_proativo, "proactive_audio"))
        for definir, consultar, campo in pares:
            for enviado, esperado in ((True, True), (False, False), (1, True), ("false", False)):
                with self.subTest(campo=campo, enviado=enviado):
                    definir(enviado)
                    self.assertIs(consultar(), esperado)
                    self.assertIs(self.no_disco()[campo], esperado)

    def test_resolucao(self):
        preferencias.definir_resolucao_midia(" HIGH ")
        self.assertEqual(self.no_disco()["media_resolution"], "high")
        preferencias.definir_resolucao_midia("ultra")
        self.assertEqual(preferencias.resolucao_midia(), "medium")

    def test_aparelhos_pelo_nome(self):
        for definir, consultar in ((preferencias.definir_microfone, preferencias.microfone),
                                   (preferencias.definir_alto_falante, preferencias.alto_falante)):
            definir("  Fone USB – Nina ")
            self.assertEqual(consultar(), "Fone USB – Nina")
            definir(3)
            self.assertEqual(consultar(), "")
            definir(None)
            self.assertEqual(consultar(), "")

    @unittest.skipIf(os.name == "nt", "permissão de arquivo é do Mac e do Linux")
    def test_so_o_dono_le_o_arquivo(self):
        for gravar in (lambda: preferencias.salvar_chave(CHAVE), lambda: preferencias.definir_voz("Kore"),
                       lambda: preferencias.gravar_ajustes_extensao("casa", {"senha": "s"}),
                       lambda: preferencias.definir_ritmo_da_conversa({"enabled": True})):
            if self.novo.exists():
                self.novo.chmod(0o644)
            gravar()
            self.assertEqual(self.novo.stat().st_mode & 0o777, 0o600)

    def test_disco_recusa_e_quem_chamou_fica_sabendo(self):
        preferencias.definir_voz("Kore")
        with mock.patch.object(preferencias, "gravar_json", side_effect=OSError("disco cheio")):
            with self.assertRaises(OSError):
                preferencias.definir_voz("Puck")
        self.assertEqual(preferencias.voz(), "Kore")


class Ritmo(ComPasta):
    def test_guardado_errado_da_os_padroes(self):
        for valor in ([], "x", 3, {}, None):
            self.escrever({"turn_tuning": valor})
            self.assertEqual(preferencias.ritmo_da_conversa(), RITMO_PADRAO)

    def test_tempos_presos_na_faixa(self):
        for bruto, esperado in (("50", 200), ("99999", 3000), ('"700"', 700), ("true", 550), ('"abc"', 550),
                                ("Infinity", 550), ("NaN", 550), ("812.9", 812), ("[]", 550)):
            with self.subTest(bruto=bruto):
                self.escrever('{"turn_tuning": {"silence_ms": %s}}' % bruto)
                self.assertEqual(preferencias.ritmo_da_conversa()["silence_ms"], esperado)
        self.escrever({"turn_tuning": {"prefix_ms": -5}})
        self.assertEqual(preferencias.ritmo_da_conversa()["prefix_ms"], 0)

    def test_sensibilidades(self):
        self.escrever({"turn_tuning": {"end_sensitivity": "LOW", "start_sensitivity": "forte"}})
        ritmo = preferencias.ritmo_da_conversa()
        self.assertEqual((ritmo["end_sensitivity"], ritmo["start_sensitivity"]), ("low", "default"))

    def test_definir_mistura(self):
        self.escrever({"turn_tuning": {"enabled": True, "nota": "minha"}})
        preferencias.definir_ritmo_da_conversa({"silence_ms": 10, "inventado": 1})
        self.assertEqual(self.no_disco()["turn_tuning"], {"enabled": True, "nota": "minha", "silence_ms": 200})

    def test_definir_com_outra_coisa_nao_muda_nada(self):
        antes = self.escrever({"turn_tuning": {"enabled": True}})
        for valor in (None, [], "x", {"inventado": 1}):
            preferencias.definir_ritmo_da_conversa(valor)
        self.assertEqual(self.novo.read_bytes(), antes)


class Extensoes(ComPasta):
    def test_nova_nasce_ligada_e_desliga_sozinha(self):
        self.assertTrue(preferencias.extensao_ligada("nova"))
        preferencias.ligar_extensao("nova", False)
        self.assertFalse(preferencias.extensao_ligada("nova"))
        self.assertTrue(preferencias.extensao_ligada("outra"))
        preferencias.ligar_extensao("nova", True)
        self.assertTrue(preferencias.extensao_ligada("nova"))

    def test_campos_com_tipo_errado(self):
        self.escrever({"plugins_enabled": None, "plugin_config": [], "user_name": "Ana"})
        self.assertTrue(preferencias.extensao_ligada("nova"))
        self.assertEqual(preferencias.ajustes_extensao("casa"), {})
        preferencias.ligar_extensao("nova", False)
        preferencias.gravar_ajustes_extensao("casa", {"a": 1})
        self.assertEqual(self.no_disco(), {"plugins_enabled": {"nova": False}, "plugin_config": {"casa": {"a": 1}},
                                           "user_name": "Ana"})

    def test_ajustes_somam_no_mesmo_espaco(self):
        preferencias.gravar_ajustes_extensao("luz", {"sala": True})
        preferencias.gravar_ajustes_extensao("casa", {"a": 1})
        preferencias.gravar_ajustes_extensao("casa", {"b": {"c": [2]}})
        guardado = preferencias.ajustes_extensao("casa")
        self.assertEqual(guardado, {"a": 1, "b": {"c": [2]}})
        guardado["b"]["c"].append(3)
        self.assertEqual(preferencias.ajustes_extensao("casa")["b"], {"c": [2]})
        self.assertEqual(preferencias.ajustes_extensao("luz"), {"sala": True})

    def test_pedido_sem_nome_ou_sem_valores(self):
        antes = self.escrever({"plugins_enabled": {"a": True}})
        for pedido in (lambda: preferencias.ligar_extensao("", True), lambda: preferencias.ligar_extensao("  ", True),
                       lambda: preferencias.gravar_ajustes_extensao("", {"a": 1}),
                       lambda: preferencias.gravar_ajustes_extensao("casa", [1])):
            with self.assertRaises(ValueError):
                pedido()
        self.assertEqual(self.novo.read_bytes(), antes)


class ArquivoQuebrado(ComPasta):
    CORTADO = '{"gemini_api_key": "segredo-que-nao-pode-vazar", "voice_'

    def setUp(self):
        super().setUp()
        dormir = mock.patch("time.sleep")
        self.dormir = dormir.start()
        self.addCleanup(dormir.stop)

    def test_consultas_dao_o_padrao_e_insistem_uma_vez_so(self):
        antes = self.escrever(self.CORTADO)
        self.assertEqual(preferencias.ler(), {})
        esperas = self.dormir.call_count
        self.assertGreater(esperas, 0)
        self.assertEqual(preferencias.voz(), "Charon")
        self.assertFalse(preferencias.configurado())
        self.assertEqual(self.dormir.call_count, esperas)
        self.assertEqual(self.novo.read_bytes(), antes)
        self.assertEqual(len(self.avisos()), 1)
        self.assertIn("chaves.json", self.avisos()[0])
        self.assertNotIn("segredo", self.console.getvalue())

    def test_consertado_a_mao_volta_a_valer(self):
        self.escrever(self.CORTADO)
        self.assertEqual(preferencias.voz(), "Charon")
        self.escrever({"voice_name": "Puck"})
        self.assertEqual(preferencias.voz(), "Puck")

    def test_leitor_que_solta_o_arquivo_depois(self):
        # Antivírus segurando o arquivo além da insistência: o conteúdo é bom e não muda, só a leitura falhava.
        self.escrever({"gemini_api_key": CHAVE})
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("em uso")):
            self.assertFalse(preferencias.configurado())
        self.assertTrue(preferencias.configurado())

    def test_trocado_durante_a_leitura_vale_o_novo(self):
        self.escrever(self.CORTADO)

        def ler(_caminho):
            if self.novo.read_text(encoding="utf-8") == self.CORTADO:
                self.escrever({"voice_name": "Puck"})   # alguém gravou bem no fim da insistência
                raise Ilegivel("cortado")
            return self.no_disco()
        with mock.patch.object(preferencias, "ler_json", side_effect=ler):
            self.assertEqual(preferencias.voz(), "Puck")
        self.assertEqual(self.avisos(), [])

    def test_raiz_que_nao_e_objeto(self):
        for conteudo in ("[1, 2]", "null", '"texto"', ""):
            with self.subTest(conteudo=conteudo):
                self.escrever(conteudo)
                self.assertEqual(preferencias.ler(), {})
                self.assertEqual(preferencias.nome_assistente(), "JARVIS")
                preferencias.definir_voz("Puck")
                self.assertEqual(self.no_disco(), {"voice_name": "Puck"})
                self.assertEqual(self.ao_lado.read_text(encoding="utf-8"), conteudo)

    def test_gravar_guarda_o_quebrado_ao_lado(self):
        self.escrever(self.CORTADO)
        preferencias.definir_voz("Puck")
        self.assertEqual(self.ao_lado.read_text(encoding="utf-8"), self.CORTADO)
        self.assertEqual(self.no_disco(), {"voice_name": "Puck"})
        if os.name != "nt":
            self.assertEqual(self.ao_lado.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("segredo", self.console.getvalue())

    def test_gravar_parte_do_antigo_quando_ele_abre(self):
        self.escrever(self.CORTADO)
        self.escrever({"gemini_api_key": CHAVE, "plugins_enabled": {"a": False}}, self.antigo)
        preferencias.definir_voz("Puck")
        preferencias.ligar_extensao("b", False)
        self.assertEqual(self.no_disco(), {"gemini_api_key": CHAVE, "voice_name": "Puck",
                                           "plugins_enabled": {"a": False, "b": False}})

    def test_mudanca_de_dentro_tambem_parte_do_antigo(self):
        self.escrever(self.CORTADO)
        self.escrever({"plugins_enabled": {"a": False}}, self.antigo)
        preferencias.ligar_extensao("b", False)
        self.assertEqual(self.no_disco()["plugins_enabled"], {"a": False, "b": False})

    def test_sem_conseguir_guardar_nao_grava(self):
        antes = self.escrever(self.CORTADO)
        with mock.patch.object(preferencias.os, "replace", side_effect=OSError("preso")):
            with self.assertRaises(Ilegivel):
                preferencias.definir_voz("Puck")
        self.assertEqual(self.novo.read_bytes(), antes)
        self.assertFalse(self.ao_lado.exists())

    def test_valor_invalido_nao_mexe_no_quebrado(self):
        antes = self.escrever(self.CORTADO)
        with self.assertRaises(TypeError):
            preferencias.gravar(x=object())
        self.assertEqual(self.novo.read_bytes(), antes)
        self.assertFalse(self.ao_lado.exists())


class PrimeiraAbertura(ComPasta):
    ANTIGO = {"gemini_api_key": CHAVE, "voice_name": "Kore", "assistant_name": "Zé", "camera_index": 2,
              "plugins_enabled": {"a": False}, "coisa_nova": [1]}

    def test_primeira_consulta_traz_tudo(self):
        antes = self.escrever(self.ANTIGO, self.antigo, modo=0o644)
        self.assertEqual(preferencias.voz(), "Kore")
        self.assertEqual(self.no_disco(), self.ANTIGO)
        self.assertEqual(self.antigo.read_bytes(), antes)
        if os.name != "nt":
            self.assertEqual(self.novo.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.antigo.stat().st_mode & 0o777, 0o644)

    def test_primeira_gravacao_tambem_traz(self):
        self.escrever(self.ANTIGO, self.antigo)
        preferencias.gravar(voice_name="Kore")
        self.assertEqual(self.no_disco(), self.ANTIGO)

    def test_com_o_novo_presente_o_antigo_nao_e_aberto(self):
        self.escrever({}, self.novo)
        self.escrever(self.ANTIGO, self.antigo)
        with mock.patch.object(preferencias, "ler_json", wraps=preferencias.ler_json) as leitura:
            self.assertEqual(preferencias.ler(), {})
            preferencias.definir_voz("Puck")
        self.assertEqual({c.args[0] for c in leitura.call_args_list}, {self.novo})
        self.assertEqual(self.no_disco(), {"voice_name": "Puck"})

    def test_antigo_ilegivel(self):
        self.escrever('{"gemini_api_key": "Q7Q7', self.antigo)
        with mock.patch("time.sleep") as dormir:
            self.assertEqual(preferencias.ler(), {})
            esperas = dormir.call_count
            self.assertFalse(preferencias.configurado())
            self.assertEqual(dormir.call_count, esperas)
            self.assertFalse(self.novo.exists())
            preferencias.definir_voz("Puck")
        self.assertEqual(self.no_disco(), {"voice_name": "Puck"})
        self.assertIn(str(self.antigo), self.avisos()[-1])
        self.assertNotIn("Q7Q7", self.console.getvalue())

    def test_disco_recusa_o_novo_e_o_antigo_responde(self):
        self.escrever(self.ANTIGO, self.antigo)
        with mock.patch.object(preferencias, "gravar_json", side_effect=PermissionError("não")) as grava:
            self.assertEqual(preferencias.voz(), "Kore")
            self.assertEqual(preferencias.chave_gemini(), CHAVE)
        self.assertEqual(grava.call_count, 1)   # cada tentativa pode custar 1 s à janela
        self.assertEqual(len(self.avisos()), 1)
        preferencias.definir_voz("Puck")
        self.assertEqual(self.no_disco(), {**self.ANTIGO, "voice_name": "Puck"})

    def test_varias_threads_na_primeira_consulta(self):
        self.escrever(self.ANTIGO, self.antigo)
        vozes = []
        with mock.patch.object(preferencias, "gravar_json", wraps=gravar_json) as grava:
            threads = [threading.Thread(target=lambda: vozes.append(preferencias.voz())) for _ in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(5)
        self.assertEqual(vozes, ["Kore"] * 6)
        self.assertEqual(grava.call_count, 1)


class Concorrencia(ComPasta):
    def test_ninguem_perde_campo(self):
        def gravar(quem):
            for i in range(60):
                preferencias.gravar(**{f"c{quem}_{i}": i})
        threads = [threading.Thread(target=gravar, args=(q,)) for q in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(self.no_disco(), {f"c{q}_{i}": i for q in range(4) for i in range(60)})

    def test_quem_le_nunca_ve_meia_gravacao(self):
        preferencias.gravar(voice_name="Kore", contador=0)
        parar = threading.Event()

        def gravar():
            i = 0
            while not parar.is_set():
                i += 1
                preferencias.gravar(contador=i)
        escritor = threading.Thread(target=gravar)
        escritor.start()
        try:
            vozes = {preferencias.ler().get("voice_name") for _ in range(1500)}
        finally:
            parar.set()
            escritor.join(10)
        self.assertEqual(vozes, {"Kore"})
        self.assertEqual(self.avisos(), [])


class QuemUsa(ComPasta):
    """ajustes.py e configuracao.py chegam às chaves só por aqui."""

    def setUp(self):
        super().setUp()
        troca = mock.patch.object(ajustes, "ARQUIVO", self.pasta / "dados" / "ajustes.json")
        troca.start()
        self.addCleanup(troca.stop)

    def test_ajustes_salvos_primeiro_nao_perdem_o_antigo(self):
        # Numa estação da rede, a primeira coisa é gravar os ajustes da central.
        self.escrever({"voice_name": "Kore", "user_name": "Ana", "plugins_enabled": {"a": False}}, self.antigo)
        ajustes.salvar({"chaves": {"google": "AIza" + CHAVE}})
        guardado = self.no_disco()
        self.assertEqual(guardado["gemini_api_key"], "AIza" + CHAVE)
        self.assertEqual((guardado["voice_name"], guardado["user_name"]), ("Kore", "Ana"))
        self.assertEqual(guardado["plugins_enabled"], {"a": False})
        self.assertIn(guardado["os_system"], ("windows", "mac", "linux"))

    def test_sistema_e_regiao_ja_escolhidos_ficam(self):
        self.escrever({"os_system": "linux", "vertex_location": "europe-west4"})
        ajustes.salvar({"chaves": {"vertex": "AQ." + CHAVE}})
        guardado = self.no_disco()
        self.assertEqual((guardado["os_system"], guardado["vertex_location"]), ("linux", "europe-west4"))
        self.assertEqual(guardado["gemini_api_key"], "AQ." + CHAVE)
        self.assertEqual(guardado["vertex_api_key"], "AQ." + CHAVE)

    def test_regiao_global_nao_serve_para_a_voz(self):
        self.escrever({"vertex_location": "global"})
        ajustes.salvar({"chaves": {"vertex": "AQ." + CHAVE}})
        self.assertEqual(self.no_disco()["vertex_location"], "us-central1")

    def test_ajustes_usam_a_chave_daqui_quando_nao_tem_a_sua(self):
        preferencias.salvar_chave("AIza" + CHAVE)
        self.assertEqual(ajustes.carregar()["chaves"]["google"], "AIza" + CHAVE)

    def test_salvar_ajustes_nao_levanta_se_as_preferencias_falham(self):
        with mock.patch.object(preferencias, "gravar", side_effect=OSError("cheio")):
            salvo = ajustes.salvar({"chaves": {"google": "AIza" + CHAVE}})
        self.assertEqual(salvo["chaves"]["google"], "AIza" + CHAVE)
        self.assertNotIn(CHAVE, self.console.getvalue())

    def test_padroes_novos_dos_ajustes(self):
        atual = ajustes.carregar()
        self.assertEqual(atual["confirmar"], {"codigo": False, "mensagens": False})
        self.assertEqual(atual["palavra"], {"modelo": "jarvis"})

    def test_ambiente_recebe_a_chave(self):
        preferencias.salvar_chave(CHAVE)
        with mock.patch.dict(os.environ, {"PATH": os.environ.get("PATH", "")}, clear=True):
            configuracao.preparar_ambiente()
            self.assertEqual(os.environ["GEMINI_API_KEY"], CHAVE)

    def test_importar_em_qualquer_ordem(self):
        # Cada um abre primeiro num processo novo: um ciclo de importação só aparece assim.
        for modulo in ("jarvis.configuracao", "jarvis.ajustes", "jarvis.nucleo.preferencias"):
            with self.subTest(modulo=modulo):
                r = subprocess.run([sys.executable, "-c", f"import {modulo}"], capture_output=True, text=True,
                                   cwd=configuracao.NOSSO, timeout=30)
                self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
