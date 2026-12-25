// Núcleo orbital em WebGL2: esfera de partículas, plasma interno e três órbitas com satélites.
// É uma imagem abstrata do estado do Jarvis, não um retrato de como um modelo funciona.
//
// Estado → movimento (mesma convenção do HUD antigo):
//   escutando: ciano, giro lento, ondas que convergem para o centro
//   falando:   âmbar, ondas que saem do centro puxadas pela voz
//   pensando:  âmbar claro, giro rápido, órbitas em precessão
//   desligado: vermelho, rotação PARADA, só um pulso lento
// A rotação é integrada no tempo (não derivada do relógio), então trocar de estado não dá saltos.

import { audio, type Visual } from "./loja";

const CORES: Record<Visual, [number, number, number]> = {
  escutando: [0.5, 0.84, 1.0],
  falando: [1.0, 0.7, 0.36],
  pensando: [1.0, 0.78, 0.5],
  desligado: [1.0, 0.36, 0.38],
  ocioso: [0.62, 0.86, 1.0],
};
// rad/s da esfera e das órbitas
const GIRO: Record<Visual, number> = { desligado: 0, escutando: 0.16, falando: 0.3, pensando: 0.62, ocioso: 0.08 };
const ORBITA: Record<Visual, number> = { desligado: 0, escutando: 0.35, falando: 0.55, pensando: 1.3, ocioso: 0.18 };
const QPS: Record<Visual, number> = { desligado: 15, escutando: 45, falando: 60, pensando: 60, ocioso: 30 };

const VS_PART = `#version 300 es
in vec3 aPos; in float aTam; in float aInt;
uniform float uTempo, uRot, uInc, uAmp, uOnda, uPulso, uEscala, uAspecto, uDpr;
out float vBrilho; out float vInt;
mat3 rotY(float a){ float c=cos(a), s=sin(a); return mat3(c,0.,-s, 0.,1.,0., s,0.,c); }
mat3 rotX(float a){ float c=cos(a), s=sin(a); return mat3(1.,0.,0., 0.,c,s, 0.,-s,c); }
void main(){
  vec3 p = aPos; float r = length(p); vec3 n = r > 0.0 ? p / r : vec3(0.);
  float rip = sin(n.y*6.0 + uTempo*1.9) * sin(n.x*4.6 - uTempo*1.4 + n.z*3.0);
  float onda = sin(r*13.0 + uOnda*uTempo*4.2);
  float d = uAmp*(0.09*rip + 0.07*onda) + uPulso*0.025*sin(uTempo*1.7) + 0.012*rip;
  p += n * d * max(r, 0.25);
  p = rotX(uInc) * rotY(uRot) * p;
  float z = p.z + 6.0;
  vec2 tela = p.xy / z * 6.0 * uEscala;
  tela.x /= uAspecto;
  gl_Position = vec4(tela, 0.0, 1.0);
  // Luz de borda: na superfície, o contorno brilha mais que o centro (lê como esfera, não como nuvem).
  float sup = step(0.9, r);
  float borda = 1.0 - abs(p.z) / max(length(p), 0.001);
  float frente = clamp(0.62 - p.z*0.42, 0.18, 1.0);
  vBrilho = frente * mix(1.0, 0.35 + borda*1.25, sup) * (0.8 + uAmp*0.9);
  vInt = aInt;
  gl_PointSize = aTam * uDpr * (6.0 / z) * (0.75 + uEscala*1.5) * (1.0 + uAmp*0.5);
}`;

const FS_PART = `#version 300 es
precision highp float;
in float vBrilho; in float vInt; uniform vec3 uCor; uniform float uGeral; out vec4 o;
void main(){
  vec2 d = gl_PointCoord - 0.5; float r = length(d); if (r > 0.5) discard;
  float g = exp(-r*r*14.0);
  vec3 c = mix(uCor, vec3(1.0), 0.18 + vInt*0.35);
  float a = g * vBrilho * uGeral * (0.55 + vInt*0.6);
  o = vec4(c * a, a);
}`;

