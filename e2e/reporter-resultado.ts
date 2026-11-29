// Reporter do Playwright que grava o resultado estruturado por critério (decisão 0004).
// Para cada teste cujo título começa com "Cn:", registra o status e as afirmações
// anexadas pelo próprio teste (identificador, se passou e o matcher avaliado — sem
// valores), além do status final da execução. Anexo ausente ou ilegível vira
// `afirmacoes: null`. No console imprime só critério, status e ids das afirmações.
// Destino: resultados/criterios.json.
import { mkdirSync, writeFileSync } from "node:fs";

import type { FullResult, Reporter, TestCase, TestResult } from "@playwright/test/reporter";

type Afirmacao = { id: string; ok: boolean; matcher: string | null };

const PADRAO_CRITERIO = /^(C\d+):/;

function lerAfirmacoes(resultado: TestResult): Afirmacao[] | null {
  const anexo = resultado.attachments.find((a) => a.name === "afirmacoes");
  if (!anexo?.body) return null;
  try {
    const dados: unknown = JSON.parse(anexo.body.toString("utf-8"));
    return Array.isArray(dados) ? (dados as Afirmacao[]) : null;
  } catch {
    return null;
  }
}

export default class ReporterResultado implements Reporter {
  private criterios: {
    criterio: string;
    status: string;
    afirmacoes: Afirmacao[] | null;
  }[] = [];

  onTestEnd(teste: TestCase, resultado: TestResult): void {
    const criterio = PADRAO_CRITERIO.exec(teste.title)?.[1];
    if (!criterio) return;
    this.criterios.push({ criterio, status: resultado.status, afirmacoes: lerAfirmacoes(resultado) });
  }

  onEnd(resultado: FullResult): void {
    mkdirSync("resultados", { recursive: true });
    writeFileSync(
      "resultados/criterios.json",
      JSON.stringify({ status_execucao: resultado.status, criterios: this.criterios }, null, 2),
    );
    for (const c of this.criterios) {
      const ids = (c.afirmacoes ?? []).map((a) => `${a.id}:${a.ok ? "ok" : "falhou"}`).join(" ");
      console.log(`${c.criterio} ${c.status} ${ids}`);
    }
    console.log(`execução: ${resultado.status}`);
  }

  printsToStdio(): boolean {
    return true;
  }
}
