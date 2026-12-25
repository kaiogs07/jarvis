// Estado do HUD. O Python manda mensagens pela ponte; aqui elas viram estado de tela.
// O nível de áudio NÃO passa pelo React: o núcleo lê `audio.nivel` direto a cada quadro.

import { useSyncExternalStore } from "react";
import { ouvir, type Mensagem } from "../src/ponte";

export type Visual = "desligado" | "escutando" | "falando" | "pensando" | "ocioso";
export type Linha = { hora: string; tag: "voce" | "jarvis" | "sistema" | "erro" | "arquivo"; texto: string };
export type Telas = Record<"esquerda" | "direita" | "extra", { id: string; recolhido?: boolean }[]>;
export type Folha = { nome: string; dados: Record<string, unknown> };

export type Config = {
  nome: string;
  usuario: string;
  acento: string;
  acento_padrao: string;
  voz: string;
  vozes: string[];
  versao: string;
  idioma: string;
  persona?: "jarvis" | "sexta";
};

export type Controles = {
  wake: { ready: boolean; enabled: boolean; awake: boolean };
  ptt: { ligado: boolean; tecla: string };
  briefing: boolean;
  autostart: boolean;
  tela_cheia: boolean;
  mudo: boolean;
  baixando_wake: boolean;
};

export type Noticias = {
  indice: number;
  total: number;
  item: { titulo: string; fonte: string; resumo: string; url: string };
  voto: number;
  imagem: string;
  carregando: boolean;
};

export type Video = { aberto: boolean; titulo?: string; pausado?: boolean; mudo?: boolean; pos?: number; dur?: number; volume?: number };
export type Trabalho = {
  id: string; agente: string; pasta: string; estado: string; linha: string; caminho?: string; pedido?: string;
  papel?: string; esforco?: string; permissao?: string; modelo?: string; grupo?: string; espera?: string;
  etapa?: string; depende?: string[]; continua?: string; tem_ponto?: boolean; sem_ponto?: string; desfeito?: boolean;
  isolado?: boolean; copia_aberta?: boolean; aplicado?: boolean; tem_sessao?: boolean; iniciado?: string;
  terminado?: string; duracao_s?: number | null; tokens_entrada?: number | null; tokens_saida?: number | null;
  custo_estimado?: number | null;
};

export type Estado = {
  pronto: boolean;
  config: Config;
  motor: { estado: string; mudo: boolean; visual: Visual };
  eventos: { hora: string; texto: string }[];
  log: Linha[];
  pacote: Record<string, any>;
  telas: Telas;
  titulos: Record<string, string>;
  ids: string[];
  controles: Controles | null;
  folha: Folha | null;
  alerta: { titulo: string; detalhe: string } | null;
  conteudo: { titulo: string; texto: string; hora: string } | null;
  revisao: { titulo: string; resumo: string; achados: any[]; incertos: string[]; hora: string } | null;
  quiz: { topico: string; i: number; total: number; pergunta: string; opcoes: string[]; respondida: boolean; veredito: any } | null;
  briefing: { hora: string; prioridade: string; detalhe: string; linhas: string[]; quando: number } | null;
  noticias: Noticias | null;
  temporario: { titulo: string; texto: string; serie: number[]; imagem_url?: string; fonte?: string } | null;
  area: { texto: string; quando: number } | null;
  camera: { ativa: boolean; url: string };
  previa: { url: string; quando: number } | null;
  video: Video;
  janela: { maximizada: boolean; tela_cheia: boolean; ativa: boolean };
  arrastando: boolean;
  arquivo: { nome: string; tamanho: string; extensao: string; quando: number } | null;
  remotoConectado: boolean;
  spotlight: boolean;
  centro: boolean;
  persona: "jarvis" | "sexta";
  fila: Trabalho[];
  pastas: string[];
  forma: Forma;
  maosPc: MaosPc;
  reuniao: { ligado: boolean; inicio: number };
};

/** Mãos no PC: a câmera liga e a mão move as janelas do Windows (cursor holográfico por cima de tudo). */
export type MaosPc = {
  ligado: boolean;
  camera_nome: string;
  camera_erro: string;
  /** O modo de trabalho que a palma aberta ativa, e de onde veio (escolhido, ultimo, unico). */
  modo_palma: string;
  modo_origem: string;
};

