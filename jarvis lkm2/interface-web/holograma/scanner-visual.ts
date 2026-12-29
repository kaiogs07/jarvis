import * as THREE from "three";
import type { Comum, Tema } from "./visual";

/** Superfície legível para malhas de captura. Sem EdgesGeometry ou mistura aditiva. */
export function aplicarSuperficieScanner(objeto: THREE.Object3D, comum: Comum, tema: Tema) {
  objeto.traverse(filho => {
    const mesh = filho as THREE.Mesh;
    if (!mesh.isMesh || filho.userData.manter) return;
    filho.userData.escaneado = true;
    mesh.material = new THREE.ShaderMaterial({
      uniforms: { ...comum, uCor: { value: tema.acento.clone() }, uRealce: { value: 0 } },
      vertexShader: `varying vec3 vNormal; varying vec3 vVista; varying vec3 vMundo;
        void main(){vec4 p=modelMatrix*vec4(position,1.0);vMundo=p.xyz;
          vNormal=normalize(mat3(modelMatrix)*normal);vVista=cameraPosition-p.xyz;
          gl_Position=projectionMatrix*viewMatrix*p;}`,
      fragmentShader: `uniform float uTempo;uniform float uRevelar;uniform float uRealce;uniform vec3 uCor;
        varying vec3 vNormal;varying vec3 vVista;varying vec3 vMundo;
        void main(){float limite=mix(-1.6,1.6,uRevelar);if(vMundo.y>limite)discard;
          vec3 n=normalize(vNormal);float borda=pow(max(0.0,1.0-abs(dot(n,normalize(vVista)))),2.4);
          float luz=.24+.66*max(0.0,dot(n,normalize(vec3(.4,.7,.8))));
          float linhas=.97+.03*sin(vMundo.y*145.0-uTempo*2.0);
          vec3 c=uCor*(.14+luz*.62+borda*.22)*linhas;
          c+=uCor*uRealce*.14;
          float entrada=1.0-smoothstep(0.0,.025,limite-vMundo.y);
          c+=uCor*entrada*.3;gl_FragColor=vec4(c,.97);}`,
      transparent: true, depthWrite: true, side: THREE.FrontSide, blending: THREE.NormalBlending,
    });
    mesh.renderOrder = 1;
  });
}
