// Compila as telas. Cada versão tem as suas:
//   grátis    só esta pasta                                               → jarvis/paineis/web
//   completa  esta pasta, com pago/ e laboratorio/interface-web por cima  → pago/jarvis/paineis/web
// O que vem de lá entra no lugar do arquivo de mesmo nome daqui, e só os encaixes têm o mesmo nome (completa.* e
// laboratorio.*, ver hud/encaixes.ts e holograma/encaixes.ts). Sem a pasta pago/, só existe a grátis.
//
// Uso: node scripts/construir.mjs [gratis|completa] [--testes]     (sem dizer qual, faz as que existirem)
import { execSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readdirSync, rmSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const app = path.resolve(raiz, "..");
const montagem = path.join(raiz, ".montagem"); // aqui dentro para achar o node_modules desta pasta
const pago = path.join(app, "pago");
const pedido = process.argv.slice(2).filter((a) => !a.startsWith("--"));
const testes = process.argv.includes("--testes");
const versoes = pedido.length ? pedido : existsSync(pago) ? ["gratis", "completa"] : ["gratis"];

const rodar = (comando, onde) =>
  execSync(comando, {
    cwd: onde,
    stdio: "inherit",
    env: { ...process.env, PATH: path.join(raiz, "node_modules/.bin") + path.delimiter + process.env.PATH },
  });

const arquivos = (pasta) =>
  readdirSync(pasta, { recursive: true, withFileTypes: true })
    .filter((f) => f.isFile())
    .map((f) => path.relative(pasta, path.join(f.parentPath, f.name)));

/** Junta as partes numa pasta só, com a mesma forma do projeto, e devolve o caminho dela. */
function montar() {
  rmSync(montagem, { recursive: true, force: true });
  const telas = path.join(montagem, "interface-web");
  for (const nome of readdirSync(raiz)) {
    if (![".montagem", "node_modules"].includes(nome)) cpSync(path.join(raiz, nome), path.join(telas, nome), { recursive: true });
  }
  for (const parte of ["pago", "laboratorio"].map((p) => path.join(app, p, "interface-web")).filter(existsSync)) {
    const repetidos = arquivos(parte).filter((f) => existsSync(path.join(raiz, f)) && !/^(completa|laboratorio)\./.test(path.basename(f)));
    if (repetidos.length) throw new Error(`${parte} repete arquivos da versão grátis: ${repetidos.join(", ")}`);
    cpSync(parte, telas, { recursive: true });
  }
  mkdirSync(path.join(montagem, "jarvis/paineis"), { recursive: true });
  for (const dado of ["construcao_catalogo.json", "paineis/ferramentas.json"]) cpSync(path.join(pago, "jarvis", dado), path.join(montagem, "jarvis", dado));
  return telas;
}

function gratis() {
  if (testes) return rodar("vitest run", raiz);
  rodar("tsc --noEmit", raiz);
  rodar("vite build", raiz);
  rodar("node scripts/copiar-estilo.mjs", raiz);
  rodar("node scripts/copiar-holograma.mjs", raiz);
}

function completa() {
  const telas = montar();
  try {
    if (testes) return rodar("vitest run", telas);
    rodar("tsc --noEmit", telas);
    rodar("vite build", telas);
    rodar("node scripts/gerar-catalogo.mjs", telas);
    const destino = path.join(pago, "jarvis/paineis");
    rmSync(path.join(destino, "web"), { recursive: true, force: true });
    for (const feito of ["web", "catalogo.json"]) cpSync(path.join(montagem, "jarvis/paineis", feito), path.join(destino, feito), { recursive: true });
    // A página do celular usa o mesmo estilo dos Ajustes.
    cpSync(path.join(app, "jarvis/painel/estilo"), path.join(pago, "jarvis/remoto/static/estilo"), { recursive: true });
  } finally {
    rmSync(montagem, { recursive: true, force: true });
  }
}

for (const versao of versoes) {
  console.log(`\n== ${versao}`);
  ({ gratis, completa })[versao]();
}
