// O que se encaixa na página do holograma: as cenas com mãos próprias (mapa mental, bancada, casa) e a gravação.
// A página cuida do que vale para qualquer objeto: câmera, mão, cores, girar, zoom, explodir. Uma cena com jeito
// próprio diz aqui o que faz de diferente, e a página pergunta a ela na hora certa. Quem traz as cenas são
// completa.ts e laboratorio.ts; os desta pasta são vazios, e os das pastas pago/ e laboratorio/ entram no lugar.
import type * as THREE from "three";
import type { Mensagem } from "../src/ponte";
import type { Mao } from "./maos";
import type { Modelo } from "./modelos";
import type { Foco, Pecas } from "./pecas";
import type { Comum } from "./visual";

/** Em px de CSS, dentro do palco. */
export type Ponto = { x: number; y: number };

export type Atual = {
  modelo: Modelo;
  grupo: THREE.Group;
  comum: Comum;
  chave: string;
  id: string;
  nascido: number;
  pecas: Pecas;
};

/** O que a página empresta às cenas. */
export type Palco = {
  readonly raiz: HTMLElement;
  readonly tela: HTMLElement;
  readonly mira: HTMLElement;
  readonly maos: HTMLCanvasElement;
  readonly imagem: HTMLCanvasElement;
  readonly camera: THREE.PerspectiveCamera;
  readonly raio: THREE.Raycaster;
  readonly W: number;
  readonly H: number;
  readonly atual: Atual | null;
  readonly foco: Foco | null;
  readonly pegada: string;
  readonly explodido: number;
  naTela(p: Ponto): Ponto;
  apontarRaio(p: Ponto): void;
  pecaEm(p: Ponto): Foco | null;
  trocarModelo(modelo: Modelo, chave: string, id: string, titulo: string): void;
  trocarFoco(foco: Foco | null): void;
  /** Diz à página que a mão está ocupada com algo da cena; "fora" espera ela abrir. */
  pegar(modo: "" | "fora" | "peca" | "puxar"): void;
  explodir(valor: number): void;
  pararGiro(): void;
  fecharGaleria(): void;
  aviso(texto: string, segundos?: number): void;
};

/** De onde o objeto é visto quando ele é centralizado. */
export type Pose = { inclina?: [x: number, y: number]; escala: number; y: number };

export type Cena = {
  montar(m: Mensagem, id: string, titulo: string): void | Promise<void>;
  minha(modelo: Modelo): boolean;
  entrar(modelo: Modelo): void;
  sair(): void;
  centralizar(): Pose;
  receber?(m: Mensagem): void;
  abrir?(): void;
  /** Objeto físico: fica no tamanho dele e aceita as aparências; os outros são desenho com cores próprias. */
  fisica?: boolean;
  /** Não gira sozinha depois de um tempo sem mão. */
  parada?: boolean;
  /** Roda só em volta do eixo de pé: devolve a inclinação nova. */
  girar?(dy: number): [x: number, y: number];
  /** Há algo aberto ao lado: a animação espera. */
  aberta?(): boolean;
  /** Esc. Verdadeiro quando fechou algo dela. */
  escapar?(): boolean;
  quadro?(dt: number): void;
  diagnostico?(): Record<string, unknown>;

  antesDaMao?(pincas: number): void;
  /** O texto do que a mão mira no painel da cena, ou vazio. */
  mirar?(maos: Mao[], agora: number): string;
  /** Uma pinça só. O texto do que ela fez, ou null para a página girar o objeto. */
  pinca?(p: Ponto): string | null;
  apontar?(p: Ponto, agora: number): string;
  semApontar?(): void;

  clicar?(p: Ponto): void;
  agarrar?(p: Ponto): boolean;
  arrastar?(p: Ponto): boolean;
  largar?(): void;
};

export type EncaixeDeCena = { nome: string; botao?: string; ajuda?: string; moldura?: string; criar(palco: Palco): Cena };

export type Gravacao = { gravando(): boolean; iniciar(): void; parar(): void; quadro(): void };
export type EncaixeDeGravacao = { botao: string; moldura: string; criar(palco: Palco): Gravacao };

export type Completa = {
  cenas: EncaixeDeCena[];
  gravacao?: EncaixeDeGravacao;
  /** A quem perguntar "o que é isso?" e de quem são os modelos que não vieram prontos. */
  pergunta: string;
  gerados: string;
};
