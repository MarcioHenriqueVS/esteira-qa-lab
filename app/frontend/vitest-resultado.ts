// Reporter do Vitest que grava o resultado estruturado de cada teste (decisão 0004):
// estado e nome do erro por teste, e a quantidade de erros globais da execução, sem
// mensagens nem valores. Destino: $LAB_RESULTADO_VITEST.
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

import type { Reporter } from "vitest/reporters";

type Tarefa = {
  type: string;
  name: string;
  tasks?: Tarefa[];
  result?: { state?: string; errors?: { name?: string }[] };
};

export default class ResultadoVitest implements Reporter {
  onFinished(arquivos: Tarefa[] = [], errosGlobais: unknown[] = []): void {
    const destino = process.env.LAB_RESULTADO_VITEST;
    if (!destino) return;
    const testes: { id: string; estado: string; erro: string | null }[] = [];
    const visitar = (tarefa: Tarefa, caminho: string[]) => {
      const nome = [...caminho, tarefa.name];
      if (tarefa.type === "test") {
        testes.push({
          id: nome.join(" > "),
          estado: tarefa.result?.state ?? "sem-resultado",
          erro: tarefa.result?.errors?.[0]?.name ?? null,
        });
      }
      for (const filha of tarefa.tasks ?? []) visitar(filha, nome);
    };
    for (const arquivo of arquivos) visitar(arquivo, []);
    mkdirSync(dirname(destino), { recursive: true });
    writeFileSync(
      destino,
      JSON.stringify({ erros_globais: errosGlobais.length, testes }, null, 2),
    );
  }
}
