// Catálogo vivo do Vidro orbital: todos os primitivos numa página, para revisão visual.
import { useState } from "react";
import { createRoot } from "react-dom/client";
import "./fontes.css";
import "./tokens.css";
import "./base.css";
import { ICONES } from "./icones";
import { Alerta, Alternador, Anel, Botao, Eyebrow, Folha, Grupo, Icone, Linha, Medidor, Pilula, ProvedorAvisos, Segmentado, useAvisos } from "./primitivos";

const CORES = ["fundo-0", "fundo-1", "fundo-2", "fundo-3", "texto", "texto-2", "texto-3", "acento", "escutando", "falando", "pensando", "desligado", "ok", "alerta"];

function Secao({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <section style={{ marginBottom: 40 }}>
      <Eyebrow>{titulo}</Eyebrow>
      <div style={{ marginTop: 14 }}>{children}</div>
    </section>
  );
}

function Pagina() {
  const [lig, setLig] = useState(true);
  const [seg, setSeg] = useState("dia");
  const [folha, setFolha] = useState(false);
  const [alerta, setAlerta] = useState(false);
  const avisar = useAvisos();
  return (
    <div style={{ maxWidth: 1080, margin: "0 auto", padding: "48px 32px 120px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 48 }}>
        <Icone nome="nucleo" tam="g" style={{ width: 40, height: 40, color: "var(--acento)" }} />
        <div>
          <div className="v-display">Vidro orbital</div>
          <div className="v-fraco">Design system do Jarvis — tokens, tipografia, ícones e primitivos</div>
        </div>
      </div>

      <Secao titulo="Cores">
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(130px, 1fr))", gap: 12 }}>
          {CORES.map((c) => (
            <div key={c} className="v-vidro" style={{ padding: 10, borderRadius: 14 }}>
              <div style={{ height: 44, borderRadius: 9, background: `var(--${c})`, boxShadow: "inset 0 0 0 1px rgba(255,255,255,.08)" }} />
              <div className="v-mono" style={{ fontSize: 11, marginTop: 8, color: "var(--texto-2)" }}>
                --{c}
              </div>
            </div>
          ))}
        </div>
      </Secao>

      <Secao titulo="Tipografia">
        <div className="v-hero">26°</div>
        <div className="v-display">Bom dia, o dia está livre.</div>
        <div className="v-grande">Painel de controle</div>
        <div className="v-titulo">Identidade e aparência</div>
        <p>Corpo de texto em Inter com eixo óptico — legível em 14 px, elegante em 56 px.</p>
        <div className="v-legenda">Legenda · informação secundária</div>
        <div className="v-mono">14:53:02 · US$ 0,1510 · 138.800 tokens</div>
      </Secao>

      <Secao titulo="Vidro">
        <div style={{ position: "relative", display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 14, padding: 24, borderRadius: 24, background: "radial-gradient(60% 80% at 30% 40%, rgba(127,214,255,.35), transparent), radial-gradient(50% 70% at 80% 60%, rgba(255,179,92,.3), transparent), var(--fundo-2)" }}>
          {(["v-vidro", "v-vidro-2", "v-vidro-3", "v-vidro-denso"] as const).map((c) => (
            <div key={c} className={`${c} v-widget`} style={{ minHeight: 120 }}>
              <div className="v-widget-cab">
                <Icone nome="clima" tam="p" />
                <span className="v-eyebrow">{c}</span>
              </div>
              <span className="v-legenda">Desfoque real sobre o fundo</span>
            </div>
          ))}
        </div>
      </Secao>

      <Secao titulo="Controles">
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
          <Botao variante="primario" icone="enviar">
            Primário
          </Botao>
          <Botao icone="ajustes">Secundário</Botao>
          <Botao variante="fantasma">Fantasma</Botao>
          <Botao variante="perigo" icone="lixeira">
            Perigo
          </Botao>
          <Botao ativo icone="gostei">
            Ativo
          </Botao>
          <Botao tam="p">Pequeno</Botao>
          <Botao tam="g" variante="primario">
            Grande
          </Botao>
          <Botao redondo icone="mic" />
          <Botao redondo variante="primario" icone="enviar" />
          <Alternador ligado={lig} aoMudar={setLig} rotulo="exemplo" />
          <Segmentado
            valor={seg}
            aoMudar={setSeg}
            itens={[
              { valor: "dia", rotulo: "Dia" },
              { valor: "semana", rotulo: "Semana" },
              { valor: "mes", rotulo: "Mês" },
            ]}
          />
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginTop: 16 }}>
          <input className="v-campo" placeholder="Campo de texto" />
          <select className="v-campo">
            <option>Seleção</option>
          </select>
          <textarea className="v-campo" rows={3} placeholder="Área de texto" />
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <Pilula tom="acento" vivo>
              Ouvindo
            </Pilula>
            <Pilula tom="falando">Respondendo</Pilula>
            <Pilula tom="erro">Silenciado</Pilula>
            <Pilula tom="ok">Conectado</Pilula>
            <kbd className="v-tecla">Ctrl</kbd>
            <kbd className="v-tecla">K</kbd>
          </div>
        </div>
      </Secao>

      <Secao titulo="Medidores">
        <div style={{ display: "flex", gap: 24, alignItems: "center" }}>
          <Anel pct={32} />
          <Anel pct={68} cor="var(--alerta)" />
          <Anel pct={94} cor="var(--desligado)" texto="94%" />
          <div style={{ flex: 1, display: "grid", gap: 10 }}>
            <Medidor pct={24} />
            <Medidor pct={62} cor="var(--ok)" />
            <Medidor pct={88} cor="var(--falando)" />
          </div>
        </div>
      </Secao>

      <Secao titulo="Lista agrupada">
        <Grupo titulo="Como ele pensa e fala">
          <Linha rotulo="Palavra de ativação" detalhe="Diga “Jarvis” para acordar">
            <Alternador ligado={lig} aoMudar={setLig} />
          </Linha>
          <Linha rotulo="Voz da conversa">
            <select className="v-campo" style={{ width: 200 }}>
              <option>Charon</option>
            </select>
          </Linha>
          <Linha rotulo="Chave do Gemini" detalhe="Salva neste computador" pilha>
            <input className="v-campo" type="password" defaultValue="AIza…" />
          </Linha>
        </Grupo>
      </Secao>

      <Secao titulo="Folha, alerta e aviso">
        <div style={{ display: "flex", gap: 10 }}>
          <Botao onClick={() => setFolha(true)}>Abrir folha</Botao>
          <Botao variante="perigo" onClick={() => setAlerta(true)}>
            Abrir alerta
          </Botao>
          <Botao onClick={() => avisar({ texto: "Preferência salva.", tom: "ok" })}>Aviso</Botao>
        </div>
      </Secao>

      <Secao titulo={`Ícones (${Object.keys(ICONES).length})`}>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(96px, 1fr))", gap: 8 }}>
          {Object.keys(ICONES).map((n) => (
            <div key={n} className="v-vidro" style={{ display: "grid", justifyItems: "center", gap: 8, padding: "14px 6px", borderRadius: 12 }}>
              <Icone nome={n} tam="g" />
              <span className="v-mono" style={{ fontSize: 10, color: "var(--texto-3)" }}>
                {n}
              </span>
            </div>
          ))}
        </div>
      </Secao>

      {folha && (
        <Folha titulo="Dispositivos de áudio" icone="som" aoFechar={() => setFolha(false)} pe={<Botao variante="primario" onClick={() => setFolha(false)}>Aplicar</Botao>}>
          <Grupo>
            <Linha rotulo="Microfone" pilha>
              <select className="v-campo">
                <option>Padrão do sistema</option>
              </select>
            </Linha>
          </Grupo>
        </Folha>
      )}
      {alerta && <Alerta titulo="Desligar o computador?" texto="O Jarvis pediu para desligar agora." perigo confirmar="Desligar" aoResponder={() => setAlerta(false)} />}
    </div>
  );
}

document.body.classList.add("v-corpo");
document.body.style.overflow = "auto";
createRoot(document.getElementById("raiz")!).render(
  <ProvedorAvisos>
    <Pagina />
  </ProvedorAvisos>,
);
