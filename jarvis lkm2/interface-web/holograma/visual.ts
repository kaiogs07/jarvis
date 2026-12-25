// O "jeito de holograma": qualquer modelo (pronto, gerado por agente ou arquivo) passa por aqui.
// Contraste antes de brilho: corpo translúcido escuro, borda (fresnel) e arestas acesas, cada peça
// com a sua cor do tema. Sem mistura aditiva no corpo: peças sobrepostas não estouram em branco.
import * as THREE from "three";
import { aplicarSuperficieScanner } from "./scanner-visual";
import { aplicarRealismo, lembrarMateriais, pintarFisico, realcarFisico, restaurarMateriais } from "./realismo";
export type Aparencia = "realista" | "holografica";

const cor = (hex: string) => new THREE.Color(hex);

const FONTE_TITULO = '"Unbounded Variable", "Sora Variable", "Segoe UI", sans-serif';
const FONTE_TEXTO = '"Sora Variable", "Inter Variable", "Segoe UI", sans-serif';

/** Espera as fontes do projeto antes de desenhar texto no canvas (senão sai na fonte do sistema). */
export async function prepararFontes(): Promise<void> {
  try {
    await Promise.all([
      document.fonts.load(`600 40px ${FONTE_TITULO}`),
      document.fonts.load(`600 32px ${FONTE_TEXTO}`),
      document.fonts.load(`500 28px ${FONTE_TEXTO}`),
    ]);
  } catch {
    /* sem a fonte, vale a do sistema */
  }
}

export const COR = {
  rosa: cor("#ff5c97"),
  lilas: cor("#a98bff"),
  coral: cor("#ff8f5e"),
  marfim: cor("#f4f1f7"),
  noite: cor("#030307"),
};

export type Tema = { titulo: string; partes: THREE.Color[]; acento: THREE.Color; acento2: THREE.Color };

/** Temas de cor. As peças pegam a cor do tema mais perto da cor que o modelo deu a elas. */
export const TEMAS: Record<string, Tema> = {
  espectro: {
    titulo: "Espectro",
    partes: ["#3fd8ff", "#a98bff", "#ffb454", "#4dffc3", "#ff5c97", "#5b8cff", "#ffe27a"].map(cor),
    acento: cor("#3fd8ff"),
    acento2: cor("#a98bff"),
  },
  sexta: {
    titulo: "Rosa", // na completa leva o nome dela
    partes: ["#ff5c97", "#a98bff", "#ff8f5e", "#ffc2d6", "#7d6bff", "#ff6fd8"].map(cor),
    acento: cor("#ff5c97"),
    acento2: cor("#a98bff"),
  },
  ciano: {
    titulo: "Ciano",
    partes: ["#3fd8ff", "#5b8cff", "#8ff3ff", "#4dffc3", "#a9c4ff", "#2fa8ff"].map(cor),
    acento: cor("#3fd8ff"),
    acento2: cor("#5b8cff"),
  },
  ambar: {
    titulo: "Âmbar",
    partes: ["#ffb454", "#ff8a3d", "#ffd38a", "#ff6a4d", "#ffe9c2", "#ffcf5c"].map(cor),
    acento: cor("#ffb454"),
    acento2: cor("#ff6a4d"),
  },
};
export const ORDEM_TEMAS = ["espectro", "sexta", "ciano", "ambar"];

/** Uniformes compartilhados por todos os materiais de um modelo (tempo e materialização). */
export type Comum = { uTempo: { value: number }; uRevelar: { value: number } };

export function novoComum(): Comum {
  return { uTempo: { value: 0 }, uRevelar: { value: 0 } };
}

const VERTICE = /* glsl */ `
  varying vec3 vNormal;
  varying vec3 vVista;
  varying vec3 vMundo;
  void main() {
    vec4 local = vec4(position, 1.0);
    vec3 n = normal;
    #ifdef USE_INSTANCING
      local = instanceMatrix * local;
      n = mat3(instanceMatrix) * n;
    #endif
    vec4 mundo = modelMatrix * local;
    vMundo = mundo.xyz;
    vNormal = normalize(mat3(modelMatrix) * n);
    vVista = normalize(cameraPosition - mundo.xyz);
    gl_Position = projectionMatrix * viewMatrix * mundo;
  }
`;

