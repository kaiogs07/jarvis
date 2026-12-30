// Primitivos do Vidro orbital para React. São finos de propósito: o visual mora em base.css,
// e as mesmas classes servem ao HTML puro (painel 8765 e acesso remoto).

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ComponentPropsWithRef,
  type CSSProperties,
  type HTMLAttributes,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from "react";
import { ICONES } from "./icones";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export function Icone({ nome, tam, className, style }: { nome: string; tam?: "p" | "g"; className?: string; style?: CSSProperties }) {
  return (
    <svg
      className={cx("v-icone", tam, className)}
      style={style}
      viewBox="0 0 24 24"
      aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: ICONES[nome] ?? ICONES.info }}
    />
  );
}

type Nivel = 1 | 2 | 3 | "denso";
export function Vidro({ nivel = 1, className, ...resto }: HTMLAttributes<HTMLDivElement> & { nivel?: Nivel }) {
  const classe = nivel === 1 ? "v-vidro" : nivel === "denso" ? "v-vidro-denso" : `v-vidro-${nivel}`;
  return <div className={cx(classe, className)} {...resto} />;
}

type Variante = "primario" | "fantasma" | "perigo" | "secundario";
export function Botao({
  variante,
  tam,
  redondo,
  icone,
  ativo,
  className,
  children,
  ...resto
}: ComponentPropsWithRef<"button"> & { variante?: Variante; tam?: "p" | "g"; redondo?: boolean; icone?: string; ativo?: boolean }) {
  return (
    <button
      type="button"
      className={cx("v-botao", variante !== "secundario" && variante, tam, redondo && "redondo", ativo && "ativo", className)}
      {...resto}
    >
      {icone && <Icone nome={icone} tam={tam === "p" ? "p" : undefined} />}
      {children}
    </button>
  );
}

export function Eyebrow({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cx("v-eyebrow", className)}>{children}</span>;
}

export function Pilula({ tom, vivo, children, className }: { tom?: "ok" | "alerta" | "erro" | "acento" | "falando"; vivo?: boolean; children: ReactNode; className?: string }) {
  return (
    <span className={cx("v-pilula", className)}>
      <i className={cx("v-ponto", tom && `v-tom-${tom}`, vivo && "vivo")} />
      {children}
    </span>
  );
}

export function Alternador({ ligado, aoMudar, rotulo, desativado }: { ligado: boolean; aoMudar: (v: boolean) => void; rotulo?: string; desativado?: boolean }) {
  return (
    <input
      type="checkbox"
      role="switch"
      aria-label={rotulo}
      className="v-alternador"
      checked={ligado}
      disabled={desativado}
      onChange={(e) => aoMudar(e.target.checked)}
    />
  );
}

export function Segmentado<T extends string>({ itens, valor, aoMudar }: { itens: { valor: T; rotulo: string }[]; valor: T; aoMudar: (v: T) => void }) {
  return (
    <div className="v-segmentado" role="radiogroup">
      {itens.map((i) => (
        <button key={i.valor} type="button" className={cx(i.valor === valor && "ativo")} aria-pressed={i.valor === valor} onClick={() => aoMudar(i.valor)}>
          {i.rotulo}
        </button>
      ))}
    </div>
  );
}

export function Grupo({ titulo, children }: { titulo?: ReactNode; children: ReactNode }) {
  return (
    <section>
      {titulo && <div className="v-grupo-titulo">{titulo}</div>}
      <div className="v-grupo">{children}</div>
    </section>
  );
}

export function Linha({ rotulo, detalhe, children, pilha }: { rotulo: ReactNode; detalhe?: ReactNode; children?: ReactNode; pilha?: boolean }) {
  return (
    <div className={cx("v-linha", pilha && "pilha")}>
      <div className="v-linha-rotulo">
        {rotulo}
        {detalhe && <small>{detalhe}</small>}
      </div>
      {children && <div className="v-linha-controle">{children}</div>}
    </div>
  );
}

export function Anel({ pct, texto, cor, tam = 64 }: { pct: number; texto?: ReactNode; cor?: string; tam?: number }) {
  const p = Math.max(0, Math.min(100, pct || 0));
  return (
    <div className="v-anel" style={{ "--p": p, "--tam": `${tam}px`, ...(cor ? { "--cor": cor } : {}) } as CSSProperties}>
      <strong>{texto ?? `${Math.round(p)}%`}</strong>
    </div>
  );
}

export function Medidor({ pct, cor }: { pct: number; cor?: string }) {
  const p = Math.max(0, Math.min(100, pct || 0));
  return (
    <div className="v-medidor" style={{ "--p": p, ...(cor ? { "--cor": cor } : {}) } as CSSProperties}>
      <i />
    </div>
  );
}

/** Clique no véu, em volta da janela. O segundo clique de um duplo não conta: o primeiro acabou de abrir a janela. */
export const cliqueFora = (e: ReactMouseEvent) => e.target === e.currentTarget && e.detail < 2;

