// O cérebro do Jarvis em holograma ("Jarvis, me mostra o seu cérebro").
//
// Os números vêm do Python (jarvis/cerebro.py): memória, ferramentas, código e o que a Sexta já
// construiu. A cena tem três camadas:
//   - o cérebro de partículas (giro → balanco → seis lobos), que a mão gira e a vista explodida
//     separa; cada lobo é uma capacidade, com neurônios, sinapses que pulsam e um ponto de foco;
//   - a camada de rótulos, que NÃO gira: os cartões ficam em duas colunas arrumadas e as linhas
//     acompanham o ponto de cada lobo enquanto o cérebro balança;
//   - os vizinhos fixos: o painel de código-fonte à esquerda e a Sexta à direita, ligados ao
//     cérebro por correntes de partículas.
// Ao abrir, o cérebro se monta saindo do núcleo, as sinapses acendem e os cartões contam os
// números subindo. Com o Jarvis falando, o cérebro pulsa com a voz.
//
// Tudo usa material próprio (userData.manter): o visual de holograma genérico não troca nada.
// Só os volumes invisíveis de cada lobo (e os da Sexta e do código) recebem o raio do dedo; os
// decorativos levam userData.aresta para a vista explodida separar só os lobos.
import * as THREE from "three";
import type { Modelo } from "./modelos";

export type Regiao = { id: string; titulo: string; lobo: string; numero: number; unidade: string; itens: string[]; descricao: string };
export type DadosCerebro = {
  titulo: string;
  regioes: Regiao[];
  memoria: { conversas: number; lembrancas: number; notas: number; vetores: number };
  ferramentas: string[];
  codigo: {
    linhas: number;
    arquivos: number;
    linguagens: { nome: string; linhas: number }[];
    modulos: { nome: string; linhas: number }[];
    trecho: string[];
    commits: string[];
  };
  /** Só na versão completa. */
  sexta?: { titulo: string; hologramas: number; mapas: number; projetos: number; escaneamentos: number; agente: string; descricao: string };
};
export type CenaCerebro = Modelo & {
  cerebro: DadosCerebro;
  /** O que a mão gira (só o cérebro; rótulos, código e Sexta ficam no lugar). */
  giro: THREE.Object3D;
  /** Meia largura e meia altura da composição, para o enquadramento inicial. */
  meiaLargura: number;
  meiaAltura: number;
  /** Raio que o normalizar() usa (a composição inteira cabe numa esfera de raio 1). */
  raio: number;
  voz: (estado: string, nivel: number) => void;
};

const FONTE_TITULO = '"Unbounded Variable", "Sora Variable", "Segoe UI", sans-serif';
const FONTE_TEXTO = '"Sora Variable", "Inter Variable", "Segoe UI", sans-serif';
const FONTE_MONO = '"Geist Mono Variable", "JetBrains Mono Variable", ui-monospace, Menlo, monospace';

const LOBOS = ["raciocinio", "ferramentas", "visao", "memoria", "corpo", "voz"] as const;
type Lobo = (typeof LOBOS)[number];
const COR_LOBO: Record<Lobo, string> = {
  raciocinio: "#5b8cff",
  ferramentas: "#4dffc3",
  visao: "#3fd8ff",
  memoria: "#b28cff",
  corpo: "#ffb454",
  voz: "#8ff3ff",
};
const ROSA = "#ff5c97";
const CIANO = "#3fd8ff";

// Rótulos: lado da coluna (1 = à direita do cérebro) e altura. A frente do cérebro é +x.
const LAYOUT: Record<Lobo, { lado: 1 | -1; y: number; pref: [number, number, number] }> = {
  raciocinio: { lado: 1, y: 0.74, pref: [0.5, 0.45, 0.6] },
  memoria: { lado: 1, y: -0.3, pref: [0.15, -0.55, 0.8] },
  voz: { lado: 1, y: -0.98, pref: [0.4, -0.2, 1] },
  ferramentas: { lado: -1, y: 0.8, pref: [-0.1, 0.9, 0.5] },
  visao: { lado: -1, y: 0.1, pref: [-0.9, 0.15, 0.5] },
  corpo: { lado: -1, y: -0.62, pref: [-0.5, -0.3, 0.8] },
};
const COLUNA = 1.24; // x da borda interna dos cartões
const PX = 1 / 330; // unidades do mundo por pixel de CSS numa tela de 1080 px
const CODIGO_X = -2.74, SEXTA_X = 2.64, SEXTA_Y = 0.36;

// ------------------------------------------------------------------ sorteio e ruído (sempre o mesmo cérebro)
function sorteio(semente: number) {
  let s = semente >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function criarRuido(semente: number) {
  const rnd = sorteio(semente);
  const base = Array.from({ length: 256 }, (_, i) => i);
  for (let i = 255; i > 0; i--) {
    const j = Math.floor(rnd() * (i + 1));
    [base[i], base[j]] = [base[j], base[i]];
  }
  const p = new Uint8Array(512);
  for (let i = 0; i < 512; i++) p[i] = base[i & 255];
  const G = [[1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0], [1, 0, 1], [-1, 0, 1], [1, 0, -1], [-1, 0, -1], [0, 1, 1], [0, -1, 1], [0, 1, -1], [0, -1, -1]];
  const suave = (t: number) => t * t * t * (t * (t * 6 - 15) + 10);
  const mix = (a: number, b: number, t: number) => a + (b - a) * t;
  const g = (h: number, x: number, y: number, z: number) => {
    const v = G[h % 12];
    return v[0] * x + v[1] * y + v[2] * z;
  };
  return (x: number, y: number, z: number) => {
    const X = Math.floor(x) & 255, Y = Math.floor(y) & 255, Z = Math.floor(z) & 255;
    x -= Math.floor(x);
    y -= Math.floor(y);
    z -= Math.floor(z);
    const u = suave(x), v = suave(y), w = suave(z);
    const A = p[X] + Y, AA = p[A] + Z, AB = p[A + 1] + Z, B = p[X + 1] + Y, BA = p[B] + Z, BB = p[B + 1] + Z;
    return mix(
      mix(mix(g(p[AA], x, y, z), g(p[BA], x - 1, y, z), u), mix(g(p[AB], x, y - 1, z), g(p[BB], x - 1, y - 1, z), u), v),
      mix(mix(g(p[AA + 1], x, y, z - 1), g(p[BA + 1], x - 1, y, z - 1), u), mix(g(p[AB + 1], x, y - 1, z - 1), g(p[BB + 1], x - 1, y - 1, z - 1), u), v),
      w,
    );
  };
}

const passo = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
const sino = (x: number) => Math.exp(-x * x);
const saida = (t: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, t)), 3);

// ------------------------------------------------------------------ anatomia
// Linha da fissura de Sílvio (separa o temporal) e do sulco central (frontal × parietal), vistas de lado.
const silvio = (x: number) => -0.1 + (0.5 - x) * 0.2;
const central = (y: number) => 0.02 + (0.62 - y) * 0.34;

function loboDe(x: number, y: number): Lobo {
  if (x < -0.66 + 0.12 * y) return "visao";
  if (y < silvio(x) && x > -0.62 && x < 0.8) return "memoria";
  if (x > central(y)) return "raciocinio";
  return "ferramentas";
}

const HEMI_Z = 0.38, HEMI_Y = 0.06;

type Ponto = { x: number; y: number; z: number; dobra: number; lobo: Lobo; h: number };

/** Um ponto da casca de um hemisfério (ou null, se caiu num sulco e foi descartado). */
function pontoHemisferio(h: 1 | -1, rnd: () => number, ruido: (x: number, y: number, z: number) => number, interno = false): Ponto | null {
  const u = rnd() * 2 - 1, th = rnd() * Math.PI * 2, r = Math.sqrt(1 - u * u);
  const dx = r * Math.cos(th), dy = u, dz = r * Math.sin(th);
  const lateral = dz * h > 0;
  const a = dx > 0 ? 0.98 : 1.02, b = dy > 0 ? 0.66 : 0.5, c = lateral ? 0.44 : 0.34;
  const k = 1 / Math.sqrt((dx / a) ** 2 + (dy / b) ** 2 + (dz / c) ** 2);
  let x = dx * k, y = dy * k, z = dz * k;
  // Polos mais estreitos, base achatada e o lobo temporal saltando para baixo e para fora.
  z *= 1 - 0.2 * passo(0.35, 1.0, x) - 0.12 * passo(-0.45, -1.0, x);
  if (y < -0.24) y = -0.24 + (y + 0.24) * 0.55;
  const bojo = sino((x - 0.12) / 0.4) * sino((y + 0.26) / 0.17);
  if (lateral) z += 0.07 * bojo * Math.sign(z || 1);
  y -= 0.04 * bojo;
  y -= 0.07 * passo(0.55, 1.0, x) * (y > 0 ? 0.4 : 1);
  const wx = x, wy = y + HEMI_Y, wz = z + h * HEMI_Z;
  // Giros e sulcos: o zero do ruído vira um sulco fino e sinuoso, como as dobras de um cérebro.
  const n = ruido(wx * 4.3, wy * 4.3, wz * 4.3 + h * 11) + 0.45 * ruido(wx * 9, wy * 9, wz * 9 - h * 5);
  const sulco = 1 - passo(0, 0.075, Math.abs(n));
  const fissS = lateral && x > -0.6 && x < 0.62 ? 1 - passo(0, 0.04, Math.abs(wy - HEMI_Y - silvio(x) + 0.02)) : 0;
  const fissC = y > silvio(x) + 0.05 ? 1 - passo(0, 0.035, Math.abs(x - central(y))) : 0;
  const fundo = Math.max(sulco * 0.85, fissS, fissC * 0.9);
  if (!interno && rnd() < fundo * 0.78) return null;
  // Afunda no sulco: empurra para o centro do hemisfério.
  const afunda = interno ? 0.25 + 0.65 * Math.pow(rnd(), 0.6) : 1 - 0.05 * fundo;
  const px = x * afunda, py = (y) * afunda + HEMI_Y, pz = z * afunda + h * HEMI_Z;
  return { x: px, y: py, z: pz, dobra: 1 - fundo * 0.75, lobo: loboDe(x, y), h };
}

