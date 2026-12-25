"""O tempo com o Open-Meteo de mentira. Os números são os casos da especificação."""

import io
import json
import sys
import unittest
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from unittest import mock
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from testes.apoio_midia import Player, SemMundo, ler  # noqa: E402
from jarvis.ferramentas import clima  # noqa: E402
from jarvis.rotina import cache  # noqa: E402
from jarvis.rotina import clima as clima_da_rotina  # noqa: E402

QUARTA = date(2026, 12, 23)


def lugar(nome, estado, pais, sigla, habitantes, latitude=1.0):
    return {"name": nome, "admin1": estado, "country": pais, "country_code": sigla, "population": habitantes,
            "latitude": latitude, "longitude": -46.0}


SAO_PAULO = lugar("São Paulo", "São Paulo", "Brasil", "BR", 12_000_000, -23.5)


def do_servico(hoje=QUARTA, dias=16, **trocas):
    """A resposta da previsão: o dia n tem mínima 10+n, máxima 20+n e n% de chuva."""
    diario = {"time": [str(hoje + timedelta(n)) for n in range(dias)], "temperature_2m_min": [10.4 + n for n in range(dias)],
              "temperature_2m_max": [20.4 + n for n in range(dias)], "precipitation_probability_max": list(range(dias)),
              "weather_code": [61] * dias}
    agora = {"temperature_2m": 21.6, "apparent_temperature": 23.2, "relative_humidity_2m": 80, "wind_speed_10m": 12.3,
             "weather_code": 2}
    return {"current": agora, "daily": {**diario, **trocas}}


