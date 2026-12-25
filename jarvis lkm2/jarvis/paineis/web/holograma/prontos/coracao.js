// Holograma "coracao" (modelo pronto do Jarvis, gerado de interface-web/holograma/prontos.js).
// Módulo sem import: export default function criar(THREE) devolve { objeto, atualizar }.
const ajudantes = function ajudantes(THREE) {
  const basico = (cor) => new THREE.MeshBasicMaterial({ color: cor });
  const nomear = (objeto, nome) => {
    objeto.name = nome;
    return objeto;
  };
  const pontos = (posicoes, cor, tamanho = 0.02, cores) => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(posicoes, 3));
    if (cores) geo.setAttribute("color", new THREE.Float32BufferAttribute(cores, 3));
    return new THREE.Points(geo, new THREE.PointsMaterial({ color: cor, size: tamanho, vertexColors: Boolean(cores) }));
  };
  const orbita = (raio, cor, achatado = 1) => {
    const pts = [];
    for (let i = 0; i < 160; i++) {
      const a = (i / 160) * Math.PI * 2;
      pts.push(new THREE.Vector3(Math.cos(a) * raio, 0, Math.sin(a) * raio * achatado));
    }
    return new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: cor }));
  };
  // Ruído suave e barato (valor em grade 3D), para continentes.
  const ruido = (x, y, z) => {
    const h = (a, b, c) => {
      const s = Math.sin(a * 127.1 + b * 311.7 + c * 74.7) * 43758.5453;
      return s - Math.floor(s);
    };
    const xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z);
    const xf = x - xi, yf = y - yi, zf = z - zi;
    const u = (t) => t * t * (3 - 2 * t);
    let total = 0;
    for (let dx = 0; dx < 2; dx++)
      for (let dy = 0; dy < 2; dy++)
        for (let dz = 0; dz < 2; dz++) {
          const w = (dx ? u(xf) : 1 - u(xf)) * (dy ? u(yf) : 1 - u(yf)) * (dz ? u(zf) : 1 - u(zf));
          total += w * h(xi + dx, yi + dy, zi + dz);
        }
    return total;
  };
  const esferaFibonacci = (n, raio) => {
    const out = [];
    const ouro = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < n; i++) {
      const y = 1 - (i / (n - 1)) * 2, r = Math.sqrt(1 - y * y), a = ouro * i;
      out.push(Math.cos(a) * r * raio, y * raio, Math.sin(a) * r * raio);
    }
    return out;
  };
  // Sorteio com semente: o mesmo modelo sai igual toda vez (mulberry32).
  const sorteio = (semente) => {
    let s = semente >>> 0;
    return () => {
      s = (s + 0x6d2b79f5) >>> 0;
      let t = s;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  };
  return { basico, nomear, pontos, orbita, ruido, esferaFibonacci, sorteio };
};

const modelo = function (THREE, A) {
    const forma = new THREE.Shape();
    forma.moveTo(0, -0.9);
    forma.bezierCurveTo(-0.15, -0.6, -1.0, -0.2, -1.0, 0.35);
    forma.bezierCurveTo(-1.0, 0.85, -0.45, 1.05, 0, 0.6);
    forma.bezierCurveTo(0.45, 1.05, 1.0, 0.85, 1.0, 0.35);
    forma.bezierCurveTo(1.0, -0.2, 0.15, -0.6, 0, -0.9);
    const geo = new THREE.ExtrudeGeometry(forma, { depth: 0.45, bevelEnabled: true, bevelSize: 0.18, bevelThickness: 0.2, bevelSegments: 8, curveSegments: 48 });
    geo.center();
    const g = new THREE.Group();
    g.add(A.nomear(new THREE.Mesh(geo, A.basico("#ff5c97")), "Músculo cardíaco"));
    [[-0.25, "#5b8cff", "Artéria pulmonar"], [0.18, "#ff6a4d", "Aorta"]].forEach(([x, cor, nome]) => {
      const curva = new THREE.CatmullRomCurve3([
        new THREE.Vector3(x, 0.55, 0), new THREE.Vector3(x * 1.4, 0.95, 0.1), new THREE.Vector3(x * 2.4, 1.05, -0.1),
      ]);
      g.add(A.nomear(new THREE.Mesh(new THREE.TubeGeometry(curva, 24, 0.07, 10), A.basico(cor)), nome));
    });
    return {
      objeto: g,
      atualizar(t) {
        const ciclo = t % 1;
        g.scale.setScalar(1 + Math.max(0, Math.sin(ciclo * Math.PI * 4)) * (ciclo < 0.5 ? 0.06 : 0));
      },
    };
  };

export default function criar(THREE) {
  return modelo(THREE, ajudantes(THREE));
}