function pontoCerebelo(rnd: () => number): Ponto | null {
  const u = rnd() * 2 - 1, th = rnd() * Math.PI * 2, r = Math.sqrt(1 - u * u);
  const dx = r * Math.cos(th), dy = u, dz = r * Math.sin(th);
  const k = 1 / Math.sqrt((dx / 0.34) ** 2 + (dy / (dy > 0 ? 0.2 : 0.25)) ** 2 + (dz / 0.6) ** 2);
  let x = dx * k, y = dy * k;
  const z = dz * k;
  y -= 0.05 * sino(z / 0.09) * (x < 0 ? 1 : 0.4); // o vérmis, no meio
  x *= 1 - 0.1 * sino(z / 0.12);
  // Folhas: arcos finos e paralelos em volta do centro do cerebelo.
  const ang = Math.atan2(y, x * 0.7);
  const folha = Math.abs(Math.sin(ang * 13 + Math.abs(z) * 3));
  const fundo = 1 - passo(0, 0.3, folha);
  if (rnd() < fundo * 0.7) return null;
  return { x: x - 0.68, y: y - 0.4, z, dobra: 1 - fundo * 0.7, lobo: "corpo", h: Math.sign(z) || 1 };
}

function pontoTronco(rnd: () => number): Ponto {
  const u = rnd(), a = rnd() * Math.PI * 2;
  const ax = -0.24 - 0.14 * u, ay = -0.16 - 0.86 * u;
  let raio = 0.125 - 0.045 * u;
  raio *= 1 + 0.5 * sino((u - 0.3) / 0.12) * Math.max(0, Math.cos(a)); // a ponte, na frente
  const px = 0.985, py = -0.17; // perpendicular ao eixo, no plano de lado
  const estria = 0.75 + 0.25 * Math.abs(Math.sin(a * 9));
  return { x: ax + px * Math.cos(a) * raio, y: ay + py * Math.cos(a) * raio, z: Math.sin(a) * raio, dobra: estria * (1 - 0.4 * u), lobo: "voz", h: Math.sign(Math.sin(a)) || 1 };
}

// ------------------------------------------------------------------ materiais
const VERT_PONTOS = /* glsl */ `
  uniform float uTempo, uOnda, uFoco, uApagar, uVoz, uPx;
  attribute vec3 aInicio;
  attribute vec3 aCor;
  attribute float aTam, aAtraso, aFase, aBrilho;
  varying vec3 vCor;
  varying float vA;
  void main() {
    float e = clamp((uTempo - aAtraso) / 1.35, 0., 1.);
    float k = 1. - pow(1. - e, 3.);
    vec3 p = mix(aInicio, position, k);
    float ang = (1. - k) * (2.4 + aFase * 1.6);
    float c = cos(ang), s = sin(ang);
    p.xz = mat2(c, s, -s, c) * p.xz;
    vec4 mv = modelViewMatrix * vec4(p, 1.);
    gl_Position = projectionMatrix * mv;
    float escala = length(modelMatrix[0].xyz);
    float pisca = 0.78 + 0.22 * sin(uTempo * (1.2 + aFase * 2.3) + aFase * 41.);
    float banda = fract(uOnda * 0.17 + 0.3) * 3.8 - 1.9;
    float onda = exp(-pow((dot(position, normalize(vec3(-1., 0.3, 0.12))) - banda) * 4.2, 2.));
    float voz = uVoz * (0.55 + 0.45 * sin(length(position) * 15. - uTempo * 9.));
    float chegou = (uTempo - aAtraso) / 1.35;
    float lampejo = smoothstep(0.75, 1., chegou) * (1. - smoothstep(1., 1.5, chegou));
    float brilho = aBrilho * pisca * (1. + onda * 0.85 + voz * 0.9 + uFoco * 1.1 + lampejo * 1.6) * (1. - uApagar);
    gl_PointSize = max(1.2, aTam * escala * uPx / -mv.z * (0.85 + 0.15 * pisca + uFoco * 0.35 + voz * 0.25));
    vCor = mix(aCor, vec3(1.), clamp(onda * 0.22 + uFoco * 0.28 + lampejo * 0.5, 0., 1.));
    vA = brilho * smoothstep(0., 0.12, e);
  }
`;
const FRAG_PONTOS = /* glsl */ `
  varying vec3 vCor;
  varying float vA;
  void main() {
    vec2 q = gl_PointCoord - 0.5;
    float d = length(q);
    if (d > 0.5) discard;
    float a = smoothstep(0.5, 0.0, d);
    gl_FragColor = vec4(vCor, a * a * vA);
  }
`;
const VERT_LINHAS = /* glsl */ `
  attribute float aLado, aFase, aVel;
  attribute vec3 aCor;
  varying float vLado, vFase, vVel;
  varying vec3 vCor;
  void main() {
    vLado = aLado; vFase = aFase; vVel = aVel; vCor = aCor;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
  }
`;
const FRAG_LINHAS = /* glsl */ `
  uniform float uTempo, uAparecer, uFoco, uApagar, uVoz, uLargura, uBase;
  varying float vLado, vFase, vVel;
  varying vec3 vCor;
  void main() {
    float x = fract(uTempo * vVel + vFase) * 1.4 - 0.2;
    float pulso = exp(-pow((vLado - x) * uLargura, 2.));
    float a = (uBase + pulso * 0.85 + uFoco * 0.16 + uVoz * 0.18) * uAparecer * (1. - uApagar);
    gl_FragColor = vec4(mix(vCor, vec3(1.), pulso * 0.45), a);
  }
`;

type Uniformes = Record<string, THREE.IUniform<number>>;

function materialPontos(u: Uniformes): THREE.ShaderMaterial {
  const m = new THREE.ShaderMaterial({
    uniforms: u,
    vertexShader: VERT_PONTOS,
    fragmentShader: FRAG_PONTOS,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  return m;
}

function materialLinhas(u: Uniformes): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: u,
    vertexShader: VERT_LINHAS,
    fragmentShader: FRAG_LINHAS,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
}

/** Tamanho do ponto em pixels por unidade, lido do quadro que vai ser desenhado. */
const tamanhoTela = new THREE.Vector2();
function ajustarPx(u: Uniformes) {
  return (r: THREE.WebGLRenderer, _c: THREE.Scene, cam: THREE.Camera) => {
    r.getDrawingBufferSize(tamanhoTela);
    const fov = (cam as THREE.PerspectiveCamera).fov ?? 42;
    u.uPx.value = tamanhoTela.y / (2 * Math.tan(THREE.MathUtils.degToRad(fov / 2)));
  };
}

// ------------------------------------------------------------------ nuvens de pontos
type Nuvem = { pos: number[]; ini: number[]; cor: number[]; tam: number[]; atraso: number[]; fase: number[]; brilho: number[] };
const novaNuvem = (): Nuvem => ({ pos: [], ini: [], cor: [], tam: [], atraso: [], fase: [], brilho: [] });

function por(n: Nuvem, x: number, y: number, z: number, cor: THREE.Color, tam: number, brilho: number, atraso: number, rnd: () => number, origem = new THREE.Vector3()) {
  n.pos.push(x, y, z);
  // Começa num redemoinho apertado em volta da origem (o núcleo) e voa para o lugar.
  const a = rnd() * Math.PI * 2, rr = 0.03 + rnd() * 0.12, yy = (rnd() - 0.5) * 0.2;
  n.ini.push(origem.x + Math.cos(a) * rr, origem.y + yy, origem.z + Math.sin(a) * rr);
  n.cor.push(cor.r, cor.g, cor.b);
  n.tam.push(tam);
  n.atraso.push(atraso);
  n.fase.push(rnd());
  n.brilho.push(brilho);
}

function geometriaNuvem(n: Nuvem): THREE.BufferGeometry {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(n.pos, 3));
  g.setAttribute("aInicio", new THREE.Float32BufferAttribute(n.ini, 3));
  g.setAttribute("aCor", new THREE.Float32BufferAttribute(n.cor, 3));
  g.setAttribute("aTam", new THREE.Float32BufferAttribute(n.tam, 1));
  g.setAttribute("aAtraso", new THREE.Float32BufferAttribute(n.atraso, 1));
  g.setAttribute("aFase", new THREE.Float32BufferAttribute(n.fase, 1));
  g.setAttribute("aBrilho", new THREE.Float32BufferAttribute(n.brilho, 1));
  g.computeBoundingSphere();
  g.computeBoundingBox();
  return g;
}

/** Segmentos com pulso: pares de pontos e, para cada vértice, onde ele fica no caminho (0 a 1). */
type Fios = { pos: number[]; lado: number[]; fase: number[]; vel: number[]; cor: number[] };
const novosFios = (): Fios => ({ pos: [], lado: [], fase: [], vel: [], cor: [] });

function fio(f: Fios, a: THREE.Vector3, b: THREE.Vector3, la: number, lb: number, fase: number, vel: number, ca: THREE.Color, cb = ca) {
  f.pos.push(a.x, a.y, a.z, b.x, b.y, b.z);
  f.lado.push(la, lb);
  f.fase.push(fase, fase);
  f.vel.push(vel, vel);
  f.cor.push(ca.r, ca.g, ca.b, cb.r, cb.g, cb.b);
}

function geometriaFios(f: Fios): THREE.BufferGeometry {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(f.pos, 3));
  g.setAttribute("aLado", new THREE.Float32BufferAttribute(f.lado, 1));
  g.setAttribute("aFase", new THREE.Float32BufferAttribute(f.fase, 1));
  g.setAttribute("aVel", new THREE.Float32BufferAttribute(f.vel, 1));
  g.setAttribute("aCor", new THREE.Float32BufferAttribute(f.cor, 3));
  return g;
}

// ------------------------------------------------------------------ texturas desenhadas
function texturaBrilho(): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d")!;
  const r = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  r.addColorStop(0, "rgba(255,255,255,1)");
  r.addColorStop(0.18, "rgba(255,255,255,0.55)");
  r.addColorStop(0.5, "rgba(255,255,255,0.12)");
  r.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = r;
  g.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

