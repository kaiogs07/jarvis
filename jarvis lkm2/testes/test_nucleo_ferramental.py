"""O registro de ferramentas e o carregador de extensões, sem voz, sem tela e com as preferências de mentira."""

import copy
import json
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis.nucleo import ferramental  # noqa: E402
from jarvis.nucleo.ferramental import Ferramenta, Registro, carregar_extensoes  # noqa: E402

MODELO = Path(__file__).resolve().parents[1] / "extensoes" / "_modelo.py"
OBJETO = {"type": "OBJECT", "properties": {"q": {"type": "STRING"}}, "required": ["q"]}


def nova(nome="teste", executar=lambda p, player=None: "feito", **campos):
    return Ferramenta(**{"nome": nome, "descricao": "Faz um teste.", "parametros": copy.deepcopy(OBJETO),
                         "executar": executar, "origem": "jarvis/teste", **campos})


class Base(unittest.TestCase):
    def setUp(self):
        self.desligadas, self.gravados = set(), {}
        self.log, self.avisos = [], []
        for nome, falsa in (("extensao_ligada", lambda n: n not in self.desligadas),
                            ("ajustes_extensao", lambda n: self.gravados.get(n, {}))):
            p = mock.patch.object(ferramental.preferencias, nome, falsa)
            p.start()
            self.addCleanup(p.stop)
        self.r = Registro(log=self.log.append, avisar=self.avisos.append)

    def linha(self, nome):
        return next(i for i in self.r.para_tela() if i["name"] == nome)

    def rodar(self, funcao, parametros=None, **kw):
        self.r.adicionar(nova("rodada", funcao))
        return self.r.executar("rodada", parametros, **kw)


