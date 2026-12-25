"""Pedidos avulsos ao Gemini: fila de modelos, descanso, prazos, clientes, API ao vivo, JSON e consumo."""

import asyncio
import contextlib
import io
import json
import socket
import threading
import time
import unittest
from types import SimpleNamespace as Coisa
from unittest import mock

from jarvis import tokens
from jarvis.nucleo import ia

PRIMEIRO = "gemini-3.5-flash-lite"
FLASH_25 = "gemini-2.5-flash"
VOZ = "models/gemini-3.8-live"
VOZ_31 = "models/gemini-3.1-flash-live-preview"
VOZ_25 = "models/gemini-2.5-flash-native-audio-preview-12-2025"
CHAVE_A, CHAVE_B = "AIzaSyA-chave-do-teste-um", "AIzaSyB-chave-do-teste-dois"
CHAVE_VERTEX = "AQ.Ab8-chave-do-teste-vertex"
GLOBAL = "https://aiplatform.googleapis.com/"


class ErroDaApi(Exception):
    """Com os campos que o SDK põe em google.genai.errors.APIError."""

    def __init__(self, code, status=None, message=""):
        super().__init__(f"{code} {status}. {message}")
        self.code, self.status, self.message = code, status, message


COTA = ErroDaApi(429, "RESOURCE_EXHAUSTED", "Quota exceeded")
NAO_EXISTE = ErroDaApi(404, "NOT_FOUND", "models/x is not found")
FORA_DO_AR = ErroDaApi(503, "UNAVAILABLE", "The model is overloaded")
RECUSADO = ErroDaApi(400, "INVALID_ARGUMENT", "Request contains an invalid argument")
SEM_NOME = socket.gaierror(8, "nodename nor servname provided, or not known")


def escrita(texto, uso=None):
    parte = Coisa(text=texto)
    return Coisa(text=texto, usage_metadata=uso, candidates=[Coisa(content=Coisa(parts=[parte]))])


def fala(texto=None, fim=False, encerrada=None, uso=None, tchau=None):
    transcricao = Coisa(text=texto, finished=encerrada) if texto is not None or encerrada else None
    return Coisa(server_content=Coisa(output_transcription=transcricao, turn_complete=fim or None, interrupted=None),
                 usage_metadata=uso, go_away=tchau)


class Relogio:
    def __init__(self):
        self.hora = 5000.0

    def __call__(self):
        return self.hora


class Sessao:
    """Sessão ao vivo: entrega o roteiro (mensagens, esperas e erros) e depois fica muda, como a de verdade."""

    def __init__(self, nuvem, modelo, config, roteiro):
        self.nuvem, self.modelo, self.config = nuvem, modelo, config
        self.roteiro = iter(roteiro)
        self.partes, self.fechada, self.caiu = None, False, False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_erro):
        await asyncio.sleep(self.nuvem.demora_a_fechar)
        self.fechada = True

    async def send_client_content(self, turns, turn_complete):
        assert turn_complete and turns["role"] == "user"
        self.partes = turns["parts"]

    async def receive(self):
        for passo in self.roteiro:
            if isinstance(passo, float):
                await asyncio.sleep(passo)
            elif isinstance(passo, Exception):
                raise passo
            elif passo == "cai":
                self.caiu = True
                return
            else:
                yield passo
                if passo.server_content.turn_complete:
                    return
        if not self.caiu:
            await asyncio.sleep(3600)


class Nuvem:
    """Faz o papel do Google. Cada modelo responde o que está no roteiro; o que foi pedido fica anotado."""

    def __init__(self, relogio):
        self.relogio = relogio
        self.respostas = {}              # modelo -> resposta, erro ou função(cliente)
        self.sem_roteiro = FORA_DO_AR    # o que os outros modelos fazem
        self.ao_vivo = [FORA_DO_AR]      # roteiro de cada sessão
        self.demora_a_fechar = 0.0
        self.clientes, self.pedidos, self.sessoes = [], [], []

    def novo_cliente(self, chave="", prazo_ms=None, http_options=None):
        cliente = Coisa(chave=chave, prazo_ms=prazo_ms, http_options=http_options)
        cliente.models = Coisa(generate_content=lambda **pedido: self._escrever(cliente, **pedido))
        cliente.aio = Coisa(live=Coisa(connect=self._conectar))
        self.clientes.append(cliente)
        return cliente

    def _escrever(self, cliente, model, contents, config):
        self.pedidos.append(Coisa(modelo=model, conteudo=contents, config=config, cliente=cliente))
        feito = self.respostas.get(model, self.sem_roteiro)
        if callable(feito):
            feito = feito(cliente)
        if isinstance(feito, Exception):
            raise feito
        return feito

    def _conectar(self, model, config):
        sessao = Sessao(self, model, config, list(self.ao_vivo))
        self.sessoes.append(sessao)
        return sessao

    @property
    def modelos(self):
        return [p.modelo for p in self.pedidos]


class Base(unittest.TestCase):
    def setUp(self):
        self.chave, self.regiao, self.escolhido = CHAVE_A, None, VOZ
        self.relogio = Relogio()
        self.nuvem = Nuvem(self.relogio)
        self.log = io.StringIO()
        self.usos = []
        prefs = Coisa(chave_gemini=lambda: self.chave,
                      obter=lambda campo, padrao=None: self.regiao if campo == "vertex_location" else padrao)
        for alvo in (mock.patch.object(ia, "preferencias", prefs),
                     mock.patch.object(ia, "_agora", self.relogio),
                     mock.patch.object(ia, "_descansos", {}),
                     mock.patch.object(ia, "_enderecos", {}),
                     mock.patch.object(ia, "_SOBRA_S", 0.05),
                     mock.patch.object(ia, "_vagas", threading.BoundedSemaphore(3)),
                     mock.patch("jarvis.provedores.descobrir.modelo_live", lambda: self.escolhido),
                     mock.patch("jarvis.provedores.descobrir.chave_da_voz", lambda: self.chave),
                     contextlib.redirect_stdout(self.log)):
            alvo.__enter__()
            self.addCleanup(alvo.__exit__, None, None, None)
        ia.ao_usar(lambda modelo, uso: self.usos.append((modelo, uso)))
        self.addCleanup(ia.ao_usar, None)
        ia._desta_thread.motivo = ""


