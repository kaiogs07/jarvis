import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { createRoot } from "react-dom/client";
import "../../design/fontes.css";
import "../../design/tokens.css";
import "../../design/base.css";
import "../hud.css";
import "./checkup.css";
import { Botao, Icone, Medidor, Pilula, Vidro } from "../../design/primitivos";
import { conectar, enviar, ouvir } from "../../src/ponte";
import { alcaArraste, janela } from "../acoes";
import { criarNucleo, TEMA_JARVIS, type Nucleo } from "../nucleo";

type Status = "ok" | "atencao" | "inativo" | "indisponivel";
type Modulo = { id: string; nome: string };
type Resultado = Modulo & { status: Status; detalhe: string };
type Identidade = { nome: string; acento: string; versao: string };
type Rodada = { id: number; executando: boolean; apresentado?: boolean; modulos: Modulo[]; itens: Resultado[]; iniciado: string; identidade?: Identidade };

const ESTADOS = {
  ok: { rotulo: "OK", icone: "check", token: "--acento" },
  atencao: { rotulo: "Atenção", icone: "alerta", token: "--alerta" },
  inativo: { rotulo: "Inativo", icone: "pausa", token: "--texto-3" },
  indisponivel: { rotulo: "Indisponível", icone: "menos", token: "--erro" },
};

const POSICOES: Record<string, [x: number, y: number]> = {
  voz: [46, 12], microfone: [64, 19], audio: [75, 35], camera: [76, 54], paineis: [69, 73],
  memoria: [56, 83], rede: [43, 83], disco: [30, 73], ram: [23, 53], cpu: [28, 31],
};
const ABERTURA_MS = 2_350;
const FEIXE_MS = 800;
const INTERVALO_MS = 345;
const VEREDITO_MS = 800;
const TEMA_CHECKUP = { ...TEMA_JARVIS, ritmo: 0.35, qps: 60 };

function Circuitos({ resultados, acento }: { resultados: Map<string, Resultado>; acento?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const desenhar = () => {
      const { width: w, height: h } = canvas.getBoundingClientRect();
      if (!w || !h) return;
      const dpr = Math.min(devicePixelRatio || 1, 2);
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const centroX = w * 0.5;
      const centroY = h * 0.49;
      const tema = getComputedStyle(canvas);

      Object.entries(POSICOES).forEach(([id, [x, y]], i) => {
        const a = w * x / 100;
        const b = h * y / 100;
        const resultado = resultados.get(id);
        const lado = x < 50 ? -1 : 1;
        const borda = lado < 0 ? 0 : w;
        const cotovelo = a + lado * w * (0.05 + (i % 3) * 0.02);
        const desvio = ((i % 3) - 1) * 19;
        const cor = tema.getPropertyValue(resultado ? ESTADOS[resultado.status].token : "--acento").trim();
        ctx.strokeStyle = cor;
        ctx.lineWidth = 1;
        ctx.globalAlpha = resultado ? 0.37 : 0.14;
        ctx.beginPath();
        ctx.moveTo(centroX, centroY);
        ctx.lineTo(a, b);
        ctx.stroke();
        ctx.globalAlpha = resultado ? 0.16 : 0.07;
        ctx.beginPath();
        ctx.moveTo(a, b);
        ctx.lineTo(cotovelo, b);
        ctx.lineTo(cotovelo + lado * Math.abs(desvio), b + desvio);
        ctx.lineTo(borda, b + desvio);
        ctx.stroke();
        ctx.fillStyle = cor;
        ctx.fillRect(cotovelo - 2, b - 2, 4, 4);
      });
      for (let i = 0; i < 2; i++) {
        ctx.globalAlpha = 0.07;
        ctx.strokeStyle = tema.getPropertyValue("--acento").trim();
        ctx.beginPath();
        ctx.moveTo(0, h * (0.20 + i * 0.16));
        ctx.bezierCurveTo(w * 0.45, h * (1.08 - i * 0.23), w * 0.54, h * (-0.20 + i * 0.26), w, h * (0.75 - i * 0.12));
        ctx.stroke();
      }
    };
    const obs = new ResizeObserver(desenhar);
    obs.observe(canvas);
    desenhar();
    return () => obs.disconnect();
  }, [resultados, acento]);
  return <canvas className="checkup-circuitos" ref={ref} aria-hidden="true" />;
}