/** Como o Jarvis aparece: o orbe de sempre ou o busto humanoide (com montanhas ou fundo limpo). */
export type Forma = {
  forma: "orbe" | "humanoide";
  cenario: "montanhas" | "limpo";
  /** Câmera ligada só para a mão interagir com o humanoide. */
  camera: boolean;
  camera_nome: string;
  camera_erro: string;
};

const inicial: Estado = {
  pronto: false,
  config: { nome: "Jarvis", usuario: "", acento: "#9fdcff", acento_padrao: "#9fdcff", voz: "", vozes: [], versao: "", idioma: "Portuguese" },
  motor: { estado: "INITIALISING", mudo: false, visual: "ocioso" },
  eventos: [],
  log: [],
  pacote: {},
  telas: { esquerda: [], direita: [], extra: [] },
  titulos: {},
  ids: [],
  controles: null,
  folha: null,
  alerta: null,
  conteudo: null,
  revisao: null,
  quiz: null,
  briefing: null,
  noticias: null,
  temporario: null,
  area: null,
  camera: { ativa: false, url: "" },
  previa: null,
  video: { aberto: false },
  janela: { maximizada: false, tela_cheia: false, ativa: true },
  arrastando: false,
  arquivo: null,
  remotoConectado: false,
  spotlight: false,
  centro: false,
  persona: "jarvis",
  fila: [],
  pastas: [],
  forma: { forma: "orbe", cenario: "montanhas", camera: false, camera_nome: "", camera_erro: "" },
  maosPc: { ligado: false, camera_nome: "", camera_erro: "", modo_palma: "", modo_origem: "" },
  reuniao: { ligado: false, inicio: 0 },
};

let estado: Estado = inicial;
const ouvintes = new Set<() => void>();

export function ler(): Estado {
  return estado;
}

export function mudar(parcial: Partial<Estado> | ((e: Estado) => Partial<Estado>)) {
  const p = typeof parcial === "function" ? parcial(estado) : parcial;
  estado = { ...estado, ...p };
  ouvintes.forEach((fn) => fn());
}

export function useLoja<T>(seletor: (e: Estado) => T): T {
  return useSyncExternalStore(
    (fn) => {
      ouvintes.add(fn);
      return () => ouvintes.delete(fn);
    },
    () => seletor(estado),
  );
}

/** Nível de áudio 0..1, atualizado ~30 vezes por segundo pelo Python. */
export const audio = { nivel: 0, alvo: 0 };

