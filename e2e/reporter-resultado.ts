// Reporter do Playwright que grava o resultado estruturado por critério (decisão 0004).
// Para cada teste cujo título começa com "Cn:", registra o status e as afirmações
// anexadas pelo próprio teste (só identificador, matcher e se passou — sem valores).
// Destino: resultados/criterios.json.
import { mkdirSync, writeFileSync } from "node:fs";

import type { Reporter, TestCase, TestResult } from "@playwright/test/reporter";

type Afirmacao = { id: string; ok: boolean; matcher: string | null };

const PADRAO_CRITERIO = /^(C\d+):/;

export default class ReporterResultado implements Reporter {
  private criterios: {
    criterio: string;
    titulo: string;
    status: string;
    afirmacoes: Afirmacao[];
  }[] = [];

  onTestEnd(teste: TestCase, resultado: TestResult): void {
    const criterio = PADRAO_CRITERIO.exec(teste.title)?.[1];
    if (!criterio) return;
    const anexo = resultado.attachments.find((a) => a.name === "afirmacoes");
    let afirmacoes: Afirmacao[] = [];
    if (anexo?.body) {
      try {
        afirmacoes = JSON.parse(anexo.body.toString("utf-8")) as Afirmacao[];
      } catch {
        afirmacoes = [];
      }
    }
    this.criterios.push({ criterio, titulo: teste.title, status: resultado.status, afirmacoes });
  }

  onEnd(): void {
    mkdirSync("resultados", { recursive: true });
    writeFileSync(
      "resultados/criterios.json",
      JSON.stringify({ criterios: this.criterios }, null, 2),
    );
  }
}
