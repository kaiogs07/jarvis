"""Segurar para falar, com o teclado e o sistema simulados."""
from pathlib import Path
import contextlib, io, sys, threading, time, types, unittest
from unittest import mock
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'jarvis lkm2')]
from jarvis import plataforma
from jarvis.nucleo import tecla, tecla_mac

CTRL, ESPACO = 0x11, 0x20


def esperar(condicao, prazo=2.0):
    fim = time.monotonic() + prazo
    while not condicao():
        if time.monotonic() > fim:
            return False
        time.sleep(0.002)
    return True


class Base(unittest.TestCase):
    def sistema(self, nome):
        for ajuste in (mock.patch.multiple(plataforma, WINDOWS=nome == "win", MAC=nome == "mac", LINUX=nome == "linux"),
                       contextlib.redirect_stdout(io.StringIO())):
            valor = ajuste.__enter__()
            self.addCleanup(ajuste.__exit__, None, None, None)
        self.console = valor

    def segurar_para_falar(self, combinacao=None, ao_mudar=None):
        self.mudancas = []
        s = tecla.SegurarParaFalar(ao_mudar or self.mudancas.append, combinacao)
        self.addCleanup(s.parar)
        return s


class Nomes(Base):
    def test_windows_e_linux(self):
        for nome in ("win", "linux"):
            self.sistema(nome)
            self.assertEqual((tecla.rotulo(), tecla.sequencia_qt()), ("Ctrl+Espaço", "Ctrl+Space"))
            self.assertEqual((tecla.rotulo(("ctrl", "f9")), tecla.sequencia_qt(("ctrl", "f9"))), ("Ctrl+F9", "Ctrl+F9"))
        self.assertEqual(tecla.sequencia_qt(("shift", "insert")), "Shift+Ins")
        self.assertEqual(tecla.sequencia_qt(("capslock",)), "CapsLock")
        self.assertEqual(tecla.rotulo(("alt", "pause")), "Alt+Pause")

    def test_mac(self):
        self.sistema("mac")
        self.assertEqual((tecla.rotulo(), tecla.sequencia_qt()), ("⌃⌥Espaço", "Meta+Alt+Space"))
        self.assertEqual((tecla.rotulo(("ctrl", "f9")), tecla.sequencia_qt(("ctrl", "f9"))), ("⌃F9", "Meta+F9"))
        self.assertEqual(self.segurar_para_falar().rotulo, "⌃⌥Espaço")


