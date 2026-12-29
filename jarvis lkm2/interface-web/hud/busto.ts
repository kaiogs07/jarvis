// Forma humanoide do Jarvis: um busto de luz que se monta a partir de um nó no peito.
// Referência: os vídeos que o usuário mandou (busto ciano em linhas, rosto âmbar, nervos
// dourados no pescoço, anéis de radar e, se pedido, montanhas de partículas dos lados).
//
// WebGL2 puro. A cena é desenhada numa textura HDR e passa por um bloom em cascata (é o
// brilho que espalha luz em volta do contorno, como no vídeo) antes do tone mapping.
//
//   anéis → montanhas (terreno 3D: malha sombreada com teste de profundidade, então a
//   montanha da frente esconde a de trás, e partículas por cima) → corpo (preenchimento que tapa o fundo e
//   acende nas bordas) → partículas do corpo → brilhos do rosto e do nó → bloom → tela
//
// Cada partícula do corpo sabe o lugar final (aAlvo) e a hora em que sai do nó (aAtraso);
// o shader faz o voo em espiral até lá. Desfazer é o mesmo voo de trás para a frente.
//
// Estado → movimento:
//   escutando: contorno estável, rosto pulsando devagar
//   falando:   rosto cresce e ondula com a voz, pescoço vibra, montanhas pulsam
//   pensando:  rosto cintila, anéis mais rápidos
//   desligado: tudo apagado, rosto quase frio

import { audio, type Visual } from "./loja";

type P = [number, number];

// Grupos de partículas do corpo (aGrupo).
const G = { CONTORNO: 0, CABECA: 1, ROSTO: 2, NERVO: 3, PEITO: 4, POEIRA: 5, ANEL: 6, NO: 9, HALO: 10, PESCOCO: 11, BRASA: 12, ATMOS: 13 };

/** Segundo da abertura em que o busto se completa: onda de choque, flash e o impacto do som. */
export const IMPACTO = 5.3;

// Geometria do busto, em unidades do mundo (y para cima).
// Silhueta em pixels do vídeo de referência (55, quadro dos 9 s): [altura, meia-largura].
// São três peças, como num corpo de verdade: a cabeça é um oval fechado (crânio redondo,
// mandíbula e queixo), as orelhas saem dela na altura dos olhos, e o pescoço nasce por trás
// da mandíbula, mais estreito que ela, e abre no trapézio e nos ombros.
const CABECA: [number, number][] = [
  [380, 0], [381, 12], [383, 21], [386, 29], [391, 38], [398, 47], [407, 55], [418, 61.5], [431, 66], [446, 69],
  [462, 70.5], [480, 71], [498, 71], [514, 70], [528, 67.5], [540, 64], [550, 59], [560, 52], [570, 43.5],
  [580, 33], [588, 22], [593, 13], [596, 6], [597, 0],
];
const ORELHA: [number, number][] = [
  [486, 70.8], [490, 73.5], [496, 76.2], [504, 77.8], [513, 77.6], [522, 75.6], [529, 72.4], [535, 68.6], [540, 65.2],
];
const ORELHA_DENTRO: [number, number][] = [[496, 72.4], [503, 74.3], [512, 74.6], [520, 73.2], [527, 70.6]];
const TRONCO: [number, number][] = [
  [566, 49.5], [580, 50], [592, 51], [604, 53], [613, 57], [620, 63], [627, 72], [634, 85], [642, 103], [650, 125],
  [660, 146], [670, 159], [680, 168], [690, 175], [700, 180], [720, 187], [760, 193], [820, 197], [900, 199],
];
const PX = 0.0036;
const mundoY = (py: number) => 0.75 - (py - 380) * PX;
const CY = 0.36; // centro da cabeça
const RY = 0.39; // meia-altura da cabeça
const QUEIXO = mundoY(597); // ponta do queixo
const PESCOCO_TOPO = mundoY(566); // onde o pescoço aparece por baixo da mandíbula
const PESCOCO_BASE = mundoY(628);
const NO: P = [0, -0.46]; // nó de luz no peito, perto da borda de baixo como no vídeo
const ROSTO: P = [0, 0.24];
const ESPIRAL: P = [0.06, 0.2]; // centro do voo de montagem
// Enquadramento como no vídeo: um close, a cabeça de 15% a 70% da altura e os ombros cortados embaixo.
const OFF = -0.29;
const ZOOM = 1.29;

const COMUM = `
const vec2 NO = vec2(0.0, ${NO[1].toFixed(3)});
const vec2 ROSTO = vec2(0.0, ${ROSTO[1].toFixed(3)});
const float CY = ${CY.toFixed(3)};
const float OFF = ${OFF.toFixed(3)};
// Quadrado sem pow: em algumas placas de Windows, pow de número negativo não é número, e o brilho espalha isso pela tela.
float quad(float x) { return x * x; }
vec4 naTela(vec2 p, float k, float aspecto, float z) { return vec4(p.x * k / aspecto, p.y * k + OFF, z, 1.0); }
`;

// ------------------------------------------------------------------ shaders do corpo

