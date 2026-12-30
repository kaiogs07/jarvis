"""As notícias na língua do Jarvis: fontes de fábrica, leitura dos feeds e tradução (jarvis/radar)."""

import gzip
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis import ajustes
from jarvis.radar import idioma, noticias

INGLES = "FBI Investigates Hack That Stole Code from Google's Most Powerful AI Model"
PORTUGUES = "Google confirma roubo de código de dois modelos de IA por hacker"
ANTIGAS = [{"tema": "Tecnologia", "url": "https://feeds.bbci.co.uk/news/technology/rss.xml"},
           {"tema": "Modelos de IA", "url": "https://hnrss.org/newest?q=AI+model"},
           {"tema": "Política", "url": "https://feeds.bbci.co.uk/news/politics/rss.xml"}]


def feed(*titulos, canal="Canal"):
    itens = "".join(f"<item><title>{t}</title><link>https://x/{i}</link></item>" for i, t in enumerate(titulos))
    return f"<rss><channel><title>{canal}</title>{itens}</channel></rss>".encode()


class Caso(unittest.TestCase):
    def setUp(self):
        idioma._feitas.clear()
        self.lingua = "Portuguese"
        self.trocar("jarvis.texto.nome", lambda: self.lingua)

    def trocar(self, alvo, novo):
        troca = mock.patch(alvo, novo)
        troca.start()
        self.addCleanup(troca.stop)
        return novo


