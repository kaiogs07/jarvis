// Central de controles (no lugar das gavetas Sistema e Controles do HUD antigo).
import { useEffect } from "react";
import { Icone, useAvisos } from "../design/primitivos";
import { abrirFolha, acao } from "./acoes";
import { completa } from "./completa";
import { mudar, useLoja, type Controles } from "./loja";
import { Ladrilho } from "./pecas";

const MaisUm = completa.centro.Ladrilho;

export function Centro() {
  const aberto = useLoja((e) => e.centro);
  const c = useLoja((e) => e.controles);
  const mudo = useLoja((e) => e.motor.mudo);
  const avisar = useAvisos();

  useEffect(() => {
    if (aberto) acao<Controles>("controles").then((d) => mudar({ controles: d }));
  }, [aberto]);

  if (!aberto) return null;
  const fechar = () => mudar({ centro: false });
  const controle = async (nome: string) => {
    try {
      const d = await acao<Controles>("controle", { nome });
      mudar({ controles: d });
    } catch (e) {
      avisar({ texto: String((e as Error).message || e), tom: "erro" });
    }
  };
  const wake = c?.wake;
  const wakeTexto = !wake ? "…" : c?.baixando_wake ? "Baixando modelo…" : !wake.ready ? "Instalar" : wake.enabled ? "Diga “Jarvis”" : "Desligada";
  const atalhos: { icone: string; texto: string; fazer: () => void }[] = [
    ...completa.centro.atalhos,
    { icone: "som", texto: "Áudio", fazer: () => abrirFolha("audio") },
    { icone: "memoria", texto: "Memória", fazer: () => abrirFolha("memoria") },
    { icone: "usuario", texto: "Identidade", fazer: () => abrirFolha("identidade") },
    { icone: "plugins", texto: "Plugins", fazer: () => abrirFolha("plugins") },
    { icone: "ajustes", texto: "Ajustes dos plugins", fazer: () => abrirFolha("ajustes_plugins") },
    { icone: "layout", texto: "Widgets", fazer: () => abrirFolha("layout") },
    {
      icone: "atalho",
      texto: "Criar atalho",
      fazer: async () => {
        try {
          await acao("atalho_desktop");
          avisar({ texto: "Atalho criado na área de trabalho.", tom: "ok" });
        } catch (e) {
          avisar({ texto: String((e as Error).message), tom: "erro" });
        }
      },
    },
  ];

  return (
    <>
      <div className="centro-veu" onMouseDown={fechar} />
      <section className="v-vidro-denso centro" role="dialog" aria-label="Central de controles">
        <div className="v-widget-cab" style={{ padding: "2px 4px 0" }}>
          <Icone nome="controles" tam="p" />
          <span className="v-eyebrow">Controles</span>
        </div>
        <div className="centro-grade">
          <Ladrilho
            icone={mudo ? "mic-off" : "mic"}
            titulo="Microfone"
            detalhe={mudo ? "Silenciado · F4" : "Aberto · F4"}
            ligado={mudo}
            vermelho
            onClick={() => acao("mudo").then(() => controle("noop"))}
          />
          <Ladrilho icone="escuta" titulo="Palavra de ativação" detalhe={wakeTexto} ligado={!!wake?.enabled} onClick={() => controle("wake")} />
          <Ladrilho icone="toque" titulo="Segurar para falar" detalhe={c?.ptt.ligado ? c.ptt.tecla : "Desligado"} ligado={!!c?.ptt.ligado} onClick={() => controle("ptt")} />
          <Ladrilho icone="sol" titulo="Bom dia" detalhe={c?.briefing ? "Briefing matinal ligado" : "Desligado"} ligado={!!c?.briefing} onClick={() => controle("briefing")} />
          <Ladrilho icone="energia" titulo="Com o Windows" detalhe={c?.autostart ? "Inicia junto" : "Desligado"} ligado={!!c?.autostart} onClick={() => controle("autostart")} />
          <Ladrilho icone="tela-cheia" titulo="Tela cheia" detalhe="F11" ligado={!!c?.tela_cheia} onClick={() => controle("tela_cheia")} />
          {MaisUm && <MaisUm />}
          {wake?.enabled && (
            <Ladrilho icone={wake.awake ? "lua" : "sol"} titulo={wake.awake ? "Entrar em espera" : "Despertar"} detalhe={wake.awake ? "Ouvindo agora · diga “Jarvis” depois" : "Em espera"} largo onClick={() => controle("wake_manual")} />
          )}
        </div>
        <div className="v-grupo" style={{ padding: 6 }}>
          <div className="atalhos-centro">
            {atalhos.map((a) => (
              <button type="button" className="atalho-c" key={a.texto} onClick={a.fazer}>
                <Icone nome={a.icone} />
                {a.texto}
              </button>
            ))}
          </div>
        </div>
      </section>
    </>
  );
}