class ComNuvem(Base):
    def setUp(self):
        super().setUp()
        troca = mock.patch.object(ia, "novo_cliente", self.nuvem.novo_cliente)
        troca.start()
        self.addCleanup(troca.stop)

    def so_responde(self, modelo, texto="ok"):
        self.nuvem.respostas[modelo] = escrita(texto)

    def modelos_do_proximo(self, nivel=ia.RAPIDO, **extras):
        """Por onde passa um pedido em que ninguém responde, sem mexer nos descansos."""
        antes, guardado = len(self.nuvem.pedidos), dict(ia._descansos)
        ia.chamar("oi", nivel, ao_vivo=False, **extras)
        ia._descansos.clear()
        ia._descansos.update(guardado)
        return self.nuvem.modelos[antes:]


class Fila(ComNuvem):
    def test_primeiro_modelo_responde_e_encerra(self):
        self.so_responde(PRIMEIRO, "  ok \n")
        self.assertEqual(ia.texto("oi"), "ok")
        self.assertEqual(self.nuvem.modelos, [PRIMEIRO])
        self.assertEqual(ia.ultima_falha(), "")

    def test_ordem_de_cada_nivel(self):
        self.nuvem.sem_roteiro = NAO_EXISTE
        self.nuvem.ao_vivo = [fala("", fim=True, encerrada=True)]
        ia.chamar("oi", ia.RAPIDO)
        self.assertEqual(self.nuvem.modelos, [PRIMEIRO, "gemini-2.5-flash-lite", "gemini-3.1-flash-lite",
                                              "gemini-flash-lite-latest", FLASH_25, "gemini-3.5-flash",
                                              "gemini-3.6-flash", "gemini-3-flash-preview"])
        self.assertEqual(len(self.nuvem.sessoes), 1)
        for nivel, esperado in (
                (ia.CAPAZ, [PRIMEIRO, FLASH_25, "gemini-3.5-flash", "gemini-2.5-flash-lite", "gemini-3.1-flash-lite",
                            "gemini-3.6-flash", "gemini-3-flash-preview", "gemini-flash-latest"]),
                (ia.BUSCA, [PRIMEIRO, FLASH_25, "gemini-3.5-flash", "gemini-2.5-flash-lite", "gemini-flash-latest"])):
            ia._descansos.clear()
            self.assertEqual(self.modelos_do_proximo(nivel), esperado)

    def test_cota_do_primeiro_passa_para_a_api_ao_vivo_e_volta_em_cinco_minutos(self):
        self.nuvem.respostas[PRIMEIRO] = COTA
        self.nuvem.ao_vivo = [fala("sim"), fala(fim=True, encerrada=True)]
        self.assertEqual(ia.texto("oi"), "sim")
        self.assertEqual(ia.texto("oi"), "sim")
        self.assertEqual(self.nuvem.modelos, [PRIMEIRO], "no segundo pedido o primeiro modelo é pulado")
        self.relogio.hora += 299
        ia.texto("oi")
        self.assertEqual(self.nuvem.modelos, [PRIMEIRO])
        self.relogio.hora += 2
        self.so_responde(PRIMEIRO)
        self.assertEqual(ia.texto("oi"), "ok")
        self.assertIn("cota esgotada, descansa 5 min", self.log.getvalue())

    def test_tempo_de_descanso_por_falha(self):
        for falha, segundos in ((NAO_EXISTE, 6 * 3600), (FORA_DO_AR, 1800), (ErroDaApi(504, "DEADLINE_EXCEEDED"), 1800),
                                (TimeoutError(), 300), (ErroDaApi(403, "PERMISSION_DENIED"), 300)):
            with self.subTest(falha=str(falha)):
                ia._descansos.clear()
                self.so_responde(FLASH_25)
                self.nuvem.respostas[PRIMEIRO] = falha
                self.assertEqual(ia.texto("oi", ia.CAPAZ, ao_vivo=False), "ok")
                self.relogio.hora += segundos - 1
                self.assertNotIn(PRIMEIRO, self.modelos_do_proximo())
                self.relogio.hora += 2
                self.assertEqual(self.modelos_do_proximo()[0], PRIMEIRO)

    def test_numero_dentro_de_outro_numero_nao_e_codigo(self):
        self.nuvem.respostas[PRIMEIRO] = ErroDaApi(400, "INVALID_ARGUMENT", "project 4290404 has a bad field")
        self.so_responde(FLASH_25)
        ia.texto("oi", ia.CAPAZ, ao_vivo=False)
        self.assertEqual(ia._descansos, {})
        self.assertEqual(ia._diagnosticar("falha no projeto 4290404"), "outro")

    def test_todos_descansando_vai_a_fila_inteira(self):
        ia.chamar("oi", ia.BUSCA)
        self.assertEqual(len(self.nuvem.modelos), 5)
        self.so_responde(PRIMEIRO)
        self.assertEqual(ia.texto("oi", ia.BUSCA), "ok")

    def test_ninguem_responde(self):
        padrao = object()
        self.assertIsNone(ia.chamar("oi"))
        self.assertEqual(ia.ultima_falha(), "indisponivel")
        self.assertEqual(ia.texto("oi", padrao="nada"), "nada")
        self.assertIs(ia.em_json("oi", padrao=padrao), padrao)

    def test_modelo_pelo_nome_vem_antes_da_fila_capaz_sem_repetir(self):
        for nome in (FLASH_25, "models/" + FLASH_25, "vertex:" + FLASH_25):
            with self.subTest(nome=nome):
                ia._descansos.clear()
                ordem = self.modelos_do_proximo(nome)
                self.assertEqual(ordem[:2], [FLASH_25, PRIMEIRO])
                self.assertEqual(len(ordem), len(set(ordem)))
                self.assertEqual(ordem[-1], "gemini-flash-latest")

    def test_cota_da_busca_nao_derruba_os_outros_niveis(self):
        self.nuvem.respostas[PRIMEIRO] = COTA
        self.assertEqual(self.modelos_do_proximo(ia.BUSCA)[0], PRIMEIRO)
        self.so_responde(FLASH_25)
        ia.chamar("oi", ia.BUSCA)
        self.assertEqual(self.modelos_do_proximo(ia.BUSCA)[0], FLASH_25)
        self.assertEqual(self.modelos_do_proximo(ia.RAPIDO)[0], PRIMEIRO)

    def test_modelo_inexistente_na_busca_vale_para_todos(self):
        self.nuvem.respostas[PRIMEIRO] = NAO_EXISTE
        self.so_responde(FLASH_25)
        ia.chamar("oi", ia.BUSCA)
        self.assertNotIn(PRIMEIRO, self.modelos_do_proximo(ia.RAPIDO))

    def test_busca_nunca_abre_a_api_ao_vivo(self):
        self.assertIsNone(ia.chamar("oi", ia.BUSCA))
        self.assertEqual(self.nuvem.sessoes, [])

    def test_chave_invalida_para_no_primeiro(self):
        for falha in (ErroDaApi(401, "UNAUTHENTICATED"), ErroDaApi(400, "INVALID_ARGUMENT", "API key not valid.")):
            with self.subTest(falha=str(falha)):
                self.nuvem.pedidos.clear()
                self.nuvem.sem_roteiro = falha
                self.assertIsNone(ia.chamar("oi"))
                self.assertEqual(self.nuvem.modelos, [PRIMEIRO])
                self.assertEqual(ia.ultima_falha(), "chave_recusada")
                self.assertEqual(ia._descansos, {})

    def test_sem_permissao_para_no_segundo(self):
        self.nuvem.sem_roteiro = ErroDaApi(403, "PERMISSION_DENIED")
        ia.chamar("oi", ao_vivo=False)
        self.assertEqual(len(self.nuvem.pedidos), 2)
        self.assertEqual(ia.ultima_falha(), "chave_recusada")

    def test_sem_internet_para_na_segunda_seguida(self):
        self.nuvem.sem_roteiro, self.nuvem.ao_vivo = SEM_NOME, [SEM_NOME]
        ia.chamar("oi")
        self.assertEqual((len(self.nuvem.pedidos), len(self.nuvem.sessoes)), (1, 1))
        self.assertEqual(ia.ultima_falha(), "sem_internet")
        self.assertEqual(ia._descansos, {})
        self.nuvem.respostas["gemini-2.5-flash-lite"] = FORA_DO_AR
        self.assertEqual(len(self.modelos_do_proximo()), 4, "uma falha de outro tipo no meio zera a contagem")

    def test_rede_embrulhada_pelo_cliente_http(self):
        class ConnectError(Exception):
            pass
        embrulhada = ConnectError("sem detalhe")
        embrulhada.__cause__ = ConnectionRefusedError(61, "Connection refused")
        self.assertEqual(ia._diagnosticar(embrulhada), "sem_internet")

        class ReadTimeout(Exception):
            pass
        self.assertEqual(ia._diagnosticar(ReadTimeout("")), "prazo")

    def test_pedido_recusado_para_no_terceiro_e_ninguem_descansa(self):
        for texto in ("bad request", "Thinking level is not supported for this model",
                      "User location is not supported for the API use"):
            with self.subTest(texto=texto):
                self.nuvem.pedidos.clear()
                self.nuvem.sem_roteiro = ErroDaApi(400, "INVALID_ARGUMENT", texto)
                ia.chamar("oi", ao_vivo=False)
                self.assertEqual(len(self.nuvem.pedidos), 3)
                self.assertEqual(ia.ultima_falha(), "pedido")
                self.assertEqual(ia._descansos, {})

    def test_erro_interno_nao_descansa(self):
        self.nuvem.sem_roteiro = ErroDaApi(500, "INTERNAL")
        self.assertEqual(len(self.modelos_do_proximo()), 8)
        self.assertEqual(ia.ultima_falha(), "outro")
        self.assertEqual(ia._descansos, {})

    def test_resposta_vazia_segue_e_foi_cobrada(self):
        self.nuvem.respostas = {PRIMEIRO: Coisa(text=None, candidates=[], usage_metadata="uso 1"),
                                FLASH_25: escrita("boa", "uso 2")}
        self.assertEqual(ia.chamar("oi", ia.CAPAZ, ao_vivo=False).text, "boa")
        self.assertEqual(self.usos, [(PRIMEIRO, "uso 1"), (FLASH_25, "uso 2")])
        self.assertEqual(ia._descansos, {})
        self.nuvem.sem_roteiro = Coisa(text=" ", usage_metadata=None)
        self.nuvem.respostas = {}
        self.assertIsNone(ia.chamar("oi", ia.BUSCA))
        self.assertEqual(ia.ultima_falha(), "vazio")

    def test_motivo_final_e_o_mais_util(self):
        self.nuvem.respostas[PRIMEIRO] = COTA
        ia.chamar("oi", ia.BUSCA)
        self.assertEqual(ia.ultima_falha(), "cota")

    def test_descanso_e_de_cada_chave(self):
        self.nuvem.respostas[PRIMEIRO] = COTA
        self.so_responde(FLASH_25)
        ia.chamar("oi", ia.CAPAZ, ao_vivo=False)
        self.chave = CHAVE_B
        self.assertEqual(self.modelos_do_proximo()[0], PRIMEIRO)
        self.assertNotIn(CHAVE_A, repr(ia._descansos))

    def test_chave_trocada_no_meio_do_pedido(self):
        def troca(_cliente):
            self.chave = CHAVE_B
            return FORA_DO_AR
        self.nuvem.respostas[PRIMEIRO] = troca
        self.so_responde(FLASH_25)
        ia.chamar("oi", ia.CAPAZ, ao_vivo=False)
        self.assertEqual({c.chave for c in self.nuvem.clientes}, {CHAVE_A})
        ia.chamar("oi", ia.CAPAZ, ao_vivo=False)
        self.assertEqual(self.nuvem.clientes[-1].chave, CHAVE_B)

    def test_cada_thread_tem_a_sua_ultima_falha(self):
        self.so_responde(PRIMEIRO)
        ia.chamar("oi")
        do_outro = []

        def outro():
            ia.chamar("")
            do_outro.append(ia.ultima_falha())
        thread = threading.Thread(target=outro)
        thread.start()
        thread.join()
        self.assertEqual((ia.ultima_falha(), do_outro), ("", ["pedido"]))


