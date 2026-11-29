import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

const buildSha = process.env.VITE_BUILD_SHA ?? "local";

// Publica /versao.json com o mesmo SHA embutido no bundle: a esteira confere a
// identidade do build do front antes das asserções.
function versaoDoBuild(): Plugin {
  return {
    name: "versao-do-build",
    generateBundle() {
      this.emitFile({
        type: "asset",
        fileName: "versao.json",
        source: JSON.stringify({ sha: buildSha }),
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), versaoDoBuild()],
  server: {
    proxy: { "/api": "http://127.0.0.1:41000" },
  },
  test: {
    reporters: ["default", "./vitest-resultado.ts"],
  },
});