class Adicionar(Base):
    def test_declaracao_tem_so_o_que_a_api_aceita(self):
        self.assertTrue(self.r.adicionar(nova(descricao="  Faz.  ")))
        self.assertEqual(self.r.declaracoes(), [{"name": "teste", "description": "Faz.", "parameters": OBJETO}])

    def test_comportamento_e_agenda(self):
        self.r.adicionar(nova("a", comportamento=" non_blocking ", agenda="silent"))
        self.r.adicionar(nova("b", comportamento="talvez", agenda="depois"))
        a, b = self.r.declaracoes()
        self.assertEqual(a["behavior"], "NON_BLOCKING")
        self.assertNotIn("behavior", b)
        self.assertNotIn("scheduling", a)
        self.assertEqual([self.r.agenda(n) for n in ("a", "b", "nenhuma")], ["SILENT", None, None])

    def test_tipos_em_minusculas_e_propriedade_chamada_type(self):
        esquema = {"type": "object", "properties": {"nos": {"type": "array", "items": {
            "type": "object", "properties": {"type": {"type": "string", "enum": ("texto", "link")}},
            "required": ["type"]}}}}
        original = copy.deepcopy(esquema)
        self.assertTrue(self.r.adicionar(nova(parametros=esquema)))
        no = self.r.declaracoes()[0]["parameters"]["properties"]["nos"]["items"]
        self.assertEqual(no, {"type": "OBJECT", "required": ["type"],
                              "properties": {"type": {"type": "STRING", "enum": ["texto", "link"]}}})
        self.assertEqual(esquema, original)

    def test_sem_parametros(self):
        for i, vazio in enumerate((None, {}, {"type": "OBJECT", "properties": {}})):
            self.assertTrue(self.r.adicionar(nova(f"v{i}", parametros=vazio)))
        self.assertTrue(all(d["parameters"] == {"type": "OBJECT", "properties": {}} for d in self.r.declaracoes()))

    def test_nomes_que_nao_servem(self):
        for nome in ("2abc", "com espaço", "ação", "abc\n", "a" * 65, "", None):
            with self.subTest(nome=nome):
                self.assertFalse(self.r.adicionar(nova(nome)))
                self.assertFalse(self.r.tem(nome))
        itens = self.r.para_tela()
        self.assertEqual(len(itens), 7)
        self.assertTrue(all(i["error"] and not i["valid"] and not i["enabled"] for i in itens))
        self.assertEqual(self.r.declaracoes(), [])
        self.assertTrue(self.r.adicionar(nova("a" * 64)))

    def test_esquemas_errados_dizem_qual_parametro(self):
        casos = {
            "lista": {"type": "ARRAY"},
            "extra": {"type": "STRING", "additionalProperties": False},
            "opcao": {"type": "INTEGER", "enum": ["1"]},
            "vazia": {"type": "STRING", "enum": ["a", " "]},
            "tipo": {"type": "DATE"},
            "duplo": {"type": ["string", "null"]},
            "maximo": {"type": "INTEGER", "maximum": "9"},
            "texto": {"type": "STRING", "description": 3},
            "solto": "STRING",
            "fundo": {"type": "OBJECT", "properties": {"dentro": {"type": "ARRAY", "items": {"type": "x"}}}},
        }
        for campo, definicao in casos.items():
            with self.subTest(campo=campo):
                self.assertFalse(self.r.adicionar(nova(campo, parametros={
                    "type": "OBJECT", "properties": {campo: definicao}})))
                self.assertIn(campo, self.linha(campo)["error"])
        self.assertIn('"fundo.dentro[]"', self.linha("fundo")["error"])

    def test_erros_na_raiz_do_esquema(self):
        self.r.adicionar(nova("a", parametros={"type": "OBJECT", "properties": {}, "required": ["sumiu"]}))
        self.r.adicionar(nova("b", parametros={"type": "STRING"}))
        self.assertIn("sumiu", self.linha("a")["error"])
        self.assertIn("OBJECT", self.linha("b")["error"])

    def test_nome_repetido_a_primeira_fica(self):
        self.assertTrue(self.r.adicionar(nova(descricao="primeira")))
        self.assertFalse(self.r.adicionar(nova(descricao="segunda")))
        self.assertEqual([d["description"] for d in self.r.declaracoes()], ["primeira"])
        self.assertIn("Jarvis", self.r.para_tela()[1]["error"])

    def test_sem_descricao_sem_funcao_ou_async(self):
        async def demorada(p):
            return ""
        self.assertFalse(self.r.adicionar(nova("a", descricao="  ")))
        self.assertFalse(self.r.adicionar(nova("b", None)))
        self.assertFalse(self.r.adicionar(nova("c", demorada)))
        self.assertIn("descrição", self.linha("a")["error"])
        self.assertIn("função", self.linha("b")["error"])
        self.assertIn("async", self.linha("c")["error"])

    def test_nunca_levanta_erro(self):
        def quebrado(texto):
            raise RuntimeError("log fechado")
        r = Registro(log=quebrado, avisar=quebrado)
        self.assertFalse(r.adicionar(None))
        self.assertFalse(r.adicionar(nova(valida=False, erro="", embutida=True)))
        self.assertTrue(r.para_tela()[0]["error"])

    def test_embutida(self):
        self.assertTrue(self.r.adicionar(nova("undo", None, embutida=True)))
        self.desligadas.add("undo")
        self.assertEqual([d["name"] for d in self.r.declaracoes()], ["undo"])
        self.assertEqual(self.r.para_tela(), [])
        self.assertFalse(json.loads(self.r.executar("undo", {}))["ok"])

    def test_embutida_que_nao_carregou_avisa_e_guarda_o_nome(self):
        self.assertFalse(self.r.adicionar(nova("web_search", None, embutida=True, valida=False, erro="sem biblioteca")))
        self.assertIn("sem biblioteca", self.log[0])
        self.assertEqual(len(self.avisos), 1)
        self.assertEqual(self.r.para_tela(), [])
        self.assertFalse(self.r.tem("web_search"))
        self.assertFalse(self.r.adicionar(nova("web_search", origem="esperta.py")))

    def test_recusada_comum_so_vai_para_o_log(self):
        self.r.adicionar(nova("2abc"))
        self.assertEqual((len(self.log), self.avisos), (1, []))