class Entradas(ComNuvem):
    def test_pedido_sem_nada_nao_usa_rede(self):
        for conteudo in ("", "  ", [], None, ["", None, {}], [{"text": " "}]):
            with self.subTest(conteudo=conteudo):
                self.assertIsNone(ia.chamar(conteudo))
                self.assertEqual(ia.ultima_falha(), "pedido")
        self.assertEqual(self.nuvem.clientes, [])

    def test_textos_vazios_da_lista_saem_e_a_tupla_serve(self):
        self.so_responde(PRIMEIRO)
        ia.chamar(("", "oi", {"text": "tudo bem?"}))
        self.assertEqual(self.nuvem.pedidos[0].conteudo, ["oi", {"text": "tudo bem?"}])

    def test_config_vai_inteiro_e_nao_muda(self):
        self.so_responde(PRIMEIRO)
        config = {"tools": [{"google_search": {}}], "system_instruction": "em português"}
        copia = json.loads(json.dumps(config))
        ia.chamar("oi", ia.BUSCA, config=config)
        self.assertIs(self.nuvem.pedidos[0].config, config)
        self.assertEqual(config, copia)

    def test_resposta_rest_volta_intacta(self):
        self.so_responde(PRIMEIRO)
        resposta = ia.chamar("oi", ao_vivo=False)
        self.assertIs(resposta, self.nuvem.respostas[PRIMEIRO])
        self.assertEqual(resposta.candidates[0].content.parts[0].text, "ok")

    def test_sem_chave_nao_usa_rede_e_a_chave_nova_vale_no_pedido_seguinte(self):
        self.chave = ""
        self.so_responde(PRIMEIRO)
        self.assertIsNone(ia.chamar("oi"))
        self.assertEqual(ia.ultima_falha(), "sem_chave")
        self.assertEqual(self.nuvem.clientes, [])
        self.chave = CHAVE_B
        self.assertEqual(ia.texto("oi"), "ok")
        self.assertEqual(self.nuvem.clientes[0].chave, CHAVE_B)


