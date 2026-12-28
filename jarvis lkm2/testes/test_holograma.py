"""Os hologramas prontos, o cérebro, os arquivos 3D e a galeria."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis import camera, holograma


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        ajuste = mock.patch.object(holograma, "pasta", lambda: self.tmp / "hologramas")
        ajuste.start()
        self.addCleanup(ajuste.stop)
        self.cenas = []
        holograma.ao_mostrar(self.cenas.append)
        holograma.ao_fechar(lambda: self.cenas.append({"tipo": "fechado"}))

    def tearDown(self):
        holograma.ao_mostrar(None)
        holograma.ao_fechar(None)
        holograma.marcar(False)
        holograma._estado["atual"] = None
        shutil.rmtree(self.tmp, ignore_errors=True)


class Escolha(unittest.TestCase):
    def test_prontos_e_o_resto(self):
        casos = {"sistema solar": "solar", "um holograma do planeta terra": "terra", "o coração": "coracao",
                 "DNA": "dna", "dupla hélice": "dna", "cubo": "tesseract", "galáxia": "galaxia"}
        for texto, chave in casos.items():
            self.assertEqual(holograma.escolher(texto), chave, texto)
        for texto in ("um motor V8", "cubo mágico", "planeta marte", "a torre eiffel"):
            self.assertIsNone(holograma.escolher(texto), texto)

    def test_cerebro_do_jarvis(self):
        for texto in ("seu cérebro", "o cérebro do Jarvis", "cerebro", "sua mente", "como você funciona por dentro"):
            self.assertTrue(holograma.e_cerebro(texto), texto)
        for texto in ("um cérebro humano", "jarvis", "sistema solar", "minha casa"):
            self.assertFalse(holograma.e_cerebro(texto), texto)


class Cerebro(unittest.TestCase):
    def setUp(self):
        self.cenas = []
        holograma.ao_mostrar(self.cenas.append)

    def tearDown(self):
        holograma.ao_mostrar(None)
        holograma.marcar(False)
        holograma._estado["atual"] = None

    def test_abre_com_os_numeros_de_verdade(self):
        r = holograma.executar({"acao": "abrir", "objeto": "seu cérebro"})
        self.assertTrue(r["ok"], r)
        cena = self.cenas[-1]
        self.assertEqual(cena["tipo"], "cerebro")
        self.assertEqual([g["id"] for g in cena["dados"]["regioes"]], ["raciocinio", "memoria", "ferramentas", "visao", "corpo", "voz"])
        self.assertGreater(cena["dados"]["codigo"]["linhas"], 1000)
        self.assertIn("Memória", r["regioes"])
        self.assertIn("cerebro", holograma.executar({"acao": "estado"}))


class Abrir(Base):
    def test_pronto_abre_na_hora_sem_agente(self):
        r = holograma.executar({"acao": "abrir", "objeto": "sistema solar"})
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.cenas[-1], {"tipo": "pronto", "id": "pronto:solar", "chave": "solar", "titulo": "Sistema solar"})
        self.assertTrue(holograma.executar({"acao": "estado"})["aberto"])
        holograma.executar({"acao": "fechar"})
        self.assertEqual(self.cenas[-1], {"tipo": "fechado"})

    def test_cor_rosa(self):
        self.assertFalse(holograma.executar({"acao": "cor", "tema": "rosa"})["ok"])     # sem holograma aberto
        holograma.executar({"acao": "abrir", "objeto": "o coração"})
        self.assertTrue(holograma.executar({"acao": "cor", "tema": "rosa"})["ok"])
        self.assertEqual(self.cenas[-1], {"tipo": "tema", "tema": "sexta"})             # a página não mudou
        self.assertIn("rosa", holograma.executar({"acao": "cor", "tema": "sexta"})["detalhe"])

    def test_arquivo_3d(self):
        origem = self.tmp / "Carro Esporte.glb"
        origem.write_bytes(b"glTF")
        r = holograma.executar({"acao": "abrir", "arquivo": str(origem)})
        self.assertTrue(r["ok"], r)
        cena = self.cenas[-1]
        self.assertEqual(cena["formato"], "glb")
        self.assertTrue(cena["url"].startswith("jarvis://app/holo/arquivos/carro-esporte.glb"))
        self.assertTrue((holograma.pasta() / "arquivos" / "carro-esporte.glb").is_file())
        self.assertFalse(holograma.executar({"acao": "abrir", "arquivo": str(self.tmp / "x.fbx")})["ok"])

    def test_galeria_miniatura_e_peca_apontada(self):
        holograma.executar({"acao": "abrir", "objeto": "o coração"})
        itens = holograma.galeria()
        self.assertIn("pronto:coracao", [i["id"] for i in itens])
        png = "data:image/jpeg;base64," + __import__("base64").b64encode(bytes([0xFF, 0xD8, 0xFF])).decode()
        self.assertTrue(holograma.salvar_miniatura("pronto:coracao", png))
        self.assertFalse(holograma.salvar_miniatura("pronto:coracao", "javascript:alert(1)"))
        item = next(i for i in holograma.galeria() if i["id"] == "pronto:coracao")
        self.assertTrue(item["miniatura"].startswith("jarvis://app/holo/miniaturas/"))
        holograma.apontou("Aorta", ["Coração", "Aorta"], "pronto:coracao")
        estado = holograma.executar({"acao": "estado"})
        self.assertEqual(estado["apontando"]["parte"], "Aorta")
        self.assertEqual(estado["apontando"]["caminho"], "Coração › Aorta")
        self.assertTrue(holograma.abrir_id("pronto:solar")["ok"])
        self.assertIsNone(holograma.executar({"acao": "estado"})["apontando"])  # trocou de modelo, esquece o dedo
        self.assertFalse(holograma.abrir_id("gerado:nao-existe")["ok"])


class SemAOficina(Base):
    """A versão grátis: o que é da oficina é recusado em palavras, e o que já foi modelado ainda abre."""

    def test_a_sexta_nao_e_holograma(self):
        r = holograma.executar({"acao": "abrir", "objeto": "Sexta-feira"})
        self.assertFalse(r["ok"])
        self.assertIn("versão completa", r["detalhe"])
        self.assertNotIn("holograma", r["detalhe"].lower())
        self.assertEqual(self.cenas, [])

    def setUp(self):
        super().setUp()
        ajuste = mock.patch.object(holograma, "parte", lambda nome: None)
        ajuste.start()
        self.addCleanup(ajuste.stop)

    def test_o_que_e_da_oficina(self):
        for p in ({"acao": "abrir", "objeto": "um motor V8"}, {"acao": "refinar", "mudanca": "x"}, {"acao": "gravar"}):
            with self.subTest(p=p):
                r = holograma.executar(p)
                self.assertFalse(r["ok"])
                self.assertIn("versão completa", r.get("detalhe") or r.get("erro") or "")
        self.assertEqual(self.cenas, [])
        self.assertTrue(holograma.executar({"acao": "estado"})["ok"])

    def test_o_que_ja_foi_modelado_continua_abrindo(self):
        holograma.pasta().mkdir(parents=True, exist_ok=True)
        (holograma.pasta() / "um-motor-v8.js").write_text(
            "export default function criar(THREE){ return { objeto: new THREE.Group() }; }", encoding="utf-8")
        self.assertTrue(holograma.executar({"acao": "abrir", "objeto": "aquele motor"})["ok"])
        self.assertIn("gerado:um-motor-v8", [i["id"] for i in holograma.galeria()])


class Camera(unittest.TestCase):
    def test_ouvintes_e_voz(self):
        vivo = camera.AoVivo()
        visto = []
        vivo.ouvir(visto.append)
        vivo.ouvir(visto.append)
        self.assertEqual(vivo.ouvintes(), 1)
        self.assertFalse(vivo.liberar_voz())  # sem câmera aberta, liberar = parar
        vivo.soltar(visto.append)
        self.assertEqual(vivo.ouvintes(), 0)


if __name__ == "__main__":
    unittest.main()
