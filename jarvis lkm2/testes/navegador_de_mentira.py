"""Um Mac com navegadores de mentira, para os testes de navegar por voz. Nenhum navegador abre."""

import contextlib
import io
import json
import socket
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from jarvis import parte, plataforma
from jarvis.ferramentas import navegador, navegador_enderecos, navegador_instalados, navegador_janela
from jarvis.ferramentas.navegador_instalados import Padrao, Programa
from testes.navegador_falso import Conteudo, Mundo

LOJA = "https://loja.com"
SEM_PLAYWRIGHT = {"playwright": None, "playwright.async_api": None}


class Caso(unittest.TestCase):
    """Um Mac com Safari de sempre e Chrome instalado, tudo de mentira. `abertos` são os pedidos à janela da pessoa."""

    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa = Path(pasta.name).resolve()
        self.mesa = self.casa / "Desktop"
        self.mesa.mkdir()
        self.mundo = Mundo()
        self.agora = 1000.0
        self.abertos: list[tuple] = []
        self.instalados = {"chrome", "edge", "firefox", "safari"}
        self.saida = io.StringIO()
        self.trocar(navegador, _estado=navegador._Estado(), _agora=lambda: self.agora)
        self.trocar(navegador_janela, abrir_contexto=self.mundo.abrir_contexto, ASSENTAR_S=0.01, TEXTO_MINIMO_S=0.02,
                    TEXTO_PARADO_S=0.01, _ENTRE_LEITURAS_S=0.005)
        if agir := parte("ferramentas.navegador_acoes"):
            self.trocar(agir, PROCURAR_S=0.02, _ENTRE_BUSCAS_S=0.01)
        self.trocar(navegador_instalados, abrir=self.abrir_na_da_pessoa, padrao=lambda: Padrao("safari", ""),
                    achar=lambda nome: f"/{nome}" if nome in self.instalados else "",
                    para_controlar=self.para_controlar)
        self.trocar(plataforma, WINDOWS=False, MAC=True, LINUX=False, pasta_mesa=lambda: self.mesa)
        self.trocar(Path, home=lambda: self.casa)
        # Endereço de rede nenhum é consultado: só estes nomes existem, e só este é o desta máquina.
        self.trocar(navegador_enderecos, socket=types.SimpleNamespace(
            AF_INET=socket.AF_INET, AF_INET6=socket.AF_INET6, SOCK_DGRAM=socket.SOCK_DGRAM, socket=_Tomada,
            getaddrinfo=lambda nome, _porta: [(0, 0, 0, "", ({"meu-mac.local": "192.168.0.7"}.get(nome, "9.9.9.9"), 0))]))
        console = contextlib.redirect_stdout(self.saida)
        console.__enter__()
        self.addCleanup(console.__exit__, None, None, None)
        self.addCleanup(self.fechar_tudo)

    def trocar(self, alvo, **valores):
        for nome, valor in valores.items():
            troca = mock.patch.object(alvo, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)

    def fechar_tudo(self):
        self.mundo.ao_fechar.clear()
        navegador.encerrar()
        for janela in navegador._estado.janelas.values():
            self.assertTrue(janela.esperar_fim(3), "a thread da janela ficou viva")

    def abrir_na_da_pessoa(self, pedido, endereco, anonima=False):
        nome = navegador_instalados.identificar(pedido)
        achou = nome in self.instalados
        self.abertos.append((nome if achou else "safari", endereco, anonima))
        return navegador_instalados.Abertura(nome if achou else "safari", bool(pedido) and not achou)

    def para_controlar(self, nome):
        if nome in ("edge", "brave") and nome in self.instalados:
            return Programa(nome, executavel=f"/{nome}")
        return Programa("chrome", "chrome", "/chrome")

    def usar(self, acao, player=None, **parametros):
        return json.loads(navegador.ferramenta({"action": acao, **parametros}, player=player))

    def pagina(self, endereco, *elementos, texto="", titulo=""):
        self.mundo.paginas[endereco] = Conteudo(titulo, texto, list(elementos))
        return elementos[0] if elementos else None

    def trabalhar_em(self, endereco=LOJA, *elementos, navegador_dito=""):
        """Deixa um trabalho em curso na janela controlada, parada em `endereco`."""
        self.pagina(endereco, *elementos)
        self.usar("go_to", url=endereco, browser=navegador_dito)
        resposta = self.usar("get_url", browser=navegador_dito)
        self.assertEqual(resposta["url"], endereco)
        self.abertos.clear()
        return resposta

    @property
    def aba(self):
        return self.mundo.contextos[-1].pages[-1]


class _Tomada:
    """Um soquete que só aceita o endereço desta máquina."""

    def __init__(self, *_args):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def bind(self, onde):
        if onde[0] != "192.168.0.7":
            raise OSError("não é meu")
