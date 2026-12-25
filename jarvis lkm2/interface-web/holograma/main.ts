// Holograma 3D: o modelo flutua sobre o projetor e a mão na câmera controla.
//   pinça EM CIMA do holograma: agarra e gira · duas pinças: zoom e inclina · punho em cima: move
//   indicador apontando: acende a peça e mostra o nome · duas palmas se afastando: vista explodida
//   palma parada: centraliza
// O Python é o único dono da câmera: esta página busca o quadro mais recente em
// jarvis://app/midia/holo, acha a mão (MediaPipe, aqui mesmo) e nada sai para a rede.
// A imagem da câmera não aparece: a mão vira um cursor holográfico (pontas acesas e um anel
// que fecha com a pinça).
import * as THREE from "three";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OBJLoader } from "three/examples/jsm/loaders/OBJLoader.js";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import type { HandLandmarker } from "@mediapipe/tasks-vision";
import "../design/fontes.css";
import "./holograma.css";
import { conectar, enviar, ouvir } from "../src/ponte";
import { aplicarVisual, COR, criarPiso, criarPoeira, criarProjetor, normalizar, novoComum, ORDEM_TEMAS, pintar, prepararFontes, realcar, TEMAS, type Aparencia } from "./visual";
import { modeloPronto, type Modelo } from "./modelos";
import { criarRastreador, LeitorDeGestos, OSSOS, type Gesto, type Mao } from "./maos";
import { Pecas, type Foco } from "./pecas";
import { criarCerebro, prepararFontesCerebro, type CenaCerebro, type DadosCerebro } from "./cerebro";
import { completa } from "./completa";
import type { Atual, Cena, Palco, Ponto } from "./encaixes";
import { laboratorio } from "./laboratorio";
import { liberar } from "./realismo";

// O que esta versão tem além do que está aqui: cenas com jeito próprio e a gravação (ver encaixes.ts).
const ENCAIXES = [...completa.cenas, ...laboratorio];
const pedaco = (qual: "botao" | "ajuda" | "moldura") => ENCAIXES.map((e) => e[qual] || "").join("");

// ------------------------------------------------------------------ moldura
const raiz = document.getElementById("raiz")!;
raiz.innerHTML = `
  <div class="hg-palco"></div>
  <div class="hg-vinheta"></div>
  <canvas class="hg-maos"></canvas>
  <div class="hg-rotulo" hidden><b></b><small></small></div>
  <div class="hg-marca"><span class="hg-ponto"></span>HOLOGRAMA<span class="hg-titulo"></span></div>
  <header class="hg-barra">
    <div class="hg-botoes">
      ${completa.gravacao?.botao || ""}
      <button class="hg-bt" data-acao="galeria" title="Hologramas que você já pediu (G)">Galeria</button>
      ${pedaco("botao")}
      <button class="hg-bt" data-acao="aparencia" title="Alternar materiais realistas e transparência holográfica">Visual · <span class="hg-aparencia">Realista</span></button>
      <button class="hg-bt" data-acao="tema" title="Trocar as cores (T)">Cor · <span class="hg-tema"></span></button>
      <button class="hg-bt" data-acao="centro" title="Centralizar (C)">Centralizar</button>
      <button class="hg-bt" data-acao="previa" title="Ver a imagem da câmera, só para conferir">Câmera</button>
      <button class="hg-bt" data-acao="tela" title="Tela cheia (F)">⛶</button>
      <button class="hg-bt hg-fechar" data-acao="fechar" title="Fechar (Esc)">✕</button>
    </div>
  </header>
  ${completa.gravacao?.moldura || ""}
  <div class="hg-gerando" hidden><span class="hg-giro"></span><span class="hg-gerando-texto"></span></div>
  <div class="hg-aviso" hidden></div>
  <div class="hg-estado" hidden></div>
  <aside class="hg-ajuda">
    <button class="hg-ajuda-bt" title="Gestos">?</button>
    <div class="hg-ajuda-lista">
      <div><b>Pinça em cima</b> agarra e gira</div>
      <div><b>Duas pinças</b> zoom e inclina</div>
      <div><b>Punho em cima</b> move</div>
      <div><b>Aponte</b> nome da peça</div>
      <div><b>Duas palmas afastando</b> explode</div>
      <div><b>Palma parada</b> centraliza</div>
      ${pedaco("ajuda")}
      <div class="hg-so-cerebro"><b>Aponte num lobo</b> acende e abre os detalhes</div>
      <div class="hg-so-cerebro"><b>Duas palmas afastando</b> separa os lobos</div>
    </div>
  </aside>
  <div class="hg-voz" data-estado="desligado">
    <button class="hg-interromper" hidden title="Interromper a fala">Interromper</button>
    <span class="hg-voz-rotulo"></span>
    <button class="hg-mic" title="Microfone (M)"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15a3 3 0 0 0 3-3V6a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-2.08A7 7 0 0 0 19 12h-2Z"/></svg></button>
  </div>
  ${pedaco("moldura")}
  <aside class="hg-galeria" hidden><h3>Galeria</h3><div class="hg-galeria-itens"></div></aside>
  <div class="hg-previa hg-escondida" title="Arraste para mover">
    <canvas></canvas><div class="hg-camera-nome"></div>
    <div class="hg-previa-ferramentas">
      <button class="hg-previa-bt" data-previa="cortar" title="Cortar: arraste um retângulo sobre a imagem">✂</button>
      <button class="hg-previa-bt" data-previa="inteira" title="Mostrar a imagem inteira de novo">⤢</button>
      <button class="hg-previa-bt" data-previa="padrao" title="Tamanho e lugar padrão">↺</button>
    </div>
    <div class="hg-previa-dica" hidden>Arraste sobre a parte que quer manter · Esc cancela</div>
    <div class="hg-previa-alca" title="Arraste para redimensionar"></div>
  </div>
`;
const $ = <T extends HTMLElement>(sel: string) => raiz.querySelector(sel) as T;
const palco = $<HTMLDivElement>(".hg-palco");
const telaMaos = $<HTMLCanvasElement>(".hg-maos");
const ctx = telaMaos.getContext("2d")!;
const caixaPrevia = $<HTMLDivElement>(".hg-previa");
const telaPrevia = caixaPrevia.querySelector("canvas") as HTMLCanvasElement;
const ctxPrevia = telaPrevia.getContext("2d")!;

// Prévia da câmera (só conferência): arrastar move, a alça de baixo à direita redimensiona e a
// tesoura corta (arrasta um retângulo; o quadro passa a mostrar só aquele pedaço). Lugar, tamanho
// e corte ficam guardados neste computador. O corte é só da prévia: a mão continua sendo lida na
// imagem inteira.
type Corte = { x: number; y: number; w: number; h: number }; // 0..1, já espelhado como aparece
type EstadoPrevia = { x: number | null; y: number | null; largura: number; corte: Corte | null };
const PREVIA_PADRAO: EstadoPrevia = { x: null, y: null, largura: 260, corte: null };
let previa: EstadoPrevia = { ...PREVIA_PADRAO };
try {
  const salvo = JSON.parse(localStorage.getItem("holograma-previa-v2") || "null");
  if (salvo && typeof salvo.largura === "number") previa = { ...PREVIA_PADRAO, ...salvo };
} catch {
  /* sem armazenamento: começa no padrão */
}
// Último quadro da câmera. Declarado aqui em cima: a prévia já pergunta o formato dele ao carregar.
let quadro: ImageBitmap | null = null;
let cortando = false;
let selecao: Corte | null = null;
let aspectoAplicado = 0;

function aspectoCamera() {
  return quadro ? quadro.width / quadro.height : 16 / 9;
}

function aspectoPrevia() {
  const c = cortando ? null : previa.corte;
  return c ? (aspectoCamera() * c.w) / c.h : aspectoCamera();
}

function guardarPrevia() {
  try {
    localStorage.setItem("holograma-previa-v2", JSON.stringify(previa));
  } catch {
    /* vale só nesta abertura */
  }
}

