// Chamadas ao Python. Toda ação passa por aqui; o resultado volta como Promise.
import { chamar, enviar } from "../src/ponte";
import { mudar } from "./loja";

export function acao<T = unknown>(nome: string, args: Record<string, unknown> = {}): Promise<T> {
  return chamar(nome, args) as Promise<T>;
}

export function janela(acao: "mover" | "minimizar" | "maximizar" | "fechar" | "tela_cheia") {
  enviar({ tipo: "janela", acao });
}

export function abrirFolha(nome: string, dados: Record<string, unknown> = {}) {
  mudar({ folha: { nome, dados }, spotlight: false, centro: false });
}

export function fecharFolha() {
  mudar({ folha: null });
}

/** Arrastar a janela pela área vazia da barra; duplo clique maximiza. */
export function alcaArraste(e: React.MouseEvent) {
  if (e.button !== 0) return;
  const alvo = e.target as HTMLElement;
  if (alvo.closest("button, input, a, select, textarea, [data-sem-arraste]")) return;
  if (e.detail === 2) {
    janela("maximizar");
    return;
  }
  janela("mover");
}

export function hora(): string {
  return new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
}

export function relogio(ms: number): string {
  const s = Math.max(0, Math.floor((ms || 0) / 1000));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

export const focarComando = () => document.getElementById("comando")?.focus();
