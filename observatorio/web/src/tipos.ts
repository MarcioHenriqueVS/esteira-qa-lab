// Contrato do evento v1 (aceite O1) e definição do processo, como chegam ao navegador.

export type TipoParticipante = "humano" | "bot" | "agente" | "teste" | "regra";
export type Resultado = "ok" | "falha" | "inconclusivo" | "bloqueado" | "cancelado" | "info" | "em_andamento";
export type Origem = "github" | "esteira"; // esteira: eventos publicados pelos próprios jobs

export interface Participante {
  tipo: TipoParticipante;
  nome: string;
  modo?: "nuvem" | "interativo" | null;
}

export interface Evento {
  versao: 1;
  id: string;
  origem: Origem;
  tarefa: { id: string; titulo: string; tipo: string; url?: string };
  fase: string;
  participante: Participante;
  acao: string;
  resultado: Resultado;
  inicio: string;
  fim: string | null;
  motivo?: string | null;
  evidencias?: { rotulo: string; url: string }[];
  aguarda?: Participante | null;
  avaliacao?: "util" | "nao_util" | null;
  simulacao?: boolean;
  fecha_tarefa?: "entregue" | "integrada" | "descartada" | null;
  ref?: Record<string, string>;
}

export interface Fonte {
  agora: string;
  eventos: number;
  avisos: string[];
  versao?: string;
  repo?: string;
  desatualizada?: boolean;
}

export interface DocumentoEventos {
  versao_contrato: 1;
  gerado_em: string;
  versao_processo: string;
  fontes: Partial<Record<Origem, Fonte>>;
  eventos: Evento[];
}

export interface Fase {
  id: string;
  ordem: number;
  nome: string;
  estado_linear: string;
  rigida: boolean;
  resumo: string;
  standby?: boolean; // fase inteira em espera: só entra se houver necessidade
  nota?: string;
}

export interface Papel {
  fase: string;
  participante: TipoParticipante;
  texto: string;
  detalhe?: string;
  standby?: boolean; // papel inteiro em espera
  em_espera?: string; // parte do papel em espera
}

export interface Processo {
  versao: string;
  titulo: string;
  principios: string[];
  participantes: { id: TipoParticipante; nome: string; descricao: string }[];
  fases: Fase[];
  papeis: Papel[];
  nunca_agente: string[];
  aprovacoes_humanas: { nome: string; hoje: string; como_sai: string }[];
}
