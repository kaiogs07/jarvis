// A forma humanoide ocupa a tela inteira no lugar do HUD (o orbe pausa enquanto ela está aberta).
// Entra pela voz ("Jarvis, revele sua identidade") e sai pela voz ou pelo botão SAIR.
// A abertura tem som (som-humanoide.ts) e um título que entra no impacto (IMPACTO do busto.ts).
//
// Câmera: com ela ligada (botão CÂMERA ou pela voz), o Python guarda cada quadro em
// jarvis://app/midia/humano e a mão é achada aqui mesmo, com o rastreador do holograma.
// A cabeça olha para a mão, a palma aberta mexe nas partículas e a pinça é a vez de falar.
import { useEffect, useRef, useState } from "react";
import { acao, alcaArraste } from "./acoes";
import { rotuloEstado } from "./pecas";
import { criarHumanoide, IMPACTO, type Humanoide as Controle } from "./busto";
import { Legendas, useLegendas } from "./Dock";
import { audio, useLoja } from "./loja";
import { medirAbertura, somAbertura, somSaida } from "./som-humanoide";

type MaoTela = { x: number; y: number; gesto: string };

// Bancada: mãos falsas por alguns segundos (window.__hud.humanoMao).
let falsas: { maos: MaoTela[]; ate: number } | null = null;
// Diagnóstico do laço da câmera (window.__humanoCamera): quadros lidos, com mão, último gesto, ms por quadro.
const diag = { quadros: 0, comMao: 0, falhas: 0, gesto: "", ms: 0, rastreador: "carregando", tamanho: "" };
(window as unknown as Record<string, unknown>).__humanoCamera = diag;

const espera = (ms: number) => new Promise((ok) => setTimeout(ok, ms));
// A mão quase nunca chega à borda da imagem: o miolo da câmera cobre a tela toda.
const esticar = (v: number) => Math.min(1, Math.max(0, 0.5 + (v - 0.5) * 1.5));

/** Laço da câmera: busca o quadro mais recente, acha a mão e chama `aoMao` (~30 por segundo). */
function useMaoNaCamera(ligada: boolean, aoMao: (m: MaoTela | null) => void, aoErro: (texto: string) => void) {
  const cb = useRef(aoMao);
  cb.current = aoMao;
  const erro = useRef(aoErro);
  erro.current = aoErro;
  useEffect(() => {
    if (!ligada) return;
    let vivo = true;
    (async () => {
      type Rastreador = Awaited<ReturnType<typeof import("../holograma/maos").criarRastreador>>;
      let rastreador: Rastreador | null = null;
      let leitor: InstanceType<typeof import("../holograma/maos").LeitorDeGestos> | null = null;
      try {
        const mod = await import("../holograma/maos");
        leitor = new mod.LeitorDeGestos();
        rastreador = await mod.criarRastreador();
        diag.rastreador = "pronto";
      } catch (e) {
        diag.rastreador = `falhou: ${(e as Error).message}`;
        erro.current(`o rastreador de mão não carregou (${(e as Error).message})`);
      }
      let ultimoTs = 0;
      while (vivo) {
        const ini = performance.now();
        if (falsas && ini < falsas.ate) {
          cb.current(falsas.maos[0] ?? null);
        } else {
          falsas = null;
          try {
            const r = await fetch(`jarvis://app/midia/humano?t=${ini}`, { cache: "no-store" });
            if (!r.ok) throw new Error(String(r.status));
            const bmp = await createImageBitmap(await r.blob());
            if (rastreador && leitor && vivo) {
              const ts = Math.max(ultimoTs + 1, performance.now());
              ultimoTs = ts;
              const res = rastreador.detectForVideo(bmp, ts);
              const lados = (res.handedness || []).map((c) => c[0]?.categoryName || "");
              const maos = leitor.ler(res.landmarks, lados, bmp.width / bmp.height);
              const m = maos[0];
              diag.quadros++;
              diag.tamanho = `${bmp.width}x${bmp.height}`;
              diag.ms = Math.round(performance.now() - ini);
              if (m) diag.comMao++;
              diag.gesto = m?.gesto ?? "";
              if (!m) cb.current(null);
              else {
                const ponto = m.gesto === "pinca" ? m.pinca : m.gesto === "aponta" ? m.ponta : m.centro;
                cb.current({ x: esticar(ponto.x), y: esticar(ponto.y), gesto: m.gesto });
              }
            }
            bmp.close();
          } catch {
            diag.falhas++;
            cb.current(null);
            await espera(250);
          }
        }
        await espera(Math.max(4, 33 - (performance.now() - ini)));
      }
      rastreador?.close();
    })();
    return () => {
      vivo = false;
      cb.current(null);
    };
  }, [ligada]);
}

