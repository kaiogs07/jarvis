// O que se encaixa na janela principal. A versão grátis traz completa.tsx e laboratorio.tsx vazios; as outras
// trazem os seus, com o mesmo nome, e a montagem (scripts/construir.mjs) põe um no lugar do outro.
import type { ComponentType, ReactNode } from "react";

export type Acao = { titulo: string; detalhe?: string; icone: string; fazer: () => void };
export type Corpo = (props: { p: Record<string, any> }) => ReactNode;
/** O conteúdo de um widget, pelo id que o Python manda. */
export type Widgets = Record<string, { icone: string; Corpo: Corpo }>;

export type Completa = {
  /** As marcas de design/comandos.ts que valem aqui. */
  tem: readonly string[];
  /** A janela inteira quando quem comanda não é o Jarvis. */
  personas: Record<string, ComponentType>;
  /** Trabalho em andamento no topo da coluna; `senao` é o que aparece quando não há nenhum. */
  Trabalho?: ComponentType<{ senao: ReactNode }>;
  /** Por cima da janela, em qualquer persona. */
  PorCima?: ComponentType;
  /** Botões da barra do topo, antes e depois do check-up. */
  topo: { Antes?: ComponentType; Depois?: ComponentType };
  /** Central de controles: mais um ladrilho e os primeiros atalhos. */
  centro: { Ladrilho?: ComponentType; atalhos: { icone: string; texto: string; fazer: () => void }[] };
  /** A página de contas dos Ajustes: na busca, na barra de baixo e na folha de plugins. */
  contas?: { acao: Acao; botao: string };
  busca: { ajustes: string; depoisDaMemoria: Acao[]; antesDosAtalhos: Acao[] };
  folhas: Record<string, ComponentType>;
  widgets: Widgets;
};

export type Laboratorio = Pick<Completa, "tem" | "widgets">;
