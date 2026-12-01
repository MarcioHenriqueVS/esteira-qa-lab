import dados from "../../processo/processo.json";
import type { Processo, TipoParticipante } from "./tipos";

export const PROCESSO = dados as unknown as Processo;
export const FASES = [...PROCESSO.fases].sort((a, b) => a.ordem - b.ordem);
export const ORDEM_FASE: Record<string, number> = Object.fromEntries(FASES.map((f) => [f.id, f.ordem]));
export const NOME_FASE: Record<string, string> = Object.fromEntries(FASES.map((f) => [f.id, f.nome]));
export const NOME_PARTICIPANTE = Object.fromEntries(PROCESSO.participantes.map((p) => [p.id, p.nome])) as Record<
  TipoParticipante,
  string
>;
export const papel = (fase: string, tipo: TipoParticipante) =>
  PROCESSO.papeis.find((p) => p.fase === fase && p.participante === tipo);
