"""Lista de microfones e alto-falantes, com um sounddevice de mentira."""
from pathlib import Path
import contextlib, io, sys, threading, time, types, unittest
from unittest import mock
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'jarvis lkm2')]
from jarvis import plataforma
from jarvis.nucleo import dispositivos

ALTO_FALANTE = "Alto-falantes (Realtek(R) Audio High Def)"
MICROFONE = "Microfone (USB Audio Device)"
WINDOWS = ("MME", "Windows DirectSound", "Windows WASAPI")
PLACA_WINDOWS = [                                       # nome, entradas, saídas, sistema de som
    ("Mapeador de som da Microsoft - Input", 2, 0, 0),
    (ALTO_FALANTE[:31], 0, 2, 0),
    ("Driver primário de captura de som", 2, 0, 1),
    (MICROFONE, 1, 0, 1),
    (ALTO_FALANTE, 0, 2, 1),
    ("Fone (7.1 Surround Sound)", 0, 8, 0),
    ("", 2, 0, 2),
    ("AirPods Pro", 1, 2, 1),
]


class SomFalso(types.ModuleType):
    """Placa simulada: guarda o que foi aberto e sabe falhar onde o teste pedir."""

    def __init__(self, placa, sistemas, mudos=()):
        super().__init__("sounddevice")
        self.placa, self.sistemas, self.mudos = list(placa), sistemas, set(mudos)
        self.surdos = set()                              # microfones que abrem e não entregam som
        self.nao_abrem, self.falham_uma_vez = set(), set()
        self.leituras, self.abertos, self.vivos, self.reinicios = 0, [], [], 0
        self._initialized = 1
        dono = self

        class Fluxo:
            def __init__(self, device, samplerate, channels, dtype, blocksize, callback=None):
                assert (channels, dtype, blocksize) == (1, "int16", 1024)
                if device in dono.nao_abrem:
                    raise OSError("não abre")
                self.device, self.taxa, self.callback, self.closed = device, samplerate, callback, False
                dono.abertos.append((device, samplerate))
                dono.vivos.append(self)

            def start(self):
                if self.device in dono.falham_uma_vez:
                    dono.falham_uma_vez.discard(self.device)
                    raise OSError("ocupado")
                if self.callback and self.device not in dono.surdos:
                    self.callback(None, round(dispositivos._PROVA_ENTRADA * self.taxa), None, None)

            def write(self, dados):
                if self.device not in dono.mudos:
                    time.sleep(len(dados) / 2 / self.taxa)

            def close(self):
                self.closed = True

        self.InputStream = type("InputStream", (Fluxo,), {})
        self.RawOutputStream = type("RawOutputStream", (Fluxo,), {})
        self.RawInputStream = type("RawInputStream", (Fluxo,), {})
        self.OutputStream = type("OutputStream", (Fluxo,), {})

    def query_devices(self):
        self.leituras += 1
        time.sleep(0.02)
        return [{"name": n, "max_input_channels": e, "max_output_channels": s, "hostapi": h}
                for n, e, s, h in self.placa]

    def query_hostapis(self):
        return tuple({"name": n, "default_input_device": -1, "default_output_device": -1} for n in self.sistemas)

    def _terminate(self):
        self._initialized = 0

    def _initialize(self):
        self._initialized, self.reinicios = 1, self.reinicios + 1


class Base(unittest.TestCase):
    def ligar(self, sistema, placa, sistemas, mudos=()):
        som = SomFalso(placa, sistemas, mudos)
        self.console = io.StringIO()
        for ajuste in (mock.patch.dict(sys.modules, sounddevice=som),
                       mock.patch.multiple(plataforma, WINDOWS=sistema == "win", MAC=sistema == "mac",
                                           LINUX=sistema == "linux"),
                       mock.patch.multiple(dispositivos, _PROVA_SAIDA=0.06, _PROVA_ENTRADA=0.03,
                                           _catalogo=dispositivos._Catalogo()),
                       contextlib.redirect_stdout(self.console)):
            ajuste.__enter__()
            self.addCleanup(ajuste.__exit__, None, None, None)
        self.addCleanup(lambda: self.assertTrue(all(f.closed for f in som.vivos), "fluxo de prova ficou aberto"))
        return som

    def windows(self):
        return self.ligar("win", PLACA_WINDOWS, WINDOWS, mudos=(4, 7))


