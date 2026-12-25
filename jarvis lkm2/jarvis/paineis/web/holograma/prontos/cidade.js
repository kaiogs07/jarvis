// Holograma "cidade" (modelo pronto do Jarvis, gerado de interface-web/holograma/prontos.js).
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
    const sorte = A.sorteio(2026);
    const g = new THREE.Group();
    const caixa = new THREE.BoxGeometry(1, 1, 1);
    for (let x = -6; x <= 6; x++)
      for (let z = -6; z <= 6; z++) {
        if (x % 3 === 0 || z % 3 === 0) continue; // ruas
        const d = Math.hypot(x, z);
        if (d > 6.5) continue;
        const h = 0.08 + sorte() * Math.max(0.1, 0.9 - d * 0.11) * (sorte() < 0.12 ? 1.8 : 1);
        const predio = new THREE.Mesh(caixa, A.basico(sorte() < 0.2 ? "#ffb454" : sorte() < 0.5 ? "#3fd8ff" : "#a98bff"));
        predio.scale.set(0.1, h, 0.1);
        predio.name = h > 0.75 ? "Arranha-céu" : "Prédio";
        predio.position.set(x * 0.13, h / 2 - 0.5, z * 0.13);
        g.add(predio);
      }
    const varredura = A.nomear(new THREE.Mesh(new THREE.RingGeometry(0.9, 0.93, 96), A.basico("#4dffc3")), "Anel de varredura");
    varredura.rotation.x = -Math.PI / 2;
    g.add(varredura);
    return {
      objeto: g,
      atualizar(t) {
        g.rotation.y = t * 0.1;
        varredura.position.y = -0.5 + ((t * 0.25) % 1) * 1.2;
      },
    };
  };

export default function criar(THREE) {
  return modelo(THREE, ajudantes(THREE));
}