/** Põe a prévia no lugar e no tamanho guardados, sem sair da tela. */
function aplicarPrevia(guardar = false) {
  const aspecto = aspectoPrevia();
  aspectoAplicado = aspecto;
  const maxLargura = Math.min(innerWidth * 0.85, (innerHeight * 0.85) * aspecto, 1400);
  const largura = Math.round(Math.min(maxLargura, Math.max(140, previa.largura)));
  const altura = Math.round(largura / aspecto);
  const x = Math.min(Math.max(0, previa.x ?? innerWidth - largura - 18), Math.max(0, innerWidth - largura));
  const y = Math.min(Math.max(0, previa.y ?? 64), Math.max(0, innerHeight - altura));
  Object.assign(caixaPrevia.style, { width: `${largura}px`, height: `${altura}px`, left: `${x}px`, top: `${y}px`, right: "auto" });
  if (guardar) guardarPrevia();
}
aplicarPrevia();
addEventListener("resize", () => aplicarPrevia());

function sairDoCorte() {
  cortando = false;
  selecao = null;
  caixaPrevia.classList.remove("hg-cortando");
  ($(".hg-previa-dica") as HTMLElement).hidden = true;
  aplicarPrevia();
}

caixaPrevia.querySelectorAll<HTMLButtonElement>(".hg-previa-bt").forEach((bt) =>
  bt.addEventListener("click", (e) => {
    e.stopPropagation();
    const qual = bt.dataset.previa;
    if (qual === "cortar") {
      if (cortando) return sairDoCorte();
      cortando = true;
      selecao = null;
      caixaPrevia.classList.add("hg-cortando");
      ($(".hg-previa-dica") as HTMLElement).hidden = false;
      aplicarPrevia(); // mostra a imagem inteira para escolher o pedaço
    } else if (qual === "inteira") {
      previa.corte = null;
      sairDoCorte();
      aplicarPrevia(true);
    } else if (qual === "padrao") {
      previa = { ...PREVIA_PADRAO };
      sairDoCorte();
      aplicarPrevia(true);
    }
  }),
);
addEventListener("keydown", (e) => {
  if (e.key === "Escape" && cortando) {
    e.stopImmediatePropagation(); // Esc aqui cancela o corte, não fecha o holograma
    sairDoCorte();
  }
}, true);

{
  const alca = caixaPrevia.querySelector(".hg-previa-alca") as HTMLElement;
  type Arraste = { modo: "mover" | "tamanho" | "corte"; x: number; y: number; px: number; py: number; largura: number };
  let arrasteP: Arraste | null = null;
  const capturar = (el: HTMLElement, id: number) => {
    try {
      el.setPointerCapture(id); // segue o mouse mesmo saindo do quadro
    } catch {
      /* ponteiro sintético (testes) */
    }
  };
  const naImagem = (e: PointerEvent) => {
    const r = telaPrevia.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
  };
  caixaPrevia.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || (e.target as HTMLElement).closest(".hg-previa-bt")) return;
    e.preventDefault();
    e.stopPropagation();
    const r = caixaPrevia.getBoundingClientRect();
    const modo = e.target === alca ? "tamanho" : cortando ? "corte" : "mover";
    arrasteP = { modo, x: e.clientX, y: e.clientY, px: r.left, py: r.top, largura: r.width };
    capturar(e.target as HTMLElement, e.pointerId);
    if (modo === "corte") {
      const p = naImagem(e);
      selecao = { x: p.x, y: p.y, w: 0, h: 0 };
    }
  });
  caixaPrevia.addEventListener("pointermove", (e) => {
    if (!arrasteP) return;
    const dx = e.clientX - arrasteP.x, dy = e.clientY - arrasteP.y;
    if (arrasteP.modo === "mover") {
      previa.x = arrasteP.px + dx;
      previa.y = arrasteP.py + dy;
      aplicarPrevia();
    } else if (arrasteP.modo === "tamanho") {
      // Para a direita ou para baixo aumenta (vale o movimento maior, mantendo a proporção).
      const pelaAltura = dy * aspectoPrevia();
      previa.x = arrasteP.px;
      previa.y = arrasteP.py;
      previa.largura = arrasteP.largura + (Math.abs(dx) > Math.abs(pelaAltura) ? dx : pelaAltura);
      aplicarPrevia();
    } else if (selecao) {
      const r = telaPrevia.getBoundingClientRect();
      const x0 = (arrasteP.x - r.left) / r.width, y0 = (arrasteP.y - r.top) / r.height;
      const p = naImagem(e);
      selecao = { x: Math.min(x0, p.x), y: Math.min(y0, p.y), w: Math.abs(p.x - x0), h: Math.abs(p.y - y0) };
    }
  });
  const soltar = () => {
    if (!arrasteP) return;
    if (arrasteP.modo === "corte") {
      if (selecao && selecao.w > 0.06 && selecao.h > 0.06) {
        // O corte é guardado em relação à imagem inteira (a seleção foi feita com ela na tela).
        previa.corte = { ...selecao };
        // Mantém a largura de antes: só a altura muda para o formato do pedaço cortado.
        previa.largura = caixaPrevia.getBoundingClientRect().width;
        sairDoCorte();
      } else selecao = null;
    }
    arrasteP = null;
    aplicarPrevia(true);
  };
  caixaPrevia.addEventListener("pointerup", soltar);
  caixaPrevia.addEventListener("pointercancel", soltar);
}
const estadoEl = $<HTMLDivElement>(".hg-estado");
const vozEl = $<HTMLDivElement>(".hg-voz");
const barra = $<HTMLElement>(".hg-barra");
const ajuda = $<HTMLElement>(".hg-ajuda");
const rotulo = $<HTMLDivElement>(".hg-rotulo");
const galeria = $<HTMLElement>(".hg-galeria");

// Tela cheia limpa: a barra só aparece quando o mouse mexe; a ajuda recolhe depois de uns segundos.
let barraTimer = 0;
function mostrarBarra() {
  barra.classList.remove("hg-oculta");
  clearTimeout(barraTimer);
  barraTimer = window.setTimeout(() => {
    if (!barra.matches(":hover")) barra.classList.add("hg-oculta");
  }, 2600);
}
addEventListener("mousemove", mostrarBarra);
mostrarBarra();
window.setTimeout(() => ajuda.classList.add("hg-recolhida"), 9000);
ajuda.querySelector(".hg-ajuda-bt")!.addEventListener("click", () => ajuda.classList.toggle("hg-recolhida"));
vozEl.querySelector(".hg-mic")!.addEventListener("click", () => enviar({ tipo: "holo_mudo" }));
vozEl.querySelector(".hg-interromper")!.addEventListener("click", () => enviar({ tipo: "holo_interromper" }));

$(".hg-barra").addEventListener("mousedown", (e) => {
  if (e.button !== 0 || (e.target as HTMLElement).closest("button")) return;
  enviar({ tipo: "janela", acao: e.detail === 2 ? "maximizar" : "mover" });
});
raiz.querySelectorAll<HTMLButtonElement>(".hg-bt").forEach((bt) =>
  bt.addEventListener("click", () => {
    const acao = bt.dataset.acao;
    if (acao === "fechar") enviar({ tipo: "holo_fechar" });
    else if (acao === "centro") centralizar();
    else if (acao === "previa") caixaPrevia.classList.toggle("hg-escondida");
    else if (acao === "galeria") galeria.hidden = !galeria.hidden;
    else if (acao === "aparencia") trocarAparencia();
    else if (acao === "tema") trocarTema();
    else if (acao === "tela") enviar({ tipo: "janela", acao: "tela_cheia" });
    else if (acao === "gravar") alternarGravacao();
    else cenas.find((c) => c.nome === acao)?.cena.abrir?.();
  }),
);
addEventListener("keydown", (e) => {
  if ((e.target as HTMLElement).closest("input,select,textarea,[contenteditable]")) return;
  const tecla = e.key.toLowerCase();
  if (e.key === "Escape") {
    if (!daVez?.escapar?.()) enviar({ tipo: "holo_fechar" });
  }
  else if (tecla === "f" || e.key === "F11") enviar({ tipo: "janela", acao: "tela_cheia" });
  else if (tecla === "t") trocarTema();
  else if (tecla === "m") enviar({ tipo: "holo_mudo" });
  else if (tecla === "g") galeria.hidden = !galeria.hidden;
  else if (tecla === "c") centralizar();
  else if (tecla === "r") alternarGravacao();
});

let avisoTimer = 0;
function aviso(texto: string, segundos = 6) {
  const el = $<HTMLDivElement>(".hg-aviso");
  el.textContent = texto;
  el.hidden = false;
  clearTimeout(avisoTimer);
  avisoTimer = window.setTimeout(() => (el.hidden = true), segundos * 1000);
}