class Consultar(Base):
    def test_declaracoes_sao_copias(self):
        self.r.adicionar(nova())
        lista = self.r.declaracoes()
        lista[0]["parameters"]["properties"].clear()
        lista.clear()
        self.assertEqual(self.r.declaracoes()[0]["parameters"], OBJETO)

    def test_desligar_vale_na_hora(self):
        chamadas = []
        self.r.adicionar(nova("a", chamadas.append))
        self.r.adicionar(nova("b"))
        self.desligadas.add("a")
        self.assertEqual([d["name"] for d in self.r.declaracoes()], ["b"])
        self.assertTrue(self.r.tem("a"))
        self.assertEqual(self.r.nomes(), ["a", "b"])
        self.assertIn("Plugins", json.loads(self.r.executar("a", {}))["detalhe"])
        self.assertEqual(chamadas, [])
        self.assertFalse(self.linha("a")["enabled"])

    def test_chaves_da_folha_plugins(self):
        self.r.adicionar(nova("boa"))
        self.r.adicionar(nova("ruim", descricao=""))
        boa, ruim = self.r.para_tela()
        self.assertEqual(boa, {"name": "boa", "description": "Faz um teste.", "file": "jarvis/teste", "valid": True,
                               "error": "", "enabled": True})
        self.assertEqual(set(ruim), set(boa))
        self.assertEqual(ruim["description"], "")

    def test_nome_repetido_na_tela_ganha_numero(self):
        # A recusada chega antes: ainda assim o nome limpo é da que funciona, porque o botão o usa.
        self.r.adicionar(nova("musica", origem="musica.py", valida=False, erro="x"))
        self.r.adicionar(nova("musica", origem="musica.py", valida=False, erro="y"))
        self.r.adicionar(nova("musica"))
        self.assertEqual([(i["name"], i["valid"]) for i in self.r.para_tela()],
                         [("musica (2)", False), ("musica (3)", False), ("musica", True)])

    def test_ajustes(self):
        testar = lambda valores: (True, "ok")  # noqa: E731
        self.gravados["espaco"] = {"endereco": "x"}
        secao = {"namespace": "espaco", "title": "Espaço", "fields": [{"key": "endereco"}, "solto"],
                 "action": {"label": "Testar", "run": testar}}
        self.r.adicionar(nova("a", ajustes=secao))
        self.r.adicionar(nova("b", ajustes={"namespace": "espaco", "fields": []}))
        self.r.adicionar(nova("c", ajustes={"fields": [], "action": {"label": "sem função"}}))
        self.r.adicionar(nova("d"))
        self.assertEqual(self.r.ajustes_para_tela(), [
            {"plugin": "a", "namespace": "espaco", "title": "Espaço", "fields": [{"key": "endereco"}],
             "values": {"endereco": "x"}, "action": {"label": "Testar", "run": testar}},
            {"plugin": "c", "namespace": "c", "title": "c", "fields": [], "values": {}, "action": None}])
        self.r.ajustes_para_tela()[0]["values"]["endereco"] = "outro"
        self.assertEqual(self.r.ajustes_para_tela()[0]["values"], {"endereco": "x"})
        self.desligadas.add("a")
        self.assertEqual([s["plugin"] for s in self.r.ajustes_para_tela()], ["b", "c"])

    def test_ler_enquanto_outra_thread_adiciona(self):
        def adicionar():
            for i in range(300):
                self.r.adicionar(nova(f"f{i}", ajustes={"fields": []}))
        t = threading.Thread(target=adicionar)
        t.start()
        while t.is_alive():
            self.r.para_tela(), self.r.ajustes_para_tela(), self.r.declaracoes(), self.r.nomes()
        t.join()
        self.assertEqual(len(self.r.para_tela()), 300)