class Windows(Base):
    def test_listas(self):
        self.windows()
        self.assertEqual(dispositivos.listar("input"), [MICROFONE, "AirPods Pro"])
        self.assertEqual(dispositivos.listar("output"), [ALTO_FALANTE, "Fone (7.1 Surround Sound)"])
        self.assertEqual(dispositivos.listar("outro"), [])

    def test_resolver(self):
        self.windows()
        for nome, tipo, esperado in ((ALTO_FALANTE, "output", 1), (MICROFONE, "input", 3), ("AirPods Pro", "input", 7),
                                     ("AirPods", "input", None), ("Microfone que sumiu", "input", None),
                                     ("Driver primário de captura de som", "input", None),
                                     ("Mapeador de som da Microsoft - Input", "input", None),
                                     (ALTO_FALANTE, "input", None), ("AirPods Pro", "outro", None)):
            with self.subTest(nome, tipo=tipo):
                self.assertEqual(dispositivos.resolver(nome, tipo), esperado)
        self.assertIn("Microfone que sumiu", self.console.getvalue())

    def test_padrao_nem_consulta_a_placa(self):
        som = self.windows()
        for nome in ("", "  ", None, dispositivos.PADRAO_DO_SISTEMA, "System default"):
            self.assertIsNone(dispositivos.resolver(nome, "input"))
        self.assertEqual((som.leituras, som.abertos), (0, []))

    def test_aparelho_que_deixou_de_abrir(self):
        som = self.windows()
        self.assertEqual(dispositivos.resolver(MICROFONE, "input"), 3)
        som.nao_abrem.add(3)
        self.assertIsNone(dispositivos.resolver(MICROFONE, "input"))
        dispositivos.configurar(16_000, 24_000)
        self.assertEqual(dispositivos.listar("input"), ["AirPods Pro"])

    def test_saida_muda_nao_e_escolhida_nem_na_falta_de_outra(self):
        som = self.windows()
        som.nao_abrem.update({1, 5})                     # só sobra o DirectSound mudo
        self.assertEqual(dispositivos.listar("output"), [])
        self.assertIsNone(dispositivos.resolver(ALTO_FALANTE, "output"))

    def test_entrada_que_nao_entrega_som(self):
        placa = [("Microfone (USB)", 1, 0, 1), ("Microfone (USB)", 1, 0, 0)]
        som = self.ligar("win", placa, WINDOWS)
        som.surdos.add(0)
        self.assertEqual(dispositivos.listar("input"), ["Microfone (USB)"])
        self.assertEqual(dispositivos.resolver("Microfone (USB)", "input"), 1)

    def test_nome_cortado_so_vale_com_trinta_letras(self):
        placa = [("Alto-falantes (Realtek Audio 1)", 0, 2, 0), ("Alto-falantes (Realtek Audio 2)", 0, 2, 0)]
        self.ligar("win", placa, WINDOWS)
        self.assertIsNone(dispositivos.resolver("Alto-falantes (Realtek", "output"))
        self.assertEqual(dispositivos.resolver("Alto-falantes (Realtek Audio 2)", "output"), 1)

    def test_placa_que_falha_e_volta(self):
        som = self.windows()
        with mock.patch.object(som, "query_devices", side_effect=OSError("sem placa")):
            self.assertEqual(dispositivos.listar("input"), [])
            self.assertIsNone(dispositivos.resolver(MICROFONE, "input"))
        self.assertIn(MICROFONE, dispositivos.listar("input"))

    def test_sem_os_sistemas_de_som(self):
        som = self.windows()
        with mock.patch.object(som, "query_hostapis", side_effect=OSError("sem sistemas")):
            self.assertEqual(dispositivos.listar("input"), [MICROFONE, "AirPods Pro"])

    def test_sem_portaudio(self):
        self.windows()
        with mock.patch.dict(sys.modules, sounddevice=None):
            self.assertEqual(dispositivos.listar("input"), [])
            self.assertIsNone(dispositivos.resolver(MICROFONE, "input"))

    def test_prova_que_falhou_nao_fica_guardada(self):
        som = self.windows()
        som.falham_uma_vez.add(3)
        dispositivos.listar("input")
        self.assertIsNone(dispositivos._catalogo._foto.usados["input"])
        self.assertEqual(dispositivos.listar("input", atualizar=True), [MICROFONE, "AirPods Pro"])
        self.assertEqual(dispositivos._catalogo._foto.usados["input"], "directsound")

    def test_apelidos_em_outros_idiomas(self):
        placa = [("Microsoft Sound Mapper - Output", 0, 2, 0), ("Primary Sound Driver", 0, 2, 1),
                 ("Controlador de som primário", 0, 2, 1), ("Primärer Soundtreiber", 0, 2, 1), ("Caixa (USB)", 0, 2, 1)]
        som = self.ligar("win", placa, WINDOWS)
        sistemas = [dict(s) for s in som.query_hostapis()]
        sistemas[1]["default_output_device"] = 3
        with mock.patch.object(som, "query_hostapis", return_value=tuple(sistemas)):
            self.assertEqual(dispositivos.listar("output"), ["Caixa (USB)"])


