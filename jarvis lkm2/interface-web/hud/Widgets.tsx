// Widgets de vidro das colunas laterais e da estação. Cada um mostra o que o pacote traz
// e diz por escrito quando a fonte não está ligada ou não respondeu (nunca uma lista vazia muda).
import { useEffect, useRef, useState } from "react";
import { Anel, Botao, Icone } from "../design/primitivos";
import { abrirFolha, acao } from "./acoes";
import { completa } from "./completa";
import type { Corpo } from "./encaixes";
import { laboratorio } from "./laboratorio";
import { mudar, useLoja } from "./loja";
import { Vazio } from "./pecas";

const ICONE: Record<string, string> = {
  clima: "clima",
  noticias: "noticias",
  hardware: "hardware",
  tokens: "consumo",
  camera: "camera",
  impressora: "impressora",
};

function Clima({ p }: { p: Record<string, any> }) {
  const c = p.clima_dados || {};
  if (!c.ok) return <Vazio titulo="Sem previsão" texto={c.texto || "A previsão ainda não chegou."} />;
  const atual = c.atual ?? (Number(c.minima) + Number(c.maxima)) / 2;
  return (
    <>
      <div className="clima">
        <div>
          <div className="v-hero">{Math.round(atual)}°</div>
          <div className="v-legenda">{c.cidade || "Local"}</div>
        </div>
        <div className="clima-lado">
          <span className="v-mono">
            ↑ {Math.round(c.maxima)}° &nbsp;↓ {Math.round(c.minima)}°
          </span>
        </div>
      </div>
      <div className="pilulas">
        <span className="pilula-p">
          <Icone nome="chuva" /> {Math.round(Number(c.chuva) || 0)}% de chuva
        </span>
        {c.vento != null && <span className="pilula-p">Vento {Math.round(Number(c.vento))} km/h</span>}
      </div>
    </>
  );
}

function Noticias({ p }: { p: Record<string, any> }) {
  const itens: any[] = p.noticias || [];
  if (!itens.length) return <Vazio titulo="Sem matérias" texto="O radar ainda não trouxe destaques." />;
  const item = itens[0];
  return (
    <>
      {item.imagem_url ? (
        <div className="capa">
          <img src={item.imagem_url} alt="" loading="lazy" />
          <div className="capa-texto">
            <small>
              {item.tema || "geral"} · {item.fonte || "Radar"}
            </small>
            <div className="titulo-noticia">{item.titulo}</div>
          </div>
        </div>
      ) : (
        <>
          <span className="v-eyebrow">
            {item.tema || "geral"} · {item.fonte || "Radar"}
          </span>
          <div className="titulo-noticia">{item.titulo}</div>
        </>
      )}
      <div style={{ display: "flex", gap: 6 }}>
        <Botao tam="p" icone="noticias" onClick={() => acao("noticias_abrir", { indice: 0 })}>
          Ler matéria
        </Botao>
        {itens.length > 1 && <span className="v-legenda" style={{ alignSelf: "center" }}>+{itens.length - 1} no radar</span>}
      </div>
    </>
  );
}

function Hardware({ p }: { p: Record<string, any> }) {
  const aneis: any[] = p.aneis || [];
  const [historico, setHistorico] = useState<number[]>([]);
  const cpu = aneis.find((a) => a.id === "cpu")?.pct;
  useEffect(() => {
    if (typeof cpu === "number") setHistorico((h) => [...h.slice(-23), cpu]);
  }, [cpu, p]);
  if (!aneis.length) return <Vazio titulo="Sem telemetria" texto="Nenhuma leitura de hardware disponível." />;
  const cor = (pct: number) => (pct > 88 ? "var(--desligado)" : pct > 70 ? "var(--alerta)" : "var(--acento)");
  return (
    <>
      <div className="aneis">
        {aneis.map((a) => (
          <div className="anel-item" key={a.id || a.nome}>
            <Anel pct={a.pct} texto={a.texto} cor={cor(a.pct)} tam={66} />
            <span>{String(a.nome).toUpperCase()}</span>
          </div>
        ))}
      </div>
      {historico.length > 2 && <Barras serie={historico} />}
    </>
  );
}

export function Barras({ serie }: { serie: number[] }) {
  const max = Math.max(...serie) || 1;
  return (
    <div className="barras" aria-hidden="true">
      {serie.slice(-24).map((v, i) => (
        <i key={i} style={{ height: `${Math.max(4, (v / max) * 100)}%` }} />
      ))}
    </div>
  );
}

function Tokens({ p }: { p: Record<string, any> }) {
  const r = p.tokens || {};
  const linhas: any[] = (r.ferramentas || []).filter((l: any) => l.tokens);
  if (!linhas.length) return <Vazio titulo="Sem consumo ainda" texto="O custo da sessão aparece aqui." />;
  const principal = linhas[0];
  return (
    <>
      <div>
        <div className="custo">US$ {Number(r.custo || 0).toFixed(4)}</div>
        <div className="v-legenda">
          {Number(r.tokens || 0).toLocaleString("pt-BR")} tokens · {r.chamadas || 0} chamadas
        </div>
      </div>
      <Barras serie={linhas.slice(0, 12).map((l) => l.custo || 0)} />
      <div className="w-linha">
        <span style={{ flex: 1 }}>{String(principal.rotulo || principal.id).split(" (")[0]}</span>
        <span className="v-mono" style={{ color: "var(--texto-2)", minWidth: 0 }}>
          US$ {Number(principal.custo || 0).toFixed(4)}
        </span>
      </div>
    </>
  );
}

