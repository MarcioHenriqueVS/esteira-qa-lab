// Métricas do observatório. As definições estão no aceite O1 (oráculo do critério O6).
import type { Evento, Participante, TipoParticipante } from "./tipos";

export const TIPOS: TipoParticipante[] = ["humano", "bot", "agente", "teste", "regra"];
const DEFINITIVOS = new Set(["ok", "falha", "inconclusivo", "bloqueado"]);
const PARADA = new Set(["falha", "inconclusivo", "bloqueado", "cancelado"]);
const PROBLEMA = new Set(["falha", "inconclusivo", "bloqueado"]);
const FASE_CONTINUA = "continuo";

export type EstadoTarefa = "simulacao" | "em_andamento" | "parada" | "aberta" | "entregue" | "integrada" | "descartada";
export const ESTADOS_ABERTOS: EstadoTarefa[] = ["em_andamento", "parada", "aberta"];
export const ESTADOS_FECHADOS: EstadoTarefa[] = ["entregue", "integrada", "descartada"];

export interface Passo {
  evento: Evento;
  indice: number; // 0-based, na ordem da tarefa
  inicio: number; // ms
  fim: number; // ms; "agora" quando em andamento
  esperaAntes: number; // ms
  dono: Participante | null; // quem a tarefa aguardava nessa espera, quando o dado diz
  retrabalho: boolean; // voltou a uma fase anterior depois de terminada a anterior
  novaExecucao: boolean; // começou outra execução ou tentativa do CI
}

/** Espera da tarefa: antes de um passo, ou a corrente (antesDe = null) numa tarefa aberta. */
export interface Espera {
  fase: string;
  dono: Participante | null;
  ms: number;
  antesDe: number | null;
}

export interface AnaliseTarefa {
  id: string;
  titulo: string;
  tipo: string;
  url?: string;
  origem: Evento["origem"];
  passos: Passo[];
  esperas: Espera[];
  ativoPorFase: Record<string, number>;
  esperaPorFase: Record<string, number>;
  retrabalhos: { de: string; para: string; passo: Passo }[];
  execucoes: number;
  prs: string[]; // PRs ligados à tarefa (pelo `ref.pr` dos eventos do GitHub)
  estado: EstadoTarefa;
  faseAtual: string;
  paradaDesde?: number; // tarefas paradas ou abertas: fim do último evento
  aguarda?: Participante | null;
  inicio: number;
  fim: number;
  leadTime: number;
  ocioso: number; // lead time sem nenhum evento em curso
  agora: number;
  custoIa: CustoSomado;
}

/** Soma do custo de IA: só chamadas ao modelo. `semEstimativa` conta as chamadas sem preço conhecido. */
export interface CustoSomado {
  usd: number;
  chamadas: number;
  semEstimativa: number;
  tokensEntrada: number;
  tokensSaida: number;
  semTokens: number; // chamadas sem resposta: tokens desconhecidos, fora das somas de tokens
}

export const CUSTO_ZERO: CustoSomado = { usd: 0, chamadas: 0, semEstimativa: 0, tokensEntrada: 0, tokensSaida: 0, semTokens: 0 };

export function somarCusto(soma: CustoSomado, custo: Evento["custo"]): CustoSomado {
  if (!custo) return soma;
  return {
    usd: soma.usd + (custo.usd ?? 0),
    chamadas: soma.chamadas + 1,
    semEstimativa: soma.semEstimativa + (custo.usd === null ? 1 : 0),
    tokensEntrada: soma.tokensEntrada + (custo.tokens_entrada ?? 0),
    tokensSaida: soma.tokensSaida + (custo.tokens_saida ?? 0),
    semTokens: soma.semTokens + (custo.tokens_entrada === null || custo.tokens_saida === null ? 1 : 0),
  };
}

const ms = (iso: string) => Date.parse(iso);

export function ordenar(eventos: Evento[]): Evento[] {
  const fim = (e: Evento) => (e.fim === null ? Number.POSITIVE_INFINITY : ms(e.fim));
  return [...eventos].sort(
    (a, b) => ms(a.inicio) - ms(b.inicio) || fim(a) - fim(b) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0),
  );
}

