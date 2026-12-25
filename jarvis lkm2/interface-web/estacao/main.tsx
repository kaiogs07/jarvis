// Estação lateral: uma coluna de widgets para um segundo monitor, na mesma linguagem do HUD.
import { createRoot } from "react-dom/client";
import "../design/fontes.css";
import "../design/tokens.css";
import "../design/base.css";
import "../hud/hud.css";
import "./estacao.css";
import { Icone, ProvedorAvisos } from "../design/primitivos";
import { conectar, enviar } from "../src/ponte";
import { alcaArraste, janela } from "../hud/acoes";
import { ligarLoja, useLoja } from "../hud/loja";
import { Widget } from "../hud/Widgets";

function Estacao() {
  const telas = useLoja((e) => e.telas);
  const nome = useLoja((e) => e.config.nome);
  return (
    <ProvedorAvisos>
      <div className="ambiente" />
      <div className="estacao">
        <header className="topo" onMouseDown={alcaArraste}>
          <div className="marca">
            <span className="marca-simbolo">
              <Icone nome="estacoes" />
            </span>
            <div className="marca-nome" style={{ letterSpacing: "0.16em" }}>
              {nome} · Estação
            </div>
          </div>
          <div style={{ flex: 1 }} />
          <div className="janela-ctl">
            <button type="button" title="Minimizar" onClick={() => janela("minimizar")}>
              <Icone nome="minimizar" />
            </button>
            <button type="button" className="fechar" title="Fechar · Esc" onClick={() => janela("fechar")}>
              <Icone nome="fechar" />
            </button>
          </div>
        </header>
        <main className="estacao-grade">
          {telas.extra.map((w, i) => (
            <Widget key={w.id} id={w.id} atraso={i * 70} />
          ))}
        </main>
      </div>
    </ProvedorAvisos>
  );
}

document.body.classList.add("v-corpo");
document.documentElement.dataset.visual = "ocioso";
ligarLoja();
window.addEventListener("keydown", (e) => e.key === "Escape" && janela("fechar"));
conectar().then(() => {
  createRoot(document.getElementById("raiz")!).render(<Estacao />);
  requestAnimationFrame(() => enviar({ tipo: "pronto" }));
});
