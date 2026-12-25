import { describe, expect, it } from "vitest";
import { LeitorDeGestos } from "./maos";

type P = { x: number; y: number; z: number };

/** Mão de pé na imagem: pulso embaixo, dedos para cima. Cada dedo estendido ou dobrado. */
function mao(opcoes: { dedos: boolean[]; polegar: "aberto" | "pinca" | "fechado" }): P[] {
  const p: P[] = Array.from({ length: 21 }, () => ({ x: 0.5, y: 0.8, z: 0 }));
  p[0] = { x: 0.5, y: 0.8, z: 0 };
  const colunas = [0.44, 0.49, 0.54, 0.59];
  [5, 9, 13, 17].forEach((mcp, i) => {
    const x = colunas[i];
    p[mcp] = { x, y: 0.62, z: 0 };
    if (opcoes.dedos[i]) {
      p[mcp + 1] = { x, y: 0.52, z: 0 };
      p[mcp + 2] = { x, y: 0.45, z: 0 };
      p[mcp + 3] = { x, y: 0.4, z: 0 };
    } else {
      p[mcp + 1] = { x, y: 0.56, z: 0 };
      p[mcp + 2] = { x, y: 0.62, z: 0 };
      p[mcp + 3] = { x, y: 0.68, z: 0 };
    }
  });
  p[1] = { x: 0.42, y: 0.74, z: 0 };
  p[2] = { x: 0.38, y: 0.68, z: 0 };
  if (opcoes.polegar === "aberto") {
    p[3] = { x: 0.33, y: 0.63, z: 0 };
    p[4] = { x: 0.28, y: 0.6, z: 0 };
  } else if (opcoes.polegar === "pinca") {
    p[3] = { x: 0.41, y: 0.5, z: 0 };
    p[4] = { ...p[8], x: p[8].x - 0.01 };
  } else {
    p[3] = { x: 0.45, y: 0.66, z: 0 };
    p[4] = { x: 0.5, y: 0.64, z: 0 };
  }
  // O MediaPipe entrega sem espelho; o leitor espelha.
  return p.map((q) => ({ ...q, x: 1 - q.x }));
}

const ler = (pontos: P[]) => new LeitorDeGestos().ler([pontos], ["Right"], 1)[0].gesto;

describe("gestos", () => {
  it("palma aberta", () => expect(ler(mao({ dedos: [true, true, true, true], polegar: "aberto" }))).toBe("palma"));
  it("punho", () => expect(ler(mao({ dedos: [false, false, false, false], polegar: "fechado" }))).toBe("punho"));
  it("pinça com os outros dedos abertos", () => {
    const p = mao({ dedos: [true, true, true, true], polegar: "pinca" });
    // Indicador curvado em direção ao polegar, mas não dobrado.
    p[8] = { x: 1 - 0.42, y: 0.47, z: 0 };
    p[4] = { x: 1 - 0.415, y: 0.48, z: 0 };
    expect(ler(p)).toBe("pinca");
  });
  it("histerese: a pinça não solta com tremor pequeno", () => {
    const leitor = new LeitorDeGestos();
    const p = mao({ dedos: [true, true, true, true], polegar: "pinca" });
    p[8] = { x: 1 - 0.42, y: 0.47, z: 0 };
    p[4] = { x: 1 - 0.415, y: 0.48, z: 0 };
    expect(leitor.ler([p], ["Right"], 1)[0].gesto).toBe("pinca");
    const solta = p.map((q) => ({ ...q }));
    solta[4] = { x: 1 - 0.37, y: 0.49, z: 0 }; // abriu um pouco: entre os dois limites
    for (let i = 0; i < 6; i++) expect(leitor.ler([solta], ["Right"], 1)[0].gesto).toBe("pinca");
  });
  it("apontar: só o indicador esticado", () => expect(ler(mao({ dedos: [true, false, false, false], polegar: "fechado" }))).toBe("aponta"));
  it("espelha: mão no lado direito da imagem vira lado esquerdo da tela", () => {
    const p = mao({ dedos: [true, true, true, true], polegar: "aberto" });
    const centro = new LeitorDeGestos().ler([p], ["Right"], 1)[0].centro;
    expect(centro.x).toBeLessThan(0.6);
  });
});
