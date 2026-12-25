// As peças de um modelo: qual está sob o dedo (com o nome que o agente deu) e a vista
// explodida, que afasta cada peça do centro na direção em que ela já está.
import * as THREE from "three";

const GENERICO = /^(group|grupo|object3d|mesh|malha|scene|cena|objeto|root|raiz|casca|model|modelo|holograma)$/i;

function visivel(o: THREE.Object3D): boolean {
  return !o.userData.aresta;
}

export function temNome(o: THREE.Object3D): boolean {
  const nome = (o.name || "").trim();
  return nome.length > 1 && !GENERICO.test(nome) && !/^(mesh|group|object)[_\-\s]?\d*$/i.test(nome);
}

export type Foco = { objeto: THREE.Object3D; nome: string; caminho: string[] };

export class Pecas {
  readonly partes: THREE.Object3D[] = [];
  private base = new Map<THREE.Object3D, THREE.Vector3>();
  private direcao = new Map<THREE.Object3D, THREE.Vector3>();

  /** raiz: o grupo que vai para a cena; modelo: o objeto como veio (pronto, gerado ou arquivo). */
  constructor(private raiz: THREE.Object3D, modelo: THREE.Object3D, private titulo: string, limite = 160) {
    raiz.updateMatrixWorld(true);
    // Desce enquanto há um filho só: o "Conjunto do motor" dentro do "Motor V8".
    let no = modelo;
    for (let i = 0; i < 6; i++) {
      const filhos = no.children.filter(visivel);
      if (filhos.length !== 1) break;
      no = filhos[0];
    }
    let partes = no.children.filter(visivel);
    // Poucas peças no topo: abre a maior delas um nível (motor = bloco + virabrequim + ...).
    if (partes.length > 0 && partes.length < 3) {
      const maior = [...partes].sort((a, b) => b.children.length - a.children.length)[0];
      if (maior.children.filter(visivel).length >= 3) partes = [...partes.filter((p) => p !== maior), ...maior.children.filter(visivel)];
    }
    this.partes = partes.slice(0, limite);
    if (this.partes.length < 2) return;
    // Tudo no espaço do mundo; no fim, o deslocamento vai para o espaço do pai de cada peça
    // (depois de "abrir um nível", as peças podem ter pais diferentes).
    const centros = this.partes.map((p) => new THREE.Box3().setFromObject(p).getCenter(new THREE.Vector3()));
    const meio = centros.reduce((s, c) => s.clone().add(c), new THREE.Vector3()).multiplyScalar(1 / centros.length);
    const alcance = (new THREE.Box3().setFromObject(no).getBoundingSphere(new THREE.Sphere()).radius || 1) * 0.6;
    this.partes.forEach((p, i) => {
      this.base.set(p, p.position.clone());
      const d = centros[i].clone().sub(meio);
      // Peça bem no centro: sobe, para não ficar parada enquanto as outras se afastam.
      if (d.length() < alcance * 0.05) d.set(((i % 3) - 1) * 0.3, 1, (((i * 7) % 3) - 1) * 0.3);
      const alvo = centros[i].clone().addScaledVector(d.normalize(), alcance);
      const pai = p.parent!;
      this.direcao.set(p, pai.worldToLocal(alvo).sub(pai.worldToLocal(centros[i].clone())));
    });
  }

  /** 0 = montado, 1 = cada peça afastada quase um raio do modelo. */
  explodir(fator: number): void {
    for (const p of this.partes) {
      const base = this.base.get(p), deslocamento = this.direcao.get(p);
      if (!base || !deslocamento) continue;
      p.position.copy(base).addScaledVector(deslocamento, fator);
    }
  }

  /** A peça com nome mais próxima do que o raio acertou, e o caminho até ela ("Motor V8 › Bancada esquerda › Pistão 3"). */
  focoDe(acerto: THREE.Object3D): Foco | null {
    let atual: THREE.Object3D | null = acerto;
    while (atual && atual.userData.aresta) atual = atual.parent;
    let escolhido: THREE.Object3D | null = null;
    for (let o = atual; o && o !== this.raiz; o = o.parent) {
      if (temNome(o)) {
        escolhido = o;
        break;
      }
    }
    // Sem nome nenhum (arquivo 3D sem nomes): acende a peça explodível que contém o acerto.
    if (!escolhido) {
      for (let o = atual; o && o !== this.raiz; o = o.parent) if (this.partes.includes(o)) escolhido = o;
      if (!escolhido) return null;
    }
    const caminho: string[] = [];
    for (let o: THREE.Object3D | null = escolhido; o && o !== this.raiz; o = o.parent) if (temNome(o)) caminho.unshift(o.name.trim());
    if (!caminho.length || caminho[0] !== this.titulo) caminho.unshift(this.titulo);
    return { objeto: escolhido, nome: temNome(escolhido) ? escolhido.name.trim() : "Peça", caminho };
  }
}
