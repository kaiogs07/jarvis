// Folhas (sheets) de vidro: cada sobreposição do HUD antigo virou uma folha aqui.
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Alerta, Alternador, Botao, Folha, Grupo, Icone, Linha, Segmentado, useAvisos } from "../design/primitivos";
import { acao, fecharFolha } from "./acoes";
import { completa } from "./completa";
import { ler, mudar, useLoja } from "./loja";
import { Carregando, useDados } from "./pecas";

// ------------------------------------------------------------------ configuração inicial
function Setup({ so }: { so: string }) {
  const [chave, setChave] = useState("");
  const [sistema, setSistema] = useState(so || "windows");
  const [erro, setErro] = useState("");
  const salvar = async () => {
    try {
      await acao("setup_salvar", { chave, so: sistema });
      fecharFolha();
    } catch (e) {
      setErro(String((e as Error).message));
    }
  };
  return (
    <Folha
      titulo="Bem-vindo ao Jarvis"
      icone="nucleo"
      aoFechar={() => {}}
      pe={
        <Botao variante="primario" icone="avancar" onClick={salvar} disabled={!chave.trim()}>
          Iniciar sistemas
        </Botao>
      }
    >
      <p className="v-fraco" style={{ marginTop: 0 }}>
        Antes do primeiro uso, cole a chave do Gemini. Ela fica só neste computador.
      </p>
      <Grupo titulo="Chave do Gemini">
        <Linha rotulo="Chave da API" pilha>
          <input className="v-campo" type="password" placeholder="AIza…" value={chave} onChange={(e) => setChave(e.target.value)} onKeyDown={(e) => e.key === "Enter" && salvar()} />
        </Linha>
        <Linha rotulo="Ainda não tem uma chave?" detalhe="Entre com a sua conta Google, crie a chave e cole aqui.">
          <Botao tam="p" icone="externo" onClick={() => acao("abrir_url", { url: "https://aistudio.google.com/apikey" })}>
            Criar chave
          </Botao>
        </Linha>
      </Grupo>
      <Grupo titulo="Sistema operacional">
        <Linha rotulo="Detectado automaticamente" detalhe="Mude só se estiver errado.">
          <Segmentado
            valor={sistema}
            aoMudar={setSistema}
            itens={[
              { valor: "windows", rotulo: "Windows" },
              { valor: "mac", rotulo: "macOS" },
              { valor: "linux", rotulo: "Linux" },
            ]}
          />
        </Linha>
      </Grupo>
      {erro && <p style={{ color: "var(--desligado)" }}>{erro}</p>}
    </Folha>
  );
}

// ------------------------------------------------------------------ identidade e aparência
const PRESETS = ["#9fdcff", "#7ff0d0", "#b9a6ff", "#ffb35c", "#ff8fb1", "#e9eef5", "#8fb8ff", "#c6f27a"];

