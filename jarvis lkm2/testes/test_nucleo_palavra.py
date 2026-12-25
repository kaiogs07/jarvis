"""Palavra de ativação: a escuta com um modelo de mentira e, à parte, os arquivos que vão no aplicativo."""
from pathlib import Path
import contextlib, io, socket, subprocess, sys, tempfile, threading, time, unittest, wave
from unittest import mock
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'jarvis lkm2')]
import numpy as np
from jarvis import ajustes
from jarvis.nucleo import palavra


def esperar(condicao, prazo=3.0):
    fim = time.monotonic() + prazo
    while not condicao():
        if time.monotonic() > fim:
            return False
        time.sleep(0.002)
    return True


class Disco(unittest.TestCase):
    """O modelo vem no aplicativo; o da pessoa pode tomar o lugar dele."""

    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.escolha = ""
        for ajuste in (mock.patch.object(ajustes, "carregar", lambda *_: {"palavra": {"modelo": self.escolha}}),
                       mock.patch.object(socket, "socket", side_effect=AssertionError("internet")),
                       mock.patch.object(subprocess, "Popen", side_effect=AssertionError("processo de verdade")),
                       contextlib.redirect_stdout(io.StringIO())):
            ajuste.__enter__()
            self.addCleanup(ajuste.__exit__, None, None, None)

    def onnx(self, nome="Meu Jarvis.onnx"):
        arquivo = self.pasta / nome
        arquivo.write_bytes(b"x")
        return str(arquivo)

    def test_vem_pronto(self):
        for escolha in ("", "jarvis", "hey_jarvis"):       # o último é o que os ajustes antigos têm guardado
            self.escolha = escolha
            self.assertTrue(palavra.pronto(), escolha)
            self.assertEqual(palavra.instalar(log=lambda _: None), (True, "Palavra de ativação pronta."))

    def test_o_da_pessoa(self):
        self.escolha = self.onnx()
        self.assertTrue(palavra.pronto())
        for ruim in ("/nao/existe.onnx", "https://exemplo.invalid/x.onnx", "//servidor/pasta/x.onnx",
                     "\\\\servidor\\x.onnx"):
            self.escolha = ruim
            self.assertFalse(palavra.pronto(), ruim)
            certo, frase = palavra.instalar()
            self.assertFalse(certo)
            self.assertIn(".onnx", frase)
            self.assertNotIn(ruim, frase)

    def test_instalacao_pela_metade(self):
        with mock.patch.object(palavra, "_BASE", self.pasta / "sumiu.onnx"):
            self.assertFalse(palavra.pronto())
            self.assertIn("Instale de novo", palavra.instalar()[1])
            with self.assertRaisesRegex(RuntimeError, "faltam arquivos"):
                palavra._carregar("")

    def test_ajustes_ilegiveis(self):
        with mock.patch.object(ajustes, "carregar", side_effect=OSError("segredo")):
            self.assertFalse(palavra.pronto())
            certo, frase = palavra.instalar()
        self.assertFalse(certo)
        self.assertNotIn("segredo", frase)


