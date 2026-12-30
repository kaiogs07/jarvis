"""O que a coleta do HUD busca a cada oito segundos (jarvis/interface/camada.py)."""

import unittest
from unittest import mock

from jarvis.interface import camada


class Clima(unittest.TestCase):
    def setUp(self):
        self.camada = camada.Camada.__new__(camada.Camada)      # sem janela nem relógio: só a coleta
        self.hora = 1000.0
        self.lingua = "Portuguese"
        self.agora = mock.Mock(side_effect=lambda: {"ok": True, "vez": self.agora.call_count})
        for alvo, novo in (("jarvis.rotina.clima.agora", self.agora), ("jarvis.texto.nome", lambda: self.lingua),
                           ("jarvis.interface.camada.time.monotonic", lambda: self.hora)):
            troca = mock.patch(alvo, novo)
            troca.start()
            self.addCleanup(troca.stop)

    def test_guarda_por_cinco_minutos(self):
        self.assertEqual(self.camada._clima()["vez"], 1)
        self.hora += 299
        self.assertEqual(self.camada._clima()["vez"], 1)
        self.hora += 2
        self.assertEqual(self.camada._clima()["vez"], 2)

    def test_falha_tenta_de_novo_na_volta_seguinte(self):
        self.agora.side_effect = [{"ok": False}, {"ok": True}]
        self.assertFalse(self.camada._clima()["ok"])
        self.hora += 8
        self.assertTrue(self.camada._clima()["ok"])

    def test_outro_idioma_busca_o_texto_de_novo(self):
        self.camada._clima()
        self.lingua = "English"
        self.assertEqual(self.camada._clima()["vez"], 2)


class Noticias(unittest.TestCase):
    def setUp(self):
        self.camada = camada.Camada.__new__(camada.Camada)
        self.hora = 1000.0
        self.fontes = mock.Mock(return_value=[{"titulo": "Manchete", "url": "https://x/1"}])
        for alvo, novo in (("jarvis.radar.noticias.por_tema", self.fontes), ("jarvis.radar.perfil.assuntos", lambda: []),
                           ("jarvis.radar.perfil.ordenar", list), ("jarvis.radar.idioma.traduzir", mock.Mock()),
                           ("jarvis.radar.materia.enriquecer", lambda item: {**item, "imagem_bytes": b"foto"}),
                           ("jarvis.interface.camada.time.monotonic", lambda: self.hora)):
            troca = mock.patch(alvo, novo)
            troca.start()
            self.addCleanup(troca.stop)

    def titulos(self):
        return [n["titulo"] for n in self.camada._noticias()]

    def test_fonte_fora_do_ar_nao_apaga_as_de_antes(self):
        self.assertEqual(self.titulos(), ["Manchete"])
        self.fontes.return_value = []
        self.hora += 301
        self.assertEqual(self.titulos(), ["Manchete"])
        self.assertEqual(self.fontes.call_count, 2)

    def test_sem_nenhuma_tenta_de_novo_em_um_minuto(self):
        self.fontes.return_value = []
        self.assertEqual(self.titulos(), [])
        self.hora += 30
        self.titulos()
        self.assertEqual(self.fontes.call_count, 1)
        self.fontes.return_value = [{"titulo": "Voltou", "url": "https://x/2"}]
        self.hora += 31
        self.assertEqual(self.titulos(), ["Voltou"])


class Disposicao(unittest.TestCase):
    def setUp(self):
        self.guardado = {}
        for nome, novo in (("carregar", lambda: self.guardado), ("salvar", self.guardado.update)):
            troca = mock.patch.object(camada, nome, novo)
            troca.start()
            self.addCleanup(troca.stop)

    def ids(self):
        return {coluna: [item["id"] for item in itens] for coluna, itens in camada.telas().items()}

    def test_tirar_tudo_deixa_vazio(self):
        vazias = {"esquerda": [], "direita": [], "extra": []}
        self.assertEqual(camada.gravar(vazias), vazias)
        self.assertEqual(camada.telas(), vazias)

    def test_uma_coluna_vazia_nao_mexe_nas_outras(self):
        camada.gravar({"esquerda": [{"id": "noticias"}], "direita": [], "extra": [{"id": "clima"}]})
        self.assertEqual(self.ids(), {"esquerda": ["noticias"], "direita": [], "extra": ["clima"]})

    def test_restaurar_o_padrao(self):
        camada.gravar({})
        camada.gravar(camada.PADRAO)
        self.assertEqual(self.ids(), {coluna: [i["id"] for i in itens] for coluna, itens in camada.PADRAO.items()})

    def test_o_padrao_vale_para_quem_nunca_salvou_ou_perdeu_os_widgets(self):
        padrao = [i["id"] for i in camada.PADRAO["direita"]]
        self.assertEqual(self.ids()["direita"], padrao)
        self.guardado["telas"] = {"versao": 6, "esquerda": [{"id": "clima"}], "direita": [{"id": "de outra versão"}]}
        self.assertEqual((self.ids()["esquerda"], self.ids()["direita"]), (["clima"], padrao))


if __name__ == "__main__":
    unittest.main()
