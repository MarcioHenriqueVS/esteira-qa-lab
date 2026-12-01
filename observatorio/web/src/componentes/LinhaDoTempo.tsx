// Linha do tempo de uma tarefa por participante, com trabalho e espera (O5).
// No tempo real, eventos sobrepostos do mesmo participante ganham subfaixas.
import { useLayoutEffect, useRef, useState } from "react";
import { dataHora, duracao } from "../formato";
import { TIPOS, type AnaliseTarefa } from "../metricas";
import { NOME_FASE, NOME_PARTICIPANTE } from "../processo";
import type { TipoParticipante } from "../tipos";

export type Escala = "tempo" | "sequencia";

const ESQUERDA = 92;
const DIREITA = 18;
const TOPO = 26;
const SUB = 20; // altura de cada subfaixa
const MARGEM = 5;
const RODAPE = 30;

function useLargura(ref: React.RefObject<HTMLDivElement>) {
  const [largura, setLargura] = useState(900);
  useLayoutEffect(() => {
    const alvo = ref.current;
    if (!alvo) return;
    const observador = new ResizeObserver(([entrada]) => setLargura(Math.max(480, entrada.contentRect.width)));
    observador.observe(alvo);
    return () => observador.disconnect();
  }, [ref]);
  return largura;
}

interface Props {
  tarefa: AnaliseTarefa;
  escala: Escala;
  passoAtual: number | null;
  eventoSelecionado: string | null;
  onEvento: (id: string) => void;
}

