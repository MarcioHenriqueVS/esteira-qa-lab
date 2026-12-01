import type { EstadoTarefa } from "./metricas";
import type { Resultado } from "./tipos";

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

export const porcento = (parte: number, todo: number) => (todo > 0 ? `${Math.round((100 * parte) / todo)}%` : "—");
