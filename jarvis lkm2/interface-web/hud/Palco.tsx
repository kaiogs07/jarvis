// O centro do HUD: o núcleo orbital e tudo o que pode ocupar o lugar dele por um tempo
// (resposta longa, revisão de documento, vídeo, câmera, quiz e a cena do bom dia).
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Botao, Icone } from "../design/primitivos";
import { acao, relogio } from "./acoes";
import { rotuloEstado } from "./pecas";
import { Legendas, useLegendas } from "./Dock";
import { audio, mudar, useLoja } from "./loja";
import { criarNucleo, type Nucleo } from "./nucleo";

function polar(r: number, graus: number) {
  const a = ((graus - 90) * Math.PI) / 180;
  return [500 + r * Math.cos(a), 500 + r * Math.sin(a)];
}

function arco(r: number, de: number, ate: number) {
  const [x1, y1] = polar(r, de);
  const [x2, y2] = polar(r, ate);
  const grande = Math.abs(ate - de) > 180 ? 1 : 0;
  const sentido = ate > de ? 1 : 0;
  return `M ${x1} ${y1} A ${r} ${r} 0 ${grande} ${sentido} ${x2} ${y2}`;
}

function Moldura({ cpu, ram }: { cpu: number; ram: number }) {
  const marcas = [];
  for (let i = 0; i < 120; i++) {
    const longo = i % 10 === 0;
    const [x1, y1] = polar(longo ? 440 : 448, i * 3);
    const [x2, y2] = polar(458, i * 3);
    marcas.push(<line key={i} x1={x1} y1={y1} x2={x2} y2={y2} strokeWidth={longo ? 1.4 : 0.8} opacity={longo ? 0.4 : 0.18} />);
  }
  // CPU na esquerda (de 225° a 315°), RAM na direita (de 135° a 45°): arcos que enchem com o uso.
  const cpuFim = 225 + (Math.min(100, cpu) / 100) * 90;
  const ramFim = 135 - (Math.min(100, ram) / 100) * 90;
  return (
    <div className="moldura" aria-hidden="true">
      <svg viewBox="0 0 1000 1000" fill="none" stroke="currentColor">
        <circle cx="500" cy="500" r="476" strokeWidth="1" opacity="0.10" />
        <g className="giro">{marcas}</g>
        <g className="giro-lento">
          <circle cx="500" cy="500" r="414" strokeWidth="1" strokeDasharray="2 12" opacity="0.22" />
        </g>
        <path d={arco(476, 225, 315)} strokeWidth="1" opacity="0.18" />
        <path d={arco(476, 135, 45)} strokeWidth="1" opacity="0.18" />
        {cpu > 0 && <path d={arco(476, 225, cpuFim)} strokeWidth="3" strokeLinecap="round" opacity="0.85" />}
        {ram > 0 && <path d={arco(476, 135, ramFim)} strokeWidth="3" strokeLinecap="round" opacity="0.85" />}
        {[0, 90, 180, 270].map((g) => {
          const [x1, y1] = polar(486, g);
          const [x2, y2] = polar(500, g);
          return <line key={g} x1={x1} y1={y1} x2={x2} y2={y2} strokeWidth="1.5" opacity="0.5" />;
        })}
      </svg>
    </div>
  );
}

export function Onda() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let vivo = true;
    let fase = 0;
    const barras = Array.from(ref.current?.children || []) as HTMLElement[];
    const passo = () => {
      if (!vivo) return;
      fase += 0.18;
      const n = audio.nivel;
      barras.forEach((b, i) => {
        const centro = 1 - Math.abs(i - (barras.length - 1) / 2) / (barras.length / 2);
        const h = 3 + n * 26 * centro * (0.55 + 0.45 * Math.sin(fase + i * 0.9));
        b.style.height = `${Math.max(3, h).toFixed(1)}px`;
      });
      requestAnimationFrame(passo);
    };
    requestAnimationFrame(passo);
    return () => {
      vivo = false;
    };
  }, []);
  return (
    <div className="onda" ref={ref}>
      {Array.from({ length: 21 }, (_, i) => (
        <i key={i} />
      ))}
    </div>
  );
}

/** Move os anéis da moldura e os pontos que pulsam junto com cada desenho do núcleo.
 *  Soltos em CSS, eles faziam a tela inteira ser redesenhada 60 vezes por segundo com o Jarvis parado. */
