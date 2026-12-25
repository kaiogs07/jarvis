// Busca no estilo do Spotlight (Ctrl+K): perguntar ao Jarvis, abrir painéis, ações do HUD e exemplos de pedidos.
import { useEffect, useMemo, useRef, useState } from "react";
import { comandos, simples } from "../design/comandos";
import { Icone } from "../design/primitivos";
import { abrirFolha, acao, focarComando } from "./acoes";
import { completa } from "./completa";
import type { Acao } from "./encaixes";
import { laboratorio } from "./laboratorio";
import { mudar, useLoja } from "./loja";

type Item = Acao & { grupo: string };

const COMANDOS = comandos([...completa.tem, ...laboratorio.tem]);
const ACOES: Acao[] = [
  { titulo: "Check-up do sistema", detalhe: "Diagnóstico local · System check", icone: "nucleo", fazer: () => acao("checkup_sistema") },
  { titulo: "Ajustes", detalhe: completa.busca.ajustes, icone: "ajustes", fazer: () => acao("abrir_ajustes", { pagina: "config" }) },
  ...(completa.contas ? [completa.contas.acao] : []),
  { titulo: "Identidade e aparência", detalhe: "Nome, voz e cor de destaque", icone: "usuario", fazer: () => abrirFolha("identidade") },
  { titulo: "Dispositivos de áudio", detalhe: "Microfone e alto-falante", icone: "som", fazer: () => abrirFolha("audio") },
  { titulo: "Memória", detalhe: "O que o Jarvis lembra de você", icone: "memoria", fazer: () => abrirFolha("memoria") },
  ...completa.busca.depoisDaMemoria,
  { titulo: "Gerenciar plugins", detalhe: "Ligar e desligar", icone: "plugins", fazer: () => abrirFolha("plugins") },
  { titulo: "Ajustes dos plugins", icone: "ajustes", fazer: () => abrirFolha("ajustes_plugins") },
  { titulo: "Organizar widgets", detalhe: "Colunas e estação", icone: "layout", fazer: () => abrirFolha("layout") },
  { titulo: "Conversa completa", icone: "conversa", fazer: () => abrirFolha("conversa") },
  { titulo: "Seu perfil de notícias", icone: "noticias", fazer: () => abrirFolha("perfil") },
  { titulo: "Abrir estação lateral", icone: "estacoes", fazer: () => acao("estacoes") },
  { titulo: "Entregar um arquivo", icone: "anexo", fazer: () => acao("arquivo") },
  { titulo: "Ler as notícias do radar", icone: "noticias", fazer: () => acao("noticias_abrir", { indice: 0 }) },
  { titulo: "Tela cheia", detalhe: "F11", icone: "tela-cheia", fazer: () => acao("controle", { nome: "tela_cheia" }) },
  ...completa.busca.antesDosAtalhos,
  { titulo: "Atalhos de teclado", icone: "teclado", fazer: () => abrirFolha("atalhos") },
];

export function Spotlight() {
  const aberto = useLoja((e) => e.spotlight);
  const nome = useLoja((e) => e.config.nome);
  const [busca, setBusca] = useState("");
  const [sel, setSel] = useState(0);
  const lista = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (aberto) {
      setBusca("");
      setSel(0);
    }
  }, [aberto]);

  const itens = useMemo<Item[]>(() => {
    const q = simples(busca.trim());
    const casa = (t: string) => !q || simples(t).includes(q);
    const saida: Item[] = [];
    if (busca.trim()) {
      saida.push({
        grupo: "Pedir",
        titulo: `Pedir a ${nome}: “${busca.trim()}”`,
        icone: "brilho",
        fazer: () => acao("comando", { texto: busca.trim() }),
      });
    }
    for (const a of ACOES) if (casa(a.titulo) || (a.detalhe && casa(a.detalhe))) saida.push({ ...a, grupo: "Ações" });
    for (const [grupo, comandos] of COMANDOS) {
      for (const [frase, explica, painel] of comandos) {
        if (!casa(frase) && !casa(explica) && !casa(grupo)) continue;
        saida.push({
          grupo: painel ? "Painéis" : grupo,
          titulo: frase,
          detalhe: explica,
          icone: painel ? "layout" : "conversa",
          fazer: painel
            ? () => acao("painel", painel as unknown as Record<string, unknown>)
            : () => {
                const campo = document.getElementById("comando") as HTMLInputElement | null;
                if (campo) {
                  const definir = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
                  definir?.call(campo, frase.split(" · ")[0]);
                  campo.dispatchEvent(new Event("input", { bubbles: true }));
                }
                setTimeout(focarComando, 50);
              },
        });
      }
    }
    // Agrupa mantendo a ordem de chegada dos grupos.
    const ordem: string[] = [];
    saida.forEach((i) => !ordem.includes(i.grupo) && ordem.push(i.grupo));
    return ordem.flatMap((g) => saida.filter((i) => i.grupo === g)).slice(0, 60);
  }, [busca, nome]);

  useEffect(() => {
    lista.current?.querySelector(".sel")?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  if (!aberto) return null;
  const fechar = () => mudar({ spotlight: false });
  const executar = (i: Item | undefined) => {
    if (!i) return;
    fechar();
    i.fazer();
  };

  let grupoAnterior = "";
  return (
    <div className="v-veu spot-veu" onMouseDown={(e) => e.target === e.currentTarget && fechar()}>
      <div className="spot" role="dialog" aria-label="Busca">
        <div className="spot-campo">
          <Icone nome="busca" />
          <input
            autoFocus
            placeholder="Pergunte, procure um comando ou abra um painel…"
            value={busca}
            onChange={(e) => {
              setBusca(e.target.value);
              setSel(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setSel((s) => Math.min(itens.length - 1, s + 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setSel((s) => Math.max(0, s - 1));
              } else if (e.key === "Enter") {
                e.preventDefault();
                executar(itens[sel]);
              } else if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                fechar();
              }
            }}
          />
          <kbd className="v-tecla">Esc</kbd>
        </div>
        <div className="spot-lista v-rolagem" ref={lista}>
          {itens.length === 0 && <div className="spot-grupo">Nada encontrado</div>}
          {itens.map((item, i) => {
            const cab = item.grupo !== grupoAnterior;
            grupoAnterior = item.grupo;
            return (
              <div key={`${item.grupo}-${item.titulo}`}>
                {cab && <div className="spot-grupo">{item.grupo}</div>}
                <div className={`spot-item ${i === sel ? "sel" : ""}`} onMouseEnter={() => setSel(i)} onClick={() => executar(item)}>
                  <span className="ic">
                    <Icone nome={item.icone} tam="p" />
                  </span>
                  <span className="tx">
                    <div>{item.titulo}</div>
                    {item.detalhe && <small>{item.detalhe}</small>}
                  </span>
                  {i === sel && <Icone nome="avancar" tam="p" style={{ color: "var(--texto-3)" }} />}
                </div>
              </div>
            );
          })}
        </div>
        <div className="spot-pe">
          <span>
            <kbd className="v-tecla">↑</kbd>
            <kbd className="v-tecla">↓</kbd> navegar
          </span>
          <span>
            <kbd className="v-tecla">Enter</kbd> executar
          </span>
          <span style={{ marginLeft: "auto" }}>Escreva qualquer coisa e aperte Enter para pedir ao Jarvis</span>
        </div>
      </div>
    </div>
  );
}
