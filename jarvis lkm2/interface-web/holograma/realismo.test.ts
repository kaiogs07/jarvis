import * as THREE from "three";
import { describe, expect, it, vi } from "vitest";
import { aplicarVisual, novoComum, pintar, realcar, TEMAS } from "./visual";
import { liberar } from "./realismo";

describe("aparência realista", () => {
  it("mantém textura, cor, rugosidade e metal das superfícies, com profundidade", () => {
    const mapa = new THREE.Texture();
    const fonte = new THREE.MeshStandardMaterial({ color: "#345132", map: mapa, metalness: 0.72, roughness: 0.31 });
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(), fonte);
    aplicarVisual(mesh, novoComum(), TEMAS.ciano, "realista");
    const m = mesh.material as THREE.MeshStandardMaterial;
    expect(m.isMeshStandardMaterial).toBe(true);
    expect(m.map).toBe(mapa);
    expect(m.color.getHex()).toBe(fonte.color.getHex());
    expect(m.metalness).toBe(0.72); expect(m.roughness).toBe(0.31);
    expect(m.depthWrite).toBe(true); expect(m.transparent).toBe(false); expect(m.opacity).toBe(1);
    pintar(mesh, TEMAS.ambar); realcar(mesh, 1);
    expect(m.color.getHex()).toBe(fonte.color.getHex());
    expect(mesh.children.length).toBe(0); // sem a malha de arestas cobrindo a superfície
  });
  it("alternar repetidamente preserva os materiais múltiplos e não acumula contornos", () => {
    const original = [new THREE.MeshStandardMaterial({ color: "#152c1e" }), new THREE.MeshStandardMaterial({ color: "#b9bec4", metalness: 0.9 })];
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(), original);
    const comum = novoComum();
    for (let i = 0; i < 4; i++) {
      aplicarVisual(mesh, comum, TEMAS.ciano, "holografica");
      expect(mesh.children.filter((o) => o.userData.visual).length).toBe(1);
      aplicarVisual(mesh, comum, TEMAS.ciano, "realista");
      expect(mesh.children.filter((o) => o.userData.visual).length).toBe(0);
      const atuais = mesh.material as THREE.MeshStandardMaterial[];
      expect(atuais.map((m) => m.color.getHex())).toEqual(original.map((m) => m.color.getHex()));
      expect(atuais[1].metalness).toBe(0.9);
    }
  });
  it("descarta texturas e materiais de origem ao soltar um objeto", () => {
    const mapa = new THREE.Texture(); const descartar = vi.spyOn(mapa, "dispose");
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial({ map: mapa }));
    aplicarVisual(mesh, novoComum(), TEMAS.ciano, "realista");
    aplicarVisual(mesh, novoComum(), TEMAS.ciano, "holografica");
    liberar(mesh);
    expect(descartar).toHaveBeenCalledTimes(1);
  });
});
