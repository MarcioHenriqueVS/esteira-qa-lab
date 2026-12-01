// Mapa fases × participantes (O1), com calor (O8) e o caminho de uma tarefa (O5, O9).
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { duracao } from "../formato";
import { chaveCelula, TIPOS, type Agregado, type AnaliseTarefa, type Celula } from "../metricas";
import { FASES, NOME_PARTICIPANTE, papel } from "../processo";
import type { TipoParticipante } from "../tipos";

export type Metrica = "nenhuma" | "espera" | "ativo" | "problemas" | "eventos";

export const ROTULO_METRICA: Record<Metrica, string> = {
  nenhuma: "Sem calor",
  espera: "Espera atribuída",
  ativo: "Tempo de trabalho",
  problemas: "Falhas, inconclusivos e bloqueios",
  eventos: "Volume de eventos",
};

function valorDaMetrica(celula: Celula | undefined, metrica: Metrica): number {
  if (!celula || metrica === "nenhuma") return 0;
  return metrica === "espera" ? celula.espera : metrica === "ativo" ? celula.ativo : metrica === "problemas" ? celula.problemas : celula.eventos;
}

function rotuloDoValor(valor: number, metrica: Metrica): string {
  if (metrica === "espera" || metrica === "ativo") return duracao(valor);
  return String(valor);
}

interface Props {
  agregado: Agregado;
  metrica: Metrica;
  tarefa?: AnaliseTarefa | null;
  passoAtual?: number | null;
  eventoSelecionado?: string | null;
  celulaSelecionada?: { fase: string; tipo: TipoParticipante } | null;
  onCelula?: (fase: string, tipo: TipoParticipante) => void;
  onEvento?: (id: string) => void;
}

interface Ponto {
  x: number;
  y: number;
  retrabalho: boolean;
  novaExecucao: boolean;
}

export function MapaProcesso({
  agregado, metrica, tarefa, passoAtual = null, eventoSelecionado, celulaSelecionada, onCelula, onEvento,
}: Props) {
  const modoTarefa = Boolean(tarefa);
  const conteudo = useRef<HTMLDivElement>(null);
  const [pontos, setPontos] = useState<Ponto[]>([]);
  const [tamanho, setTamanho] = useState({ w: 0, h: 0 });
  const [versaoLayout, setVersaoLayout] = useState(0);

  const maximo = useMemo(() => {
    let m = 0;
    for (const c of Object.values(agregado.celulas)) m = Math.max(m, valorDaMetrica(c, metrica));
    return m;
  }, [agregado, metrica]);

  const passosPorCelula = useMemo(() => {
    const mapa = new Map<string, NonNullable<typeof tarefa>["passos"]>();
    for (const p of tarefa?.passos ?? []) {
      const chave = chaveCelula(p.evento.fase, p.evento.participante.tipo);
      mapa.set(chave, [...(mapa.get(chave) ?? []), p]);
    }
    return mapa;
  }, [tarefa]);

  const visivel = (indice: number) => passoAtual === null || indice <= passoAtual;

  // Redesenha o caminho quando o layout muda (tamanho da janela, rolagem não importa).
  useLayoutEffect(() => {
    const alvo = conteudo.current;
    if (!alvo) return;
    const observador = new ResizeObserver(() => setVersaoLayout((v) => v + 1));
    observador.observe(alvo);
    return () => observador.disconnect();
  }, []);

  useLayoutEffect(() => {
    const alvo = conteudo.current;
    if (!alvo || !tarefa) {
      setPontos([]);
      return;
    }
    const caixa = alvo.getBoundingClientRect();
    setTamanho({ w: alvo.scrollWidth, h: alvo.scrollHeight });
    const novos: Ponto[] = [];
    for (const p of tarefa.passos) {
      if (!visivel(p.indice)) break;
      const chip = alvo.querySelector<HTMLElement>(`[data-passo="${p.indice}"]`);
      if (!chip) continue;
      const r = chip.getBoundingClientRect();
      novos.push({
        x: r.left - caixa.left + r.width / 2,
        y: r.top - caixa.top + r.height / 2,
        retrabalho: p.retrabalho,
        novaExecucao: p.novaExecucao,
      });
    }
    setPontos(novos);
  }, [tarefa, passoAtual, versaoLayout]);

  const segmentos = pontos.slice(1).map((destino, i) => {
    const origem = pontos[i];
    const dx = destino.x - origem.x;
    const dy = destino.y - origem.y;
    const distancia = Math.hypot(dx, dy) || 1;
    const curva = Math.min(60, distancia * 0.25) * (destino.retrabalho ? -1 : 1);
    const cx = (origem.x + destino.x) / 2 - (dy / distancia) * curva;
    const cy = (origem.y + destino.y) / 2 + (dx / distancia) * curva;
    return {
      d: `M ${origem.x} ${origem.y} Q ${cx} ${cy} ${destino.x} ${destino.y}`,
      retrabalho: destino.retrabalho,
      novaExecucao: destino.novaExecucao,
      curto: distancia < 30,
    };
  });
  const tudo = passoAtual === null;

  return (
    <div className={`mapa ${modoTarefa ? "mapa-tarefa" : ""}`}>
      <div className="mapa-conteudo" ref={conteudo}>
        <div className="grade" style={{ gridTemplateColumns: `var(--coluna-rotulo) repeat(${FASES.length}, minmax(var(--coluna-fase), 1fr))` }}>
          <div className="canto">Participante \ Fase</div>
          {FASES.map((f) => (
            <div
              key={f.id}
              className={`cabeca-fase ${f.rigida ? "rigida" : ""} ${f.id === "continuo" ? "continua" : ""} ${f.standby ? "fase-standby" : ""}`}
              title={[f.resumo, f.nota].filter(Boolean).join("\n")}
            >
              <span className="numero-fase">{f.id === "continuo" ? "∞" : f.ordem}</span>
              <span className="nome-fase">{f.nome}</span>
              <span className="estado-linear">{f.estado_linear}</span>
              {f.rigida && <span className="selo-rigido">ponto rígido</span>}
              {f.standby && <span className="selo-standby">standby</span>}
            </div>
          ))}
          {TIPOS.map((tipo) => (
            <Linha
              key={tipo}
              tipo={tipo}
              agregado={agregado}
              metrica={metrica}
              maximo={maximo}
              modoTarefa={modoTarefa}
              passosPorCelula={passosPorCelula}
              visivel={visivel}
              passoAtual={passoAtual}
              eventoSelecionado={eventoSelecionado}
              celulaSelecionada={celulaSelecionada}
              onCelula={onCelula}
              onEvento={onEvento}
            />
          ))}
        </div>
        {modoTarefa && (
          <svg className="caminho" width={tamanho.w} height={tamanho.h} aria-hidden="true">
            <defs>
              <marker id="seta" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 0 L 10 5 L 0 10 z" className="seta" />
              </marker>
              <marker id="seta-retrabalho" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M 0 0 L 10 5 L 0 10 z" className="seta retrabalho" />
              </marker>
            </defs>
            {segmentos.map((s, i) => (
              <path
                key={i}
                d={s.d}
                className={[
                  "segmento",
                  s.retrabalho ? "retrabalho" : "",
                  s.novaExecucao ? "nova-execucao" : "",
                  tudo && !s.retrabalho && !s.novaExecucao ? "esmaecido" : "",
                  !tudo && i === segmentos.length - 1 ? "ultimo" : "",
                ].join(" ")}
                markerEnd={s.curto ? undefined : `url(#${s.retrabalho ? "seta-retrabalho" : "seta"})`}
              />
            ))}
          </svg>
        )}
      </div>
    </div>
  );
}

