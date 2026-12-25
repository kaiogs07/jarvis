// Ponte com o Python. A página não fala com a rede: toda consulta e toda ação
// passam por aqui, e as chaves nunca saem do backend.

export type Mensagem = { tipo: string; [chave: string]: unknown };
type Ouvinte = (m: Mensagem) => void;

interface ObjetoQt {
  receber(json: string): void;
  enviar: { connect(fn: (json: string) => void): void };
}

declare global {
  interface Window {
    qt?: { webChannelTransport: unknown };
    QWebChannel?: new (t: unknown, cb: (canal: { objects: Record<string, ObjetoQt> }) => void) => void;
    __jarvisTeste?: { receber(m: Mensagem): void; enviar?: (m: Mensagem) => void };
  }
}

const ouvintes = new Set<Ouvinte>();
const pendentes = new Map<string, { ok: (v: unknown) => void; falha: (e: Error) => void }>();
let qt: ObjetoQt | null = null;
let seq = 0;
const fila: Mensagem[] = [];

function entregar(m: Mensagem) {
  if (m.tipo === "resultado") {
    const p = pendentes.get(String(m.op));
    if (!p) return;
    pendentes.delete(String(m.op));
    if (m.ok) p.ok(m.dados);
    else p.falha(new Error(String(m.erro || "A consulta falhou.")));
    return;
  }
  ouvintes.forEach((fn) => fn(m));
}

export function enviar(m: Mensagem) {
  if (qt) qt.receber(JSON.stringify(m));
  else if (window.__jarvisTeste?.enviar) window.__jarvisTeste.enviar(m);
  else fila.push(m);
}

export function ouvir(fn: Ouvinte): () => void {
  ouvintes.add(fn);
  return () => ouvintes.delete(fn);
}

/** Chama uma ferramenta do backend. Cada chamada leva um id próprio: é ele que impede execução dobrada. */
export function chamar(ferramenta: string, args: Record<string, unknown>): Promise<unknown> {
  const op = `${Date.now().toString(36)}-${++seq}`;
  return new Promise((ok, falha) => {
    pendentes.set(op, { ok, falha });
    enviar({ tipo: "chamar", op, ferramenta, args });
  });
}

export function conectar(): Promise<void> {
  return new Promise((pronto) => {
    // Sem Qt (teste em navegador comum), as mensagens entram por __jarvisTeste.
    window.__jarvisTeste = { ...(window.__jarvisTeste || {}), receber: entregar };
    if (!window.qt || !window.QWebChannel) {
      pronto();
      return;
    }
    new window.QWebChannel(window.qt.webChannelTransport, (canal) => {
      qt = canal.objects.ponte;
      qt.enviar.connect((json) => {
        try {
          entregar(JSON.parse(json));
        } catch {
          /* mensagem ilegível não derruba o painel */
        }
      });
      fila.splice(0).forEach(enviar);
      pronto();
    });
  });
}