const VS_ORB = `#version 300 es
in float aAng;
uniform float uTempo, uRot, uInc, uEscala, uAspecto, uRaio, uTiltX, uTiltZ, uCabeca, uPontos, uDpr, uAltura, uFixo;
out float vA;
mat3 rotY(float a){ float c=cos(a), s=sin(a); return mat3(c,0.,-s, 0.,1.,0., s,0.,c); }
mat3 rotX(float a){ float c=cos(a), s=sin(a); return mat3(1.,0.,0., 0.,c,s, 0.,-s,c); }
mat3 rotZ(float a){ float c=cos(a), s=sin(a); return mat3(c,s,0., -s,c,0., 0.,0.,1.); }
void main(){
  float a = uPontos > 0.5 ? uCabeca : aAng;
  vec3 p = vec3(cos(a) * uRaio, uAltura, sin(a) * uRaio);
  p = rotX(uInc) * rotY(uRot*0.35) * rotZ(uTiltZ) * rotX(uTiltX) * p;
  float z = p.z + 6.0;
  vec2 tela = p.xy / z * 6.0 * uEscala;
  tela.x /= uAspecto;
  gl_Position = vec4(tela, 0.0, 1.0);
  float atras = clamp(0.62 - p.z*0.42, 0.16, 1.0);
  float rastro = fract((uCabeca - aAng) / 6.2831853);
  vA = uPontos > 0.5 ? 1.0 : uFixo > 0.0 ? uFixo * atras : atras * (0.08 + 0.92*pow(1.0 - rastro, 3.0));
  gl_PointSize = uPontos > 0.5 ? 7.0 * uDpr * (6.0/z) * (0.75 + uEscala*1.5) : 1.0;
}`;

const FS_ORB = `#version 300 es
precision highp float;
in float vA; uniform vec3 uCor; uniform float uPontos, uGeral; out vec4 o;
void main(){
  float a = vA;
  if (uPontos > 0.5) { vec2 d = gl_PointCoord - 0.5; float r = length(d); if (r > 0.5) discard; a = exp(-r*r*18.0); }
  vec3 c = mix(uCor, vec3(1.0), uPontos > 0.5 ? 0.65 : 0.1);
  a *= uGeral;
  o = vec4(c * a, a);
}`;

function compilar(gl: WebGL2RenderingContext, vs: string, fs: string) {
  const sh = (tipo: number, src: string) => {
    const s = gl.createShader(tipo)!;
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) || "shader");
    return s;
  };
  const p = gl.createProgram()!;
  gl.attachShader(p, sh(gl.VERTEX_SHADER, vs));
  gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || "link");
  const u: Record<string, WebGLUniformLocation | null> = {};
  const n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
  for (let i = 0; i < n; i++) {
    const nome = gl.getActiveUniform(p, i)!.name;
    u[nome] = gl.getUniformLocation(p, nome);
  }
  return { p, u };
}

type Anel = { interno: number; externo: number; quantidade: number };

