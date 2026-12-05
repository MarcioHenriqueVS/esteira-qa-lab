// Reporter do Playwright que grava o resultado estruturado por critério (decisão 0004).
// Para cada teste cujo título começa com "Cn:", registra o status e as afirmações
// anexadas pelo próprio teste (identificador, se passou e o matcher avaliado — sem
// valores), além do status final da execução. Anexo ausente ou ilegível vira
// `afirmacoes: null`. Registra também as citações de critério de card: prefixos
// `[LAB-12 C1]` no título do teste (decisão 0008). No console imprime só critério,
// status e ids das afirmações. Destino: resultados/criterios.json.
import { mkdirSync, writeFileSync } from "node:fs";

import type { FullResult, Reporter, TestCase, TestResult } from "@playwright/test/reporter";

type Afirmacao = { id: string; ok: boolean; matcher: string | null };

const PADRAO_CRITERIO = /^(C\d+):/;
const PADRAO_CITACAO = /^\s*\[([A-Z]+-\d+) (C\d+)\]/;

type Citacao = { card: string; criterio: string; teste: string; status: string; esperado: string };

// Um ou mais prefixos `[LAB-12 C1]` no começo do título do teste.
function citacoesDoTitulo(titulo: string): { card: string; criterio: string }[] {
  const citacoes: { card: string; criterio: string }[] = [];
  let resto = titulo;
  for (let achado = PADRAO_CITACAO.exec(resto); achado; achado = PADRAO_CITACAO.exec(resto)) {
    citacoes.push({ card: achado[1], criterio: achado[2] });
    resto = resto.slice(achado[0].length);
  }
  return citacoes;
}

function afirmacaoValida(item: unknown): item is Afirmacao {
  if (typeof item !== "object" || item === null) return false;
  const a = item as Record<string, unknown>;
  return (
    typeof a.id === "string" &&
    a.id.length > 0 &&
    typeof a.ok === "boolean" &&
    (a.matcher === null || typeof a.matcher === "string")
  );
}

// Anexo ausente, ilegível, com tipo inválido ou id repetido vira null (inconclusivo).
function lerAfirmacoes(resultado: TestResult): Afirmacao[] | null {
  const anexo = resultado.attachments.find((a) => a.name === "afirmacoes");
  if (!anexo?.body) return null;
  try {
    const dados: unknown = JSON.parse(anexo.body.toString("utf-8"));
    if (!Array.isArray(dados) || !dados.every(afirmacaoValida)) return null;
    const ids = dados.map((a) => a.id);
    return new Set(ids).size === ids.length ? dados : null;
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
  private citacoes: Citacao[] = [];

  onTestEnd(teste: TestCase, resultado: TestResult): void {
    for (const c of citacoesDoTitulo(teste.title)) {
      // `esperado` diferente de "passed" (test.fail, test.skip) não serve de cobertura de critério.
      this.citacoes.push({ ...c, teste: teste.title, status: resultado.status, esperado: teste.expectedStatus });
    }
    const criterio = PADRAO_CRITERIO.exec(teste.title)?.[1];
    if (!criterio) return;
    this.criterios.push({ criterio, status: resultado.status, afirmacoes: lerAfirmacoes(resultado) });
  }

  onEnd(resultado: FullResult): void {
    mkdirSync("resultados", { recursive: true });
    writeFileSync(
      "resultados/criterios.json",
      JSON.stringify(
        { formato: 2, status_execucao: resultado.status, criterios: this.criterios, citacoes: this.citacoes },
        null,
        2,
      ),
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