/** Duração da união dos intervalos (sobreposição conta uma vez). */
export function uniao(intervalos: [number, number][]): number {
  const ordenados = [...intervalos].sort((a, b) => a[0] - b[0]);
  let total = 0;
  let atualInicio = Number.NaN;
  let atualFim = Number.NaN;
  for (const [inicio, fim] of ordenados) {
    if (Number.isNaN(atualInicio) || inicio > atualFim) {
      if (!Number.isNaN(atualInicio)) total += atualFim - atualInicio;
      atualInicio = inicio;
      atualFim = fim;
    } else {
      atualFim = Math.max(atualFim, fim);
    }
  }
  if (!Number.isNaN(atualInicio)) total += atualFim - atualInicio;
  return total;
}

// Execução do CI: só eventos do GitHub. As execuções do analista e do porteiro não são tentativas do CI.
const chaveExecucao = (e: Evento) =>
  e.origem === "github" && e.ref?.execucao ? `${e.ref.execucao}/${e.ref.tentativa ?? "1"}` : undefined;

export function analisarTarefa(eventos: Evento[], ordemFase: Record<string, number>, agora: number): AnaliseTarefa {
  const ordenados = ordenar(eventos);
  const passos: Passo[] = [];
  const esperas: Espera[] = [];
  const execucoes = new Set<string>();
  let maiorFim = Number.NEGATIVE_INFINITY;
  let ultimoATerminar: Passo | undefined;
  let execucaoAnterior: string | undefined;

  ordenados.forEach((evento, indice) => {
    const inicio = ms(evento.inicio);
    const fim = Math.max(inicio, evento.fim === null ? agora : ms(evento.fim));
    const esperaAntes = indice === 0 ? 0 : Math.max(0, inicio - maiorFim);
    const dono = esperaAntes > 0 ? (ultimoATerminar?.evento.aguarda ?? null) : null;
    const execucao = chaveExecucao(evento);
    const mudouExecucao = execucao !== undefined && execucaoAnterior !== undefined && execucao !== execucaoAnterior;
    const novaExecucao = mudouExecucao && !execucoes.has(execucao);
    const anterior = passos[indice - 1];
    // Volta de fase só conta quando o anterior já terminou (paralelos não contam) e não é só o CI rodando de novo.
    const retrabalho =
      anterior !== undefined &&
      !mudouExecucao &&
      anterior.evento.fase !== FASE_CONTINUA &&
      evento.fase !== FASE_CONTINUA &&
      (ordemFase[evento.fase] ?? 0) < (ordemFase[anterior.evento.fase] ?? 0) &&
      inicio >= anterior.fim;
    const passo: Passo = { evento, indice, inicio, fim, esperaAntes, dono, retrabalho, novaExecucao };
    passos.push(passo);
    if (esperaAntes > 0) esperas.push({ fase: evento.fase, dono, ms: esperaAntes, antesDe: indice });
    if (execucao !== undefined) {
      execucoes.add(execucao);
      execucaoAnterior = execucao;
    }
    if (fim >= maiorFim) {
      maiorFim = fim;
      ultimoATerminar = passo;
    }
  });

  const ultimo = passos[passos.length - 1];
  const referencia = ultimoATerminar ?? ultimo;
  // Tarefa de card com PR unido: merge e fechamento do PR são marcos do PR e não encerram o card.
  const unida = ordenados.some((e) => e.origem === "github") && ordenados.some((e) => e.tarefa.tipo === "card");
  const fechamento = [...passos]
    .reverse()
    .find((p) => p.evento.fecha_tarefa && !(unida && p.evento.origem === "github"))?.evento.fecha_tarefa;
  let estado: EstadoTarefa;
  if (passos.some((p) => p.evento.simulacao)) estado = "simulacao";
  else if (fechamento) estado = fechamento;
  else if (passos.some((p) => p.evento.resultado === "em_andamento")) estado = "em_andamento";
  else if (PARADA.has(referencia.evento.resultado) || referencia.evento.aguarda) estado = "parada";
  else estado = "aberta";

  let paradaDesde: number | undefined;
  if (estado === "parada" || estado === "aberta") {
    paradaDesde = maiorFim;
    if (agora > maiorFim) {
      esperas.push({ fase: referencia.evento.fase, dono: referencia.evento.aguarda ?? null, ms: agora - maiorFim, antesDe: null });
    }
  }

  const inicio = passos[0].inicio;
  const fim = ESTADOS_ABERTOS.includes(estado) ? Math.max(agora, maiorFim) : maiorFim;
  const intervalos: Record<string, [number, number][]> = {};
  for (const p of passos) (intervalos[p.evento.fase] ??= []).push([p.inicio, p.fim]);
  const ativoPorFase: Record<string, number> = {};
  for (const [fase, lista] of Object.entries(intervalos)) ativoPorFase[fase] = uniao(lista);
  const esperaPorFase: Record<string, number> = {};
  for (const e of esperas) esperaPorFase[e.fase] = (esperaPorFase[e.fase] ?? 0) + e.ms;
  const ocupado = uniao(passos.map((p) => [Math.max(p.inicio, inicio), Math.min(p.fim, fim)] as [number, number]));

  // Título e link vêm do card, quando há; num PR sem card, do próprio PR.
  const primeiro = ordenados.find((e) => e.tarefa.tipo === "card") ?? ordenados.find((e) => e.origem === "github") ?? ordenados[0];
  return {
    id: primeiro.tarefa.id,
    titulo: primeiro.tarefa.titulo,
    tipo: primeiro.tarefa.tipo,
    url: primeiro.tarefa.url,
    origem: primeiro.origem,
    passos,
    esperas,
    ativoPorFase,
    esperaPorFase,
    retrabalhos: passos
      .filter((p) => p.retrabalho)
      .map((p) => ({ de: passos[p.indice - 1].evento.fase, para: p.evento.fase, passo: p })),
    execucoes: execucoes.size,
    prs: [...new Set(ordenados.map((e) => e.ref?.pr).filter((pr): pr is string => Boolean(pr)))],
    estado,
    faseAtual: referencia.evento.fase,
    paradaDesde,
    aguarda: referencia.evento.aguarda ?? null,
    inicio,
    fim,
    leadTime: fim - inicio,
    ocioso: Math.max(0, fim - inicio - ocupado),
    agora,
    custoIa: passos.reduce((soma, p) => somarCusto(soma, p.evento.custo), CUSTO_ZERO),
  };
}

