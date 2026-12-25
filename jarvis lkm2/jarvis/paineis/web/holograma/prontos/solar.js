// Holograma "solar" (modelo pronto do Jarvis, gerado de interface-web/holograma/prontos.js).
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
    const sol = A.nomear(new THREE.Mesh(new THREE.IcosahedronGeometry(0.22, 3), A.basico("#ffb454")), "Sol");
    g.add(sol);
    const NOMES = ["Mercúrio", "Vênus", "Terra", "Marte", "Júpiter", "Saturno"];
    const dados = [
      [0.035, 0.34, "#b8b8c8", 1.6], [0.05, 0.45, "#ffe27a", 1.2], [0.055, 0.57, "#3fd8ff", 1.0],
      [0.042, 0.68, "#ff6a4d", 0.8], [0.11, 0.84, "#ffb454", 0.45], [0.09, 1.0, "#ffe27a", 0.33],
    ];
    const planetas = dados.map(([r, dist, cor, vel], i) => {
      const p = A.nomear(new THREE.Mesh(new THREE.SphereGeometry(r, 20, 14), A.basico(cor)), NOMES[i]);
      if (i === 5) {
        const anel = A.nomear(new THREE.Mesh(new THREE.RingGeometry(r * 1.4, r * 2.2, 48), A.basico("#ffd38a")), "Anéis de Saturno");
        anel.rotation.x = 1.2;
        p.add(anel);
      }
      g.add(A.nomear(A.orbita(dist, "#a98bff"), `Órbita de ${NOMES[i]}`));
      g.add(p);
      return { p, dist, vel, fase: i * 1.7 };
    });
    g.rotation.x = 0.35;
    return {
      objeto: g,
      atualizar(t) {
        sol.rotation.y = t * 0.3;
        for (const { p, dist, vel, fase } of planetas) {
          p.position.set(Math.cos(t * vel + fase) * dist, 0, Math.sin(t * vel + fase) * dist);
          p.rotation.y = t;
        }
      },
    };
  };

export default function criar(THREE) {
  return modelo(THREE, ajudantes(THREE));
}
