import type { CustoSomado, EstadoTarefa } from "./metricas";
import type { Resultado, SemPreco } from "./tipos";

export function duracao(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "0";
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s} s`;
  const min = Math.round(s / 60);
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60);
  const m = min % 60;
  if (h < 24) return m ? `${h} h ${m} min` : `${h} h`;
  const d = Math.floor(h / 24);
  const hr = h % 24;
  return hr ? `${d} d ${hr} h` : `${d} d`;
}

export const dataHora = (ms: number) =>
  new Date(ms).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

export const ROTULO_RESULTADO: Record<Resultado, string> = {
  ok: "ok",
  falha: "falha",
  inconclusivo: "inconclusivo",
  bloqueado: "bloqueado",
  cancelado: "cancelado",
  info: "informativo",
  em_andamento: "em andamento",
};

export const ROTULO_ESTADO: Record<EstadoTarefa, string> = {
  simulacao: "simulação",
  em_andamento: "em andamento",
  parada: "parada",
  aberta: "aberta, sem atividade",
  entregue: "entregue",
  integrada: "integrada",
  descartada: "descartada",
};

/** Dólares com centavos; abaixo de um centavo, com quatro casas. */
export function dolares(usd: number): string {
  const casas = usd > 0 && usd < 0.01 ? 4 : 2;
  return `US$ ${usd.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas })}`;
}

export const milhares = (n: number) => n.toLocaleString("pt-BR");

export const MOTIVO_SEM_PRECO: Record<SemPreco, string> = {
  "sem-resposta": "a chamada não trouxe resposta (erro ou tempo esgotado); tokens e custo desconhecidos",
  fallback: "houve fallback de modelo; tentativas anteriores podem ser cobradas à parte e os tokens são só os da resposta final",
  recusa: "recusa do modelo; a cobrança depende da categoria",
  "modelo-sem-preco": "o modelo que respondeu não tem preço configurado",
};

/** Tokens somados: "sem dados" quando nenhuma chamada trouxe tokens, e "+" quando só algumas trouxeram. */
export function textoTokens(c: CustoSomado): string {
  if (c.chamadas === 0) return "—";
  if (c.semTokens === c.chamadas) return "sem dados";
  return `${milhares(c.tokensEntrada)} / ${milhares(c.tokensSaida)}${c.semTokens > 0 ? "+" : ""}`;
}

/** Total de IA: "—" sem chamadas, "sem estimativa" sem nenhum preço conhecido, e "+" quando a soma é parcial. */
export function textoCusto(c: CustoSomado): string {
  if (c.chamadas === 0) return "—";
  if (c.semEstimativa === c.chamadas) return "sem estimativa";
  return `${dolares(c.usd)}${c.semEstimativa > 0 ? "+" : ""}`;
}

export const porcento = (parte: number, todo: number) => (todo > 0 ? `${Math.round((100 * parte) / todo)}%` : "—");