export interface Estatistica {
  n: number;
  mediana: number;
  p90: number;
  total: number;
}

/** Mediana e p90 por posição mais próxima (nearest-rank). */
export function estatistica(valores: number[]): Estatistica {
  if (valores.length === 0) return { n: 0, mediana: 0, p90: 0, total: 0 };
  const v = [...valores].sort((a, b) => a - b);
  const posicao = (p: number) => v[Math.max(0, Math.ceil(p * v.length) - 1)];
  return { n: v.length, mediana: posicao(0.5), p90: posicao(0.9), total: v.reduce((s, x) => s + x, 0) };
}

export interface ContagemParticipante {
  eventos: number;
  falhas: number;
  inconclusivos: number;
  bloqueios: number;
  definitivos: number;
  ativo: number; // soma das durações dos eventos
  espera: number; // soma das esperas em que ele era o aguardado
}

export interface Celula {
  eventos: number;
  ativo: number;
  espera: number; // esperas atribuídas a este participante nesta fase
  problemas: number;
  passos: { tarefa: AnaliseTarefa; passo: Passo }[];
}

export interface Agregado {
  porFase: Record<string, { ativo: Estatistica; espera: Estatistica; ok: number; problemas: number }>;
  porParticipante: Record<TipoParticipante, ContagemParticipante>;
  esperaSemDono: number;
  motivos: { motivo: string; resultado: string; quantidade: number; tarefas: string[] }[];
  retrabalho: { de: string; para: string; quantidade: number; tarefas: string[] }[];
  reexecucoes: { tarefa: AnaliseTarefa; quantidade: number }[];
  abertas: AnaliseTarefa[];
  agentes: { nome: string; util: number; naoUtil: number; eventos: number; custo: CustoSomado }[];
  custoIa: CustoSomado;
  custoPorFase: Record<string, CustoSomado>;
  celulas: Record<string, Celula>;
}