function trabalhando(texto: string) {
  $<HTMLDivElement>(".hg-gerando").hidden = !texto;
  $<HTMLSpanElement>(".hg-gerando-texto").textContent = texto;
}

// ------------------------------------------------------------------ cena
const render = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
render.toneMapping = THREE.ACESFilmicToneMapping;
render.toneMappingExposure = 1.05;
render.shadowMap.enabled = true;
render.shadowMap.type = THREE.PCFSoftShadowMap;
render.setPixelRatio(Math.min(devicePixelRatio, 2));
// Preto puro: a cor de fundo passava duas vezes pela conversão sRGB e virava um cinza azulado.
render.setClearColor(0x000000, 1);
palco.appendChild(render.domElement);
const cena = new THREE.Scene();
const ambiente = new RoomEnvironment();
const pmrem = new THREE.PMREMGenerator(render);
cena.environment = pmrem.fromScene(ambiente, 0.04).texture;
ambiente.dispose(); pmrem.dispose();
const iluminacao = new THREE.Group();
iluminacao.add(new THREE.HemisphereLight(0xe2eeff, 0x27352b, 0.9));
const principal = new THREE.DirectionalLight(0xffffff, 2);
principal.position.set(-3, 5, 4); principal.castShadow = true;
principal.shadow.mapSize.set(1024, 1024); principal.shadow.camera.near = 0.1; principal.shadow.camera.far = 15;
principal.shadow.camera.left = principal.shadow.camera.bottom = -2.5;
principal.shadow.camera.right = principal.shadow.camera.top = 2.5;
principal.shadow.normalBias = 0.003; principal.shadow.bias = -0.0002;
iluminacao.add(principal);
const recorte = new THREE.DirectionalLight(0xa1d5ff, 1); recorte.position.set(4, 2, -3); iluminacao.add(recorte);
cena.add(iluminacao);
cena.fog = new THREE.FogExp2(0x000000, 0.03);
const camera = new THREE.PerspectiveCamera(42, 1, 0.05, 100);
camera.position.set(0, 0.25, 4.4);
camera.lookAt(0, -0.1, 0);
const composer = new EffectComposer(render);
composer.addPass(new RenderPass(cena, camera));
// Brilho contido: só o que já é claro (arestas, bordas) floresce; o fundo fica preto.
const BRILHO = 0.38;
const brilho = new UnrealBloomPass(new THREE.Vector2(1, 1), BRILHO, 0.3, 0.42);
composer.addPass(brilho);
composer.addPass(new OutputPass());

const projetor = criarProjetor();
cena.add(projetor.objeto);
const piso = criarPiso();
cena.add(piso.objeto);
const apoioScanner = new THREE.Mesh(new THREE.CircleGeometry(1.04, 96),
  new THREE.MeshStandardMaterial({ color: "#131d26", roughness: 0.88, metalness: 0.05 }));
apoioScanner.rotation.x = -Math.PI / 2; apoioScanner.position.y = -1.34;
apoioScanner.receiveShadow = true; apoioScanner.visible = false;
cena.add(apoioScanner);
const poeira = criarPoeira();
cena.add(poeira);

// Tema de cor: o último escolhido fica guardado neste computador.
let temaNome = (() => {
  try {
    return localStorage.getItem("holograma-tema") || "espectro";
  } catch {
    return "espectro";
  }
})();
if (!TEMAS[temaNome]) temaNome = "espectro";
const tema = () => TEMAS[temaNome];
let aparencia: Aparencia = "realista";
try { if (localStorage.getItem("holograma-aparencia") === "holografica") aparencia = "holografica"; } catch { /* sem armazenamento */ }
function aparenciaDoModelo(modelo: Modelo): Aparencia {
  // O que é texto, controle ou o cérebro tem cores próprias.
  const cena = cenaDe(modelo);
  return (cena && !cena.fisica) || (modelo as CenaCerebro).giro ? "holografica" : aparencia;
}
function trocarAparencia() {
  aparencia = aparencia === "realista" ? "holografica" : "realista";
  try { localStorage.setItem("holograma-aparencia", aparencia); } catch { /* só nesta sessão */ }
  for (const item of [atual, saindo]) if (item) aplicarVisual(item.grupo, item.comum, tema(), aparenciaDoModelo(item.modelo));
  $<HTMLElement>(".hg-aparencia").textContent = aparencia === "realista" ? "Realista" : "Holográfico";
  atualizarAmbiente();
}
function atualizarAmbiente() {
  const fisico = atual && aparenciaDoModelo(atual.modelo) === "realista";
  apoioScanner.visible = Boolean(fisico && atual?.id.startsWith("scanner:"));
  const scannerFisico = apoioScanner.visible;
  projetor.objeto.traverse(o => { if (o.userData.volumeProjetor) o.visible = !scannerFisico; });
  piso.objeto.visible = !fisico;
  brilho.threshold = fisico ? 1.1 : 0.42;
  render.toneMappingExposure = fisico ? 0.92 : 1.05;
  (poeira.material as THREE.PointsMaterial).opacity = scannerFisico ? 0 : fisico ? 0.08 : 0.45;
}

function aplicarTema(nome: string) {
  if (!TEMAS[nome]) return;
  temaNome = nome;
  try {
    localStorage.setItem("holograma-tema", nome);
  } catch {
    /* sem armazenamento: vale só nesta abertura */
  }
  projetor.pintar(tema());
  piso.pintar(tema());
  if (atual) pintar(atual.grupo, tema());
  $<HTMLSpanElement>(".hg-tema").textContent = tema().titulo;
  const a = tema().acento;
  document.documentElement.style.setProperty("--hg-acento", `rgb(${Math.round(a.r * 255)},${Math.round(a.g * 255)},${Math.round(a.b * 255)})`);
}

function trocarTema() {
  aplicarTema(ORDEM_TEMAS[(ORDEM_TEMAS.indexOf(temaNome) + 1) % ORDEM_TEMAS.length]);
  aviso(`Cores: ${tema().titulo}`, 2);
}

/** O que a mão move. Dentro dele fica o modelo, já normalizado. */
const suporte = new THREE.Group();
cena.add(suporte);

let atual: Atual | null = null;
let saindo: Atual | null = null;
/** O cérebro do Jarvis: a mão gira só o cérebro; rótulos, código e a Sexta ficam arrumados no lugar. */
let cerebro: CenaCerebro | null = null;

const emprestado: Palco = {
  raiz,
  tela: palco,
  mira: rotulo,
  maos: telaMaos,
  imagem: render.domElement,
  camera,
  get raio() { return raio; },
  get W() { return W; },
  get H() { return H; },
  get atual() { return atual; },
  get foco() { return foco; },
  get pegada() { return pegada.modo; },
  get explodido() { return explosao.valor; },
  naTela,
  apontarRaio,
  pecaEm,
  trocarModelo,
  trocarFoco,
  pegar: (modo) => { pegada = modo === "fora" ? { modo, gesto: "pinca" } : { modo }; },
  explodir: (valor) => { explosao.alvo = valor; },
  pararGiro: () => { giro.set(0, 0); },
  fecharGaleria: () => { galeria.hidden = true; }, // ela e os painéis das cenas ocupam o mesmo canto
  aviso,
};
const cenas = ENCAIXES.map((e) => ({ nome: e.nome, cena: e.criar(emprestado) }));
/** A cena com jeito próprio que está na tela, se houver. */
let daVez: Cena | null = null;
const cenaDe = (modelo: Modelo) => cenas.find((c) => c.cena.minha(modelo))?.cena ?? null;

function removerModelo(antigo: Atual) {
  suporte.remove(antigo.grupo);
  if (cenaDe(antigo.modelo)?.fisica || antigo.grupo.userData.escaneado) liberar(antigo.grupo);
}

let W = 1, H = 1; // tamanho do palco em px de CSS
function redimensionar() {
  W = palco.clientWidth || innerWidth;
  H = palco.clientHeight || innerHeight;
  render.setSize(W, H, false);
  composer.setSize(W, H);
  brilho.resolution.set(W, H);
  camera.aspect = W / H;
  camera.updateProjectionMatrix();
  telaMaos.width = W * devicePixelRatio;
  telaMaos.height = H * devicePixelRatio;
  telaMaos.style.width = `${W}px`;
  telaMaos.style.height = `${H}px`;
}
addEventListener("resize", redimensionar);
redimensionar();