function aplicar(m: Mensagem) {
  switch (m.tipo) {
    case "audio":
      audio.alvo = Number(m.n) || 0;
      return;
    case "config": {
      const config = m.dados as Config;
      document.documentElement.style.setProperty("--acento", config.acento || config.acento_padrao);
      const persona = config.persona === "sexta" ? "sexta" : config.persona === "jarvis" ? "jarvis" : estado.persona;
      document.documentElement.dataset.persona = persona;
      mudar({
        config,
        persona,
        pronto: true,
        briefing: persona === "sexta" ? null : estado.briefing,
      });
      return;
    }
    case "estado":
      mudar({ motor: { estado: String(m.estado), mudo: Boolean(m.mudo), visual: m.visual as Visual } });
      document.documentElement.dataset.visual = String(m.visual);
      return;
    case "evento":
      mudar((e) => ({ eventos: [...e.eventos.slice(-15), { hora: String(m.hora), texto: String(m.texto) }] }));
      return;
    case "eventos":
      mudar({ eventos: (m.itens as Estado["eventos"]) || [] });
      return;
    case "log":
      mudar((e) => ({ log: [...e.log.slice(-239), m.linha as Linha] }));
      return;
    case "historico":
      mudar({ log: (m.linhas as Linha[]) || [] });
      return;
    case "pacote":
      mudar({ pacote: (m.dados as Record<string, any>) || {} });
      return;
    case "telas":
      mudar({ telas: m.telas as Telas, titulos: (m.titulos as Record<string, string>) || {}, ids: (m.ids as string[]) || [] });
      return;
    case "controles":
      mudar({ controles: m.dados as Controles });
      return;
    case "folha":
      mudar({ folha: { nome: String(m.nome), dados: (m.dados as Record<string, unknown>) || {} }, spotlight: false, centro: false });
      return;
    case "folha_fechar":
      mudar({ folha: null });
      return;
    case "conteudo_fechar":
      mudar({ conteudo: null, revisao: null });
      return;
    case "alerta":
      mudar({ alerta: { titulo: String(m.titulo || ""), detalhe: String(m.detalhe || "") } });
      return;
    case "alerta_fechar":
      mudar({ alerta: null });
      return;
    case "conteudo":
      if (!m.texto) return;
      mudar({ conteudo: { titulo: String(m.titulo), texto: String(m.texto), hora: String(m.hora) }, revisao: null });
      return;
    case "revisao":
      mudar({ revisao: m as unknown as Estado["revisao"], conteudo: null });
      return;
    case "quiz":
      mudar({ quiz: m.dados as Estado["quiz"] });
      return;
    case "quiz_fechar":
      mudar({ quiz: null });
      return;
    case "briefing":
      if (estado.persona === "sexta") return;
      mudar({ briefing: { ...(m.dados as Omit<NonNullable<Estado["briefing"]>, "quando">), quando: Date.now() } });
      return;
    case "briefing_fechar":
      mudar({ briefing: null });
      return;
    case "sexta":
      document.documentElement.dataset.persona = m.persona === "sexta" ? "sexta" : "jarvis";
      mudar({
        persona: m.persona === "sexta" ? "sexta" : "jarvis",
        fila: (m.fila as Trabalho[]) || [],
        pastas: (m.pastas as string[]) || [],
        briefing: m.persona === "sexta" ? null : estado.briefing,
      });
      return;
    case "noticias":
      mudar({ noticias: m.dados as Noticias });
      return;
    case "noticias_fechar":
      mudar({ noticias: null });
      return;
    case "temporario":
      mudar({ temporario: (m.dados as Estado["temporario"]) || null });
      return;
    case "area_transferencia":
      mudar({ area: { texto: String(m.texto), quando: Date.now() } });
      return;
    case "camera":
      mudar((e) => ({ camera: { ativa: Boolean(m.ativa), url: m.ativa ? e.camera.url : "" } }));
      return;
    case "camera_quadro":
      mudar((e) => ({ camera: { ...e.camera, url: String(m.url) } }));
      return;
    case "camera_previa":
      mudar({ previa: { url: String(m.url), quando: Date.now() } });
      return;
    case "video":
      mudar({ video: (m.dados as Video) || { aberto: false } });
      return;
    case "janela":
      mudar({ janela: { maximizada: Boolean(m.maximizada), tela_cheia: Boolean(m.tela_cheia), ativa: Boolean(m.ativa) } });
      return;
    case "arrastando":
      mudar({ arrastando: Boolean(m.ativo) });
      return;
    case "arquivo":
      mudar({ arquivo: { nome: String(m.nome), tamanho: String(m.tamanho), extensao: String(m.extensao), quando: Date.now() } });
      return;
    case "remoto_conectado":
      mudar({ remotoConectado: true });
      return;
    case "forma":
      mudar({
        forma: {
          forma: m.forma === "humanoide" ? "humanoide" : "orbe",
          cenario: m.cenario === "limpo" ? "limpo" : "montanhas",
          camera: Boolean(m.camera),
          camera_nome: String(m.camera_nome || ""),
          camera_erro: String(m.camera_erro || ""),
        },
      });
      return;
    case "maos_pc":
      mudar({
        maosPc: {
          ligado: Boolean(m.ligado),
          camera_nome: String(m.camera_nome || ""),
          camera_erro: String(m.camera_erro || ""),
          modo_palma: String(m.modo_palma || ""),
          modo_origem: String(m.modo_origem || ""),
        },
      });
      return;
    case "reuniao":
      mudar({ reuniao: { ligado: Boolean(m.ligado), inicio: Number(m.inicio) || 0 } });
      return;
  }
}

export function ligarLoja() {
  ouvir(aplicar);
}

// Testes e prévias: injetar mensagens sem Python.
declare global {
  interface Window {
    __hud?: { aplicar: (m: Mensagem) => void; ler: () => Estado; nucleo?: () => { rotacao: number; cor: number[]; quadros: number }; humanoide?: () => unknown; somHumanoide?: () => Promise<unknown>; humanoMao?: (maos: { x: number; y: number; gesto: string }[], segundos?: number) => void };
  }
}
window.__hud = { ...(window.__hud || {}), aplicar, ler };
