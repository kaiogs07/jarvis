"""Guarda de eco: cenas sintéticas de sala, sempre no formato do microfone, (1024, 1)."""
from pathlib import Path
import contextlib, functools, io, sys, threading, time, unittest
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'jarvis lkm2')]
import numpy as np
from jarvis.nucleo.eco import GuardaDeEco
from jarvis.nucleo.visemas import nivel
from testes.sinais_de_voz import int16, jarvis, pessoa_d, pessoa_p

BLOCO, LOTE = 1024, 4800
PARTIDA = 1000.0          # time.monotonic() nunca começa em zero


@functools.lru_cache
def jarvis_por(segundos, taxa):
    return jarvis(np.arange(int(segundos * taxa)) / taxa)


def cena(ganho=0.0, atraso=0.0, reflexo=0.0, ruido=20, pessoa=None, volume=2250, inicio=6.0, fim=9.0,
         duracao=9.0, jarvis_ate=None):
    """(o que o Jarvis tocou em 24 kHz, o que o microfone ouviu em 16 kHz)"""
    ate = jarvis_ate or duracao
    t = np.arange(int(duracao * 16000)) / 16000
    no_ar = jarvis_por(ate, 16000)
    mic = np.zeros(t.size)
    for i in range(9 if reflexo else 1):
        chegada = round((atraso + 0.037 * i) * 16000)
        copia = no_ar[:t.size - chegada]
        mic[chegada:chegada + copia.size] += reflexo ** i * copia
    mic = mic * (ganho(t) if callable(ganho) else ganho) + np.random.default_rng(7).normal(0, ruido, t.size)
    if pessoa:
        mic += np.where((t >= inicio) & (t < fim), pessoa(t, volume), 0.0)
    return int16(jarvis_por(ate, 24000)), int16(mic)