/** Mesmo critério do Python (hud.normalizar_acento): a cor dá o matiz; saturação e brilho são do tema. */
export function normalizarAcento(hex: string): string {
  if (!/^#[0-9a-f]{6}$/i.test(hex)) return hex;
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const d = max - min;
  let h = 0;
  if (d) h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h = (h * 60 + 360) % 360;
  const s0 = max ? d / max : 0;
  const s = s0 < 0.08 ? s0 * 0.3 : Math.min(0.55, Math.max(0.22, s0));
  return hsvParaHex(h, s, 1);
}

function hsvParaHex(h: number, s: number, v: number) {
  const f = (n: number) => {
    const k = (n + h / 60) % 6;
    return v - v * s * Math.max(0, Math.min(k, 4 - k, 1));
  };
  return "#" + [f(5), f(3), f(1)].map((x) => Math.round(x * 255).toString(16).padStart(2, "0")).join("");
}

function RodaCor({ valor, aoMudar }: { valor: string; aoMudar: (hex: string) => void }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    const tam = 168 * dpr;
    c.width = c.height = tam;
    const ctx = c.getContext("2d")!;
    const img = ctx.createImageData(tam, tam);
    const r = tam / 2;
    for (let y = 0; y < tam; y++)
      for (let x = 0; x < tam; x++) {
        const dx = x - r;
        const dy = y - r;
        const d = Math.sqrt(dx * dx + dy * dy) / r;
        const i = (y * tam + x) * 4;
        if (d > 1) continue;
        const h = ((Math.atan2(dy, dx) * 180) / Math.PI + 360) % 360;
        const hex = hsvParaHex(h, Math.min(1, d) * 0.75, 1);
        img.data[i] = parseInt(hex.slice(1, 3), 16);
        img.data[i + 1] = parseInt(hex.slice(3, 5), 16);
        img.data[i + 2] = parseInt(hex.slice(5, 7), 16);
        img.data[i + 3] = d > 0.985 ? Math.round((1 - d) / 0.015 * 255) : 255;
      }
    ctx.putImageData(img, 0, 0);
  }, []);
  const escolher = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (e.buttons !== 1 && e.type !== "pointerdown") return;
    const box = e.currentTarget.getBoundingClientRect();
    const dx = e.clientX - box.left - box.width / 2;
    const dy = e.clientY - box.top - box.height / 2;
    const d = Math.min(1, Math.sqrt(dx * dx + dy * dy) / (box.width / 2));
    const h = ((Math.atan2(dy, dx) * 180) / Math.PI + 360) % 360;
    aoMudar(hsvParaHex(h, d * 0.75, 1));
  };
  return (
    <div style={{ position: "relative", width: 168, height: 168, flex: "none" }}>
      <canvas ref={ref} className="roda" style={{ width: 168, height: 168 }} onPointerDown={escolher} onPointerMove={escolher} />
      <span
        style={{
          position: "absolute",
          inset: 64,
          borderRadius: "50%",
          background: valor,
          border: "3px solid #fff",
          boxShadow: `0 0 24px ${valor}`,
          pointerEvents: "none",
        }}
      />
    </div>
  );
}