function trocarModelo(modelo: Modelo, chave: string, id: string, titulo: string) {
  const cena = cenaDe(modelo);
  if (atual && atual.chave === chave && !cena?.fisica) return;
  // Uma captura nova abre com suas cores. O botão Visual continua permitindo alternar.
  if (id.startsWith("scanner:") && atual?.id !== id) aparencia = "realista";
  const comum = novoComum();
  const grupo = cena?.fisica ? new THREE.Group().add(modelo.objeto) : normalizar(modelo.objeto);
  grupo.userData.escaneado = id.startsWith("scanner:");
  aplicarVisual(grupo, comum, tema(), aparenciaDoModelo(modelo));
  if (saindo) removerModelo(saindo);
  saindo = atual;
  suporte.add(grupo);
  atual = { modelo, grupo, comum, chave, id, nascido: relogio.getElapsedTime(), pecas: new Pecas(grupo, modelo.objeto, titulo, cena?.fisica ? 500 : 160) };
  cerebro = (modelo as CenaCerebro).giro ? (modelo as CenaCerebro) : null;
  raiz.dataset.cerebro = cerebro ? "sim" : "";
  daVez = cena;
  for (const c of cenas) {
    raiz.dataset[c.nome] = c.cena === cena ? "sim" : "";
    if (c.cena !== cena) c.cena.sair();
  }
  cena?.entrar(modelo);
  explosao.alvo = 0;
  explosao.valor = 0;
  miniaturaPedida = false;
  trocarFoco(null);
  $<HTMLElement>(".hg-aparencia").textContent = aparencia === "realista" ? "Realista" : "Holográfico";
  atualizarAmbiente();
}

// ------------------------------------------------------------------ modelos que chegam do Python
const gltf = new GLTFLoader();
const obj = new OBJLoader();
const stl = new STLLoader();

async function carregarArquivo(url: string, formato: string): Promise<Modelo> {
  if (formato === "glb" || formato === "gltf") {
    const r = await gltf.loadAsync(url);
    const mixer = r.animations.length ? new THREE.AnimationMixer(r.scene) : null;
    r.animations.forEach((a) => mixer!.clipAction(a).play());
    let antes = 0;
    return { objeto: r.scene, atualizar: mixer ? (t) => (mixer.update(t - antes), (antes = t)) : undefined };
  }
  if (formato === "obj") return { objeto: await obj.loadAsync(url) };
  const geo = await stl.loadAsync(url);
  geo.computeVertexNormals();
  return { objeto: new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: COR.rosa })) };
}

async function carregarGerado(url: string): Promise<Modelo> {
  const modulo = await import(/* @vite-ignore */ url);
  const criado = modulo.default(THREE);
  const objeto = criado?.objeto ?? criado;
  if (!objeto || !(objeto as THREE.Object3D).isObject3D) throw new Error("o módulo não devolveu um objeto 3D");
  const atualizar = typeof criado?.atualizar === "function" ? criado.atualizar : undefined;
  return {
    objeto,
    atualizar: atualizar
      ? (t: number) => {
          try {
            atualizar(t);
          } catch {
            /* animação quebrada não derruba o holograma */
          }
        }
      : undefined,
  };
}

type ItemGaleria = { id: string; titulo: string; tipo: string; miniatura: string };
let itensGaleria: ItemGaleria[] = [];

function pintarGaleria() {
  const lista = $<HTMLDivElement>(".hg-galeria-itens");
  const grupos: [string, ItemGaleria[]][] = [
    ["Projetos físicos", itensGaleria.filter((i) => i.tipo === "construcao")],
    ["Jarvis", itensGaleria.filter((i) => i.tipo === "cerebro")],
    ["Casa", itensGaleria.filter((i) => i.tipo === "casa")],
    ["Mapas mentais", itensGaleria.filter((i) => i.tipo === "mapa")],
    ["Escaneados", itensGaleria.filter((i) => i.tipo === "scanner")],
    [completa.gerados, itensGaleria.filter((i) => !["pronto", "mapa", "casa", "scanner", "construcao", "cerebro"].includes(i.tipo))],
    ["Prontos", itensGaleria.filter((i) => i.tipo === "pronto")],
  ];
  lista.innerHTML = "";
  for (const [nome, itens] of grupos) {
    if (!itens.length) continue;
    const cabeca = document.createElement("h4");
    cabeca.textContent = nome;
    lista.appendChild(cabeca);
    const grade = document.createElement("div");
    grade.className = "hg-grade";
    for (const item of itens) {
      const bt = document.createElement("button");
      bt.className = "hg-cartao" + (atual?.id === item.id ? " hg-atual" : "");
      bt.title = item.titulo;
      const figura = document.createElement("div");
      figura.className = "hg-mini";
      if (item.miniatura) figura.style.backgroundImage = `url("${item.miniatura}")`;
      const legenda = document.createElement("span");
      legenda.textContent = item.titulo;
      bt.append(figura, legenda);
      bt.addEventListener("click", () => enviar({ tipo: "holo_abrir", id: item.id }));
      grade.appendChild(bt);
    }
    lista.appendChild(grade);
  }
}

ouvir(async (m) => {
  if (m.tipo === "holo_cena") {
    const titulo = String(m.titulo || "");
    $<HTMLSpanElement>(".hg-titulo").textContent = titulo ? ` · ${titulo}` : "";
    document.title = titulo ? `Holograma · ${titulo}` : "Holograma";
    trabalhando(String(m.gerando || ""));
    const id = String(m.id || "");
    try {
      if (m.cena === "pronto") trocarModelo(modeloPronto(String(m.chave)), `pronto:${m.chave}:${m.gerando ? "espera" : ""}`, id, titulo);
      else if (m.cena === "gerado") trocarModelo(await carregarGerado(String(m.url)), String(m.url), id, titulo);
      else if (m.cena === "arquivo") trocarModelo(await carregarArquivo(String(m.url), String(m.formato)), String(m.url), id, titulo);
      else if (m.cena === "cerebro") {
        await Promise.all([prepararFontes(), prepararFontesCerebro()]);
        trocarModelo(criarCerebro(m.dados as DadosCerebro), `cerebro:${Date.now()}`, id, titulo);
      } else await cenas.find((c) => c.nome === m.cena)?.cena.montar(m, id, titulo);
      if (!m.manter_pose) centralizar();
    } catch (erro) {
      aviso(`Não consegui montar esse modelo: ${(erro as Error).message}`, 10);
      if (!atual) trocarModelo(modeloPronto("nucleo"), "pronto:nucleo", "pronto:nucleo", "Núcleo");
    }
    pintarGaleria();
  } else if (m.tipo === "holo_voz") {
    pintarVoz(String(m.estado || "desligado"), Number(m.n || 0));
    cerebro?.voz(String(m.estado || "desligado"), Number(m.n || 0));
  } else if (m.tipo === "holo_gravar") {
    if (m.ligar) gravacao?.iniciar();
    else gravacao?.parar();
  } else if (m.tipo === "holo_tema") {
    aplicarTema(String(m.tema || ""));
  } else if (m.tipo === "holo_trabalho") {
    trabalhando(String(m.texto || ""));
  } else if (m.tipo === "holo_aviso") {
    trabalhando("");
    aviso(String(m.texto || ""), 10);
  } else if (m.tipo === "holo_galeria") {
    itensGaleria = (m.itens as ItemGaleria[]) || [];
    pintarGaleria();
  } else if (m.tipo === "holo_estado_camera") {
    $<HTMLDivElement>(".hg-camera-nome").textContent = m.ativa ? String(m.nome || "") : "";
    if (!m.ativa) aviso(String(m.erro || "A câmera não mandou imagem."), 12);
  } else cenas.forEach((c) => c.cena.receber?.(m));
});

// ------------------------------------------------------------------ voz (o mesmo microfone do Jarvis)
const ROTULO_VOZ: Record<string, string> = { escutando: "Escutando", falando: "Falando", pensando: "Pensando", desligado: "Microfone desligado" };
function pintarVoz(estado: string, nivel: number) {
  vozEl.dataset.estado = estado;
  vozEl.style.setProperty("--n", nivel.toFixed(3));
  (vozEl.querySelector(".hg-voz-rotulo") as HTMLElement).textContent = ROTULO_VOZ[estado] || "";
  (vozEl.querySelector(".hg-interromper") as HTMLElement).hidden = estado !== "falando";
}