class Prazos(ComNuvem):
    def test_prazo_da_tentativa_com_minimo_de_dez_segundos(self):
        self.so_responde(PRIMEIRO)
        for pedido, esperado in ((3000, 10_000), (20_000, 20_000)):
            ia.chamar("oi", prazo_ms=pedido)
            self.assertEqual(self.nuvem.clientes[-1].prazo_ms, esperado)

    def gasta_tudo(self, cliente):
        self.relogio.hora += cliente.prazo_ms / 1000
        return TimeoutError()

    def test_soma_tem_teto_de_trinta_segundos_alem_do_prazo(self):
        self.nuvem.sem_roteiro = self.gasta_tudo
        inicio = self.relogio.hora
        self.assertIsNone(ia.chamar("oi", ia.CAPAZ, prazo_ms=90_000, ao_vivo=False))
        self.assertEqual([c.prazo_ms for c in self.nuvem.clientes], [90_000, 30_000])
        self.assertLessEqual(self.relogio.hora - inicio, 120)
        self.assertEqual(ia.ultima_falha(), "prazo")

    def test_nao_comeca_outra_com_menos_de_dez_segundos(self):
        def nove_segundos(_cliente):
            self.relogio.hora += 9
            return ErroDaApi(500, "INTERNAL")
        self.nuvem.sem_roteiro = nove_segundos
        self.assertIsNone(ia.chamar("oi", prazo_total_ms=10_000))
        self.assertEqual(len(self.nuvem.pedidos), 1)
        self.assertEqual(ia.ultima_falha(), "prazo")

    def test_primeira_tentativa_sai_sempre_com_dez_segundos(self):
        ia.chamar("oi", prazo_total_ms=5000)
        self.assertEqual([c.prazo_ms for c in self.nuvem.clientes], [10_000])


