"""Visemas: a boca pela legenda, o ritmo pelo áudio."""
from pathlib import Path
import sys, threading, unittest
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'jarvis lkm2')]
import numpy as np
from jarvis.nucleo import visemas
from jarvis.nucleo.visemas import FluxoDeVisemas
from testes.sinais_de_voz import fala, int16

NEUTRO = (0.5, 0.5, 0.0)
FRASE = "Bom dia, senhor. A reunião das nove horas mudou para as dez da manhã, e a de quinta caiu."


def dizer(texto, medida=NEUTRO, quantos=20):
    fluxo = FluxoDeVisemas()
    fluxo.texto(texto)
    return fluxo.quadros([medida] * quantos, 0.02)


def pendentes(texto):
    fluxo = FluxoDeVisemas()
    fluxo.texto(texto)
    return fluxo.pendentes


def segundos_ate_esvaziar(vezes):
    fluxo = FluxoDeVisemas()
    for _ in range(vezes):
        fluxo.texto(FRASE + " ")
    passos = 0
    while fluxo.pendentes:
        fluxo.quadros([NEUTRO], 0.02)
        passos += 1
    return passos * 0.02


class Letras(unittest.TestCase):
    FAIXAS = {
        "a": ((0.70, 1.00), (-0.15, 0.15)), "e": ((0.40, 0.65), (0.20, 0.50)), "i": ((0.0, 0.40), (0.40, 1.0)),
        "o": ((0.40, 0.70), (-0.60, -0.30)), "u": ((0.0, 0.40), (-1.0, -0.45)), "s": ((0.0, 0.35), (0.20, 0.45)),
        **dict.fromkeys("mbp", ((0.0, 0.05), (-0.05, 0.05))), **dict.fromkeys("fv", ((0.0, 0.15), (0.0, 0.30))),
        **dict.fromkeys("ltkr", ((0.25, 0.50), (-0.20, 0.20))),
    }

    def test_forma_de_cada_letra(self):
        for letra, (abertura, largura) in self.FAIXAS.items():
            with self.subTest(letra):
                nivel, a, l = dizer(letra)[-1]
                self.assertEqual(nivel, 0.5)
                self.assertTrue(abertura[0] <= a <= abertura[1], a)
                self.assertTrue(largura[0] <= l <= largura[1], l)

    def test_mama_fecha_duas_vezes(self):
        trechos = []
        for _, abertura, _ in dizer("mama", quantos=40):
            estado = "fechada" if abertura <= 0.05 else "aberta" if abertura >= 0.70 else "meio"
            if not trechos or trechos[-1] != estado:
                trechos.append(estado)
        self.assertEqual(trechos, ["fechada", "aberta", "fechada", "aberta"])

    def test_labio_fechado_com_qualquer_audio(self):
        self.assertEqual(dizer("m", (1.0, 1.0, 1.0))[-1], (1.0, 0.0, 0.0))

    def test_ortografia_do_portugues(self):
        def primeira(palavra):
            return dizer(palavra, quantos=1)[0][1:]
        garganta, chiado = primeira("t"), primeira("s")
        for palavra in ("casa", "copo", "gato", "queijo", "guerra"):
            self.assertEqual(primeira(palavra), garganta, palavra)
        for palavra in ("cesta", "chave", "gente", "jarro"):
            self.assertEqual(primeira(palavra), chiado, palavra)
        self.assertEqual(primeira("hoje"), primeira("o"))
        formas = {"que": 2, "filho": 4, "banho": 4, "carro": 4, "ação": 4, "quase": 5}
        self.assertEqual({palavra: pendentes(palavra) for palavra in formas}, formas)

    def test_outros_alfabetos(self):
        for texto in ("Ação", "привет", "Καλημέρα", "Łódź", "ø", "ß"):
            self.assertGreater(pendentes(texto), 0, texto)
        for texto in ("你好世界", "مرحبا", "שלום", "สวัสดี", "12 345", "", ".", "...", " \n", None):
            self.assertEqual(pendentes(texto), 0, texto)
        self.assertEqual(dizer("你好世界", (0.4, 0.3, 0.6)), [(0.4, 0.3, 0.6)] * 20)