const FRAGMENTO = /* glsl */ `
  uniform float uTempo;
  uniform float uRevelar;
  uniform vec3 uCor;
  uniform float uFator;
  uniform float uRealce;
  varying vec3 vNormal;
  varying vec3 vVista;
  varying vec3 vMundo;
  void main() {
    float limite = mix(-1.6, 1.6, uRevelar);
    if (vMundo.y > limite) discard;
    vec3 n = normalize(vNormal);
    float lado = gl_FrontFacing ? 1.0 : 0.3;
    if (!gl_FrontFacing) n = -n;
    float fresnel = pow(1.0 - clamp(abs(dot(n, normalize(vVista))), 0.0, 1.0), 2.0);
    float varredura = 0.86 + 0.14 * sin(vMundo.y * 170.0 - uTempo * 4.0);
    float faixa = 1.0 - smoothstep(0.0, 0.035, abs(fract(vMundo.y * 1.4 - uTempo * 0.28) - 0.5));
    float tremor = 0.96 + 0.04 * sin(uTempo * 31.0 + vMundo.x * 4.0);
    vec3 c = uCor * (0.16 + fresnel * 0.95) * varredura + uCor * faixa * 0.18;
    float alfa = (0.045 + fresnel * 0.5) * varredura * tremor * uFator * lado;
    // Peça apontada: clareia na própria cor e fica mais opaca, sem virar branco.
    c = mix(c, mix(uCor, vec3(1.0), 0.3) * (0.55 + fresnel * 0.8), uRealce * 0.7);
    alfa += uRealce * 0.16;
    float borda = smoothstep(0.06, 0.0, limite - vMundo.y);
    c += uCor * borda * 1.2;
    gl_FragColor = vec4(c, clamp(alfa + borda * 0.5, 0.0, 0.92));
  }
`;

function materialHolograma(comum: Comum, fator: number): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: {
      uTempo: comum.uTempo,
      uRevelar: comum.uRevelar,
      uCor: { value: COR.rosa.clone() },
      uFator: { value: fator },
      uRealce: { value: 0 },
    },
    vertexShader: VERTICE,
    fragmentShader: FRAGMENTO,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.NormalBlending,
  });
}

function corOriginal(material: THREE.Material | THREE.Material[] | undefined): THREE.Color | null {
  const m = Array.isArray(material) ? material[0] : material;
  const c = (m as THREE.MeshBasicMaterial | undefined)?.color;
  return c ? c.clone() : null;
}

/** A cor do tema para uma peça: a de matiz mais próximo da cor original; cinza e branco vão pela ordem. */
function corNoTema(original: THREE.Color | null, indice: number, tema: Tema): THREE.Color {
  const lista = tema.partes;
  if (!original) return lista[indice % lista.length].clone();
  const hsl = { h: 0, s: 0, l: 0 };
  original.getHSL(hsl);
  // Branco continua branco (Lua, elétron); cinza pega uma cor do tema pela ordem.
  if (hsl.s < 0.18) return hsl.l > 0.8 ? COR.marfim.clone().lerp(lista[indice % lista.length], 0.18) : lista[indice % lista.length].clone();
  let melhor = lista[0], distancia = 9;
  for (const c of lista) {
    const h2 = { h: 0, s: 0, l: 0 };
    c.getHSL(h2);
    const d = Math.min(Math.abs(h2.h - hsl.h), 1 - Math.abs(h2.h - hsl.h));
    if (d < distancia) {
      distancia = d;
      melhor = c;
    }
  }
  return melhor.clone();
}