function particulas(anel?: Anel) {
  const SUPERFICIE = 2600;
  const PLASMA = 900;
  const ANEL = anel ? anel.quantidade : 0;
  const total = SUPERFICIE + PLASMA + ANEL;
  const dados = new Float32Array(total * 5);
  const ouro = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < SUPERFICIE; i++) {
    const y = 1 - (i / (SUPERFICIE - 1)) * 2;
    const raio = Math.sqrt(1 - y * y);
    const t = ouro * i;
    const jitter = 1 + (Math.random() - 0.5) * 0.02;
    dados.set([Math.cos(t) * raio * jitter, y * jitter, Math.sin(t) * raio * jitter, 1.6 + Math.random() * 1.4, Math.random() < 0.07 ? 1 : 0], i * 5);
  }
  for (let i = 0; i < PLASMA; i++) {
    const u = Math.random() * 2 - 1;
    const t = Math.random() * Math.PI * 2;
    const r = Math.pow(Math.random(), 0.7) * 0.82;
    const s = Math.sqrt(1 - u * u);
    dados.set([Math.cos(t) * s * r, u * r, Math.sin(t) * s * r, 0.9 + Math.random() * 1.0, 0.25 + Math.random() * 0.5], (SUPERFICIE + i) * 5);
  }
  // Anel de partículas no plano do equador (só no tema que pede): mais denso na borda de dentro.
  for (let i = 0; i < ANEL && anel; i++) {
    const t = Math.random() * Math.PI * 2;
    const r = anel.interno + Math.pow(Math.random(), 1.6) * (anel.externo - anel.interno);
    const y = (Math.random() - 0.5) * 0.025;
    dados.set([Math.cos(t) * r, y, Math.sin(t) * r, 1.0 + Math.random() * 1.3, Math.random() < 0.08 ? 1 : 0.4 + Math.random() * 0.4], (SUPERFICIE + PLASMA + i) * 5);
  }
  return { dados, total };
}

type Orbita = { raio: number; tiltX: number; tiltZ: number; vel: number; fase: number };
export type TemaNucleo = {
  cores: Record<Visual, [number, number, number]>;
  orbitas: Orbita[];
  latitudes: number[];
  anel?: Anel;
  tamanho?: number;
  ritmo?: number;
  qps?: number;
};

/** O Jarvis: ciano/âmbar, três órbitas e um gratículo discreto. */
export const TEMA_JARVIS: TemaNucleo = {
  cores: CORES,
  orbitas: [
    { raio: 1.3, tiltX: 0.22, tiltZ: 0.38, vel: 1.0, fase: 0 },
    { raio: 1.46, tiltX: -0.5, tiltZ: -0.24, vel: -0.72, fase: 2.1 },
    { raio: 1.62, tiltX: 1.05, tiltZ: 0.12, vel: 0.5, fase: 4.0 },
  ],
  // Gratículo discreto: equador e duas latitudes, presos à inclinação da esfera.
  latitudes: [0, 0.5, -0.5],
};

export type Nucleo = { parar: () => void; definirVisual: (v: Visual) => void; info: () => { rotacao: number; cor: number[]; quadros: number } };