const VS = `#version 300 es
in vec3 aAlvo; in float aGrupo; in float aSemente; in float aAtraso; in float aTam; in float aExtra;
uniform float uTempo, uForm, uAmp, uCalor, uYaw, uPitch, uK, uAspecto, uPx, uVivo, uPensa, uGeral, uRespira, uImpacto, uVarre, uVarreA;
uniform vec3 uToque, uFrio, uQuente, uOuro;
uniform vec4 uMao; // mão na câmera: x, y (mundo), raio, força
out vec3 vCor; out float vA;
${COMUM}
void main(){
  vec3 p = aAlvo;
  int g = int(aGrupo + 0.5);
  float a = 1.0;
  float tam = aTam;
  float brilho = 1.0;
  vec3 cor = uFrio;
  vec3 branco = vec3(0.75, 0.93, 1.0);

  if (g == 6) {
    // Anéis de radar atrás da cabeça: nascem perto dela e se afastam apagando.
    float f = fract(uTempo * (0.025 + uPensa * 0.05) + aExtra);
    float r = 0.47 + f * 0.75;
    p = vec3(cos(aAlvo.x) * r, CY + sin(aAlvo.x) * r, 0.0);
    a = sin(3.14159 * f) * 0.35 * smoothstep(3.6, 4.8, uForm) * (1.0 + uAmp * 0.9);
    if (uImpacto > 0.0) a *= 1.0 + 3.0 * exp(-uImpacto * 1.5);
    cor = mix(uFrio, branco, 0.3);
  } else if (g == 13) {
    // Atmosfera: poeira fina e bokeh desfocado na frente de tudo, subindo devagar.
    float y = mod(aAlvo.y + 0.7 + uTempo * (0.012 + aSemente * 0.03), 1.75) - 0.7;
    p = vec3(aAlvo.x + sin(uTempo * 0.2 + aSemente * 30.0) * 0.03, y, 0.0);
    float borda = smoothstep(-0.7, -0.5, y) * (1.0 - smoothstep(0.85, 1.05, y));
    a = borda * smoothstep(4.5, 6.5, uForm) * (aExtra > 0.5 ? 0.045 : 0.3 * (0.5 + 0.5 * sin(uTempo * 2.0 + aSemente * 40.0)));
    cor = aExtra > 0.5 ? mix(uFrio, branco, 0.3) : branco;
  } else {
    // No contorno, z guarda a posição ao longo da linha (0 no alto da cabeça); -1 = sem pulso.
    float arco = -1.0;
    if (g == 0 || g == 10) { arco = p.z; p.z = 0.0; }
    float calor = 0.0;
    if (g == 1 || g == 2) {
      // A cabeça olha para o cursor: cisalhamento pela profundidade, o contorno fica parado.
      p.x += p.z * sin(uYaw);
      p.y -= p.z * sin(uPitch);
      float d = length((p.xy - ROSTO) / vec2(0.2, 0.2));
      float raio = 0.6 + 0.4 * uCalor;
      calor = (1.0 - smoothstep(raio * 0.15, raio * 1.1, d)) * uCalor;
      p.y += (0.003 + uAmp * 0.008) * sin(p.x * 34.0 + aAlvo.y * 14.0 + uTempo * (1.4 + uAmp * 9.0)) * calor;
      p.x *= 1.0 + uAmp * 0.06 * calor;
    }
    if (g == 3 || g == 11) {
      // Pescoço vibra como cordas quando ele fala.
      p.x += uAmp * 0.009 * sin(p.y * 45.0 + uTempo * 24.0 + aSemente * 3.0) * (g == 3 ? 0.4 + aExtra : 0.6);
    }
    if (g == 4) {
      vec2 dd = p.xy - NO;
      p.xy += normalize(dd + 1e-5) * uAmp * 0.007 * sin(length(dd) * 45.0 - uTempo * 12.0);
    }
    if (g == 5) {
      // Coroa: partículas subindo da cabeça como chama.
      float f = fract(uTempo * (0.05 + aSemente * 0.05) + aExtra);
      p.y += f * 0.09 * uVivo;
      p.x += sin(uTempo * 0.6 + aSemente * 20.0) * 0.008 * uVivo;
      a *= mix(1.0, sin(3.14159 * f), uVivo);
    }
    p.xy = (p.xy - NO) * uRespira + NO;

    // Mão na câmera: as partículas perto dela se afastam e acendem, como um toque no holograma.
    if (uMao.w > 0.001) {
      vec2 dm = p.xy - uMao.xy;
      float dist = length(dm);
      float k = exp(-quad(dist / uMao.z)) * uMao.w;
      p.xy += (dist > 0.0001 ? dm / dist : vec2(0.0)) * k * 0.045;
      brilho += k * 1.6;
    }

    // Toque: uma onda sai do ponto clicado e empurra as partículas.
    float dt = uTempo - uToque.z;
    if (dt > 0.0 && dt < 1.6) {
      vec2 dd = p.xy - uToque.xy;
      float dist = length(dd);
      float onda = exp(-quad((dist - dt * 0.7) / 0.035)) * (1.0 - dt / 1.6);
      p.xy += (dist > 0.0001 ? dd / dist : vec2(0.0)) * onda * 0.03;
      brilho += onda * 1.5;
    }
    // Impacto: quando o busto se completa, uma onda de choque sai do rosto.
    if (uImpacto > 0.0 && uImpacto < 2.2) {
      vec2 dd = p.xy - vec2(0.0, CY - 0.05);
      float dist = length(dd);
      float onda = exp(-quad((dist - uImpacto * 1.1) / 0.05)) * (1.0 - uImpacto / 2.2);
      p.xy += (dist > 0.0001 ? dd / dist : vec2(0.0)) * onda * 0.05;
      brilho += onda * 3.0;
    }
    // Varredura de materialização: uma faixa de luz sobe pelo corpo durante a montagem.
    brilho += uVarreA * 2.5 * exp(-quad((p.y - uVarre) / 0.02));

    // Voo: do nó, sobe pela direita, contorna por cima e se encaixa.
    if (g != 9 && g != 12 && g != 13) {
      float u = clamp((uForm - aAtraso) / 1.7, 0.0, 1.0);
      vec2 C = vec2(${ESPIRAL[0].toFixed(3)}, ${ESPIRAL[1].toFixed(3)});
      float a0 = ${Math.atan2(NO[1] - ESPIRAL[1], NO[0] - ESPIRAL[0]).toFixed(4)} + (aSemente - 0.5) * 0.4;
      float ang = a0 + u * 5.2;
      float R = ${Math.hypot(NO[1] - ESPIRAL[1], NO[0] - ESPIRAL[0]).toFixed(4)} + (0.22 + (aSemente - 0.5) * 0.25) * sin(u * 3.14159);
      vec2 sp = C + R * vec2(cos(ang), sin(ang));
      float m = smoothstep(0.45, 1.0, u);
      p.xy = mix(sp, p.xy, m);
      a *= smoothstep(0.0, 0.03, u);
      brilho += (1.0 - m) * 0.8;
      if (m < 1.0 && aSemente > 0.75) cor = mix(cor, uQuente, 1.0 - m);
    }

    vec3 quente = mix(uQuente, vec3(1.0, 0.72, 0.3), smoothstep(0.7, 1.0, calor));
    if (g == 0) {
      cor = mix(uFrio, branco, aExtra > 0.5 ? 0.15 : 0.55);
      a *= aExtra > 0.5 ? 0.35 : 1.0;
      // Energia correndo pelo contorno, do peito para o alto da cabeça.
      if (arco >= 0.0) brilho += 2.4 * uVivo * smoothstep(0.9, 1.0, fract(arco * 1.6 + uTempo * 0.22));
    } else if (g == 10) {
      a *= 0.1;
      if (arco >= 0.0) brilho += 3.0 * uVivo * smoothstep(0.88, 1.0, fract(arco * 1.6 + uTempo * 0.22));
    } else if (g == 1) {
      float borda = pow(aExtra, 4.0);
      cor = mix(mix(uFrio, branco, borda * 0.6), quente, calor);
      a *= (0.28 + 0.8 * borda) * (1.0 - calor) + calor * 1.0;
      // De tempos em tempos uma linha de leitura desce pela cabeça (contínua quando ele pensa).
      float ys = 0.82 - fract(uTempo / mix(7.0, 1.4, uPensa)) * 0.95;
      brilho += (0.9 + uPensa) * uVivo * exp(-quad((p.y - ys) / 0.012));
    } else if (g == 2) {
      cor = quente;
      a *= (0.04 + 0.3 * calor) * (0.4 + aExtra * 0.4);
    } else if (g == 3) {
      cor = uOuro;
      a *= 0.55 + uAmp * 0.6 * (0.5 + 0.5 * sin(aExtra * 30.0 - uTempo * 14.0));
      brilho += 2.2 * uVivo * smoothstep(0.86, 1.0, fract(aExtra * 1.3 - uTempo * (0.45 + uAmp * 0.8)));
    } else if (g == 11) {
      a *= 0.3;
    } else if (g == 4) {
      a *= 0.32 * (1.0 - aExtra * 0.5);
      brilho += 0.7 * uVivo * pow(clamp(0.5 + 0.5 * sin(length(p.xy - NO) * 22.0 - uTempo * 2.2), 0.0, 1.0), 10.0);
    } else if (g == 5) {
      cor = mix(uFrio, branco, 0.25 + aSemente * 0.4);
      a *= 0.35 + aSemente * 0.5;
    } else if (g == 9) {
      // O nó: sozinho no começo, depois menor, pulsando.
      cor = vec3(0.55, 0.85, 1.0);
      tam *= mix(1.0, 0.45, uVivo) * (1.0 + 0.25 * sin(uTempo * 3.0) + uAmp * 0.4);
      a *= 1.6 * smoothstep(0.0, 0.35, uForm);
    } else if (g == 12) {
      // Brasa em volta do nó: faísca que cintila.
      cor = mix(uFrio, branco, 0.4);
      a *= (0.5 + 0.5 * sin(uTempo * (3.0 + aSemente * 4.0) + aSemente * 50.0)) * smoothstep(0.0, 0.6, uForm) * 1.2;
    }
  }
  a *= uGeral;
  gl_Position = naTela(p.xy, uK, uAspecto, 0.0);
  gl_PointSize = tam * uPx;
  vCor = cor * brilho;
  vA = a;
}`;

const FS = `#version 300 es
precision highp float;
in vec3 vCor; in float vA; out vec4 o;
void main(){
  vec2 d = gl_PointCoord - 0.5; float r = length(d); if (r > 0.5) discard;
  float a = exp(-r * r * 14.0) * vA;
  o = vec4(vCor * a, a);
}`;

// Plano: o preenchimento do corpo (tapa o fundo e acende nas bordas) e os brilhos suaves.
const VS_PLANO = `#version 300 es
in vec3 aP;
uniform float uK, uAspecto, uModo, uRespira;
uniform vec2 uCentro, uRaio;
out vec2 vL; out float vS;
${COMUM}
void main(){
  vec2 p = uModo < 0.5 ? aP.xy : uCentro + aP.xy * uRaio;
  vL = aP.xy;
  vS = aP.z;
  p = (p - NO) * uRespira + NO;
  gl_Position = naTela(p, uK, uAspecto, 0.0);
}`;

const FS_PLANO = `#version 300 es
precision highp float;
in vec2 vL; in float vS; uniform float uModo, uA; uniform vec3 uCor; out vec4 o;
void main(){
  if (uModo < 0.5) {
    // Corpo: escuro no meio, azul nas bordas (o brilho que a luz do contorno deixa dentro).
    float s = abs(vS);
    vec3 c = uCor * (0.01 + 0.16 * pow(s, 9.0));
    o = vec4(c * uA, uA);
    return;
  }
  float a = exp(-dot(vL, vL) * 3.2) * uA;
  o = vec4(uCor * a, a);
}`;

// ------------------------------------------------------------------ shaders do terreno

