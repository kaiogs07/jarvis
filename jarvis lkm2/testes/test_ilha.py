from pathlib import Path
from datetime import datetime, timedelta
from unittest import mock
import sys, unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "jarvis lkm2")]
from jarvis import ilha, parte  # noqa: E402
from testes import so_com  # noqa: E402

AGORA = datetime(2026, 12, 6, 14, 0)


class Tamanhos(unittest.TestCase):
    def test_com_entalhe(self):
        m = ilha.tamanhos(185, 32)
        self.assertEqual(m["compacta"], {"w": 185 + 2 * ilha.ASA, "h": 32})
        self.assertEqual(m["ouvindo"], {"w": 185 + 2 * ilha.ASA_OUVINDO, "h": 32})
        self.assertEqual(m["aberta"], {"w": ilha.LARGURA_ABERTA, "h": 32 + ilha.CORPO_ABERTA})
        self.assertEqual(m["aviso"]["h"], 32 + ilha.CORPO_AVISO)

    def test_sem_entalhe_usa_vao_padrao_e_barra_padrao(self):
        m = ilha.tamanhos(0, 0)
        self.assertEqual(m["compacta"], {"w": ilha.SEM_ENTALHE + 2 * ilha.ASA, "h": ilha.BARRA_PADRAO})

    def test_entalhe_largo_alarga_a_forma_aberta(self):
        m = ilha.tamanhos(400, 38)
        self.assertGreater(m["aberta"]["w"], m["compacta"]["w"])

    def test_todas_as_formas(self):
        self.assertEqual(set(ilha.tamanhos(185, 32)), set(ilha.FORMAS))


class Resumo(unittest.TestCase):
    def test_vazio(self):
        r = ilha.resumo(agora=AGORA)
        self.assertEqual(r["tipo"], "resumo")
        for chave in ("app", "titulo", "clima", "proximo", "lembrete"):
            self.assertEqual(r[chave], "", chave)
        self.assertIn("Jarvis", r["dica"])

    def test_janela_e_titulo(self):
        r = ilha.resumo(janela={"processo": "Safari", "titulo": "Notícias — g1"}, agora=AGORA)
        self.assertEqual((r["app"], r["titulo"]), ("Safari", "Notícias — g1"))

    def test_titulo_igual_ao_app_some(self):
        r = ilha.resumo(janela={"processo": "Finder", "titulo": "Finder"}, agora=AGORA)
        self.assertEqual(r["titulo"], "")

    def test_titulo_longo_encurta(self):
        r = ilha.resumo(janela={"processo": "Code", "titulo": "x" * 300}, agora=AGORA)
        self.assertLessEqual(len(r["titulo"]), 90)
        self.assertTrue(r["titulo"].endswith("…"))

    def test_clima(self):
        r = ilha.resumo(pacote={"clima_dados": {"ok": True, "atual": 23.6, "cidade": "Campinas"}}, agora=AGORA)
        self.assertEqual((r["clima"], r["cidade"]), ("24°", "Campinas"))

    def test_clima_indisponivel(self):
        for dados in ({"ok": False, "texto": "sem lugar"}, {"ok": True, "atual": None}, "lixo"):
            self.assertEqual(ilha.resumo(pacote={"clima_dados": dados}, agora=AGORA)["clima"], "")

    def test_proximo_compromisso_ignora_o_que_passou_e_dia_inteiro(self):
        agenda = ["Dia inteiro  Feriado", "09:00  Academia", "14:00  Agora mesmo", "16:30  Call"]
        r = ilha.resumo(pacote={"agenda": agenda}, agora=AGORA)
        self.assertEqual(r["proximo"], "14:00 Agora mesmo")
        r = ilha.resumo(pacote={"agenda": agenda}, agora=AGORA.replace(minute=1))
        self.assertEqual(r["proximo"], "16:30 Call")
        r = ilha.resumo(pacote={"agenda": agenda}, agora=AGORA.replace(hour=20))
        self.assertEqual(r["proximo"], "")

    def test_proximo_lembrete(self):
        lembretes = [
            {"gatilho": "abrir", "programa": "Figma", "texto": "exportar"},
            {"gatilho": "hora", "quando": (AGORA + timedelta(hours=3)).isoformat(), "texto": "Mais tarde"},
            {"gatilho": "hora", "quando": (AGORA + timedelta(minutes=20)).isoformat(), "texto": "Beber água"},
            {"gatilho": "hora", "quando": (AGORA - timedelta(minutes=5)).isoformat(), "texto": "Já foi"},
            {"gatilho": "hora", "quando": "quebrado", "texto": "x"},
        ]
        self.assertEqual(ilha.resumo(lembretes=lembretes, agora=AGORA)["lembrete"], "14:20 Beber água")

    def test_lembrete_de_amanha_diz_amanha(self):
        quando = (AGORA + timedelta(hours=11)).isoformat()   # 01:00 do dia seguinte
        r = ilha.resumo(lembretes=[{"gatilho": "hora", "quando": quando, "texto": "Remédio"}], agora=AGORA)
        self.assertEqual(r["lembrete"], "amanhã 01:00 Remédio")

    def test_lembrete_longe_nao_aparece(self):
        quando = (AGORA + timedelta(days=2)).isoformat()
        r = ilha.resumo(lembretes=[{"gatilho": "hora", "quando": quando, "texto": "Longe"}], agora=AGORA)
        self.assertEqual(r["lembrete"], "")

    def test_nome_na_dica(self):
        self.assertIn("Sexta", ilha.resumo(nome="Sexta", agora=AGORA)["dica"])


class Ajustes(unittest.TestCase):
    def test_so_no_mac(self):
        with mock.patch.object(ilha.sys, "platform", "win32"):
            self.assertFalse(ilha.disponivel())
            self.assertFalse(ilha.ligada())
        with mock.patch.object(ilha.sys, "platform", "darwin"), mock.patch.object(ilha, "_cfg", lambda: {}):
            self.assertTrue(ilha.ligada())

    def test_desligada_nos_ajustes(self):
        with mock.patch.object(ilha.sys, "platform", "darwin"), \
                mock.patch.object(ilha, "_cfg", lambda: {"ligada": False, "recolher_em_espera": False}):
            self.assertFalse(ilha.ligada())
            self.assertFalse(ilha.recolher_em_espera())

    def test_padrao_dos_ajustes(self):
        from jarvis.ajustes import _PADRAO
        self.assertEqual(_PADRAO["ilha"], {"ligada": True, "recolher_em_espera": True})

    @so_com("rede")
    def test_ilha_nao_e_compartilhada_com_a_central(self):
        self.assertNotIn("ilha", parte("rede").COMPARTILHADOS)


if __name__ == "__main__":
    unittest.main()