export const chaveCelula = (fase: string, tipo: TipoParticipante) => `${fase}|${tipo}`;

export function agregar(analises: AnaliseTarefa[]): Agregado {
  const ativoFase: Record<string, number[]> = {};
  const esperaFase: Record<string, number[]> = {};
  const contagemFase: Record<string, { ok: number; problemas: number }> = {};
  const porParticipante = Object.fromEntries(
    TIPOS.map((t) => [t, { eventos: 0, falhas: 0, inconclusivos: 0, bloqueios: 0, definitivos: 0, ativo: 0, espera: 0 }]),
  ) as Record<TipoParticipante, ContagemParticipante>;
  let esperaSemDono = 0;
  const motivos = new Map<string, { motivo: string; resultado: string; quantidade: number; tarefas: Set<string> }>();
  const retrabalho = new Map<string, { de: string; para: string; quantidade: number; tarefas: Set<string> }>();
  const agentes = new Map<string, { nome: string; util: number; naoUtil: number; eventos: number; custo: CustoSomado }>();
  let custoIa = CUSTO_ZERO;
  const custoPorFase: Record<string, CustoSomado> = {};
  const celulas: Record<string, Celula> = {};
  const celula = (fase: string, tipo: TipoParticipante) =>
    (celulas[chaveCelula(fase, tipo)] ??= { eventos: 0, ativo: 0, espera: 0, problemas: 0, passos: [] });

  for (const tarefa of analises) {
    const fases = new Set([...Object.keys(tarefa.ativoPorFase), ...Object.keys(tarefa.esperaPorFase)]);
    for (const fase of fases) {
      (ativoFase[fase] ??= []).push(tarefa.ativoPorFase[fase] ?? 0);
      (esperaFase[fase] ??= []).push(tarefa.esperaPorFase[fase] ?? 0);
    }
    for (const passo of tarefa.passos) {
      const e = passo.evento;
      const c = porParticipante[e.participante.tipo];
      const duracao = passo.fim - passo.inicio;
      c.eventos += 1;
      c.ativo += duracao;
      if (DEFINITIVOS.has(e.resultado)) c.definitivos += 1;
      if (e.resultado === "falha") c.falhas += 1;
      if (e.resultado === "inconclusivo") c.inconclusivos += 1;
      if (e.resultado === "bloqueado") c.bloqueios += 1;
      const cf = (contagemFase[e.fase] ??= { ok: 0, problemas: 0 });
      if (e.resultado === "ok") cf.ok += 1;
      if (PROBLEMA.has(e.resultado)) cf.problemas += 1;

      if (PROBLEMA.has(e.resultado) && e.motivo) {
        const chave = `${e.resultado}|${e.motivo}`;
        const m = motivos.get(chave) ?? { motivo: e.motivo, resultado: e.resultado, quantidade: 0, tarefas: new Set() };
        m.quantidade += 1;
        m.tarefas.add(tarefa.id);
        motivos.set(chave, m);
      }
      if (e.participante.tipo === "agente") {
        const a = agentes.get(e.participante.nome) ?? { nome: e.participante.nome, util: 0, naoUtil: 0, eventos: 0, custo: CUSTO_ZERO };
        a.eventos += 1;
        a.custo = somarCusto(a.custo, e.custo);
        if (e.avaliacao === "util") a.util += 1;
        if (e.avaliacao === "nao_util") a.naoUtil += 1;
        agentes.set(e.participante.nome, a);
      }
      if (e.custo) {
        custoIa = somarCusto(custoIa, e.custo);
        custoPorFase[e.fase] = somarCusto(custoPorFase[e.fase] ?? CUSTO_ZERO, e.custo);
      }
      const cel = celula(e.fase, e.participante.tipo);
      cel.eventos += 1;
      cel.ativo += duracao;
      if (PROBLEMA.has(e.resultado)) cel.problemas += 1;
      cel.passos.push({ tarefa, passo });
    }
    for (const espera of tarefa.esperas) {
      if (espera.dono) {
        porParticipante[espera.dono.tipo].espera += espera.ms;
        celula(espera.fase, espera.dono.tipo).espera += espera.ms;
      } else esperaSemDono += espera.ms;
    }
    for (const r of tarefa.retrabalhos) {
      const chave = `${r.de}|${r.para}`;
      const item = retrabalho.get(chave) ?? { de: r.de, para: r.para, quantidade: 0, tarefas: new Set() };
      item.quantidade += 1;
      item.tarefas.add(tarefa.id);
      retrabalho.set(chave, item);
    }
  }

  const porFase: Agregado["porFase"] = {};
  for (const fase of Object.keys(ativoFase)) {
    porFase[fase] = {
      ativo: estatistica(ativoFase[fase]),
      espera: estatistica(esperaFase[fase]),
      ok: contagemFase[fase]?.ok ?? 0,
      problemas: contagemFase[fase]?.problemas ?? 0,
    };
  }
  const tempoAberto = (t: AnaliseTarefa) => t.agora - (t.paradaDesde ?? t.passos[t.passos.length - 1].inicio);
  return {
    porFase,
    porParticipante,
    esperaSemDono,
    motivos: [...motivos.values()]
      .map((m) => ({ ...m, tarefas: [...m.tarefas] }))
      .sort((a, b) => b.quantidade - a.quantidade || a.motivo.localeCompare(b.motivo)),
    retrabalho: [...retrabalho.values()]
      .map((r) => ({ ...r, tarefas: [...r.tarefas] }))
      .sort((a, b) => b.quantidade - a.quantidade),
    reexecucoes: analises
      .filter((t) => t.execucoes > 1)
      .map((t) => ({ tarefa: t, quantidade: t.execucoes - 1 }))
      .sort((a, b) => b.quantidade - a.quantidade),
    abertas: analises.filter((t) => ESTADOS_ABERTOS.includes(t.estado)).sort((a, b) => tempoAberto(b) - tempoAberto(a)),
    agentes: [...agentes.values()].sort((a, b) => b.eventos - a.eventos),
    celulas,
    custoIa,
    custoPorFase,
  };
}