class Fontes(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        for onde, nome, valor in ((ajustes, "ARQUIVO", Path(pasta.name) / "ajustes.json"), (ajustes, "_chave_da_voz", lambda: "")):
            troca = mock.patch.object(onde, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)

    def ler(self, feeds):
        ajustes.ARQUIVO.write_text(json.dumps({"feeds": feeds}), encoding="utf-8")
        return ajustes.carregar()["feeds"]

    def test_de_fabrica_sao_em_portugues(self):
        self.assertEqual(ajustes.carregar()["feeds"], ajustes.FEEDS)
        self.assertFalse([f for f in ajustes.FEEDS if ".br" not in f["url"] and "globo.com" not in f["url"]])

    def test_quem_tinha_as_antigas_recebe_as_novas(self):
        self.assertEqual(self.ler(ANTIGAS), ajustes.FEEDS)

    def test_a_escolha_da_pessoa_fica(self):
        minhas = [{"tema": "Mundo", "url": "https://feeds.bbci.co.uk/news/world/rss.xml"}, {"tema": "Tecnologia", "url": "https://meu/rss"}]
        self.assertEqual(self.ler([minhas[0], ANTIGAS[2], minhas[1]]), [minhas[0], ajustes.FEEDS[2], minhas[1]])
        self.assertEqual(self.ler([]), [])
        self.assertEqual(self.ler(None), [])


class Leitura(Caso):
    def setUp(self):
        super().setUp()
        self.paginas = {}
        self.trocar("jarvis.radar.noticias.urlopen", self.abrir)
        self.trocar("jarvis.radar.perfil.assuntos", lambda: [])
        self.trocar("jarvis.radar.perfil.ordenar", list)

    def abrir(self, pedido, timeout=0):
        for parte, corpo in self.paginas.items():
            if parte in pedido.full_url:
                return io.BytesIO(corpo)
        raise OSError("fora do ar")

    def test_feed_comprimido_e_nome_do_portal(self):
        self.paginas["g1.globo.com"] = gzip.compress(feed(PORTUGUES, canal="g1 &gt; Tecnologia"))
        item, = noticias._itens("https://g1.globo.com/rss/g1/tecnologia/")
        self.assertEqual((item["titulo"], item["fonte"], item["lingua"]), (PORTUGUES, "G1", "Portuguese"))

    def test_fonte_fora_do_ar_cai_na_busca_do_tema(self):
        self.trocar("jarvis.radar.noticias.carregar", lambda: {"feeds": [{"tema": "Futebol", "url": "https://caiu/rss"}]})
        self.paginas["news.google.com/rss/search?q=Futebol"] = feed("Time vence o clássico no fim de semana")
        self.assertEqual([(n["tema"], n["titulo"]) for n in noticias.por_tema()], [("Futebol", "Time vence o clássico no fim de semana")])

    def test_em_portugues_nao_gasta_pedido(self):
        self.trocar("jarvis.radar.noticias.carregar", lambda: {"feeds": []})
        self.paginas[""] = feed(PORTUGUES, "Nvidia lança chip novo para carros")
        pedido = self.trocar("jarvis.nucleo.ia.em_json", mock.Mock())
        self.assertEqual(len(noticias.por_tema()), 6)
        pedido.assert_not_called()

    def test_estrangeira_chega_traduzida(self):
        self.trocar("jarvis.radar.noticias.carregar", lambda: {"feeds": [{"tema": "IA", "url": "https://hn/rss"}]})
        self.paginas["hn/rss"] = feed(INGLES, "OpenAI launches GPT-6")
        self.trocar("jarvis.nucleo.ia.em_json", lambda *_a, **_k: ["FBI investiga roubo de código", "OpenAI lança o GPT-6"])
        self.assertEqual([n["titulo"] for n in noticias.por_tema()], ["FBI investiga roubo de código", "OpenAI lança o GPT-6"])


class Lingua(unittest.TestCase):
    def test_reconhece(self):
        for texto, certa in ((INGLES, "English"), (PORTUGUES, "Portuguese"), ("", ""), ("OpenAI GPT-6", ""),
                             ("El Gobierno aprueba la reforma y los sindicatos protestan en las calles", "Spanish"),
                             ("Le gouvernement annonce une réforme des retraites dans les écoles", "French"),
                             ("Il governo approva la riforma delle pensioni con il voto della Camera", "Italian"),
                             ("Die Regierung beschließt eine Reform und der Bundestag stimmt nicht zu", "German"),
                             ("グーグルのAIモデルが盗まれた", "Japanese"),
                             ("Justiça manda Light restabelecer energia em até 12 horas no Rio", "Portuguese")):
            self.assertEqual(idioma.de(texto), certa, texto)


class Traducao(Caso):
    def test_titulo_e_resumo_num_pedido_e_so_uma_vez(self):
        pedido = self.trocar("jarvis.nucleo.ia.em_json", mock.Mock(return_value=["FBI investiga", "O código foi  levado."]))
        for _ in range(2):
            itens = [{"titulo": INGLES, "resumo": "The code was taken by hackers."}, {"titulo": PORTUGUES, "resumo": ""}]
            idioma.traduzir(itens)
            self.assertEqual(itens[0], {"titulo": "FBI investiga", "titulo_original": INGLES, "lingua": "Portuguese", "resumo": "O código foi levado."})
            self.assertEqual(itens[1], {"titulo": PORTUGUES, "resumo": ""})
        self.assertEqual(pedido.call_count, 1)

    def test_resposta_ruim_deixa_como_veio(self):
        for resposta in (None, {}, [], ["um", "dois"], [""], [None], [7]):
            self.trocar("jarvis.nucleo.ia.em_json", lambda *_a, resposta=resposta, **_k: resposta)
            itens = [{"titulo": INGLES}]
            idioma.traduzir(itens)
            self.assertEqual(itens, [{"titulo": INGLES}], resposta)

    def test_falha_do_modelo_nao_derruba_as_noticias(self):
        self.trocar("jarvis.nucleo.ia.em_json", mock.Mock(side_effect=OSError("sem rede")))
        itens = [{"titulo": INGLES}]
        idioma.traduzir(itens)
        self.assertEqual(itens, [{"titulo": INGLES}])

    def test_vale_a_lingua_escolhida(self):
        self.lingua = "English"
        pedido = self.trocar("jarvis.nucleo.ia.em_json", mock.Mock(return_value=["Google confirms theft"]))
        itens = [{"titulo": PORTUGUES}, {"titulo": INGLES}]
        idioma.traduzir(itens)
        self.assertEqual([i["titulo"] for i in itens], ["Google confirms theft", INGLES])
        self.assertIn("natural English", pedido.call_args.args[0])

    def test_guarda_um_tanto(self):
        self.trocar("jarvis.radar.idioma._GUARDADAS", 2)
        self.trocar("jarvis.nucleo.ia.em_json", lambda pedido, **_k: ["x"])
        for i in range(4):
            idioma.traduzir([{"titulo": f"The end of the world, part {i}"}])
        self.assertEqual(len(idioma._feitas), 2)


if __name__ == "__main__":
    unittest.main()
