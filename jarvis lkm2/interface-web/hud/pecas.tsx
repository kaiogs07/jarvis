// Pedaços que mais de um lugar da janela usa.
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Icone } from "../design/primitivos";
import { acao } from "./acoes";
import type { Visual } from "./loja";

/** Busca dados no Python quando a folha abre. */
export function useDados<T>(nome: string, args: Record<string, unknown> = {}) {
  const [dados, setDados] = useState<T | null>(null);
  const [erro, setErro] = useState("");
  const recarregar = useCallback(() => {
    setErro("");
    acao<T>(nome, args)
      .then(setDados)
      .catch((e) => setErro(String(e.message || e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nome]);
  useEffect(recarregar, [recarregar]);
  return { dados, setDados, erro, recarregar };
}

export function Carregando({ erro }: { erro?: string }) {
  if (erro) return <p style={{ color: "var(--desligado)" }}>{erro}</p>;
  return (
    <div style={{ display: "grid", gap: 8 }}>
      <div className="v-esqueleto" style={{ height: 44 }} />
      <div className="v-esqueleto" style={{ height: 44 }} />
      <div className="v-esqueleto" style={{ height: 44, width: "70%" }} />
    </div>
  );
}

/** O que um widget diz quando não tem o que mostrar. */
export function Vazio({ titulo, texto, botao }: { titulo: string; texto: string; botao?: ReactNode }) {
  return (
    <div className="w-vazio">
      <strong>{titulo}</strong>
      <span>{texto}</span>
      {botao && <div style={{ marginTop: 8 }}>{botao}</div>}
    </div>
  );
}

/** Um botão da central de controles. */
export function Ladrilho({
  icone,
  titulo,
  detalhe,
  ligado,
  vermelho,
  largo,
  onClick,
}: {
  icone: string;
  titulo: ReactNode;
  detalhe?: ReactNode;
  ligado?: boolean;
  vermelho?: boolean;
  largo?: boolean;
  onClick: () => void;
}) {
  return (
    <button type="button" className={`ladrilho ${ligado ? "ligado" : ""} ${vermelho ? "vermelho" : ""} ${largo ? "largo" : ""}`} aria-pressed={!!ligado} onClick={onClick}>
      <span className="bolha">
        <Icone nome={icone} tam="p" />
      </span>
      <span>
        <strong>{titulo}</strong>
        {detalhe && <small>{detalhe}</small>}
      </span>
    </button>
  );
}

const ROTULO: Record<Visual, string> = {
  escutando: "Ouvindo",
  falando: "Respondendo",
  pensando: "Processando",
  desligado: "Silenciado",
  ocioso: "Pronto",
};

/** O estado do Jarvis por escrito. */
export function rotuloEstado(v: Visual, estado: string): string {
  if (estado === "SLEEPING") return "Em espera";
  if (estado === "INITIALISING") return "Iniciando";
  if (["OFFLINE", "DISCONNECTED"].includes(estado)) return "Desconectado";
  return ROTULO[v];
}