function criarCompasso() {
  const semMovimento = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const pulsos = () =>
    Array.from(document.querySelectorAll(".v-ponto.vivo")).flatMap((ponto) =>
      ponto.getAnimations().filter((a) => (a as CSSAnimation).animationName === "v-pulso"),
    );
  const virar = (anel: string, graus: number) =>
    document.querySelector<SVGGElement>(`.moldura .${anel}`)?.style.setProperty("transform", `rotate(${graus.toFixed(3)}deg)`);
  let ultimo = performance.now();
  let giro = 0;
  let lento = 0;
  return {
    andar: () => {
      const agora = performance.now();
      const dt = agora - ultimo;
      ultimo = agora;
      if (semMovimento) return;
      // Uma volta a cada 160 s; o de dentro, ao contrário, a cada 300 s.
      if (document.documentElement.dataset.visual !== "desligado") giro = (giro + (dt * 360) / 160_000) % 360;
      lento = (lento - (dt * 360) / 300_000) % 360;
      virar("giro", giro);
      virar("giro-lento", lento);
      for (const pulso of pulsos()) {
        const em = Number(pulso.currentTime ?? 0);
        if (pulso.playState !== "paused") pulso.pause();
        pulso.currentTime = em + dt;
      }
    },
    // Sem o núcleo para dar o compasso, os pontos voltam a pulsar por conta própria.
    soltar: () => pulsos().forEach((pulso) => pulso.play()),
  };
}

function CanvasNucleo() {
  const ref = useRef<HTMLCanvasElement>(null);
  const halo = useRef<HTMLDivElement>(null);
  const nucleo = useRef<Nucleo | null>(null);
  const visual = useLoja((e) => e.motor.visual);
  useEffect(() => {
    if (!ref.current) return;
    const compasso = criarCompasso();
    try {
      nucleo.current = criarNucleo(ref.current, (amp) => {
        compasso.andar();
        halo.current?.style.setProperty("--halo", (1 + amp * 0.18).toFixed(3));
      });
    } catch (e) {
      console.error("núcleo indisponível", e);
    }
    window.__hud = { ...(window.__hud as NonNullable<typeof window.__hud>), nucleo: () => nucleo.current?.info() ?? { rotacao: 0, cor: [0, 0, 0], quadros: 0 } };
    return () => {
      nucleo.current?.parar();
      compasso.soltar();
    };
  }, []);
  useEffect(() => {
    nucleo.current?.definirVisual(visual);
  }, [visual]);
  return (
    <>
      <div className="halo" ref={halo} />
      <canvas className="nucleo" ref={ref} />
    </>
  );
}

export function Conteudo() {
  const c = useLoja((e) => e.conteudo);
  const r = useLoja((e) => e.revisao);
  if (r) {
    const ordem: Record<string, number> = { serious: 0, caution: 1, note: 2 };
    const achados = [...r.achados].sort((a, b) => (ordem[a.severity] ?? 3) - (ordem[b.severity] ?? 3));
    return (
      <section className="v-vidro-denso palco-cartao largo" style={{ borderRadius: "var(--r-janela)" }}>
        <div className="palco-cab">
          <Icone nome="arquivo" style={{ color: "var(--acento)" }} />
          <h3>{r.titulo}</h3>
          <span className="v-legenda v-mono">{r.hora}</span>
          <Botao variante="fantasma" redondo tam="p" icone="fechar" aria-label="Fechar" onClick={() => mudar({ revisao: null })} />
        </div>
        <div className="palco-corpo v-rolagem">
          {r.resumo && <div className="resumo-revisao">{r.resumo}</div>}
          {achados.map((f, i) => (
            <div className={`achado ${f.severity || "note"}`} key={i}>
              <i className="marca-sev" />
              <h4>{f.heading}</h4>
              {f.detail && <p>{f.detail}</p>}
              {f.quote && <blockquote>“{f.quote}”</blockquote>}
              {f.suggestion && <div className="sugestao">→ {f.suggestion}</div>}
            </div>
          ))}
          {r.incertos.length > 0 && (
            <div style={{ whiteSpace: "normal", borderTop: "1px solid var(--divisor)", paddingTop: 10, color: "var(--texto-2)" }}>
              <div className="v-eyebrow" style={{ marginBottom: 6 }}>O documento não define</div>
              {r.incertos.map((u, i) => (
                <div key={i}>· {u}</div>
              ))}
            </div>
          )}
        </div>
      </section>
    );
  }
  if (!c) return null;
  return (
    <section className="v-vidro-denso palco-cartao" style={{ borderRadius: "var(--r-janela)" }}>
      <div className="palco-cab">
        <Icone nome="brilho" style={{ color: "var(--acento)" }} />
        <h3>{c.titulo}</h3>
        <span className="v-legenda v-mono">{c.hora}</span>
        <Botao variante="fantasma" redondo tam="p" icone="copiar" title="Copiar" onClick={() => navigator.clipboard?.writeText(c.texto)} />
        <Botao variante="fantasma" redondo tam="p" icone="fechar" aria-label="Fechar" onClick={() => mudar({ conteudo: null })} />
      </div>
      <div className="palco-corpo v-rolagem">{c.texto}</div>
    </section>
  );
}