def acontecimentos(tocado, mic):
    """Lotes (instante do início) e blocos (instante do fim) na ordem em que o aplicativo os entrega."""
    lotes = [(i * LOTE / 24000, 0, tocado[i * LOTE:(i + 1) * LOTE]) for i in range(len(tocado) // LOTE)]
    blocos = [((i + 1) * BLOCO / 16000, 1, mic[i * BLOCO:(i + 1) * BLOCO]) for i in range(len(mic) // BLOCO)]
    return sorted(lotes + blocos, key=lambda a: a[:2])


def ouvir(guarda, tocado, mic, forma=(BLOCO, 1)):
    """[(fim do bloco, resposta)]"""
    respostas = []
    for quando, e_bloco, som in acontecimentos(tocado, mic):
        if e_bloco:
            respostas.append((quando, guarda.e_voz_do_usuario(som.reshape(forma), 16000, nivel(som),
                                                              PARTIDA + quando)))
        else:
            guarda.tocou(som, 24000, nivel(som), PARTIDA + quando)
    return respostas


def maior_sequencia(respostas):
    maior = atual = 0
    for _, voz in respostas:
        atual = atual + 1 if voz else 0
        maior = max(maior, atual)
    return maior


def um_bloco(som=None):
    t = np.arange(BLOCO) / 16000
    return int16(pessoa_d(t) if som is None else som).reshape(-1, 1)


class Cenas(unittest.TestCase):
    def conferir(self, falso_maximo, voz_minima, **como):
        guarda = GuardaDeEco()
        respostas = ouvir(guarda, *cena(**como))
        so_eco = [voz for q, voz in respostas if 1.1 < q <= 6]
        com_pessoa = [voz for q, voz in respostas if q - BLOCO / 16000 >= 6 - 1e-9]
        self.assertEqual((len(so_eco), len(com_pessoa)), (76, 46))
        self.assertFalse(any(voz for q, voz in respostas if q <= 1.1), "respondeu antes de aprender a sala")
        self.assertLessEqual(np.mean(so_eco), falso_maximo)
        self.assertGreaterEqual(np.mean(com_pessoa), voz_minima)
        return guarda

    def test_fone(self):
        self.conferir(0.0, 0.95, pessoa=pessoa_d)
        self.conferir(0.0, 0.95, pessoa=pessoa_d, volume=700)

    def test_mesa(self):
        self.conferir(0.03, 0.85, ganho=0.4, atraso=0.08, pessoa=pessoa_d)
        self.conferir(0.03, 0.85, ganho=0.4, atraso=0.08, pessoa=pessoa_d, volume=1500)
        self.conferir(0.03, 0.70, ganho=0.4, atraso=0.08, pessoa=pessoa_p)
        self.conferir(0.03, 0.55, ganho=0.4, atraso=0.08, pessoa=pessoa_d, volume=900)

    def test_atraso_longo(self):
        self.conferir(0.03, 0.85, ganho=0.4, atraso=0.3, pessoa=pessoa_d)

    def test_caixa_alta_com_reverberacao(self):
        self.conferir(0.05, 0.60, ganho=1.0, atraso=0.12, reflexo=0.5, pessoa=pessoa_d)
        guarda = self.conferir(0.05, 0.0, ganho=1.0, atraso=0.12, reflexo=0.7, ruido=150, pessoa=pessoa_d)
        self.assertGreater(guarda.limiar, 0.15)          # aprendeu que ali o eco sobra mais

    def test_cauda_da_resposta(self):
        respostas = ouvir(GuardaDeEco(), *cena(ganho=0.4, atraso=0.08, pessoa=pessoa_d, jarvis_ate=6.0,
                                               inicio=6.4, fim=7.4))
        self.assertFalse(any(voz for q, voz in respostas if q <= 6.4))
        da_pessoa = [voz for q, voz in respostas if q > 6.4][:15]
        self.assertTrue(any(da_pessoa[:3]))
        self.assertGreaterEqual(np.mean(da_pessoa), 0.8)

    def test_volume_muda(self):
        respostas = ouvir(GuardaDeEco(), *cena(ganho=lambda t: np.where(t < 4, 0.0, 0.6), atraso=0.08, duracao=10.0))
        self.assertLessEqual(maior_sequencia(respostas), 29)
        self.assertLessEqual(np.mean([voz for q, voz in respostas if q > 7]), 0.05)

    def test_sala_que_piora_muito_e_reaprendida(self):
        """Fone trocado por caixa com ventilador do lado: tudo parece voz até a guarda desistir do que sabia."""
        tocado, mic = cena(ganho=lambda t: np.where(t < 2, 0.0, 0.4), atraso=0.08, duracao=9.0)
        mic = mic.astype(float)
        mic[32000:] += np.random.default_rng(3).normal(0, 600, mic.size - 32000)
        respostas = ouvir(GuardaDeEco(), tocado, int16(mic))
        self.assertGreater(maior_sequencia(respostas), 29)
        self.assertLess(maior_sequencia(respostas), 65)
        self.assertLessEqual(np.mean([voz for q, voz in respostas if q > 7.2]), 0.05)

    def test_quem_fala_muito_nao_e_cortado(self):
        """De fone, a voz da pessoa não tem nada do Jarvis: falar 7 s seguidos não é sala que mudou."""
        respostas = ouvir(GuardaDeEco(), *cena(pessoa=pessoa_d, inicio=2.0, fim=9.0))
        self.assertGreaterEqual(np.mean([voz for q, voz in respostas if q > 2.07]), 0.95)

    def test_vetor_e_matriz_respondem_igual(self):
        sons = cena(ganho=0.4, atraso=0.08, pessoa=pessoa_d, inicio=2.5, duracao=4.0)
        em_vetor = ouvir(GuardaDeEco(), *sons, forma=(BLOCO,))
        self.assertEqual(em_vetor, ouvir(GuardaDeEco(), *sons))
        self.assertTrue(any(voz for _, voz in em_vetor))

    def test_entrega_adiantada_e_irregular(self):
        """A placa guarda som: os primeiros lotes chegam juntos e os outros com atraso variável."""
        tocado, mic = cena(ganho=0.4, atraso=0.2, pessoa=pessoa_d, inicio=4.0, duracao=6.0)
        sorteio, guarda, respostas = np.random.default_rng(5), GuardaDeEco(), []
        entregas = [(max(0.0, q - 0.15) + sorteio.uniform(0, 0.02) if not b else q, b, som)
                    for q, b, som in acontecimentos(tocado, mic)]
        for q, e_bloco, som in sorted(entregas, key=lambda a: a[:2]):
            if e_bloco:
                respostas.append((q, guarda.e_voz_do_usuario(som.reshape(-1, 1), 16000, nivel(som), q)))
            else:
                guarda.tocou(som, 24000, nivel(som), q)
        self.assertLessEqual(np.mean([voz for q, voz in respostas if 1.2 < q <= 4]), 0.03)
        self.assertGreaterEqual(np.mean([voz for q, voz in respostas if q > 4.07]), 0.85)


class Bordas(unittest.TestCase):
    def test_sem_nada_tocado(self):
        guarda = GuardaDeEco()
        self.assertTrue(guarda.e_voz_do_usuario(um_bloco(), 16000, 0.3))
        self.assertFalse(guarda.e_voz_do_usuario(um_bloco(), 16000, 0.05))

    def test_so_silencio_tocado(self):
        guarda = GuardaDeEco()
        guarda.tocou(np.zeros(LOTE, np.int16), 24000, 0.0, 10.0)
        self.assertTrue(guarda.e_voz_do_usuario(um_bloco(), 16000, 0.3, 10.2))

    def test_lote_velho_ou_do_futuro_nao_entra(self):
        som = jarvis(np.arange(LOTE) / 24000)
        mesmo = um_bloco(jarvis(np.arange(BLOCO) / 16000))
        guarda = GuardaDeEco()
        guarda.tocou(int16(som), 24000, 0.8, 0.0)
        self.assertTrue(guarda.e_voz_do_usuario(mesmo, 16000, 0.8, 2.0))
        guarda.tocou(int16(som), 24000, 0.8, 5.0)
        self.assertTrue(guarda.e_voz_do_usuario(mesmo, 16000, 0.8, 4.9))
        self.assertFalse(guarda.e_voz_do_usuario(mesmo, 16000, 0.8, 5.2))

    def test_bloco_invalido_nunca_passa(self):
        guarda = GuardaDeEco()
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            for ruim in (None, "texto", "outro texto", [], np.zeros(0), np.ones(10), np.zeros((BLOCO, 1), np.int16),
                         np.full(BLOCO, np.nan)):
                self.assertFalse(guarda.e_voz_do_usuario(ruim, 16000, 0.5))
            self.assertFalse(guarda.e_voz_do_usuario(um_bloco(), 16000, None))
            for ruim in (None, "texto", []):
                guarda.tocou(ruim, 24000, 0.5)
            guarda.tocou(np.ones(LOTE), 0, 0.5)
        # O erro é engolido, mas aparece: uma linha por tipo, não uma por bloco.
        self.assertEqual(saida.getvalue().count("ValueError"), 1)

    def test_taxa_diferente_no_microfone(self):
        guarda = GuardaDeEco()
        guarda.tocou(int16(jarvis(np.arange(LOTE) / 24000)), 24000, 0.8, 0.0)
        mesmo = int16(jarvis(np.arange(3072) / 48000))
        for _ in range(16):
            guarda.e_voz_do_usuario(mesmo, 48000, 0.8, 0.2)
        self.assertEqual(guarda.limiar, 0.15)            # em 48 kHz o eco continua sendo reconhecido como eco


class Sala(unittest.TestCase):
    def test_recem_criada(self):
        guarda = GuardaDeEco()
        self.assertFalse(guarda.calibrada)
        self.assertTrue(guarda.confiavel)
        self.assertGreaterEqual(guarda.limiar, 0.15)
        self.assertEqual(guarda.blocos_necessarios, 5)

    def test_fone_calibra(self):
        guarda = GuardaDeEco()
        ouvir(guarda, *cena(duracao=2.0))
        self.assertTrue(guarda.calibrada)

    def test_sala_sem_correspondencia_pede_mais_blocos(self):
        guarda = GuardaDeEco()
        ouvir(guarda, *cena(ruido=900, duracao=2.0))     # só ruído alto: nada do que toca explica o que se ouve
        self.assertFalse(guarda.confiavel)
        self.assertEqual(guarda.blocos_necessarios, 12)

    def test_zerar_mantem_a_sala(self):
        guarda = GuardaDeEco()
        ouvir(guarda, *cena(ganho=1.0, atraso=0.12, reflexo=0.7, ruido=150, duracao=3.0))
        antes = guarda.calibrada, guarda.limiar
        self.assertTrue(antes[0])
        guarda.zerar()
        guarda.zerar()
        self.assertEqual((guarda.calibrada, guarda.limiar), antes)
        self.assertTrue(guarda.e_voz_do_usuario(um_bloco(), 16000, 0.3, PARTIDA + 3))
        guarda.zerar(sala=True)
        self.assertFalse(guarda.calibrada)
        self.assertEqual(guarda.limiar, 0.15)


class Custo(unittest.TestCase):
    def test_cabe_na_thread_do_microfone(self):
        tocado, mic = cena(ganho=0.4, atraso=0.08, duracao=2.0, pessoa=pessoa_d, inicio=0.0)
        guarda = GuardaDeEco()
        for i in range(9):
            guarda.tocou(tocado[i * LOTE:(i + 1) * LOTE], 24000, 0.8, i * 0.2)
        blocos = [mic[i * BLOCO:(i + 1) * BLOCO].reshape(-1, 1) for i in range(24, 28)]
        rodadas = []
        for _ in range(10):
            partida = time.perf_counter()
            for i in range(100):
                guarda.e_voz_do_usuario(blocos[i % 4], 16000, 0.8, 1.8)
            rodadas.append(time.perf_counter() - partida)
        # A melhor rodada mede o filtro; as outras, também o que mais o computador estava fazendo.
        self.assertLessEqual(min(rodadas), 100 * 0.004)

    def test_duas_threads(self):
        tocado, mic = cena(ganho=0.4, atraso=0.08, duracao=2.0)
        guarda, fim, erros = GuardaDeEco(), time.monotonic() + 1.0, []

        def tocar():
            try:
                while time.monotonic() < fim:
                    guarda.tocou(tocado[:LOTE], 24000, 0.8)
                    time.sleep(0.001)
            except Exception as exc:
                erros.append(exc)

        with contextlib.redirect_stdout(io.StringIO()) as saida:
            thread = threading.Thread(target=tocar)
            thread.start()
            while time.monotonic() < fim:
                guarda.e_voz_do_usuario(mic[:BLOCO].reshape(-1, 1), 16000, 0.5)
                guarda.zerar()
            thread.join()
        self.assertEqual((erros, saida.getvalue()), ([], ""))


if __name__ == '__main__':
    unittest.main()