const VS_TERRA = `#version 300 es
in vec4 aT;  // u com sinal do lado, v (0 fundo .. 1 frente), altura 0..1, tipo
in vec2 aB;  // semente, brilho
uniform float uTempo, uForm, uAmp, uK, uAspecto, uBorda, uCenario, uPx, uGeral, uModo;
out vec3 vCor; out float vA;
${COMUM}
void main(){
  float u = abs(aT.x);
  float lado = aT.x < 0.0 ? -1.0 : 1.0;
  float v = aT.y;
  float tipo = aT.w;
  float base = mix(-0.02, -0.66, v);
  float alt = mix(0.4, 0.7, v);
  float x0 = 0.0;
  float ini = 4.2 + (1.0 - u) * 0.9 + (1.0 - v) * 0.5;
  float sobe = smoothstep(ini, ini + 1.3, uForm) * uCenario;
  float pulso = 1.0 + uAmp * 0.32 * (0.5 + 0.5 * sin(u * 11.0 + uTempo * 5.0 + v * 6.0)) + 0.02 * sin(u * 7.0 + uTempo * 0.7 + v * 9.0);
  // Surgem de baixo da tela e afundam de volta quando o cenário fica limpo.
  float y = base + aT.z * alt * sobe * pulso - (1.0 - sobe) * 0.9;
  float x = lado * (x0 + u * (uBorda - x0));
  // A fileira da frente fica mais perto: profundidade menor.
  float z = 0.92 - v * 0.9 - (uModo > 0.5 ? 0.004 : 0.0);
  gl_Position = naTela(vec2(x, y), uK, uAspecto, z);
  float cint = 0.65 + 0.35 * sin(uTempo * (1.5 + aB.x * 3.0) + aB.x * 60.0);
  float b = aB.y;
  if (tipo > 3.5) {
    vCor = mix(vec3(0.0, 0.003, 0.012), vec3(0.015, 0.08, 0.3), quad(aB.y)) * sobe;
  } else if (tipo > 2.5) {
    vCor = mix(vec3(1.0, 0.5, 0.12), vec3(1.0, 0.85, 0.5), b);
  } else {
    vCor = mix(vec3(0.08, 0.28, 1.0), vec3(0.62, 0.9, 1.0), b * b);
  }
  float fundo = smoothstep(-0.75, -0.55, y);
  vA = sobe * cint * (0.12 + 1.5 * b) * (0.9 + uAmp * 0.7) * fundo * uGeral * mix(0.55, 1.0, v);
  gl_PointSize = (1.2 + b * 1.6 + (tipo > 2.5 ? 0.6 : 0.0)) * mix(0.75, 1.25, v) * uPx;
}`;

const FS_TERRA = `#version 300 es
precision highp float;
in vec3 vCor; in float vA; uniform float uModo; out vec4 o;
void main(){
  if (uModo < 0.5) { o = vec4(vCor, 1.0); return; }
  vec2 d = gl_PointCoord - 0.5; float r = length(d); if (r > 0.5) discard;
  float a = exp(-r * r * 14.0) * vA;
  o = vec4(vCor * a, a);
}`;

// ------------------------------------------------------------------ shaders do bloom

const VS_TELA = `#version 300 es
out vec2 vUv;
void main(){
  vec2 p = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
  vUv = p * 0.5 + 0.5;
  gl_Position = vec4(p, 0.0, 1.0);
}`;

// Um ponto que não é número (ou é infinito) viraria um clarão na tela inteira ao descer pela cascata: aqui ele se apaga.
const SAO = `vec3 sao(vec3 c) {
  return vec3(c.r >= 0.0 && c.r < 60000.0 ? c.r : 0.0, c.g >= 0.0 && c.g < 60000.0 ? c.g : 0.0, c.b >= 0.0 && c.b < 60000.0 ? c.b : 0.0);
}`;

const FS_DESCE = `#version 300 es
precision highp float;
in vec2 vUv; uniform sampler2D uTex; uniform vec2 uTexel; out vec4 o;
${SAO}
void main(){
  vec3 c = sao(texture(uTex, vUv).rgb) * 0.5;
  c += sao(texture(uTex, vUv + uTexel * vec2(-1.0, -1.0)).rgb) * 0.125;
  c += sao(texture(uTex, vUv + uTexel * vec2(1.0, -1.0)).rgb) * 0.125;
  c += sao(texture(uTex, vUv + uTexel * vec2(-1.0, 1.0)).rgb) * 0.125;
  c += sao(texture(uTex, vUv + uTexel * vec2(1.0, 1.0)).rgb) * 0.125;
  o = vec4(c, 1.0);
}`;

const FS_SOBE = `#version 300 es
precision highp float;
in vec2 vUv; uniform sampler2D uTex; uniform vec2 uTexel; out vec4 o;
void main(){
  vec2 t = uTexel;
  vec3 c = texture(uTex, vUv).rgb * 4.0;
  c += (texture(uTex, vUv + vec2(t.x, 0.0)).rgb + texture(uTex, vUv - vec2(t.x, 0.0)).rgb
      + texture(uTex, vUv + vec2(0.0, t.y)).rgb + texture(uTex, vUv - vec2(0.0, t.y)).rgb) * 2.0;
  c += texture(uTex, vUv + t).rgb + texture(uTex, vUv - t).rgb
     + texture(uTex, vUv + vec2(t.x, -t.y)).rgb + texture(uTex, vUv + vec2(-t.x, t.y)).rgb;
  o = vec4(c / 16.0, 1.0);
}`;