class Guardada(Base):
    def test_uma_enumeracao_so(self):
        som, listas = self.windows(), []
        dispositivos.aquecer()
        threads = [threading.Thread(target=lambda: listas.append(dispositivos.listar("input"))) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(som.leituras, 1)
        self.assertEqual(listas, [[MICROFONE, "AirPods Pro"]] * 3)
        dispositivos.aquecer()
        self.assertEqual(som.leituras, 1)

    def test_a_copia_e_de_quem_pediu(self):
        self.windows()
        dispositivos.listar("input").clear()
        self.assertEqual(len(dispositivos.listar("input")), 2)

    def test_configurar_joga_a_lista_fora(self):
        som = self.windows()
        dispositivos.listar("output")
        som.abertos.clear()
        dispositivos.configurar(16_000, 48_000)
        dispositivos.listar("output")
        self.assertEqual(som.leituras, 2)
        self.assertEqual({taxa for indice, taxa in som.abertos if PLACA_WINDOWS[indice][2]} - {16_000}, {48_000})

    def test_configurar_no_meio_da_enumeracao(self):
        """A que começou com a taxa antiga não fica guardada."""
        som = self.windows()
        original = som.query_devices

        def trocar_no_meio():
            som.query_devices = original
            dispositivos.configurar(16_000, 48_000)
            return original()

        som.query_devices = trocar_no_meio
        dispositivos.listar("output")
        self.assertEqual(som.abertos[-1][1], 48_000)
        self.assertEqual(som.leituras, 2)

    def test_atualizar_ve_aparelho_novo_so_sem_fluxo_aberto(self):
        som = self.windows()
        dispositivos.listar("input")
        som.placa.append(("Headset (Novo)", 1, 0, 1))
        em_uso = som.InputStream(3, 16_000, 1, "int16", 1024)
        self.assertNotIn("Headset (Novo)", dispositivos.listar("input", atualizar=True))
        self.assertEqual(som.reinicios, 0)
        em_uso.close()
        self.assertIn("Headset (Novo)", dispositivos.listar("input", atualizar=True))
        self.assertEqual(som.reinicios, 1)

    def test_portaudio_que_nao_religou_e_religado(self):
        som = self.windows()
        with mock.patch.object(som, "_initialize", side_effect=OSError("não religou")):
            self.assertEqual(dispositivos.listar("input", atualizar=True), [])
        self.assertIn(MICROFONE, dispositivos.listar("input"))


class OutrosSistemas(Base):
    def test_mac_nao_abre_nada(self):
        som = self.ligar("mac", [("Microfone (MacBook Air)", 1, 0, 0), ("AirPods Pro", 1, 2, 0)], ("Core Audio",))
        self.assertEqual(dispositivos.listar("input"), ["Microfone (MacBook Air)", "AirPods Pro"])
        self.assertEqual(dispositivos.listar("output", atualizar=True), ["AirPods Pro"])
        self.assertEqual(dispositivos.resolver("AirPods Pro", "output"), 1)
        self.assertIsNone(dispositivos.resolver("AirPods", "output"))
        self.assertEqual(som.abertos, [])

    def test_linux_sem_rotas_do_alsa(self):
        placa = [("default", 2, 2, 0), ("surround51:CARD=PCH,DEV=0", 0, 6, 0), ("USB Audio", 1, 2, 0),
                 ("Fone Surround51 default", 0, 2, 0)]
        self.ligar("linux", placa, ("ALSA",))
        self.assertEqual(dispositivos.listar("input"), ["USB Audio"])
        self.assertEqual(dispositivos.listar("output"), ["USB Audio", "Fone Surround51 default"])
        self.assertIsNone(dispositivos.resolver("default", "input"))

    def test_linux_prefere_o_servidor_de_som(self):
        self.ligar("linux", [("hw:0,0", 2, 2, 0), ("Microfone interno", 1, 0, 1)], ("ALSA", "PulseAudio"))
        self.assertEqual(dispositivos.listar("input"), ["Microfone interno"])
        self.assertEqual(dispositivos.listar("output"), ["hw:0,0"])


if __name__ == '__main__':
    unittest.main()