/** Troca os materiais do modelo pelo visual de holograma e acende as arestas. Cores: pintar(). */
export function aplicarVisual(objeto: THREE.Object3D, comum: Comum, tema: Tema, aparencia: Aparencia = "holografica"): void {
  lembrarMateriais(objeto);
  restaurarMateriais(objeto);
  if (objeto.userData.escaneado && aparencia === "holografica") { aplicarSuperficieScanner(objeto, comum, tema); return; }
  if (aparencia === "realista") { aplicarRealismo(objeto, comum, tema); return; }
  const malhas: THREE.Mesh[] = [];
  let indice = 0;
  objeto.traverse((filho) => {
    // Letreiros e imagens (casa: tela da TV, nomes dos cômodos) guardam o próprio material.
    if (filho.userData.manter) return;
    filho.userData.corOriginal = corOriginal((filho as THREE.Mesh).material as THREE.Material);
    filho.userData.indice = indice++;
    if ((filho as THREE.Mesh).isMesh) malhas.push(filho as THREE.Mesh);
    else if ((filho as THREE.Points).isPoints) {
      const p = filho as THREE.Points;
      const antigo = p.material as THREE.PointsMaterial;
      p.material = new THREE.PointsMaterial({
        size: antigo?.size && antigo.size < 0.2 ? antigo.size : 0.02,
        vertexColors: Boolean(antigo?.vertexColors),
        transparent: true,
        opacity: 0.85,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        sizeAttenuation: true,
      });
    } else if ((filho as THREE.Line).isLine) {
      (filho as THREE.Line).material = new THREE.LineBasicMaterial({
        transparent: true,
        opacity: 0.55,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      });
    }
  });
  let triangulos = 0;
  for (const m of malhas) {
    const g = m.geometry as THREE.BufferGeometry;
    triangulos += (g.index ? g.index.count : g.attributes.position?.count ?? 0) / 3;
  }
  // Arestas só quando o modelo não é pesado (arquivo grande vira só a borda).
  const arestas = triangulos < 250_000;
  const fator = THREE.MathUtils.clamp(Math.sqrt(30 / Math.max(1, malhas.length)), 0.45, 1);
  // Arestas somam luz: em modelo com muitas peças, cada uma fica mais fraca para o centro não estourar.
  const fatorAresta = THREE.MathUtils.clamp(Math.sqrt(15 / Math.max(1, malhas.length)), 0.22, 1);
  for (const m of malhas) {
    m.material = materialHolograma(comum, fator);
    m.castShadow = false; m.receiveShadow = false;
    m.renderOrder = 1;
    if (arestas && !(m as THREE.InstancedMesh).isInstancedMesh) {
      const linhas = new THREE.LineSegments(
        new THREE.EdgesGeometry(m.geometry, 30),
        new THREE.LineBasicMaterial({
          transparent: true,
          opacity: 0.62 * fatorAresta,
          depthWrite: false,
          blending: THREE.AdditiveBlending,
        }),
      );
      linhas.renderOrder = 2;
      linhas.userData.aresta = true;
      linhas.userData.visual = true;
      linhas.userData.base = (linhas.material as THREE.LineBasicMaterial).opacity;
      m.add(linhas);
    }
  }
  pintar(objeto, tema);
}

/** Aplica (ou troca) o tema de cor de um modelo já com o visual de holograma. */
export function pintar(objeto: THREE.Object3D, tema: Tema): void {
  objeto.traverse((filho) => {
    if (filho.userData.aresta || filho.userData.manter) return;
    const c = filho.userData.escaneado ? tema.acento.clone() : corNoTema(filho.userData.corOriginal ?? null, filho.userData.indice ?? 0, tema);
    const material = (filho as THREE.Mesh).material as THREE.Material | undefined;
    if (!material) return;
    if (Array.isArray(material)) { for (const m of material) pintarFisico(m, tema); return; }
    if (pintarFisico(material, tema)) return;
    const sombra = material as THREE.ShaderMaterial;
    if (sombra.uniforms?.uCor) {
      sombra.uniforms.uCor.value.copy(c);
      for (const f of filho.children) {
        if (f.userData.aresta) ((f as THREE.LineSegments).material as THREE.LineBasicMaterial).color.copy(c).lerp(COR.marfim, 0.2);
      }
    } else if ((material as THREE.PointsMaterial).color) {
      const m = material as THREE.PointsMaterial | THREE.LineBasicMaterial;
      if ((m as THREE.PointsMaterial).vertexColors) m.color.setRGB(1, 1, 1);
      else m.color.copy(c);
      m.userData.baseCor = m.color.clone();
    }
  });
}

