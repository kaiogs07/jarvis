import { useEffect, useState } from "react";
import { Botao, Icone, ProvedorAvisos, useAvisos } from "../design/primitivos";
import { enviar } from "../src/ponte";
import { acao, focarComando } from "./acoes";
import { BarraTopo } from "./BarraTopo";
import { Centro } from "./Centro";
import { completa } from "./completa";
import { Dock } from "./Dock";
import { algoAberto, Confirmacao, Folhas, LeituraNoticias } from "./Folhas";
import { mudar, useLoja } from "./loja";
import { Palco } from "./Palco";
import { Humanoide } from "./Humanoide";
import { Spotlight } from "./Spotlight";
import { CartaoAgora, Fluxo, Widget } from "./Widgets";

const { Trabalho, PorCima } = completa;

function useLargura() {
  const [l, setL] = useState(window.innerWidth);
  useEffect(() => {
    const f = () => setL(window.innerWidth);
    window.addEventListener("resize", f);
    return () => window.removeEventListener("resize", f);
  }, []);
  return l;
}

function Colunas() {
  const telas = useLoja((e) => e.telas);
  const largura = useLargura();
  const estreito = largura < 1180;
  const esquerda = estreito ? [...telas.esquerda, ...telas.direita.filter((d) => !telas.esquerda.some((e) => e.id === d.id))] : telas.esquerda;
  return (
    <div className={`corpo ${estreito ? "estreito" : ""}`}>
      <aside className="coluna" aria-label="Widgets">
        {Trabalho ? <Trabalho senao={<CartaoAgora />} /> : <CartaoAgora />}
        {esquerda.map((w, i) => (
          <Widget key={w.id} id={w.id} atraso={i * 60} />
        ))}
        <Fluxo />
      </aside>
      <Palco />
      {!estreito && (
        <aside className="coluna" aria-label="Sistema">
          {telas.direita.map((w, i) => (
            <Widget key={w.id} id={w.id} atraso={120 + i * 60} />
          ))}
        </aside>
      )}
    </div>
  );
}

const ACOES_AREA: [string, string][] = [
  ["Traduzir", "Traduza este texto para o inglês: {t}"],
  ["Resumir", "Resuma isto: {t}"],
  ["Explicar", "Explique isto: {t}"],
  ["Corrigir", "Corrija a gramática e a ortografia: {t}"],
];

function Flutuantes() {
  const area = useLoja((e) => e.area);
  const previa = useLoja((e) => e.previa);
  const arquivo = useLoja((e) => e.arquivo);
  const avisar = useAvisos();
  useEffect(() => {
    if (!area) return;
    const t = window.setTimeout(() => mudar({ area: null }), 8000);
    return () => window.clearTimeout(t);
  }, [area?.quando]);
  useEffect(() => {
    if (!previa) return;
    const t = window.setTimeout(() => mudar({ previa: null }), 6000);
    return () => window.clearTimeout(t);
  }, [previa?.quando]);
  useEffect(() => {
    if (arquivo) avisar({ texto: `${arquivo.nome} · ${arquivo.tamanho} entregue ao Jarvis`, icone: "arquivo", tom: "ok" });
  }, [arquivo?.quando]);
  return (
    <>
      {previa && (
        <section className="v-vidro-denso flutuante" style={{ bottom: area ? 230 : undefined }}>
          <div className="v-widget-cab">
            <Icone nome="camera" tam="p" style={{ color: "var(--acento)" }} />
            <span className="v-eyebrow">O que a câmera viu</span>
            <button type="button" className="widget-recolher" style={{ opacity: 1 }} onClick={() => mudar({ previa: null })}>
              <Icone nome="fechar" tam="p" />
            </button>
          </div>
          <img src={previa.url} alt="Quadro da câmera" />
        </section>
      )}
      {area && (
        <section className="v-vidro-denso flutuante">
          <div className="v-widget-cab">
            <Icone nome="copiar" tam="p" style={{ color: "var(--acento)" }} />
            <span className="v-eyebrow">Texto copiado</span>
            <button type="button" className="widget-recolher" style={{ opacity: 1 }} onClick={() => mudar({ area: null })}>
              <Icone nome="fechar" tam="p" />
            </button>
          </div>
          <blockquote>“{area.texto.slice(0, 120)}”</blockquote>
          <div className="acoes">
            {ACOES_AREA.map(([rotulo, modelo]) => (
              <Botao
                key={rotulo}
                tam="p"
                onClick={() => {
                  acao("area_acao", { texto: modelo.replace("{t}", area.texto.slice(0, 800)) });
                  mudar({ area: null });
                }}
              >
                {rotulo}
              </Botao>
            ))}
          </div>
        </section>
      )}
    </>
  );
}

function Soltar() {
  const ativo = useLoja((e) => e.arrastando);
  if (!ativo) return null;
  return (
    <div className="soltar">
      <div>
        <Icone nome="enviar_arquivo" />
        Solte para entregar ao Jarvis
      </div>
    </div>
  );
}

function Teclado() {
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      const emCampo = (e.target as HTMLElement)?.matches?.("input, textarea, select");
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        mudar({ spotlight: true, centro: false });
      } else if ((e.ctrlKey || e.metaKey) && e.key === ",") {
        e.preventDefault();
        acao("abrir_ajustes", { pagina: "config" });
      } else if (e.key === "F4") {
        e.preventDefault();
        acao("mudo");
      } else if (e.key === "F11") {
        e.preventDefault();
        enviar({ tipo: "janela", acao: "tela_cheia" });
      } else if (e.key === "Escape") {
        // Com algo aberto, o Esc fecha (as folhas tratam o próprio Esc). Sem nada, interrompe o Jarvis.
        if (algoAberto()) {
          mudar({ spotlight: false, centro: false });
          return;
        }
        if (emCampo) (e.target as HTMLElement).blur();
        acao("interromper");
      } else if (e.key === "/" && !emCampo) {
        e.preventDefault();
        focarComando();
      }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, []);
  return null;
}

export function App() {
  const Inteira = completa.personas[useLoja((e) => e.persona)];
  return (
    <ProvedorAvisos>
      {Inteira ? (
        <Inteira />
      ) : (
        <>
          <div className="ambiente" />
          <div className="hud">
            <BarraTopo />
            <Colunas />
          </div>
          <Dock />
        </>
      )}
      <Humanoide />
      {PorCima && <PorCima />}
      <Flutuantes />
      <Centro />
      <Spotlight />
      <LeituraNoticias />
      <Folhas />
      <Confirmacao />
      <Soltar />
      <Teclado />
    </ProvedorAvisos>
  );
}