const FS_FINAL = `#version 300 es
precision highp float;
in vec2 vUv; uniform sampler2D uCena, uBrilho, uRaio; uniform float uForca, uExpo, uRaios, uTempo; uniform vec2 uLuz; out vec4 o;
${SAO}
float ruido(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
void main(){
  vec2 q = vUv - 0.5;
  // Aberração cromática leve nas bordas, como uma lente.
  vec2 ca = q * 0.004;
  vec3 c = sao(vec3(texture(uCena, vUv + ca).r, texture(uCena, vUv).g, texture(uCena, vUv - ca).b));
  c += texture(uBrilho, vUv).rgb * uForca;
  // Raios de luz: o brilho arrastado na direção da cabeça.
  vec2 d = (vUv - uLuz) / 32.0;
  vec2 uv = vUv;
  float peso = 1.0;
  vec3 r = vec3(0.0);
  for (int i = 0; i < 32; i++) { uv -= d; r += texture(uRaio, uv).rgb * peso; peso *= 0.94; }
  c += r / 32.0 * uRaios;
  c = vec3(1.0) - exp(-c * uExpo);
  c *= 1.0 - dot(q, q) * 0.6;
  c += (ruido(vUv * 1000.0 + fract(uTempo) * 100.0) - 0.5) * 0.016;
  o = vec4(pow(max(c, vec3(0.0)), vec3(0.95)), 1.0);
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

// ------------------------------------------------------------------ geometria

function aleatorio(semente: number) {
  let s = semente >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Ruído de valor em 2D (suave), 0..1. */
function ruido2(semente: number) {
  const r = aleatorio(semente);
  const N = 256;
  const tab = Float32Array.from({ length: N * N }, r);
  const em = (i: number, j: number) => tab[(((j % N) + N) % N) * N + (((i % N) + N) % N)];
  return (x: number, y: number) => {
    const i = Math.floor(x);
    const j = Math.floor(y);
    const fx = x - i;
    const fy = y - j;
    const sx = fx * fx * (3 - 2 * fx);
    const sy = fy * fy * (3 - 2 * fy);
    const a = em(i, j) + (em(i + 1, j) - em(i, j)) * sx;
    const b = em(i, j + 1) + (em(i + 1, j + 1) - em(i, j + 1)) * sx;
    return a + (b - a) * sy;
  };
}

/** Lado direito de uma peça da silhueta, suavizado (Catmull-Rom). O y só desce. */
function contorno(perfil: [number, number][]): P[] {
  const c = perfil.map(([py, meia]) => [meia * PX, mundoY(py)] as P);
  const pts: P[] = [c[0]];
  for (let i = 0; i < c.length - 1; i++) {
    const p0 = c[Math.max(0, i - 1)];
    const p1 = c[i];
    const p2 = c[i + 1];
    const p3 = c[Math.min(c.length - 1, i + 2)];
    for (let j = 1; j <= 12; j++) {
      const t = j / 12;
      const t2 = t * t;
      const t3 = t2 * t;
      const em = (k: 0 | 1) =>
        0.5 * (2 * p1[k] + (p2[k] - p0[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2 + (3 * p1[k] - p0[k] - 3 * p2[k] + p3[k]) * t3);
      const y = Math.min(em(1), pts[pts.length - 1][1] - 1e-5);
      pts.push([Math.max(0, em(0)), y]);
    }
  }
  return pts;
}

/** Pontos igualmente espaçados ao longo de uma linha, com a normal para fora. */
function amostrar(pts: P[], passo: number) {
  const saida: { p: P; n: P }[] = [];
  let resto = 0;
  for (let i = 1; i < pts.length; i++) {
    const [ax, ay] = pts[i - 1];
    const [bx, by] = pts[i];
    const l = Math.hypot(bx - ax, by - ay);
    if (l === 0) continue;
    const n: P = [-(by - ay) / l, (bx - ax) / l];
    let d = resto;
    while (d < l) {
      const t = d / l;
      saida.push({ p: [ax + (bx - ax) * t, ay + (by - ay) * t], n });
      d += passo;
    }
    resto = d - l;
  }
  return saida;
}

/** Meia-largura da peça na altura y; 0 fora dela. */
function largura(pts: P[], y: number) {
  if (y >= pts[0][1] || y < pts[pts.length - 1][1]) return 0;
  for (let i = 1; i < pts.length; i++) {
    const [ax, ay] = pts[i - 1];
    const [bx, by] = pts[i];
    if (y <= ay && y >= by) return by === ay ? bx : ax + ((bx - ax) * (y - ay)) / (by - ay);
  }
  return pts[pts.length - 1][0];
}

function profundidade(cabeca: P[], x: number, y: number) {
  const v = (y - CY) / RY;
  const w = Math.max(largura(cabeca, y), 1e-3);
  const s = x / w;
  // Alturas do rosto tiradas do mesmo quadro: sobrancelha 480 px, olhos 495, nariz 530, boca 565.
  let z = 0.21 * Math.sqrt(Math.max(0, 1 - s * s)) * Math.sqrt(Math.max(0, 1 - v * v * 0.85));
  z += 0.05 * Math.exp(-(x * x) / 0.0012 - (y - mundoY(525)) ** 2 / 0.005); // nariz
  z += 0.02 * Math.exp(-((y - mundoY(480)) ** 2) / 0.0008) * Math.max(0, 1 - s * s * 1.6); // sobrancelha
  z += 0.014 * Math.exp(-(x * x) / 0.007 - (y - mundoY(565)) ** 2 / 0.0009); // lábios
  const olho = (lado: number) => Math.exp(-((x - lado * 0.09) ** 2 + (y - mundoY(495)) ** 2) / 0.0015);
  z -= 0.022 * (olho(1) + olho(-1));
  z += 0.015 * Math.exp(-((y - QUEIXO - 0.03) ** 2) / 0.0008) * Math.max(0, 1 - s * s); // queixo
  return z;
}

type Particula = [number, number, number, number, number, number, number, number]; // x y z grupo semente atraso tam extra

function montarCorpo() {
  const r = aleatorio(54_55);
  const cabeca = contorno(CABECA);
  const orelha = contorno(ORELHA);
  const orelhaDentro = contorno(ORELHA_DENTRO);
  const tronco = contorno(TRONCO);
  const silhueta = (y: number) => Math.max(largura(cabeca, y), largura(orelha, y), largura(tronco, y));
  const fundo: Particula[] = [];
  const corpo: Particula[] = [];
  const pc = (x: number, y: number, z: number, g: number, atraso: number, tam: number, extra: number) =>
    corpo.push([x, y, z, g, r(), atraso, tam, extra]);

  // Contorno brilhante (e uma segunda linha mais fraca por dentro) e o halo largo.
  // Arco (para os pulsos de energia): o tronco vai de 1 (embaixo) a 0,5 (pescoço) e a cabeça
  // de 0,5 (queixo) a 0 (alto da cabeça); as orelhas não pulsam.
  const bordaCabeca = amostrar(cabeca, 0.0014).map((b, i, l) => ({ ...b, arco: (0.5 * i) / l.length }));
  const bordaTronco = amostrar(tronco, 0.0014).map((b, i, l) => ({ ...b, arco: 0.5 + (0.5 * i) / l.length }));
  const bordaOrelha = amostrar(orelha, 0.0014).map((b) => ({ ...b, arco: -1 }));
  const borda = [...bordaCabeca, ...bordaTronco, ...bordaOrelha];
  borda.forEach(({ p, n, arco }) => {
    for (const lado of [1, -1]) {
      const j = (r() - 0.5) * 0.005;
      pc(lado * (p[0] + n[0] * j), p[1] + n[1] * j, arco, G.CONTORNO, 0.25 + r() * 1.9, 2.4 + r() * 1.4, 0);
      if (r() < 0.7) {
        const d = 0.005 + r() * 0.03;
        pc(lado * (p[0] - n[0] * d), p[1] - n[1] * d, arco, G.CONTORNO, 0.4 + r() * 1.9, 1.3 + r() * 0.9, 1);
      }
    }
  });
  // Dobra de dentro da orelha, mais fraca.
  for (const { p } of amostrar(orelhaDentro, 0.0016)) {
    for (const lado of [1, -1]) pc(lado * p[0], p[1], -1, G.CONTORNO, 0.6 + r() * 1.9, 1.4 + r() * 0.8, 1);
  }
  borda.forEach(({ p, n, arco }, i) => {
    if (i % 3) return;
    for (const lado of [1, -1]) {
      const d = (r() + r() - 1) * 0.03;
      pc(lado * (p[0] + n[0] * d), p[1] + n[1] * d, arco, G.HALO, 0.5 + r() * 1.9, 12 + r() * 9, 0);
    }
  });

  // Cabeça: linhas horizontais que seguem o relevo do rosto. As alturas seguem a latitude de uma
  // esfera, então as linhas se apertam no alto da cabeça e no queixo, como no vídeo.
  const LINHAS = 34;
  const lat0 = Math.asin(Math.max(-1, (QUEIXO + 0.008 - CY) / RY));
  const lat1 = Math.asin(Math.min(1, (0.745 - CY) / RY));
  for (let k = 0; k <= LINHAS; k++) {
    const y = CY + RY * Math.sin(lat0 + ((lat1 - lat0) * k) / LINHAS);
    const w = largura(cabeca, y) * 0.985;
    const n = Math.max(6, Math.ceil((2 * w) / 0.0024));
    for (let i = 0; i <= n; i++) {
      const s = -1 + (2 * i) / n;
      const x = s * w;
      pc(x, y, profundidade(cabeca, x, y), G.CABECA, 0.8 + r() * 1.7, 1.5 + r() * 0.5, Math.abs(s));
    }
  }

  // Núcleo do rosto: uma nuvem âmbar leve por trás das linhas.
  for (let i = 0; i < 700; i++) {
    const x = ROSTO[0] + (r() + r() + r() - 1.5) * 0.15;
    const y = ROSTO[1] + (r() + r() + r() - 1.5) * 0.15;
    if (Math.abs(x) > largura(cabeca, y) * 0.8) continue;
    pc(x, y, profundidade(cabeca, x, y) + 0.01, G.ROSTO, 1.4 + r() * 1.6, 1.2 + r() * 1.4, r());
  }

  // Nervos dourados: do nó no peito sobem pelo pescoço até o queixo, ramificando como raio.
  const lim = (y: number) => (y > PESCOCO_BASE ? Math.max(largura(tronco, y), largura(cabeca, y)) * 0.75 : 0.5);
  const nervo = (x0: number, y0: number, x1: number, y1: number, passos: number, atraso: number, nivel: number) => {
    let desvio = 0;
    for (let i = 0; i <= passos; i++) {
      const t = i / passos;
      const y = y0 + (y1 - y0) * t;
      desvio += (r() - 0.5) * 0.006;
      desvio *= 0.94;
      let x = x0 + (x1 - x0) * t + desvio + Math.sin(y * 70 + x0 * 90) * 0.003 * nivel;
      if (Math.abs(x) > lim(y)) x = Math.sign(x) * lim(y);
      pc(x, y, 0, G.NERVO, atraso + t * 0.9 + r() * 0.2, (nivel > 0 ? 1.3 : 1.0) + r() * 0.6, t);
      if (r() < 0.15) pc(x + (r() - 0.5) * 0.004, y, 0, G.NERVO, atraso + t * 0.9 + r() * 0.2, 1.0 + r() * 0.6, t);
      if (nivel > 0 && i > passos * 0.15 && i < passos * 0.9 && r() < 0.016) {
        const lado = r() < 0.5 ? -1 : 1;
        const len = 0.03 + r() * 0.06 * nivel;
        nervo(x, y, x + lado * len * (0.4 + r() * 0.5), y + len, 24 + Math.round(len * 300), atraso + t * 0.9, nivel - 1);
      }
    }
  };
  // Troncos: juntos no peito, se abrindo no pescoço até o queixo.
  for (let k = 0; k < 4; k++) {
    const x1 = (k - 1.5) * 0.05 + (r() - 0.5) * 0.02;
    nervo((k - 1.5) * 0.006, NO[1] + 0.01, x1, QUEIXO + 0.01 + r() * 0.06, 240, 2.0, 2);
  }
  // Raízes abaixo do nó.
  for (let k = 0; k < 4; k++) {
    const lado = k % 2 ? -1 : 1;
    nervo(0, NO[1], lado * (0.04 + r() * 0.1), NO[1] - 0.06 - r() * 0.08, 40, 2.2, 0);
  }

  // Linhas do pescoço: cópias do contorno do pescoço, para dentro.
  for (let j = 0; j < 7; j++) {
    const f = 0.3 + j * 0.1;
    for (let y = PESCOCO_BASE - 0.02; y <= PESCOCO_TOPO; y += 0.002) {
      const x = largura(tronco, y) * f;
      if (x < largura(cabeca, y)) continue; // atrás do rosto
      for (const lado of [1, -1]) pc(lado * x, y, 0, G.PESCOCO, 2.0 + r() * 1.2, 1.2 + r() * 0.6, 0);
    }
  }

  // Peito e ombros: arcos encaixados que repetem o contorno e convergem para o nó.
  const O: P = [0, NO[1] - 0.1];
  const ombro = amostrar(tronco, 0.0025);
  for (let k = 1; k <= 17; k++) {
    const f = 1 - k * 0.054;
    for (const { p } of ombro) {
      const qx = p[0] * f;
      const qy = O[1] + (p[1] - O[1]) * f;
      if (qy < -0.75 || qx < 0.008) continue;
      if (qx < largura(cabeca, qy)) continue; // atrás do rosto
      for (const lado of [1, -1]) pc(lado * qx, qy, 0, G.PEITO, 2.0 + (k / 17) * 1.6 + r() * 0.3, 1.2 + r() * 0.5, k / 17);
    }
  }

  // Coroa sobre a cabeça e poeira solta em volta dos ombros.
  const alto = bordaCabeca.filter(({ p }) => p[1] > CY);
  for (let i = 0; i < 4200; i++) {
    const { p, n } = alto[Math.floor(r() * alto.length)];
    const lado = r() < 0.5 ? -1 : 1;
    const d = -Math.log(1 - r() * 0.999) * 0.03 + 0.004;
    const sobe = Math.pow(r(), 2.2) * 0.14 * Math.max(0, (p[1] - CY) / (0.75 - CY));
    pc(lado * (p[0] + n[0] * d), p[1] + n[1] * d + sobe, 0, G.POEIRA, 2.4 + r() * 2, 1.0 + r() * 1.8, r());
  }
  const baixo = bordaTronco.filter(({ p }) => p[1] > -0.7);
  for (let i = 0; i < 1500; i++) {
    const { p, n } = baixo[Math.floor(r() * baixo.length)];
    const lado = r() < 0.5 ? -1 : 1;
    const d = -Math.log(1 - r() * 0.999) * 0.02 + 0.004;
    pc(lado * (p[0] + n[0] * d), p[1] + n[1] * d, 0, G.POEIRA, 2.8 + r() * 2, 0.9 + r() * 1.2, r());
  }

  // Atmosfera: poeira fina e alguns círculos grandes desfocados, na frente de tudo.
  for (let i = 0; i < 520; i++) pc((r() * 2 - 1) * 1.7, r() * 1.75 - 0.7, 0, G.ATMOS, 0, 1.0 + r() * 1.6, 0);
  for (let i = 0; i < 40; i++) pc((r() * 2 - 1) * 1.7, r() * 1.75 - 0.7, 0, G.ATMOS, 0, 26 + r() * 34, 1);

  // O nó e a brasa em volta dele.
  pc(NO[0], NO[1], 0, G.NO, 0, 24, 0);
  for (let i = 0; i < 260; i++) {
    const a = r() * Math.PI * 2;
    const d = Math.pow(r(), 1.5) * 0.045;
    pc(NO[0] + Math.cos(a) * d, NO[1] + Math.sin(a) * d * 0.8, 0, G.BRASA, 0, 1.2 + r() * 1.8, 0);
  }

  // Anéis.
  for (let k = 0; k < 8; k++) {
    for (let i = 0; i < 420; i++) {
      if (i % 3 === 2) continue;
      fundo.push([(i / 420) * Math.PI * 2, 0, 0, G.ANEL, r(), 0, 1.3 + r() * 0.5, k / 8]);
    }
  }

  // Preenchimento do corpo: tira de triângulos com x, y e a posição na largura (-1..1).
  const mascara: number[] = [];
  for (let y = 0.75; y >= -1.15; y -= 0.006) {
    const w = silhueta(y) * 0.995;
    mascara.push(-w, y, -1, w, y, 1);
  }
  return { fundo, corpo, mascara: new Float32Array(mascara) };
}

/** Terreno das montanhas: um campo de alturas iluminado. Fatias (com preenchimento escuro que
 * esconde o que está atrás) desenham as cristas; pontos espalhados na superfície fazem o volume,
 * claros nas encostas viradas para o busto e escuros na sombra; veios dourados correm nos vales. */
function montarTerreno() {
  const r = aleatorio(5455);
  const n1 = ruido2(11);
  const n2 = ruido2(23);
  const altura = (u: number, v: number, lado: number) => {
    const ox = lado > 0 ? 37.1 : 0;
    let h = 0;
    let amp = 1;
    let freq = 1;
    let tot = 0;
    for (let o = 0; o < 4; o++) {
      const n = n1(u * 1.7 * freq + ox + o * 13.7, v * 1.4 * freq + o * 7.3);
      const crista = 1 - Math.abs(2 * n - 1);
      h += amp * crista * crista;
      tot += amp;
      amp *= 0.45;
      freq *= 2.1;
    }
    // Maciços: um ruído largo decide onde há montanha alta e onde há vale.
    const macico = n1(u * 1.2 + ox + 91.3, v * 0.8 + 17.1);
    const m = Math.min(1, Math.max(0, (macico - 0.2) / 0.55));
    // Baixas perto do busto, picos no meio de cada lado, um pouco mais baixas na borda.
    const e = Math.min(1, Math.max(0, (u - 0.12) / 0.3));
    const env = e * e * (3 - 2 * e) * (0.55 + 0.45 * Math.min(1, u / 0.45)) * (1 - 0.3 * Math.max(0, (u - 0.7) / 0.3));
    return (0.12 + 0.88 * m * m * (3 - 2 * m)) * Math.pow(h / tot, 1.45) * 1.7 * env;
  };
  // Luz vinda do busto (do centro, de cima e da frente): encosta virada para ele acende.
  const L = [-0.62, 0.62, 0.48];
  const luz = (u: number, v: number, lado: number) => {
    const e = 0.004;
    const hu = (altura(u + e, v, lado) - altura(u - e, v, lado)) / (2 * e);
    const hv = (altura(u, v + e, lado) - altura(u, v - e, lado)) / (2 * e);
    const nx = -hu * 0.26;
    const nz = hv * 0.42;
    const n = Math.hypot(nx, 1, nz);
    return Math.max(0, (nx * L[0] + L[1] + nz * L[2]) / n);
  };
  // Veios: linhas de nível de um segundo ruído, girado para correrem na diagonal das encostas.
  const veio = (u: number, v: number, lado: number) => {
    const a = u * 4.2 + v * 2.6 + (lado > 0 ? 50 : 0);
    const b = v * 3.0 - u * 1.8;
    return Math.abs(n2(a, b) * 0.7 + n2(a * 2.3 + 7, b * 2.3 + 3) * 0.3 - 0.5);
  };

  const pontos: number[] = [];
  const malha: number[] = [];
  const indices: number[] = [];
  const ponto = (u: number, v: number, h: number, tipo: number, brilho: number) => pontos.push(u, v, h, tipo, r(), brilho);
  const FATIAS = 30;
  const NU = 560;
  for (const lado of [1, -1]) {
    for (let j = 0; j < FATIAS; j++) {
      const v = j / (FATIAS - 1);
      const dv = 1 / (FATIAS - 1);
      // Crista da fatia: clara onde ela aparece acima da fatia da frente e onde pega luz.
      for (let i = 0; i < NU; i++) {
        const u = Math.min(1, (i + r()) / NU);
        const h = altura(u, v, lado);
        if (h < 0.015) continue;
        const frente = v < 1 ? altura(u, v + dv, lado) : 0;
        const crista = Math.min(1, Math.max(0, (h - frente) * 7));
        const b = Math.min(1, 0.04 + 0.55 * crista * (0.4 + 0.6 * luz(u, v, lado)) + 0.15 * h);
        ponto(lado * u, v, h + (r() - 0.5) * 0.003, 2, b);
      }
    }
    // Malha sólida: a encosta iluminada fica azul, a sombra quase preta; grava profundidade.
    const NUM = 200;
    const NVM = 80;
    const ini = malha.length / 6;
    for (let j = 0; j <= NVM; j++) {
      for (let i = 0; i <= NUM; i++) {
        const u = i / NUM;
        const v = j / NVM;
        malha.push(lado * u, v, altura(u, v, lado), 4, 0, luz(u, v, lado));
      }
    }
    for (let j = 0; j < NVM; j++) {
      for (let i = 0; i < NUM; i++) {
        const a = ini + j * (NUM + 1) + i;
        const c = a + NUM + 1;
        indices.push(a, c, a + 1, a + 1, c, c + 1);
      }
    }
    // Superfície: pontos sorteados, brilho pela luz. É o que dá corpo às encostas.
    for (let i = 0; i < 70000; i++) {
      const u = r();
      const v = r();
      const h = altura(u, v, lado);
      if (h < 0.02) continue;
      const l = luz(u, v, lado);
      const b = Math.min(1, 0.03 + 0.95 * Math.pow(l, 2.5) * (0.55 + 0.45 * h) + (r() < 0.025 ? 0.6 : 0));
      if (b < 0.06 && r() < 0.6) continue;
      ponto(lado * u, v, h, 2, b);
    }
    // Veios dourados: pontos sorteados que caem na linha de nível, nas encostas.
    let feitos = 0;
    for (let i = 0; i < 500000 && feitos < 10000; i++) {
      const u = r();
      const v = r();
      if (veio(u, v, lado) > 0.006) continue;
      const h = altura(u, v, lado);
      if (h < 0.08) continue;
      ponto(lado * u, v, h, 3, 0.45 + r() * 0.55);
      feitos++;
    }
  }
  return { pontos: new Float32Array(pontos), malha: new Float32Array(malha), indices: new Uint32Array(indices) };
}

// ------------------------------------------------------------------ alvos de desenho

type Alvo = { fb: WebGLFramebuffer; tex: WebGLTexture; w: number; h: number; prof?: WebGLRenderbuffer };

function criarAlvo(gl: WebGL2RenderingContext, w: number, h: number, flutuante: boolean, profundidade: boolean): Alvo | null {
  const tex = gl.createTexture()!;
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, flutuante ? gl.RGBA16F : gl.RGBA8, w, h, 0, gl.RGBA, flutuante ? gl.HALF_FLOAT : gl.UNSIGNED_BYTE, null);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  const fb = gl.createFramebuffer()!;
  gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
  let prof: WebGLRenderbuffer | undefined;
  if (profundidade) {
    prof = gl.createRenderbuffer()!;
    gl.bindRenderbuffer(gl.RENDERBUFFER, prof);
    gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, w, h);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, prof);
  }
  const ok = gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE;
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  if (!ok) {
    gl.deleteFramebuffer(fb);
    gl.deleteTexture(tex);
    if (prof) gl.deleteRenderbuffer(prof);
    return null;
  }
  return { fb, tex, w, h, prof };
}

function apagarAlvo(gl: WebGL2RenderingContext, a: Alvo) {
  gl.deleteFramebuffer(a.fb);
  gl.deleteTexture(a.tex);
  if (a.prof) gl.deleteRenderbuffer(a.prof);
}

// ------------------------------------------------------------------ controle

export type Humanoide = {
  parar: () => void;
  definirVisual: (v: Visual) => void;
  definirCenario: (montanhas: boolean) => void;
  /** Posição do cursor em 0..1 da tela: a cabeça olha para ele. */
  olhar: (x: number, y: number) => void;
  /** Clique em 0..1 da tela: uma onda sai dali. */
  tocar: (x: number, y: number) => void;
  /** Mão vista pela câmera (0..1 da tela) ou null quando sumiu. A cabeça olha para ela. */
  mao: (m: { x: number; y: number; gesto: string } | null) => void;
  /** Desfaz o busto de volta ao nó e chama `pronto` no fim. */
  desfazer: (pronto: () => void) => void;
  formar: () => void;
  info: () => { forma: number; quadros: number; particulas: number; visual: Visual; cenario: number; hdr: boolean };
};

const CALOR: Record<Visual, number> = { escutando: 0.85, falando: 0.95, pensando: 0.8, desligado: 0.22, ocioso: 0.65 };

export function criarHumanoide(canvas: HTMLCanvasElement, montanhas = true): Humanoide | null {
  const gl = canvas.getContext("webgl2", { alpha: false, antialias: false, depth: false, powerPreference: "high-performance" });
  if (!gl) return null;
  const hdr = !!gl.getExtension("EXT_color_buffer_float");
  const prog = compilar(gl, VS, FS);
  const plano = compilar(gl, VS_PLANO, FS_PLANO);
  const terra = compilar(gl, VS_TERRA, FS_TERRA);
  const desce = compilar(gl, VS_TELA, FS_DESCE);
  const sobe = compilar(gl, VS_TELA, FS_SOBE);
  const final = compilar(gl, VS_TELA, FS_FINAL);

  const { fundo, corpo, mascara } = montarCorpo();
  const terreno = montarTerreno();
  const total = fundo.length + corpo.length;
  const dados = new Float32Array(total * 8);
  [...fundo, ...corpo].forEach((p, i) => dados.set(p, i * 8));

  // Corpo
  const vaoP = gl.createVertexArray()!;
  gl.bindVertexArray(vaoP);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, dados, gl.STATIC_DRAW);
  const atributo = (p: WebGLProgram, nome: string, n: number, passo: number, desloc: number) => {
    const l = gl.getAttribLocation(p, nome);
    if (l < 0) return;
    gl.enableVertexAttribArray(l);
    gl.vertexAttribPointer(l, n, gl.FLOAT, false, passo * 4, desloc * 4);
  };
  atributo(prog.p, "aAlvo", 3, 8, 0);
  atributo(prog.p, "aGrupo", 1, 8, 3);
  atributo(prog.p, "aSemente", 1, 8, 4);
  atributo(prog.p, "aAtraso", 1, 8, 5);
  atributo(prog.p, "aTam", 1, 8, 6);
  atributo(prog.p, "aExtra", 1, 8, 7);

  // Preenchimento do corpo e quadrado dos brilhos
  const vaoM = gl.createVertexArray()!;
  gl.bindVertexArray(vaoM);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, mascara, gl.STATIC_DRAW);
  atributo(plano.p, "aP", 3, 3, 0);
  const vaoQ = gl.createVertexArray()!;
  gl.bindVertexArray(vaoQ);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 0, 1, -1, 0, -1, 1, 0, 1, 1, 0]), gl.STATIC_DRAW);
  atributo(plano.p, "aP", 3, 3, 0);

  // Terreno: pontos e preenchimento usam o mesmo formato (aT vec4 + aB vec2).
  const vaoTP = gl.createVertexArray()!;
  gl.bindVertexArray(vaoTP);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, terreno.pontos, gl.STATIC_DRAW);
  atributo(terra.p, "aT", 4, 6, 0);
  atributo(terra.p, "aB", 2, 6, 4);
  const vaoTF = gl.createVertexArray()!;
  gl.bindVertexArray(vaoTF);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, terreno.malha, gl.STATIC_DRAW);
  atributo(terra.p, "aT", 4, 6, 0);
  atributo(terra.p, "aB", 2, 6, 4);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, terreno.indices, gl.STATIC_DRAW);
  const vaoTela = gl.createVertexArray()!;
  gl.bindVertexArray(null);

  let visual: Visual = "ocioso";
  let forma = 0;
  let direcao = 1;
  let aoDesfeito: (() => void) | null = null;
  let cenarioAlvo = montanhas ? 1 : 0;
  let cenario = cenarioAlvo;
  let calor = CALOR.ocioso;
  let pensa = 0;
  let geral = 1;
  const frio = [0.22, 0.6, 1.0];
  let yaw = 0;
  let pitch = 0.2;
  let mouse: P | null = null;
  let mouseEm = -1e9;
  const toque = [0, 0, -100];
  // Mão: alvo vindo da câmera e o valor suavizado que vai para o shader (x, y, raio, força).
  let maoAlvo: { x: number; y: number; forca: number; raio: number; gesto: string } | null = null;
  const maoAgora = [0, 0, 0.14, 0];
  let maoGesto = "";
  let tempo = 0;
  let ultimo = performance.now();
  let quadros = 0;
  let pedido = 0;
  let vivo = true;
  let larg = 1;
  let alt = 1;
  let cena: Alvo | null = null;
  let niveis: Alvo[] = [];

  const refazerAlvos = () => {
    if (cena) apagarAlvo(gl, cena);
    niveis.forEach((n) => apagarAlvo(gl, n));
    cena = criarAlvo(gl, larg, alt, hdr, true) ?? criarAlvo(gl, larg, alt, false, true);
    niveis = [];
    let w = larg;
    let h = alt;
    for (let i = 0; i < 6; i++) {
      w = Math.max(1, w >> 1);
      h = Math.max(1, h >> 1);
      const n = criarAlvo(gl, w, h, hdr, false) ?? criarAlvo(gl, w, h, false, false);
      if (!n) break;
      niveis.push(n);
      if (w < 8 || h < 8) break;
    }
  };

  const medir = () => {
    // Até 1,5× a densidade da tela: o bloom esconde o resto e a placa agradece.
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const r = canvas.getBoundingClientRect();
    const w = Math.max(1, Math.round(r.width * dpr));
    const h = Math.max(1, Math.round(r.height * dpr));
    if (w !== larg || h !== alt || !cena) {
      larg = w;
      alt = h;
      canvas.width = w;
      canvas.height = h;
      refazerAlvos();
    }
  };
  // Mudar o tamanho apaga o desenho: só se mede no começo de um quadro, que já desenha por cima. Fora dele piscava preto.
  let mudou = false;
  const obs = new ResizeObserver(() => {
    mudou = true;
  });
  obs.observe(canvas);
  medir();

  const escala = () => {
    const aspecto = larg / alt;
    return { aspecto, K: Math.min(ZOOM, 1.36 * aspecto) };
  };
  const paraMundo = (x: number, y: number): P => {
    const { aspecto, K } = escala();
    return [((x * 2 - 1) * aspecto) / K, (1 - y * 2 - OFF) / K];
  };

  const tela = (p: ReturnType<typeof compilar>, de: Alvo, para: Alvo | null) => {
    gl.useProgram(p.p);
    gl.bindFramebuffer(gl.FRAMEBUFFER, para ? para.fb : null);
    gl.viewport(0, 0, para ? para.w : larg, para ? para.h : alt);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, de.tex);
    gl.uniform1i(p.u.uTex, 0);
    gl.uniform2f(p.u.uTexel, 1 / de.w, 1 / de.h);
    gl.bindVertexArray(vaoTela);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };

  const quadro = (agora: number) => {
    if (!vivo) return;
    pedido = requestAnimationFrame(quadro);
    const dt = Math.min(0.1, Math.max(0, (agora - ultimo) / 1000));
    ultimo = agora;
    if (document.hidden) return;
    if (mudou) {
      mudou = false;
      medir();
    }
    if (!cena) return;
    tempo += dt;
    quadros++;

    forma += dt * (direcao > 0 ? 1 : -2.6);
    if (forma > 9) forma = 9;
    if (forma <= 0) {
      forma = 0;
      if (direcao < 0 && aoDesfeito) {
        const fn = aoDesfeito;
        aoDesfeito = null;
        fn();
      }
    }
    const vivoK = Math.min(1, Math.max(0, (forma - 5.2) / 1.3));

    audio.nivel += (audio.alvo - audio.nivel) * Math.min(1, dt * 14);
    const bruto = visual === "desligado" ? 0 : Math.min(1, audio.nivel * 1.6);
    const amp = visual === "falando" ? bruto : bruto * 0.3;

    const k = Math.min(1, dt / 0.3);
    let alvoCalor = CALOR[visual];
    if (visual === "escutando") alvoCalor += 0.08 * Math.sin(tempo * 1.6);
    if (visual === "pensando") alvoCalor += 0.15 * Math.sin(tempo * 7.0);
    if (visual === "falando") alvoCalor += amp * 0.15;
    alvoCalor = Math.min(1, alvoCalor);
    calor += (alvoCalor - calor) * k;
    pensa += ((visual === "pensando" ? 1 : 0) - pensa) * k;
    geral += ((visual === "desligado" ? 0.55 : 1) - geral) * k;
    cenario += (cenarioAlvo - cenario) * Math.min(1, dt / 0.8);
    const alvoFrio = visual === "desligado" ? [0.45, 0.52, 0.66] : [0.22, 0.6, 1.0];
    for (let i = 0; i < 3; i++) frio[i] += (alvoFrio[i] - frio[i]) * k;

    // A cabeça segue o cursor; parado há um tempo, ela volta a balançar devagar.
    let alvoYaw = Math.sin(tempo * 0.23) * 0.07;
    let alvoPitch = 0.2 + Math.sin(tempo * 0.17) * 0.03;
    // A mão na câmera manda no olhar; senão, o cursor.
    const km = Math.min(1, dt * 10);
    if (maoAlvo) {
      const [wx, wy] = paraMundo(maoAlvo.x, maoAlvo.y);
      maoAgora[0] = maoAgora[3] < 0.01 ? wx : maoAgora[0] + (wx - maoAgora[0]) * km;
      maoAgora[1] = maoAgora[3] < 0.01 ? wy : maoAgora[1] + (wy - maoAgora[1]) * km;
      maoAgora[2] += (maoAlvo.raio - maoAgora[2]) * km;
      maoAgora[3] += (maoAlvo.forca * vivoK - maoAgora[3]) * km;
      alvoYaw = Math.max(-0.35, Math.min(0.35, (maoAlvo.x - 0.5) * 0.8));
      alvoPitch = 0.2 + Math.max(-0.15, Math.min(0.15, (maoAlvo.y - 0.42) * 0.4));
    } else {
      maoAgora[3] += (0 - maoAgora[3]) * km;
    }
    if (!maoAlvo && mouse && tempo - mouseEm < 5) {
      alvoYaw = Math.max(-0.35, Math.min(0.35, (mouse[0] - 0.5) * 0.7));
      alvoPitch = 0.2 + Math.max(-0.15, Math.min(0.15, (mouse[1] - 0.42) * 0.35));
    }
    yaw += (alvoYaw - yaw) * Math.min(1, dt * 3);
    pitch += (alvoPitch - pitch) * Math.min(1, dt * 3);

    const { aspecto, K } = escala();
    const px = Math.max(1.1, alt / 820);
    const respira = 1 + 0.006 * Math.sin(tempo * 1.3) * vivoK + amp * 0.004;
    const dImp = forma - IMPACTO;
    const impacto = dImp > 0 ? Math.exp(-dImp * 3) : 0;
    const fv = Math.min(1, Math.max(0, (forma - 3.0) / 2.2));
    const varre = -0.6 + fv * 1.45;
    const varreA = Math.sin(Math.PI * fv);

    // ---- cena (na textura HDR)
    gl.bindFramebuffer(gl.FRAMEBUFFER, cena.fb);
    gl.viewport(0, 0, larg, alt);
    gl.clearColor(0, 0, 0, 1);
    gl.clearDepth(1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.disable(gl.DEPTH_TEST);

    const u = prog.u;
    gl.useProgram(prog.p);
    gl.uniform1f(u.uTempo, tempo);
    gl.uniform1f(u.uForm, forma);
    gl.uniform1f(u.uAmp, amp);
    gl.uniform1f(u.uCalor, calor);
    gl.uniform1f(u.uYaw, yaw);
    gl.uniform1f(u.uPitch, pitch);
    gl.uniform1f(u.uK, K);
    gl.uniform1f(u.uAspecto, aspecto);
    gl.uniform1f(u.uPx, px);
    gl.uniform1f(u.uVivo, vivoK);
    gl.uniform1f(u.uPensa, pensa);
    gl.uniform1f(u.uGeral, geral);
    gl.uniform1f(u.uRespira, respira);
    gl.uniform1f(u.uImpacto, forma - IMPACTO);
    gl.uniform1f(u.uVarre, varre);
    gl.uniform1f(u.uVarreA, varreA);
    gl.uniform3f(u.uToque, toque[0], toque[1], toque[2]);
    gl.uniform4f(u.uMao, maoAgora[0], maoAgora[1], maoAgora[2], maoAgora[3]);
    gl.uniform3f(u.uFrio, frio[0], frio[1], frio[2]);
    gl.uniform3f(u.uQuente, 1.0, 0.42, 0.06);
    gl.uniform3f(u.uOuro, 1.0, 0.66, 0.2);
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.bindVertexArray(vaoP);
    gl.drawArrays(gl.POINTS, 0, fundo.length); // anéis

    // Montanhas: a malha sombreada grava profundidade; os pontos respeitam.
    if (cenario > 0.002) {
      const t = terra.u;
      gl.useProgram(terra.p);
      gl.uniform1f(t.uTempo, tempo);
      gl.uniform1f(t.uForm, forma);
      gl.uniform1f(t.uAmp, amp);
      gl.uniform1f(t.uK, K);
      gl.uniform1f(t.uAspecto, aspecto);
      gl.uniform1f(t.uBorda, aspecto / K + 0.05);
      gl.uniform1f(t.uCenario, cenario);
      gl.uniform1f(t.uPx, px);
      gl.uniform1f(t.uGeral, geral);
      gl.enable(gl.DEPTH_TEST);
      gl.depthFunc(gl.LEQUAL);
      gl.disable(gl.BLEND);
      gl.depthMask(true);
      gl.uniform1f(t.uModo, 0);
      gl.bindVertexArray(vaoTF);
      gl.drawElements(gl.TRIANGLES, terreno.indices.length, gl.UNSIGNED_INT, 0);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE);
      gl.depthMask(false);
      gl.uniform1f(t.uModo, 1);
      gl.bindVertexArray(vaoTP);
      gl.drawArrays(gl.POINTS, 0, terreno.pontos.length / 6);
      gl.depthMask(true);
      gl.disable(gl.DEPTH_TEST);
    }

    // O corpo tapa o que está atrás dele e acende nas bordas.
    gl.useProgram(plano.p);
    const q = plano.u;
    gl.uniform1f(q.uK, K);
    gl.uniform1f(q.uAspecto, aspecto);
    gl.uniform1f(q.uRespira, respira);
    gl.uniform1f(q.uModo, 0);
    gl.uniform3f(q.uCor, frio[0] * geral, frio[1] * geral, frio[2] * geral);
    gl.uniform1f(q.uA, Math.min(1, Math.max(0, (forma - 2.5) / 2)));
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.bindVertexArray(vaoM);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, mascara.length / 3);

    // Brilho volumétrico do rosto e do nó.
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.bindVertexArray(vaoQ);
    gl.uniform1f(q.uModo, 1);
    const rosto = Math.min(1, Math.max(0, (forma - 1.8) / 2));
    gl.uniform2f(q.uCentro, ROSTO[0] + yaw * 0.03, ROSTO[1] + 0.01);
    gl.uniform2f(q.uRaio, 0.2 * (1 + amp * 0.25), 0.21 * (1 + amp * 0.25));
    gl.uniform3f(q.uCor, 1.0, 0.38, 0.05);
    gl.uniform1f(q.uA, (0.5 + amp * 0.4) * calor * rosto * geral);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.uniform2f(q.uCentro, ROSTO[0] + yaw * 0.03, ROSTO[1] + 0.02);
    gl.uniform2f(q.uRaio, 0.08, 0.07);
    gl.uniform3f(q.uCor, 1.0, 0.75, 0.3);
    gl.uniform1f(q.uA, (0.18 + amp * 0.5) * calor * rosto * geral);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.uniform2f(q.uCentro, NO[0], NO[1]);
    gl.uniform2f(q.uRaio, 0.08, 0.08);
    gl.uniform3f(q.uCor, 0.2, 0.55, 1.0);
    gl.uniform1f(q.uA, (0.8 - 0.45 * vivoK + amp * 0.3) * Math.min(1, forma / 0.4) * geral);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    const clarao = (cx: number, cy: number, rx: number, ry: number, cor: number[], forca: number) => {
      if (forca < 0.003) return;
      gl.uniform2f(q.uCentro, cx, cy);
      gl.uniform2f(q.uRaio, rx, ry);
      gl.uniform3f(q.uCor, cor[0], cor[1], cor[2]);
      gl.uniform1f(q.uA, forca);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    };
    // Ignição: o nó acende com um risco horizontal de lente.
    const ignicao = Math.exp(-(((forma - 0.3) / 0.3) ** 2));
    clarao(NO[0], NO[1], 1.1, 0.012, [0.35, 0.7, 1.0], ignicao * 1.4);
    clarao(NO[0], NO[1], 0.22, 0.22, [0.3, 0.6, 1.0], ignicao * 0.9);
    // Impacto: risco largo na altura do rosto e um clarão em volta da cabeça.
    clarao(0, ROSTO[1], 1.6, 0.01, [1.0, 0.75, 0.45], impacto * 1.3);
    clarao(0, CY, 0.55, 0.6, [0.3, 0.6, 1.0], impacto * 0.6);
    // Brilho na ponta da mão: ciano solta, âmbar na pinça.
    const pincando = maoGesto === "pinca";
    clarao(maoAgora[0], maoAgora[1], 0.06, 0.06, pincando ? [1.0, 0.55, 0.15] : [0.3, 0.7, 1.0], Math.min(1, maoAgora[3] * 1.5 + (maoAlvo ? 0.25 : 0)) * 0.7);
    // Linha da varredura atravessando a tela.
    clarao(0, varre, 2.2, 0.005, [0.5, 0.85, 1.0], varreA * 0.45);

    gl.useProgram(prog.p);
    gl.bindVertexArray(vaoP);
    gl.drawArrays(gl.POINTS, fundo.length, corpo.length);

    // ---- bloom: desce pela cascata e volta somando
    gl.disable(gl.BLEND);
    let de: Alvo = cena;
    for (const n of niveis) {
      tela(desce, de, n);
      de = n;
    }
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    for (let i = niveis.length - 1; i > 0; i--) tela(sobe, niveis[i], niveis[i - 1]);
    gl.disable(gl.BLEND);

    // ---- tela
    const ignicaoFinal = Math.exp(-(((forma - 0.3) / 0.25) ** 2));
    gl.useProgram(final.p);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, larg, alt);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, cena.tex);
    gl.uniform1i(final.u.uCena, 0);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, (niveis[0] ?? cena).tex);
    gl.uniform1i(final.u.uBrilho, 1);
    gl.activeTexture(gl.TEXTURE2);
    gl.bindTexture(gl.TEXTURE_2D, (niveis[1] ?? niveis[0] ?? cena).tex);
    gl.uniform1i(final.u.uRaio, 2);
    gl.uniform1f(final.u.uForca, niveis.length ? 0.75 : 0);
    gl.uniform1f(final.u.uExpo, 1.0 + impacto * 1.4 + ignicaoFinal * 0.8);
    gl.uniform1f(final.u.uRaios, 0.55 * geral);
    gl.uniform1f(final.u.uTempo, tempo);
    gl.uniform2f(final.u.uLuz, 0.5, (CY * K + OFF) * 0.5 + 0.5);
    gl.bindVertexArray(vaoTela);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindVertexArray(null);
  };
  pedido = requestAnimationFrame(quadro);

  return {
    parar: () => {
      vivo = false;
      cancelAnimationFrame(pedido);
      obs.disconnect();
      gl.getExtension("WEBGL_lose_context")?.loseContext();
    },
    definirVisual: (v) => {
      visual = v;
    },
    definirCenario: (m) => {
      cenarioAlvo = m ? 1 : 0;
    },
    olhar: (x, y) => {
      mouse = [x, y];
      mouseEm = tempo;
    },
    tocar: (x, y) => {
      const [wx, wy] = paraMundo(x, y);
      toque[0] = wx;
      toque[1] = wy;
      toque[2] = tempo;
    },
    mao: (m) => {
      if (!m) {
        maoAlvo = null;
        maoGesto = "";
        return;
      }
      // Palma aberta empurra forte e largo; pinça e dedo apontado tocam de leve; punho não mexe.
      const forca = m.gesto === "palma" ? 1 : m.gesto === "pinca" ? 0.6 : m.gesto === "aponta" ? 0.45 : m.gesto === "punho" ? 0 : 0.3;
      const raio = m.gesto === "palma" ? 0.19 : m.gesto === "punho" ? 0.08 : 0.11;
      if (m.gesto === "pinca" && maoGesto !== "pinca") {
        const [wx, wy] = paraMundo(m.x, m.y);
        toque[0] = wx;
        toque[1] = wy;
        toque[2] = tempo;
      }
      maoGesto = m.gesto;
      maoAlvo = { x: m.x, y: m.y, forca, raio, gesto: m.gesto };
    },
    desfazer: (pronto) => {
      direcao = -1;
      forma = Math.min(forma, 6.6);
      aoDesfeito = pronto;
    },
    formar: () => {
      direcao = 1;
      aoDesfeito = null;
    },
    info: () => ({ forma, quadros, particulas: total + terreno.pontos.length / 6, visual, cenario, hdr }),
  };
}
