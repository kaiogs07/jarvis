"""O catálogo inteiro passando pelo registro: uma declaração recusada aqui seria uma ferramenta a menos na voz."""

import importlib
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import completo, parte, plataforma  # noqa: E402
from jarvis.nucleo import ferramental  # noqa: E402

DA_SESSAO = {"system_status", "screen_process", "close_camera", "watch_screen", "choose_camera", "manage_monitor",
             "shutdown_jarvis", "save_memory", "recall_memory", "undo"}


class Catalogo(unittest.TestCase):
    def setUp(self):
        self.avisos = []
        for nome, falsa in (("extensao_ligada", lambda n: True), ("ajustes_extensao", lambda n: {})):
            p = mock.patch.object(ferramental.preferencias, nome, falsa)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.montar)      # devolve o catálogo de verdade para os outros testes

    def montar(self):
        """Relê o catálogo, porque ele decide na importação o que cada sistema tem."""
        from jarvis.ferramentas import catalogo
        registro = ferramental.Registro(log=lambda texto: None, avisar=self.avisos.append)
        importlib.reload(catalogo).registrar(registro)
        return registro

    def test_todas_entram_no_mac_e_fora_dele(self):
        total, na_tela = (39, 23) if completo() else (20, 8)
        # O laboratório soma a casa e, no Mac, o Versailles.
        for mac, a_mais in ((True, 2), (False, 1)) if parte("casa") else ((True, 0), (False, 0)):
            with self.subTest(mac=mac), mock.patch.object(plataforma, "MAC", mac):
                registro = self.montar()
                nomes = [d["name"] for d in registro.declaracoes()]
                self.assertEqual(self.avisos, [])
                self.assertEqual(len(nomes), total + a_mais)
                self.assertEqual(len({*nomes, *DA_SESSAO}), total + a_mais + len(DA_SESSAO))
                itens = registro.para_tela()
                self.assertEqual(len(itens), na_tela + a_mais)
                self.assertTrue(all(i["valid"] for i in itens))

    def test_ninguem_cita_ferramenta_que_nao_esta_aqui(self):
        """Só as que têm nome inconfundível: "casa" e "videos" também são palavras."""
        registro = self.montar()
        todas = json.dumps(registro.declaracoes(), ensure_ascii=False)
        for nome in ("computer_control", "send_message", "code_helper", "dev_agent", "pesquisar", "maos_pc", "mapa_mental",
                     "modo_reuniao", "outra_maquina", "is casa", "is videos"):
            if not registro.tem(nome.removeprefix("is ")):
                self.assertNotIn(nome, todas)

    def test_sem_o_laboratorio_ninguem_fala_dele(self):
        """É assim na versão de quem compra: a parte paga sem a casa e sem o Versailles."""
        def sem_laboratorio(nome):
            return None if nome.partition(".")[0] in ("casa", "casa_holo", "versailles") else parte(nome)

        with mock.patch("jarvis.parte", sem_laboratorio):
            registro = self.montar()
            textos = [json.dumps(registro.declaracoes(), ensure_ascii=False)]
            if paga := parte("voz.instrucao_paga"):
                self.addCleanup(importlib.reload, paga)
                textos += importlib.reload(paga).TRECHOS.values()
        self.assertFalse(registro.tem("versailles") or registro.tem("casa"))
        for texto in textos:
            self.assertNotIn("versailles", texto.lower())
            self.assertNotIn("casa acao", texto)

    def test_modulo_quebrado_nao_leva_os_outros(self):
        import jarvis.ferramentas as pacote
        with mock.patch.dict(sys.modules, {"jarvis.ferramentas.clima": None}), mock.patch.dict(vars(pacote)):
            vars(pacote).pop("clima", None)
            registro = self.montar()
        self.assertFalse(registro.tem("weather_report"))
        self.assertTrue(registro.tem("web_search") and registro.tem("musica"))
        self.assertEqual(len(self.avisos), 1)
        self.assertNotIn("weather_report", [i["name"] for i in registro.para_tela()])


if __name__ == "__main__":
    unittest.main()