export function LinhaDoTempo({ tarefa, escala, passoAtual, eventoSelecionado, onEvento }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const largura = useLargura(ref);
  const util = largura - ESQUERDA - DIREITA;
  const n = tarefa.passos.length;
  const t0 = tarefa.inicio;
  const t1 = Math.max(tarefa.fim, t0 + 60_000);
  const x = (t: number) => ESQUERDA + ((t - t0) / (t1 - t0)) * util;
  const slot = util / Math.max(1, n);

  // Subfaixas: alocação gulosa por início, só quando os intervalos se sobrepõem.
  const subfaixa = new Map<number, number>();
  const quantidade = {} as Record<TipoParticipante, number>;
  for (const tipo of TIPOS) {
    const fins: number[] = [];
    for (const p of tarefa.passos) {
      if (p.evento.participante.tipo !== tipo) continue;
      let k = escala === "tempo" ? fins.findIndex((f) => f <= p.inicio) : 0;
      if (k === -1 || fins.length === 0) {
        k = fins.length;
        fins.push(p.fim);
      } else fins[k] = Math.max(fins[k], p.fim);
      subfaixa.set(p.indice, k);
    }
    quantidade[tipo] = Math.max(1, fins.length);
  }
  const alturaFaixa = (tipo: TipoParticipante) => 2 * MARGEM + quantidade[tipo] * SUB;
  const topoFaixa = {} as Record<TipoParticipante, number>;
  let acumulado = TOPO;
  for (const tipo of TIPOS) {
    topoFaixa[tipo] = acumulado;
    acumulado += alturaFaixa(tipo);
  }
  const base = acumulado;
  const altura = base + RODAPE;
  const yBarra = (indice: number, tipo: TipoParticipante) => topoFaixa[tipo] + MARGEM + (subfaixa.get(indice) ?? 0) * SUB + 2;

  const aberta = tarefa.estado === "parada" || tarefa.estado === "aberta" || tarefa.estado === "em_andamento";
  const marcas = escala === "tempo" ? Array.from({ length: 6 }, (_, i) => t0 + ((t1 - t0) * i) / 5) : [];
  const ociosa = (tarefa.estado === "parada" || tarefa.estado === "aberta") && tarefa.paradaDesde !== undefined;
  const faixaOciosa: TipoParticipante = tarefa.aguarda?.tipo ?? tarefa.passos[n - 1].evento.participante.tipo;

  return (
    <div className="linha-do-tempo" ref={ref}>
      <svg width={largura} height={altura} role="img" aria-label={`Linha do tempo de ${tarefa.id}`}>
        {TIPOS.map((tipo, i) => (
          <g key={tipo}>
            <rect x={0} y={topoFaixa[tipo]} width={largura} height={alturaFaixa(tipo)} className={i % 2 ? "faixa par" : "faixa"} />
            <text x={10} y={topoFaixa[tipo] + alturaFaixa(tipo) / 2 + 4} className={`rotulo-faixa p-${tipo}`}>
              {NOME_PARTICIPANTE[tipo]}
            </text>
          </g>
        ))}
        {marcas.map((t, i) => (
          <g key={i}>
            <line x1={x(t)} x2={x(t)} y1={TOPO} y2={base} className="grade-tempo" />
            <text x={x(t)} y={altura - 10} className="marca-tempo" textAnchor={i === 0 ? "start" : i === 5 ? "end" : "middle"}>
              {dataHora(t)}
            </text>
          </g>
        ))}
        {escala === "tempo" && aberta && (
          <g>
            <line x1={x(tarefa.agora)} x2={x(tarefa.agora)} y1={TOPO - 8} y2={base} className="agora" />
            <text x={x(tarefa.agora) - 4} y={TOPO - 12} className="rotulo-agora" textAnchor="end">agora</text>
          </g>
        )}
        {escala === "tempo" && ociosa && (
          <rect
            x={x(tarefa.paradaDesde!)}
            y={topoFaixa[faixaOciosa] + 3}
            width={Math.max(2, x(tarefa.agora) - x(tarefa.paradaDesde!))}
            height={alturaFaixa(faixaOciosa) - 6}
            className="parada"
          >
            <title>{`Sem atividade há ${duracao(tarefa.agora - tarefa.paradaDesde!)}${tarefa.aguarda ? `, aguardando ${tarefa.aguarda.nome}` : ", sem dono registrado"}`}</title>
          </rect>
        )}
        {tarefa.passos.map((p) => {
          const e = p.evento;
          const tipo = e.participante.tipo;
          const visivel = passoAtual === null || p.indice <= passoAtual;
          const yy = yBarra(p.indice, tipo);
          const alturaBarra = SUB - 4;
          let bx: number;
          let bw: number;
          if (escala === "tempo") {
            bx = x(p.inicio);
            bw = Math.max(3, x(p.fim) - x(p.inicio));
          } else {
            bx = ESQUERDA + p.indice * slot + 1;
            bw = Math.max(3, slot - 2);
          }
          const esperaX = escala === "tempo" ? x(p.inicio - p.esperaAntes) : bx;
          const titulo = [
            `${p.indice + 1}. ${e.participante.nome} — ${e.acao}`,
            `${NOME_FASE[e.fase]} · ${e.resultado}`,
            `duração ${duracao(p.fim - p.inicio)}`,
            p.esperaAntes ? `espera antes ${duracao(p.esperaAntes)}${p.dono ? `, aguardando ${p.dono.nome}` : ", sem dono"}` : "",
          ].filter(Boolean).join("\n");
          return (
            <g key={e.id} className={visivel ? "" : "futuro"} onClick={() => onEvento(e.id)} style={{ cursor: "pointer" }}>
              {escala === "tempo" && p.esperaAntes > 0 && (
                <g>
                  <line x1={esperaX} x2={bx} y1={yy + alturaBarra / 2} y2={yy + alturaBarra / 2} className={p.dono ? "espera" : "espera sem-dono"} />
                  {bx - esperaX > 70 && (
                    <text x={(esperaX + bx) / 2} y={yy + alturaBarra / 2 - 4} className="rotulo-espera" textAnchor="middle">
                      espera {duracao(p.esperaAntes)}
                    </text>
                  )}
                </g>
              )}
              <rect
                x={bx}
                y={yy}
                width={bw}
                height={alturaBarra}
                rx={3}
                className={[
                  "barra",
                  `r-${e.resultado}`,
                  p.retrabalho ? "barra-retrabalho" : "",
                  eventoSelecionado === e.id ? "selecionada" : "",
                  passoAtual === p.indice ? "atual" : "",
                ].join(" ")}
              >
                <title>{titulo}</title>
              </rect>
              {escala === "sequencia" && bw >= 16 && (
                <text x={bx + bw / 2} y={yy + alturaBarra / 2 + 4} className="numero-barra" textAnchor="middle">
                  {p.indice + 1}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