// ------------------------------------------------------------------ geometria da tela
/** Ponto da câmera (0..1, já espelhado) → px de CSS no palco. A mão cobre a janela inteira. */
function naTela(p: { x: number; y: number }): { x: number; y: number } {
  const aspecto = quadro ? quadro.width / quadro.height : 16 / 9;
  const escala = Math.max(W / aspecto, H);
  const cw = escala * aspecto, ch = escala;
  return { x: (W - cw) / 2 + p.x * cw, y: (H - ch) / 2 + p.y * ch };
}

/** O holograma na tela: centro e raio em px (para saber se a mão está em cima dele). */
function holoNaTela(): { x: number; y: number; r: number } | null {
  if (!atual) return null;
  const esfera = new THREE.Box3().setFromObject(atual.grupo).getBoundingSphere(new THREE.Sphere());
  if (!isFinite(esfera.radius) || esfera.radius <= 0) return null;
  const centro = esfera.center.clone().project(camera);
  const lado = esfera.center.clone().add(new THREE.Vector3(1, 0, 0).applyQuaternion(camera.quaternion).multiplyScalar(esfera.radius)).project(camera);
  const x = (centro.x * 0.5 + 0.5) * W, y = (-centro.y * 0.5 + 0.5) * H;
  const r = Math.hypot((lado.x * 0.5 + 0.5) * W - x, (-lado.y * 0.5 + 0.5) * H - y);
  return { x, y, r };
}

function emCima(p: { x: number; y: number }, holo = holoNaTela()): boolean {
  // Um pouco de folga: a mão "chega" no holograma antes de encostar no contorno exato.
  return Boolean(holo && Math.hypot(p.x - holo.x, p.y - holo.y) <= holo.r * 0.95 + 24);
}

const raio = new THREE.Raycaster();
raio.params.Points = { threshold: 0.03 };
raio.params.Line = { threshold: 0.02 };

function apontarRaio(p: Ponto) {
  raio.setFromCamera(new THREE.Vector2((p.x / W) * 2 - 1, -(p.y / H) * 2 + 1), camera);
}

function pecaEm(p: { x: number; y: number }): Foco | null {
  if (!atual) return null;
  apontarRaio(p);
  for (const acerto of raio.intersectObject(atual.grupo, true)) {
    if (acerto.object.userData.aresta) continue;
    const foco = atual.pecas.focoDe(acerto.object);
    if (foco) return foco;
  }
  return null;
}

// ------------------------------------------------------------------ foco (peça apontada)
let foco: Foco | null = null;
let focoEnviado = "";
let focoTimer = 0;
const realces = new Map<THREE.Object3D, number>();

function trocarFoco(novo: Foco | null) {
  if (novo?.objeto === foco?.objeto) return;
  foco = novo;
  const chave = novo ? novo.caminho.join(" › ") : "";
  if (chave && chave !== focoEnviado) {
    clearTimeout(focoTimer);
    // Só conta depois de um instante parado na peça: passar o dedo por cima não vira pergunta.
    focoTimer = window.setTimeout(() => {
      focoEnviado = chave;
      enviar({ tipo: "holo_foco", parte: novo!.nome, caminho: novo!.caminho, id: atual?.id || "" });
    }, 350);
  }
}

function pintarFoco(dt: number, onde: { x: number; y: number } | null) {
  // O realce sobe e desce suave, para a troca de peça não piscar.
  if (foco) realces.set(foco.objeto, realces.get(foco.objeto) ?? 0);
  for (const [peca, valor] of realces) {
    const alvoValor = peca === foco?.objeto ? 1 : 0;
    const novo = valor + (alvoValor - valor) * Math.min(1, dt * 10);
    realcar(peca, novo);
    if (novo < 0.01 && alvoValor === 0) {
      realcar(peca, 0);
      realces.delete(peca);
    } else realces.set(peca, novo);
  }
  if (foco && onde) {
    rotulo.hidden = false;
    (rotulo.querySelector("b") as HTMLElement).textContent = foco.nome;
    (rotulo.querySelector("small") as HTMLElement).textContent =
      foco.caminho.length > 2 ? foco.caminho.slice(1, -1).join(" › ") : `Pergunte: “${completa.pergunta}”`;
    rotulo.style.transform = `translate(${Math.min(W - 260, onde.x + 26)}px, ${Math.max(56, onde.y - 34)}px)`;
  } else rotulo.hidden = true;
}

// ------------------------------------------------------------------ pose e controle
const POSE_INICIAL = { escala: 1.25, x: 0, y: 0 };
const pose = { q: new THREE.Quaternion(), escala: POSE_INICIAL.escala, x: 0, y: 0 };
const alvo = { q: new THREE.Quaternion(), escala: POSE_INICIAL.escala, x: 0, y: 0 };
const explosao = { valor: 0, alvo: 0 };
const giro = new THREE.Vector2(); // inércia (rad/s em y e x)
let ultimaMao = 0;
let palmaDesde = 0;
let pegavel = false;

type Pegada =
  | { modo: "" }
  | { modo: "fora"; gesto: Gesto } // fechou a mão longe do holograma: não pega nada até abrir
  | { modo: "girar"; a: { x: number; y: number } }
  | { modo: "mover"; a: { x: number; y: number } }
  | { modo: "zoom"; d0: number; ang0: number; esc0: number; q0: THREE.Quaternion }
  | { modo: "explodir"; d0: number; e0: number }
  | { modo: "peca" | "puxar" }; // da cena que está na tela
let pegada: Pegada = { modo: "" };

function centralizar() {
  const cena = daVez?.centralizar();
  alvo.q.identity();
  if (cena?.inclina) alvo.q.setFromEuler(new THREE.Euler(...cena.inclina, 0, "XYZ"));
  alvo.escala = cena?.escala ?? POSE_INICIAL.escala;
  if (cerebro) {
    // Composição larga (código, cérebro, Sexta): enche a largura sem cortar nada em cima e embaixo.
    const meiaVista = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.position.z;
    alvo.escala = cerebro.raio * Math.min((meiaVista * camera.aspect * 0.95) / cerebro.meiaLargura, (meiaVista * 0.84) / cerebro.meiaAltura);
  }
  alvo.x = POSE_INICIAL.x;
  alvo.y = cena?.y ?? POSE_INICIAL.y;
  explosao.alvo = 0;
  giro.set(0, 0);
}

const EIXO_Y = new THREE.Vector3(0, 1, 0), EIXO_X = new THREE.Vector3(1, 0, 0), EIXO_Z = new THREE.Vector3(0, 0, 1);
function girar(dy: number, dx: number) {
  const inclina = daVez?.girar?.(dy);
  if (inclina) {
    alvo.q.setFromEuler(new THREE.Euler(...inclina, 0, "XYZ"));
    return;
  }
  alvo.q.premultiply(new THREE.Quaternion().setFromAxisAngle(EIXO_Y, dy)).premultiply(new THREE.Quaternion().setFromAxisAngle(EIXO_X, dx)).normalize();
}

let apontando: { x: number; y: number } | null = null;