function Cena({
  controle,
  saindo,
  montanhas,
  aoSair,
}: {
  controle: React.MutableRefObject<Controle | null>;
  saindo: boolean;
  montanhas: boolean;
  aoSair: () => void;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const h = controle;
  const visual = useLoja((e) => e.motor.visual);
  const sair = useRef(aoSair);
  sair.current = aoSair;
  const primeira = useRef(true);

  useEffect(() => {
    if (!ref.current) return;
    try {
      h.current = criarHumanoide(ref.current, montanhas);
    } catch (e) {
      console.error("humanoide indisponível", e);
    }
    if (!h.current) {
      sair.current();
      return;
    }
    somAbertura();
    window.__hud = {
      ...(window.__hud as NonNullable<typeof window.__hud>),
      humanoide: () => h.current?.info() ?? null,
      somHumanoide: medirAbertura,
      humanoMao: (maos, segundos = 2) => {
        falsas = { maos, ate: performance.now() + segundos * 1000 };
      },
    };
    return () => {
      h.current?.parar();
      h.current = null;
    };
  }, []);
  useEffect(() => {
    h.current?.definirVisual(visual);
  }, [visual]);
  useEffect(() => {
    h.current?.definirCenario(montanhas);
  }, [montanhas]);
  useEffect(() => {
    if (primeira.current) {
      primeira.current = false;
      return;
    }
    if (saindo) {
      somSaida();
      h.current?.desfazer(() => sair.current());
    } else {
      // Pediu de volta no meio da saída: o busto se remonta de onde estava.
      h.current?.formar();
    }
  }, [saindo]);

  const pos = (e: React.MouseEvent) => {
    const r = ref.current!.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height] as const;
  };
  return (
    <canvas
      className="hm-canvas"
      ref={ref}
      onMouseMove={(e) => h.current?.olhar(...pos(e))}
      onMouseDown={(e) => {
        if (e.button === 0) h.current?.tocar(...pos(e));
      }}
    />
  );
}

const STATUS: Record<string, string> = {
  escutando: "OUVINDO",
  falando: "FALANDO",
  pensando: "PROCESSANDO",
  desligado: "MUDO",
  ocioso: "EM ESPERA",
};

const GESTO: Record<string, string> = {
  pinca: "PINÇA · FALE",
  palma: "PALMA ABERTA",
  aponta: "APONTANDO",
  punho: "PUNHO",
  livre: "MÃO À VISTA",
};

/** Barrinha que segue o nível da voz, direto do `audio` (sem passar pelo React). */
function Medidor() {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    let vivo = true;
    const passo = () => {
      if (!vivo) return;
      if (ref.current) ref.current.style.transform = `scaleX(${Math.min(1, audio.nivel * 1.6).toFixed(3)})`;
      requestAnimationFrame(passo);
    };
    requestAnimationFrame(passo);
    return () => {
      vivo = false;
    };
  }, []);
  return (
    <i className="hm-medidor">
      <em ref={ref} />
    </i>
  );
}

function Relogio() {
  const [s, setS] = useState(0);
  useEffect(() => {
    const t = window.setInterval(() => setS((v) => v + 1), 1000);
    return () => window.clearInterval(t);
  }, []);
  return (
    <b>
      {String(Math.floor(s / 60)).padStart(2, "0")}:{String(s % 60).padStart(2, "0")}
    </b>
  );
}

