from pathlib import Path
import sys, unittest, types
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# O terminal do Windows usa cp1252 e a busca escreve com acento; no app o motor de voz já troca para UTF-8.
for _saida in (sys.stdout, sys.stderr):
    if _saida is not None and hasattr(_saida, 'reconfigure'):
        _saida.reconfigure(encoding='utf-8', errors='replace')
from jarvis import texto
from jarvis.ferramentas import busca
from jarvis.nucleo import ia

class BuscaIdioma(unittest.TestCase):
    def setUp(self):
        self.language=patch('jarvis.ajustes.idioma',return_value='Portuguese').start()
        texto._CACHE['ate']=0
        busca._zerar_pausa()
    def tearDown(self):
        patch.stopall()
        texto._CACHE['ate']=0
    def test_portugues_mesmo_consulta_ingles(self):
        response=types.SimpleNamespace(candidates=[types.SimpleNamespace(content=types.SimpleNamespace(parts=[types.SimpleNamespace(text='Aprendizado de máquina encontra padrões em dados.')]))])
        received=[]
        def call(query,**kwargs):received.append((query,kwargs));return response
        with patch.object(ia,'chamar',call):
            result=busca.ferramenta({'query':'machine learning','mode':'search'})
        self.assertIn('Aprendizado',result)
        self.assertEqual(received[0][0],'machine learning')
        self.assertEqual(received[0][1]['nivel'],ia.BUSCA)
        self.assertIn('Brazilian Portuguese',received[0][1]['config']['system_instruction'])
        self.assertEqual(texto.titulo_busca('search','ML de void'),'Busca — ML de void')
    def test_todos_modos_respeitam_lingua(self):
        with patch.object(busca,'_perguntar_ia',return_value='Resultado em português.') as generated:
            for mode in ('search','research','price','compare'):
                args={'query':'ML de void','mode':mode}
                if mode=='compare':args['items']=['produto A','produto B']
                self.assertEqual(busca.ferramenta(args),'Resultado em português.')
                self.assertFalse(texto.titulo_busca(mode,'teste').startswith(mode.upper()))
            self.assertEqual(generated.call_count,4)
    def test_fallback_sem_google(self):
        results=[{'title':'Aprendizado de máquina','snippet':'Uma fonte brasileira.','url':'https://example.org/artigo'}]
        with patch.object(busca,'_perguntar_ia',side_effect=RuntimeError('429')),patch.object(busca,'buscar_ddg',return_value=results):
            result=busca.ferramenta({'query':'machine learning'})
        self.assertTrue(result.startswith('Resultados para: machine learning'))
        self.assertIn('Fonte: https://example.org/artigo',result)
        self.assertEqual(busca._regiao_busca(),'br-pt')
    def test_erros_e_vazio(self):
        self.assertEqual(busca.ferramenta({}),'Informe o que deseja buscar.')
        self.assertEqual(busca._em_texto('teste',[]),'Nenhum resultado encontrado para: teste')
        with patch.object(busca,'_busca_comum',side_effect=RuntimeError('indisponível')):
            self.assertEqual(busca.ferramenta({'query':'teste'}),'Falha na busca: indisponível')
    def test_idiomas_configurados(self):
        for language,label,region in [('English','Search','us-en'),('Spanish','Búsqueda','es-es'),('French','Recherche','fr-fr'),('Italian','Ricerca','it-it'),('German','Suche','de-de'),('Japanese','検索','jp-jp')]:
            with patch('jarvis.ajustes.idioma',return_value=language):
                texto._CACHE['ate']=0
                self.assertEqual(texto.titulo_busca('search','termo'),label+' — termo')
                self.assertIn(language,busca._config_busca()['system_instruction'])
                self.assertEqual(busca._regiao_busca(),region)
    def test_regiao_no_ddg(self):
        calls=[]
        class DDG:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def text(self,query,**kwargs):calls.append(kwargs);return [{'title':'Texto','body':'Trecho','href':'https://example.org'}]
            def news(self,query,**kwargs):calls.append(kwargs);return [{'title':'Notícia','body':'Trecho','url':'https://example.org'}]
        with patch.object(busca,'_cliente_ddg',side_effect=DDG):
            self.assertEqual(len(busca.buscar_ddg('query')),1)
            self.assertEqual(len(busca.noticias_ddg('query')),1)
        self.assertEqual([c['region'] for c in calls],['br-pt','br-pt'])

if __name__ == '__main__':
    unittest.main(verbosity=2)
