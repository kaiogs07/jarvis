import react from "@vitejs/plugin-react";
import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "vite";

// Os arquivos saem para dentro do pacote Python e são servidos pelo esquema jarvis://,
// então os caminhos precisam ser relativos e não pode haver nada remoto.
// Entradas: cada .html desta pasta. hud (janela principal), checkup, estacao, holograma, ilha (Jarvis recolhido no
// topo) e design (catálogo vivo); a completa tem também index (painéis OpenUI), sexta e scanner.
export default defineConfig({
  base: "./",
  plugins: [react()],
  define: {
    "process.env.NODE_ENV": JSON.stringify("production"),
    "process.env.OPENUI_RUNTIME_TELEMETRY_ENABLED": JSON.stringify(""),
    "process.env.OPENUI_TELEMETRY_DISABLED": JSON.stringify("1"),
  },
  build: {
    outDir: "../jarvis/paineis/web",
    emptyOutDir: true,
    target: "chrome120",
    sourcemap: false,
    chunkSizeWarningLimit: 1500,
    assetsInlineLimit: 0,
    rollupOptions: {
      input: Object.fromEntries(readdirSync(import.meta.dirname).filter((f) => f.endsWith(".html")).map((f) => [f.slice(0, -5), resolve(import.meta.dirname, f)])),
    },
  },
  test: { environment: "node", exclude: ["**/node_modules/**", ".montagem/**"] },
});