/**
 * Agrupa os eventos por tarefa e analisa cada uma com o "agora" das suas fontes.
 *
 * Um evento do GitHub que traz `ref.card` (branch na convenção, do próprio repositório) junta-se à tarefa
 * do card só quando existe algum evento desse card vindo da esteira; senão o PR aparece como tarefa própria.
 */
export function analisarTodas(
  eventos: Evento[],
  ordemFase: Record<string, number>,
  agoraPorOrigem: Partial<Record<Evento["origem"], number>>,
): AnaliseTarefa[] {
  const cards = new Set(eventos.filter((e) => e.origem === "esteira" && e.tarefa.tipo === "card").map((e) => e.tarefa.id));
  // PR → card, pelo vínculo que o GitHub confirmou (branch na convenção, do próprio repositório).
  const cardDoPr = new Map<string, string>();
  for (const e of eventos) {
    if (e.origem === "github" && e.ref?.pr && e.ref.card && cards.has(e.ref.card)) cardDoPr.set(e.ref.pr, e.ref.card);
  }
  const grupos = new Map<string, Evento[]>();
  for (const e of eventos) {
    // Evento da esteira sobre um PR (o check do aceite sem conseguir ler o card, por exemplo) segue o PR:
    // vai para o card a que o PR já está ligado, ou para a tarefa do próprio PR.
    const doPr = e.origem === "esteira" && e.tarefa.tipo === "pr";
    const card = e.origem === "github" ? e.ref?.card : doPr && e.ref?.pr ? cardDoPr.get(e.ref.pr) : undefined;
    const chave = card && cards.has(card) ? `esteira|${card}` : doPr ? `github|${e.tarefa.id}` : `${e.origem}|${e.tarefa.id}`;
    (grupos.get(chave) ?? grupos.set(chave, []).get(chave)!).push(e);
  }
  return [...grupos.values()]
    .map((lista) => {
      const agoras = [...new Set(lista.map((e) => e.origem))].map((o) => agoraPorOrigem[o]).filter((a) => a !== undefined);
      return analisarTarefa(lista, ordemFase, agoras.length ? Math.max(...(agoras as number[])) : Date.now());
    })
    .sort((a, b) => b.inicio - a.inicio);
}