class Clima(SemMundo):
    def setUp(self):
        super().setUp()
        cache.invalidar("clima:")
        self.addCleanup(cache.invalidar, "clima:")
        self.pedidos = []
        self.lugares, self.previsao = [SAO_PAULO], do_servico()
        self.trocar_em(urllib.request, "urlopen", side_effect=self.servir)
        self.aqui = self.trocar_em(clima_da_rotina, "_lugar", return_value=(-22.9, -43.2, "Rio de Janeiro"))
        self.player = Player()

    def servir(self, endereco, timeout):
        partes = urlsplit(endereco)
        self.pedidos.append((partes.hostname, {nome: valor[0] for nome, valor in parse_qs(partes.query).items()}, timeout))
        lugares = partes.hostname.startswith("geocoding")
        resposta = self.lugares if lugares else self.previsao
        if isinstance(resposta, Exception):
            raise resposta
        return io.BytesIO(json.dumps({"results": resposta} if lugares else resposta).encode())

    def usar(self, cidade=None, quando=None):
        return ler(clima.ferramenta({"city": cidade, "time": quando}, self.player))

    def datas(self, quando):
        return [dia["data"][-2:] for dia in self.usar("São Paulo", quando)["dias"]]

    def test_numeros_e_navegador_fechado(self):                                             # 58
        resposta = self.usar("São Paulo")
        self.assertTrue(resposta["ok"])
        self.assertEqual(resposta["agora"], {"temperatura": 21.6, "sensacao": 23.2, "umidade": 80, "vento": 12.3,
                                             "descricao": "parcialmente nublado"})
        self.assertEqual(resposta["dias"], [
            {"data": "2026-12-23", "minima": 10.4, "maxima": 20.4, "chuva": 0, "descricao": "chuva fraca"}])
        self.assertEqual((resposta["cidade"], resposta["estado"], resposta["pais"], resposta["fonte"]),
                         ("São Paulo", "São Paulo", "Brasil", "Open-Meteo"))
        self.assertEqual(resposta["detalhe"],
                         "Agora em São Paulo, São Paulo: 22 graus, sensação de 23, parcialmente nublado. "
                         "Hoje: de 10 a 20 graus, chuva fraca e chance de chuva de 0%.")
        self.assertEqual(self.paginas, [])

    def test_o_que_se_pede_ao_servico(self):
        self.usar("São Paulo")
        (busca, nome, prazo), (previsao, campos, prazo_previsao) = self.pedidos
        self.assertEqual((busca, nome["name"], nome["count"], nome["language"], prazo),
                         ("geocoding-api.open-meteo.com", "São Paulo", "10", "pt", 6))
        self.assertEqual((previsao, campos["timezone"], campos["forecast_days"], campos["latitude"], prazo_previsao),
                         ("api.open-meteo.com", "auto", "16", "-23.5", 8))

    def test_sem_cidade_usa_o_lugar_do_computador(self):                                    # 59
        resposta = self.usar()
        self.assertEqual(resposta["cidade"], "Rio de Janeiro")
        self.assertEqual([pedido[1]["latitude"] for pedido in self.pedidos], ["-22.9"])
        cache.invalidar("clima:")
        self.aqui.return_value = (1.0, 2.0, "aqui")
        self.assertIn("sua região", self.usar()["detalhe"])

    def test_sem_lugar_pede_a_cidade(self):                                                 # 77
        self.aqui.return_value = (None, None, "")
        resposta = self.usar()
        self.assertFalse(resposta["ok"])
        self.assertIn("cidade", resposta["detalhe"])
        self.assertEqual((self.paginas, self.pedidos), ([], []))

    def test_escolha_da_cidade(self):                                                       # 60
        vitorias = [lugar("Vitoria", "País Basco", "Espanha", "ES", 400_000),
                    lugar("Vitória", "Espírito Santo", "Brasil", "BR", 312_000)]
        self.lugares = vitorias
        self.assertEqual(self.usar("Vitória")["estado"], "Espírito Santo")
        self.assertEqual(self.usar("Vitória, ES")["pais"], "Brasil")
        self.assertEqual(self.usar("Vitória, Espanha")["pais"], "Espanha")
        self.lugares = [lugar("Paris", "Texas", "Estados Unidos", "US", 25_000), lugar("Paris", "Bahia", "Brasil", "BR", 900),
                        lugar("Paris", "Île-de-France", "França", "FR", 2_100_000)]
        self.assertEqual(self.usar("Paris")["pais"], "França")
        self.assertEqual(self.usar("Paris, frança")["pais"], "França")
        self.lugares = [lugar("Santos", "Santos", "Filipinas", "PH", 900_000),
                        lugar("Santos", "São Paulo", "Brasil", "BR", 433_000)]
        for dita in ("Santos, SP", "Santos - SP", "Santos, São Paulo, Brasil"):
            self.assertEqual(self.usar(dita)["estado"], "São Paulo", dita)
        self.assertEqual(self.pedidos[-2][1]["name"], "Santos")

    def test_pais_segue_o_idioma(self):
        self.falar("Spanish")
        self.lugares = [lugar("Vitória", "Espírito Santo", "Brasil", "BR", 312_000),
                        lugar("Vitoria", "País Basco", "Espanha", "ES", 250_000)]
        self.assertEqual(self.usar("Vitoria")["pais"], "Espanha")

    def test_cidade_que_nao_existe(self):                                                   # 63
        self.lugares = []
        resposta = self.usar("Xyzópolis")
        self.assertFalse(resposta["ok"])
        self.assertRegex(resposta["detalhe"], "estado ou o país")
        self.assertEqual(self.paginas, [])
        self.lugares = [SAO_PAULO]
        self.assertFalse(self.usar("São Paulo, França")["ok"])

    def test_o_hoje_e_o_da_cidade(self):                                                    # 61
        self.previsao = do_servico(hoje=date.today() + timedelta(1))
        resposta = self.usar("Auckland", "amanhã")
        self.assertEqual([dia["data"] for dia in resposta["dias"]], [str(date.today() + timedelta(2))])
        self.assertNotIn("agora", resposta)
        self.assertIn("Amanhã em São Paulo", resposta["detalhe"])

    def test_quando(self):
        for dito, esperado in (("", ["23"]), ("hoje", ["23"]), ("agora", ["23"]), ("today", ["23"]), ("Amanha", ["24"]),
                               ("depois de amanhã", ["25"]), ("the day after tomorrow", ["25"]), ("quarta-feira", ["23"]),
                               ("terça", ["29"]), ("monday", ["28"]), ("fim de semana", ["26", "27"]),
                               ("weekend", ["26", "27"]), ("semana", ["23", "24", "25", "26", "27", "28", "29"]),
                               ("semana que vem", ["28", "29", "30", "31", "01", "02", "03"]), ("2026-12-31", ["31"])):
            self.assertEqual(self.datas(dito), esperado, dito)

    def test_fim_de_semana_no_domingo(self):                                                # 62
        self.previsao = do_servico(hoje=date(2026, 12, 27))
        self.assertEqual(self.datas("fim de semana"), ["27"])
        cache.invalidar("clima:")
        self.previsao = do_servico(hoje=date(2026, 12, 26))
        self.assertEqual(self.datas("fim de semana"), ["26", "27"])

    def test_agora_so_quando_inclui_hoje(self):
        for quando, tem in (("semana", True), ("quarta", True), ("sexta", False), ("fim de semana", False)):
            self.assertEqual("agora" in self.usar("São Paulo", quando), tem, quando)

    def test_fora_do_alcance(self):
        resposta = self.usar("São Paulo", "2027-03-01")
        self.assertFalse(resposta["ok"])
        self.assertIn("07/01", resposta["detalhe"])
        self.assertIn("já passou", self.usar("São Paulo", "2026-12-01")["detalhe"])

    def test_quando_nao_entendido_responde_hoje_e_avisa(self):
        for dito in ("no carnaval", "2026-13-45"):
            resposta = self.usar("São Paulo", dito)
            self.assertTrue(resposta["ok"])
            self.assertEqual([dia["data"] for dia in resposta["dias"]], ["2026-12-23"])
            self.assertIn("Não entendi", resposta["detalhe"])

    def test_frase_da_semana(self):
        self.assertIn("De hoje até terça-feira, 29/12, mínimas de 10 a 16 graus e máximas de 20 a 26; a maior chance de chuva "
                      "é terça-feira, 29/12, com 6%.", self.usar("São Paulo", "semana")["detalhe"])
        self.assertTrue(self.usar("São Paulo", "semana que vem")["detalhe"].startswith(
            "De segunda-feira, 28/12 até domingo, 03/01 em São Paulo"))

    def test_buracos_na_resposta_do_servico(self):
        self.previsao = do_servico(dias=2, weather_code=[4, None], precipitation_probability_max=[None, None],
                                   temperature_2m_min=[-0.3, None])
        self.previsao["current"] = {"temperature_2m": None}
        resposta = self.usar("São Paulo")
        self.assertEqual(resposta["dias"], [
            {"data": "2026-12-23", "minima": -0.3, "maxima": 20.4, "chuva": None, "descricao": ""}])
        self.assertEqual(resposta["detalhe"], "Hoje em São Paulo, São Paulo: de 0 a 20 graus.")

    def test_servico_fora_abre_pesquisa_em_portugues(self):                                 # 64
        self.previsao = OSError("HTTP Error 502")
        resposta = self.usar("São Paulo", "tomorrow")
        self.assertEqual((resposta["ok"], resposta["aberto_no_navegador"]), (False, True))
        self.assertEqual(parse_qs(urlsplit(self.paginas[0]).query), {"q": ["tempo em São Paulo amanhã"]})
        self.assertTrue(self.paginas[0].startswith("https://www.google.com/search?q="))
        self.sem_navegador()
        self.assertIs(self.usar("São Paulo")["aberto_no_navegador"], False)

    def test_servico_fora_sem_cidade_ou_sem_internet_so_avisa(self):
        self.previsao = {"error": True}
        self.assertFalse(self.usar()["ok"])
        self.lugares = URLError(OSError(8, "nodename nor servname provided, or not known"))
        self.assertIn("sem conexão", self.usar("São Paulo")["detalhe"])
        self.assertEqual(self.paginas, [])

    def test_guarda_por_dez_minutos_mas_nao_a_falha(self):                                  # 65
        self.previsao = OSError("fora")
        self.usar("São Paulo")
        self.previsao = do_servico()
        self.pedidos.clear()
        for dita, quando in (("São Paulo", None), ("sao paulo", "amanhã"), (" São  Paulo ", "semana")):
            self.assertTrue(self.usar(dita, quando)["ok"])
        self.assertEqual(len(self.pedidos), 2)
        with mock.patch.object(cache.time, "monotonic", return_value=cache.time.monotonic() + 601):
            self.usar("São Paulo")
        self.assertEqual(len(self.pedidos), 4)

    def test_previsao_para_outros_modulos(self):
        self.assertEqual(len(clima.previsao("São Paulo")["dias"]), 7)
        self.assertEqual([len(clima.previsao("São Paulo", dias)["dias"]) for dias in (0, 3, 99)], [1, 3, 16])
        self.assertNotIn("detalhe", clima.previsao("São Paulo"))

    def test_registro_com_a_cidade_e_sem_voz_do_jarvis(self):
        self.usar("São Paulo")
        self.usar()
        self.assertEqual(self.player.registro, ["SYS: Tempo: São Paulo", "SYS: Tempo: onde este computador está"])
        self.assertTrue(ler(clima.ferramenta(None))["ok"])


if __name__ == "__main__":
    unittest.main()