export function Video() {
  const v = useLoja((e) => e.video);
  const area = useRef<HTMLDivElement>(null);
  const [arrastando, setArrastando] = useState<number | null>(null);
  useLayoutEffect(() => {
    if (!v.aberto || !area.current) {
      acao("video_area", { x: 0, y: 0, w: 0, h: 0 });
      return;
    }
    const el = area.current;
    const informar = () => {
      const r = el.getBoundingClientRect();
      acao("video_area", { x: r.left, y: r.top, w: r.width, h: r.height });
    };
    const obs = new ResizeObserver(informar);
    obs.observe(el);
    window.addEventListener("resize", informar);
    informar();
    return () => {
      obs.disconnect();
      window.removeEventListener("resize", informar);
    };
  }, [v.aberto]);
  if (!v.aberto) return null;
  const dur = v.dur || 0;
  const pos = arrastando ?? v.pos ?? 0;
  const ctl = (args: Record<string, unknown>) => acao("video", args);
  return (
    <section className="v-vidro-denso tela-media" style={{ borderRadius: "var(--r-janela)" }}>
      <div className="palco-cab">
        <Icone nome="video" style={{ color: "var(--acento)" }} />
        <h3>{v.titulo || "Vídeo"}</h3>
        <Botao tam="p" icone={v.mudo ? "som-off" : "som"} onClick={() => ctl({ acao: "mudo" })}>
          {v.mudo ? "Sem som" : "Com som"}
        </Botao>
        <Botao variante="fantasma" redondo tam="p" icone="fechar" aria-label="Fechar vídeo" onClick={() => ctl({ acao: "fechar" })} />
      </div>
      <div className="area" ref={area} />
      <div className="media-ctl">
        <Botao variante="fantasma" redondo tam="p" title="Voltar 10 s" onClick={() => ctl({ acao: "buscar", ms: -10000, relativo: true })}>
          <span className="v-mono" style={{ fontSize: 10 }}>-10</span>
        </Botao>
        <Botao redondo icone={v.pausado ? "play" : "pausa"} title="Pausar ou continuar" onClick={() => ctl({ acao: "pausar" })} />
        <Botao variante="fantasma" redondo tam="p" title="Avançar 10 s" onClick={() => ctl({ acao: "buscar", ms: 10000, relativo: true })}>
          <span className="v-mono" style={{ fontSize: 10 }}>+10</span>
        </Botao>
        <input
          type="range"
          min={0}
          max={Math.max(1, dur)}
          value={pos}
          onChange={(e) => setArrastando(Number(e.target.value))}
          onPointerUp={() => {
            if (arrastando != null) ctl({ acao: "buscar", ms: arrastando, relativo: false });
            setArrastando(null);
          }}
        />
        <span className="v-mono">
          {relogio(pos)} / {relogio(dur)}
        </span>
        <Icone nome="som" tam="p" />
        <input className="volume" type="range" min={0} max={100} value={v.volume ?? 80} onChange={(e) => ctl({ acao: "volume", valor: Number(e.target.value) })} />
      </div>
    </section>
  );
}

export function Camera() {
  const c = useLoja((e) => e.camera);
  if (!c.ativa) return null;
  return (
    <section className="v-vidro-denso tela-media" style={{ borderRadius: "var(--r-janela)" }}>
      <div className="palco-cab">
        <Icone nome="camera" style={{ color: "var(--acento)" }} />
        <h3>Câmera ao vivo</h3>
        <Botao tam="p" icone="fechar" onClick={() => acao("camera_parar")}>
          Fechar
        </Botao>
      </div>
      <div className="area">{c.url ? <img src={c.url} alt="Câmera" /> : <div className="v-esqueleto" style={{ height: "100%" }} />}</div>
      <div style={{ height: 12 }} />
    </section>
  );
}