class Windows(Base):
    def setUp(self):
        self.sistema("win")
        self.apertadas = set()
        self.leitura = lambda codigo: codigo in self.apertadas
        ajuste = mock.patch.object(tecla, "_apertada", lambda codigo: self.leitura(codigo))
        ajuste.start()
        self.addCleanup(ajuste.stop)

    def vigias(self):
        return sum(t.name == "tecla" for t in threading.enumerate())

    def test_segurar_e_soltar(self):
        s = self.segurar_para_falar()
        self.assertEqual((s.alcance, s.segurada), ("window", False))
        self.assertEqual(s.iniciar(), "global")
        self.apertadas = {CTRL, ESPACO}
        time.sleep(0.2)
        self.assertTrue(s.segurada)
        self.apertadas = {CTRL}
        self.assertTrue(esperar(lambda: len(self.mudancas) == 2, 0.2))
        self.assertEqual(self.mudancas, [True, False])

    def test_toque_curto_ou_tecla_sozinha(self):
        s = self.segurar_para_falar()
        s.iniciar()
        self.apertadas = {CTRL, ESPACO}
        time.sleep(0.03)
        self.apertadas = {CTRL}
        time.sleep(0.15)
        self.assertEqual(self.mudancas, [])

    def test_tecla_que_o_sistema_nao_conhece(self):
        s = self.segurar_para_falar(("ctrl", "pause"))
        self.assertEqual((s.iniciar(), self.vigias()), ("window", 0))

    def test_pinca_nao_cai_pela_vigia(self):
        s = self.segurar_para_falar()
        s.iniciar()
        s.segurar(True)
        time.sleep(0.3)
        self.assertTrue(s.segurada)
        self.assertEqual(self.mudancas, [True])

    def test_soltar_uma_fonte_com_a_outra_segura(self):
        s = self.segurar_para_falar()
        s.iniciar()
        self.apertadas = {CTRL, ESPACO}
        self.assertTrue(esperar(lambda: s.segurada))
        s.segurar(True)
        s.segurar(False)
        self.assertTrue(s.segurada)
        self.assertEqual(self.mudancas, [True])

    def test_leitura_que_falha_solta_o_microfone(self):
        s = self.segurar_para_falar()
        s.iniciar()
        self.apertadas = {CTRL, ESPACO}
        self.assertTrue(esperar(lambda: s.segurada))

        def falhar(_):
            raise OSError("sessão bloqueada")

        self.leitura = falhar
        self.assertTrue(esperar(lambda: self.mudancas == [True, False]))
        self.assertEqual((s.alcance, s.segurada), ("window", False))
        self.assertIn("sessão bloqueada", self.console.getvalue())

    def test_sem_acesso_ao_teclado(self):
        self.leitura = mock.Mock(side_effect=AttributeError("windll"))
        self.assertEqual(self.segurar_para_falar().iniciar(), "window")

    def test_iniciar_duas_vezes(self):
        s = self.segurar_para_falar()
        s.iniciar()
        self.assertEqual(s.iniciar(), "global")
        self.assertEqual(self.vigias(), 1)
        s.parar()
        self.assertEqual((self.vigias(), s.alcance), (0, "window"))

    def test_ao_mudar_que_levanta(self):
        def quebrar(valor):
            self.mudancas.append(valor)
            raise RuntimeError("janela fechada")

        s = self.segurar_para_falar(ao_mudar=quebrar)
        s.iniciar()
        self.apertadas = {CTRL, ESPACO}
        self.assertTrue(esperar(lambda: self.mudancas == [True]))
        self.apertadas = set()
        self.assertTrue(esperar(lambda: self.mudancas == [True, False]))
        self.assertEqual(s.alcance, "global")

    def test_parar_enquanto_segura(self):
        s = self.segurar_para_falar()
        s.iniciar()
        self.apertadas = {CTRL, ESPACO}
        self.assertTrue(esperar(lambda: s.segurada))
        partida = time.monotonic()
        s.parar()
        self.assertLess(time.monotonic() - partida, 1)
        self.assertEqual((self.mudancas, s.segurada), ([True, False], False))

    def test_parar_de_dentro_do_aviso(self):
        def ao_mudar(valor):
            self.mudancas.append(valor)
            if valor:
                s.parar()

        s = self.segurar_para_falar(ao_mudar=ao_mudar)
        s.iniciar()
        self.apertadas = {CTRL, ESPACO}
        self.assertTrue(esperar(lambda: self.mudancas == [True, False]))
        self.assertTrue(esperar(lambda: self.vigias() == 0))


