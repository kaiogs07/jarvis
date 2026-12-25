"""Abrir sites e pesquisas por voz, no navegador da pessoa."""

import sys
import unittest
from unittest import mock

from jarvis import completo
from jarvis.ferramentas import navegador
from jarvis.ferramentas.navegador_enderecos import ErroDoNavegador, completar
from testes.navegador_de_mentira import LOJA, SEM_PLAYWRIGHT, Caso

class Enderecos(unittest.TestCase):
    def test_o_que_a_pessoa_diz(self):
        for dito, endereco in {
            "": "", "about:blank": "", "  ": "",
            "instagram": "https://instagram.com", "Instagram/nina": "https://instagram.com/nina",
            "site.com.br/x": "https://site.com.br/x", "site.com.br:8080": "https://site.com.br:8080",
            "HTTP://exemplo.com/a?b=c#d": "HTTP://exemplo.com/a?b=c#d",
            "homeassistant.local:8123": "http://homeassistant.local:8123", "localhost:3000/a": "http://localhost:3000/a",
            "192.168.0.10": "http://192.168.0.10", "[::1]:3000": "http://[::1]:3000", "raspberry:81": "http://raspberry:81",
            "loja de tênis": "https://www.google.com/search?q=loja%20de%20t%C3%AAnis",
            "https://a.com/meu arquivo": "https://a.com/meu%20arquivo",
        }.items():
            with self.subTest(dito):
                self.assertEqual(completar(dito), endereco)

    def test_o_que_nao_e_pagina(self):
        for dito in ("file:///etc/passwd", "javascript:alert(1)", "javascript:alert(1) // oi", "data:text/html,x",
                     "mailto:a@b.com", "ms-settings://x", "chrome://settings", "C:\\Windows\\calc.exe", "\\\\servidor\\x",
                     "//servidor/x", "/etc/passwd", "~/x", "--opcao=x://y", "-a b", "a@b.com", "https://", "https:///x",
                     "http://a.com:99999", "http://a b.com", "https://a.com\\@b.com", "https://a.com/\nX: y", "tel:5511999"):
            with self.subTest(dito), self.assertRaises(ErroDoNavegador):
                completar(dito)

    def test_aspa_nao_chega_a_linha_de_comando(self):
        self.assertEqual(completar('https://a.com/" --opcao'), "https://a.com/%22%20--opcao")


class NaJanelaDaPessoa(Caso):
    def test_abre_sem_playwright(self):
        with mock.patch.dict(sys.modules, SEM_PLAYWRIGHT):
            r = self.usar("go_to", url="instagram")
        self.assertEqual(self.abertos, [("safari", "https://instagram.com", False)])
        self.assertEqual((r["ok"], r["janela"], r["url"], r["navegador"]),
                         (True, "usuario", "https://instagram.com", "safari"))
        self.assertIn("instagram.com", r["detalhe"])
        self.assertEqual(self.mundo.contextos, [])

    def test_endereco_recusado_nao_abre_nada(self):
        for ruim in ("file:///x", "javascript:x", "--opcao=x://y"):
            self.assertFalse(self.usar("go_to", url=ruim)["ok"])
            self.assertFalse(self.usar("new_tab", url=ruim)["ok"])
        self.assertEqual(self.abertos, [])

    def test_sem_endereco_abre_so_a_janela(self):
        r = self.usar("go_to")
        self.assertEqual(self.abertos, [("safari", "", False)])
        self.assertTrue(r["ok"])
        self.assertNotIn("url", r)

    def test_pesquisa_codifica_tudo(self):
        self.usar("search", query="café & bar #1+2")
        self.usar("search", query="x", engine="outro")
        self.usar("search", query="x", engine="DuckDuckGo")
        self.assertEqual([a[1] for a in self.abertos],
                         ["https://www.google.com/search?q=caf%C3%A9%20%26%20bar%20%231%2B2",
                          "https://www.google.com/search?q=x", "https://duckduckgo.com/?q=x"])

    def test_pesquisa_vazia_pergunta(self):
        self.assertFalse(self.usar("search", query="  ")["ok"])
        self.assertEqual(self.abertos, [])

    def test_navegador_que_nao_existe_abre_no_de_sempre_e_conta(self):
        r = self.usar("go_to", url=LOJA, browser="vivaldi")
        self.assertTrue(r["ok"])
        self.assertEqual(r["navegador"], "safari")
        self.assertIn("Não achei o Vivaldi", r["detalhe"])

    def test_historico_da_tela_e_player_que_falha(self):
        player = mock.Mock()
        self.usar("search", player, query="segredo")
        linha = player.write_log.call_args[0][0]
        self.assertTrue(linha.startswith("SYS: "))
        self.assertNotIn("segredo", linha)
        player.write_log.side_effect = RuntimeError
        self.assertTrue(self.usar("go_to", player, url=LOJA)["ok"])


class SoAbre(Caso):
    """Sem a parte paga, nada dentro da página: ele diz o que falta e não abre janela nenhuma."""

    @unittest.skipIf(completo(), "só na versão grátis")
    def test_agir_na_pagina_e_da_completa(self):
        self.usar("go_to", url=LOJA)
        self.abertos.clear()
        for acao in ("click", "get_text", "screenshot"):
            resposta = self.usar(acao, text="Entrar")
            self.assertFalse(resposta["ok"])
            self.assertIn("versão completa", resposta["detalhe"])
        self.assertEqual((self.abertos, self.mundo.contextos), ([], []))
        self.assertNotIn("click", navegador.SCHEMA["properties"]["action"]["enum"])


if __name__ == "__main__":
    unittest.main()