function controlar(maos: Mao[], dt: number, agora: number) {
  const holo = holoNaTela();
  const pincas = maos.filter((m) => m.gesto === "pinca");
  const punho = maos.find((m) => m.gesto === "punho");
  const palmas = maos.filter((m) => m.gesto === "palma");
  const aponta = maos.find((m) => m.gesto === "aponta");
  if (maos.length) ultimaMao = agora;
  let texto = "";
  let focoMao = false;
  apontando = null;
  // Alguma mão chegando perto do holograma: ele brilha um pouco mais (dá para pegar).
  pegavel = maos.some((m) => (m.gesto === "pinca" || m.gesto === "punho" || m.abertura < 0.9) && emCima(naTela(m.gesto === "punho" ? m.centro : m.pinca), holo));

  daVez?.antesDaMao?.(pincas.length);
  const textoPainel = daVez?.mirar?.(maos, agora) || "";
  const daCena = pincas.length === 1 ? (daVez?.pinca?.(naTela(pincas[0].pinca)) ?? null) : null;
  if (daCena !== null) {
    texto = daCena;
  } else if (pincas.length >= 2) {
    const [a, b] = pincas[0].pinca.x < pincas[1].pinca.x ? [pincas[0], pincas[1]] : [pincas[1], pincas[0]];
    const d = Math.hypot(b.pinca.x - a.pinca.x, b.pinca.y - a.pinca.y);
    const ang = Math.atan2(b.pinca.y - a.pinca.y, b.pinca.x - a.pinca.x);
    if (pegada.modo !== "zoom") {
      // Zoom com as duas mãos só se uma delas já segurava o holograma ou fechou em cima dele.
      const pode = pegada.modo === "girar" || emCima(naTela(a.pinca), holo) || emCima(naTela(b.pinca), holo);
      if (pode) pegada = { modo: "zoom", d0: d, ang0: ang, esc0: alvo.escala, q0: alvo.q.clone() };
    }
    if (pegada.modo === "zoom") {
      alvo.escala = THREE.MathUtils.clamp(pegada.esc0 * (d / Math.max(0.02, pegada.d0)), 0.3, 4);
      if (!daVez?.girar) alvo.q.copy(pegada.q0).premultiply(new THREE.Quaternion().setFromAxisAngle(EIXO_Z, -(ang - pegada.ang0)));
      giro.set(0, 0);
      texto = `Zoom ${Math.round(alvo.escala * 100)}%`;
    } else texto = "Feche a pinça em cima do holograma";
  } else if (pincas.length === 1) {
    const p = naTela(pincas[0].pinca);
    if (pegada.modo === "girar") {
      const dx = (p.x - pegada.a.x) / W, dy = (p.y - pegada.a.y) / H;
      const vel = 6.5;
      girar(dx * vel, dy * vel);
      giro.set((dx * vel) / Math.max(dt, 1e-3), (dy * vel) / Math.max(dt, 1e-3)).clampLength(0, 9);
      pegada = { modo: "girar", a: p };
      texto = "Girando";
    } else if (!(pegada.modo === "fora" && pegada.gesto === "pinca")) {
      pegada = emCima(p, holo) ? { modo: "girar", a: p } : { modo: "fora", gesto: "pinca" };
      texto = pegada.modo === "girar" ? "Agarrado" : "Pinça fora do holograma";
    } else texto = "Pinça fora do holograma";
  } else if (punho) {
    const c = naTela(punho.centro);
    if (pegada.modo === "mover") {
      alvo.x = THREE.MathUtils.clamp(alvo.x + ((c.x - pegada.a.x) / W) * 5.5, -2.4, 2.4);
      alvo.y = THREE.MathUtils.clamp(alvo.y - ((c.y - pegada.a.y) / H) * 3.6, -1.2, 1.4);
      pegada = { modo: "mover", a: c };
      giro.set(0, 0);
      texto = "Movendo";
    } else if (!(pegada.modo === "fora" && pegada.gesto === "punho")) {
      pegada = emCima(c, holo) ? { modo: "mover", a: c } : { modo: "fora", gesto: "punho" };
      texto = pegada.modo === "mover" ? "Agarrado" : "Punho fora do holograma";
    } else texto = "Punho fora do holograma";
  } else if (palmas.length >= 2) {
    const d = Math.hypot(palmas[0].centro.x - palmas[1].centro.x, palmas[0].centro.y - palmas[1].centro.y);
    if (pegada.modo !== "explodir") pegada = { modo: "explodir", d0: d, e0: explosao.alvo };
    explosao.alvo = THREE.MathUtils.clamp(pegada.e0 + (d - pegada.d0) * 2.6, 0, 1);
    texto = explosao.alvo > 0.03 ? `Vista explodida ${Math.round(explosao.alvo * 100)}%` : "Afaste as mãos para explodir";
    palmaDesde = 0;
  } else {
    pegada = { modo: "" };
    if (textoPainel) {
      // Mão em cima do painel: ela está escolhendo um botão, não mirando o que está atrás.
      daVez?.semApontar?.();
      texto = textoPainel;
    } else if (aponta) {
      apontando = naTela(aponta.ponta);
      trocarFoco(pecaEm(apontando));
      texto = foco ? foco.nome : "Aponte para uma peça";
      texto = daVez?.apontar?.(apontando, agora) || texto;
    } else {
      // Onde só apontar já faz algo, a mão aberta também aponta.
      const aberta = daVez?.apontar ? maos.find((m) => m.gesto === "livre" || m.gesto === "palma") : undefined;
      const t = (aberta && daVez?.apontar?.(naTela(aberta.ponta), agora)) || "";
      if (t) {
        focoMao = true;
        texto = t;
      } else daVez?.semApontar?.();
    }
    if (palmas.length === 1 && !textoPainel && !focoMao) {
      if (!palmaDesde) palmaDesde = agora;
      const falta = 1.1 - (agora - palmaDesde);
      texto = falta > 0 ? "Segure a palma para centralizar" : "Centralizado";
      if (falta <= 0 && falta > -dt * 1.5) centralizar();
    }
  }
  if (palmas.length !== 1) palmaDesde = 0;
  if (!aponta && !mouseFoco && !focoMao) trocarFoco(null);

  // Sem pegar: a inércia acaba e, depois de um tempo sem mão, ele gira devagar sozinho.
  if (apontando || apontandoMouse) giro.set(0, 0);
  if (pegada.modo !== "girar" && !apontando && !apontandoMouse) {
    if (giro.lengthSq() > 1e-4) {
      girar(giro.x * dt, giro.y * dt);
      giro.multiplyScalar(Math.pow(0.12, dt));
    } else if (agora - ultimaMao > 2.5 && !mouseFoco && !daVez?.parada && !cerebro) girar(0.18 * dt, 0);
  }
  if (estadoEl.textContent !== texto) estadoEl.textContent = texto;
  estadoEl.hidden = !texto;
  estadoEl.dataset.ativo = pegada.modo;
}

// Mouse também controla: arrastar gira, roda dá zoom, passar por cima mostra a peça.
let arraste: { x: number; y: number } | null = null;
let mouseFoco = false;
palco.addEventListener("mousedown", (e) => {
  if (e.button !== 0) return;
  arrastou = 0;
  const r = palco.getBoundingClientRect();
  if (daVez?.agarrar?.({ x: e.clientX - r.left, y: e.clientY - r.top })) return;
  arraste = { x: e.clientX, y: e.clientY };
});
let arrastou = 0;
palco.addEventListener("click", (e) => {
  if (arrastou > 6) return;
  const r = palco.getBoundingClientRect();
  daVez?.clicar?.({ x: e.clientX - r.left, y: e.clientY - r.top });
});
addEventListener("mouseup", () => {
  arraste = null;
  daVez?.largar?.();
});
addEventListener("mousemove", (e) => {
  const r = palco.getBoundingClientRect();
  const p = { x: e.clientX - r.left, y: e.clientY - r.top };
  if (daVez?.arrastar?.(p)) {
    arrastou = 100;
    return;
  }
  if (arraste) {
    arrastou += Math.abs(e.clientX - arraste.x) + Math.abs(e.clientY - arraste.y);
    girar((e.clientX - arraste.x) * 0.008, (e.clientY - arraste.y) * 0.008);
    arraste = { x: e.clientX, y: e.clientY };
    ultimaMao = relogio.getElapsedTime();
    return;
  }
  if ((e.target as HTMLElement).closest(".hg-bancada")) {
    mouseFoco = false;
    apontandoMouse = null;
    trocarFoco(null);
    return;
  }
  const achado = pecaEm(p);
  mouseFoco = Boolean(achado);
  if (achado) {
    apontandoMouse = p;
    trocarFoco(achado);
  } else apontandoMouse = null;
});
let apontandoMouse: { x: number; y: number } | null = null;
palco.addEventListener("mouseleave", () => ((mouseFoco = false), (apontandoMouse = null)));
palco.addEventListener("wheel", (e) => (alvo.escala = THREE.MathUtils.clamp(alvo.escala * Math.pow(0.999, e.deltaY), 0.3, 4)), { passive: true });
palco.addEventListener("dblclick", centralizar);

// ------------------------------------------------------------------ câmera e mão
let maos: Mao[] = [];
let maosFalsas: { maos: Mao[]; ate: number } | null = null; // bancada de testes
let rastreador: HandLandmarker | null = null;
const leitor = new LeitorDeGestos();
let ultimoTs = 0;