function texturaAnel(): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d")!;
  g.strokeStyle = "rgba(255,255,255,0.95)";
  g.lineWidth = 3;
  g.beginPath();
  g.arc(64, 64, 52, 0, Math.PI * 2);
  g.stroke();
  g.lineWidth = 2;
  for (let i = 0; i < 4; i++) {
    const a = (i * Math.PI) / 2 + Math.PI / 4;
    g.beginPath();
    g.arc(64, 64, 60, a - 0.22, a + 0.22);
    g.stroke();
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

function spriteDe(textura: THREE.Texture, cor: string, tamanho: number, opacidade = 1): THREE.Sprite {
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: textura, color: new THREE.Color(cor), transparent: true, opacity: opacidade, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending }));
  s.scale.setScalar(tamanho);
  s.renderOrder = 6;
  return s;
}

type Placa = { sprite: THREE.Sprite; tela: HTMLCanvasElement; textura: THREE.CanvasTexture; densidade: number };

function novaPlaca(densidade = 3): Placa {
  const tela = document.createElement("canvas");
  const textura = new THREE.CanvasTexture(tela);
  textura.colorSpace = THREE.SRGBColorSpace;
  textura.anisotropy = 4;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: textura, transparent: true, depthWrite: false, depthTest: false }));
  sprite.renderOrder = 14;
  return { sprite, tela, textura, densidade };
}

/** Prepara a placa num tamanho em px de CSS e devolve o contexto já na escala certa. */
function abrirPlaca(p: Placa, w: number, h: number): CanvasRenderingContext2D {
  const W = Math.ceil(w * p.densidade), H = Math.ceil(h * p.densidade);
  if (p.tela.width !== W || p.tela.height !== H) {
    if (p.tela.width > 0) p.textura.dispose();
    p.tela.width = W;
    p.tela.height = H;
  }
  const g = p.tela.getContext("2d")!;
  g.setTransform(p.densidade, 0, 0, p.densidade, 0, 0);
  g.clearRect(0, 0, w, h);
  p.sprite.scale.set(w * PX, h * PX, 1);
  return g;
}

function rgba(hex: string, a: number) {
  const c = new THREE.Color(hex);
  return `rgba(${Math.round(c.r * 255)},${Math.round(c.g * 255)},${Math.round(c.b * 255)},${a})`;
}

/** Vidro de painel: fundo escuro translúcido, borda fina na cor e cantos de mira. */
function vidro(g: CanvasRenderingContext2D, w: number, h: number, cor: string, aceso: number, raio = 12) {
  g.beginPath();
  g.roundRect(1, 1, w - 2, h - 2, raio);
  g.fillStyle = `rgba(3,8,16,${0.58 + 0.2 * aceso})`;
  g.fill();
  g.lineWidth = 1;
  g.strokeStyle = rgba(cor, 0.28 + 0.5 * aceso);
  g.stroke();
  g.strokeStyle = rgba(cor, 0.85);
  g.lineWidth = 1.6;
  const c = 9;
  for (const [x, y, sx, sy] of [[3, 3, 1, 1], [w - 3, 3, -1, 1], [3, h - 3, 1, -1], [w - 3, h - 3, -1, -1]]) {
    g.beginPath();
    g.moveTo(x, y + c * sy);
    g.lineTo(x, y);
    g.lineTo(x + c * sx, y);
    g.stroke();
  }
}

function texto(g: CanvasRenderingContext2D, t: string, x: number, y: number, fonte: string, cor: string, alinhar: CanvasTextAlign = "left", espaco = 0) {
  g.font = fonte;
  g.fillStyle = cor;
  g.textAlign = alinhar;
  g.textBaseline = "alphabetic";
  (g as CanvasRenderingContext2D & { letterSpacing: string }).letterSpacing = `${espaco}px`;
  g.fillText(t, x, y);
  (g as CanvasRenderingContext2D & { letterSpacing: string }).letterSpacing = "0px";
}

function caber(g: CanvasRenderingContext2D, t: string, fonte: string, largura: number) {
  g.font = fonte;
  if (g.measureText(t).width <= largura) return t;
  let s = t;
  while (s.length > 1 && g.measureText(`${s}…`).width > largura) s = s.slice(0, -1);
  return `${s.trimEnd()}…`;
}

const numero = (n: number) => Math.round(n).toLocaleString("pt-BR");
const mil = (n: number) => (n >= 1000 ? `${(n / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mil` : String(n));
const plural = (n: number, um: string, varios: string) => `${numero(n)} ${n === 1 ? um : varios}`;

export async function prepararFontesCerebro(): Promise<void> {
  try {
    await Promise.all([
      document.fonts.load(`600 30px ${FONTE_TITULO}`),
      document.fonts.load(`500 14px ${FONTE_TEXTO}`),
      document.fonts.load(`500 12px ${FONTE_MONO}`),
    ]);
  } catch {
    /* sem a fonte, vale a do sistema */
  }
}

// ------------------------------------------------------------------ cartões dos lobos
function pintarCartao(p: Placa, r: Regiao, cor: string, contagem: number, aceso: number, lado: 1 | -1) {
  const w = 262;
  const aberto = aceso > 0.35;
  const h = aberto ? 76 + r.itens.length * 21 + 12 : 76;
  const g = abrirPlaca(p, w, h);
  vidro(g, w, h, cor, aceso);
  // Barra de cor do lado em que a linha chega.
  g.fillStyle = cor;
  g.fillRect(lado === 1 ? 1 : w - 4, 14, 3, h - 28);
  texto(g, r.titulo.toUpperCase(), 18, 30, `600 14px ${FONTE_TITULO}`, cor, "left", 1.6);
  texto(g, numero(contagem), w - 16, 40, `600 30px ${FONTE_TITULO}`, "#f4f6fb", "right");
  texto(g, r.lobo.toLowerCase(), 18, 56, `500 12px ${FONTE_TEXTO}`, "rgba(170,182,204,0.85)");
  texto(g, caber(g, r.unidade, `500 12px ${FONTE_TEXTO}`, 130), w - 16, 62, `500 12px ${FONTE_TEXTO}`, "rgba(170,182,204,0.85)", "right");
  if (aberto) {
    g.globalAlpha = Math.min(1, (aceso - 0.35) / 0.4);
    g.fillStyle = rgba(cor, 0.35);
    g.fillRect(18, 76, w - 36, 1);
    r.itens.forEach((item, i) => {
      g.fillStyle = cor;
      g.beginPath();
      g.arc(23, 96 + i * 21 - 4, 2.4, 0, Math.PI * 2);
      g.fill();
      texto(g, caber(g, item, `500 13px ${FONTE_TEXTO}`, w - 50), 34, 96 + i * 21, `500 13px ${FONTE_TEXTO}`, "#e8ecf5");
    });
    g.globalAlpha = 1;
  }
  p.textura.needsUpdate = true;
  // O ponto de encaixe é a borda do lado do cérebro, no meio da altura do cartão compacto.
  p.sprite.center.set(lado === 1 ? 0 : 1, 1 - 38 / h);
}

// ------------------------------------------------------------------ painel do código
const PALAVRAS = new Set(["def", "return", "import", "from", "for", "if", "elif", "else", "in", "with", "try", "except", "as", "not", "and", "or", "None", "True", "False", "lambda", "class", "while", "finally", "global", "yield", "async", "await"]);

