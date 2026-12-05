// O6: métricas contra valores calculados à mão, pelas definições do aceite O1.
import { describe, expect, it } from "vitest";
import { agregar, analisarTarefa, analisarTodas, estatistica, uniao } from "./metricas";
import type { Evento, Resultado, TipoParticipante } from "./tipos";

const ORDEM: Record<string, number> = {
  card: 1, prioriza: 2, aceite: 3, plano: 4, implementa: 5, valida: 6,
  verifica: 7, integra: 8, libera: 9, observa: 10, continuo: 11,
};
const BASE = Date.parse("2026-11-02T10:00:00Z");
const MIN = 60_000;
const em = (minutos: number) => new Date(BASE + minutos * MIN).toISOString();

function ev(
  id: string, fase: string, tipo: TipoParticipante, inicio: number, fim: number | null,
  resultado: Resultado = "ok", extra: Partial<Evento> = {},
): Evento {
  return {
    versao: 1, id, origem: "github", tarefa: { id: id.split("-")[0], titulo: "t", tipo: "feature" },
    fase, participante: { tipo, nome: tipo }, acao: "a", resultado,
    inicio: em(inicio), fim: fim === null ? null : em(fim), ...extra,
  };
}

// Tarefa T: implementa → valida (falha e paralelo) → volta a implementa → valida.
const T = [
  ev("T-1", "implementa", "humano", 0, 30),
  ev("T-2", "valida", "teste", 40, 50, "falha", { motivo: "asserção" }),
  ev("T-3", "valida", "teste", 45, 55),
  ev("T-4", "implementa", "humano", 75, 95),
  ev("T-5", "valida", "regra", 95, 100),
];

describe("tarefa com retrabalho (T)", () => {
  const a = analisarTarefa([...T].reverse(), ORDEM, BASE + 500 * MIN);

  it("ordena e calcula a espera antes de cada evento", () => {
    expect(a.passos.map((p) => p.evento.id)).toEqual(["T-1", "T-2", "T-3", "T-4", "T-5"]);
    expect(a.passos.map((p) => p.esperaAntes / MIN)).toEqual([0, 10, 0, 20, 0]);
  });

  it("soma o tempo ativo pela união dos intervalos", () => {
    expect(a.ativoPorFase.implementa / MIN).toBe(50);
    expect(a.ativoPorFase.valida / MIN).toBe(20);
    expect(a.esperaPorFase).toEqual({ implementa: 20 * MIN, valida: 410 * MIN });
  });

  it("acha o retrabalho de valida para implementa", () => {
    expect(a.retrabalhos.map((r) => [r.de, r.para, r.passo.evento.id])).toEqual([["valida", "implementa", "T-4"]]);
  });

  it("sem fechamento explícito fica aberta, com a espera corrente sem dono", () => {
    expect(a.estado).toBe("aberta");
    expect(a.faseAtual).toBe("valida");
    expect(a.leadTime / MIN).toBe(500);
    expect(a.esperas.at(-1)).toEqual({ fase: "valida", dono: null, ms: 400 * MIN, antesDe: null });
  });

  it("fechamento explícito vence eventos posteriores", () => {
    const fechada = analisarTarefa(
      [...T.slice(0, 4), ev("T-5", "valida", "regra", 95, 100, "ok", { fecha_tarefa: "integrada" }),
        ev("T-6", "observa", "humano", 200, 210, "falha", { motivo: "achado" })],
      ORDEM, BASE + 500 * MIN,
    );
    expect(fechada.estado).toBe("integrada");
    expect(fechada.leadTime / MIN).toBe(210);
  });
});

