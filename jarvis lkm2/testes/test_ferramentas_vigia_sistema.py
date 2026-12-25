"""O vigia da máquina com sensores, relógio e calendário de mentira. O disco é uma pasta temporária."""

import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import arquivo  # noqa: E402
from jarvis.ferramentas import vigia_sistema  # noqa: E402

GB = 1024 ** 3


class Maquina:
    """Os sensores. Um valor que é exceção é levantado na hora da leitura."""

    def __init__(self):
        self.cpu, self.ram, self.temp, self.gpu = 10, 40, None, None
        self.lidos, self.amostras = [], []
        self.ligou = 0.0

    def ler(self, nome):
        self.lidos.append(nome)
        valor = getattr(self, nome)
        if isinstance(valor, Exception):
            raise valor
        return valor

    def psutil(self):
        def cpu_percent(interval=None):
            self.amostras.append(interval)
            return self.ler("cpu")
        return types.SimpleNamespace(
            cpu_percent=cpu_percent, boot_time=lambda: self.ligou, pids=lambda: list(range(321)),
            virtual_memory=lambda: types.SimpleNamespace(percent=self.ler("ram"), used=6.44 * GB, total=16 * GB))


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.dados = Path(pasta.name)
        self.monitor = self.dados / "monitor.json"
        self.maquina, self.avisos = Maquina(), {}
        self.agora, self.hoje = 100_000.0, date(2026, 12, 23)
        teste = self

        class Hoje(date):
            @classmethod
            def today(cls):
                return teste.hoje

        relogio = types.SimpleNamespace(monotonic=lambda: self.agora, time=lambda: 20_000.0)
        for p in (mock.patch.dict(sys.modules, {"psutil": self.maquina.psutil()}),
                  mock.patch.object(vigia_sistema.configuracao, "DADOS", self.dados),
                  mock.patch.object(vigia_sistema.ajustes, "carregar", lambda: {"avisos": self.avisos}),
                  mock.patch.object(vigia_sistema, "_temperatura", lambda: self.maquina.ler("temp")),
                  mock.patch.object(vigia_sistema, "_placa_de_video", lambda: self.maquina.ler("gpu")),
                  mock.patch.object(vigia_sistema, "_sem_sensor", set()),
                  mock.patch.object(vigia_sistema, "date", Hoje),
                  mock.patch.object(vigia_sistema, "time", relogio),
                  mock.patch.object(arquivo.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)
        saida = contextlib.redirect_stdout(io.StringIO())
        saida.__enter__()
        self.addCleanup(saida.__exit__, None, None, None)

    def processador(self, vigia, *valores, registrar=True):
        saidas = []
        for valor in valores:
            self.maquina.cpu = valor
            saidas.append(vigia.conferir(registrar))
        return saidas

    def gravado(self):
        return json.loads(self.monitor.read_text("utf-8"))


class Processador(Base):
    def test_avisa_so_na_terceira_seguida(self):
        *antes, texto = self.processador(vigia_sistema.Vigia(), 96, 96, 96)
        self.assertEqual(antes, [None, None])
        self.assertTrue(texto.startswith("[SYSTEM_ALERT]"))
        self.assertEqual(texto.count("["), 1)
        self.assertIn("96%", texto)

    def test_uma_leitura_abaixo_zera_a_contagem(self):
        self.assertEqual(self.processador(vigia_sistema.Vigia(), 96, 96, 50, 96, 96), [None] * 5)

    def test_leitura_ausente_nao_conta_nem_zera(self):
        saidas = self.processador(vigia_sistema.Vigia(), 96, 96, OSError("sensor"), 96)
        self.assertEqual(saidas[:3], [None] * 3)
        self.assertIsNotNone(saidas[3])

    def _ja_avisado(self):
        vigia = vigia_sistema.Vigia()
        self.processador(vigia, 96, 96, 96, registrar=False)
        vigia.confirmar()
        for _ in range(40):
            self.agora += 60
            self.assertIsNone(vigia.conferir(registrar=False))
        return vigia

    def test_avisa_de_novo_so_depois_de_cair_e_descansar(self):
        vigia = self._ja_avisado()
        self.processador(vigia, 86)
        self.agora += 1801
        saidas = self.processador(vigia, 96, 96, 96)
        self.assertEqual(saidas[:2], [None, None])
        self.assertIsNotNone(saidas[2])

    def test_queda_pequena_nao_libera(self):
        vigia = self._ja_avisado()
        self.processador(vigia, 90)
        self.agora += 1801
        self.assertEqual(self.processador(vigia, 96, 96, 96), [None] * 3)

    def test_queda_sem_descanso_nao_libera(self):
        vigia = vigia_sistema.Vigia()
        self.processador(vigia, 96, 96, 96, 86)
        self.agora += 600
        self.assertEqual(self.processador(vigia, 96, 96, 96), [None] * 3)

    def test_aviso_que_ninguem_ouviu_volta_na_seguinte(self):
        saidas = self.processador(vigia_sistema.Vigia(), 96, 96, 96, 96, registrar=False)
        self.assertEqual([bool(s) for s in saidas], [False, False, True, True])

    def test_mede_com_amostra_fechada(self):
        vigia_sistema.Vigia().conferir()
        self.assertEqual(self.maquina.amostras, [1.0])


class Memoria(Base):
    def test_so_conta_como_dado_depois_de_confirmar(self):
        self.maquina.ram = 99
        vigia = vigia_sistema.Vigia()
        for _ in range(2):
            self.assertIn("99%", vigia.conferir(registrar=False))
        self.assertFalse(self.monitor.exists())
        vigia.confirmar()
        self.assertEqual(self.gravado(), {"ram": "2026-12-23"})
        self.assertIsNone(vigia.conferir(registrar=False))

    def test_reabrir_no_mesmo_dia_nao_repete(self):
        self.maquina.ram = 99
        vigia_sistema.Vigia().conferir()
        self.assertIsNone(vigia_sistema.Vigia().conferir())

    def test_um_por_dia_mesmo_que_caia_e_volte(self):
        self.monitor.write_text('{"ram": "2026-12-23"}', "utf-8")
        vigia = vigia_sistema.Vigia()
        for self.maquina.ram in (60, 99):
            self.assertIsNone(vigia.conferir())

    def test_aviso_de_ontem_nao_impede_o_de_hoje(self):
        self.monitor.write_text('{"ram": "2026-12-22", "outra": 1}', "utf-8")
        self.maquina.ram = 99
        self.assertIsNotNone(vigia_sistema.Vigia().conferir())
        self.assertEqual(self.gravado(), {"ram": "2026-12-23", "outra": 1})

    def test_uma_vez_por_execucao_mesmo_no_dia_seguinte(self):
        vigia = vigia_sistema.Vigia()
        saidas = []
        for valor, dias in ((99, 0), (60, 1), (99, 0)):
            self.hoje += timedelta(days=dias)
            self.agora += 7200
            self.maquina.ram = valor
            saidas.append(vigia.conferir())
        self.assertIsNotNone(saidas[0])
        self.assertEqual(saidas[1:], [None, None])

    def test_reaberto_depois_do_aviso_espera_cair_mesmo_virando_o_dia(self):
        self.monitor.write_text('{"ram": "2026-12-23"}', "utf-8")
        vigia = vigia_sistema.Vigia()
        self.hoje += timedelta(days=1)
        saidas = []
        for self.maquina.ram in (99, 75, 99, 60, 99):
            saidas.append(bool(vigia.conferir()))
        self.assertEqual(saidas, [False, False, False, False, True])

    def test_ja_dita_nao_leva_embora_o_aviso_da_placa(self):
        vigia = vigia_sistema.Vigia()
        self.maquina.ram = 99
        vigia.conferir()
        self.maquina.ram = 60
        vigia.conferir()
        self.hoje += timedelta(days=1)
        self.agora += 86_400
        self.maquina.ram = self.maquina.gpu = 99
        texto = vigia.conferir()
        self.assertIn("Placa de vídeo", texto)
        self.assertNotIn("Memória", texto)

    def test_arquivo_estragado_e_disco_que_nao_grava(self):
        self.monitor.write_text("{estrag", "utf-8")
        self.maquina.ram = 99
        with mock.patch.object(vigia_sistema, "gravar_json", side_effect=PermissionError("só leitura")):
            vigia = vigia_sistema.Vigia()
            self.assertIsNotNone(vigia.conferir())
            self.assertIsNone(vigia.conferir())

    def test_pasta_que_nao_se_deixa_ler(self):
        self.maquina.ram = 99
        with mock.patch.object(vigia_sistema, "ler_json", side_effect=PermissionError("dados")):
            self.assertIsNotNone(vigia_sistema.Vigia().conferir())


class Conjunto(Base):
    def test_dois_avisos_em_um_texto_e_os_dois_confirmados(self):
        self.maquina.ram = 99
        vigia = vigia_sistema.Vigia()
        texto = self.processador(vigia, 97, 97, 97, registrar=False)[-1]
        self.assertLess(texto.index("Processador"), texto.index("Memória"))
        self.assertEqual(texto.count("[SYSTEM_ALERT]"), 1)
        vigia.confirmar()
        self.agora += 60
        self.assertIsNone(vigia.conferir(registrar=False))

    def test_sem_espera_na_primeira_meia_hora_do_computador(self):
        self.agora, self.maquina.gpu = 60.0, 99
        self.assertIn("99%", vigia_sistema.Vigia().conferir())

    def test_temperatura_no_limite(self):
        self.maquina.temp = 88
        self.assertIn("88 °C", vigia_sistema.Vigia().conferir())

    def test_sensor_que_falha_nao_cala_os_outros(self):
        self.maquina.temp, self.maquina.ram = RuntimeError("sensor"), 99
        self.assertIn("Memória", vigia_sistema.Vigia().conferir())

    def test_sensor_sem_biblioteca_nao_e_tentado_de_novo(self):
        self.maquina.gpu = vigia_sistema._SemSensor("ImportError")
        vigia = vigia_sistema.Vigia()
        vigia.conferir()
        vigia.conferir()
        self.assertEqual(self.maquina.lidos.count("gpu"), 1)

    def test_confirmar_sem_pendencia_nao_faz_nada(self):
        vigia = vigia_sistema.Vigia()
        vigia.confirmar()
        self.maquina.ram = 99
        vigia.conferir(registrar=False)
        vigia.confirmar()
        antes = self.monitor.stat().st_mtime_ns
        vigia.confirmar()
        self.assertEqual(self.monitor.stat().st_mtime_ns, antes)

    def test_conferencia_nova_descarta_a_pendencia_anterior(self):
        vigia = vigia_sistema.Vigia()
        self.maquina.ram = 99
        vigia.conferir(registrar=False)
        self.maquina.ram = 98
        vigia.conferir(registrar=False)
        vigia.confirmar()
        self.assertFalse(self.monitor.exists())


class Ajustes(Base):
    def test_desligado_nao_le_sensor(self):
        self.avisos["sistema"], self.maquina.ram = False, 99
        self.assertIsNone(vigia_sistema.Vigia().conferir())
        self.assertEqual(self.maquina.lidos, [])

    def test_limite_novo_vale_na_conferencia_seguinte(self):
        self.avisos["ram"], self.maquina.ram = 99, 92
        vigia = vigia_sistema.Vigia()
        self.assertIsNone(vigia.conferir())
        self.avisos["ram"] = 90
        self.assertIsNotNone(vigia.conferir())

    def test_valor_que_nao_serve_usa_o_padrao_so_daquela_medida(self):
        self.avisos.update(cpu="abc", ram=None, temp=900, gpu="70")
        self.maquina.temp, self.maquina.gpu, self.maquina.ram = 89, 71, 98.9
        texto = vigia_sistema.Vigia().conferir()
        self.assertIn("89 °C", texto)
        self.assertIn("71%", texto)
        self.assertNotIn("Memória", texto)

    def test_limite_que_nao_e_numero_deixa_o_processador_em_95(self):
        self.avisos["cpu"] = "abc"
        self.assertEqual(self.processador(vigia_sistema.Vigia(), 94, 94, 94), [None] * 3)
        self.assertIsNotNone(self.processador(vigia_sistema.Vigia(), 95, 95, 95)[-1])

    def test_avisos_que_nao_e_objeto(self):
        self.avisos, self.maquina.ram = ["algo"], 99
        self.assertIsNotNone(vigia_sistema.Vigia().conferir())

    def test_numero_em_texto(self):
        self.avisos["cpu"] = "90"
        self.assertIsNotNone(self.processador(vigia_sistema.Vigia(), 91, 91, 91)[-1])

    def test_limites_e_ligado_dados_ao_nascer(self):
        self.avisos["sistema"], self.maquina.ram = False, 55
        self.assertIsNotNone(vigia_sistema.Vigia(limites={"ram": 50}, ligado=True).conferir())
        self.assertIsNone(vigia_sistema.Vigia(ligado=False).conferir())

    def test_ajustes_ilegiveis_nao_derrubam(self):
        self.maquina.ram = 99
        with mock.patch.object(vigia_sistema.ajustes, "carregar", side_effect=OSError("disco")):
            self.assertIsNotNone(vigia_sistema.Vigia().conferir())


class Estado(Base):
    def test_json_com_nulos(self):
        self.maquina.cpu, self.maquina.ligou = 12.34, 20_000 - (5 * 3600 + 12 * 60 + 30)
        self.assertEqual(json.loads(vigia_sistema.estado_do_sistema()), {
            "processador_pct": 12.3, "memoria_pct": 40.0, "memoria_usada_gb": 6.4, "memoria_total_gb": 16.0,
            "temperatura_c": None, "placa_video_pct": None, "ligado_ha": "5h 12m", "processos": 321})
        self.assertEqual(self.maquina.amostras, [0.2])

    def test_leitura_que_falha_vira_nulo(self):
        self.maquina.cpu, self.maquina.ram = OSError(), OSError()
        estado = json.loads(vigia_sistema.estado_do_sistema())
        self.assertEqual([estado[c] for c in ("processador_pct", "memoria_pct", "memoria_total_gb")], [None] * 3)
        self.assertEqual(estado["processos"], 321)

    def test_relogio_atrasado(self):
        self.maquina.ligou = 99_999.0
        self.assertEqual(json.loads(vigia_sistema.estado_do_sistema())["ligado_ha"], "0h 0m")


class Sensores(unittest.TestCase):
    """As leituras de temperatura e de placa em cada sistema, com bibliotecas falsas."""

    def em(self, sistema, **modulos):
        constantes = {nome: nome == sistema for nome in ("WINDOWS", "MAC", "LINUX")}
        for p in (mock.patch.multiple(vigia_sistema.plataforma, **constantes), mock.patch.dict(sys.modules, modulos)):
            p.start()
            self.addCleanup(p.stop)

    def _linux(self, sensores):
        self.em("LINUX", psutil=types.SimpleNamespace(sensors_temperatures=lambda: {
            nome: [types.SimpleNamespace(current=g) for g in graus] for nome, graus in sensores.items()}))
        return vigia_sistema._temperatura()

    def test_linux_prefere_o_sensor_do_processador(self):
        self.assertEqual(self._linux({"nvme": [90], "k10temp": [61, 64]}), 64)

    def test_linux_sem_ele_usa_o_primeiro(self):
        self.assertEqual(self._linux({"acpitz": [], "nvme": [41], "wifi": [50]}), 41)

    def test_leitura_impossivel_conta_como_ausente(self):
        self.assertIsNone(self._linux({"coretemp": [0, 200]}))
        self.assertIsNone(self._linux({}))

    def test_mac_nao_informa(self):
        self.em("MAC")
        self.assertIsNone(vigia_sistema._temperatura())
        self.assertIsNone(vigia_sistema._placa_de_video())

    def test_windows_converte_decimos_de_kelvin_e_solta_o_com(self):
        com = mock.Mock()
        zona = types.SimpleNamespace(CurrentTemperature=3431.5)
        self.em("WINDOWS", pythoncom=com,
                wmi=types.SimpleNamespace(WMI=lambda namespace: types.SimpleNamespace(
                    MSAcpi_ThermalZoneTemperature=lambda: [zona])))
        self.assertAlmostEqual(vigia_sistema._temperatura(), 70.0)
        com.CoInitialize.assert_called_once_with()
        com.CoUninitialize.assert_called_once_with()

    def test_windows_sem_wmi(self):
        com = mock.Mock()
        self.em("WINDOWS", pythoncom=com, wmi=None)
        with self.assertRaises(vigia_sistema._SemSensor):
            vigia_sistema._temperatura()
        com.CoUninitialize.assert_called_once_with()

    def test_placa_de_video(self):
        nvidia = mock.Mock()
        nvidia.nvmlDeviceGetUtilizationRates.return_value.gpu = 37
        self.em("WINDOWS", pynvml=nvidia)
        self.assertEqual(vigia_sistema._placa_de_video(), 37.0)
        nvidia.nvmlDeviceGetHandleByIndex.assert_called_once_with(0)
        nvidia.nvmlShutdown.assert_called_once_with()

    def test_sem_placa_nvidia(self):
        self.em("LINUX", pynvml=None)
        with self.assertRaises(vigia_sistema._SemSensor):
            vigia_sistema._placa_de_video()


if __name__ == "__main__":
    unittest.main()
