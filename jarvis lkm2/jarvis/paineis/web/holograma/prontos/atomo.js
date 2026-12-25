// Holograma "atomo" (modelo pronto do Jarvis, gerado de interface-web/holograma/prontos.js).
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
    const sorte = A.sorteio(14);
    const g = new THREE.Group();
    const nucleo = A.nomear(new THREE.Group(), "Núcleo atômico");
    for (let i = 0; i < 14; i++) {
      const s = A.nomear(new THREE.Mesh(new THREE.SphereGeometry(0.08, 16, 12), A.basico(i % 2 ? "#ff5c97" : "#ffb454")), i % 2 ? "Próton" : "Nêutron");
      s.position.set((sorte() - 0.5) * 0.18, (sorte() - 0.5) * 0.18, (sorte() - 0.5) * 0.18);
      nucleo.add(s);
    }
    g.add(nucleo);
    const eletrons = [0, 1, 2].map((i) => {
      const plano = A.nomear(new THREE.Group(), `Camada eletrônica ${i + 1}`);
      plano.rotation.set(i * 1.05, i * 0.6, i * 0.4);
      plano.add(A.nomear(A.orbita(0.9, "#a98bff", 0.42), "Órbita do elétron"));
      const e = A.nomear(new THREE.Mesh(new THREE.SphereGeometry(0.05, 12, 8), A.basico("#3fd8ff")), "Elétron");
      plano.add(e);
      g.add(plano);
      return { e, vel: 1.6 + i * 0.5, fase: i * 2 };
    });
    return {
      objeto: g,
      atualizar(t) {
        nucleo.rotation.set(t * 0.5, t * 0.7, 0);
        for (const { e, vel, fase } of eletrons) e.position.set(Math.cos(t * vel + fase) * 0.9, 0, Math.sin(t * vel + fase) * 0.9 * 0.42);
      },
    };
  };

export default function criar(THREE) {
  return modelo(THREE, ajudantes(THREE));
}