describe("estados", () => {
  it("parada quando o último evento bloqueia ou aguarda alguém", () => {
    const a = analisarTarefa(
      [ev("U-1", "aceite", "bot", 0, 1, "bloqueado", { aguarda: { tipo: "humano", nome: "quem pediu" } })],
      ORDEM, BASE + 61 * MIN,
    );
    expect(a.estado).toBe("parada");
    expect(a.paradaDesde).toBe(BASE + MIN);
    expect(a.aguarda?.nome).toBe("quem pediu");
    expect(a.leadTime / MIN).toBe(61);
  });

  it("em andamento conta até agora", () => {
    const a = analisarTarefa([ev("V-1", "implementa", "humano", 0, null, "em_andamento")], ORDEM, BASE + 30 * MIN);
    expect(a.estado).toBe("em_andamento");
    expect(a.ativoPorFase.implementa / MIN).toBe(30);
    expect(a.leadTime / MIN).toBe(30);
  });

  it("simulação da esteira vence os demais estados", () => {
    const a = analisarTarefa([ev("W-1", "verifica", "regra", 0, 1, "falha", { simulacao: true })], ORDEM, BASE);
    expect(a.estado).toBe("simulacao");
  });

  it("entregue quando conclui na fase Observa", () => {
    expect(analisarTarefa([ev("X-1", "observa", "bot", 0, 10, "ok", { fecha_tarefa: "entregue" })], ORDEM, BASE).estado).toBe("entregue");
  });

  it("a fase contínua não gera retrabalho", () => {
    const a = analisarTarefa(
      [ev("Y-1", "observa", "bot", 0, 1), ev("Y-2", "continuo", "bot", 2, 3), ev("Y-3", "card", "humano", 4, 5)],
      ORDEM, BASE,
    );
    expect(a.retrabalhos).toEqual([]);
  });
});

describe("card e PR na mesma tarefa", () => {
  const doCard = (id: string, minuto: number): Evento => ({
    ...ev(id, "card", "humano", minuto, minuto, "info"), origem: "esteira",
    tarefa: { id: "LAB-12", titulo: "Reservar estoque", tipo: "card", url: "https://linear.app/x/LAB-12" },
  });
  const doPr = (id: string, minuto: number, extra: Partial<Evento> = {}): Evento => ({
    ...ev(id, "implementa", "humano", minuto, minuto, "info"),
    tarefa: { id: "PR-7", titulo: "Reserva", tipo: "pr" }, ref: { pr: "7", card: "LAB-12" }, ...extra,
  });
  const merge = doPr("PR7-2", 90, { fase: "integra", resultado: "ok", fecha_tarefa: "integrada" });

  it("une o PR ao card, com título do card, e o merge não encerra o card", () => {
    const [t] = analisarTodas([doPr("PR7-1", 60), merge, doCard("LAB12-1", 0)], ORDEM, { github: BASE + 200 * MIN });
    expect([t.id, t.titulo, t.tipo, t.prs]).toEqual(["LAB-12", "Reservar estoque", "card", ["7"]]);
    expect(t.passos.map((p) => p.evento.id)).toEqual(["LAB12-1", "PR7-1", "PR7-2"]);
    expect(t.estado).toBe("aberta");
  });

  it("execuções do analista e do porteiro não contam como execuções do CI", () => {
    const analise = { ...doCard("LAB12-2", 5), ref: { execucao: "900", tentativa: "1" } };
    const ci = doPr("PR7-3", 70, { fase: "valida", participante: { tipo: "teste", nome: "backend" }, ref: { pr: "7", card: "LAB-12", execucao: "901", tentativa: "1" } });
    const [t] = analisarTodas([doCard("LAB12-1", 0), analise, doPr("PR7-1", 60), ci], ORDEM, {});
    expect([t.execucoes, t.passos.some((p) => p.novaExecucao)]).toEqual([1, false]);
  });

  it("sem evento do card, o PR fica como tarefa própria e o merge o encerra", () => {
    const [t] = analisarTodas([doPr("PR7-1", 60), merge], ORDEM, { github: BASE + 200 * MIN });
    expect([t.id, t.estado]).toEqual(["PR-7", "integrada"]);
  });

  it("check do aceite de um PR sem card fica na tarefa do PR, que o merge encerra", () => {
    const check: Evento = {
      ...ev("ACEITE-1", "valida", "bot", 80, 81, "inconclusivo"), origem: "esteira",
      tarefa: { id: "PR-7", titulo: "PR #7", tipo: "pr" }, ref: { pr: "7", execucao: "950", tentativa: "1" },
    };
    const semCard = { ref: { pr: "7" } };
    const [t] = analisarTodas([doPr("PR7-1", 60, semCard), check, doPr("PR7-2", 90, { ...semCard, fase: "integra", fecha_tarefa: "integrada" })], ORDEM, {});
    expect([t.id, t.titulo, t.passos.length, t.estado, t.execucoes]).toEqual(["PR-7", "Reserva", 3, "integrada", 0]);
  });

  it("check do aceite que não leu o card segue o PR até o card a que ele já está ligado", () => {
    const check: Evento = {
      ...ev("ACEITE-2", "valida", "bot", 80, 81, "inconclusivo"), origem: "esteira",
      tarefa: { id: "PR-7", titulo: "PR #7", tipo: "pr" }, ref: { pr: "7", execucao: "951", tentativa: "1" },
    };
    const tarefas = analisarTodas([doCard("LAB12-1", 0), doPr("PR7-1", 60), check], ORDEM, {});
    expect(tarefas.map((t) => [t.id, t.passos.length])).toEqual([["LAB-12", 3]]);
  });

  it("PR sem ref.card não se junta a card nenhum", () => {
    const tarefas = analisarTodas([doPr("PR7-1", 60, { ref: { pr: "7" } }), doCard("LAB12-1", 0)], ORDEM, {});
    expect(tarefas.map((t) => t.id).sort()).toEqual(["LAB-12", "PR-7"]);
  });
});