export function Quiz() {
  const q = useLoja((e) => e.quiz);
  const [resposta, setResposta] = useState("");
  const [veredito, setVeredito] = useState<any>(null);
  useEffect(() => {
    setResposta("");
    setVeredito(q?.veredito ?? null);
  }, [q?.i, q?.pergunta]);
  if (!q) return null;
  const responder = async (texto: string) => {
    const r = await acao<any>("quiz_responder", { resposta: texto });
    if (r) setVeredito(r);
  };
  const classe = veredito ? (veredito.correto === true ? "certo" : veredito.correto === false ? "errado" : "aberto") : "";
  const textoVeredito = veredito
    ? veredito.correto === true
      ? "Correto."
      : veredito.correto === false
        ? `Resposta: ${veredito.esperado}`
        : "Anotado — vou revisar esta com você."
    : "";
  return (
    <section className="v-vidro-denso quiz" style={{ borderRadius: "var(--r-janela)" }}>
      <div className="v-widget-cab">
        <Icone nome="brilho" tam="p" style={{ color: "var(--acento)" }} />
        <span className="v-eyebrow">{q.topico || "Quiz"}</span>
        <span className="v-mono v-legenda">
          {q.i + 1} / {q.total}
        </span>
        <Botao
          variante="fantasma"
          redondo
          tam="p"
          icone="fechar"
          aria-label="Encerrar quiz"
          onClick={() => {
            acao("quiz_fechar");
            mudar({ quiz: null });
          }}
        />
      </div>
      <div className="quiz-pergunta">{q.pergunta}</div>
      {q.opcoes.length ? (
        <div className="quiz-opcoes">
          {q.opcoes.map((o) => (
            <Botao key={o} disabled={!!veredito} onClick={() => responder(o)}>
              {o}
            </Botao>
          ))}
        </div>
      ) : (
        <form
          style={{ display: "flex", gap: 8 }}
          onSubmit={(e) => {
            e.preventDefault();
            if (!veredito) responder(resposta);
          }}
        >
          <input className="v-campo" autoFocus placeholder="Sua resposta" value={resposta} disabled={!!veredito} onChange={(e) => setResposta(e.target.value)} />
          <Botao variante="primario" type="submit" disabled={!!veredito}>
            Responder
          </Botao>
        </form>
      )}
      {veredito && (
        <>
          <div className={`quiz-nota ${classe}`}>
            {textoVeredito}
            {veredito.nota ? `\n${veredito.nota}` : ""}
          </div>
          <div style={{ display: "flex", justifyContent: "flex-end" }}>
            <Botao variante="primario" icone="avancar" autoFocus onClick={() => acao("quiz_proxima")}>
              {veredito.ultima ? "Concluir" : "Próxima"}
            </Botao>
          </div>
        </>
      )}
    </section>
  );
}

function Briefing() {
  const b = useLoja((e) => e.briefing);
  const persona = useLoja((e) => e.persona);
  useEffect(() => {
    if (!b) return;
    const t = window.setTimeout(() => mudar({ briefing: null }), 48000);
    return () => window.clearTimeout(t);
  }, [b?.quando]);
  if (!b || persona !== "jarvis") return null;
  return (
    <section className="briefing v-vidro-denso" aria-label="Resumo do briefing">
      <header>
        <small>Briefing{b.hora ? ` · ${b.hora}` : ""}</small>
        <Botao variante="fantasma" redondo tam="p" icone="fechar" aria-label="Fechar briefing" onClick={() => mudar({ briefing: null })} />
      </header>
      <div className="briefing-corpo">
        <h2>{b.prioridade}</h2>
        {b.detalhe && <p>{b.detalhe}</p>}
        {b.linhas.length > 0 && (
          <ul>
            {b.linhas.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

export function Palco() {
  const motor = useLoja((e) => e.motor);
  const pacote = useLoja((e) => e.pacote);
  const ocupado = useLoja((e) => e.video.aberto || e.camera.ativa);
  const quiz = useLoja((e) => Boolean(e.quiz));
  const vivas = useLegendas();
  const mostrarLegendas = vivas.length > 0 && !quiz && !ocupado;
  const aneis: any[] = pacote.aneis || [];
  const cpu = aneis.find((a) => a.id === "cpu")?.pct ?? 0;
  const ram = aneis.find((a) => a.id === "ram")?.pct ?? 0;
  const tokens = pacote.tokens || {};
  return (
    <main className={`palco${mostrarLegendas ? " com-legendas" : ""}`}>
      <CanvasNucleo />
      {!ocupado && (
        <>
          <Moldura cpu={cpu} ram={ram} />
          <div className="leitura-lado esq">
            <span>Processamento</span>
            <strong>{Math.round(cpu)}%</strong>
            <i />
          </div>
          <div className="leitura-lado dir">
            <span>Memória</span>
            <strong>{Math.round(ram)}%</strong>
            <i />
          </div>
          <div className="rotulo-estado">
            <Onda />
            <strong>{rotuloEstado(motor.visual, motor.estado)}</strong>
            <span>
              {Number(tokens.tokens || 0).toLocaleString("pt-BR")} tokens · {tokens.chamadas || 0} chamadas
            </span>
          </div>
          {mostrarLegendas && <div className="faixa-fala"><Legendas vivas={vivas} /></div>}
        </>
      )}
      <Briefing />
      <Conteudo />
      <Video />
      <Camera />
      <Quiz />
    </main>
  );
}
