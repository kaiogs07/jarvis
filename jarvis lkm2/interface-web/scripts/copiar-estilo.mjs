// Distribui o design system para quem não passa pelo Vite:
//   jarvis/painel/estilo/        (painel de ajustes, 127.0.0.1:8765)
//   jarvis/interface/tema.py     (cores para o lado Qt: fundo inicial, ícone, paleta)
// Roda no fim de `npm run build`. Node 24 entende o .ts dos ícones sem compilar.
import { copyFileSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const aqui = path.dirname(fileURLToPath(import.meta.url));
const raiz = path.resolve(aqui, "..");
const design = path.join(raiz, "design");
const jarvis = path.resolve(raiz, "../jarvis");

const { ICONES } = await import(pathToFileURL(path.join(design, "icones.ts")).href);

const sprite =
  '<svg xmlns="http://www.w3.org/2000/svg">\n' +
  Object.entries(ICONES)
    .map(([nome, corpo]) => `<symbol id="i-${nome}" viewBox="0 0 24 24">${corpo}</symbol>`)
    .join("\n") +
  "\n</svg>\n";

{
  const destino = path.join(jarvis, "painel/estilo");
  mkdirSync(path.join(destino, "fontes"), { recursive: true });
  for (const arquivo of ["tokens.css", "base.css", "fontes.css"]) copyFileSync(path.join(design, arquivo), path.join(destino, arquivo));
  for (const arquivo of readdirSync(path.join(design, "fontes"))) copyFileSync(path.join(design, "fontes", arquivo), path.join(destino, "fontes", arquivo));
  writeFileSync(path.join(destino, "icones.svg"), sprite);
}

// tema.py: só as variáveis com cor literal (hex ou rgba), em MAIÚSCULAS.
const css = readFileSync(path.join(design, "tokens.css"), "utf8");
const cores = [...css.matchAll(/--([a-z0-9-]+):\s*(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\))\s*;/g)].map(([, nome, valor]) => [
  nome.replace(/-/g, "_").toUpperCase(),
  valor,
]);
const py =
  '"""Cores do Vidro orbital para o lado Qt. GERADO por interface-web/scripts/copiar-estilo.mjs a partir de\ndesign/tokens.css — não edite à mão."""\n\n' +
  cores.map(([n, v]) => `${n} = ${JSON.stringify(v)}`).join("\n") +
  "\n\n" +
  "# Cor de cada estado do motor (mesma convenção do HUD: ciano escuta, âmbar fala/pensa, vermelho desliga).\n" +
  "ESTADOS = {\n" +
  '    "desligado": DESLIGADO,\n    "escutando": ESCUTANDO,\n    "falando": FALANDO,\n    "pensando": PENSANDO,\n    "ocioso": ESCUTANDO,\n}\n';
mkdirSync(path.join(jarvis, "interface"), { recursive: true });
writeFileSync(path.join(jarvis, "interface/tema.py"), py);
console.log(`estilo: ${Object.keys(ICONES).length} ícones, ${cores.length} cores → painel e tema.py`);
