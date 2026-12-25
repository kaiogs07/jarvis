// O que dá para pedir ao Jarvis, na busca ⌘K da janela principal. A mesma lista está na página Comandos dos
// Ajustes (jarvis/painel/pagina.html). Cada linha: frase de exemplo, o que acontece, o painel que ela abre
// (quando é um) e em que versão ela vale.

export type Painel = { tipo: string; consulta?: string; tema?: string };
/** Sem marca, vale em todas. "gratis" é o que muda de texto quando não há a completa. */
type Versao = "gratis" | "completa" | "google";
type Linha = [frase: string, explicacao: string, painel?: Painel, versao?: Versao];
export type Comando = [frase: string, explicacao: string, painel?: Painel];
export type Grupo = [titulo: string, comandos: Comando[]];

const TODOS: [titulo: string, linhas: Linha[]][] = [
  ["Documentos", [
    ["Resume o PDF que está na área de trabalho", "Lê PDF, Word, planilha, foto e áudio e responde sobre o conteúdo.", undefined, "gratis"],
    ["Acha o contrato do João nos meus documentos", "Procura o arquivo pelo nome e abre.", undefined, "gratis"],
    ["Acha aquele documento que fala de reajuste de aluguel", "Procura nos seus arquivos pelo assunto, mesmo sem você lembrar o nome.", { tipo: "arquivos", consulta: "reajuste de aluguel" }, "completa"],
    ["Qual o prazo de entrega no contrato?", "Responde com o trecho do documento e mostra de onde tirou.", { tipo: "resposta", consulta: "Qual o prazo de entrega no contrato?" }, "completa"],
    ["Destaca esse trecho", "Marca na tela a parte do documento que está aberta.", undefined, "completa"],
    ["Analisa a planilha de vendas que está na área de trabalho", "Lê o arquivo e monta um painel com números e gráficos.", undefined, "completa"],
    ["Cria um PDF com o resumo dessa conversa", "Gera PDF, Word, Excel ou PowerPoint e diz onde salvou.", undefined, "completa"],
  ]],
  ["Vídeos", [
    ["Em que parte do vídeo eu falo de orçamento?", "Acha a fala nos vídeos das suas pastas e abre no segundo certo.", undefined, "completa"],
    ["Nesse vídeo, onde ele fala de preço?", "Procura só no vídeo que está tocando ou aberto no YouTube.", undefined, "completa"],
    ["Mostra os momentos em que eu falo de cliente", "Abre a lista de momentos; clique em um para tocar.", { tipo: "videos", consulta: "cliente" }, "completa"],
    ["Pausa · Continua", "Para e retoma o vídeo. Pausado, o microfone volta a ouvir."],
    ["Avança 30 segundos · Volta um pouco · Vai para o minuto 2", "Pula dentro do vídeo que está na tela."],
    ["Liga o som · Tira o som · Fecha o vídeo", "O vídeo sempre começa sem som."],
    ["Toca o trailer de Duna", "Procura no YouTube e passa na tela do Jarvis."],
    ["Resume esse vídeo do YouTube", "Conta o que o vídeo diz sem você assistir."],
  ]],
  ["Modos de trabalho", [
    ["Salva isso como modo edição", "Guarda os programas abertos e a posição de cada janela.", undefined, "completa"],
    ["Modo edição", "Reabre os programas e põe cada janela no lugar guardado.", undefined, "completa"],
    ["Desfaz o modo", "Volta as janelas para onde estavam antes.", undefined, "completa"],
    ["Quais modos eu tenho?", "Lista os modos salvos.", undefined, "completa"],
    ["Apaga o modo edição", "Remove um modo salvo.", undefined, "completa"],
  ]],
  ["Dia a dia", [
    ["Mostra minha agenda", "Abre os compromissos; precisa da conta Google ligada em Plugins.", { tipo: "agenda" }, "google"],
    ["Abre meus e-mails", "Mostra a caixa de entrada; precisa da conta Google ligada em Plugins.", { tipo: "email" }, "google"],
    ["Me dá o briefing do dia", "Agenda, e-mail, notícias e clima em uma tela.", { tipo: "briefing" }, "completa"],
    ["Me dá o resumo do dia", "Conta as notícias dos seus assuntos e o tempo.", undefined, "gratis"],
    ["Quais as notícias de tecnologia?", "Abre as matérias do tema para ler.", { tipo: "noticias", tema: "tecnologia" }],
    ["Pesquisa preço de câmera mirrorless", "Busca na internet e mostra as fontes.", { tipo: "pesquisa", consulta: "preço de câmera mirrorless" }],
    ["Como está o tempo em São Paulo?", "Diz a previsão."],
    ["Me lembra às 15h de ligar para o cliente", "Cria um lembrete no horário."],
    ["Manda mensagem no WhatsApp para a Ana: chego em 10 minutos", "Escreve e envia pelo aplicativo.", undefined, "completa"],
  ]],
  ["Na tela", [
    ["Reagenda esse compromisso para amanhã às 10", "“Esse” é o item selecionado no painel aberto.", undefined, "google"],
    ["Acrescenta um gráfico", "Muda o painel que já está na tela.", undefined, "completa"],
    ["Transforma em rascunho", "Vira o conteúdo do painel em um rascunho de e-mail.", undefined, "completa"],
    ["O que tem na minha tela?", "Olha a tela e responde sobre o que está nela."],
  ]],
  ["Computador", [
    ["Abre o Premiere", "Abre qualquer programa instalado."],
    ["Aumenta o volume · Diminui o brilho", "Ajustes rápidos do Windows."],
    ["Tira um print", "Salva uma captura da tela."],
    ["Como está a máquina?", "Mostra processador, memória, placa de vídeo e disco.", { tipo: "monitor" }],
    ["Quanto gastei de IA?", "Mostra tokens e custo por ferramenta.", { tipo: "consumo" }, "completa"],
    ["Quais os maiores arquivos da pasta Downloads?", "Lista, move, copia e renomeia arquivos."],
    ["Organiza a área de trabalho", "Separa os arquivos em pastas por tipo."],
    ["Desfaz", "Reverte a última alteração que o Jarvis fez em arquivo ou ajuste."],
  ]],
  ["Memória", [
    ["Lembra que eu prefiro respostas curtas", "Guarda a informação para as próximas conversas."],
    ["O que você sabe sobre mim?", "Conta o que está guardado; dá para corrigir na página Memória."],
    ["Anota no caderno: ideia de vídeo sobre bastidores", "Cria ou completa uma nota no Obsidian.", undefined, "completa"],
    ["Pode desligar", "Fecha o Jarvis."],
  ]],
];

/** Os comandos do que está instalado. Painel só abre na completa: na grátis a frase vai para o campo de texto. */
export function comandos(tem: readonly string[]): Grupo[] {
  const completa = tem.includes("completa");
  const vale = (versao?: Versao) => !versao || (versao === "gratis" ? !completa : tem.includes(versao));
  return TODOS.map(([titulo, linhas]): Grupo => [
    titulo,
    linhas.filter((l) => vale(l[3])).map(([frase, explicacao, painel]): Comando => [frase, explicacao, completa ? painel : undefined]),
  ]).filter(([, linhas]) => linhas.length > 0);
}

/** Sem acento e em minúsculas, para a busca casar "notícia" com "noticia". */
export function simples(texto: string): string {
  return texto.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
}
