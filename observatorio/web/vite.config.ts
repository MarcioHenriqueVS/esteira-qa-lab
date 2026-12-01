// Observatório: servidor só local (aceite O1, critério O10). Os eventos vêm de
// ../dados/eventos.json, gravado pelo coletor; o botão "Atualizar dados" roda o
// coletor por POST /acoes/coletar, sem parâmetros.
import { spawn } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

const raizRepo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

function coletor(): Plugin {
  let emExecucao = false;
  return {
    name: "observatorio-coletor",
    configureServer(server) {
      server.middlewares.use("/acoes/coletar", (req, res) => {
        res.setHeader("Content-Type", "application/json");
        if (req.method !== "POST") {
          res.statusCode = 405;
          res.end(JSON.stringify({ erro: "use POST" }));
          return;
        }
        if (emExecucao) {
          res.statusCode = 409;
          res.end(JSON.stringify({ erro: "coleta já em andamento" }));
          return;
        }
        emExecucao = true;
        const processo = spawn("python3", ["-m", "observatorio.coletor.coletar"], { cwd: raizRepo });
        let saida = "";
        processo.stdout.on("data", (parte) => (saida += parte));
        processo.stderr.on("data", (parte) => (saida += parte));
        processo.on("close", (codigo) => {
          emExecucao = false;
          res.end(JSON.stringify({ codigo, saida: saida.slice(-4000) }));
        });
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), coletor()],
  publicDir: "../dados",
  server: { host: "127.0.0.1", port: 41090, strictPort: true, fs: { allow: [".."] } },
  preview: { host: "127.0.0.1", port: 41090 },
  test: { environment: "node" },
});