/** Acende (0..1) uma peça e tudo que está dentro dela: malhas pelo shader, linhas pela cor e opacidade. */
export function realcar(peca: THREE.Object3D, valor: number): void {
  // Cenas com realce próprio (o cérebro: o lobo acende e o cartão abre) cuidam disso sozinhas.
  if (typeof peca.userData.realcar === "function") {
    peca.userData.realcar(valor);
    return;
  }
  peca.traverse((filho) => {
    const material = (filho as THREE.Mesh).material as THREE.Material | undefined;
    if (!material || filho.userData.manter) return;
    if (Array.isArray(material)) { for (const m of material) realcarFisico(m, valor); return; }
    if (realcarFisico(material, valor)) return;
    const sombra = material as THREE.ShaderMaterial;
    if (sombra.uniforms?.uRealce) sombra.uniforms.uRealce.value = valor;
    else if (filho.userData.aresta) {
      const linha = material as THREE.LineBasicMaterial;
      linha.opacity = filho.userData.base + (0.95 - filho.userData.base) * valor;
    } else if ((material as THREE.PointsMaterial).color) {
      const m = material as THREE.PointsMaterial | THREE.LineBasicMaterial;
      m.userData.baseCor ??= m.color.clone();
      m.color.copy(m.userData.baseCor).lerp(COR.marfim, valor * 0.45);
    }
  });
}

/** Centraliza e põe o modelo dentro de uma esfera de raio 1. */
export function normalizar(objeto: THREE.Object3D): THREE.Group {
  const caixa = new THREE.Box3().setFromObject(objeto);
  const grupo = new THREE.Group();
  if (caixa.isEmpty()) {
    grupo.add(objeto);
    return grupo;
  }
  const centro = caixa.getCenter(new THREE.Vector3());
  const raio = caixa.getBoundingSphere(new THREE.Sphere()).radius || 1;
  objeto.position.sub(centro);
  const casca = new THREE.Group();
  casca.add(objeto);
  casca.scale.setScalar(1 / raio);
  grupo.add(casca);
  return grupo;
}

type Pintavel = { material: THREE.Material & { color: THREE.Color }; qual: "acento" | "acento2" };

