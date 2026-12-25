// Holograma "terra" (modelo pronto do Jarvis, gerado de interface-web/holograma/prontos.js).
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
    const g = new THREE.Group();
    const planeta = A.nomear(new THREE.Group(), "Terra");
    planeta.add(A.nomear(new THREE.Mesh(new THREE.SphereGeometry(0.78, 48, 32), A.basico("#2f6bff")), "Oceano"));
    for (let i = 0; i < 12; i++) {
      const m = A.nomear(A.orbita(0.8, "#3fd8ff"), "Meridiano");
      m.rotation.x = Math.PI / 2;
      m.rotation.y = (i / 12) * Math.PI;
      planeta.add(m);
    }
    for (let i = 1; i < 6; i++) {
      const lat = -Math.PI / 2 + (i / 6) * Math.PI;
      const p = A.nomear(A.orbita(Math.cos(lat) * 0.8, "#3fd8ff"), "Paralelo");
      p.position.y = Math.sin(lat) * 0.8;
      planeta.add(p);
    }
    // Continentes: pontos onde o ruído passa do limite.
    const terra = [];
    const base = A.esferaFibonacci(9000, 0.81);
    for (let i = 0; i < base.length; i += 3) {
      const x = base[i], y = base[i + 1], z = base[i + 2];
      const n = A.ruido(x * 2.4 + 3, y * 2.4, z * 2.4) * 0.65 + A.ruido(x * 6, y * 6, z * 6) * 0.35;
      if (n > 0.52) terra.push(x, y, z);
    }
    planeta.add(A.nomear(A.pontos(terra, "#4dffc3", 0.022), "Continentes"));
    planeta.rotation.z = 0.41;
    g.add(planeta);
    const lua = A.nomear(new THREE.Mesh(new THREE.SphereGeometry(0.1, 20, 14), A.basico("#f7eef0")), "Lua");
    const trilha = A.nomear(A.orbita(1.15, "#a98bff", 1), "Órbita da Lua");
    trilha.rotation.x = 0.25;
    g.add(trilha, lua);
    return {
      objeto: g,
      atualizar(t) {
        planeta.rotation.y = t * 0.25;
        lua.position.set(Math.cos(t * 0.6) * 1.15, Math.sin(t * 0.6) * 0.28, Math.sin(t * 0.6) * 1.15);
      },
    };
  };

export default function criar(THREE) {
  return modelo(THREE, ajudantes(THREE));
}
