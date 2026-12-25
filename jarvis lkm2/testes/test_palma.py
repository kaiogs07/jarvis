"""Detector de duas palmas: abre com palmas de verdade, não com tecla + batida na mesa.

Os casos "falsos" reproduzem os pares que abriram a janela sozinha (dados/palma.log,
31/10 e 01/11/2026): pico e cauda de cada batida como o microfone registrou.
"""
from pathlib import Path
import sys, unittest
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "jarvis lkm2")]
import numpy as np
from jarvis.voz import palma

FATIA = 128  # 8 ms a 16 kHz


def _fatia(valor):
    """128 amostras cujo pico absoluto é `valor`."""
    x = np.full(FATIA, float(valor), dtype=np.float32)
    x[1::2] *= -1
    return x


def batida(pico, cauda):
    """Uma batida: ataque, queda e o que ainda soa entre 70 e 130 ms (a cauda)."""
    fatias = [pico, pico * .6, pico * .5, pico * .4]                 # 0-32 ms
    fatias += list(np.linspace(pico * .4, cauda, 5))                 # 32-72 ms
    fatias += [cauda] * 8                                            # 72-136 ms
    return [_fatia(v) for v in fatias]


def silencio(segundos, ruido=20):
    return [_fatia(ruido) for _ in range(int(segundos * 16000 / FATIA))]


def ouvir(*partes):
    disparos = []
    d = palma.DetectorPalma(lambda: disparos.append(1))
    sinal = np.concatenate(silencio(1.0) + [f for p in partes for f in p] + silencio(1.5))
    for i in range(0, sinal.size, 1024):   # quadros de 64 ms, como o microfone
        d.feed(sinal[i:i + 1024])
    return len(disparos)


def par(a, intervalo, b):
    """Duas batidas com `intervalo` segundos entre os ataques."""
    primeira = batida(*a)
    return primeira, silencio(intervalo - len(primeira) * FATIA / 16000), batida(*b)


class Palma(unittest.TestCase):
    def setUp(self):
        palma._LIGADO[:] = [False, 1e18]   # sem gravar diagnóstico

    def test_duas_palmas_abrem(self):
        self.assertEqual(ouvir(*par((22000, 1500), .35, (20000, 1800))), 1)
        self.assertEqual(ouvir(*par((12000, 900), .6, (16000, 1200))), 1)

    def test_pares_falsos_do_registro_nao_abrem(self):
        for a, intervalo, b in [((1767, 178), .23, (6158, 3062)),     # 01/11 11:58
                                ((2241, 220), .30, (8364, 207)),      # 01/11 12:02
                                ((4005, 559), .45, (10003, 1643)),    # 31/10 21:28:09
                                ((1356, 137), .40, (15166, 5374)),    # 31/10 21:28:15
                                ((4749, 356), .50, (14819, 3155))]:   # 31/10 16:30
            with self.subTest(a=a, b=b):
                self.assertEqual(ouvir(*par(a, intervalo, b)), 0)

    def test_batida_que_continua_soando_nao_conta(self):
        self.assertEqual(ouvir(*par((20000, 9000), .35, (20000, 9000))), 0)

    def test_ritmo_e_volume_de_palma(self):
        self.assertEqual(ouvir(*par((20000, 1000), 1.1, (20000, 1000))), 0)   # longe demais
        self.assertEqual(ouvir(*par((9000, 500), .4, (30000, 2000))), 0)      # 3x mais forte

    def test_barulho_no_meio_desfaz_o_par(self):
        # 31/10 21:20: batida forte, barulho que continua, outra batida forte.
        partes = [batida(23587, 980), silencio(.1), batida(30311, 20415), silencio(.1), batida(13356, 3975)]
        self.assertEqual(ouvir(*partes), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