/** Esc chama `fazer`, sempre a versão mais nova dela. Quem usa costuma criar a função de novo a cada letra digitada:
 *  se o efeito dependesse dela, a janela refaria a abertura e devolveria o foco ao primeiro campo. */
function useEsc(fazer: () => void) {
  const atual = useRef(fazer);
  useEffect(() => {
    atual.current = fazer;
  });
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      e.preventDefault();
      atual.current();
    };
    window.addEventListener("keydown", tecla, true);
    return () => window.removeEventListener("keydown", tecla, true);
  }, []);
}

/** Folha (sheet): Esc fecha, clique no véu fecha; ao abrir, o foco vai para o primeiro campo. */
export function Folha({
  titulo,
  icone,
  aoFechar,
  larga,
  pe,
  children,
  className,
}: {
  titulo: ReactNode;
  icone?: string;
  aoFechar: () => void;
  larga?: boolean;
  pe?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEsc(aoFechar);
  useEffect(() => {
    ref.current?.querySelector<HTMLElement>("input,textarea,select,button.primario")?.focus({ preventScroll: true });
  }, []);
  return (
    <div className="v-veu" onMouseDown={(e) => cliqueFora(e) && aoFechar()}>
      <div ref={ref} className={cx("v-folha", larga && "larga", className)} role="dialog" aria-modal="true">
        <div className="v-folha-cab">
          {icone && <Icone nome={icone} tam="g" style={{ color: "var(--acento)" }} />}
          <h2>{titulo}</h2>
          <Botao variante="fantasma" redondo tam="p" icone="fechar" aria-label="Fechar" onClick={aoFechar} />
        </div>
        <div className="v-folha-corpo v-rolagem">{children}</div>
        {pe && <div className="v-folha-pe">{pe}</div>}
      </div>
    </div>
  );
}

/** Alerta no estilo do macOS. O foco começa em Cancelar: Enter sem ler dá a resposta segura. Esc cancela. */
export function Alerta({
  titulo,
  texto,
  confirmar = "Confirmar",
  cancelar = "Cancelar",
  perigo,
  icone = "alerta",
  aoResponder,
}: {
  titulo: ReactNode;
  texto?: ReactNode;
  confirmar?: string;
  cancelar?: string;
  perigo?: boolean;
  icone?: string;
  aoResponder: (sim: boolean) => void;
}) {
  const cancelarRef = useRef<HTMLButtonElement>(null);
  useEsc(() => aoResponder(false));
  useEffect(() => {
    cancelarRef.current?.focus({ preventScroll: true });
  }, []);
  return (
    <div className="v-veu">
      <div className="v-folha v-alerta" role="alertdialog" aria-modal="true">
        <Icone nome={icone} tam="g" style={{ width: 34, height: 34, color: perigo ? "var(--desligado)" : "var(--acento)" }} />
        <h2>{titulo}</h2>
        {texto && <p>{texto}</p>}
        <div className="v-botoes">
          <Botao ref={cancelarRef} onClick={() => aoResponder(false)}>
            {cancelar}
          </Botao>
          <Botao variante={perigo ? "perigo" : "primario"} onClick={() => aoResponder(true)}>
            {confirmar}
          </Botao>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ avisos (toasts)
type Aviso = { id: number; texto: ReactNode; tom?: "ok" | "erro" | "info"; icone?: string; acao?: { rotulo: string; fazer: () => void } };
const AvisosCtx = createContext<(a: Omit<Aviso, "id"> & { duracao?: number }) => void>(() => {});

export function useAvisos() {
  return useContext(AvisosCtx);
}

export function ProvedorAvisos({ children }: { children: ReactNode }) {
  const [avisos, setAvisos] = useState<Aviso[]>([]);
  const seq = useRef(0);
  const avisar = useCallback((a: Omit<Aviso, "id"> & { duracao?: number }) => {
    const id = ++seq.current;
    setAvisos((v) => [...v.slice(-3), { ...a, id }]);
    window.setTimeout(() => setAvisos((v) => v.filter((x) => x.id !== id)), a.duracao ?? 6000);
  }, []);
  return (
    <AvisosCtx.Provider value={avisar}>
      {children}
      <div className="v-toasts" aria-live="polite">
        {avisos.map((a) => (
          <div key={a.id} className={cx("v-toast", a.tom)}>
            <Icone nome={a.icone ?? (a.tom === "erro" ? "alerta" : a.tom === "ok" ? "check" : "info")} />
            <span style={{ flex: 1 }}>{a.texto}</span>
            {a.acao && (
              <Botao tam="p" onClick={a.acao.fazer}>
                {a.acao.rotulo}
              </Botao>
            )}
          </div>
        ))}
      </div>
    </AvisosCtx.Provider>
  );
}
