import { useEffect, useState } from "react";
import { Icone, Pilula } from "../design/primitivos";
import { acao, alcaArraste, janela } from "./acoes";
import { completa } from "./completa";
import { mudar, useLoja, type Visual } from "./loja";
import { rotuloEstado } from "./pecas";

const TOM: Record<Visual, "ok" | "falando" | "erro" | "acento"> = {
  escutando: "acento",
  falando: "falando",
  pensando: "falando",
  desligado: "erro",
  ocioso: "acento",
};

function Relogio() {
  const [agora, setAgora] = useState(() => new Date());
  useEffect(() => {
    const t = window.setInterval(() => setAgora(new Date()), 1000);
    return () => window.clearInterval(t);
  }, []);
  const data = agora.toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "short" }).replace(/\./g, "");
  return (
    <div className="relogio">
      <strong>{agora.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}</strong>
      <small>{data}</small>
    </div>
  );
}

const { Antes, Depois } = completa.topo;

export function BarraTopo() {
  const config = useLoja((e) => e.config);
  const motor = useLoja((e) => e.motor);
  const janelaEstado = useLoja((e) => e.janela);
  const centro = useLoja((e) => e.centro);
  return (
    <header className="topo" onMouseDown={alcaArraste}>
      <div className="marca">
        <span className="marca-simbolo">
          <Icone nome="nucleo" />
        </span>
        <div>
          <div className="marca-nome">{config.nome}</div>
        </div>
        <span className="marca-sub">{config.versao ? `LKM2 · ${config.versao}` : "LKM2"}</span>
      </div>
      <div className="topo-meio">
        <button type="button" className="busca-gatilho" onClick={() => mudar({ spotlight: true, centro: false })}>
          <Icone nome="busca" tam="p" />
          <span>Pergunte ou procure um comando</span>
          <kbd className="v-tecla">Ctrl</kbd>
          <kbd className="v-tecla">K</kbd>
        </button>
      </div>
      <div className="topo-dir">
        <Pilula tom={TOM[motor.visual]} vivo={motor.visual !== "desligado"}>
          {rotuloEstado(motor.visual, motor.estado)}
        </Pilula>
        {Antes && <Antes />}
        <button
          type="button"
          className="v-botao fantasma redondo"
          title="Check-up do sistema"
          aria-label="Check-up do sistema"
          onClick={() => acao("checkup_sistema")}
        >
          <Icone nome="nucleo" />
        </button>
        {Depois && <Depois />}
        <button
          type="button"
          className={`v-botao fantasma redondo ${centro ? "ativo" : ""}`}
          title="Central de controles"
          onClick={() => mudar({ centro: !centro, spotlight: false })}
        >
          <Icone nome="controles" />
        </button>
        <button
          type="button"
          className="v-botao fantasma redondo encerrar"
          title="Encerrar o Jarvis"
          aria-label="Encerrar o Jarvis"
          onClick={() => acao("encerrar")}
        >
          <Icone nome="energia" />
        </button>
        <Relogio />
        <div className="janela-ctl">
          <button type="button" title="Minimizar" onClick={() => janela("minimizar")}>
            <Icone nome="minimizar" />
          </button>
          <button type="button" title={janelaEstado.maximizada ? "Restaurar" : "Maximizar"} onClick={() => janela("maximizar")}>
            <Icone nome={janelaEstado.maximizada ? "restaurar" : "maximizar"} />
          </button>
          <button type="button" className="fechar" title="Fechar (continua na bandeja)" onClick={() => janela("fechar")}>
            <Icone nome="fechar" />
          </button>
        </div>
      </div>
    </header>
  );
}