async function lacoCamera() {
  try {
    rastreador = await criarRastreador();
  } catch (erro) {
    aviso(`O rastreador de mão não carregou: ${(erro as Error).message}. O mouse continua funcionando.`, 15);
  }
  let falhas = 0;
  for (;;) {
    const inicio = performance.now();
    try {
      const resposta = await fetch(`jarvis://app/midia/holo?t=${inicio}`, { cache: "no-store" });
      if (!resposta.ok) throw new Error(String(resposta.status));
      const bitmap = await createImageBitmap(await resposta.blob());
      quadro?.close();
      quadro = bitmap;
      falhas = 0;
      if (rastreador) {
        const ts = Math.max(ultimoTs + 1, performance.now());
        ultimoTs = ts;
        const r = rastreador.detectForVideo(bitmap, ts);
        const lados = (r.handedness || []).map((c) => c[0]?.categoryName || "");
        maos = leitor.ler(r.landmarks, lados, bitmap.width / bitmap.height);
      }
    } catch {
      falhas += 1;
      maos = [];
      if (falhas === 40) aviso("A câmera ainda não mandou imagem. Confira se ela está ligada nos ajustes.", 10);
    }
    const passou = performance.now() - inicio;
    await new Promise((ok) => setTimeout(ok, Math.max(4, 33 - passou)));
  }
}

function maosAgora(): Mao[] {
  if (maosFalsas && performance.now() < maosFalsas.ate) return maosFalsas.maos;
  maosFalsas = null;
  return maos;
}

// ------------------------------------------------------------------ cursor holográfico
const rastros = new Map<string, { x: number; y: number }[]>();

function brilhoEm(x: number, y: number, r: number, cor: string, alfa: number) {
  const g = ctx.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, `rgba(${cor},${alfa})`);
  g.addColorStop(0.35, `rgba(${cor},${alfa * 0.45})`);
  g.addColorStop(1, `rgba(${cor},0)`);
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
}

function hexagono(x: number, y: number, r: number, cheio: boolean, cor: string) {
  ctx.beginPath();
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2 + Math.PI / 6;
    i ? ctx.lineTo(x + Math.cos(a) * r, y + Math.sin(a) * r) : ctx.moveTo(x + Math.cos(a) * r, y + Math.sin(a) * r);
  }
  ctx.closePath();
  ctx.strokeStyle = `rgba(${cor},0.85)`;
  ctx.lineWidth = 2;
  ctx.stroke();
  if (cheio) {
    ctx.fillStyle = `rgba(${cor},0.18)`;
    ctx.fill();
  }
}

const MARFIM = "244,241,247", CINZA = "150,150,165";
const rgb = (c: THREE.Color) => `${Math.round(c.r * 255)},${Math.round(c.g * 255)},${Math.round(c.b * 255)}`;