function Feixe({ modulo }: { modulo: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const { width, height } = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.scale(dpr, dpr);
    const origemX = width * 0.5;
    const origemY = height * 0.49;
    const [x, y] = POSICOES[modulo];
    const dx = width * x / 100 - origemX;
    const dy = height * y / 100 - origemY;
    const acento = getComputedStyle(canvas).getPropertyValue("--acento").trim() || "#9fdcff";
    const inicio = performance.now();
    let pedido = 0;

    const desenhar = (agora: number) => {
      const tempo = Math.min(1, Math.max(0, (agora - inicio) / FEIXE_MS));
      const ponta = 0.5 - 0.5 * Math.cos(tempo * Math.PI);
      const cauda = Math.max(0, ponta - 0.44);
      const x1 = origemX + dx * cauda;
      const y1 = origemY + dy * cauda;
      const x2 = origemX + dx * ponta;
      const y2 = origemY + dy * ponta;
      ctx.clearRect(0, 0, width, height);
      if (tempo >= 1) return;
      const gradiente = ctx.createLinearGradient(x1, y1, x2, y2);
      gradiente.addColorStop(0, "transparent");
      gradiente.addColorStop(0.8, acento);
      gradiente.addColorStop(1, "white");
      ctx.globalAlpha = Math.sin(tempo * Math.PI) ** 0.6;
      ctx.lineWidth = 1.6;
      ctx.strokeStyle = gradiente;
      ctx.shadowColor = acento;
      ctx.shadowBlur = 11;
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
      pedido = requestAnimationFrame(desenhar);
    };
    pedido = requestAnimationFrame(desenhar);
    return () => cancelAnimationFrame(pedido);
  }, [modulo]);
  return <canvas className="checkup-circuitos checkup-feixe" ref={ref} aria-hidden="true" />;
}