/** O projetor: anéis finos girando na base, um feixe quase invisível e poucas partículas subindo. */
export function criarProjetor(): { objeto: THREE.Group; atualizar: (t: number) => void; pintar: (tema: Tema) => void } {
  const grupo = new THREE.Group();
  grupo.position.y = -1.35;
  const pintaveis: Pintavel[] = [];
  const aneis: THREE.Mesh[] = [];
  (
    [
      [0.56, 0.585, "acento", 0.75, 1],
      [0.78, 0.79, "acento2", 0.4, 0.8],
      [1.05, 1.06, "acento", 0.25, 1],
      [1.3, 1.305, "acento2", 0.18, 0.65],
    ] as const
  ).forEach(([dentro, fora, qual, opacidade, arco], i) => {
    const material = new THREE.MeshBasicMaterial({ transparent: true, opacity: opacidade, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending });
    const anel = new THREE.Mesh(new THREE.RingGeometry(dentro, fora, 128, 1, i * 0.7, Math.PI * 2 * arco), material);
    anel.rotation.x = -Math.PI / 2;
    pintaveis.push({ material, qual });
    aneis.push(anel);
    grupo.add(anel);
  });
  const marcas = new THREE.BufferGeometry();
  const pts: number[] = [];
  for (let i = 0; i < 96; i++) {
    const a = (i / 96) * Math.PI * 2;
    const r1 = 1.17, r2 = i % 8 === 0 ? 1.23 : 1.195;
    pts.push(Math.cos(a) * r1, 0, Math.sin(a) * r1, Math.cos(a) * r2, 0, Math.sin(a) * r2);
  }
  marcas.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  const materialTique = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false });
  const tique = new THREE.LineSegments(marcas, materialTique);
  pintaveis.push({ material: materialTique, qual: "acento" });
  grupo.add(tique);

  const materialCone = new THREE.ShaderMaterial({
    uniforms: { uTempo: { value: 0 }, uCor: { value: new THREE.Color() } },
    vertexShader: `varying float vAltura; void main(){ vAltura = position.y / 2.9 + 0.5; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0);} `,
    fragmentShader: `uniform float uTempo; uniform vec3 uCor; varying float vAltura;
      void main(){ float a = pow(1.0 - vAltura, 2.5) * 0.016; gl_FragColor = vec4(uCor, a); }`,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
  });
  const cone = new THREE.Mesh(new THREE.CylinderGeometry(1.2, 0.56, 2.9, 64, 1, true), materialCone);
  cone.userData.volumeProjetor = true;
  cone.position.y = 1.45;
  grupo.add(cone);

  const quantas = 140;
  const subida = new Float32Array(quantas * 3);
  const fase = new Float32Array(quantas);
  for (let i = 0; i < quantas; i++) {
    const a = Math.random() * Math.PI * 2, r = 0.2 + Math.random() * 0.75;
    subida[i * 3] = Math.cos(a) * r;
    subida[i * 3 + 2] = Math.sin(a) * r;
    fase[i] = Math.random();
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(subida, 3));
  const materialParticulas = new THREE.PointsMaterial({ size: 0.014, transparent: true, opacity: 0.4, depthWrite: false, blending: THREE.AdditiveBlending });
  const particulasProjetor = new THREE.Points(geo, materialParticulas);
  particulasProjetor.userData.volumeProjetor = true;
  grupo.add(particulasProjetor);
  pintaveis.push({ material: materialParticulas, qual: "acento" });

  return {
    objeto: grupo,
    atualizar(t: number) {
      aneis.forEach((anel, i) => (anel.rotation.z = t * (i % 2 ? -0.3 : 0.18) * (1 + i * 0.25)));
      tique.rotation.y = -t * 0.06;
      materialCone.uniforms.uTempo.value = t;
      for (let i = 0; i < quantas; i++) subida[i * 3 + 1] = ((t * 0.14 + fase[i]) % 1) * 2.4;
      geo.attributes.position.needsUpdate = true;
    },
    pintar(tema: Tema) {
      for (const p of pintaveis) p.material.color.copy(tema[p.qual]);
      materialCone.uniforms.uCor.value.copy(tema.acento);
    },
  };
}

/** Piso em grade que some na distância: dá chão e profundidade sem disputar com o holograma. */
export function criarPiso(): { objeto: THREE.Mesh; pintar: (tema: Tema) => void } {
  const material = new THREE.ShaderMaterial({
    uniforms: { uCor: { value: new THREE.Color() } },
    vertexShader: `varying vec2 vXZ; void main(){ vec4 m = modelMatrix * vec4(position,1.0); vXZ = m.xz; gl_Position = projectionMatrix * viewMatrix * m; }`,
    fragmentShader: `uniform vec3 uCor; varying vec2 vXZ;
      void main(){
        vec2 g = abs(fract(vXZ * 2.0) - 0.5) / fwidth(vXZ * 2.0);
        float linha = 1.0 - min(min(g.x, g.y), 1.0);
        float some = smoothstep(7.0, 1.2, length(vXZ));
        gl_FragColor = vec4(uCor, linha * some * 0.13);
      }`,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const piso = new THREE.Mesh(new THREE.PlaneGeometry(16, 16), material);
  piso.rotation.x = -Math.PI / 2;
  piso.position.y = -1.36;
  return { objeto: piso, pintar: (tema) => material.uniforms.uCor.value.copy(tema.acento2) };
}

/** Poeira ao fundo, discreta, para dar profundidade. */
export function criarPoeira(): THREE.Points {
  const n = 420;
  const pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const r = 6 + Math.random() * 10, a = Math.random() * Math.PI * 2, b = Math.acos(2 * Math.random() - 1);
    pos[i * 3] = r * Math.sin(b) * Math.cos(a);
    pos[i * 3 + 1] = r * Math.cos(b) * 0.6;
    pos[i * 3 + 2] = r * Math.sin(b) * Math.sin(a);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  return new THREE.Points(
    geo,
    new THREE.PointsMaterial({ color: "#8a93b8", size: 0.025, transparent: true, opacity: 0.22, depthWrite: false, blending: THREE.AdditiveBlending }),
  );
}