function linhaColorida(g: CanvasRenderingContext2D, linha: string, x: number, y: number) {
  const partes = linha.match(/("[^"]*"?|'[^']*'?|#.*$|\b\d+(?:\.\d+)?\b|[A-Za-z_]\w*|\s+|.)/g) || [];
  g.font = `500 10.5px ${FONTE_MONO}`;
  g.textAlign = "left";
  let cx = x;
  for (const parte of partes) {
    let cor = "rgba(214,226,245,0.88)";
    if (PALAVRAS.has(parte)) cor = "#b28cff";
    else if (/^["']/.test(parte)) cor = "#4dffc3";
    else if (/^#/.test(parte)) cor = "rgba(140,150,170,0.7)";
    else if (/^\d/.test(parte)) cor = "#ffb454";
    else if (/^[A-Za-z_]\w*$/.test(parte) && /\(/.test(linha.slice(linha.indexOf(parte) + parte.length, linha.indexOf(parte) + parte.length + 1))) cor = "#8ff3ff";
    g.fillStyle = cor;
    g.fillText(parte, cx, y);
    cx += g.measureText(parte).width;
    if (cx > x + 250) break;
  }
}

type PainelCodigo = { placa: Placa; fundo: HTMLCanvasElement; pintar: (t: number, contagem: number, aceso: number) => void };

function criarPainelCodigo(d: DadosCerebro["codigo"]): PainelCodigo {
  const placa = novaPlaca(2);
  const W = 300, H = 548;
  const fundo = document.createElement("canvas");
  const CODIGO_Y = 300, CODIGO_H = 148;
  const coresLing: Record<string, string> = { Python: CIANO, TypeScript: "#5b8cff", CSS: "#b28cff" };
  const total = Math.max(1, d.linguagens.reduce((s, l) => s + l.linhas, 0));
  const maiorModulo = Math.max(1, ...d.modulos.map((m) => m.linhas));
  let ultimaContagem = -1, ultimoAceso = -1;

  function pintarFundo(contagem: number, aceso: number) {
    fundo.width = W * 2;
    fundo.height = H * 2;
    const g = fundo.getContext("2d")!;
    g.setTransform(2, 0, 0, 2, 0, 0);
    vidro(g, W, H, CIANO, 0.35 + aceso * 0.65, 14);
    texto(g, "CÓDIGO-FONTE", 18, 30, `600 13px ${FONTE_TITULO}`, CIANO, "left", 1.8);
    texto(g, numero(contagem), 18, 72, `600 34px ${FONTE_TITULO}`, "#f4f6fb");
    texto(g, "linhas de código", 18, 92, `500 12px ${FONTE_TEXTO}`, "rgba(170,182,204,0.9)");
    texto(g, `${numero(d.arquivos)} arquivos`, W - 18, 92, `500 12px ${FONTE_TEXTO}`, "rgba(170,182,204,0.9)", "right");
    // Linguagens: uma barra só, dividida.
    let x = 18;
    const larg = W - 36;
    for (const l of d.linguagens) {
      const w = (l.linhas / total) * larg;
      g.fillStyle = coresLing[l.nome] || "#ffe27a";
      g.fillRect(x, 106, Math.max(1, w - 2), 5);
      x += w;
    }
    x = 18;
    for (const l of d.linguagens) {
      const rot = `${l.nome} ${Math.round((l.linhas / total) * 100)}%`;
      g.fillStyle = coresLing[l.nome] || "#ffe27a";
      g.fillRect(x, 121, 6, 6);
      texto(g, rot, x + 10, 128, `500 11px ${FONTE_TEXTO}`, "rgba(220,228,242,0.9)");
      g.font = `500 11px ${FONTE_TEXTO}`;
      x += g.measureText(rot).width + 22;
    }
    texto(g, "MÓDULOS", 18, 156, `600 10px ${FONTE_TITULO}`, "rgba(170,182,204,0.8)", "left", 1.6);
    d.modulos.slice(0, 6).forEach((m, i) => {
      const y = 176 + i * 19;
      texto(g, caber(g, m.nome, `500 12px ${FONTE_TEXTO}`, 84), 18, y, `500 12px ${FONTE_TEXTO}`, "#e8ecf5");
      g.fillStyle = "rgba(63,216,255,0.12)";
      g.fillRect(106, y - 8, 128, 5);
      g.fillStyle = rgba(CIANO, 0.85);
      g.fillRect(106, y - 8, 128 * (m.linhas / maiorModulo), 5);
      texto(g, mil(m.linhas), W - 18, y, `500 11px ${FONTE_MONO}`, "rgba(170,182,204,0.9)", "right");
    });
    // Janela onde o código rola.
    g.fillStyle = "rgba(0,0,0,0.38)";
    g.beginPath();
    g.roundRect(12, CODIGO_Y - 16, W - 24, CODIGO_H + 10, 8);
    g.fill();
    texto(g, "jarvis/cerebro.py", 20, CODIGO_Y - 2, `500 10px ${FONTE_MONO}`, "rgba(143,243,255,0.75)");
    texto(g, "ÚLTIMAS MUDANÇAS", 18, CODIGO_Y + CODIGO_H + 26, `600 10px ${FONTE_TITULO}`, "rgba(170,182,204,0.8)", "left", 1.6);
    d.commits.slice(0, 3).forEach((c, i) => {
      const y = CODIGO_Y + CODIGO_H + 46 + i * 19;
      g.strokeStyle = rgba(CIANO, 0.8);
      g.lineWidth = 1.4;
      g.beginPath();
      g.arc(22, y - 4, 3.2, 0, Math.PI * 2);
      g.stroke();
      if (i < 2) {
        g.beginPath();
        g.moveTo(22, y);
        g.lineTo(22, y + 12);
        g.stroke();
      }
      texto(g, caber(g, c, `500 11.5px ${FONTE_TEXTO}`, W - 52), 34, y, `500 11.5px ${FONTE_TEXTO}`, "rgba(232,236,245,0.9)");
    });
  }

  const linhas = d.trecho.length ? d.trecho : ["# sem código para mostrar"];
  function pintar(t: number, contagem: number, aceso: number) {
    if (contagem !== ultimaContagem || Math.abs(aceso - ultimoAceso) > 0.02) {
      pintarFundo(contagem, aceso);
      ultimaContagem = contagem;
      ultimoAceso = aceso;
    }
    const g = abrirPlaca(placa, W, H);
    g.drawImage(fundo, 0, 0, W, H);
    // Código rolando: linhas de 15 px, com o cursor piscando na última.
    const alturaLinha = 15, rolagem = t * 11;
    const primeira = Math.floor(rolagem / alturaLinha);
    const desloca = rolagem % alturaLinha;
    g.save();
    g.beginPath();
    g.rect(14, CODIGO_Y + 4, W - 28, CODIGO_H - 8);
    g.clip();
    for (let i = 0; i < 10; i++) {
      const n = primeira + i;
      const y = CODIGO_Y + 18 + i * alturaLinha - desloca;
      texto(g, String((n % 999) + 1).padStart(3, " "), 20, y, `500 10px ${FONTE_MONO}`, "rgba(120,130,150,0.6)");
      linhaColorida(g, linhas[n % linhas.length], 48, y);
    }
    g.restore();
    // Fade nas bordas da janela de código.
    const topo = g.createLinearGradient(0, CODIGO_Y + 2, 0, CODIGO_Y + 22);
    topo.addColorStop(0, "rgba(2,6,12,0.95)");
    topo.addColorStop(1, "rgba(2,6,12,0)");
    g.fillStyle = topo;
    g.fillRect(14, CODIGO_Y + 2, W - 28, 20);
    const pe = g.createLinearGradient(0, CODIGO_Y + CODIGO_H - 26, 0, CODIGO_Y + CODIGO_H - 4);
    pe.addColorStop(0, "rgba(2,6,12,0)");
    pe.addColorStop(1, "rgba(2,6,12,0.95)");
    g.fillStyle = pe;
    g.fillRect(14, CODIGO_Y + CODIGO_H - 26, W - 28, 22);
    // "ao vivo" piscando no canto.
    const pisca = 0.45 + 0.55 * (0.5 + 0.5 * Math.sin(t * 4));
    g.fillStyle = `rgba(77,255,195,${pisca})`;
    g.beginPath();
    g.arc(W - 64, 25, 3.2, 0, Math.PI * 2);
    g.fill();
    texto(g, "AO VIVO", W - 18, 29, `600 9.5px ${FONTE_TITULO}`, "rgba(77,255,195,0.9)", "right", 1.2);
    placa.textura.needsUpdate = true;
  }
  return { placa, fundo, pintar };
}

// ------------------------------------------------------------------ cartão da Sexta
function pintarCartaoSexta(p: Placa, s: NonNullable<DadosCerebro["sexta"]>, k: number, aceso: number) {
  const w = 270, h = 118;
  const g = abrirPlaca(p, w, h);
  vidro(g, w, h, ROSA, 0.3 + aceso * 0.7);
  texto(g, "SEXTA-FEIRA", 18, 30, `600 14px ${FONTE_TITULO}`, ROSA, "left", 1.6);
  texto(g, caber(g, `parceira de código · ${s.agente}`, `500 12px ${FONTE_TEXTO}`, w - 36), 18, 50, `500 12px ${FONTE_TEXTO}`, "rgba(214,196,214,0.9)");
  const itens: [number, string, string][] = [
    [s.hologramas, "holograma", "hologramas"],
    [s.projetos, "projeto", "projetos"],
    [s.mapas, "mapa mental", "mapas mentais"],
  ];
  itens.forEach(([n, um, varios], i) => {
    const x = 18 + i * 84;
    texto(g, numero(n * k), x, 86, `600 22px ${FONTE_TITULO}`, "#f8f2f6");
    texto(g, n === 1 ? um : varios, x, 104, `500 11px ${FONTE_TEXTO}`, "rgba(214,196,214,0.85)");
  });
  p.textura.needsUpdate = true;
  p.sprite.center.set(0.5, 1);
}

/** Anel fino (ou elipse rx × rz) no plano XZ... de pé no plano XY quando rz não é dado. */
function circulo(r: number, cor: string, rx = 0, rz = 0): THREE.Line {
  const pts: THREE.Vector3[] = [];
  for (let i = 0; i <= 160; i++) {
    const a = (i / 160) * Math.PI * 2;
    pts.push(rx ? new THREE.Vector3(Math.cos(a) * rx, 0, Math.sin(a) * rz) : new THREE.Vector3(Math.cos(a) * r, Math.sin(a) * r, 0));
  }
  const linha = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),
    new THREE.LineBasicMaterial({ color: cor, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending }));
  linha.raycast = () => {};
  linha.frustumCulled = false;
  return linha;
}

// ------------------------------------------------------------------ a cena
function marcarDecorativo(o: THREE.Object3D) {
  o.userData.aresta = true;
}
const semRaio = () => {};

export function criarCerebro(dados: DadosCerebro): CenaCerebro {
  const rnd = sorteio(24);
  const ruido = criarRuido(2412);
  const raiz = new THREE.Group();
  raiz.name = dados.titulo || "Cérebro do Jarvis";
  const giro = new THREE.Group(); // a mão gira este
  const balanco = new THREE.Group(); // o balanço lento, sozinho
  giro.add(balanco);
  raiz.add(giro);

  const regioes = new Map<string, Regiao>(dados.regioes.map((r) => [r.id, r]));
  const uComum = { uTempo: { value: 0 }, uOnda: { value: 0 }, uVoz: { value: 0 } };

  // --- amostragem: casca, interior, cerebelo, tronco e hipocampo
  const nuvens = Object.fromEntries(LOBOS.map((l) => [l, novaNuvem()])) as Record<Lobo, Nuvem>;
  const casca = Object.fromEntries(LOBOS.map((l) => [l, [] as Ponto[]])) as Record<Lobo, Ponto[]>;
  const cores = Object.fromEntries(LOBOS.map((l) => [l, new THREE.Color(COR_LOBO[l])])) as Record<Lobo, THREE.Color>;
  const branco = new THREE.Color("#ffffff");
  const tmpCor = new THREE.Color();
  const atrasoDe = (x: number, y: number, z: number) => 0.25 + 0.95 * Math.min(1, Math.hypot(x, y, z) / 1.15) + rnd() * 0.45;

  const colocar = (pt: Ponto, tam: number, brilho: number) => {
    tmpCor.copy(cores[pt.lobo]).lerp(branco, 0.08 + 0.12 * pt.dobra * rnd());
    por(nuvens[pt.lobo], pt.x, pt.y, pt.z, tmpCor, tam, brilho, atrasoDe(pt.x, pt.y, pt.z), rnd);
  };

  // Casca fina: só o contorno do cérebro, discreto. O que chama a atenção é a rede por cima.
  for (const h of [1, -1] as const) {
    let feitos = 0;
    while (feitos < 4200) {
      const pt = pontoHemisferio(h, rnd, ruido);
      if (!pt) continue;
      feitos++;
      colocar(pt, 0.008 + 0.004 * pt.dobra, 0.12 + 0.2 * pt.dobra);
      casca[pt.lobo].push(pt);
    }
  }
  for (let feitos = 0; feitos < 1800; ) {
    const pt = pontoCerebelo(rnd);
    if (!pt) continue;
    feitos++;
    colocar(pt, 0.008, 0.14 + 0.2 * pt.dobra);
    casca.corpo.push(pt);
  }
  for (let i = 0; i < 800; i++) {
    const pt = pontoTronco(rnd);
    colocar(pt, 0.009, 0.14 + 0.2 * pt.dobra);
    casca.voz.push(pt);
  }

  // --- a rede: nós espalhados pela superfície (sem dois colados), ligados aos vizinhos, e um orbe
  // dentro de cada lobo, ligado aos nós por raios. Os nós de todos os lobos ficam guardados para a
  // costura entre lobos vizinhos.
  const hubs = {} as Record<Lobo, THREE.Vector3>;
  const fiosLobo = Object.fromEntries(LOBOS.map((l) => [l, novosFios()])) as Record<Lobo, Fios>;
  const todosNos: { v: THREE.Vector3; lobo: Lobo }[] = [];
  for (const lobo of LOBOS) {
    const pts = casca[lobo];
    const frente = pts.filter((p) => p.z > 0.02);
    const base = frente.length ? frente : pts;
    const centro = base.reduce((s, p) => s.add(new THREE.Vector3(p.x, p.y, p.z)), new THREE.Vector3()).multiplyScalar(1 / Math.max(1, base.length));
    // O orbe fica dentro do lobo, puxado um pouco para a frente (lado da câmera) para aparecer.
    hubs[lobo] = centro.clone().add(new THREE.Vector3(0, 0, lobo === "voz" ? 0.06 : 0.04));
    const orbe = hubs[lobo];
    const cor = cores[lobo];
    // Orbe: casca de Fibonacci e miolo denso.
    const raioOrbe = lobo === "voz" ? 0.042 : 0.058;
    for (let i = 0; i < 260; i++) {
      const casca2 = i < 190;
      const k = casca2 ? i + 0.5 : rnd() * 190;
      const phi = Math.acos(1 - (2 * k) / 190), th = Math.PI * (1 + Math.sqrt(5)) * k;
      const r = casca2 ? raioOrbe : raioOrbe * 0.55 * Math.cbrt(rnd());
      tmpCor.copy(cor).lerp(branco, casca2 ? 0.25 : 0.6);
      por(nuvens[lobo], orbe.x + Math.cos(th) * Math.sin(phi) * r, orbe.y + Math.cos(phi) * r, orbe.z + Math.sin(th) * Math.sin(phi) * r,
        tmpCor, casca2 ? 0.014 : 0.02, casca2 ? 0.7 : 0.95, 1.3 + rnd() * 0.5, rnd, orbe);
    }

    const qtd = lobo === "voz" ? 16 : lobo === "corpo" ? 38 : 64;
    const nos: THREE.Vector3[] = [];
    for (let tent = 0; tent < qtd * 40 && nos.length < qtd && pts.length; tent++) {
      const p = pts[Math.floor(rnd() * pts.length)];
      const v = new THREE.Vector3(p.x, p.y, p.z).multiplyScalar(1.015);
      if (nos.some((n) => n.distanceToSquared(v) < 0.095 * 0.095)) continue;
      nos.push(v);
      todosNos.push({ v, lobo });
      tmpCor.copy(cor).lerp(branco, 0.35);
      por(nuvens[lobo], v.x, v.y, v.z, tmpCor, 0.032, 1.0, atrasoDe(v.x, v.y, v.z) + 0.4, rnd);
    }
    const vistos = new Set<string>();
    nos.forEach((a, i) => {
      const perto = nos
        .map((b, j) => ({ j, d: a.distanceTo(b) }))
        .filter((o) => o.j !== i && o.d < 0.3)
        .sort((x, y) => x.d - y.d)
        .slice(0, 3);
      for (const { j } of perto) {
        const chave = i < j ? `${i}-${j}` : `${j}-${i}`;
        if (vistos.has(chave)) continue;
        vistos.add(chave);
        const ida = rnd() < 0.5;
        fio(fiosLobo[lobo], a, nos[j], ida ? 0 : 1, ida ? 1 : 0, rnd(), 0.18 + rnd() * 0.35, cor);
      }
      // Raios do orbe até parte dos nós: o lobo "acende" a rede dele.
      if (i % 3 === 0) fio(fiosLobo[lobo], orbe, a, 0, 1, rnd(), 0.3 + rnd() * 0.3, tmpCor.copy(cor).lerp(branco, 0.3).clone(), cor);
    });
  }

  // --- os lobos: pontos, sinapses, foco, volume invisível para o dedo
  type ParteLobo = { lobo: Lobo; grupo: THREE.Group; u: Uniformes; uFios: Uniformes; hub: THREE.Object3D; anel: THREE.Sprite; luz: THREE.Sprite; aneis: THREE.Line[]; foco: number };
  const partes = new Map<Lobo, ParteLobo>();
  const brilhoTex = texturaBrilho(), anelTex = texturaAnel();
  const volume = new THREE.SphereGeometry(1, 18, 12);
  const invisivel = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false, transparent: true, opacity: 0 });
  for (const lobo of LOBOS) {
    const grupo = new THREE.Group();
    grupo.name = regioes.get(lobo)?.titulo || lobo;
    const u: Uniformes = { ...uComum, uFoco: { value: 0 }, uApagar: { value: 0 }, uPx: { value: 1400 } };
    const pontos = new THREE.Points(geometriaNuvem(nuvens[lobo]), materialPontos(u));
    pontos.onBeforeRender = ajustarPx(u);
    pontos.frustumCulled = false;
    pontos.raycast = semRaio;
    grupo.add(pontos);
    const uFios: Uniformes = { uTempo: uComum.uTempo, uVoz: uComum.uVoz, uAparecer: { value: 0 }, uFoco: u.uFoco, uApagar: u.uApagar, uLargura: { value: 9 }, uBase: { value: 0.2 } };
    const sinapses = new THREE.LineSegments(geometriaFios(fiosLobo[lobo]), materialLinhas(uFios));
    sinapses.raycast = semRaio;
    sinapses.frustumCulled = false;
    grupo.add(sinapses);
    // Ponto de foco: brilho + anel de mira.
    const hub = new THREE.Object3D();
    hub.position.copy(hubs[lobo]);
    const luz = spriteDe(brilhoTex, COR_LOBO[lobo], 0.22, 0);
    const anel = spriteDe(anelTex, COR_LOBO[lobo], 0.2, 0);
    luz.raycast = semRaio;
    anel.raycast = semRaio;
    hub.add(luz, anel);
    // Dois anéis em volta do orbe, inclinados e girando em sentidos opostos (giroscópio).
    const aneisOrbe: THREE.Line[] = [];
    for (const [r, rx, rz] of [[0.09, 1.1, 0.3], [0.112, 0.4, -0.9]] as [number, number, number][]) {
      const anelL = circulo(lobo === "voz" ? r * 0.75 : r, COR_LOBO[lobo]);
      anelL.rotation.set(rx, 0, rz);
      hub.add(anelL);
      aneisOrbe.push(anelL);
    }
    grupo.add(hub);
    // Volumes para o dedo: um por hemisfério (lado), do tamanho do espalhamento dos pontos.
    for (const lado of [1, -1]) {
      const pts = casca[lobo].filter((p) => (p.z >= 0 ? 1 : -1) === lado);
      if (pts.length < 8) continue;
      const m = pts.reduce((s, p) => s.add(new THREE.Vector3(p.x, p.y, p.z)), new THREE.Vector3()).multiplyScalar(1 / pts.length);
      const dp = pts.reduce((s, p) => s.add(new THREE.Vector3((p.x - m.x) ** 2, (p.y - m.y) ** 2, (p.z - m.z) ** 2)), new THREE.Vector3()).multiplyScalar(1 / pts.length);
      const alvo = new THREE.Mesh(volume, invisivel);
      alvo.position.copy(m);
      alvo.scale.set(Math.sqrt(dp.x) * 1.7 + 0.05, Math.sqrt(dp.y) * 1.7 + 0.05, Math.sqrt(dp.z) * 1.7 + 0.05);
      grupo.add(alvo);
    }
    const parte: ParteLobo = { lobo, grupo, u, uFios, hub, anel, luz, aneis: aneisOrbe, foco: 0 };
    grupo.userData.realcar = (v: number) => {
      parte.foco = v;
    };
    partes.set(lobo, parte);
    balanco.add(grupo);
  }

  // --- feixes entre lobos (substância branca), núcleo e anel de varredura: decorativos
  const arcos = novosFios();
  const PARES: [Lobo, Lobo][] = [
    ["raciocinio", "ferramentas"], ["raciocinio", "memoria"], ["ferramentas", "visao"], ["visao", "memoria"],
    ["ferramentas", "corpo"], ["corpo", "voz"], ["memoria", "voz"], ["raciocinio", "visao"], ["raciocinio", "voz"], ["memoria", "ferramentas"],
  ];
  const CENTRO = new THREE.Vector3(0, 0.02, 0.1);
  const curva = (A: THREE.Vector3, B: THREE.Vector3, C: THREE.Vector3, ca: THREE.Color, cb: THREE.Color) => {
    const fase = rnd(), vel = 0.14 + rnd() * 0.14, N = 34;
    let anterior = A.clone();
    for (let i = 1; i <= N; i++) {
      const t = i / N;
      const p = new THREE.Vector3().addScaledVector(A, (1 - t) ** 2).addScaledVector(C, 2 * (1 - t) * t).addScaledVector(B, t * t);
      fio(arcos, anterior, p, (i - 1) / N, t, fase, vel, ca.clone().lerp(cb, (i - 1) / N), ca.clone().lerp(cb, t));
      anterior = p;
    }
  };
  for (const [a, b] of PARES) {
    const A = hubs[a], B = hubs[b];
    const C = A.clone().add(B).multiplyScalar(0.5).lerp(CENTRO, 0.45);
    C.z += 0.12;
    curva(A, B, C, cores[a], cores[b]);
  }
  // Cada orbe liga direto no núcleo central.
  for (const lobo of LOBOS) {
    const C = hubs[lobo].clone().lerp(CENTRO, 0.5);
    C.y += 0.08;
    curva(CENTRO, hubs[lobo], C, new THREE.Color(CIANO).lerp(branco, 0.3), cores[lobo]);
  }
  // Costura: nós de lobos diferentes que ficam lado a lado também se ligam, e a malha fecha.
  const costura = novosFios();
  for (let i = 0; i < todosNos.length; i++) {
    const a = todosNos[i];
    let melhor = -1, dist = 0.26;
    for (let j = 0; j < todosNos.length; j++) {
      if (todosNos[j].lobo === a.lobo) continue;
      const d = a.v.distanceTo(todosNos[j].v);
      if (d < dist) (dist = d), (melhor = j);
    }
    if (melhor > i) fio(costura, a.v, todosNos[melhor].v, 0, 1, rnd(), 0.2 + rnd() * 0.3, cores[a.lobo], cores[todosNos[melhor].lobo]);
  }
  const uCostura: Uniformes = { uTempo: uComum.uTempo, uVoz: uComum.uVoz, uAparecer: { value: 0 }, uFoco: { value: 0 }, uApagar: { value: 0 }, uLargura: { value: 9 }, uBase: { value: 0.16 } };
  const malhaCostura = new THREE.LineSegments(geometriaFios(costura), materialLinhas(uCostura));
  malhaCostura.raycast = semRaio;
  malhaCostura.frustumCulled = false;
  marcarDecorativo(malhaCostura);
  balanco.add(malhaCostura);
  const uArcos: Uniformes = { uTempo: uComum.uTempo, uVoz: uComum.uVoz, uAparecer: { value: 0 }, uFoco: { value: 0 }, uApagar: { value: 0 }, uLargura: { value: 7 }, uBase: { value: 0.12 } };
  const feixes = new THREE.LineSegments(geometriaFios(arcos), materialLinhas(uArcos));
  feixes.raycast = semRaio;
  feixes.frustumCulled = false;
  marcarDecorativo(feixes);
  balanco.add(feixes);

  // Núcleo: a "consciência" no centro, que pulsa com a voz.
  const nucleo = new THREE.Group();
  marcarDecorativo(nucleo);
  const uNucleo: Uniformes = { ...uComum, uFoco: { value: 0 }, uApagar: { value: 0 }, uPx: { value: 1400 } };
  const nNucleo = novaNuvem();
  for (let i = 0; i < 900; i++) {
    const casca2 = i < 520;
    const k = casca2 ? i + 0.5 : rnd() * 520;
    const phi = Math.acos(1 - (2 * k) / 520), th = Math.PI * (1 + Math.sqrt(5)) * k;
    const r = casca2 ? 0.1 : 0.06 * Math.cbrt(rnd());
    tmpCor.set(CIANO).lerp(branco, casca2 ? 0.2 : 0.6);
    por(nNucleo, Math.cos(th) * Math.sin(phi) * r, Math.cos(phi) * r, Math.sin(th) * Math.sin(phi) * r, tmpCor, casca2 ? 0.014 : 0.02, casca2 ? 0.55 : 0.8, 0.05 + rnd() * 0.3, rnd);
  }
  const pNucleo = new THREE.Points(geometriaNuvem(nNucleo), materialPontos(uNucleo));
  pNucleo.onBeforeRender = ajustarPx(uNucleo);
  pNucleo.raycast = semRaio;
  const luzNucleo = spriteDe(brilhoTex, CIANO, 0.5, 0.0);
  luzNucleo.raycast = semRaio;
  luzNucleo.renderOrder = 1;
  luzNucleo.material.depthTest = true;
  nucleo.add(pNucleo, luzNucleo);
  nucleo.position.copy(CENTRO);
  // Giroscópio: três anéis em eixos diferentes.
  const giroscopio: THREE.Line[] = [];
  for (const [r, cor] of [[0.16, CIANO], [0.195, "#8ff3ff"], [0.23, "#5b8cff"]] as [number, string][]) {
    const anelN = circulo(r, cor);
    nucleo.add(anelN);
    giroscopio.push(anelN);
  }

  // Órbitas em volta do cérebro inteiro, com satélites correndo e uma régua tracejada.
  const orbitas = new THREE.Group();
  marcarDecorativo(orbitas);
  type Orbita = { anel: THREE.Line; satelites: THREE.Sprite[]; rx: number; rz: number; vel: number };
  const listaOrbitas: Orbita[] = [];
  for (const [rx, rz, ix, iz, vel, cor] of [[1.22, 1.0, 0.32, 0.12, 0.16, CIANO], [1.34, 1.08, -0.42, -0.2, -0.11, "#5b8cff"]] as [number, number, number, number, number, string][]) {
    const g = new THREE.Group();
    g.rotation.set(ix, 0, iz);
    const anelO = circulo(1, cor, rx, rz);
    g.add(anelO);
    const satelites: THREE.Sprite[] = [];
    for (let i = 0; i < 4; i++) {
      const sat = spriteDe(brilhoTex, cor, 0.09, 0);
      sat.raycast = semRaio;
      g.add(sat);
      satelites.push(sat);
    }
    orbitas.add(g);
    listaOrbitas.push({ anel: anelO, satelites, rx, rz, vel });
  }
  const regua = novosFios();
  for (let i = 0; i < 120; i++) {
    const a = (i / 120) * Math.PI * 2;
    const longo = i % 10 === 0;
    const r1 = 1.46, r2 = longo ? 1.53 : 1.49;
    fio(regua, new THREE.Vector3(Math.cos(a) * r1, -0.02, Math.sin(a) * r1 * 0.82), new THREE.Vector3(Math.cos(a) * r2, -0.02, Math.sin(a) * r2 * 0.82), 0, 1, i / 120, 0.08, new THREE.Color(CIANO));
  }
  const uRegua: Uniformes = { uTempo: uComum.uTempo, uVoz: uComum.uVoz, uAparecer: { value: 0 }, uFoco: { value: 0 }, uApagar: { value: 0 }, uLargura: { value: 1 }, uBase: { value: 0.18 } };
  const malhaRegua = new THREE.LineSegments(geometriaFios(regua), materialLinhas(uRegua));
  malhaRegua.raycast = semRaio;
  malhaRegua.frustumCulled = false;
  orbitas.add(malhaRegua);
  balanco.add(orbitas);
  balanco.add(nucleo);

  // Anel de varredura: sobe e desce pelo cérebro, como um scanner.
  const pontosAnel: THREE.Vector3[] = [];
  for (let i = 0; i <= 160; i++) {
    const a = (i / 160) * Math.PI * 2;
    pontosAnel.push(new THREE.Vector3(Math.cos(a) * 1.12, 0, Math.sin(a) * 0.92));
  }
  const varredura = new THREE.Line(
    new THREE.BufferGeometry().setFromPoints(pontosAnel),
    new THREE.LineBasicMaterial({ color: CIANO, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending }),
  );
  varredura.raycast = semRaio;
  marcarDecorativo(varredura);
  balanco.add(varredura);

  // --- camada de rótulos (não gira): cartões em colunas e linhas até o ponto de cada lobo
  const camada = new THREE.Group();
  marcarDecorativo(camada);
  raiz.add(camada);
  type Rotulo = { lobo: Lobo; regiao: Regiao; placa: Placa; ancora: THREE.Vector3; lado: 1 | -1; inicio: number; contagem: number; aceso: number; desenhado: string };
  const rotulos: Rotulo[] = [];
  const ordem: Lobo[] = ["raciocinio", "ferramentas", "memoria", "visao", "corpo", "voz"];
  ordem.forEach((lobo, i) => {
    const regiao = regioes.get(lobo);
    if (!regiao) return;
    const { lado, y } = LAYOUT[lobo];
    const placa = novaPlaca(3);
    placa.sprite.position.set(lado * COLUNA, y, 0);
    placa.sprite.raycast = semRaio;
    camada.add(placa.sprite);
    rotulos.push({ lobo, regiao, placa, ancora: new THREE.Vector3(lado * COLUNA, y, 0), lado, inicio: 2.3 + i * 0.2, contagem: 0, aceso: 0, desenhado: "" });
  });
  const linhasPos = new Float32Array(rotulos.length * 4 * 3);
  const linhasCor = new Float32Array(rotulos.length * 4 * 3);
  const geoLinhas = new THREE.BufferGeometry();
  geoLinhas.setAttribute("position", new THREE.BufferAttribute(linhasPos, 3));
  geoLinhas.setAttribute("color", new THREE.BufferAttribute(linhasCor, 3));
  const guias = new THREE.LineSegments(geoLinhas, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.9, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending }));
  guias.renderOrder = 13;
  guias.frustumCulled = false;
  guias.raycast = semRaio;
  camada.add(guias);

  // --- painel do código (esquerda)
  const codigo = new THREE.Group();
  codigo.name = "Código-fonte";
  marcarDecorativo(codigo);
  const painel = criarPainelCodigo(dados.codigo);
  painel.placa.sprite.position.set(CODIGO_X, 0.02, 0);
  codigo.add(painel.placa.sprite); // o próprio sprite recebe o dedo
  let focoCodigo = 0;
  codigo.userData.realcar = (v: number) => (focoCodigo = v);
  raiz.add(codigo);

  // --- a Sexta (direita): núcleo rosa, icosaedro, anéis e o cartão
  const sexta = new THREE.Group();
  sexta.name = "Sexta-feira";
  marcarDecorativo(sexta);
  sexta.position.set(SEXTA_X, SEXTA_Y, 0);
  const corpoSexta = new THREE.Group();
  sexta.add(corpoSexta);
  const uSexta: Uniformes = { ...uComum, uVoz: { value: 0 }, uFoco: { value: 0 }, uApagar: { value: 0 }, uPx: { value: 1400 }, uTempo: { value: 0 }, uOnda: { value: 0 } };
  const nSexta = novaNuvem();
  const rosa = new THREE.Color(ROSA), lilas = new THREE.Color("#a98bff");
  for (let i = 0; i < 1400; i++) {
    // Esfera de Fibonacci (casca) e um miolo mais denso.
    const casca = i < 1000;
    const k = casca ? i + 0.5 : rnd() * 1000;
    const phi = Math.acos(1 - (2 * k) / 1000), th = Math.PI * (1 + Math.sqrt(5)) * k;
    const r = casca ? 0.2 * (1 + 0.06 * Math.sin(th * 3) * Math.sin(phi * 4)) : 0.12 * Math.cbrt(rnd());
    const x = Math.cos(th) * Math.sin(phi) * r, y = Math.cos(phi) * r, z = Math.sin(th) * Math.sin(phi) * r;
    tmpCor.copy(rosa).lerp(lilas, rnd() * 0.5).lerp(branco, casca ? 0.05 : 0.35);
    por(nSexta, x, y, z, tmpCor, casca ? 0.014 : 0.018, casca ? 0.55 : 0.7, 0.1 + rnd() * 0.6, rnd);
  }
  const pSexta = new THREE.Points(geometriaNuvem(nSexta), materialPontos(uSexta));
  pSexta.onBeforeRender = ajustarPx(uSexta);
  pSexta.raycast = semRaio;
  corpoSexta.add(pSexta);
  const ico = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.IcosahedronGeometry(0.29, 1)), new THREE.LineBasicMaterial({ color: ROSA, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending }));
  ico.raycast = semRaio;
  corpoSexta.add(ico);
  const aneis: THREE.Group[] = [];
  for (const [raio, inclina, cor] of [[0.4, 0.45, ROSA], [0.47, -0.6, "#a98bff"]] as [number, number, string][]) {
    const anelG = new THREE.Group();
    anelG.rotation.set(Math.PI / 2 + inclina, 0, inclina * 0.5);
    const pts: THREE.Vector3[] = [];
    for (let i = 0; i <= 128; i++) {
      const a = (i / 128) * Math.PI * 2;
      pts.push(new THREE.Vector3(Math.cos(a) * raio, Math.sin(a) * raio, 0));
    }
    const linha = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: cor, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending }));
    linha.raycast = semRaio;
    anelG.add(linha);
    for (let i = 0; i < 3; i++) {
      const satelite = spriteDe(brilhoTex, cor, 0.07, 0);
      const a = (i / 3) * Math.PI * 2;
      satelite.position.set(Math.cos(a) * raio, Math.sin(a) * raio, 0);
      satelite.raycast = semRaio;
      anelG.add(satelite);
    }
    corpoSexta.add(anelG);
    aneis.push(anelG);
  }
  const luzSexta = spriteDe(brilhoTex, ROSA, 0.9, 0);
  luzSexta.raycast = semRaio;
  luzSexta.renderOrder = 1;
  corpoSexta.add(luzSexta);
  const alvoSexta = new THREE.Mesh(volume, invisivel);
  alvoSexta.scale.setScalar(0.42);
  sexta.add(alvoSexta);
  const cartaoSexta = novaPlaca(3);
  cartaoSexta.sprite.position.set(0, -0.56, 0);
  cartaoSexta.sprite.raycast = semRaio;
  sexta.add(cartaoSexta.sprite);
  let focoSexta = 0;
  sexta.userData.realcar = (v: number) => (focoSexta = v);
  if (dados.sexta) raiz.add(sexta);

  // --- correntes de partículas: código → cérebro e cérebro → Sexta
  type Corrente = { pontos: THREE.Points; pos: Float32Array; de: () => THREE.Vector3; para: () => THREE.Vector3; curva: number; inicio: number; n: number; fases: Float32Array; linha: THREE.Line };
  const correntes: Corrente[] = [];
  const tmpV = new THREE.Vector3();
  const noRaiz = (o: THREE.Object3D) => raiz.worldToLocal(o.getWorldPosition(tmpV.clone()));
  function corrente(de: () => THREE.Vector3, para: () => THREE.Vector3, corA: string, corB: string, curva: number, inicio: number) {
    const n = 90;
    const pos = new Float32Array(n * 3), cor = new Float32Array(n * 3), fases = new Float32Array(n);
    const ca = new THREE.Color(corA), cb = new THREE.Color(corB);
    for (let i = 0; i < n; i++) {
      fases[i] = i / n + rnd() * 0.01;
      const c = ca.clone().lerp(cb, i / n);
      cor.set([c.r, c.g, c.b], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.BufferAttribute(cor, 3));
    const pontos = new THREE.Points(g, new THREE.PointsMaterial({ size: 0.028, vertexColors: true, map: brilhoTex, transparent: true, opacity: 0, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending, sizeAttenuation: true }));
    pontos.frustumCulled = false;
    pontos.raycast = semRaio;
    pontos.renderOrder = 9;
    const linhaG = new THREE.BufferGeometry().setFromPoints(Array.from({ length: 41 }, () => new THREE.Vector3()));
    const linha = new THREE.Line(linhaG, new THREE.LineBasicMaterial({ color: corB, transparent: true, opacity: 0, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending }));
    linha.frustumCulled = false;
    linha.raycast = semRaio;
    linha.renderOrder = 8;
    const grupo = new THREE.Group();
    marcarDecorativo(grupo);
    grupo.add(linha, pontos);
    raiz.add(grupo);
    correntes.push({ pontos, pos, de, para, curva, inicio, n, fases, linha });
  }
  const bordaCodigo = new THREE.Vector3(CODIGO_X + 0.47, -0.22, 0);
  corrente(() => bordaCodigo, () => noRaiz(partes.get("visao")!.hub), CIANO, COR_LOBO.visao, -0.18, 3.0);
  if (dados.sexta) corrente(() => noRaiz(partes.get("raciocinio")!.hub), () => new THREE.Vector3(SEXTA_X - 0.24, SEXTA_Y - 0.06, 0), COR_LOBO.raciocinio, ROSA, -0.22, 3.5);

  // Tudo com material próprio: o visual genérico do holograma não toca.
  raiz.traverse((o) => (o.userData.manter = true));

  // Enquadramento: medido com tudo montado e parado.
  raiz.updateMatrixWorld(true);
  if (dados.sexta) pintarCartaoSexta(cartaoSexta, dados.sexta, 1, 0);
  for (const r of rotulos) pintarCartao(r.placa, r.regiao, COR_LOBO[r.lobo], r.regiao.numero, 0, r.lado);
  painel.pintar(0, dados.codigo.linhas, 0);
  const caixa = new THREE.Box3().setFromObject(raiz);
  const meiaLargura = Math.max(Math.abs(caixa.min.x), Math.abs(caixa.max.x));
  const meiaAltura = Math.max(Math.abs(caixa.min.y), Math.abs(caixa.max.y));
  const raio = caixa.getBoundingSphere(new THREE.Sphere()).radius || 1;

  // --- animação
  let t0 = -1;
  let anterior = 0;
  let quadroCodigo = -1;
  let vozAlvo = 0, vozValor = 0, pensando = 0, pensandoValor = 0;
  const base = new Map<Lobo, THREE.Vector3>(LOBOS.map((l) => [l, partes.get(l)!.grupo.position.clone()]));
  const hubMundo = new THREE.Vector3();

  function atualizar(tModelo: number) {
    if (t0 < 0) t0 = tModelo;
    const t = tModelo - t0;
    const dt = Math.min(0.1, Math.max(0, t - anterior));
    anterior = t;
    vozValor += (vozAlvo - vozValor) * Math.min(1, dt * 12);
    pensandoValor += (pensando - pensandoValor) * Math.min(1, dt * 3);
    uComum.uTempo.value = t;
    uComum.uOnda.value += dt * (1 + 2.2 * pensandoValor);
    uComum.uVoz.value = vozValor;
    uSexta.uTempo.value = Math.max(0, t - 3.1);
    uSexta.uOnda.value = uComum.uOnda.value;
    uSexta.uFoco.value = focoSexta;

    // Balanço lento: o cérebro mostra os dois lados sem os cartões trocarem de coluna.
    balanco.rotation.y = Math.sin(t * 0.21) * 0.42 - 0.12;
    balanco.rotation.x = Math.sin(t * 0.13 + 1) * 0.05;

    // Vista explodida: quanto os lobos se afastaram (para apagar o que só faz sentido montado).
    let explosao = 0;
    for (const l of LOBOS) explosao = Math.max(explosao, partes.get(l)!.grupo.position.distanceTo(base.get(l)!));
    const juntos = 1 - Math.min(1, explosao / 0.35);

    // Foco: o lobo apontado acende e os outros apagam um pouco.
    let maior = 0;
    for (const p of partes.values()) maior = Math.max(maior, p.foco);
    maior = Math.max(maior, focoSexta * 0.6, focoCodigo * 0.6);
    const aparecer = passo(1.5, 3.0, t);
    for (const p of partes.values()) {
      p.u.uFoco.value = p.foco;
      p.u.uApagar.value = Math.max(0, maior - p.foco) * 0.55;
      p.uFios.uAparecer.value = aparecer;
      const pulso = 0.5 + 0.5 * Math.sin(t * 2.4 + LOBOS.indexOf(p.lobo));
      const ligado = passo(2.2, 2.8, t);
      p.luz.material.opacity = ligado * (0.5 + 0.3 * pulso + 0.5 * p.foco + vozValor * 0.3);
      p.luz.scale.setScalar(0.2 + 0.06 * pulso + 0.12 * p.foco + 0.08 * vozValor);
      p.anel.material.opacity = ligado * (0.35 + 0.6 * p.foco);
      p.anel.scale.setScalar(0.17 + 0.025 * Math.sin(t * 3 + LOBOS.indexOf(p.lobo)) + 0.07 * p.foco);
      p.anel.material.rotation = t * 0.8;
      p.aneis.forEach((a, k) => {
        a.rotation.y += dt * (k ? -1.1 : 0.8) * (1 + p.foco + vozValor);
        (a.material as THREE.LineBasicMaterial).opacity = ligado * (0.45 + 0.5 * p.foco) * (1 - 0.5 * Math.max(0, maior - p.foco));
      });
    }
    const orbitando = passo(2.4, 3.4, t);
    uCostura.uAparecer.value = aparecer * juntos;
    uCostura.uApagar.value = maior * 0.5;
    uRegua.uAparecer.value = orbitando * juntos;
    giroscopio.forEach((a, k) => {
      a.rotation.x += dt * (0.5 + k * 0.35) * (1 + 2 * vozValor + pensandoValor);
      a.rotation.y += dt * (0.3 + k * 0.5) * (k % 2 ? -1 : 1);
      (a.material as THREE.LineBasicMaterial).opacity = passo(0.6, 1.6, t) * (0.55 + 0.35 * vozValor) * (0.4 + 0.6 * juntos);
    });
    for (const o of listaOrbitas) {
      (o.anel.material as THREE.LineBasicMaterial).opacity = orbitando * 0.28 * juntos;
      o.satelites.forEach((sat, k) => {
        const a = t * o.vel * (1 + pensandoValor) + (k / o.satelites.length) * Math.PI * 2;
        sat.position.set(Math.cos(a) * o.rx, 0, Math.sin(a) * o.rz);
        sat.material.opacity = orbitando * juntos * (0.75 + 0.25 * Math.sin(t * 3 + k));
      });
    }
    uArcos.uAparecer.value = passo(2.0, 3.4, t) * juntos;
    uArcos.uApagar.value = maior * 0.4;
    uNucleo.uTempo.value = t;
    uNucleo.uVoz.value = vozValor;
    nucleo.scale.setScalar((0.9 + 0.12 * Math.sin(t * 2.2) + vozValor * 0.5) * (0.4 + 0.6 * juntos));
    luzNucleo.material.opacity = (0.1 + 0.25 * vozValor + 0.05 * Math.sin(t * 2.2)) * passo(0.2, 1.2, t) * juntos;
    // Varredura de baixo para cima a cada 7 s.
    const ciclo = ((t - 2.5) % 7) / 2.4;
    if (t > 2.5 && ciclo < 1) {
      varredura.position.y = -0.55 + ciclo * 1.35;
      const escalaV = Math.sqrt(Math.max(0.05, 1 - ((varredura.position.y - 0.1) / 0.78) ** 2));
      varredura.scale.set(escalaV, 1, escalaV);
      (varredura.material as THREE.LineBasicMaterial).opacity = Math.sin(ciclo * Math.PI) * 0.55 * juntos;
    } else (varredura.material as THREE.LineBasicMaterial).opacity = 0;

    // Rótulos: aparecem em sequência, contam o número subindo e abrem os detalhes com o foco.
    raiz.updateWorldMatrix(true, true);
    rotulos.forEach((r, i) => {
      const parte = partes.get(r.lobo)!;
      const vida = (t - r.inicio) / 0.45;
      const entra = saida(vida);
      r.contagem = r.regiao.numero * saida((t - r.inicio) / 1.4);
      r.aceso += (parte.foco - r.aceso) * Math.min(1, dt * 10);
      const chave = `${Math.round(r.contagem)}|${r.aceso > 0.35 ? Math.round(r.aceso * 20) : 0}`;
      if (chave !== r.desenhado && vida > 0) {
        pintarCartao(r.placa, r.regiao, COR_LOBO[r.lobo], r.contagem, r.aceso, r.lado);
        r.desenhado = chave;
      }
      r.placa.sprite.visible = vida > 0;
      r.placa.sprite.material.opacity = entra * (1 - 0.45 * Math.max(0, maior - parte.foco));
      r.placa.sprite.position.set(r.ancora.x + r.lado * (1 - entra) * 0.12, r.ancora.y, r.ancora.z);
      // Linha: ponto do lobo → cotovelo → cartão, desenhada a partir do lobo.
      const h = raiz.worldToLocal(parte.hub.getWorldPosition(hubMundo));
      const cotovelo = new THREE.Vector3(r.ancora.x - r.lado * 0.16, r.ancora.y, 0);
      const linhaVida = saida((t - r.inicio + 0.25) / 0.5);
      const fim1 = h.clone().lerp(cotovelo, Math.min(1, linhaVida * 2));
      const fim2 = cotovelo.clone().lerp(r.placa.sprite.position, Math.max(0, linhaVida * 2 - 1));
      linhasPos.set([h.x, h.y, h.z, fim1.x, fim1.y, fim1.z, cotovelo.x, cotovelo.y, cotovelo.z, fim2.x, fim2.y, fim2.z], i * 12);
      const c = cores[r.lobo];
      const forca = (linhaVida > 0 ? 0.55 : 0) * (0.6 + 0.4 * r.aceso + 0.4 * parte.foco) * (1 - 0.5 * Math.max(0, maior - parte.foco));
      for (let v = 0; v < 4; v++) linhasCor.set([c.r * forca, c.g * forca, c.b * forca], i * 12 + v * 3);
      if (linhaVida <= 0.5) linhasCor.fill(0, i * 12 + 6, i * 12 + 12);
    });
    geoLinhas.attributes.position.needsUpdate = true;
    geoLinhas.attributes.color.needsUpdate = true;

    // Painel do código: desliza para dentro e rola sempre.
    const entraCodigo = saida((t - 2.8) / 0.7);
    painel.placa.sprite.visible = entraCodigo > 0;
    painel.placa.sprite.material.opacity = entraCodigo * (1 - 0.4 * Math.max(0, maior - focoCodigo));
    painel.placa.sprite.position.x = CODIGO_X - (1 - entraCodigo) * 0.25;
    const quadro = Math.floor(t * 30);
    if (entraCodigo > 0 && quadro !== quadroCodigo) (quadroCodigo = quadro), painel.pintar(Math.max(0, t - 2.8), dados.codigo.linhas * saida((t - 2.9) / 1.6), focoCodigo);

    // A Sexta: materializa, gira os anéis e acende com o foco.
    if (dados.sexta) {
      const entraSexta = saida((t - 3.1) / 0.8);
      sexta.visible = entraSexta > 0;
      corpoSexta.scale.setScalar(Math.max(0.001, entraSexta) * (1 + 0.04 * Math.sin(t * 1.7) + 0.08 * focoSexta));
      corpoSexta.rotation.y = t * 0.35;
      ico.rotation.set(t * 0.21, t * 0.33, 0);
      (ico.material as THREE.LineBasicMaterial).opacity = entraSexta * (0.32 + 0.3 * focoSexta);
      aneis.forEach((a, i) => {
        a.rotation.z += dt * (i ? -0.7 : 0.55);
        a.traverse((o) => {
          const m = (o as THREE.Line).material as THREE.Material | undefined;
          if (m) m.opacity = entraSexta * ((o as THREE.Sprite).isSprite ? 0.9 : 0.42 + 0.3 * focoSexta);
        });
      });
      luzSexta.material.opacity = entraSexta * (0.2 + 0.1 * Math.sin(t * 2) + 0.25 * focoSexta);
      const vidaCartao = saida((t - 3.6) / 0.5);
      cartaoSexta.sprite.visible = vidaCartao > 0;
      cartaoSexta.sprite.material.opacity = vidaCartao;
      if (vidaCartao > 0 && t < 5.4) pintarCartaoSexta(cartaoSexta, dados.sexta, saida((t - 3.6) / 1.4), focoSexta);
      else if (Math.abs(focoSexta - (cartaoSexta.sprite.userData.foco ?? 0)) > 0.03) {
        pintarCartaoSexta(cartaoSexta, dados.sexta, 1, focoSexta);
        cartaoSexta.sprite.userData.foco = focoSexta;
      }
    }

    // Correntes: partículas correndo pela curva, de um lado ao outro.
    for (const c of correntes) {
      const vida = passo(c.inicio, c.inicio + 0.8, t) * juntos;
      (c.pontos.material as THREE.PointsMaterial).opacity = vida * 0.95;
      (c.linha.material as THREE.LineBasicMaterial).opacity = vida * 0.16;
      if (vida <= 0) continue;
      const A = c.de(), B = c.para();
      const C = A.clone().add(B).multiplyScalar(0.5);
      C.y += c.curva;
      const ponto = (u: number, alvoV: THREE.Vector3) =>
        alvoV.set(0, 0, 0).addScaledVector(A, (1 - u) ** 2).addScaledVector(C, 2 * (1 - u) * u).addScaledVector(B, u * u);
      const p = new THREE.Vector3();
      for (let i = 0; i < c.n; i++) {
        const u = (c.fases[i] + t * 0.22) % 1;
        ponto(u, p);
        const onda = Math.sin(u * 40 + i) * 0.012;
        c.pos.set([p.x, p.y + onda, p.z + onda], i * 3);
      }
      c.pontos.geometry.attributes.position.needsUpdate = true;
      const lp = c.linha.geometry.attributes.position as THREE.BufferAttribute;
      for (let i = 0; i <= 40; i++) {
        ponto(i / 40, p);
        lp.setXYZ(i, p.x, p.y, p.z);
      }
      lp.needsUpdate = true;
    }
  }

  function voz(estado: string, nivel: number) {
    vozAlvo = estado === "falando" ? Math.min(1, 0.25 + nivel * 1.6) : 0;
    pensando = estado === "pensando" ? 1 : 0;
  }

  return { objeto: raiz, atualizar, cerebro: dados, giro, meiaLargura, meiaAltura, raio, voz };
}