export function Humanoide() {
  const forma = useLoja((e) => e.forma);
  const persona = useLoja((e) => e.persona);
  const motor = useLoja((e) => e.motor);
  const nome = useLoja((e) => e.config.nome);
  const ativo = forma.forma === "humanoide" && persona === "jarvis";
  const [montado, setMontado] = useState(ativo);
  const [saindo, setSaindo] = useState(false);
  const [gesto, setGesto] = useState("");
  const [erroMao, setErroMao] = useState("");
  const vivas = useLegendas();
  const controle = useRef<Controle | null>(null);
  const cursor = useRef<HTMLDivElement>(null);
  const ultimoGesto = useRef("");

  useEffect(() => {
    if (ativo) {
      setMontado(true);
      setSaindo(false);
    } else if (montado) {
      setSaindo(true);
    }
  }, [ativo]);

  // Enquanto o humanoide está na tela, o HUD some e o orbe para de desenhar.
  useEffect(() => {
    document.documentElement.dataset.forma = montado ? "humanoide" : "orbe";
  }, [montado]);

  const camera = montado && !saindo && forma.camera;
  useMaoNaCamera(
    camera,
    (m) => {
      controle.current?.mao(m);
      const g = m?.gesto ?? "";
      const el = cursor.current;
      if (el) {
        el.style.opacity = m ? "1" : "0";
        if (m) el.style.transform = `translate(${(m.x * 100).toFixed(2)}vw, ${(m.y * 100).toFixed(2)}vh)`;
        el.dataset.gesto = g;
      }
      if (g === ultimoGesto.current) return;
      // A pinça é a vez de falar: entra → interrompe/acorda/abre o microfone; sai → solta (no "segurar para falar").
      if (g === "pinca") acao("forma_pinca", { segurando: true }).catch(() => {});
      else if (ultimoGesto.current === "pinca") acao("forma_pinca", { segurando: false }).catch(() => {});
      ultimoGesto.current = g;
      setGesto(g);
    },
    setErroMao,
  );
  useEffect(() => {
    if (!camera) {
      setGesto("");
      setErroMao("");
      if (ultimoGesto.current === "pinca") acao("forma_pinca", { segurando: false }).catch(() => {});
      ultimoGesto.current = "";
    }
  }, [camera]);

  if (!montado) return null;
  const status = motor.estado === "SLEEPING" ? "EM ESPERA" : (STATUS[motor.visual] ?? rotuloEstado(motor.visual, motor.estado).toUpperCase());
  const titulo = (nome || "Jarvis").toUpperCase().split("").join(".") + ".";
  const textoCamera = forma.camera_erro
    ? "SEM IMAGEM"
    : !forma.camera
      ? "DESLIGADA"
      : gesto
        ? GESTO[gesto] || "MÃO À VISTA"
        : forma.camera_nome
          ? "SEM MÃO À VISTA"
          : "ABRINDO…";
  return (
    <div
      className={`humanoide${saindo ? " saindo" : ""}`}
      aria-label="Jarvis em forma humanoide"
      style={{ ["--impacto" as string]: `${IMPACTO}s` }}
    >
      <Cena
        controle={controle}
        saindo={saindo}
        montanhas={forma.cenario !== "limpo"}
        aoSair={() => {
          setMontado(false);
          setSaindo(false);
        }}
      />
      <div className="hm-cursor" ref={cursor} aria-hidden="true">
        <i />
      </div>
      <div className="hm-cantos" aria-hidden="true">
        <i />
        <i />
        <i />
        <i />
      </div>
      <div className="hm-titulo" aria-hidden="true">
        <h1>{titulo}</h1>
        <span />
        <p>IDENTIDADE REVELADA</p>
      </div>
      <div className="hm-topo" onMouseDown={alcaArraste}>
        <button type="button" className="hm-sair" onClick={() => acao("forma", { forma: "orbe" })}>
          SAIR
        </button>
        <button
          type="button"
          className={`hm-sair hm-cam${forma.camera ? " ligada" : ""}`}
          title={forma.camera ? "Desligar a câmera da mão" : "Ligar a câmera para interagir com a mão"}
          aria-pressed={forma.camera}
          onClick={() => acao("forma_camera", { ligar: !forma.camera })}
        >
          CÂMERA
        </button>
        <button
          type="button"
          className={`hm-mic${motor.mudo ? " mudo" : ""}`}
          title={motor.mudo ? "Microfone silenciado (F4)" : "Microfone aberto (F4)"}
          aria-label={motor.mudo ? "Abrir microfone" : "Silenciar microfone"}
          onClick={() => acao("mudo")}
        >
          <i />
        </button>
      </div>
      <div className={`hm-telemetria ${motor.visual}`}>
        <div className="hm-linha">
          <span>STATUS</span>
          <b>{status}</b>
        </div>
        <div className="hm-linha">
          <span>VOZ</span>
          <Medidor />
        </div>
        <div className="hm-linha">
          <span>SESSÃO</span>
          <Relogio />
        </div>
        <div className="hm-linha">
          <span>CENÁRIO</span>
          <b>{forma.cenario === "limpo" ? "LIMPO" : "MONTANHAS"}</b>
        </div>
        <div className={`hm-linha${gesto === "pinca" ? " quente" : ""}`}>
          <span>CÂMERA</span>
          <b>{textoCamera}</b>
        </div>
        {forma.camera && !gesto && !forma.camera_erro && <small className="hm-dica">PINÇA = SUA VEZ DE FALAR · PALMA = TOCAR</small>}
        {(forma.camera_erro || erroMao) && <small className="hm-dica erro">{forma.camera_erro || erroMao}</small>}
      </div>
      <div className="hm-assinatura" aria-hidden="true">
        LKM2 <i /> FORMA HUMANOIDE
      </div>
      {vivas.length > 0 && (
        <div className="hm-legendas">
          <Legendas vivas={vivas} />
        </div>
      )}
    </div>
  );
}
