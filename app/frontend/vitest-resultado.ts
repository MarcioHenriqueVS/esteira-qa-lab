// Reporter do Vitest que grava o resultado estruturado de cada teste (decisão 0004):
// estado e nome do erro por teste, e a quantidade de erros globais da execução, sem
// mensagens nem valores, e as citações de critério do teste: prefixos `[LAB-12 C1]` no
// título (decisão 0008). Destino: $LAB_RESULTADO_VITEST.
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

import type { Reporter } from "vitest/reporters";

type Tarefa = {
  type: string;
  name: string;
  fails?: boolean;
  tasks?: Tarefa[];
  result?: { state?: string; errors?: { name?: string }[] };
};

type Citacao = { card: string; criterio: string };

// Um ou mais prefixos `[LAB-12 C1]` no começo do título do teste.
export function citacoesDoTitulo(titulo: string): Citacao[] {
  const citacoes: Citacao[] = [];
  const prefixo = /^\s*\[([A-Z]+-\d+) (C\d+)\]/;
  let resto = titulo;
  for (let achado = prefixo.exec(resto); achado; achado = prefixo.exec(resto)) {
    citacoes.push({ card: achado[1], criterio: achado[2] });
    resto = resto.slice(achado[0].length);
  }
  return citacoes;
}

export default class ResultadoVitest implements Reporter {
  onFinished(arquivos: Tarefa[] = [], errosGlobais: unknown[] = []): void {
    const destino = process.env.LAB_RESULTADO_VITEST;
    if (!destino) return;
    const testes: {
      id: string;
      estado: string;
      erro: string | null;
      citacoes: Citacao[];
      falha_esperada: boolean;
    }[] = [];
    const visitar = (tarefa: Tarefa, caminho: string[]) => {
      const nome = [...caminho, tarefa.name];
      if (tarefa.type === "test") {
        testes.push({
          id: nome.join(" > "),
          estado: tarefa.result?.state ?? "sem-resultado",
          erro: tarefa.result?.errors?.[0]?.name ?? null,
          citacoes: citacoesDoTitulo(tarefa.name),
          // test.fails: o teste "passa" porque a asserção falhou; não serve de cobertura de critério.
          falha_esperada: tarefa.fails === true,
        });
      }
      for (const filha of tarefa.tasks ?? []) visitar(filha, nome);
    };
    for (const arquivo of arquivos) visitar(arquivo, []);
    mkdirSync(dirname(destino), { recursive: true });
    writeFileSync(
      destino,
      JSON.stringify({ formato: 2, erros_globais: errosGlobais.length, testes }, null, 2),
    );
  }
}
