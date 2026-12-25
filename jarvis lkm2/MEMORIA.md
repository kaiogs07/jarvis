# Memória do Jarvis

Implementação de 08/10/2026. A voz, o texto, o painel e a mente usam a mesma base.

| Camada | Comportamento |
| --- | --- |
| Contexto rápido | Últimos turnos em ordem e com papéis, limitados por um orçamento de 2.400 tokens estimados, mais lembranças relevantes. O Live mantém também o contexto nativo da sessão. |
| Curto prazo | Conversa persistida no SQLite, acumulando até 12.000 tokens estimados por padrão. O painel mostra 0–100%. |
| Longo prazo | Resumos de assuntos e episódios, preferências e fatos com origem, confirmação, datas, versões e frequência de recuperação. |

Os orçamentos são estimativas de texto, não contagens exatas do modelo nem porcentagem de RAM. Podem ser ajustados no painel.

## Compactação

Ao preencher o curto prazo, uma tarefa em segundo plano resume os trechos antigos e mantém duas trocas recentes. Um turno excepcionalmente grande também pode ser compactado; o contexto rápido continua disponível dentro de seu limite.

A síntese usa o cérebro Google/Vertex já escolhido no aplicativo. EmbeddingGemma 2 serve à busca por significado; ele não escreve resumos. Quando a síntese não responde ou não passa na validação, há um resumo extrativo local, sinalizado no painel. Se a compactação não consegue concluir, os turnos permanecem pendentes.

O resumo, as fontes e a marcação dos turnos são salvos na mesma transação. As mensagens originais permanecem no banco. O sistema impede duas compactações concorrentes do mesmo lote e recupera trabalho interrompido.

Declarações do assistente e pedidos produzidos por ferramentas não são fatos confirmados do usuário. Uma pesquisa pontual não se transforma em preferência permanente. Fatos extraídos precisam citar literalmente uma mensagem do usuário. Correções feitas no painel prevalecem sobre resumos antigos.

## Busca e armazenamento

- **SQLite** é a fonte única, com WAL para leitura e escrita simultâneas.
- **FTS5**, o terceiro mecanismo sugerido, encontra nomes, palavras e termos exatos, inclusive sem acentos. Continua funcionando quando o modelo local está indisponível.
- **EmbeddingGemma 2** encontra relações de significado. Carrega apenas texto, normaliza vetores de 256 dimensões e roda em um processo isolado do Qt e do áudio.
- A combinação usa ordenação por relevância. Recuperações aumentam um contador; informações confirmadas e frequentemente consultadas ajudam a formar o contexto inicial.
- Resumos de compactação são espelhados como notas em `Memoria/Compactacoes` no cofre compartilhado do Obsidian. O Jarvis não sobrescreve edições do usuário nesses arquivos. Correções canônicas devem ser feitas na página Memória; editar o espelho no Obsidian não altera automaticamente o SQLite.

Arquivos:

```text
jarvis lkm2/dados/memoria/memoria.sqlite3
jarvis lkm2/dados/memoria/config.json
jarvis lkm2/dados/obsidian/Cofre Jarvis/Memoria/Compactacoes/*.md
```

As lembranças do JSON antigo e as últimas mensagens da mente são importadas uma vez. Os arquivos antigos são preservados. Fatos legados aparecem como contexto a verificar.

## Modelo instalado e portabilidade

A busca por sentido é opcional e roda num ambiente à parte. No Windows, `instalar-memoria.ps1` o cria e baixa o modelo oficial; no Mac, `./instalar-mac.sh --memoria-local`. Quem já tem o EmbeddingGemma 2 instalado em outra pasta aponta o Python dele em `dados/memoria/config.json` (`python_embedding`). A busca normal usa apenas arquivos locais.

O modo automático usa a GPU quando disponível, ou CPU. Usa bfloat16 em GPU compatível e float32 em CPU; não usa float16. Em falta de memória CUDA, tenta CPU. Após cinco minutos sem uso, libera o processo do modelo; a busca textual continua disponível durante uma nova carga.

Sem placa de vídeo também funciona, mais devagar. O script não altera as dependências do áudio nem da janela.

## Uso

Abra `http://127.0.0.1:8765/#memoria` para acompanhar a ocupação, buscar, consultar a origem, adicionar, corrigir ou esquecer uma lembrança. Alterações têm proteção contra versões desatualizadas. Esquecer retira a informação da recuperação e impede sua reintrodução por uma compactação antiga; não apaga o arquivo histórico original nem notas editadas no Obsidian.

Na voz, `save_memory` e `recall_memory` usam essa base. A ferramenta `memoria_jarvis` permite à voz e ao Hermes consultar estado, buscar e ler mensagens de origem. A memória paralela de arquivos do Hermes fica desativada neste caminho para não produzir versões divergentes.

Documentação oficial: https://ai.google.dev/gemma/docs/embeddinggemma/model_card_2