export function criarNucleo(canvas: HTMLCanvasElement, aoEscala?: (s: number) => void, tema: TemaNucleo = TEMA_JARVIS): Nucleo | null {
  const gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: true, powerPreference: "low-power" });
  if (!gl) return null;
  const part = compilar(gl, VS_PART, FS_PART);
  const orb = compilar(gl, VS_ORB, FS_ORB);
  const CORES = tema.cores;
  const ORBITAS = tema.orbitas;
  const LATITUDES = tema.latitudes;

  const { dados, total } = particulas(tema.anel);
  const vaoP = gl.createVertexArray()!;
  gl.bindVertexArray(vaoP);
  const bp = gl.createBuffer()!;
  gl.bindBuffer(gl.ARRAY_BUFFER, bp);
  gl.bufferData(gl.ARRAY_BUFFER, dados, gl.STATIC_DRAW);
  const lPos = gl.getAttribLocation(part.p, "aPos");
  const lTam = gl.getAttribLocation(part.p, "aTam");
  const lInt = gl.getAttribLocation(part.p, "aInt");
  gl.enableVertexAttribArray(lPos);
  gl.vertexAttribPointer(lPos, 3, gl.FLOAT, false, 20, 0);
  gl.enableVertexAttribArray(lTam);
  gl.vertexAttribPointer(lTam, 1, gl.FLOAT, false, 20, 12);
  gl.enableVertexAttribArray(lInt);
  gl.vertexAttribPointer(lInt, 1, gl.FLOAT, false, 20, 16);

  const SEG = 256;
  const angulos = new Float32Array(SEG + 1);
  for (let i = 0; i <= SEG; i++) angulos[i] = (i / SEG) * Math.PI * 2;
  const vaoO = gl.createVertexArray()!;
  gl.bindVertexArray(vaoO);
  const bo = gl.createBuffer()!;
  gl.bindBuffer(gl.ARRAY_BUFFER, bo);
  gl.bufferData(gl.ARRAY_BUFFER, angulos, gl.STATIC_DRAW);
  const lAng = gl.getAttribLocation(orb.p, "aAng");
  gl.enableVertexAttribArray(lAng);
  gl.vertexAttribPointer(lAng, 1, gl.FLOAT, false, 4, 0);
  gl.bindVertexArray(null);

  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE);

  let visual: Visual = "ocioso";
  const cor = [...CORES.ocioso];
  let rot = 0;
  let orbRot = 0;
  let giro = 0;
  let giroOrb = 0;
  let tempo = 0;
  let pulso = 0;
  let geral = 1;
  let ultimo = performance.now();
  let ultimoDesenho = 0;
  let quadros = 0;
  let pedido = 0;
  let vivo = true;
  let largura = 0;
  let altura = 0;
  let dpr = 1;

  const medir = () => {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    const r = canvas.getBoundingClientRect();
    largura = Math.max(1, Math.round(r.width * dpr));
    altura = Math.max(1, Math.round(r.height * dpr));
    if (canvas.width !== largura || canvas.height !== altura) {
      canvas.width = largura;
      canvas.height = altura;
    }
  };
  const obs = new ResizeObserver(medir);
  obs.observe(canvas);
  medir();

  const quadro = (agora: number) => {
    if (!vivo) return;
    pedido = requestAnimationFrame(quadro);
    // Escondido, ou com a forma humanoide na frente: não desenha.
    if (document.hidden || document.documentElement.dataset.forma === "humanoide") {
      ultimo = agora;
      return;
    }
    const ativo = audio.alvo > 0.02 || audio.nivel > 0.02;
    const alvoQps = ativo ? 60 : (tema.qps ?? QPS[visual]);
    if (agora - ultimoDesenho < 1000 / alvoQps - 2) return;
    ultimoDesenho = agora;
    const dt = Math.min(0.1, Math.max(0, (agora - ultimo) / 1000));
    ultimo = agora;
    const dtCena = dt * (tema.ritmo ?? 1);
    tempo += dtCena;
    quadros++;

    // Áudio: o Python já suaviza; aqui só interpola entre as mensagens.
    audio.nivel += (audio.alvo - audio.nivel) * Math.min(1, dt * 14);
    const amp = visual === "desligado" ? 0 : Math.min(1, audio.nivel * 1.6);

    // Transições curtas e integradas: cor, giro e órbitas mudam sem salto.
    const k = Math.min(1, dt / 0.22);
    const alvo = CORES[visual];
    for (let i = 0; i < 3; i++) cor[i] += (alvo[i] - cor[i]) * k;
    const alvoGiro = GIRO[visual] + (visual === "falando" ? amp * 0.25 : 0);
    // Desligado freia em ~1 s e para de verdade (o giro zera, não fica "quase parado").
    const freio = visual === "desligado" ? 0.22 : 0.5;
    giro += (alvoGiro - giro) * Math.min(1, dt / freio);
    giroOrb += (ORBITA[visual] - giroOrb) * Math.min(1, dt / freio);
    if (visual === "desligado" && giro < 0.01) giro = 0;
    if (visual === "desligado" && Math.abs(giroOrb) < 0.01) giroOrb = 0;
    rot += giro * dtCena;
    orbRot += giroOrb * dtCena;
    pulso += ((visual === "desligado" ? 1 : visual === "ocioso" ? 0.4 : 0) - pulso) * k;
    const alvoGeral = visual === "desligado" ? 0.55 + 0.12 * Math.sin(tempo * 1.4) : 1;
    geral += (alvoGeral - geral) * k;

    // Raio da esfera = 23% do menor lado do palco.
    const escala = ((0.46 * Math.min(largura, altura)) / altura) * (tema.tamanho ?? 1);
    aoEscala?.(amp);
    gl.viewport(0, 0, largura, altura);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    const aspecto = largura / altura;
    const inc = 0.34 + Math.sin(tempo * 0.11) * 0.06;
    const onda = visual === "falando" ? -1 : visual === "escutando" ? 1 : visual === "pensando" ? -0.6 : 0.25;

    gl.useProgram(part.p);
    gl.uniform1f(part.u.uTempo, tempo);
    gl.uniform1f(part.u.uRot, rot);
    gl.uniform1f(part.u.uInc, inc);
    gl.uniform1f(part.u.uAmp, amp);
    gl.uniform1f(part.u.uOnda, onda);
    gl.uniform1f(part.u.uPulso, pulso);
    gl.uniform1f(part.u.uEscala, escala);
    gl.uniform1f(part.u.uAspecto, aspecto);
    gl.uniform1f(part.u.uDpr, dpr);
    gl.uniform1f(part.u.uGeral, geral);
    gl.uniform3f(part.u.uCor, cor[0], cor[1], cor[2]);
    gl.bindVertexArray(vaoP);
    gl.drawArrays(gl.POINTS, 0, total);

    gl.useProgram(orb.p);
    gl.uniform1f(orb.u.uTempo, tempo);
    gl.uniform1f(orb.u.uRot, rot);
    gl.uniform1f(orb.u.uInc, inc);
    gl.uniform1f(orb.u.uEscala, escala);
    gl.uniform1f(orb.u.uAspecto, aspecto);
    gl.uniform1f(orb.u.uDpr, dpr);
    gl.uniform1f(orb.u.uGeral, geral * (visual === "desligado" ? 0.7 : 1));
    gl.uniform3f(orb.u.uCor, cor[0], cor[1], cor[2]);
    gl.bindVertexArray(vaoO);
    gl.uniform1f(orb.u.uPontos, 0);
    gl.uniform1f(orb.u.uTiltX, 0);
    gl.uniform1f(orb.u.uTiltZ, 0);
    gl.uniform1f(orb.u.uCabeca, 0);
    for (const y of LATITUDES) {
      gl.uniform1f(orb.u.uAltura, y * (1 + amp * 0.04));
      gl.uniform1f(orb.u.uRaio, Math.sqrt(1 - y * y) * 1.005 * (1 + amp * 0.04));
      gl.uniform1f(orb.u.uFixo, y === 0 ? 0.16 : 0.08);
      gl.drawArrays(gl.LINE_STRIP, 0, SEG + 1);
    }
    gl.uniform1f(orb.u.uAltura, 0);
    gl.uniform1f(orb.u.uFixo, 0);
    for (const o of ORBITAS) {
      const cabeca = (((o.fase + orbRot * o.vel) % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2);
      gl.uniform1f(orb.u.uRaio, o.raio * (1 + amp * 0.05));
      gl.uniform1f(orb.u.uTiltX, o.tiltX + (visual === "pensando" ? Math.sin(tempo * 0.7 + o.fase) * 0.12 : 0));
      gl.uniform1f(orb.u.uTiltZ, o.tiltZ);
      gl.uniform1f(orb.u.uCabeca, cabeca);
      gl.uniform1f(orb.u.uPontos, 0);
      gl.drawArrays(gl.LINE_STRIP, 0, SEG + 1);
      gl.uniform1f(orb.u.uPontos, 1);
      gl.drawArrays(gl.POINTS, 0, 1);
    }
    gl.bindVertexArray(null);
  };
  pedido = requestAnimationFrame(quadro);

  return {
    parar: () => {
      vivo = false;
      cancelAnimationFrame(pedido);
      obs.disconnect();
    },
    definirVisual: (v) => {
      visual = v;
    },
    info: () => ({ rotacao: rot, cor: cor.map((c) => Math.round(c * 255)), quadros }),
  };
}