class PelaJanela(Base):
    def setUp(self):
        self.sistema("linux")

    def test_avisa_so_o_que_muda(self):
        s = self.segurar_para_falar()
        self.assertEqual(s.iniciar(), "window")
        for valor in (True, True, False, True):
            s.segurar(valor)
        s.parar()
        s.parar()
        self.assertEqual(self.mudancas, [True, False, True, False])

    def test_parar_sem_iniciar(self):
        self.segurar_para_falar().parar()
        self.assertEqual(self.mudancas, [])

    def test_muitas_threads_nunca_repetem_o_aviso(self):
        s = self.segurar_para_falar()
        threads = [threading.Thread(target=lambda: [s.segurar(i % 2 == 0) for i in range(500)]) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        s.parar()
        self.assertTrue(all(a != b for a, b in zip(self.mudancas, self.mudancas[1:])))
        self.assertEqual((self.mudancas[0], self.mudancas[-1]), (True, False))


class Mac(Base):
    def setUp(self):
        self.sistema("mac")
        self.atalhos, self.modificadores, dono = [], 0, self
        aplicativo = types.ModuleType("jarvis.aplicativo")
        aplicativo.na_interface = lambda fn: fn()

        class Atalho:
            def __init__(self, tecla, modificadores):
                self.registro, self.apertado, self.solto = (tecla, modificadores), False, False
                dono.atalhos.append(self)

            def soltar(self):
                self.solto = True

        for ajuste in (mock.patch.dict(sys.modules, {"jarvis.aplicativo": aplicativo}),
                       mock.patch.object(tecla_mac, "_Atalho", Atalho),
                       mock.patch.object(tecla_mac, "_modificadores_agora", lambda: self.modificadores)):
            ajuste.__enter__()
            self.addCleanup(ajuste.__exit__, None, None, None)
        self.aplicativo = aplicativo

    def test_global(self):
        s = self.segurar_para_falar()
        self.assertEqual(s.iniciar(), "global")
        self.assertEqual(self.atalhos[0].registro, (0x31, 0x1800))      # ⌃⌥Espaço
        self.atalhos[0].apertado, self.modificadores = True, (1 << 18) | (1 << 19)
        self.assertTrue(esperar(lambda: self.mudancas == [True]))
        self.modificadores = 1 << 19                                    # soltou só a ⌃
        self.assertTrue(esperar(lambda: self.mudancas == [True, False]))
        s.parar()
        self.assertTrue(self.atalhos[0].solto)

    def test_reiniciar_solta_o_atalho_anterior(self):
        s = self.segurar_para_falar()
        s.iniciar()
        self.assertEqual(s.iniciar(), "global")
        self.assertEqual([a.solto for a in self.atalhos], [True, False])

    def test_fora_da_thread_principal_sem_janela(self):
        s, alcances = self.segurar_para_falar(), []
        t = threading.Thread(target=lambda: alcances.append(s.iniciar()))
        t.start()
        t.join()
        self.assertEqual((alcances, self.atalhos), (["window"], []))

    def test_janela_que_nao_atende(self):
        guardados = []
        self.aplicativo.na_interface = guardados.append
        with mock.patch.object(tecla_mac, "_PRAZO", 0.02):
            self.assertEqual(self.segurar_para_falar().iniciar(), "window")
        guardados[0]()                                                  # atendeu tarde: não registra mais
        self.assertEqual(self.atalhos, [])

    def test_combinacoes_que_nao_da_para_vigiar(self):
        for combinacao in (("space",), ("ctrl", "insert"), ("ctrl", "alt"), ("ctrl", "f8", "f9")):
            self.assertEqual(self.segurar_para_falar(combinacao).iniciar(), "window", combinacao)
        self.assertEqual(self.segurar_para_falar(("f9",)).iniciar(), "global")


class AtalhoDoCarbon(unittest.TestCase):
    """O registro de verdade, com um Carbon falso no lugar da biblioteca do sistema."""

    def carbon(self, resposta=0):
        carbon = mock.MagicMock()
        carbon.InstallEventHandler.return_value = 0
        carbon.RegisterEventHotKey.return_value = resposta
        carbon.GetEventKind.side_effect = lambda evento: evento

        def ler(_evento, _param, _tipo, _nada, _tamanho, _vazio, destino):
            destino._obj.signature = self.assinatura
            return 0

        carbon.GetEventParameter.side_effect = ler
        self.assinatura = tecla_mac._ASSINATURA
        return mock.patch.multiple(tecla_mac.ctypes, CDLL=mock.Mock(return_value=carbon))

    def test_apertar_e_soltar(self):
        with self.carbon():
            atalho = tecla_mac._Atalho(0x31, 0x1800)
        self.assertEqual((atalho._tratar(None, 5, None), atalho.apertado), (0, True))
        self.assertEqual((atalho._tratar(None, 6, None), atalho.apertado), (0, False))
        self.assinatura = 1                                             # o ⌃⌥M do modo reunião
        self.assertEqual((atalho._tratar(None, 5, None), atalho.apertado), (tecla_mac._EVENT_NOT_HANDLED, False))

    def test_atalho_de_outro_programa(self):
        with self.carbon(resposta=-9878), self.assertRaises(OSError):
            tecla_mac._Atalho(0x31, 0x1800)


if __name__ == '__main__':
    unittest.main()
