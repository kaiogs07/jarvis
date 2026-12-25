import { useEffect, useState } from "react";
import { Icone } from "../design/primitivos";
import { abrirFolha, acao } from "./acoes";
import { completa } from "./completa";
import { mudar, useLoja, type Linha } from "./loja";

export function Dock() {
  const mudo = useLoja((e) => e.motor.mudo);
  const nome = useLoja((e) => e.config.nome);
  const centro = useLoja((e) => e.centro);
  const [texto, setTexto] = useState("");
  const [historico, setHistorico] = useState<string[]>([]);
  const [indice, setIndice] = useState(-1);

  const enviarComando = () => {
    const t = texto.trim();
    if (!t) return;
    acao("comando", { texto: t });
    setHistorico((h) => [...h.filter((x) => x !== t).slice(-30), t]);
    setIndice(-1);
    setTexto("");
  };

  const apps: { id: string; icone: string; dica: string; fazer: () => void; ativo?: boolean; opcional?: boolean }[] = [
    { id: "ajustes", icone: "ajustes", dica: "Ajustes", fazer: () => acao("abrir_ajustes", { pagina: "config" }) },
    ...(completa.contas ? [{ id: "plugins", icone: completa.contas.acao.icone, dica: completa.contas.acao.titulo, fazer: completa.contas.acao.fazer }] : []),
    { id: "conversa", icone: "conversa", dica: "Conversa", fazer: () => abrirFolha("conversa"), opcional: true },
    { id: "estacoes", icone: "estacoes", dica: "Estação lateral", fazer: () => acao("estacoes"), opcional: true },
    { id: "layout", icone: "layout", dica: "Organizar widgets", fazer: () => abrirFolha("layout"), opcional: true },
    { id: "centro", icone: "controles", dica: "Controles", fazer: () => mudar({ centro: !centro, spotlight: false }), ativo: centro },
  ];

  return (
    <div className="dock">
      <form
        className="v-vidro-3 dock-comando"
        onSubmit={(e) => {
          e.preventDefault();
          enviarComando();
        }}
      >
        <span className="estado-ponto" title="Estado do Jarvis">
          <i />
        </span>
        <input
          id="comando"
          autoComplete="off"
          spellCheck={false}
          placeholder={`Fale ou escreva para ${nome}…`}
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "ArrowUp" && historico.length) {
              e.preventDefault();
              const i = indice < 0 ? historico.length - 1 : Math.max(0, indice - 1);
              setIndice(i);
              setTexto(historico[i]);
            } else if (e.key === "ArrowDown" && indice >= 0) {
              e.preventDefault();
              const i = indice + 1;
              if (i >= historico.length) {
                setIndice(-1);
                setTexto("");
              } else {
                setIndice(i);
                setTexto(historico[i]);
              }
            }
          }}
        />
        <button type="button" className="v-botao fantasma redondo" title="Entregar um arquivo" onClick={() => acao("arquivo")}>
          <Icone nome="anexo" />
        </button>
        <button
          type="button"
          className={`v-botao redondo mic ${mudo ? "desligado" : ""}`}
          title={mudo ? "Abrir o microfone · F4" : "Silenciar o microfone · F4"}
          aria-pressed={!mudo}
          onClick={() => acao("mudo")}
        >
          <Icone nome={mudo ? "mic-off" : "mic"} />
        </button>
        <button type="button" className="v-botao redondo" title="Interromper · Esc" onClick={() => acao("interromper")}>
          <Icone nome="parar" />
        </button>
        <button type="submit" className="v-botao primario redondo" title="Enviar · Enter" disabled={!texto.trim()}>
          <Icone nome="enviar" />
        </button>
      </form>
      <nav className="v-vidro-3 dock-apps" aria-label="Aplicativos">
        {apps.map((a, i) => (
          <span key={a.id} style={{ display: "contents" }}>
            {i === apps.length - 1 && <span className="dock-sep" />}
            <button type="button" className={`app ${a.ativo ? "ativo" : ""} ${a.opcional ? "opcional" : ""}`} onClick={a.fazer}>
              <Icone nome={a.icone} />
              <span className="dica">{a.dica}</span>
            </button>
          </span>
        ))}
      </nav>
    </div>
  );
}

const chegada = new WeakMap<Linha, number>();

/** As duas últimas falas que ainda estão "no ar" (8 s a sua, 14 s a do Jarvis). */
export function useLegendas(): Linha[] {
  const log = useLoja((e) => e.log);
  const [agora, setAgora] = useState(Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setAgora(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);
  const falas = log.filter((l) => l.tag === "voce" || l.tag === "jarvis").slice(-2);
  falas.forEach((l) => {
    if (!chegada.has(l)) chegada.set(l, Date.now());
  });
  return falas.filter((l) => agora - (chegada.get(l) || 0) < (l.tag === "jarvis" ? 14000 : 8000));
}

/** Legenda da conversa na faixa própria acima do estado do motor. */
export function Legendas({ vivas }: { vivas: Linha[] }) {
  const nome = useLoja((e) => e.config.nome);
  return (
    <div className="legendas" aria-live="polite">
      {vivas.map((l, i) => (
        <div key={i + l.texto.slice(0, 12)} className={`legenda ${l.tag}`}>
          <span className="legenda-texto">
            <b>{l.tag === "voce" ? "Você" : nome}</b>
            {l.texto}
          </span>
        </div>
      ))}
    </div>
  );
}