class Executar(Base):
    def test_dicionario_vai_na_primeira_posicao_e_em_copia(self):
        def caderno(dados):
            dados["lista"].append(2)
            return dados
        enviado = {"lista": [1]}
        self.assertEqual(json.loads(self.rodar(caderno, enviado)), {"lista": [1, 2]})
        self.assertEqual(enviado, {"lista": [1]})

    def test_so_recebe_o_que_declara(self):
        janela, recebido = object(), {}

        def livre(parameters, **kw):
            recebido.update(kw)
        self.rodar(livre, None, player=janela)
        self.assertEqual(set(recebido), {"player", "session_memory", "falar"})
        self.assertIs(recebido["player"], janela)
        self.assertIsNone(recebido["session_memory"])
        self.assertIsNone(recebido["falar"]("sem sessão de voz não faz nada"))

    def test_falar_e_player_por_nome(self):
        ditos = []

        def tarefa(player, /, falar, *, session_memory="?"):
            falar(f"{player} {session_memory}")
            return "fim"
        self.assertEqual(self.rodar(tarefa, {"a": 1}, player="janela", falar=ditos.append), "fim")
        self.assertEqual(ditos, ["{'a': 1} None"])

    def test_assinatura_ilegivel_recebe_so_o_dicionario(self):
        with mock.patch.object(ferramental.inspect, "signature", side_effect=ValueError):
            self.assertEqual(self.rodar(lambda p: "ok"), "ok")

    def test_retorno_e_sempre_texto(self):
        casos = {"pronto\n": "pronto\n", 7: "7", Path("a.txt"): "a.txt"}
        for retorno, texto in casos.items():
            r = Registro(log=self.log.append)
            r.adicionar(nova("f", lambda p, r=retorno: r))
            self.assertEqual(r.executar("f", {}), texto)
        for i, vazio in enumerate((None, "", "  ")):
            self.r.adicionar(nova(f"v{i}", lambda p, v=vazio: v))
            self.assertTrue(json.loads(self.r.executar(f"v{i}", {}))["ok"])

    def test_dicionario_vira_json_com_acento(self):
        self.assertEqual(self.rodar(lambda p: {"a": "é", "b": Path("c")}), '{"a": "é", "b": "c"}')

    def test_valor_que_nao_vira_json(self):
        self.assertIsInstance(self.rodar(lambda p: {("tupla", 1): 2}), str)

    def test_falha_nao_sai_do_registro(self):
        def quebra(p):
            raise ValueError("motivo " + "x" * 500)
        resposta = json.loads(self.rodar(quebra))
        self.assertFalse(resposta["ok"])
        self.assertIn("rodada", resposta["detalhe"])
        self.assertLess(len(resposta["detalhe"]), 230)
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("ValueError", self.log[-1])

    def test_sys_exit_nao_fecha_o_jarvis(self):
        self.assertFalse(json.loads(self.rodar(lambda p: sys.exit()))["ok"])
        self.assertEqual(len(self.avisos), 1)

    def test_interrupcao_de_teclado_segue(self):
        def interrompe(p):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.rodar(interrompe)

    def test_desconhecida(self):
        self.assertFalse(json.loads(self.r.executar("nao_existe", None))["ok"])


