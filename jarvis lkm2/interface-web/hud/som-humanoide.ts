// Desenho de som da forma humanoide, sintetizado na hora com WebAudio (nenhum arquivo).
// Acompanha a abertura do busto.ts:
//   0,0 s  ignição: um baque grave e um estalo quando o nó acende
//   0,3 s  subida: ruído filtrado e dois osciladores subindo de tom enquanto a fita gira,
//          com faíscas agudas espalhadas no estéreo
//   5,2 s  um instante de silêncio
//   5,3 s  impacto (IMPACTO do busto.ts): queda de tom no sub, estouro de ar, um acorde
//          grave que fica soando e um sino agudo no eco
// A saída é o contrário: um sopro que desce e um baque fraco.
// Tudo passa por um compressor e um eco gerado (ruído que decai), então nada estoura.

import { IMPACTO } from "./busto";

let ctx: AudioContext | null = null;
let saida: { entrada: GainNode; eco: GainNode } | null = null;
let ativos: AudioScheduledSourceNode[] = [];

/** Liga a cadeia de saída num contexto (o real ou um offline, para teste). */
function cadeia(c: BaseAudioContext, volume = 0.55) {
  const comp = c.createDynamicsCompressor();
  comp.threshold.value = -14;
  comp.knee.value = 10;
  comp.ratio.value = 4;
  comp.attack.value = 0.004;
  comp.release.value = 0.25;
  const mestre = c.createGain();
  mestre.gain.value = volume;
  comp.connect(mestre).connect(c.destination);

  const entrada = c.createGain();
  entrada.connect(comp);
  // Eco: resposta de sala sintética, 3,2 s, estéreo.
  const conv = c.createConvolver();
  const dur = 3.2;
  const ir = c.createBuffer(2, Math.floor(c.sampleRate * dur), c.sampleRate);
  for (let ch = 0; ch < 2; ch++) {
    const d = ir.getChannelData(ch);
    for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / d.length, 2.6);
  }
  conv.buffer = ir;
  const eco = c.createGain();
  eco.gain.value = 0.5;
  eco.connect(conv).connect(comp);
  return { entrada, eco };
}

function ruido(c: BaseAudioContext, dur: number) {
  const b = c.createBuffer(1, Math.floor(c.sampleRate * dur), c.sampleRate);
  const d = b.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  const s = c.createBufferSource();
  s.buffer = b;
  return s;
}

function saturar(c: BaseAudioContext, k = 2.5) {
  const w = c.createWaveShaper();
  const n = 1024;
  const curva = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const x = (i / (n - 1)) * 2 - 1;
    curva[i] = Math.tanh(k * x) / Math.tanh(k);
  }
  w.curve = curva;
  return w;
}

/** Envelope: sobe até `pico` em `ataque` e cai até quase zero em `queda`. */
function envelope(g: GainNode, t: number, pico: number, ataque: number, queda: number) {
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(pico, t + ataque);
  g.gain.exponentialRampToValueAtTime(0.0001, t + ataque + queda);
}

function tocar<T extends AudioScheduledSourceNode>(n: T, ini: number, fim: number): T {
  n.start(ini);
  n.stop(fim);
  ativos.push(n);
  n.onended = () => {
    ativos = ativos.filter((a) => a !== n);
  };
  return n;
}