function Camera({ p }: { p: Record<string, any> }) {
  const d = p.camera || {};
  return <Vazio titulo={d.estado || "Sem telemetria"} texto="Visão computacional" />;
}

function Impressora({ p }: { p: Record<string, any> }) {
  const d = p.impressora || {};
  const temp = d.temperatura != null ? `${Math.round(Number(d.temperatura))}°C` : "Sem telemetria";
  return <Vazio titulo={temp} texto={d.estado || "Fabricação / 3D"} />;
}

const CORPO: Record<string, Corpo> = {
  clima: Clima,
  noticias: Noticias,
  hardware: Hardware,
  tokens: Tokens,
  camera: Camera,
  impressora: Impressora,
};
/** Os que só a completa ou o laboratório têm. */
const OUTROS = { ...completa.widgets, ...laboratorio.widgets };

export function Widget({ id, atraso = 0, recolhivel = true }: { id: string; atraso?: number; recolhivel?: boolean }) {
  const pacote = useLoja((e) => e.pacote);
  const titulo = useLoja((e) => e.titulos[id]) || id;
  const [recolhido, setRecolhido] = useState(() => {
    try {
      return localStorage.getItem(`w-recolhido-${id}`) === "1";
    } catch {
      return false;
    }
  });
  const Conteudo = OUTROS[id]?.Corpo || CORPO[id];
  const carregado = Object.keys(pacote).length > 0;
  return (
    <section className={`v-vidro v-widget widget ${recolhido ? "recolhido" : ""}`} style={{ animationDelay: `${atraso}ms` }} data-widget={id}>
      <div className="v-widget-cab">
        <Icone nome={OUTROS[id]?.icone || ICONE[id] || "info"} tam="p" />
        <span className="v-eyebrow">{titulo}</span>
        {recolhivel && (
          <button
            type="button"
            className="widget-recolher"
            title={recolhido ? "Expandir" : "Recolher"}
            onClick={() => {
              const novo = !recolhido;
              setRecolhido(novo);
              try {
                localStorage.setItem(`w-recolhido-${id}`, novo ? "1" : "0");
              } catch {
                /* sem armazenamento: o estado vale só nesta sessão */
              }
            }}
          >
            <Icone nome={recolhido ? "baixo" : "cima"} tam="p" />
          </button>
        )}
      </div>
      <div className="v-widget-corpo">
        {!carregado ? (
          <>
            <div className="v-esqueleto" style={{ height: 20, width: "60%" }} />
            <div className="v-esqueleto" style={{ height: 14, width: "85%" }} />
          </>
        ) : Conteudo ? (
          <Conteudo p={pacote} />
        ) : (
          <Vazio titulo="Widget desconhecido" texto={id} />
        )}
      </div>
    </section>
  );
}

/** O "Agora": última resposta com capa e números, no topo da coluna esquerda. */
export function CartaoAgora() {
  const t = useLoja((e) => e.temporario);
  if (!t || !(t.texto || t.imagem_url)) return null;
  return (
    <section className="v-vidro-2 v-widget widget agora-card">
      <div className="v-widget-cab">
        <Icone nome="brilho" tam="p" style={{ color: "var(--acento)" }} />
        <span className="v-eyebrow" style={{ color: "var(--acento)" }}>
          {t.titulo || "Agora"}
        </span>
        <button type="button" className="widget-recolher" style={{ opacity: 1 }} title="Dispensar" onClick={() => mudar({ temporario: null })}>
          <Icone nome="fechar" tam="p" />
        </button>
      </div>
      <div className="v-widget-corpo">
        {t.imagem_url && (
          <div className="capa" style={{ aspectRatio: "16/9" }}>
            <img src={t.imagem_url} alt="" />
          </div>
        )}
        {t.fonte && <span className="v-eyebrow">{t.fonte}</span>}
        {t.texto && <div className="agora-texto">{t.texto.slice(0, 420)}</div>}
        {t.serie && t.serie.length > 1 && <Barras serie={t.serie} />}
      </div>
    </section>
  );
}

export function Fluxo() {
  const eventos = useLoja((e) => e.eventos);
  const ref = useRef<HTMLDivElement>(null);
  if (!eventos.length) return null;
  return (
    <section className="v-widget widget" style={{ padding: "10px 6px" }}>
      <div className="v-widget-cab" style={{ padding: "0 4px" }}>
        <Icone nome="registro" tam="p" />
        <span className="v-eyebrow">Fluxo da sessão</span>
        <button type="button" className="widget-recolher" style={{ opacity: 1 }} title="Conversa completa" onClick={() => abrirFolha("conversa")}>
          <Icone nome="conversa" tam="p" />
        </button>
      </div>
      <div className="fluxo" ref={ref}>
        {eventos.slice(-4).map((ev, i) => (
          <div key={`${ev.hora}-${i}`}>
            <span className="v-mono">{ev.hora}</span>
            <span>{ev.texto}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