function Orbe({ ativo }: { ativo: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const nucleo = useRef<Nucleo | null>(null);
  useEffect(() => {
    if (!canvas.current || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    try {
      nucleo.current = criarNucleo(canvas.current, undefined, TEMA_CHECKUP);
    } catch (erro) {
      console.warn("Núcleo do check-up indisponível", erro);
    }
    return () => nucleo.current?.parar();
  }, []);
  useEffect(() => {
    nucleo.current?.definirVisual(ativo ? "pensando" : "ocioso");
  }, [ativo]);
  return (
    <div className="checkup-orbe" aria-hidden="true">
      <div className="checkup-orbitas" />
      <div className="checkup-esfera"><canvas ref={canvas} /></div>
    </div>
  );
}

function Marcador({ status }: { status?: Status }) {
  return (
    <span className={`checkup-marcador ${status || "pendente"}`} aria-hidden="true">
      {status && <Icone nome={ESTADOS[status].icone} tam="p" />}
    </span>
  );
}

function usarJanela() {
  const [rodada, setRodada] = useState<Rodada | null>(null);
  const [telaCheia, setTelaCheia] = useState(false);
  useEffect(() => ouvir((m) => {
    if (m.tipo === "checkup_estado") setRodada(m.dados as Rodada);
    if (m.tipo === "janela") setTelaCheia(Boolean(m.tela_cheia));
  }), []);
  return { rodada, telaCheia };
}

function usarApresentacao(rodada: Rodada) {
  const [progresso, atualizar] = useState({ exibidos: 0, varrendo: -1 });
  const abertura = useRef(0);
  const quantidade = rodada.itens.length;
  useEffect(() => { abertura.current = performance.now(); }, []);
  useEffect(() => {
    if (rodada.executando || rodada.apresentado) return;
    const reduzir = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let exibidos = 0;
    let timer = 0;
    const confirmar = () => enviar({ tipo: "checkup_apresentado", id: rodada.id });

    function iniciarFeixe() {
      atualizar({ exibidos, varrendo: exibidos });
      timer = window.setTimeout(revelar, FEIXE_MS);
    }

    function revelar() {
      exibidos += 1;
      atualizar({ exibidos, varrendo: -1 });
      timer = exibidos < quantidade
        ? window.setTimeout(iniciarFeixe, INTERVALO_MS)
        : window.setTimeout(confirmar, VEREDITO_MS);
    }

    if (reduzir || quantidade === 0) {
      atualizar({ exibidos: quantidade, varrendo: -1 });
      confirmar();
    } else {
      const introducao = Math.max(0, ABERTURA_MS - (performance.now() - abertura.current));
      timer = window.setTimeout(iniciarFeixe, introducao);
    }
    return () => window.clearTimeout(timer);
  }, [rodada.id, rodada.executando, rodada.apresentado, quantidade]);
  return rodada.apresentado ? { exibidos: quantidade, varrendo: -1 } : progresso;
}

function Cena({ rodada }: { rodada: Rodada }) {
  const { exibidos, varrendo } = usarApresentacao(rodada);
  const [selecionado, setSelecionado] = useState<string | null>(null);
  const total = rodada.modulos.length;
  const emLeitura = rodada.itens[varrendo]?.id;
  const nomeDaLeitura = rodada.itens[varrendo < 0 ? exibidos - 1 : varrendo]?.nome;
  const resultados = useMemo(() => new Map(rodada.itens.slice(0, exibidos).map((item) => [item.id, item])), [rodada.itens, exibidos]);
  const ativo = rodada.executando || resultados.size < total;
  const aprovados = [...resultados.values()].filter((m) => m.status === "ok").length;
  const detalhes = selecionado && resultados.get(selecionado);
  const nomeSelecionado = rodada.modulos.find((m) => m.id === selecionado)?.nome;
  const resumo = ativo ? "Verificação em curso" : aprovados === total ? "Sistema sem alertas" : "Verificação concluída";
  const hora = new Date(rodada.iniciado).toLocaleTimeString("pt-BR");
  const alternar = (id: string) => setSelecionado((atual) => atual === id ? null : id);
  return (
    <div className="checkup-conteudo" data-executando={ativo} data-apresentado={Boolean(rodada.apresentado)}>
      <aside className="checkup-lista" aria-label="Verificações">
        <div className="checkup-secao"><h2 className="v-eyebrow">Verificações</h2><span className="v-mono v-legenda">{resultados.size} / {total}</span></div>
        <ol>
          {rodada.modulos.map((m) => {
            const status = resultados.get(m.id)?.status;
            return (
              <li key={m.id} data-varrendo={emLeitura === m.id}>
                <Botao variante="fantasma" tam="p" aria-pressed={selecionado === m.id} onClick={() => alternar(m.id)}>
                  <Marcador status={status} />
                  <span>{m.nome}</span>
                  <small key={status || "pendente"} className={`v-mono ${status || ""}`}>{status ? ESTADOS[status].rotulo : "Pendente"}</small>
                </Botao>
              </li>
            );
          })}
        </ol>
      </aside>

      <div className="checkup-mapa" role="group" aria-label="Mapa dos módulos">
        <Circuitos resultados={resultados} acento={rodada.identidade?.acento} />
        {emLeitura && <Feixe key={emLeitura} modulo={emLeitura} />}
        <Orbe ativo={ativo} />
        {rodada.modulos.map((m, i) => {
          const [x, y] = POSICOES[m.id];
          const status = resultados.get(m.id)?.status;
          return (
            <button key={m.id} type="button" className={`checkup-no ${status || "pendente"}`}
              data-lado={x < 50 ? "esq" : "dir"} data-varrendo={emLeitura === m.id} aria-pressed={selecionado === m.id}
              style={{ "--x": `${x}%`, "--y": `${y}%`, "--entrada": `${920 + i * 78}ms` } as CSSProperties}
              onClick={() => alternar(m.id)}>
              <span className="checkup-no-ponto" aria-hidden="true" />
              <span>{m.nome}</span>
            </button>
          );
        })}
        <div className="checkup-progresso">
          <div role="progressbar" aria-label="Progresso da verificação" aria-valuemax={total} aria-valuenow={resultados.size}>
            <Medidor pct={100 * resultados.size / total} />
          </div>
          <span className="v-legenda v-mono">
            {ativo ? (nomeDaLeitura || "Analisando módulos") : `Verificado às ${hora}`}
          </span>
        </div>
      </div>

      <aside className="checkup-lateral">
        <Vidro className="checkup-resumo v-widget" aria-live="polite" aria-atomic="true">
          <Pilula tom={ativo ? "falando" : aprovados === total ? "ok" : "alerta"} vivo={ativo}>
            Diagnóstico local
          </Pilula>
          <div key={ativo ? "andamento" : "resultado"} className="checkup-veredito">
            {!ativo && <Icone nome={aprovados === total ? "check" : "alerta"} className={aprovados === total ? "ok" : "atencao"} />}
            <h2 className="v-titulo">{resumo}</h2>
            {!ativo && <p className="v-legenda">{aprovados} de {total} módulos sem alertas</p>}
          </div>
        </Vidro>
        <Vidro className="checkup-detalhe v-widget" role="region" aria-label="Detalhe do módulo">
          {nomeSelecionado ? (
            <>
              <h3>{nomeSelecionado}</h3>
              <p className="v-legenda">{detalhes ? detalhes.detalhe : "Aguardando verificação"}</p>
            </>
          ) : (
            <p className="v-legenda">Selecione um módulo para ver a leitura.</p>
          )}
        </Vidro>
        <Botao tam="p" icone="atualizar" disabled={ativo} onClick={() => enviar({ tipo: "checkup_repetir" })}>
          Verificar de novo
        </Botao>
      </aside>
    </div>
  );
}

function App() {
  const { rodada, telaCheia } = usarJanela();
  const identidade = rodada?.identidade;
  const acento = identidade?.acento;
  useLayoutEffect(() => {
    const raiz = document.documentElement.style;
    if (acento) raiz.setProperty("--acento", acento);
    else raiz.removeProperty("--acento");
  }, [acento]);
  useEffect(() => {
    const tecla = (evento: KeyboardEvent) => {
      if (evento.key === "Escape" || evento.key === "F11") {
        evento.preventDefault();
        if (evento.repeat) return;
        janela(evento.key === "F11" || telaCheia ? "tela_cheia" : "fechar");
      }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [telaCheia]);
  useEffect(() => enviar({ tipo: "pronto" }), []);
  return (
    <main className="checkup" data-tela-cheia={telaCheia}>
      <div className="ambiente" aria-hidden="true" />
      <header className="topo checkup-topo" onMouseDown={alcaArraste}>
        <div className="marca">
          <span className="marca-simbolo"><Icone nome="nucleo" /></span>
          <span className="marca-nome">{identidade?.nome || "Jarvis"}</span>
          {identidade?.versao && <span className="marca-sub">LKM2 · {identidade.versao}</span>}
        </div>
        <h1 className="v-titulo">Check-up do sistema</h1>
        <div className="janela-ctl">
          <button type="button" aria-label="Minimizar" onClick={() => janela("minimizar")}><Icone nome="minimizar" /></button>
          <button type="button" aria-label={telaCheia ? "Sair da tela cheia" : "Tela cheia"} title="Alternar tela cheia (F11)" onClick={() => janela("tela_cheia")}><Icone nome={telaCheia ? "restaurar" : "tela-cheia"} /></button>
          <button className="fechar" type="button" aria-label="Fechar" title="Fechar (Esc)" onClick={() => janela("fechar")}><Icone nome="fechar" /></button>
        </div>
      </header>
      {rodada ? <Cena key={rodada.id} rodada={rodada} /> : <p role="status" className="checkup-carregando">Iniciando diagnóstico…</p>}
    </main>
  );
}

conectar().then(() => createRoot(document.getElementById("raiz")!).render(<App />));