/** Monta a abertura num contexto, a partir do instante t0. */
export function montarAbertura(c: BaseAudioContext, s: { entrada: GainNode; eco: GainNode }, t0: number) {
  const imp = t0 + IMPACTO;

  // ---- ignição: baque grave + estalo
  {
    const o = c.createOscillator();
    o.type = "sine";
    o.frequency.setValueAtTime(90, t0);
    o.frequency.exponentialRampToValueAtTime(34, t0 + 0.7);
    const g = c.createGain();
    envelope(g, t0, 0.9, 0.012, 1.3);
    o.connect(g).connect(s.entrada);
    tocar(o, t0, t0 + 1.5);
    const n = ruido(c, 0.2);
    const f = c.createBiquadFilter();
    f.type = "highpass";
    f.frequency.value = 2500;
    const gn = c.createGain();
    envelope(gn, t0, 0.35, 0.002, 0.09);
    n.connect(f).connect(gn);
    gn.connect(s.entrada);
    gn.connect(s.eco);
    tocar(n, t0, t0 + 0.2);
  }

  // ---- subida: ruído com filtro passa-faixa varrendo para cima
  {
    const ini = t0 + 0.3;
    const fim = imp - 0.1;
    const n = ruido(c, fim - ini + 0.1);
    const f = c.createBiquadFilter();
    f.type = "bandpass";
    f.Q.value = 2.2;
    f.frequency.setValueAtTime(260, ini);
    f.frequency.exponentialRampToValueAtTime(5200, fim);
    const g = c.createGain();
    g.gain.setValueAtTime(0.0001, ini);
    g.gain.linearRampToValueAtTime(0.09, ini + 1.2);
    g.gain.exponentialRampToValueAtTime(0.36, fim - 0.05);
    g.gain.linearRampToValueAtTime(0.0001, fim);
    n.connect(f).connect(g);
    g.connect(s.entrada);
    g.connect(s.eco);
    tocar(n, ini, fim + 0.05);

    // Dois serrotes desafinados subindo de tom por baixo de tudo.
    for (const des of [-7, 7]) {
      const o = c.createOscillator();
      o.type = "sawtooth";
      o.detune.value = des;
      o.frequency.setValueAtTime(55, ini);
      o.frequency.exponentialRampToValueAtTime(220, fim);
      const lp = c.createBiquadFilter();
      lp.type = "lowpass";
      lp.Q.value = 6;
      lp.frequency.setValueAtTime(180, ini);
      lp.frequency.exponentialRampToValueAtTime(2600, fim);
      const go = c.createGain();
      go.gain.setValueAtTime(0.0001, ini);
      go.gain.linearRampToValueAtTime(0.04, ini + 1.2);
      go.gain.exponentialRampToValueAtTime(0.12, fim - 0.05);
      go.gain.linearRampToValueAtTime(0.0001, fim);
      o.connect(lp).connect(go).connect(s.entrada);
      tocar(o, ini, fim + 0.05);
    }

    // Faíscas: grãos curtos e agudos, mais densos perto do impacto.
    for (let i = 0; i < 46; i++) {
      const t = ini + Math.pow(Math.random(), 0.7) * (fim - ini - 0.2);
      const o = c.createOscillator();
      o.type = Math.random() < 0.5 ? "sine" : "triangle";
      o.frequency.value = 1400 + Math.random() * 4200;
      const g = c.createGain();
      envelope(g, t, 0.05 + Math.random() * 0.05, 0.003, 0.05 + Math.random() * 0.08);
      const p = c.createStereoPanner();
      p.pan.value = Math.random() * 1.8 - 0.9;
      o.connect(g).connect(p);
      p.connect(s.entrada);
      p.connect(s.eco);
      tocar(o, t, t + 0.2);
    }
  }

  // ---- impacto
  {
    // Sub com queda de tom, saturado.
    const o = c.createOscillator();
    o.type = "sine";
    o.frequency.setValueAtTime(120, imp);
    o.frequency.exponentialRampToValueAtTime(27, imp + 1.6);
    const g = c.createGain();
    envelope(g, imp, 1.0, 0.008, 2.8);
    o.connect(saturar(c, 2.2)).connect(g).connect(s.entrada);
    tocar(o, imp, imp + 3);

    // Estouro de ar.
    const n = ruido(c, 2.2);
    const f = c.createBiquadFilter();
    f.type = "lowpass";
    f.frequency.setValueAtTime(5000, imp);
    f.frequency.exponentialRampToValueAtTime(300, imp + 1.6);
    const gn = c.createGain();
    envelope(gn, imp, 0.5, 0.005, 1.7);
    n.connect(f).connect(gn);
    gn.connect(s.entrada);
    gn.connect(s.eco);
    tocar(n, imp, imp + 2.2);

    // Acorde grave que fica (ré menor aberto), entrando devagar e sumindo em 5 s.
    for (const [freq, vol] of [[73.42, 0.06], [110, 0.05], [146.83, 0.045], [220, 0.035], [293.66, 0.025], [349.23, 0.018]] as const) {
      for (const des of [-6, 6]) {
        const a = c.createOscillator();
        a.type = "sawtooth";
        a.frequency.value = freq;
        a.detune.value = des;
        const lp = c.createBiquadFilter();
        lp.type = "lowpass";
        lp.frequency.setValueAtTime(400, imp);
        lp.frequency.linearRampToValueAtTime(1400, imp + 1.2);
        lp.frequency.exponentialRampToValueAtTime(300, imp + 5.5);
        const ga = c.createGain();
        ga.gain.setValueAtTime(0.0001, imp);
        ga.gain.exponentialRampToValueAtTime(vol, imp + 0.35);
        ga.gain.exponentialRampToValueAtTime(0.0001, imp + 5.8);
        a.connect(lp).connect(ga);
        ga.connect(s.entrada);
        ga.connect(s.eco);
        tocar(a, imp, imp + 6);
      }
    }

    // Sino agudo no eco.
    for (const [freq, vol] of [[1318.5, 0.05], [1975.5, 0.03], [2637, 0.02]] as const) {
      const b = c.createOscillator();
      b.type = "sine";
      b.frequency.value = freq;
      const gb = c.createGain();
      envelope(gb, imp + 0.04, vol, 0.004, 3.2);
      b.connect(gb);
      gb.connect(s.eco);
      gb.connect(s.entrada);
      tocar(b, imp + 0.04, imp + 3.4);
    }
  }
}

