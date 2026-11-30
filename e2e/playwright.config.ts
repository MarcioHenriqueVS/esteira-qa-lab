import { defineConfig } from "@playwright/test";

// Sem trace, vídeo ou captura automática: podem carregar senha e token (decisão 0004).
// A evidência é a captura explícita da tela inicial e o resultado estruturado por
// critério, gravado pelo reporter-resultado em resultados/criterios.json.
// No CI só o reporter estruturado escreve no console (campos selecionados); o reporter
// "list", com diagnóstico detalhado, fica para execução local.
export default defineConfig({
  testDir: "./tests",
  outputDir: "./resultados/saida",
  retries: 0,
  reporter: process.env.CI
    ? [["./reporter-resultado.ts"]]
    : [["list"], ["./reporter-resultado.ts"]],
  use: {
    baseURL: process.env.LAB_URL ?? "http://127.0.0.1:41080",
    trace: "off",
    video: "off",
    screenshot: "off",
  },
  projects: [
    {
      name: "chromium",
      use: { browserName: "chromium", viewport: { width: 1366, height: 768 } },
    },
  ],
});