class DeVerdade(unittest.TestCase):
    """Os arquivos que vão no aplicativo, com som de verdade."""

    @classmethod
    def setUpClass(cls):
        cls.modelo = palavra._carregar("")
        with wave.open(str(Path(__file__).with_name("jarvis-dito.wav"))) as som:
            cls.dito = np.frombuffer(som.readframes(som.getnframes()), np.int16)

    def ouvir(self, som):
        self.modelo.reset()
        return [self.modelo.predict(fatia)["jarvis"] for fatia in som[:som.size // 1280 * 1280].reshape(-1, 1280)]

    def test_ouve_o_nome(self):
        self.assertGreater(max(self.ouvir(self.dito)), palavra.LIMIAR)

    def test_silencio_e_ruido_nao_acordam(self):
        ruido = np.random.default_rng(1).normal(0, 3000, 16000 * 4).clip(-32768, 32767).astype(np.int16)
        for som in (np.zeros(16000 * 3, np.int16), ruido, self.dito[::-1]):
            self.assertLess(max(self.ouvir(som)), palavra.LIMIAR)

    def test_o_corte_em_fatias_nao_muda_a_conta(self):
        inteiro = np.concatenate((np.zeros(240, np.float32), self.dito[:12800].astype(np.float32) / 32768))
        quadros = np.lib.stride_tricks.sliding_window_view(inteiro, 400)[::160] * self.modelo._curva
        certo = np.log(np.abs(np.fft.rfft(quadros, 512)) @ self.modelo._pesos + 1e-3)
        self.ouvir(self.dito[:12800])
        np.testing.assert_allclose(self.modelo._espectro, certo[-76:], atol=1e-4)

    def test_modelo_de_outra_base(self):
        with self.assertRaisesRegex(RuntimeError, "outra base"):
            palavra._Modelo(palavra._BASE)


class ModeloFalso:
    """Anota cada fatia e devolve a nota combinada; `trava` o deixa preso no meio da conta."""

    def __init__(self, *notas):
        self.notas, self.fatias, self.passos = list(notas), [], []
        self.livre = threading.Event()
        self.livre.set()
        self.erro = None

    def reset(self):
        self.passos.append("limpo")

    def predict(self, fatia):
        self.fatias.append(fatia.copy())
        self.passos.append("fatia")
        self.livre.wait(5)
        if self.erro:
            raise self.erro
        return {"jarvis": self.notas.pop(0) if self.notas else 0.0}


class Escutar(unittest.TestCase):
    def ligar(self, *notas, ao_ouvir=None):
        self.modelo, self.linhas, self.ouvidas = ModeloFalso(*notas), [], []
        detector = palavra.Detector(ao_ouvir or (lambda: self.ouvidas.append(1)), log=self.linhas.append,
                                    limiar=0.35)
        carga = mock.patch.object(palavra, "_carregar", lambda _: self.modelo)
        carga.start()
        self.addCleanup(carga.stop)
        self.addCleanup(detector.parar)
        self.addCleanup(self.modelo.livre.set)
        self.assertTrue(detector.iniciar())
        return detector

    def alimentar(self, detector, blocos, valor=1000, tamanho=1024):
        """Um bloco de cada vez, no passo em que o detector consome."""
        for _ in range(blocos):
            detector.alimentar(np.full((tamanho, 1), valor, np.int16))
            esperar(lambda: not detector._escuta._fila)

    def fatias(self, quantas):
        self.assertTrue(esperar(lambda: len(self.modelo.fatias) >= quantas), len(self.modelo.fatias))
        time.sleep(0.03)
        self.assertEqual(len(self.modelo.fatias), quantas)
        return self.modelo.fatias

    def test_fatias_de_80_ms(self):
        self.alimentar(self.ligar(), 10)
        self.assertEqual([f.shape for f in self.fatias(8)], [(1280,)] * 8)
        self.assertEqual(self.modelo.fatias[0].dtype, np.int16)

    def test_ganho(self):
        for pico, visto in ((900, 9000), (300, 6000), (100, 100), (20000, 20000), (-32768, -32768)):
            with self.subTest(pico):
                self.alimentar(self.ligar(), 1, pico, 1280)
                self.assertTrue((self.fatias(1)[0] == visto).all())

    def test_pico_cai_aos_poucos(self):
        detector = self.ligar()
        self.alimentar(detector, 1, 10000, 1280)
        self.alimentar(detector, 2, 900, 1280)
        self.assertEqual([int(f[0]) for f in self.fatias(3)], [10000, 900, 900])   # 9700 e 9409: ainda acima do alvo
        self.alimentar(detector, 40, 900, 1280)
        self.assertGreater(int(self.fatias(43)[-1][0]), 2500)

    def test_limiar_e_registro(self):
        self.alimentar(self.ligar(0.05, 0.1, 0.34), 3, 1200, 1280)
        self.fatias(3)
        self.assertEqual(self.linhas, ["score 0.10 pico 1200", "score 0.34 pico 1200"])
        self.assertEqual(self.ouvidas, [])
        self.alimentar(self.ligar(0.35), 1, tamanho=1280)
        self.assertTrue(esperar(lambda: self.ouvidas))
        self.assertEqual(self.ouvidas, [1])

    def test_vale_a_maior_nota(self):
        detector = self.ligar()
        self.modelo.predict = lambda _: {"a": 0.1, "b": 0.6}
        self.alimentar(detector, 1, tamanho=1280)
        self.assertTrue(esperar(lambda: self.ouvidas))

    def test_disparo_joga_fora_o_que_havia(self):
        detector = self.ligar(0.9)
        self.modelo.livre.clear()
        for _ in range(5):
            detector.alimentar(np.ones((1280, 1), np.int16))
        self.modelo.livre.set()
        self.assertTrue(esperar(lambda: self.ouvidas))
        self.fatias(1)

    def test_uma_palavra_um_aviso(self):
        self.alimentar(self.ligar(0.2, 0.9, 1.0, 0.9, 0.1, 0.8), 6, tamanho=1280)
        self.fatias(6)
        self.assertEqual(self.ouvidas, [1, 1])

    def test_intervalo_limpa_o_modelo(self):
        detector = self.ligar()
        self.alimentar(detector, 1, 500)                 # sobra um pedaço de fatia
        time.sleep(0.45)
        self.alimentar(detector, 1, 900, 1280)
        self.fatias(1)
        self.assertEqual(self.modelo.passos, ["limpo", "fatia"])
        self.assertTrue((self.modelo.fatias[0] == 9000).all())

    def test_modelo_travado(self):
        detector = self.ligar()
        self.alimentar(detector, 1, 1, 1280)
        self.fatias(1)
        self.modelo.livre.clear()
        maior = 0.0
        for i in range(47):                              # 3 s de microfone
            bloco = np.full((1024, 1), 10_000 + i, np.int16)
            partida = time.perf_counter()
            detector.alimentar(bloco)
            maior = max(maior, time.perf_counter() - partida)
            if i == 1:
                self.assertTrue(esperar(lambda: len(self.modelo.fatias) == 2))
        self.assertLess(maior, 0.005)
        self.modelo.livre.set()
        self.fatias(3)
        self.assertEqual(self.modelo.passos[-2:], ["limpo", "fatia"])
        self.assertGreaterEqual(int(self.modelo.fatias[-1].min()), 10_000 + 45)

    def test_atraso_pequeno_nao_descarta(self):
        detector = self.ligar()
        self.modelo.livre.clear()
        for _ in range(20):
            detector.alimentar(np.ones((1024, 1), np.int16))
        self.modelo.livre.set()
        self.fatias(16)
        self.assertNotIn("limpo", self.modelo.passos)

    def test_ao_ouvir_que_levanta(self):
        def quebrar():
            self.ouvidas.append(1)
            raise RuntimeError("janela fechada")

        detector = self.ligar(0.9, 0.0, 0.9, ao_ouvir=quebrar)
        self.alimentar(detector, 3, tamanho=1280)
        self.assertTrue(esperar(lambda: len(self.ouvidas) == 2))
        self.assertTrue(detector.pronto)
        self.assertEqual(sum("janela fechada" in linha for linha in self.linhas), 1)

    def test_erro_do_modelo_repetido_vira_uma_linha(self):
        detector = self.ligar()
        self.modelo.erro = ValueError("conta errada")
        self.alimentar(detector, 5, tamanho=1280)
        self.fatias(5)
        self.assertEqual(len(self.linhas), 1)
        self.modelo.erro = None
        self.modelo.notas = [0.9]
        self.alimentar(detector, 1, tamanho=1280)
        self.assertTrue(esperar(lambda: self.ouvidas))

    def test_quadro_e_copiado(self):
        detector = self.ligar()
        self.modelo.livre.clear()
        quadro = np.full((1280, 1), 20000, np.int16)
        detector.alimentar(quadro)
        detector.alimentar(quadro)
        quadro[:] = 0
        self.modelo.livre.set()
        self.assertTrue(all((f == 20000).all() for f in self.fatias(2)))

    def test_quadro_invalido(self):
        detector = self.ligar()
        for ruim in (None, "texto", [[1], [2, 3]]):
            detector.alimentar(ruim)
        self.assertTrue(detector.pronto)

    def test_duas_partidas_juntas(self):
        cargas, respostas = [], []

        def carregar(_):
            cargas.append(1)
            time.sleep(0.05)
            return ModeloFalso()

        detector = palavra.Detector(lambda: None)
        antes = sum(t.name == "palavra" for t in threading.enumerate())
        with mock.patch.object(palavra, "_carregar", carregar):
            threads = [threading.Thread(target=lambda: respostas.append(detector.iniciar())) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual((len(cargas), respostas), (1, [True, True]))
        self.assertEqual(sum(t.name == "palavra" for t in threading.enumerate()) - antes, 1)
        detector.parar()

    def test_parar_e_voltar(self):
        detector = palavra.Detector(lambda: None)
        detector.alimentar(np.ones(1280, np.int16))
        detector.parar()
        detector.parar()
        self.assertFalse(detector.pronto)
        detector = self.ligar()
        primeira = detector._escuta
        detector.parar()
        self.assertFalse(detector.pronto or primeira.is_alive())
        detector.alimentar(np.ones(1280, np.int16))
        self.assertTrue(detector.iniciar())
        self.assertIsNot(detector._escuta, primeira)
        self.alimentar(detector, 1, tamanho=1280)
        self.fatias(1)

    def test_parar_de_dentro_do_aviso(self):
        detector = self.ligar(0.9, ao_ouvir=lambda: (detector.parar(), self.ouvidas.append(1)))
        escuta = detector._escuta
        self.alimentar(detector, 1, tamanho=1280)
        self.assertTrue(esperar(lambda: self.ouvidas and not escuta.is_alive()))
        self.assertFalse(detector.pronto)

    def test_modelo_que_nao_carrega(self):
        linhas, avisos = [], []
        detector = palavra.Detector(lambda: None, log=linhas.append, avisar=avisos.append)
        with mock.patch.object(palavra, "_carregar", side_effect=RuntimeError("faltam arquivos")), \
                mock.patch.object(palavra, "_escolhido", return_value="jarvis"):
            self.assertFalse(detector.iniciar())
        self.assertFalse(detector.pronto)
        self.assertEqual(len(avisos), 1)
        self.assertIn("botão", avisos[0])
        self.assertIn("faltam arquivos", linhas[0])


if __name__ == '__main__':
    unittest.main()