/** Monta a saída: sopro descendo e um baque fraco. */
export function montarSaida(c: BaseAudioContext, s: { entrada: GainNode; eco: GainNode }, t0: number) {
  const dur = 2.4;
  const n = ruido(c, dur);
  const f = c.createBiquadFilter();
  f.type = "bandpass";
  f.Q.value = 2;
  f.frequency.setValueAtTime(4200, t0);
  f.frequency.exponentialRampToValueAtTime(180, t0 + dur);
  const g = c.createGain();
  g.gain.setValueAtTime(0.0001, t0);
  g.gain.exponentialRampToValueAtTime(0.25, t0 + 0.3);
  g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
  n.connect(f).connect(g);
  g.connect(s.entrada);
  g.connect(s.eco);
  tocar(n, t0, t0 + dur);
  const o = c.createOscillator();
  o.type = "sine";
  o.frequency.setValueAtTime(240, t0);
  o.frequency.exponentialRampToValueAtTime(38, t0 + dur);
  const go = c.createGain();
  go.gain.setValueAtTime(0.0001, t0);
  go.gain.exponentialRampToValueAtTime(0.25, t0 + 0.5);
  go.gain.exponentialRampToValueAtTime(0.0001, t0 + dur + 0.3);
  o.connect(go).connect(s.entrada);
  tocar(o, t0, t0 + dur + 0.4);
}

function pronto(): { c: AudioContext; s: { entrada: GainNode; eco: GainNode } } | null {
  try {
    if (!ctx) {
      ctx = new AudioContext({ latencyHint: "interactive" });
      saida = cadeia(ctx);
    }
    if (ctx.state === "suspended") void ctx.resume();
    return { c: ctx, s: saida! };
  } catch (e) {
    console.warn("som do humanoide indisponível", e);
    return null;
  }
}

/** Para tudo o que ainda está tocando (troca rápida de forma). */
export function silenciar() {
  const c = ctx;
  for (const n of ativos) {
    try {
      n.stop(c ? c.currentTime + 0.02 : 0);
    } catch {
      /* já parou */
    }
  }
  ativos = [];
}

export function somAbertura() {
  const p = pronto();
  if (!p) return;
  silenciar();
  montarAbertura(p.c, p.s, p.c.currentTime + 0.03);
}

export function somSaida() {
  const p = pronto();
  if (!p) return;
  silenciar();
  montarSaida(p.c, p.s, p.c.currentTime + 0.03);
}

/** Teste: renderiza a abertura num contexto offline e devolve pico e volume médio por segundo. */
export async function medirAbertura() {
  const c = new OfflineAudioContext(2, 44100 * 11, 44100);
  montarAbertura(c, cadeia(c), 0.05);
  const b = await c.startRendering();
  const d = b.getChannelData(0);
  let pico = 0;
  const porSegundo: number[] = [];
  for (let s = 0; s < 11; s++) {
    let soma = 0;
    for (let i = s * 44100; i < (s + 1) * 44100; i++) {
      soma += d[i] * d[i];
      pico = Math.max(pico, Math.abs(d[i]));
    }
    porSegundo.push(Math.round(Math.sqrt(soma / 44100) * 1000) / 1000);
  }
  return { pico: Math.round(pico * 1000) / 1000, rmsPorSegundo: porSegundo };
}
