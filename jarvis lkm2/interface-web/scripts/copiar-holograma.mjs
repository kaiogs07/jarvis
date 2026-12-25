// Copia o que o rastreador de mão carrega em tempo de execução para dentro do pacote:
// o WASM do MediaPipe (só a versão SIMD, que o Chromium do Qt tem) e o modelo da mão.
// E escreve cada modelo pronto como um arquivo .js independente (holograma/prontos/<chave>.js),
// no mesmo formato dos gerados: "refinar" um pronto copia esse arquivo e o agente só acrescenta.
// Nada vem da rede quando o holograma abre.
import { copyFileSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const aqui = dirname(fileURLToPath(import.meta.url));
const destino = resolve(aqui, "../../jarvis/paineis/web/holograma");
const wasm = resolve(aqui, "../node_modules/@mediapipe/tasks-vision/wasm");
mkdirSync(destino, { recursive: true });
for (const nome of ["vision_wasm_internal.js", "vision_wasm_internal.wasm"]) {
  copyFileSync(resolve(wasm, nome), resolve(destino, nome));
}
copyFileSync(resolve(aqui, "../holograma/modelo/hand_landmarker.task"), resolve(destino, "hand_landmarker.task"));

const { PRONTOS, ajudantes } = await import(pathToFileURL(resolve(aqui, "../holograma/prontos.js")).href);
mkdirSync(resolve(destino, "prontos"), { recursive: true });
for (const [chave, criar] of Object.entries(PRONTOS)) {
  const texto = [
    `// Holograma "${chave}" (modelo pronto do Jarvis, gerado de interface-web/holograma/prontos.js).`,
    "// Módulo sem import: export default function criar(THREE) devolve { objeto, atualizar }.",
    `const ajudantes = ${ajudantes.toString()};`,
    "",
    `const modelo = ${criar.toString()};`,
    "",
    "export default function criar(THREE) {",
    "  return modelo(THREE, ajudantes(THREE));",
    "}",
    "",
  ].join("\n");
  writeFileSync(resolve(destino, "prontos", `${chave}.js`), texto, "utf8");
}
console.log(`holograma: wasm do MediaPipe, modelo da mão e ${Object.keys(PRONTOS).length} modelos prontos como arquivo`);
