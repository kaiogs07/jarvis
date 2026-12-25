// Modelos prontos do holograma, no MESMO formato dos que a Sexta gera: cada um vira um arquivo
// .js independente no build (scripts/copiar-holograma.mjs), e "refinar" entrega uma cópia desse
// arquivo ao agente, que só acrescenta o que foi pedido. Por isso: JavaScript puro, sem import,
// e sorteio com semente fixa (a cidade sai sempre igual).
// As chaves batem com PRONTOS em jarvis/holograma.py.

/** Utilitários de desenho que todo modelo pronto usa (vão junto, no topo de cada arquivo). */
export function ajudantes(THREE) {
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
}

export const PRONTOS = {
  nucleo: function (THREE, A) {
    const g = new THREE.Group();
    const casca = A.nomear(A.pontos(A.esferaFibonacci(2600, 0.85), "#3fd8ff", 0.016), "Casca de partículas");
    g.add(casca);
    const miolo = A.nomear(new THREE.Mesh(new THREE.IcosahedronGeometry(0.32, 2), A.basico("#a98bff")), "Núcleo");
    g.add(miolo);
    const a1 = A.nomear(A.orbita(1.0, "#ffb454"), "Órbita externa");
    a1.rotation.x = 1.1;
    const a2 = A.nomear(A.orbita(1.05, "#ff5c97"), "Órbita interna");
    a2.rotation.z = 0.9;
    g.add(a1, a2);
    return {
      objeto: g,
      atualizar(t) {
        casca.scale.setScalar(1 + Math.sin(t * 1.6) * 0.04);
        casca.rotation.y = t * 0.2;
        miolo.rotation.set(t * 0.4, t * 0.6, 0);
        a1.rotation.y = t * 0.5;
        a2.rotation.y = -t * 0.4;
      },
    };
  },

  terra: function (THREE, A) {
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
  },

  solar: function (THREE, A) {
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
  },

  dna: function (THREE, A) {
    const g = new THREE.Group();
    const voltas = 3, passos = 60, altura = 1.9, raio = 0.42;
    const bola = new THREE.SphereGeometry(0.05, 12, 8);
    for (let i = 0; i < passos; i++) {
      const f = i / (passos - 1), a = f * voltas * Math.PI * 2, y = (f - 0.5) * altura;
      const p1 = new THREE.Vector3(Math.cos(a) * raio, y, Math.sin(a) * raio);
      const p2 = new THREE.Vector3(Math.cos(a + Math.PI) * raio, y, Math.sin(a + Math.PI) * raio);
      const b1 = A.nomear(new THREE.Mesh(bola, A.basico("#3fd8ff")), "Fita de açúcar-fosfato");
      b1.position.copy(p1);
      const b2 = A.nomear(new THREE.Mesh(bola, A.basico("#a98bff")), "Fita complementar de açúcar-fosfato");
      b2.position.copy(p2);
      g.add(b1, b2);
      if (i % 2 === 0) {
        const degrau = A.nomear(
          new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.014, raio * 2, 6), A.basico(i % 4 ? "#ffb454" : "#4dffc3")),
          i % 4 ? "Par de bases adenina–timina" : "Par de bases citosina–guanina",
        );
        degrau.position.copy(p1.clone().add(p2).multiplyScalar(0.5));
        // O cilindro nasce em pé (eixo Y): gira esse eixo até apontar de uma fita para a outra.
        degrau.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), p2.clone().sub(p1).normalize());
        g.add(degrau);
      }
    }
    return { objeto: g, atualizar: (t) => (g.rotation.y = t * 0.5) };
  },

  atomo: function (THREE, A) {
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
  },

  tesseract: function (THREE, A) {
    const g = new THREE.Group();
    const v4 = [];
    for (let i = 0; i < 16; i++) v4.push([i & 1 ? 1 : -1, i & 2 ? 1 : -1, i & 4 ? 1 : -1, i & 8 ? 1 : -1]);
    const arestas = [];
    for (let a = 0; a < 16; a++) for (let b = a + 1; b < 16; b++) if ([1, 2, 4, 8].includes(a ^ b)) arestas.push([a, b]);
    const pos = new Float32Array(arestas.length * 6);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const linhas = A.nomear(new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: "#3fd8ff" })), "Arestas do hipercubo");
    const vertices = new Float32Array(16 * 3);
    const vgeo = new THREE.BufferGeometry();
    vgeo.setAttribute("position", new THREE.BufferAttribute(vertices, 3));
    const nos = A.nomear(new THREE.Points(vgeo, new THREE.PointsMaterial({ color: "#ffb454", size: 0.06 })), "Vértices do hipercubo");
    g.add(linhas, nos);
    const projetar = (t) => {
      const c1 = Math.cos(t * 0.6), s1 = Math.sin(t * 0.6), c2 = Math.cos(t * 0.4), s2 = Math.sin(t * 0.4);
      const p3 = v4.map(([x, y, z, w]) => {
        const x1 = x * c1 - w * s1, w1 = x * s1 + w * c1;
        const y1 = y * c2 - w1 * s2, w2 = y * s2 + w1 * c2;
        const k = 1.25 / (2.6 - w2);
        return [x1 * k * 0.55, y1 * k * 0.55, z * k * 0.55];
      });
      arestas.forEach(([a, b], i) => pos.set([...p3[a], ...p3[b]], i * 6));
      p3.forEach((p, i) => vertices.set(p, i * 3));
      geo.attributes.position.needsUpdate = true;
      vgeo.attributes.position.needsUpdate = true;
    };
    projetar(0);
    return { objeto: g, atualizar: projetar };
  },

  coracao: function (THREE, A) {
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
  },

  galaxia: function (THREE, A) {
    const sorte = A.sorteio(9000);
    const pos = [], cores = [];
    const quente = new THREE.Color("#ffb454"), fria = new THREE.Color("#3fd8ff"), branco = new THREE.Color("#f7eef0");
    for (let i = 0; i < 9000; i++) {
      const braco = i % 3, r = Math.pow(sorte(), 0.7) * 1.0;
      const a = r * 5.2 + (braco / 3) * Math.PI * 2 + ((sorte() - 0.5) * 0.5) / (r + 0.2);
      pos.push(Math.cos(a) * r, (sorte() - 0.5) * 0.08 * (1.2 - r), Math.sin(a) * r);
      const c = branco.clone().lerp(r < 0.3 ? quente : fria, Math.min(1, r * 1.4));
      cores.push(c.r, c.g, c.b);
    }
    const g = new THREE.Group();
    g.add(A.nomear(A.pontos(pos, "#ffffff", 0.014, cores), "Braços espirais"));
    g.add(A.nomear(new THREE.Mesh(new THREE.SphereGeometry(0.09, 20, 14), A.basico("#f7eef0")), "Núcleo galáctico"));
    g.rotation.x = 0.5;
    return { objeto: g, atualizar: (t) => (g.rotation.y = t * 0.12) };
  },

  cidade: function (THREE, A) {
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
  },

  no: function (THREE, A) {
    const g = new THREE.Group();
    const no = A.nomear(new THREE.Mesh(new THREE.TorusKnotGeometry(0.6, 0.16, 220, 20, 2, 3), A.basico("#a98bff")), "Nó toroidal (2,3)");
    g.add(no);
    return { objeto: g, atualizar: (t) => no.rotation.set(t * 0.3, t * 0.45, 0) };
  },
};
