import { describe, it, expect } from "vitest";
import * as THREE from "three";
import { aplicarVisual, novoComum, pintar, TEMAS } from "./visual";

describe("superfície de escaneamento", () => {
  it("respeita o modo realista e conserva a textura capturada ao alternar a aparência", () => {
    const raiz = new THREE.Group(); raiz.userData.escaneado = true;
    const mapa = new THREE.Texture();
    const origem = new THREE.MeshStandardMaterial({ color: '#4b5645', map: mapa, roughness: .68, metalness: 0 });
    const mesh = new THREE.Mesh(new THREE.SphereGeometry(1), origem); raiz.add(mesh);
    const comum = novoComum();
    for (let i = 0; i < 3; i++) {
      aplicarVisual(raiz, comum, TEMAS.ciano, 'realista');
      const m = mesh.material as THREE.MeshStandardMaterial;
      expect(m.isMeshStandardMaterial).toBe(true);
      expect(m.map).toBe(mapa); expect(m.color.equals(origem.color)).toBe(true);
      expect(m.transparent).toBe(false); expect(m.depthWrite).toBe(true);
      expect(mesh.castShadow).toBe(true); expect(mesh.receiveShadow).toBe(true);
      pintar(raiz, TEMAS.ambar);
      expect(m.color.equals(origem.color)).toBe(true);
      aplicarVisual(raiz, comum, TEMAS.ambar, 'holografica');
      expect((mesh.material as unknown as THREE.ShaderMaterial).isShaderMaterial).toBe(true);
      expect(mesh.children.filter(f => f.userData.aresta)).toHaveLength(0);
    }
  });
  it("preserva o corpo com profundidade e sem linhas aditivas, inclusive ao trocar o tema", () => {
    const raiz = new THREE.Group(); raiz.userData.escaneado = true;
    const mesh = new THREE.Mesh(new THREE.SphereGeometry(1, 24, 16), new THREE.MeshBasicMaterial({ color: 'white' }));
    raiz.add(mesh);
    aplicarVisual(raiz, novoComum(), TEMAS.ciano);
    const material = mesh.material as unknown as THREE.ShaderMaterial;
    expect(material.depthWrite).toBe(true);
    expect(material.blending).toBe(THREE.NormalBlending);
    expect(material.side).toBe(THREE.FrontSide);
    expect(mesh.children.filter(f => f.userData.aresta)).toHaveLength(0);
    expect(material.uniforms.uCor.value.equals(TEMAS.ciano.acento)).toBe(true);
    pintar(raiz, TEMAS.ambar);
    expect(material.uniforms.uCor.value.equals(TEMAS.ambar.acento)).toBe(true);
  });
});