function Identidade() {
  const config = useLoja((e) => e.config);
  const [nome, setNome] = useState(config.nome);
  const [usuario, setUsuario] = useState(config.usuario);
  const [voz, setVoz] = useState(config.voz);
  const [cor, setCor] = useState(config.acento);
  const inicial = useRef(config.acento);
  const avisar = useAvisos();
  const previa = (hex: string) => {
    setCor(hex);
    if (/^#[0-9a-f]{6}$/i.test(hex)) document.documentElement.style.setProperty("--acento", normalizarAcento(hex));
  };
  const cancelar = () => {
    document.documentElement.style.setProperty("--acento", inicial.current);
    fecharFolha();
  };
  const salvar = async () => {
    try {
      await acao("identidade_salvar", { nome, usuario, voz, acento: cor });
      avisar({ texto: "Identidade atualizada.", tom: "ok" });
      fecharFolha();
    } catch (e) {
      avisar({ texto: String((e as Error).message), tom: "erro" });
    }
  };
  return (
    <Folha
      titulo="Identidade e aparência"
      icone="usuario"
      aoFechar={cancelar}
      pe={
        <>
          <Botao onClick={cancelar}>Cancelar</Botao>
          <Botao variante="primario" onClick={salvar}>
            Aplicar
          </Botao>
        </>
      }
    >
      <Grupo titulo="Nomes">
        <Linha rotulo="Nome do assistente">
          <input className="v-campo" style={{ width: 220 }} value={nome} onChange={(e) => setNome(e.target.value)} />
        </Linha>
        <Linha rotulo="Como ele te chama" detalhe="Em branco: tratamento padrão.">
          <input className="v-campo" style={{ width: 220 }} placeholder="Ex.: Ana" value={usuario} onChange={(e) => setUsuario(e.target.value)} />
        </Linha>
      </Grupo>
      <Grupo titulo="Voz">
        <Linha rotulo="Voz da conversa" detalhe="Trocar reconecta a sessão; a conversa continua." pilha>
          <div className="vozes">
            {config.vozes.map((v) => (
              <Botao key={v} tam="p" ativo={v === voz} onClick={() => setVoz(v)}>
                {v}
              </Botao>
            ))}
          </div>
        </Linha>
      </Grupo>
      <Grupo titulo="Cor de destaque">
        <div className="v-linha" style={{ alignItems: "flex-start", gap: 20 }}>
          <RodaCor valor={cor} aoMudar={previa} />
          <div style={{ display: "grid", gap: 14, flex: 1 }}>
            <div className="cores">
              {PRESETS.map((p) => (
                <button key={p} type="button" className={`cor ${p === cor ? "sel" : ""}`} style={{ "--c": p } as React.CSSProperties} aria-label={p} onClick={() => previa(p)} />
              ))}
            </div>
            <input className="v-campo v-mono" style={{ width: 140 }} value={cor} onChange={(e) => previa(e.target.value.trim().toLowerCase())} />
            <div>
              <Botao tam="p" onClick={() => previa(config.acento_padrao)}>
                Padrão (gelo)
              </Botao>
            </div>
            <span className="v-legenda">A cor muda o destaque de toda a interface. Os estados (ouvindo, falando, desligado) mantêm as cores próprias.</span>
          </div>
        </div>
      </Grupo>
    </Folha>
  );
}

// ------------------------------------------------------------------ plugins
type Plugin = { nome: string; valido: boolean; ligado: boolean; descricao: string; arquivo: string; erro: string };
function Plugins() {
  const { dados, setDados, erro } = useDados<Plugin[]>("plugins");
  return (
    <Folha titulo="Plugins" icone="plugins" aoFechar={fecharFolha} pe={completa.contas && <Botao onClick={completa.contas.acao.fazer} icone="externo">{completa.contas.botao}</Botao>}>
      {!dados ? (
        <Carregando erro={erro} />
      ) : dados.length === 0 ? (
        <p className="v-fraco">Nenhum plugin encontrado na pasta de plugins.</p>
      ) : (
        <Grupo titulo={`${dados.filter((p) => p.ligado).length} de ${dados.length} ligados`}>
          {dados.map((p) => (
            <Linha key={p.nome} rotulo={p.nome} detalhe={p.valido ? p.descricao : `Com erro: ${p.erro || p.arquivo}`}>
              {p.valido ? (
                <Alternador
                  rotulo={p.nome}
                  ligado={p.ligado}
                  aoMudar={async () => {
                    const r = await acao<{ ligado: boolean }>("plugin_alternar", { nome: p.nome });
                    setDados((lista) => (lista || []).map((x) => (x.nome === p.nome ? { ...x, ligado: r.ligado } : x)));
                  }}
                />
              ) : (
                <span className="v-pilula">
                  <i className="v-ponto v-tom-erro" /> Quebrado
                </span>
              )}
            </Linha>
          ))}
        </Grupo>
      )}
    </Folha>
  );
}

type Secao = { ns: string; titulo: string; campos: { chave: string; tipo: string; rotulo: string; opcoes: string[]; dica: string }[]; valores: Record<string, any>; acao: string };
function AjustesPlugins() {
  const { dados, setDados, erro } = useDados<Secao[]>("ajustes_plugins");
  const [status, setStatus] = useState<Record<string, { ok: boolean; texto: string }>>({});
  const avisar = useAvisos();
  const mudarValor = (ns: string, chave: string, valor: unknown) =>
    setDados((l) => (l || []).map((s) => (s.ns === ns ? { ...s, valores: { ...s.valores, [chave]: valor } } : s)));
  const salvarTudo = async () => {
    for (const s of dados || []) await acao("ajustes_plugins_salvar", { ns: s.ns, valores: s.valores });
    avisar({ texto: "Ajustes dos plugins salvos.", tom: "ok" });
  };
  return (
    <Folha
      titulo="Ajustes dos plugins"
      icone="ajustes"
      aoFechar={fecharFolha}
      pe={
        dados && dados.length > 0 ? (
          <Botao variante="primario" onClick={salvarTudo}>
            Salvar
          </Botao>
        ) : undefined
      }
    >
      {!dados ? (
        <Carregando erro={erro} />
      ) : dados.length === 0 ? (
        <p className="v-fraco">Nenhum plugin instalado tem ajustes. Um plugin que precise de configuração aparece aqui sozinho.</p>
      ) : (
        dados.map((s) => (
          <Grupo key={s.ns} titulo={s.titulo}>
            {s.campos.map((f) => (
              <Linha key={f.chave} rotulo={f.rotulo}>
                {f.tipo === "toggle" ? (
                  <Alternador ligado={!!s.valores[f.chave]} aoMudar={(v) => mudarValor(s.ns, f.chave, v)} rotulo={f.rotulo} />
                ) : f.tipo === "choice" ? (
                  <select className="v-campo" style={{ width: 200 }} value={String(s.valores[f.chave] ?? "")} onChange={(e) => mudarValor(s.ns, f.chave, e.target.value)}>
                    {f.opcoes.map((o) => (
                      <option key={o}>{o}</option>
                    ))}
                  </select>
                ) : (
                  <input
                    className="v-campo"
                    style={{ width: 220 }}
                    type={f.tipo === "password" ? "password" : "text"}
                    placeholder={f.dica}
                    value={String(s.valores[f.chave] ?? "")}
                    onChange={(e) => mudarValor(s.ns, f.chave, e.target.value)}
                  />
                )}
              </Linha>
            ))}
            {s.acao && (
              <Linha rotulo={status[s.ns]?.texto || "Teste a conexão com os valores acima."}>
                <Botao
                  tam="p"
                  onClick={async () => {
                    setStatus((x) => ({ ...x, [s.ns]: { ok: true, texto: "Testando…" } }));
                    const r = await acao<{ ok: boolean; mensagem: string }>("ajustes_plugins_testar", { ns: s.ns, valores: s.valores });
                    setStatus((x) => ({ ...x, [s.ns]: { ok: r.ok, texto: r.mensagem } }));
                  }}
                >
                  {s.acao}
                </Botao>
              </Linha>
            )}
          </Grupo>
        ))
      )}
    </Folha>
  );
}

// ------------------------------------------------------------------ áudio
function Audio() {
  const { dados, erro } = useDados<{ padrao: string; entradas: string[]; saidas: string[]; entrada: string; saida: string }>("audio");
  const [entrada, setEntrada] = useState("");
  const [saida, setSaida] = useState("");
  const avisar = useAvisos();
  useEffect(() => {
    if (dados) {
      setEntrada(dados.entrada);
      setSaida(dados.saida);
    }
  }, [dados]);
  const opcoes = (lista: string[], atual: string) => {
    const todas = atual && !lista.includes(atual) ? [...lista, atual] : lista;
    return (
      <>
        <option value="">{dados?.padrao || "Padrão do sistema"}</option>
        {todas.map((n) => (
          <option key={n} value={n}>
            {n}
            {!lista.includes(n) ? " (desconectado)" : ""}
          </option>
        ))}
      </>
    );
  };
  return (
    <Folha
      titulo="Dispositivos de áudio"
      icone="som"
      aoFechar={fecharFolha}
      pe={
        <>
          <Botao onClick={fecharFolha}>Fechar</Botao>
          <Botao
            variante="primario"
            disabled={!dados}
            onClick={async () => {
              const r = await acao<{ mudou: boolean }>("audio_aplicar", { entrada, saida });
              avisar({ texto: r.mudou ? "Áudio atualizado. A sessão foi reconectada." : "Nada mudou.", tom: "ok" });
              fecharFolha();
            }}
          >
            Aplicar
          </Botao>
        </>
      }
    >
      {!dados ? (
        <Carregando erro={erro} />
      ) : (
        <>
          <Grupo titulo="Entrada e saída">
            <Linha rotulo="Microfone" detalhe="O que o Jarvis ouve" pilha>
              <select className="v-campo" value={entrada} onChange={(e) => setEntrada(e.target.value)}>
                {opcoes(dados.entradas, dados.entrada)}
              </select>
            </Linha>
            <Linha rotulo="Alto-falante" detalhe="Por onde o Jarvis fala" pilha>
              <select className="v-campo" value={saida} onChange={(e) => setSaida(e.target.value)}>
                {opcoes(dados.saidas, dados.saida)}
              </select>
            </Linha>
          </Grupo>
          <p className="v-legenda">Aplicar reconecta a sessão. A conversa é mantida.</p>
        </>
      )}
    </Folha>
  );
}

// ------------------------------------------------------------------ memória
type Mem = { contexto: number; curto: number; longo: number; registros: { chave: string; valor: string; categoria: string; quando: string }[] };
function Memoria() {
  const { dados, setDados, erro } = useDados<Mem>("memoria");
  const [busca, setBusca] = useState("");
  const lista = useMemo(
    () => (dados?.registros || []).filter((r) => !busca || `${r.chave} ${r.valor}`.toLowerCase().includes(busca.toLowerCase())),
    [dados, busca],
  );
  return (
    <Folha titulo="O que o Jarvis lembra" icone="memoria" larga aoFechar={fecharFolha} pe={<Botao icone="externo" onClick={() => acao("abrir_ajustes", { pagina: "memoria" })}>Corrigir no painel</Botao>}>
      {!dados ? (
        <Carregando erro={erro} />
      ) : (
        <>
          <div className="stat-duplo" style={{ gridTemplateColumns: "repeat(3,1fr)" }}>
            <div className="stat">
              <strong>{dados.contexto}</strong>
              <span>turnos no contexto</span>
            </div>
            <div className="stat">
              <strong>{dados.curto}%</strong>
              <span>curto prazo ocupado</span>
            </div>
            <div className="stat">
              <strong>{dados.longo}</strong>
              <span>lembranças no longo prazo</span>
            </div>
          </div>
          <div style={{ margin: "16px 0 8px" }}>
            <input className="v-campo" placeholder="Filtrar lembranças" value={busca} onChange={(e) => setBusca(e.target.value)} />
          </div>
          {lista.length === 0 ? (
            <p className="v-fraco">Nada guardado{busca ? " com esse termo" : " ainda"}.</p>
          ) : (
            <div className="v-grupo">
              {lista.map((r) => (
                <Linha key={`${r.categoria}-${r.chave}`} rotulo={r.chave.replace(/_/g, " ")} detalhe={`${r.valor}  ·  ${r.categoria} · ${r.quando || "—"}`}>
                  <Botao
                    variante="fantasma"
                    redondo
                    tam="p"
                    icone="lixeira"
                    title="Esquecer"
                    onClick={async () => setDados(await acao<Mem>("memoria_esquecer", { chave: r.chave, categoria: r.categoria }))}
                  />
                </Linha>
              ))}
            </div>
          )}
          <p className="v-legenda" style={{ marginTop: 12 }}>
            SQLite local, FTS5 e EmbeddingGemma 2. Nada sai deste computador.
          </p>
        </>
      )}
    </Folha>
  );
}

// ------------------------------------------------------------------ perfil de notícias
function Perfil() {
  const { dados, erro } = useDados<{ perguntas: Record<string, string>; respostas: Record<string, string> }>("perfil");
  const [valores, setValores] = useState<Record<string, string>>({});
  const [aviso, setAviso] = useState("Suas respostas e o feedback das matérias ajustam o radar ao longo do uso.");
  useEffect(() => {
    if (dados) setValores({ ...dados.respostas });
  }, [dados]);
  return (
    <Folha
      titulo="Seu perfil"
      icone="usuario"
      aoFechar={fecharFolha}
      pe={
        <Botao
          variante="primario"
          onClick={async () => {
            try {
              const r = await acao<{ aviso: string }>("perfil_salvar", { valores });
              setAviso(r.aviso);
            } catch {
              setAviso("Não foi possível salvar. Tente novamente.");
            }
          }}
        >
          Salvar perfil
        </Botao>
      }
    >
      {!dados ? (
        <Carregando erro={erro} />
      ) : (
        <>
          <Grupo>
            {Object.entries(dados.perguntas).map(([chave, pergunta]) => (
              <Linha key={chave} rotulo={pergunta} pilha>
                {chave === "apresentacao" ? (
                  <select className="v-campo" value={valores[chave] === "cartao" ? "cartao" : "abrir"} onChange={(e) => setValores((v) => ({ ...v, [chave]: e.target.value }))}>
                    <option value="abrir">Abrir a matéria quando eu pedir notícias</option>
                    <option value="cartao">Mostrar só o cartão</option>
                  </select>
                ) : (
                  <input className="v-campo" maxLength={300} placeholder="Responda quando quiser" value={valores[chave] || ""} onChange={(e) => setValores((v) => ({ ...v, [chave]: e.target.value }))} />
                )}
              </Linha>
            ))}
          </Grupo>
          <p className="v-legenda">{aviso}</p>
        </>
      )}
    </Folha>
  );
}

// ------------------------------------------------------------------ organizar widgets
type Colunas = Record<"esquerda" | "direita" | "extra", { id: string }[]>;
function Layout() {
  const titulos = useLoja((e) => e.titulos);
  const ids = useLoja((e) => e.ids);
  const atuais = useLoja((e) => e.telas);
  const [telas, setTelas] = useState<Colunas>(() => ({
    esquerda: [...atuais.esquerda],
    direita: [...atuais.direita],
    extra: [...atuais.extra],
  }));
  const [sobre, setSobre] = useState("");
  const arrastado = useRef<{ de: keyof Colunas; id: string } | null>(null);
  const avisar = useAvisos();
  const nomes: Record<keyof Colunas, string> = { esquerda: "Coluna esquerda", direita: "Coluna direita", extra: "Estação lateral" };
  const soltar = (para: keyof Colunas, antesDe?: string) => {
    const a = arrastado.current;
    setSobre("");
    if (!a) return;
    setTelas((t) => {
      const novo = { ...t, [a.de]: t[a.de].filter((i) => i.id !== a.id) } as Colunas;
      const lista = novo[para].filter((i) => i.id !== a.id);
      const pos = antesDe ? lista.findIndex((i) => i.id === antesDe) : -1;
      lista.splice(pos < 0 ? lista.length : pos, 0, { id: a.id });
      novo[para] = lista;
      return novo;
    });
    arrastado.current = null;
  };
  return (
    <Folha
      titulo="Organizar widgets"
      icone="layout"
      larga
      aoFechar={fecharFolha}
      pe={
        <>
          <Botao
            onClick={async () => {
              const r = await acao<{ telas: Colunas }>("layout_padrao");
              setTelas(r.telas);
              avisar({ texto: "Disposição padrão restaurada.", tom: "ok" });
            }}
          >
            Restaurar padrão
          </Botao>
          <Botao
            variante="primario"
            onClick={async () => {
              await acao("layout_salvar", { telas });
              avisar({ texto: "Widgets organizados.", tom: "ok" });
              fecharFolha();
            }}
          >
            Salvar
          </Botao>
        </>
      }
    >
      <p className="v-fraco" style={{ marginTop: 0 }}>
        Arraste para mudar a ordem ou trocar de coluna. Clique em + para adicionar.
      </p>
      <div className="colunas-layout">
        {(Object.keys(nomes) as (keyof Colunas)[]).map((col) => {
          const faltam = ids.filter((id) => !telas[col].some((i) => i.id === id));
          return (
            <div key={col}>
              <div className="v-grupo-titulo" style={{ marginTop: 0 }}>
                {nomes[col]}
              </div>
              <div
                className={`lista-layout ${sobre === col ? "sobre" : ""}`}
                onDragOver={(e) => {
                  e.preventDefault();
                  setSobre(col);
                }}
                onDragLeave={() => setSobre("")}
                onDrop={() => soltar(col)}
              >
                {telas[col].map((i) => (
                  <div
                    key={i.id}
                    className="item-layout"
                    draggable
                    onDragStart={() => (arrastado.current = { de: col, id: i.id })}
                    onDrop={(e) => {
                      e.stopPropagation();
                      soltar(col, i.id);
                    }}
                  >
                    <Icone nome="menos" tam="p" style={{ color: "var(--texto-3)" }} />
                    <span>{titulos[i.id] || i.id}</span>
                    <button
                      type="button"
                      className="widget-recolher"
                      style={{ opacity: 1 }}
                      title="Remover"
                      onClick={() => setTelas((t) => ({ ...t, [col]: t[col].filter((x) => x.id !== i.id) }))}
                    >
                      <Icone nome="fechar" tam="p" />
                    </button>
                  </div>
                ))}
                {faltam.length > 0 && (
                  <select
                    className="v-campo"
                    style={{ marginTop: "auto" }}
                    value=""
                    onChange={(e) => e.target.value && setTelas((t) => ({ ...t, [col]: [...t[col], { id: e.target.value }] }))}
                  >
                    <option value="">+ Adicionar widget</option>
                    {faltam.map((id) => (
                      <option key={id} value={id}>
                        {titulos[id] || id}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </Folha>
  );
}

// ------------------------------------------------------------------ conversa e atalhos
function Conversa() {
  const log = useLoja((e) => e.log);
  const nome = useLoja((e) => e.config.nome);
  const fim = useRef<HTMLDivElement>(null);
  useEffect(() => fim.current?.scrollIntoView({ block: "end" }), [log.length]);
  return (
    <Folha titulo="Conversa" icone="conversa" larga aoFechar={fecharFolha}>
      {log.length === 0 ? (
        <p className="v-fraco">Nada nesta sessão ainda.</p>
      ) : (
        <div className="conversa">
          {log.map((l, i) => (
            <div key={i} className={`msg ${l.tag}`}>
              {l.texto}
              {(l.tag === "voce" || l.tag === "jarvis") && (
                <small>
                  {l.tag === "voce" ? "Você" : nome} · {l.hora}
                </small>
              )}
            </div>
          ))}
          <div ref={fim} />
        </div>
      )}
    </Folha>
  );
}

function Atalhos() {
  const linhas: [string, ReactNode][] = [
    ["Abrir a busca", <><kbd className="v-tecla">Ctrl</kbd> <kbd className="v-tecla">K</kbd></>],
    ["Escrever um comando", <kbd className="v-tecla">/</kbd>],
    ["Silenciar ou abrir o microfone", <kbd className="v-tecla">F4</kbd>],
    ["Interromper a resposta", <kbd className="v-tecla">Esc</kbd>],
    ["Tela cheia", <kbd className="v-tecla">F11</kbd>],
    ["Ajustes", <><kbd className="v-tecla">Ctrl</kbd> <kbd className="v-tecla">,</kbd></>],
    ["Comando anterior (no campo)", <kbd className="v-tecla">↑</kbd>],
  ];
  return (
    <Folha titulo="Atalhos de teclado" icone="teclado" aoFechar={fecharFolha}>
      <Grupo>
        {linhas.map(([r, k]) => (
          <Linha key={r} rotulo={r}>
            {k}
          </Linha>
        ))}
      </Grupo>
    </Folha>
  );
}

// ------------------------------------------------------------------ notícias (leitura)
export function LeituraNoticias() {
  const n = useLoja((e) => e.noticias);
  const [voto, setVoto] = useState(0);
  const [aviso, setAviso] = useState("");
  useEffect(() => {
    setVoto(n?.voto || 0);
    setAviso("");
  }, [n?.indice, n?.voto]);
  if (!n) return null;
  const fechar = () => {
    acao("noticias_fechar");
    mudar({ noticias: null });
  };
  const votar = async (v: number) => {
    try {
      const r = await acao<{ voto: number; aviso: string }>("noticia_voto", { voto: v });
      setVoto(r.voto);
      setAviso(r.aviso);
    } catch {
      setAviso("Não foi possível salvar o feedback. Tente novamente.");
    }
  };
  return (
    <Folha
      titulo={
        <span style={{ display: "flex", alignItems: "center", gap: 10 }}>
          Radar
          <span className="v-mono v-legenda">
            {String(n.indice + 1).padStart(2, "0")} / {String(n.total).padStart(2, "0")}
          </span>
        </span>
      }
      icone="noticias"
      larga
      aoFechar={fechar}
      pe={
        <>
          <Botao icone="voltar" disabled={n.indice <= 0} onClick={() => acao("noticias_navegar", { passo: -1 })}>
            Anterior
          </Botao>
          <Botao disabled={n.indice >= n.total - 1} onClick={() => acao("noticias_navegar", { passo: 1 })}>
            Próxima <Icone nome="avancar" tam="p" />
          </Botao>
          <span style={{ flex: 1 }} />
          <Botao icone="gostei" ativo={voto === 1} onClick={() => votar(1)}>
            Gostei
          </Botao>
          <Botao icone="menos-disso" ativo={voto === -1} onClick={() => votar(-1)}>
            Menos disso
          </Botao>
          <Botao variante="primario" icone="externo" disabled={!n.item.url} onClick={() => acao("noticia_fonte")}>
            Ler na fonte
          </Botao>
        </>
      }
    >
      <article className="leitura-noticia">
        <div className="foto">
          {n.imagem ? <img src={n.imagem} alt="" /> : n.carregando ? <div className="v-esqueleto" style={{ width: "100%", height: "100%" }} /> : "Imagem indisponível nesta leitura"}
        </div>
        <span className="fonte-n">{n.item.fonte}</span>
        <h1>{n.item.titulo}</h1>
        <p>{n.item.resumo || "Resumo não disponível. Abra a matéria na fonte para ler."}</p>
        <span className="v-legenda">
          {aviso ||
            (n.imagem
              ? "Imagem publicada pela fonte da matéria. Leia o texto completo no site original."
              : "Título e link reais. Leia a matéria completa no site original.")}{" "}
          ·{" "}
          <a href="#" style={{ color: "var(--acento)" }} onClick={(e) => (e.preventDefault(), mudar({ folha: { nome: "perfil", dados: {} } }))}>
            Seu perfil
          </a>
        </span>
      </article>
    </Folha>
  );
}

// ------------------------------------------------------------------ confirmação
export function Confirmacao() {
  const a = useLoja((e) => e.alerta);
  const responder = useCallback((sim: boolean) => {
    mudar({ alerta: null });
    acao("confirmar", { sim });
  }, []);
  if (!a) return null;
  return <Alerta titulo={a.titulo} texto={a.detalhe} perigo confirmar="Confirmar" cancelar="Cancelar" aoResponder={responder} />;
}

// ------------------------------------------------------------------ roteador
export function Folhas() {
  const folha = useLoja((e) => e.folha);
  if (!folha) return null;
  switch (folha.nome) {
    case "setup":
      return <Setup so={String(folha.dados.so || "windows")} />;
    case "identidade":
      return <Identidade />;
    case "plugins":
      return <Plugins />;
    case "ajustes_plugins":
      return <AjustesPlugins />;
    case "audio":
      return <Audio />;
    case "memoria":
      return <Memoria />;
    case "perfil":
      return <Perfil />;
    case "layout":
      return <Layout />;
    case "conversa":
      return <Conversa />;
    case "atalhos":
      return <Atalhos />;
    default: {
      const Outra = completa.folhas[folha.nome];
      return Outra ? <Outra /> : null;
    }
  }
}

/** Para o Esc saber se há algo aberto antes de interromper o Jarvis. */
export function algoAberto(): boolean {
  const e = ler();
  return Boolean(e.folha || e.alerta || e.spotlight || e.centro || e.noticias);
}