interface LinhaProps {
  tipo: TipoParticipante;
  agregado: Agregado;
  metrica: Metrica;
  maximo: number;
  modoTarefa: boolean;
  passosPorCelula: Map<string, AnaliseTarefa["passos"]>;
  visivel: (indice: number) => boolean;
  passoAtual: number | null;
  eventoSelecionado?: string | null;
  celulaSelecionada?: { fase: string; tipo: TipoParticipante } | null;
  onCelula?: (fase: string, tipo: TipoParticipante) => void;
  onEvento?: (id: string) => void;
}

function Linha({
  tipo, agregado, metrica, maximo, modoTarefa, passosPorCelula, visivel, passoAtual, eventoSelecionado,
  celulaSelecionada, onCelula, onEvento,
}: LinhaProps) {
  return (
    <>
      <div className={`rotulo-participante p-${tipo}`}>
        <span className="marca" />
        {NOME_PARTICIPANTE[tipo]}
      </div>
      {FASES.map((f) => {
        const chave = chaveCelula(f.id, tipo);
        const definicao = papel(f.id, tipo);
        const celula = agregado.celulas[chave];
        const valor = valorDaMetrica(celula, metrica);
        const intensidade = maximo > 0 ? Math.round((100 * valor) / maximo) : 0;
        const passos = passosPorCelula.get(chave) ?? [];
        const selecionada = celulaSelecionada?.fase === f.id && celulaSelecionada?.tipo === tipo;
        const estilo = !modoTarefa && metrica !== "nenhuma" && valor > 0
          ? { background: `color-mix(in srgb, var(--calor) ${Math.max(8, intensidade * 0.85)}%, var(--fundo-celula))` }
          : undefined;
        return (
          <div
            key={f.id}
            className={[
              "celula",
              definicao ? "" : "vazia",
              selecionada ? "selecionada" : "",
              modoTarefa && passos.length === 0 ? "apagada" : "",
              f.rigida ? "coluna-rigida" : "",
              definicao?.standby || f.standby ? "standby" : "",
            ].join(" ")}
            style={estilo}
            onClick={() => onCelula?.(f.id, tipo)}
            role={onCelula ? "button" : undefined}
            tabIndex={onCelula ? 0 : undefined}
            onKeyDown={(e) => {
              if (onCelula && (e.key === "Enter" || e.key === " ")) {
                e.preventDefault();
                onCelula(f.id, tipo);
              }
            }}
          >
            {definicao && <span className="papel">{definicao.texto}</span>}
            {definicao?.em_espera && <span className="em-espera">standby: {definicao.em_espera}</span>}
            {(definicao?.standby || f.standby) && definicao && <span className="selo-standby celula-selo">standby</span>}
            {!modoTarefa && metrica !== "nenhuma" && valor > 0 && (
              <span className="valor-calor">{rotuloDoValor(valor, metrica)}</span>
            )}
            {!modoTarefa && celula && metrica === "nenhuma" && <span className="contagem">{celula.eventos}</span>}
            {modoTarefa && passos.length > 0 && (
              <span className="chips">
                {passos.map((p) => (
                  <button
                    key={p.indice}
                    type="button"
                    data-passo={p.indice}
                    className={[
                      "chip",
                      `r-${p.evento.resultado}`,
                      p.retrabalho ? "chip-retrabalho" : "",
                      visivel(p.indice) ? "" : "futuro",
                      passoAtual === p.indice ? "atual" : "",
                      eventoSelecionado === p.evento.id ? "selecionado" : "",
                    ].join(" ")}
                    title={`${p.indice + 1}. ${p.evento.participante.nome}: ${p.evento.acao}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      onEvento?.(p.evento.id);
                    }}
                  >
                    {p.indice + 1}
                  </button>
                ))}
              </span>
            )}
          </div>
        );
      })}
    </>
  );
}