function desenharCursor(lista: Mao[], t: number) {
  ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
  ctx.clearRect(0, 0, W, H);
  ctx.globalCompositeOperation = "lighter";
  const vistas = new Set<string>();
  for (const mao of lista) {
    vistas.add(mao.id);
    const segurando = (pegada.modo === "girar" || pegada.modo === "zoom") && mao.gesto === "pinca";
    const movendo = pegada.modo === "mover" && mao.gesto === "punho";
    const fora = pegada.modo === "fora";
    const cor = segurando ? MARFIM : movendo ? rgb(tema().acento2) : fora ? CINZA : rgb(tema().acento);
    const centro = naTela(mao.centro);
    // Presença da mão: um brilho difuso na palma, sem desenhar a mão.
    brilhoEm(centro.x, centro.y, 60, cor, 0.04);
    // Rastro das pontas do polegar e do indicador.
    const ponta = naTela(mao.ponta), polegar = naTela(mao.pontos[4]);
    const rastro = rastros.get(mao.id) || [];
    rastro.push(ponta);
    while (rastro.length > 10) rastro.shift();
    rastros.set(mao.id, rastro);
    for (let i = 1; i < rastro.length; i++) {
      ctx.strokeStyle = `rgba(${cor},${(i / rastro.length) * 0.35})`;
      ctx.lineWidth = 1 + (i / rastro.length) * 2;
      ctx.beginPath();
      ctx.moveTo(rastro[i - 1].x, rastro[i - 1].y);
      ctx.lineTo(rastro[i].x, rastro[i].y);
      ctx.stroke();
    }
    // Pontas dos dedos: o polegar e o indicador acesos, os outros só um sinal.
    for (const k of [12, 16, 20]) {
      const p = naTela(mao.pontos[k]);
      brilhoEm(p.x, p.y, 9, cor, 0.35);
    }
    brilhoEm(polegar.x, polegar.y, 13, cor, 0.7);
    brilhoEm(ponta.x, ponta.y, 14, mao.gesto === "aponta" ? MARFIM : cor, 0.8);

    if (mao.gesto === "pinca" || mao.abertura < 0.9) {
      // O anel que fecha com a pinça: o raio acompanha a distância polegar–indicador.
      const meio = naTela(mao.pinca);
      const r = Math.max(9, Math.hypot(ponta.x - polegar.x, ponta.y - polegar.y) / 2 + 6);
      ctx.lineWidth = segurando ? 2.5 : 1.5;
      ctx.strokeStyle = `rgba(${cor},${mao.gesto === "pinca" ? 0.95 : 0.45})`;
      if (fora && mao.gesto === "pinca") ctx.setLineDash([4, 5]);
      ctx.beginPath();
      ctx.arc(meio.x, meio.y, r, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);
      if (segurando) {
        brilhoEm(meio.x, meio.y, r * 1.6, rgb(tema().acento), 0.25);
        const pulso = (t * 1.6) % 1;
        ctx.strokeStyle = `rgba(${cor},${0.6 * (1 - pulso)})`;
        ctx.beginPath();
        ctx.arc(meio.x, meio.y, r + pulso * 26, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
    if (mao.gesto === "punho") hexagono(centro.x, centro.y, 26, movendo, cor);
    if (mao.gesto === "aponta") {
      // Mira: dois traços em volta da ponta do dedo.
      ctx.strokeStyle = `rgba(${MARFIM},0.8)`;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(ponta.x, ponta.y, 14, -0.6, 0.6);
      ctx.moveTo(ponta.x + Math.cos(Math.PI - 0.6) * 14, ponta.y + Math.sin(Math.PI - 0.6) * 14);
      ctx.arc(ponta.x, ponta.y, 14, Math.PI - 0.6, Math.PI + 0.6);
      ctx.stroke();
    }
  }
  for (const id of [...rastros.keys()]) if (!vistas.has(id)) rastros.delete(id);

  const palmas = lista.filter((m) => m.gesto === "palma");
  if (palmas.length >= 2) {
    // Explodir: um fio pontilhado entre as palmas.
    const a = naTela(palmas[0].centro), b = naTela(palmas[1].centro);
    ctx.setLineDash([3, 7]);
    ctx.strokeStyle = `rgba(${rgb(tema().acento2)},0.7)`;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.stroke();
    ctx.setLineDash([]);
  } else if (palmaDesde && palmas.length === 1) {
    // Palma parada: anel que enche até centralizar.
    const c = naTela(palmas[0].centro);
    const f = Math.min(1, (relogio.getElapsedTime() - palmaDesde) / 1.1);
    ctx.strokeStyle = `rgba(${MARFIM},0.9)`;
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(c.x, c.y, 40, -Math.PI / 2, -Math.PI / 2 + f * Math.PI * 2);
    ctx.stroke();
  }
  ctx.globalCompositeOperation = "source-over";
}

function desenharPrevia(lista: Mao[]) {
  if (!quadro || caixaPrevia.classList.contains("hg-escondida")) return;
  if (Math.abs(aspectoPrevia() - aspectoAplicado) > 0.01) aplicarPrevia(); // chegou o primeiro quadro
  const w = Math.round(telaPrevia.clientWidth * devicePixelRatio), h = Math.round(telaPrevia.clientHeight * devicePixelRatio);
  if (telaPrevia.width !== w) telaPrevia.width = w;
  if (telaPrevia.height !== h) telaPrevia.height = h;
  const c = (cortando ? null : previa.corte) || { x: 0, y: 0, w: 1, h: 1 };
  const iw = quadro.width, ih = quadro.height;
  // O corte está em coordenadas espelhadas (como aparece); a imagem da câmera não é espelhada.
  ctxPrevia.save();
  ctxPrevia.translate(w, 0);
  ctxPrevia.scale(-1, 1);
  ctxPrevia.drawImage(quadro, (1 - c.x - c.w) * iw, c.y * ih, c.w * iw, c.h * ih, 0, 0, w, h);
  ctxPrevia.restore();
  ctxPrevia.strokeStyle = "rgba(255,79,139,0.9)";
  ctxPrevia.lineWidth = 1.5 * devicePixelRatio;
  const X = (x: number) => ((x - c.x) / c.w) * w, Y = (y: number) => ((y - c.y) / c.h) * h;
  for (const mao of lista) {
    ctxPrevia.beginPath();
    for (const [a, b] of OSSOS) {
      ctxPrevia.moveTo(X(mao.pontos[a].x), Y(mao.pontos[a].y));
      ctxPrevia.lineTo(X(mao.pontos[b].x), Y(mao.pontos[b].y));
    }
    ctxPrevia.stroke();
  }
  if (cortando && selecao && selecao.w > 0 && selecao.h > 0) {
    // Escurece o que vai sair e marca o que fica.
    const sx = selecao.x * w, sy = selecao.y * h, sw = selecao.w * w, sh = selecao.h * h;
    ctxPrevia.fillStyle = "rgba(0,0,0,0.55)";
    ctxPrevia.fillRect(0, 0, w, sy);
    ctxPrevia.fillRect(0, sy + sh, w, h - sy - sh);
    ctxPrevia.fillRect(0, sy, sx, sh);
    ctxPrevia.fillRect(sx + sw, sy, w - sx - sw, sh);
    ctxPrevia.setLineDash([6 * devicePixelRatio, 4 * devicePixelRatio]);
    ctxPrevia.strokeStyle = "rgba(255,255,255,0.9)";
    ctxPrevia.strokeRect(sx, sy, sw, sh);
    ctxPrevia.setLineDash([]);
  }
}

// ------------------------------------------------------------------ miniatura para a galeria
let miniaturaPedida = false;

function talvezMiniatura(t: number) {
  if (!atual || miniaturaPedida || t - atual.nascido < (cerebro ? 5.5 : 2.4) || !atual.id) return;
  const item = itensGaleria.find((i) => i.id === atual!.id);
  if (!item || item.miniatura) return;
  miniaturaPedida = true;
  // Logo depois de desenhar, o quadro ainda está no canvas: recorta um quadrado do centro.
  const fonte = render.domElement;
  const lado = Math.min(fonte.width, fonte.height) * 0.8;
  const mini = document.createElement("canvas");
  mini.width = mini.height = 240;
  mini.getContext("2d")!.drawImage(fonte, (fonte.width - lado) / 2, (fonte.height - lado) / 2 - fonte.height * 0.05, lado, lado, 0, 0, 240, 240);
  enviar({ tipo: "holo_miniatura", id: atual.id, png: mini.toDataURL("image/jpeg", 0.82) });
}

// ------------------------------------------------------------------ quadro a quadro
const relogio = new THREE.Clock();
let anterior = 0;
// Tempo do modelo: as animações dele (órbitas, giro próprio, batida) param enquanto a mão
// aponta ou segura, para dar para mirar uma peça. Volta suave quando a mão solta.
let tempoModelo = 0;
let ritmo = 1;
let balanco = 0;

function quadroAQuadro() {
  requestAnimationFrame(quadroAQuadro);
  const t = relogio.getElapsedTime();
  const dt = Math.min(0.1, t - anterior);
  anterior = t;
  const lista = maosAgora();
  controlar(lista, dt, t);
  const parado = Boolean(apontando || apontandoMouse || foco || daVez?.aberta?.()) || ["girar", "mover", "zoom", "explodir", "puxar"].includes(pegada.modo);
  ritmo += ((parado ? 0 : 1) - ritmo) * Math.min(1, dt * 7);
  tempoModelo += dt * ritmo;
  balanco += dt * ritmo;
  // A pose real persegue o alvo: o movimento fica liso mesmo com a câmera a 30 quadros.
  const k = 1 - Math.pow(0.0008, dt);
  pose.q.slerp(alvo.q, k);
  pose.escala += (alvo.escala - pose.escala) * k;
  pose.x += (alvo.x - pose.x) * k;
  pose.y += (alvo.y - pose.y) * k;
  if (cerebro) {
    suporte.quaternion.identity();
    cerebro.giro.quaternion.copy(pose.q);
  } else suporte.quaternion.copy(pose.q);
  suporte.scale.setScalar(pose.escala);
  suporte.position.set(pose.x, pose.y + Math.sin(balanco * 1.3) * 0.035, 0);
  const brilhoBase = atual && aparenciaDoModelo(atual.modelo) === "realista" ? 0.09 : BRILHO;
  brilho.strength += ((pegavel || pegada.modo === "girar" || pegada.modo === "mover" ? brilhoBase + 0.06 : brilhoBase) - brilho.strength) * Math.min(1, dt * 8);
  projetor.atualizar(t);
  if (atual) {
    atual.comum.uTempo.value = t;
    atual.comum.uRevelar.value = Math.min(1, (t - atual.nascido) / 1.4);
    atual.modelo.atualizar?.(tempoModelo);
    explosao.valor += (explosao.alvo - explosao.valor) * Math.min(1, dt * 6);
    atual.pecas.explodir(explosao.valor);
    daVez?.quadro?.(dt);
  }
  if (saindo) {
    const idade = atual ? t - atual.nascido : 1;
    saindo.comum.uTempo.value = t;
    saindo.comum.uRevelar.value = Math.max(0, 1 - idade / 0.7);
    if (idade > 0.7) {
      removerModelo(saindo);
      saindo = null;
    }
  }
  pintarFoco(dt, apontando || apontandoMouse);
  composer.render();
  talvezMiniatura(t);
  desenharCursor(lista, t);
  desenharPrevia(lista);
  if (gravacao?.gravando()) gravacao.quadro();
}

// ------------------------------------------------------------------ gravação (vídeo da cena)
const gravacao = completa.gravacao?.criar(emprestado);
function alternarGravacao() {
  if (gravacao?.gravando()) gravacao.parar();
  else gravacao?.iniciar();
}

// ------------------------------------------------------------------ bancada de testes
type Simulada = { gesto: Gesto; x: number; y: number; abertura?: number; id?: string };
(window as unknown as Record<string, unknown>).__holograma = () => ({
  rastreador: Boolean(rastreador),
  quadro: quadro ? [quadro.width, quadro.height] : null,
  maos: maosAgora().map((m) => m.gesto),
  modelo: atual?.chave || "",
  id: atual?.id || "",
  aparencia,
  pecas: atual?.pecas.partes.length || 0,
  estado: estadoEl.textContent,
  pegada: pegada.modo,
  foco: foco?.caminho.join(" › ") || "",
  explosao: Number(explosao.alvo.toFixed(2)),
  detalhe: "",
  puxados: 0,
  ...daVez?.diagnostico?.(),
  gravando: Boolean(gravacao?.gravando()),
  tempoModelo: Number(tempoModelo.toFixed(2)),
  escala: Number(alvo.escala.toFixed(2)),
  holo: holoNaTela(),
});
(window as unknown as Record<string, unknown>).__holoDebug = { brilho, render, cena, piso, projetor, composer };
/** Mãos de mentira por alguns segundos: x, y em 0..1 da tela (já espelhada). */
(window as unknown as Record<string, unknown>).__holoSimular =(lista: Simulada[], segundos = 1) => {
  const aspecto = quadro ? quadro.width / quadro.height : 16 / 9;
  const escala = Math.max(W / aspecto, H);
  const cw = escala * aspecto, ch = escala;
  const daTela = (x: number, y: number) => ({ x: (x * W - (W - cw) / 2) / cw, y: (y * H - (H - ch) / 2) / ch, z: 0 });
  maosFalsas = {
    ate: performance.now() + segundos * 1000,
    maos: lista.map((s, i) => {
      const p = daTela(s.x, s.y);
      return { id: s.id || `sim${i}`, pontos: Array.from({ length: 21 }, () => ({ ...p })), gesto: s.gesto, pinca: p, ponta: p, centro: p, abertura: s.abertura ?? (s.gesto === "pinca" ? 0.2 : 1.2) };
    }),
  };
};

// ------------------------------------------------------------------ começo
trocarModelo(modeloPronto("nucleo"), "pronto:nucleo", "pronto:nucleo", "Núcleo");
aplicarTema(temaNome);
quadroAQuadro();
conectar().then(() => {
  enviar({ tipo: "pronto" });
  void lacoCamera();
});
