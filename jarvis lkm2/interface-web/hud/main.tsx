import { createRoot } from "react-dom/client";
import "../design/fontes.css";
import "../design/tokens.css";
import "../design/base.css";
import "./hud.css";
import { conectar, enviar } from "../src/ponte";
import { App } from "./App";
import { ligarLoja } from "./loja";

document.body.classList.add("v-corpo");
ligarLoja();
window.addEventListener("error", (e) => console.error("[hud]", e.message));

conectar().then(() => {
  createRoot(document.getElementById("raiz")!).render(<App />);
  // Depois do primeiro quadro: o Python responde com config, estado, histórico e widgets.
  requestAnimationFrame(() => enviar({ tipo: "pronto" }));
});