describe("estatística por posição mais próxima", () => {
  it("mediana e p90", () => {
    expect(estatistica([5, 1, 3, 2, 4])).toEqual({ n: 5, mediana: 3, p90: 5, total: 15 });
    expect(estatistica([20, 10])).toEqual({ n: 2, mediana: 10, p90: 20, total: 30 });
    expect(estatistica([])).toEqual({ n: 0, mediana: 0, p90: 0, total: 0 });
  });

  it("união de intervalos sobrepostos e separados", () => {
    expect(uniao([[40, 50], [45, 55], [95, 100]])).toBe(20);
    expect(uniao([])).toBe(0);
  });
});

describe("agregado", () => {
  const t = analisarTarefa(T, ORDEM, BASE + 500 * MIN);
  const v = analisarTarefa([ev("V-1", "implementa", "humano", 0, null, "em_andamento")], ORDEM, BASE + 30 * MIN);
  const g = agregar([t, v]);

  it("por fase, sobre os valores por tarefa", () => {
    expect(g.porFase.implementa.ativo.mediana / MIN).toBe(30);
    expect(g.porFase.implementa.ativo.p90 / MIN).toBe(50);
    expect(g.porFase.valida.espera.n).toBe(1);
    expect([g.porFase.valida.ok, g.porFase.valida.problemas]).toEqual([2, 1]);
  });

  it("por participante: volume, falhas, ativo e espera atribuída", () => {
    const teste = g.porParticipante.teste;
    expect([teste.eventos, teste.falhas, teste.definitivos]).toEqual([2, 1, 2]);
    expect(teste.ativo / MIN).toBe(20);
    expect(teste.espera).toBe(0); // ninguém registrou que esperava o teste
    expect(g.esperaSemDono / MIN).toBe(430);
  });

  it("motivos, retrabalho e tarefas abertas", () => {
    expect(g.motivos).toEqual([{ motivo: "asserção", resultado: "falha", quantidade: 1, tarefas: ["T"] }]);
    expect(g.retrabalho).toEqual([{ de: "valida", para: "implementa", quantidade: 1, tarefas: ["T"] }]);
    expect(g.abertas.map((a) => a.id)).toEqual(["T", "V"]);
  });

  it("célula fase × participante", () => {
    const c = g.celulas["valida|teste"];
    expect([c.eventos, c.problemas, c.ativo / MIN, c.espera]).toEqual([2, 1, 20, 0]);
  });
});
