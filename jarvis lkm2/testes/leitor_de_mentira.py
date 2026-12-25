"""A conta de mentira dos testes de arquivos, com um Gemini de mentira para os leitores."""

from __future__ import annotations

import json
import types
from pathlib import Path
from unittest import mock

from jarvis import ajustes
from jarvis.ferramentas import leitor_arquivos
from jarvis.nucleo import confirmacao, ia
from testes.test_ferramentas_arquivos import Base


class Leitor(Base):
    def setUp(self):
        super().setUp()
        self.trocar(ajustes, "idioma", lambda: "Portuguese")
        self.trocar(confirmacao, "exige", lambda _assunto: False)
        self.pedidos = []
        self.resposta = "Resposta do modelo."
        self.falha = "sem_internet"
        self.trocar(ia, "chamar", self.modelo)
        self.trocar(ia, "ultima_falha", lambda: self.falha)
        calado = mock.patch("builtins.print")
        calado.start()
        self.addCleanup(calado.stop)

    def modelo(self, conteudo, nivel="", config=None, prazo_ms=0, chave="", **extras):
        self.pedidos.append(types.SimpleNamespace(conteudo=conteudo, texto=conteudo[0], anexos=conteudo[1:], nivel=nivel,
                                                  prazo_ms=prazo_ms, ao_vivo=extras.get("ao_vivo", True)))
        return self.resposta and types.SimpleNamespace(text=self.resposta, candidates=None)

    def novo(self, nome, conteudo=b"") -> Path:
        alvo = self.docs / nome
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(conteudo.encode() if isinstance(conteudo, str) else conteudo)
        return alvo

    def pedir(self, arquivo, action="", player=None, **campos):
        return json.loads(leitor_arquivos.ferramenta({"file_path": str(arquivo), "action": action, **campos}, player))

    def deu(self, arquivo, action="", **campos):
        resposta = self.pedir(arquivo, action, **campos)
        self.assertTrue(resposta["ok"], resposta)
        return resposta

    def negou(self, arquivo, action="", trecho="", **campos):
        antes = self.arvore()
        resposta = self.pedir(arquivo, action, **campos)
        self.assertFalse(resposta["ok"], resposta)
        self.assertIn(trecho, resposta["detalhe"])
        self.assertEqual(self.arvore(), antes, "uma recusa não pode deixar arquivo")
        return resposta

    def arvore(self):
        return sorted(str(p.relative_to(self.casa)) for p in self.casa.rglob("*"))