class Ritmo(unittest.TestCase):
    def test_sem_texto_vale_o_audio(self):
        fluxo = FluxoDeVisemas()
        self.assertEqual(fluxo.quadros([(0.4, 0.3, 0.6)] * 3, 0.02), [(0.4, 0.3, 0.6)] * 3)

    def test_depois_da_pausa_vale_o_audio(self):
        self.assertEqual(dizer("a.", (0.5, 0.9, 0.3), 40)[-1], (0.5, 0.9, 0.3))

    def test_silencio_nao_gasta_a_fila(self):
        fluxo = FluxoDeVisemas()
        fluxo.texto("mama")
        antes = fluxo.pendentes
        self.assertEqual(fluxo.quadros([(0, 0.8, 0.5), (-1, 0.8, 0.5)] * 3, 0.02), [(0, 0, 0)] * 6)
        self.assertEqual(fluxo.pendentes, antes)

    def test_velocidade(self):
        uma = segundos_ate_esvaziar(1)
        self.assertTrue(2.5 <= uma <= 5, uma)
        self.assertLess(segundos_ate_esvaziar(3), 3 * uma)

    def test_espaco_prolonga_e_nao_fecha(self):
        self.assertEqual(pendentes("a e"), 2)
        junto, separado = dizer("ae", quantos=12), dizer("a e", quantos=12)
        abertas = [sum(a > 0.7 for _, a, _ in q) for q in (junto, separado)]
        self.assertGreater(abertas[1], abertas[0])

    def test_fila_tem_teto(self):
        fluxo = FluxoDeVisemas()
        for _ in range(40):
            fluxo.texto(FRASE)
        self.assertEqual(fluxo.pendentes, 600)

    def test_zerar(self):
        fluxo = FluxoDeVisemas()
        fluxo.texto(FRASE)
        fluxo.quadros([NEUTRO] * 5, 0.02)
        fluxo.zerar()
        self.assertEqual(fluxo.pendentes, 0)
        self.assertEqual(fluxo.quadros([(0.5, 0.9, 0.3)], 0.02), [(0.5, 0.9, 0.3)])

    def test_faixas_e_tamanho(self):
        for texto in ("", "mais uma frase"):
            for nivel, abertura, largura in dizer(texto, (1.7, 3, -9)):
                self.assertTrue(nivel == 1 and 0 <= abertura <= 1 and -1 <= largura <= 1)
        self.assertEqual(FluxoDeVisemas().quadros([], 0.02), [])
        saida = dizer(FRASE, tuple(np.float32(x) for x in NEUTRO), 7)
        self.assertEqual(len(saida), 7)
        self.assertTrue(all(type(x) is float for quadro in saida for x in quadro))

    def test_zerar_de_outra_thread(self):
        fluxo, fim, erros = FluxoDeVisemas(), threading.Event(), []

        def zerar():
            try:
                while not fim.is_set():
                    fluxo.zerar()
            except Exception as exc:
                erros.append(exc)

        thread = threading.Thread(target=zerar)
        thread.start()
        for _ in range(300):
            fluxo.texto(FRASE)
            self.assertEqual(len(fluxo.quadros([NEUTRO] * 10, 0.02)), 10)
        fim.set()
        thread.join()
        self.assertEqual(erros, [])


class Medida(unittest.TestCase):
    def test_nivel(self):
        for rms, esperado in ((60, 0.0), (330, 0.106), (1330, 0.5), (2600, 1.0), (5000, 1.0)):
            self.assertAlmostEqual(visemas.nivel(np.full((480, 1), rms, np.int16)), esperado, 3)
        for ruim in (None, [], "texto", np.zeros(0)):
            self.assertEqual(visemas.nivel(ruim), 0.0)

    def test_tamanho_do_lote(self):
        som = int16(fala(np.arange(4800) / 24000, 120, "a", 3000))
        self.assertEqual(len(visemas.analisar(som, 24000)), 10)
        self.assertEqual(visemas.analisar(som[:1000], 24000), [])
        self.assertEqual(visemas.analisar(None, 24000), [])
        self.assertEqual(visemas.analisar("texto", 24000), [])
        self.assertEqual(visemas.analisar(np.zeros(4800, np.int16), 24000), [(0, 0, 0)] * 10)

    def test_vogais(self):
        medidas = {}
        for vogal in "aeiou":
            quadros = visemas.analisar(int16(fala(np.arange(4800) / 24000, 120, vogal, 3000)), 24000)
            self.assertTrue(all(q[0] == 1.0 for q in quadros))
            medidas[vogal] = [q[1:] for q in quadros]
        for passo in range(10):
            abertura = {v: medidas[v][passo][0] for v in "aeiou"}
            self.assertEqual("".join(sorted(abertura, key=abertura.get, reverse=True)), "aoeui")
            self.assertGreaterEqual(abertura["a"], 0.8)
            self.assertLessEqual(abertura["i"], 0.2)
            self.assertGreaterEqual(medidas["i"][passo][1], 0.6)
            self.assertLess(medidas["u"][passo][1], 0)

    def test_chiado_fecha_a_boca(self):
        t = np.arange(4800) / 24000
        vogal = fala(t, 120, "a", 1500)
        chiado = 6000 * np.sin(2 * np.pi * 5000 * t)
        so_vogal, com_chiado = (visemas.analisar(int16(s), 24000)[4][1] for s in (vogal, vogal + chiado))
        self.assertLess(com_chiado, so_vogal / 2)


if __name__ == '__main__':
    unittest.main()