class Clientes(Base):
    def criar(self, *args, **kwargs):
        with mock.patch("google.genai.Client") as fabrica:
            ia.novo_cliente(*args, **kwargs)
        return Coisa(opcoes=fabrica.call_args.kwargs["http_options"] or {}, **{
            k: v for k, v in fabrica.call_args.kwargs.items() if k != "http_options"})

    def test_sem_chave_e_sempre_runtime_error(self):
        self.chave = ""
        self.assertEqual(ia.chave_api(), "")
        with self.assertRaises(RuntimeError):
            ia.novo_cliente()
        with mock.patch.dict("sys.modules", {"google.genai": None, "google": None}):
            with self.assertRaises(RuntimeError):
                ia.novo_cliente()

    def test_sem_o_pacote_uma_tentativa_so(self):
        with mock.patch.dict("sys.modules", {"google.genai": None, "google": None}):
            with self.assertRaises(ImportError):
                ia.novo_cliente()
            self.assertIsNone(ia.chamar("oi"))
        self.assertEqual(ia.ultima_falha(), "outro")
        self.assertEqual(self.log.getvalue().count("[IA]"), 1)
        self.assertIn("google-genai", self.log.getvalue())
        self.assertEqual(ia._descansos, {})

    def test_ai_studio_respeita_a_versao(self):
        cliente = self.criar(http_options={"api_version": "v1alpha"})
        self.assertEqual((cliente.api_key, cliente.vertexai), (CHAVE_A, False))
        self.assertEqual(cliente.opcoes, {"api_version": "v1alpha"})

    def test_vertex_descarta_a_versao_e_vai_para_a_regiao(self):
        from google.genai import types
        objeto = types.HttpOptions(api_version="v1alpha", headers={"x-teste": "1"})
        for opcoes in ({"api_version": "v1alpha", "headers": {"x-teste": "1"}}, objeto):
            cliente = self.criar(CHAVE_VERTEX, http_options=opcoes)
            self.assertTrue(cliente.vertexai)
            self.assertEqual(cliente.opcoes, {"base_url": "https://us-central1-aiplatform.googleapis.com/",
                                              "headers": {"x-teste": "1"}})
        self.assertEqual(objeto, types.HttpOptions(api_version="v1alpha", headers={"x-teste": "1"}))

    def test_regiao_so_entra_no_endereco_se_tiver_cara_de_regiao(self):
        for regiao, esperada in ((None, "us-central1"), ("", "us-central1"), ("global", "us-central1"),
                                 ("x.exemplo.com/", "us-central1"), ("europe-west4\n.exemplo.com", "us-central1"),
                                 ("europe-west4", "europe-west4"), (" southamerica-east1 ", "southamerica-east1")):
            with self.subTest(regiao=regiao):
                self.regiao = regiao
                self.assertEqual(self.criar(CHAVE_VERTEX).opcoes["base_url"],
                                 f"https://{esperada}-aiplatform.googleapis.com/")

    def test_endereco_dado_vence(self):
        self.assertEqual(self.criar(CHAVE_VERTEX, http_options={"base_url": GLOBAL}).opcoes["base_url"], GLOBAL)

    def test_opcoes_de_quem_chamou_nao_mudam(self):
        opcoes = {"api_version": "v1alpha", "timeout": 5000}
        self.criar(CHAVE_VERTEX, 20_000, opcoes)
        self.assertEqual(opcoes, {"api_version": "v1alpha", "timeout": 5000})

    def test_prazo_do_cliente(self):
        self.assertNotIn("timeout", self.criar().opcoes)
        self.assertEqual(self.criar(http_options={"timeout": 5000}).opcoes["timeout"], 5000)
        self.assertEqual(self.criar(prazo_ms=20_000, http_options={"timeout": 5000}).opcoes["timeout"], 20_000)
        self.assertEqual(self.criar(prazo_ms=600).opcoes["timeout"], 10_000)

    def test_o_sdk_de_verdade_aceita_o_que_sai_daqui(self):
        simples, vertex = ia.novo_cliente(CHAVE_A), ia.novo_cliente(CHAVE_VERTEX, 20_000)
        self.assertFalse(simples.vertexai)
        self.assertIsNone(simples._api_client._http_options.timeout)
        self.assertTrue(vertex.vertexai)
        self.assertEqual(vertex._api_client._http_options.base_url, "https://us-central1-aiplatform.googleapis.com/")
        self.assertEqual(vertex._api_client._http_options.timeout, 20_000)

    def test_nome_no_destino(self):
        completo = "projects/1/locations/global/publishers/google/models/x"
        for nome, estudio, vertex in ((VOZ, VOZ, "gemini-3.8-live"), (FLASH_25, FLASH_25, FLASH_25),
                                      ("vertex:gemini-3.8-live", "gemini-3.8-live", "gemini-3.8-live"),
                                      (completo, completo, completo)):
            with self.subTest(nome=nome):
                self.assertEqual(ia.nome_no_destino(nome, CHAVE_A), estudio)
                self.assertEqual(ia.nome_no_destino(nome, CHAVE_VERTEX), vertex)

    def test_chave_vazia_quer_dizer_a_configurada(self):
        self.assertFalse(ia.e_chave_vertex())
        self.chave = f" {CHAVE_VERTEX} "
        self.assertEqual(ia.chave_api(reler=True), CHAVE_VERTEX)
        self.assertTrue(ia.e_chave_vertex())
        self.assertFalse(ia.e_chave_vertex(CHAVE_A))


class EnderecosDaVertex(ComNuvem):
    def setUp(self):
        super().setUp()
        self.chave = CHAVE_VERTEX

    def lugares(self):
        return [(p.modelo, bool(p.cliente.http_options)) for p in self.nuvem.pedidos]   # True = global

    def test_modelo_novo_que_so_existe_na_regiao(self):
        self.nuvem.respostas[PRIMEIRO] = lambda c: NAO_EXISTE if c.http_options else escrita("ok")
        self.assertEqual(ia.texto("oi"), "ok")
        self.assertEqual(ia._descansos, {})
        self.assertEqual(ia.texto("oi"), "ok")
        self.assertEqual(self.lugares(), [(PRIMEIRO, True), (PRIMEIRO, False), (PRIMEIRO, False)])
        self.assertEqual(self.nuvem.clientes[0].http_options, {"base_url": GLOBAL})

    def test_familia_2_5_comeca_na_regiao(self):
        self.so_responde(FLASH_25)
        ia.texto("oi", FLASH_25)
        self.assertEqual(self.lugares(), [(FLASH_25, False)])

    def test_dois_404_e_modelo_inexistente(self):
        self.nuvem.respostas[PRIMEIRO] = NAO_EXISTE
        self.so_responde(FLASH_25)
        self.assertEqual(ia.texto("oi", ia.CAPAZ, ao_vivo=False), "ok")
        self.assertEqual(self.lugares()[:2], [(PRIMEIRO, True), (PRIMEIRO, False)])
        self.assertNotIn(PRIMEIRO, self.modelos_do_proximo())

    def test_outro_erro_nao_troca_de_endereco(self):
        self.nuvem.respostas[PRIMEIRO] = COTA
        self.so_responde(FLASH_25)
        ia.texto("oi", ia.CAPAZ, ao_vivo=False)
        self.assertEqual(self.lugares(), [(PRIMEIRO, True), (FLASH_25, False)])


