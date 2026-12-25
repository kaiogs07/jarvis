// Materiais físicos com textura e profundidade, com apenas um contorno holográfico sutil.
import * as THREE from "three";
import type { Comum, Tema } from "./visual";

type Uniformes = { uTempo: { value: number }; uRevelar: { value: number }; uRealce: { value: number }; uAcento: { value: THREE.Color } };
const originais = new WeakMap<THREE.Object3D, THREE.Material | THREE.Material[]>();

function materialFisico(original: THREE.Material, comum: Comum, tema: Tema): THREE.MeshStandardMaterial {
  const fonte = original as THREE.MeshStandardMaterial;
  let m: THREE.MeshStandardMaterial;
  if (fonte.isMeshStandardMaterial) m = fonte.clone();
  else {
    const simples = original as THREE.MeshBasicMaterial;
    m = new THREE.MeshStandardMaterial({ color: simples.color?.clone() || "#b7c3ce", map: simples.map || null,
      vertexColors: Boolean(simples.vertexColors), side: simples.side, opacity: simples.opacity,
      transparent: simples.transparent, alphaTest: simples.alphaTest, roughness: 0.62, metalness: 0.08 });
  }
  m.depthWrite = !m.transparent || m.opacity >= 0.95;
  m.envMapIntensity = 0.4;
  m.userData.realismo = { uTempo: comum.uTempo, uRevelar: comum.uRevelar,
    uRealce: { value: 0 }, uAcento: { value: tema.acento.clone() } } satisfies Uniformes;
  const anterior = fonte.isMeshStandardMaterial ? original.onBeforeCompile : null;
  m.onBeforeCompile = (shader, renderer) => {
    anterior?.call(original, shader, renderer);
    Object.assign(shader.uniforms, m.userData.realismo);
    shader.vertexShader = `varying float vHoloY;\n${shader.vertexShader}`.replace("#include <project_vertex>", `
      #include <project_vertex>
      vec4 holoP = vec4(transformed, 1.0);
      #ifdef USE_BATCHING
        holoP = batchingMatrix * holoP;
      #endif
      #ifdef USE_INSTANCING
        holoP = instanceMatrix * holoP;
      #endif
      vHoloY = (modelMatrix * holoP).y;
    `);
    shader.fragmentShader = `varying float vHoloY; uniform float uTempo; uniform float uRevelar; uniform float uRealce; uniform vec3 uAcento;\n${shader.fragmentShader}`
      .replace("#include <clipping_planes_fragment>", `
        #include <clipping_planes_fragment>
        if (uRevelar < 0.999 && vHoloY > mix(-4.0, 4.0, uRevelar)) discard;
      `)
      .replace("#include <opaque_fragment>", `
        #include <opaque_fragment>
        float contornoHolo = pow(1.0 - abs(dot(normalize(normal), normalize(vViewPosition))), 4.0);
        gl_FragColor.rgb += uAcento * contornoHolo * (0.028 + uRealce * 0.28);
        gl_FragColor.rgb = mix(gl_FragColor.rgb, gl_FragColor.rgb + uAcento * 0.14, uRealce);
      `);
  };
  m.customProgramCacheKey = () => "jarvis-realismo-v1";
  return m;
}

export function aplicarRealismo(objeto: THREE.Object3D, comum: Comum, tema: Tema) {
  objeto.traverse((o) => {
    if (o.userData.manter || !(o as THREE.Mesh).isMesh) return;
    const mesh = o as THREE.Mesh;
    if (!originais.has(mesh)) originais.set(mesh, mesh.material);
    const origem = originais.get(mesh)!;
    mesh.material = Array.isArray(origem) ? origem.map((m) => materialFisico(m, comum, tema)) : materialFisico(origem, comum, tema);
    mesh.castShadow = true; mesh.receiveShadow = true;
  });
}

export function realcarFisico(material: THREE.Material, forca: number): boolean {
  const u = material.userData.realismo as Uniformes | undefined;
  if (!u) return false;
  u.uRealce.value = forca;
  return true;
}

export function pintarFisico(material: THREE.Material, tema: Tema): boolean {
  const u = material.userData.realismo as Uniformes | undefined;
  if (!u) return false;
  u.uAcento.value.copy(tema.acento);
  return true;
}

export function lembrarMateriais(objeto: THREE.Object3D) {
  objeto.traverse((o) => { const m = (o as THREE.Mesh).material; if (m && !o.userData.visual && !originais.has(o)) originais.set(o, m); });
}

export function restaurarMateriais(objeto: THREE.Object3D) {
  const retirar: THREE.Object3D[] = [];
  objeto.traverse((o) => {
    if (o.userData.visual) { retirar.push(o); return; }
    const original = originais.get(o); if (!original) return;
    const mesh = o as THREE.Mesh;
    const lista = Array.isArray(original) ? original : [original];
    for (const m of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) if (m && !lista.includes(m)) m.dispose();
    mesh.material = original;
  });
  for (const o of retirar) { (o as THREE.Line).geometry.dispose(); ((o as THREE.Line).material as THREE.Material).dispose(); o.removeFromParent(); }
}

export function materiaisOriginais(objeto: THREE.Object3D): THREE.Material[] {
  const lista = new Set<THREE.Material>();
  objeto.traverse((o) => { const m = originais.get(o); if (m) for (const material of Array.isArray(m) ? m : [m]) lista.add(material); });
  return [...lista];
}

/** Solta da memória da placa de vídeo o que o objeto usa. */
export function liberar(objeto: THREE.Object3D) {
  const geometrias = new Set<THREE.BufferGeometry>();
  const materiais = new Set<THREE.Material>();
  objeto.traverse((o) => {
    const m = o as THREE.Mesh;
    if (m.geometry) geometrias.add(m.geometry);
    if (m.material) for (const mat of Array.isArray(m.material) ? m.material : [m.material]) materiais.add(mat);
  });
  for (const m of materiaisOriginais(objeto)) materiais.add(m);
  const texturas = new Set<THREE.Texture>();
  for (const m of materiais) for (const valor of Object.values(m)) if ((valor as THREE.Texture | null)?.isTexture) texturas.add(valor as THREE.Texture);
  texturas.forEach((t) => t.dispose());
  geometrias.forEach((g) => g.dispose());
  materiais.forEach((m) => m.dispose());
}
