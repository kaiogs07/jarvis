// Mão na câmera → gestos. O MediaPipe acha 21 pontos por mão; daqui saem pinça, punho e
// palma aberta, já espelhados (como num espelho: mão direita na direita da tela).
import { HandLandmarker } from "@mediapipe/tasks-vision";

export type Ponto = { x: number; y: number; z: number };
export type Gesto = "pinca" | "punho" | "palma" | "aponta" | "livre";
export type Mao = {
  id: string;
  pontos: Ponto[]; // espelhados, 0..1 na imagem
  gesto: Gesto;
  pinca: Ponto; // meio entre polegar e indicador
  ponta: Ponto; // ponta do indicador
  abertura: number; // distância polegar-indicador sobre o tamanho da mão (0 = fechada)
  centro: Ponto; // palma
};

/** Pares de pontos para desenhar o esqueleto. */
export const OSSOS: [number, number][] = [
  [0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [17, 18], [18, 19], [19, 20], [0, 17],
];

export async function criarRastreador(): Promise<HandLandmarker> {
  const base = new URL("holograma/", location.href).href;
  const arquivos = { wasmLoaderPath: base + "vision_wasm_internal.js", wasmBinaryPath: base + "vision_wasm_internal.wasm" };
  const opcoes = (delegate: "GPU" | "CPU") => ({
    baseOptions: { modelAssetPath: base + "hand_landmarker.task", delegate },
    runningMode: "VIDEO" as const,
    numHands: 2,
    minHandDetectionConfidence: 0.55,
    minHandPresenceConfidence: 0.5,
    minTrackingConfidence: 0.5,
  });
  try {
    return await HandLandmarker.createFromOptions(arquivos, opcoes("GPU"));
  } catch (erro) {
    console.warn("holograma: GPU indisponível para a mão, usando CPU", erro);
    return HandLandmarker.createFromOptions(arquivos, opcoes("CPU"));
  }
}

const dist = (a: Ponto, b: Ponto, aspecto: number) => Math.hypot((a.x - b.x) * aspecto, a.y - b.y);

/** Guarda o estado de cada mão entre quadros: suavização e histerese da pinça. */
export class LeitorDeGestos {
  private suave = new Map<string, Ponto[]>();
  private pincando = new Map<string, boolean>();

  ler(landmarks: { x: number; y: number; z: number }[][], lados: string[], aspecto: number): Mao[] {
    const vistas = new Set<string>();
    const maos: Mao[] = [];
    landmarks.forEach((bruto, i) => {
      // O lado vem invertido na imagem sem espelho; serve só de identidade entre quadros.
      let id = lados[i] || `m${i}`;
      if (vistas.has(id)) id = `${id}${i}`;
      vistas.add(id);
      const espelhado = bruto.map((p) => ({ x: 1 - p.x, y: p.y, z: p.z }));
      const antes = this.suave.get(id);
      const pontos = antes
        ? espelhado.map((p, k) => {
            const a = antes[k];
            // Suaviza mais quando quase parado (tremor) e menos quando a mão anda rápido.
            const mov = Math.hypot(p.x - a.x, p.y - a.y);
            const alfa = Math.min(0.85, 0.35 + mov * 18);
            return { x: a.x + (p.x - a.x) * alfa, y: a.y + (p.y - a.y) * alfa, z: a.z + (p.z - a.z) * alfa };
          })
        : espelhado;
      this.suave.set(id, pontos);
      maos.push(this.classificar(id, pontos, aspecto));
    });
    for (const id of [...this.suave.keys()]) if (!vistas.has(id)) {
      this.suave.delete(id);
      this.pincando.delete(id);
    }
    return maos;
  }

  private classificar(id: string, p: Ponto[], aspecto: number): Mao {
    const tamanho = Math.max(1e-3, dist(p[0], p[9], aspecto));
    const estendido = (ponta: number, junta: number) => dist(p[0], p[ponta], aspecto) > dist(p[0], p[junta], aspecto) * 1.12;
    const dobrado = (ponta: number, junta: number) => dist(p[0], p[ponta], aspecto) < dist(p[0], p[junta], aspecto) * 1.02;
    const dedos = [estendido(8, 6), estendido(12, 10), estendido(16, 14), estendido(20, 18)];
    const dobrados = [dobrado(8, 6), dobrado(12, 10), dobrado(16, 14), dobrado(20, 18)].filter(Boolean).length;
    const polegarAberto = dist(p[4], p[17], aspecto) > tamanho * 1.15;
    const razaoPinca = dist(p[4], p[8], aspecto) / tamanho;
    const estava = this.pincando.get(id) || false;
    const pinca = !dobrado(8, 6) && (estava ? razaoPinca < 0.5 : razaoPinca < 0.32);
    this.pincando.set(id, pinca);
    let gesto: Gesto = "livre";
    if (dobrados >= 4) gesto = "punho";
    else if (pinca) gesto = "pinca";
    else if (dedos[0] && [dobrado(12, 10), dobrado(16, 14), dobrado(20, 18)].filter(Boolean).length >= 2) gesto = "aponta";
    else if (dedos.every(Boolean) && polegarAberto) gesto = "palma";
    const centro = [0, 5, 9, 13, 17].reduce((s, k) => ({ x: s.x + p[k].x / 5, y: s.y + p[k].y / 5, z: s.z + p[k].z / 5 }), { x: 0, y: 0, z: 0 });
    const pincaPonto = { x: (p[4].x + p[8].x) / 2, y: (p[4].y + p[8].y) / 2, z: (p[4].z + p[8].z) / 2 };
    return { id, pontos: p, gesto, pinca: pincaPonto, ponta: p[8], abertura: razaoPinca, centro };
  }
}