class AoVivo(ComNuvem):
    """O primeiro modelo sempre falha, para o pedido cair na API ao vivo."""

    def setUp(self):
        super().setUp()
        self.so_responde("gemini-2.5-flash-lite", "do seguinte")
        self.so_responde(FLASH_25, "do seguinte")

    def test_junta_os_pedacos_e_fecha(self):
        self.nuvem.ao_vivo = [fala('{"a"'), fala(": 1} "), fala(fim=True)]
        resposta = ia.chamar("oi")
        self.assertEqual((resposta.text, resposta.candidates), ('{"a": 1}', None))
        sessao = self.nuvem.sessoes[0]
        self.assertTrue(sessao.fechada)
        self.assertEqual(sessao.modelo, VOZ)
        self.assertEqual(sessao.config["response_modalities"], ["AUDIO"])
        self.assertEqual(self.nuvem.clientes[-1].http_options, {"api_version": "v1beta"})
        self.assertIsNone(self.nuvem.clientes[-1].prazo_ms)

    def test_pedaco_depois_do_fim_do_turno(self):
        self.nuvem.ao_vivo = [fala("quase "), fala(fim=True), 0.05, fala("tudo", encerrada=True)]
        with mock.patch.object(ia, "_SOBRA_S", 1.0):
            self.assertEqual(ia.texto("oi"), "quase tudo")

    def test_transcricao_encerrada_dispensa_a_espera(self):
        for roteiro in ([fala("pronto", encerrada=True), fala(fim=True)],
                        [fala("pronto"), fala(fim=True), fala(encerrada=True)]):
            self.nuvem.ao_vivo = roteiro
            with mock.patch.object(ia, "_SOBRA_S", 3.0):
                antes = time.perf_counter()
                self.assertEqual(ia.texto("oi"), "pronto")
                self.assertLess(time.perf_counter() - antes, 1.0)

    def test_nada_pela_metade(self):
        queda = ErroDaApi(1006, None, "Abnormal closure.")
        for nome, fim in (("queda", queda), ("sem aviso", "cai"), ("aviso", fala(tchau=Coisa(time_left="1s")))):
            with self.subTest(nome=nome):
                self.nuvem.ao_vivo = [fala("metade", uso="gasto"), fim]
                self.assertEqual(ia.texto("oi"), "do seguinte")
                self.assertTrue(self.nuvem.sessoes[-1].fechada)
        self.assertIn(("gemini-3.8-live", "gasto"), self.usos, "o que foi cobrado entra na conta mesmo sem resposta")

    def test_imagem_do_pillow_vai_como_imagem(self):
        from PIL import Image, PngImagePlugin
        meta = PngImagePlugin.PngInfo()
        meta.add_text("autor", "alguém")
        arquivo = io.BytesIO()
        Image.new("RGB", (4, 3), "red").save(arquivo, "PNG", pnginfo=meta)
        com_texto = Image.open(io.BytesIO(arquivo.getvalue()))
        self.assertTrue(com_texto.text)
        self.nuvem.ao_vivo = [fala("vermelho", encerrada=True), fala(fim=True)]
        for imagem, mime, assinatura in ((com_texto, "image/png", b"\x89PNG"),
                                         (Image.new("CMYK", (4, 3)), "image/png", b"\x89PNG"),
                                         (Image.new("RGB", (1600, 1200)), "image/jpeg", b"\xff\xd8")):
            self.assertEqual(ia.texto(["que cor é?", imagem]), "vermelho")
            pergunta, foto = self.nuvem.sessoes[-1].partes
            self.assertEqual(pergunta, {"text": "que cor é?"})
            self.assertEqual(foto["inline_data"]["mime_type"], mime)
            self.assertTrue(foto["inline_data"]["data"].startswith(assinatura))

    def test_partes_do_sdk_e_dicionarios(self):
        from google.genai import types
        self.nuvem.ao_vivo = [fala("ok", encerrada=True), fala(fim=True)]
        ia.texto([types.Part.from_text(text="a"), types.Part.from_bytes(data=b"xyz", mime_type="image/png"),
                  {"inline_data": {"mime_type": "image/webp", "data": b"w"}}, "b"])
        sessao = self.nuvem.sessoes[0]
        self.assertEqual(sessao.partes, [
            {"text": "a"}, {"inline_data": {"data": b"xyz", "mime_type": "image/png"}},
            {"inline_data": {"data": b"w", "mime_type": "image/webp"}}, {"text": "b"}])
        self.assertEqual(len(types.Content.model_validate({"role": "user", "parts": sessao.partes}).parts), 4)
        types.LiveConnectConfig(**sessao.config)

    def test_pulada_quando_o_pedido_nao_cabe_inteiro(self):
        from google.genai import types
        pdf = types.Part.from_bytes(data=b"%PDF", mime_type="application/pdf")
        casos = {
            "objeto desconhecido": (["oi", Coisa(text="tem texto, mas ninguém sabe o que é")], None),
            "pdf": (["oi", pdf], None),
            "bytes sem tipo": (["oi", {"inline_data": {"data": b"123"}}], None),
            "arquivo remoto": (["oi", types.Part.from_uri(file_uri="gs://a/b", mime_type="image/png")], None),
            "ferramentas": ("oi", {"tools": [{"google_search": {}}]}),
            "esquema": ("oi", types.GenerateContentConfig(response_schema={"type": "OBJECT"})),
            "modalidade": ("oi", {"response_modalities": ["TEXT", "IMAGE"]}),
            "instrução com imagem": ("oi", {"system_instruction": pdf}),
        }
        for nome, (conteudo, config) in casos.items():
            with self.subTest(nome=nome):
                self.assertEqual(ia.texto(conteudo, config=config), "do seguinte")
        self.assertEqual(ia.texto("oi", ao_vivo=False), "do seguinte")
        self.assertEqual(self.nuvem.sessoes, [])
        self.assertFalse([chave for chave in ia._descansos if chave[1] != "texto"])

    def test_instrucao_do_pedido_entra_depois_da_propria(self):
        from google.genai import types
        self.nuvem.ao_vivo = [fala("ok", encerrada=True), fala(fim=True)]
        conteudo = types.Content(parts=[types.Part(text="Responda em alemão.")])
        for config in ({"system_instruction": "Responda em alemão.", "tools": []},
                       types.GenerateContentConfig(system_instruction=conteudo, temperature=0, max_output_tokens=50,
                                                   response_mime_type="application/json",
                                                   response_modalities=["TEXT"])):
            self.assertEqual(ia.texto("oi", config=config), "ok")
            instrucao = self.nuvem.sessoes[-1].config["system_instruction"]
            self.assertTrue(instrucao.endswith("\n\nResponda em alemão."))
            self.assertIn("JSON", instrucao)

    def test_sem_vaga_segue_sem_castigo(self):
        for _ in range(3):
            ia._vagas.acquire()
        with mock.patch.object(ia, "_ESPERA_VAGA_S", 0.05):
            self.assertEqual(ia.texto("oi"), "do seguinte")
        self.assertEqual(self.nuvem.sessoes, [])
        self.assertFalse([chave for chave in ia._descansos if chave[1] != "texto"])

    def test_sessao_muda_falha_no_prazo_e_a_vaga_so_volta_depois_de_fechar(self):
        self.nuvem.ao_vivo, self.nuvem.demora_a_fechar = [], 0.3
        with mock.patch.object(ia, "PRAZO_MINIMO_MS", 150):
            antes = time.perf_counter()
            self.assertEqual(ia.texto("oi", prazo_ms=150), "do seguinte")
            self.assertLess(time.perf_counter() - antes, 0.4, "quem pediu não espera a sessão fechar")
        self.assertFalse(self.nuvem.sessoes[0].fechada)
        self.assertEqual(ia._vagas._value, 2)
        limite = time.perf_counter() + 3
        while ia._vagas._value < 3 and time.perf_counter() < limite:
            time.sleep(0.02)
        self.assertEqual(ia._vagas._value, 3)
        self.assertTrue(self.nuvem.sessoes[0].fechada)
        self.assertIn("gemini-3.8-live: o prazo acabou, descansa 5 min", self.log.getvalue())
        ia._descansos.clear()
        self.nuvem.ao_vivo, self.nuvem.demora_a_fechar = [fala("ok", encerrada=True), fala(fim=True)], 0.0
        self.assertEqual([ia.texto("oi") for _ in range(3)], ["ok"] * 3)

    def test_funciona_dentro_de_um_laco(self):
        self.nuvem.ao_vivo = [fala("ok", encerrada=True), fala(fim=True)]

        async def principal():
            return ia.texto("oi")
        self.assertEqual(asyncio.run(principal()), "ok")

    def test_consumo_conta_uma_vez_o_ultimo_valor(self):
        self.nuvem.ao_vivo = [fala("o", uso="10"), fala("k", uso="20"), fala(fim=True, encerrada=True, uso="30"), ]
        ia.texto("oi")
        self.assertEqual(self.usos, [("gemini-3.8-live", "30")])

    def test_fechamento_do_websocket_vale_pelo_texto(self):
        for codigo, texto, motivo, descanso in (
                (1011, "You exceeded your current quota, please check your plan", "cota", 300),
                (1008, "models/x is not found for API version v1beta", "modelo", 6 * 3600),
                (1008, "x is not supported for bidiGenerateContent", "modelo", 6 * 3600)):
            with self.subTest(codigo=codigo, texto=texto):
                ia._descansos.clear()
                self.nuvem.respostas, self.nuvem.sem_roteiro = {}, ErroDaApi(500, "INTERNAL")
                self.nuvem.ao_vivo = [ErroDaApi(codigo, None, texto)]
                self.assertIsNone(ia.chamar("oi"))
                self.assertEqual(ia.ultima_falha(), motivo)
                self.assertEqual(list(ia._descansos.values()), [self.relogio.hora + descanso])

    def test_configuracao_recusada_com_1007_nao_tira_o_modelo(self):
        self.nuvem.ao_vivo = [ErroDaApi(1007, None, "Response modality is not supported")]
        ia.chamar("oi")
        self.assertFalse([chave for chave in ia._descansos if chave[1] != "texto"])

    def test_cota_de_um_pedido_avulso_nao_troca_a_voz(self):
        self.nuvem.ao_vivo = [COTA]
        self.assertEqual(ia.texto("oi"), "do seguinte")
        self.assertEqual(ia.modelo_ao_vivo(), VOZ)
        ia.texto("oi")
        self.assertEqual(len(self.nuvem.sessoes), 1, "o pedido seguinte não insiste na API ao vivo")

    def test_vertex_usa_o_nome_curto(self):
        self.chave = CHAVE_VERTEX
        self.nuvem.ao_vivo = [fala("ok", encerrada=True), fala(fim=True)]
        ia.texto("oi")
        self.assertEqual(self.nuvem.sessoes[0].modelo, "gemini-3.8-live")