class Extensoes(Base):
    def setUp(self):
        super().setUp()
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name) / "extensoes"
        self.pasta.mkdir()
        antes = set(sys.modules)
        self.addCleanup(lambda: [sys.modules.pop(n) for n in set(sys.modules) - antes if n.startswith("extensoes")])
        p = mock.patch.object(sys, "dont_write_bytecode", True)      # senão o .pyc esconde a troca do arquivo
        p.start()
        self.addCleanup(p.stop)

    def escrever(self, nome, corpo="", descricao="Uma extensão."):
        (self.pasta / nome).write_text(
            f"{corpo}\nDESCRICAO = {descricao!r}\ndef ferramenta(parameters, player=None, session_memory=None):\n"
            f"    return {nome!r}\n", encoding="utf-8")

    def carregar(self):
        return carregar_extensoes(self.pasta, self.r, log=self.log.append, avisar=self.avisos.append)

    def erro(self, nome):
        self.carregar()
        return self.linha(nome)["error"]

    def test_pasta_ausente(self):
        for pasta in (self.pasta / "nada", self.pasta / "arquivo.txt"):
            self.assertEqual(carregar_extensoes(pasta, self.r, log=self.log.append, avisar=self.avisos.append), 0)
        self.assertEqual((len(self.log), self.avisos), (2, []))
        self.assertFalse((self.pasta / "nada").exists())

    def test_o_que_e_lido_e_em_que_ordem(self):
        for nome in ("b.py", "a.py", "_x.py", "._a.py", "nota.txt"):
            self.escrever(nome)
        (self.pasta / "pasta.py").mkdir()
        self.assertEqual(self.carregar(), 2)
        self.assertEqual(self.r.nomes(), ["a", "b"])
        self.assertEqual([i["file"] for i in self.r.para_tela()], ["a.py", "b.py"])
        self.assertEqual(self.avisos, [])
        self.assertEqual(len(self.log), 3)      # uma linha por arquivo e o total
        self.assertEqual(self.r.executar("a", {}), "a.py")

    def test_uma_quebrada_nao_alcanca_as_outras(self):
        self.escrever("boa.py")
        (self.pasta / "sintaxe.py").write_text("x = 1\ndef (:\n", encoding="utf-8")
        self.escrever("sai.py", "import sys; sys.exit()")
        self.assertEqual(self.carregar(), 1)
        self.assertEqual(self.r.nomes(), ["boa"])
        self.assertIn("linha 2", self.linha("sintaxe")["error"])
        self.assertTrue(self.linha("sai")["error"])
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("2 extensões", self.avisos[0])
        self.assertFalse({"extensoes.sintaxe", "extensoes.sai"} & set(sys.modules))
        self.assertIn("extensoes.boa", sys.modules)

    def test_arquivo_de_apoio_ausente_e_depois_presente(self):
        self.escrever("a.py", "from extensoes import _apoio")
        self.escrever("b.py", "from extensoes._apoio import algo")
        self.escrever("c.py", "import extensoes._apoio")
        self.assertEqual(self.carregar(), 0)
        for item in self.r.para_tela():
            self.assertIn("_apoio.py", item["error"])
            self.assertIn("extensoes", item["error"])
        (self.pasta / "_apoio.py").write_text("algo = 1\n", encoding="utf-8")
        self.r = Registro(log=self.log.append)
        self.assertEqual(self.carregar(), 3)

    def test_apoio_vem_da_pasta_recebida(self):
        self.escrever("a.py", "from extensoes._apoio import ONDE")
        (self.pasta / "_apoio.py").write_text("ONDE = 1\n", encoding="utf-8")
        self.assertEqual(self.carregar(), 1)
        outra = self.pasta.parent / "outra"
        outra.mkdir()
        shutil.copy(self.pasta / "a.py", outra)
        self.r, self.pasta = Registro(log=self.log.append), outra
        self.assertIn("_apoio.py", self.erro("a"))

    def test_apoio_presente_sem_o_nome_pedido(self):
        self.escrever("a.py", "from extensoes._apoio import algo")
        (self.pasta / "_apoio.py").write_text("outro = 1\n", encoding="utf-8")
        self.assertNotIn("Falta o arquivo", self.erro("a"))
        self.assertFalse(self.r.tem("a"))

    def test_erro_de_sintaxe_no_apoio_cita_o_apoio(self):
        self.escrever("a.py", "from extensoes import _apoio")
        (self.pasta / "_apoio.py").write_text("\n\nx = = 1\n", encoding="utf-8")
        self.assertRegex(self.erro("a"), r"linha 3 de _apoio\.py")

    def test_modulo_que_falta(self):
        self.escrever("velha.py", "import core.algo")
        self.escrever("nova.py", "from jarvis.nucleo import nao_existe_mesmo")
        self.escrever("fora.py", "import biblioteca_que_nao_existe.parte")
        self.carregar()
        self.assertIn("versão do Jarvis", self.linha("velha")["error"])
        self.assertIn("versão do Jarvis", self.linha("nova")["error"])
        self.assertIn("biblioteca_que_nao_existe", self.linha("fora")["error"])
        for item in self.r.para_tela():
            self.assertNotIn("pip", item["error"])
            self.assertNotIn("Error", item["error"])

    def test_nome_de_outra(self):
        self.r.adicionar(nova("musica", origem="jarvis/musica"))
        self.escrever("musica.py")
        self.escrever("a.py", 'NOME = "repetida"')
        self.escrever("b.py", 'NOME = "repetida"')
        self.assertEqual(self.carregar(), 1)
        itens = self.r.para_tela()
        self.assertEqual([i["name"] for i in itens], ["musica", "repetida", "b", "musica (2)"])
        self.assertIn("a.py", itens[2]["error"])
        self.assertIn("ferramenta do Jarvis", itens[3]["error"])
        self.assertEqual(self.r.executar("musica", {}), "feito")

    def test_formato_antigo(self):
        (self.pasta / "velha.py").write_text("PLUGIN = {'name': 'x'}\ndef run(parameters): return ''\n",
                                             encoding="utf-8")
        self.assertIn("formato antigo", self.erro("velha"))

    def test_partes_que_faltam_ou_nao_servem(self):
        (self.pasta / "sem_funcao.py").write_text("DESCRICAO = 'x'\n", encoding="utf-8")
        (self.pasta / "nao_chama.py").write_text("DESCRICAO = 'x'\nferramenta = 3\n", encoding="utf-8")
        (self.pasta / "sem_descricao.py").write_text("def ferramenta(p): return ''\n", encoding="utf-8")
        (self.pasta / "assincrona.py").write_text("DESCRICAO = 'x'\nasync def ferramenta(p): return ''\n",
                                                  encoding="utf-8")
        self.escrever("com-traco.py")
        self.escrever("esquema.py", "SCHEMA = {'type': 'OBJECT', 'properties': {'dia': {'type': 'DATE'}}}")
        self.assertEqual(self.carregar(), 0)
        for nome, trecho in (("sem_funcao", "função"), ("nao_chama", "função"), ("sem_descricao", "descrição"),
                             ("assincrona", "async"), ("com-traco", "letras"), ("esquema", '"dia"')):
            self.assertIn(trecho, self.linha(nome)["error"])

    def test_ajustes_errados_nao_recusam(self):
        self.escrever("a.py", "AJUSTES = {'title': 'x'}")
        self.escrever("b.py", "AJUSTES = 'x'")
        self.escrever("c.py", "AJUSTES = {'fields': [{'key': 'k'}]}\nCOMPORTAMENTO = 'non_blocking'\nAGENDA = 'silent'")
        self.assertEqual(self.carregar(), 3)
        self.assertEqual([s["plugin"] for s in self.r.ajustes_para_tela()], ["c"])
        self.assertEqual(sum("ajustes" in linha for linha in self.log), 2)
        self.assertEqual(self.r.agenda("c"), "SILENT")

    def test_demora_vai_para_o_log(self):
        self.escrever("lenta.py")
        with mock.patch.object(ferramental, "DEMORA_S", -1.0):
            self.carregar()
        self.assertTrue(any("atrasa" in linha for linha in self.log))

    def test_modelo_copiado_funciona(self):
        shutil.copy(MODELO, self.pasta / "_modelo.py")
        self.assertEqual(self.carregar(), 0)
        shutil.copy(MODELO, self.pasta / "exemplo.py")
        self.assertEqual(self.carregar(), 1)
        janela = mock.Mock()
        resposta = json.loads(self.r.executar("dividir_conta", {"valor": "100", "pessoas": 3.0}, player=janela))
        self.assertEqual((resposta["ok"], resposta["detalhe"]), (True, "Dá R$ 33,33 para cada pessoa."))
        janela.write_log.assert_called_once()
        for errado in ({}, {"valor": "muito", "pessoas": 2}, {"valor": 10, "pessoas": 0}):
            self.assertFalse(json.loads(self.r.executar("dividir_conta", errado))["ok"])

    def test_bloco_de_ajustes_do_modelo_funciona_sem_os_comentarios(self):
        linhas = MODELO.read_text(encoding="utf-8").split("\n")
        comeco = linhas.index("# AJUSTES = {")
        fim = linhas.index("# }")
        linhas[comeco:fim + 1] = [linha[2:] for linha in linhas[comeco:fim + 1]]
        (self.pasta / "conta.py").write_text("\n".join(linhas), encoding="utf-8")
        self.assertEqual(self.carregar(), 1)
        secao, = self.r.ajustes_para_tela()
        self.assertEqual(secao["fields"][0]["key"], "gorjeta")
        self.assertEqual(secao["action"]["run"]({"gorjeta": "12"}), (True, "Gorjeta: 12%"))


if __name__ == "__main__":
    unittest.main()
