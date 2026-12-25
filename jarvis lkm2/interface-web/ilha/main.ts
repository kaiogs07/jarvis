// A ilha: o Jarvis recolhido no topo da tela enquanto espera a palavra "Jarvis".
// O Python decide a forma e o tamanho (jarvis/ilha.py) e redimensiona a janela;
// esta página só desenha a pílula do tamanho que recebe e anima entre as formas.
import "../design/fontes.css";
import "../design/tokens.css";
import "./ilha.css";
import { conectar, enviar, ouvir, type Mensagem } from "../src/ponte";

type Forma = "compacta" | "aberta" | "ouvindo" | "aviso";
type Medida = { w: number; h: number };

const ESTADOS: Record<string, string> = {
  LISTENING: "ouvindo",
  THINKING: "pensando",
  PROCESSING: "pensando",
  SPEAKING: "falando",
  MUTED: "mudo",
};

const raiz = document.getElementById("raiz")!;
raiz.innerHTML = `
  <div class="ilha entrando" data-forma="compacta" data-estado="espera">
    <div class="topo">
      <div class="asa esq"><span class="orbe"></span><span class="marca"></span></div>
      <div class="vao"></div>
      <div class="asa dir">
        <span class="ouvindo-rotulo">Ouvindo</span>
        <span class="ondas"><i></i><i></i><i></i><i></i></span>
        <span class="miudo"></span>
      </div>
    </div>
    <div class="corpo resumo">
      <div class="agora"><span class="app"></span><span class="titulo"></span></div>
      <div class="chips"></div>
      <div class="rodape">
        <span class="dica"></span>
        <button type="button" class="encerrar" title="Encerrar o Jarvis">Encerrar</button>
      </div>
    </div>
    <div class="corpo aviso">
      <span class="aviso-titulo"></span>
      <span class="aviso-texto"></span>
    </div>
  </div>`;

const ilha = raiz.querySelector<HTMLDivElement>(".ilha")!;
const $ = (seletor: string) => ilha.querySelector<HTMLElement>(seletor)!;

let formas: Record<string, Medida> = { compacta: { w: 200, h: 32 } };
let forma: Forma = "compacta";

function medir() {
  const m = formas[forma] || formas.compacta;
  ilha.style.width = `${m.w}px`;
  ilha.style.height = `${m.h}px`;
}

function texto(seletor: string, valor: unknown) {
  $(seletor).textContent = valor ? String(valor) : "";
}

function chip(rotulo: string, valor: string) {
  const el = document.createElement("span");
  el.className = "chip";
  const b = document.createElement("b");
  b.textContent = rotulo;
  el.append(b, document.createTextNode(valor));
  return el;
}

function resumo(m: Mensagem) {
  texto(".marca", m.nome || "Jarvis");
  texto(".miudo", m.clima);
  if (m.acento) document.documentElement.style.setProperty("--acento", String(m.acento));
  texto(".agora .app", m.app);
  texto(".agora .titulo", m.titulo);
  $(".agora").classList.toggle("vazia", !m.app);
  const chips = $(".chips");
  chips.replaceChildren();
  if (m.clima) chips.append(chip("Clima", ` ${m.clima}${m.cidade ? ` · ${m.cidade}` : ""}`));
  if (m.proximo) chips.append(chip("Agenda", ` ${m.proximo}`));
  if (m.lembrete) chips.append(chip("Lembrete", ` ${m.lembrete}`));
  texto(".dica", m.dica);
}

ouvir((m) => {
  switch (m.tipo) {
    case "geo":
      formas = (m.formas as Record<string, Medida>) || formas;
      document.documentElement.style.setProperty("--barra", `${Number(m.barra) || 32}px`);
      document.documentElement.style.setProperty("--entalhe", `${Number(m.entalhe) || 0}px`);
      medir();
      break;
    case "forma":
      forma = (String(m.forma) as Forma) || "compacta";
      ilha.dataset.forma = forma;
      medir();
      break;
    case "estado":
      ilha.dataset.estado = ESTADOS[String(m.estado)] || "espera";
      break;
    case "resumo":
      resumo(m);
      break;
    case "aviso":
      texto(".aviso-titulo", m.titulo);
      texto(".aviso-texto", m.texto);
      break;
    case "entrar":
      ilha.classList.remove("saindo");
      ilha.classList.add("entrando");
      requestAnimationFrame(() => requestAnimationFrame(() => ilha.classList.remove("entrando")));
      break;
    case "sair":
      ilha.classList.add("saindo");
      break;
  }
});

ilha.addEventListener("click", () => enviar({ tipo: "abrir" }));
$(".encerrar").addEventListener("click", (e) => {
  e.stopPropagation();
  enviar({ tipo: "encerrar" });
});

conectar().then(() => {
  medir();
  requestAnimationFrame(() => {
    ilha.classList.remove("entrando");
    enviar({ tipo: "pronto" });
  });
});