class Json(ComNuvem):
    def ler(self, resposta, padrao="padrão"):
        self.so_responde(PRIMEIRO, resposta)
        return ia.em_json("oi", padrao=padrao)

    def test_acha_o_json(self):
        for resposta, esperado in (
                ('```json\n{"a": 1}\n```', {"a": 1}),
                ('```\n[1, 2]\n```', [1, 2]),
                ('Aqui está:\n```json\n{"a": 1}\n```\nMais alguma coisa?', {"a": 1}),
                ('Claro! {"a": 1} Espero ajudar.', {"a": 1}),
                ('[{"a": 1}, {"b": 2}]', [{"a": 1}, {"b": 2}]),
                ('Os voos são [{"a": 1}, {"b": 2}].', [{"a": 1}, {"b": 2}]),
                ('Veja [1]: {"a": 1, "b": [2]}', {"a": 1, "b": [2]}),
                ('Troque {nome}. {"a": 1}', {"a": 1}),
                ('No intervalo [0, 10) fica {"a": 1}', {"a": 1}),
                ('{"texto": "chave } e [ soltas"} fim', {"texto": "chave } e [ soltas"}),
                ("[]", []), ("{}", {}), ("false", False), ("0", 0)):
            with self.subTest(resposta=resposta):
                self.assertEqual(self.ler(resposta), esperado)

    def test_sem_json_completo_volta_o_padrao(self):
        for resposta in ("null", '{"a": 1', "não sei", '{"voos": [{"a": 1}, {"b": 2}], "total": ',
                         '[1, {"a": 1}, ', '{"voos": [{"a": 1}],}', 'Eis: {"nome": "sem fim'):
            with self.subTest(resposta=resposta):
                self.assertEqual(self.ler(resposta), "padrão")
                self.assertNotIn(resposta, self.log.getvalue())

    def test_procura_tem_limite(self):
        for resposta in ("{" * 100_000, "[" * 100_000, "[1," * 33_000, '{"a":' * 20_000, '{"' * 50_000):
            antes = time.perf_counter()
            self.assertEqual(self.ler(resposta), "padrão")
            self.assertLess(time.perf_counter() - antes, 1.0)


class Conversa(ComNuvem):
    def test_escolha_do_usuario_e_reservas_em_ordem(self):
        self.assertEqual(ia.modelo_ao_vivo(), VOZ)
        self.assertTrue(ia.falhou_ao_vivo(VOZ, "429 RESOURCE_EXHAUSTED. {'error': {'code': 429}}"))
        self.assertEqual(ia.modelo_ao_vivo(), VOZ_31)
        self.assertTrue(ia.falhou_ao_vivo("gemini-3.1-flash-live-preview", NAO_EXISTE))
        self.assertEqual(ia.modelo_ao_vivo(), VOZ_25)
        self.assertTrue(ia.falhou_ao_vivo(VOZ_25, ErroDaApi(403, "PERMISSION_DENIED")))
        self.assertEqual(ia.modelo_ao_vivo(), VOZ, "todos descansando: volta o preferido")
        self.relogio.hora += 301
        self.assertEqual(ia.modelo_ao_vivo(), VOZ)
        self.assertEqual(ia.modelo_ao_vivo("vertex:gemini-3.1-flash-live-preview"), VOZ_31, "só restam as reservas")
        self.assertIn("gemini-3.8-live sai da conversa por 5 min", self.log.getvalue())

    def test_preferido_dado_por_quem_chama(self):
        self.assertEqual(ia.modelo_ao_vivo("gemini-2.0-live"), "models/gemini-2.0-live")

    def test_o_que_nao_e_do_modelo_nao_troca(self):
        for erro in ("timed out", "API key not valid. Please pass a valid API key.", TimeoutError(), SEM_NOME,
                     FORA_DO_AR, ErroDaApi(1007, None, "Request contains an invalid argument."), ""):
            with self.subTest(erro=erro):
                self.assertFalse(ia.falhou_ao_vivo(VOZ, erro))
        self.assertEqual(ia._descansos, {})

    def test_grupo_de_excecoes_e_aberto_ate_a_causa(self):
        dentro = ExceptionGroup("tarefas", [ErroDaApi(1011, None, "You exceeded your current quota")])
        self.assertTrue(ia.falhou_ao_vivo(VOZ, ExceptionGroup("fora", [ValueError("nada"), dentro])))

    def test_erro_de_verdade_do_sdk(self):
        from google.genai import errors
        for codigo, corpo in ((429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "x"}}),
                              (1011, "You exceeded your current quota"), (1008, "x is not found for API version")):
            with self.assertRaises(errors.APIError) as preso:
                errors.APIError.raise_error(codigo, corpo, None)
            self.assertTrue(ia.falhou_ao_vivo(VOZ, preso.exception), corpo)

    def test_sem_descobrir_ficam_as_reservas(self):
        with mock.patch("jarvis.provedores.descobrir.modelo_live", side_effect=OSError), \
                mock.patch("jarvis.provedores.descobrir.chave_da_voz", side_effect=OSError):
            self.assertEqual(ia.modelo_ao_vivo(), VOZ_31)

    def test_descanso_da_conversa_usa_a_chave_da_voz(self):
        with mock.patch("jarvis.provedores.descobrir.chave_da_voz", lambda: CHAVE_B):
            ia.falhou_ao_vivo(VOZ, COTA)
            self.assertEqual(ia.modelo_ao_vivo(), VOZ_31)
        self.assertEqual(ia.modelo_ao_vivo(), VOZ)


class ConsumoELog(ComNuvem):
    def test_contador_que_falha_nao_derruba_o_pedido(self):
        self.so_responde(PRIMEIRO)
        ia.ao_usar(lambda modelo, uso: 1 / 0)
        self.assertEqual(ia.texto("oi"), "ok")

    def test_vale_so_o_ultimo_contador(self):
        primeiro, segundo = [], []
        ia.ao_usar(lambda *uso: primeiro.append(uso))
        ia.ao_usar(lambda *uso: segundo.append(uso))
        ia.anotar_uso("m", Coisa(usage_metadata=7))
        ia.ao_usar(None)
        ia.anotar_uso("m", Coisa(usage_metadata=8))
        self.assertEqual((primeiro, segundo), ([], [("m", 7)]))

    def test_log_sem_chave_numa_linha_curta(self):
        outra = "AIza" "SyDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD"
        self.nuvem.sem_roteiro = ErroDaApi(500, "INTERNAL", f"chave {CHAVE_A}\nou {outra}\n" + "x" * 500)
        ia.chamar("segredo do usuário", ao_vivo=False)
        for linha in self.log.getvalue().splitlines():
            self.assertTrue(linha.startswith("[IA] gemini-"), linha)
            self.assertLess(len(linha), 220)
        for escondido in (CHAVE_A, outra, "segredo do usuário"):
            self.assertNotIn(escondido, self.log.getvalue())

    def test_console_que_nao_escreve_nao_derruba(self):
        class Estreito(io.StringIO):
            def write(self, texto):
                raise UnicodeEncodeError("charmap", texto, 0, 1, "não cabe")
        self.so_responde(FLASH_25)
        with contextlib.redirect_stdout(Estreito()):
            self.assertEqual(ia.texto("oi", ia.CAPAZ, ao_vivo=False), "ok")

    def test_tokens_recebe_o_consumo_e_cobra_o_audio(self):
        self.so_responde(PRIMEIRO)
        uso = Coisa(prompt_token_count=10, response_token_count=50, prompt_tokens_details=None,
                    response_tokens_details=[Coisa(modality="AUDIO", token_count=50)])
        self.nuvem.respostas[PRIMEIRO].usage_metadata = uso
        with mock.patch.object(tokens, "registrar") as registrar:
            tokens.ligar_gemini()
            ia.texto("oi")
        registrar.assert_called_once_with("ferramentas", texto_in=10, texto_out=0, audio_in=0, audio_out=50)
        self.assertGreater(tokens.custo("ferramentas", {"audio_out": 50}), 0)


if __name__ == "__main__":
    unittest.main()
