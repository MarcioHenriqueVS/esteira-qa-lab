// Lista de tarefas e a tarefa no mapa, com reprodução (O5, O9).
import { useEffect, useMemo, useState } from "react";
import { duracao, ROTULO_ESTADO, textoCusto } from "../formato";
import { ESTADOS_ABERTOS, ESTADOS_FECHADOS, type Agregado, type AnaliseTarefa, type EstadoTarefa } from "../metricas";
import { NOME_FASE } from "../processo";
import { LinhaDoTempo, type Escala } from "./LinhaDoTempo";
import { MapaProcesso } from "./MapaProcesso";

type Filtro = "todas" | "abertas" | "fechadas" | "simulacoes";
const FILTROS: Record<Filtro, { rotulo: string; estados: EstadoTarefa[] }> = {
  todas: { rotulo: "Todas", estados: ["simulacao", ...ESTADOS_ABERTOS, ...ESTADOS_FECHADOS] },
  abertas: { rotulo: "Abertas", estados: ESTADOS_ABERTOS },
  fechadas: { rotulo: "Fechadas", estados: ESTADOS_FECHADOS },
  simulacoes: { rotulo: "Simulações", estados: ["simulacao"] },
};

export const chaveTarefa = (t: AnaliseTarefa) => `${t.origem}|${t.id}`;

interface Props {
  analises: AnaliseTarefa[];
  agregado: Agregado;
  selecionada: AnaliseTarefa | null;
  eventoSelecionado: string | null;
  onTarefa: (chave: string) => void;
  onEvento: (id: string | null) => void;
}

export function Tarefas({ analises, agregado, selecionada, eventoSelecionado, onTarefa, onEvento }: Props) {
  const [filtro, setFiltro] = useState<Filtro>("todas");
  const [busca, setBusca] = useState("");
  const [passoAtual, setPassoAtual] = useState<number | null>(null);
  const [tocando, setTocando] = useState(false);
  const [escala, setEscala] = useState<Escala>("sequencia");

  const lista = useMemo(() => {
    const termo = busca.trim().toLowerCase();
    return analises.filter(
      (t) => FILTROS[filtro].estados.includes(t.estado) && (!termo || `${t.id} ${t.titulo}`.toLowerCase().includes(termo)),
    );
  }, [analises, filtro, busca]);

  const total = selecionada?.passos.length ?? 0;

  useEffect(() => {
    setPassoAtual(null);
    setTocando(false);
  }, [selecionada?.id, selecionada?.origem]);

  useEffect(() => {
    if (!tocando) return;
    const relogio = window.setInterval(() => {
      setPassoAtual((atual) => {
        const proximo = atual === null ? 0 : atual + 1;
        if (proximo >= total - 1) {
          setTocando(false);
          return total - 1;
        }
        return proximo;
      });
    }, 850);
    return () => window.clearInterval(relogio);
  }, [tocando, total]);

  // Na reprodução, o passo atual vira o evento em destaque no painel.
  useEffect(() => {
    if (selecionada && passoAtual !== null) onEvento(selecionada.passos[passoAtual].evento.id);
  }, [passoAtual]);

  const ir = (indice: number | null) => {
    setTocando(false);
    setPassoAtual(indice === null ? null : Math.min(Math.max(0, indice), total - 1));
  };

  return (
    <div className="tarefas">
      <aside className="lista-tarefas">
        <div className="filtros">
          {(Object.keys(FILTROS) as Filtro[]).map((f) => (
            <button key={f} type="button" className={filtro === f ? "ativo" : ""} onClick={() => setFiltro(f)}>
              {FILTROS[f].rotulo}
            </button>
          ))}
        </div>
        <input className="busca" placeholder="Buscar tarefa" value={busca} onChange={(e) => setBusca(e.target.value)} />
        <ul>
          {lista.map((t) => {
            const problemas = t.passos.filter((p) => ["falha", "inconclusivo", "bloqueado"].includes(p.evento.resultado)).length;
            return (
              <li key={chaveTarefa(t)}>
                <button
                  type="button"
                  className={`item-tarefa ${selecionada && chaveTarefa(selecionada) === chaveTarefa(t) ? "ativo" : ""}`}
                  onClick={() => onTarefa(chaveTarefa(t))}
                >
                  <span className="item-linha">
                    <span className="mono">{t.id}</span>
                    <span className={`selo e-${t.estado}`}>{ROTULO_ESTADO[t.estado]}</span>
                  </span>
                  <span className="item-titulo">{t.titulo}</span>
                  <span className="item-meta">
                    <span className="origem">{t.tipo}</span>
                    <span>{duracao(t.leadTime)}</span>
                    {t.retrabalhos.length > 0 && <span className="aviso-retrabalho">↺ {t.retrabalhos.length}</span>}
                    {problemas > 0 && <span className="aviso-problema">! {problemas}</span>}
                    {t.custoIa.chamadas > 0 && (
                      <span title={`${t.custoIa.chamadas} chamada(s) ao modelo`}>{textoCusto(t.custoIa)}</span>
                    )}
                  </span>
                </button>
              </li>
            );
          })}
          {lista.length === 0 && <li className="vazio">Nenhuma tarefa neste filtro.</li>}
        </ul>
      </aside>

      <section className="tarefa">
        {!selecionada ? (
          <div className="vazio grande">Escolha uma tarefa à esquerda para ver o caminho dela no processo.</div>
        ) : (
          <>
            <header className="cabeca-tarefa">
              <div>
                <div className="sobretitulo">
                  <span className="mono">{selecionada.id}</span> · {selecionada.tipo} · {selecionada.origem}
                  {selecionada.prs.length > 0 && selecionada.tipo !== "pr" && <> · PR {selecionada.prs.map((n) => `#${n}`).join(", ")}</>}
                  {selecionada.url && (
                    <> · <a href={selecionada.url} target="_blank" rel="noopener noreferrer">abrir ↗</a></>
                  )}
                </div>
                <h2>{selecionada.titulo}</h2>
              </div>
              <div className="resumo-tarefa">
                <div><strong>{ROTULO_ESTADO[selecionada.estado]}</strong><span>{NOME_FASE[selecionada.faseAtual]}</span></div>
                <div><strong>{duracao(selecionada.leadTime)}</strong><span>lead time</span></div>
                <div><strong>{selecionada.passos.length}</strong><span>eventos</span></div>
                <div><strong>{selecionada.retrabalhos.length}</strong><span>retrabalhos</span></div>
                {selecionada.custoIa.chamadas > 0 && (
                  <div>
                    <strong>{textoCusto(selecionada.custoIa)}</strong>
                    <span>
                      IA em {selecionada.custoIa.chamadas} chamada(s)
                      {selecionada.custoIa.semEstimativa > 0 ? `, ${selecionada.custoIa.semEstimativa} sem estimativa` : ""}
                    </span>
                  </div>
                )}
                {selecionada.execucoes > 1 && (
                  <div><strong>{selecionada.execucoes}</strong><span>execuções do CI</span></div>
                )}
                {(selecionada.estado === "parada" || selecionada.estado === "aberta") && selecionada.paradaDesde !== undefined && (
                  <div className="destaque-parada">
                    <strong>{duracao(selecionada.agora - selecionada.paradaDesde)}</strong>
                    <span>sem atividade{selecionada.aguarda ? `, aguarda ${selecionada.aguarda.nome}` : ""}</span>
                  </div>
                )}
              </div>
            </header>

            <div className="controles">
              <button type="button" onClick={() => ir(0)} title="Primeiro passo">⏮</button>
              <button type="button" onClick={() => ir((passoAtual ?? total) - 1)} title="Passo anterior">◀</button>
              <button
                type="button"
                className="tocar"
                onClick={() => {
                  if (tocando) setTocando(false);
                  else {
                    if (passoAtual === null || passoAtual >= total - 1) setPassoAtual(0);
                    setTocando(true);
                  }
                }}
              >
                {tocando ? "⏸ Pausar" : "▶ Reproduzir"}
              </button>
              <button type="button" onClick={() => ir(passoAtual === null ? 0 : passoAtual + 1)} title="Próximo passo">▶</button>
              <button type="button" onClick={() => ir(null)} title="Mostrar o caminho inteiro">Tudo</button>
              <span className="posicao">{passoAtual === null ? `${total} passos` : `passo ${passoAtual + 1} de ${total}`}</span>
              <span className="legenda-caminho">
                <span className="traco normal" /> caminho <span className="traco retrabalho" /> retrabalho{" "}
                <span className="traco execucao" /> nova execução do CI
              </span>
            </div>

            <MapaProcesso
              agregado={agregado}
              metrica="nenhuma"
              tarefa={selecionada}
              passoAtual={passoAtual}
              eventoSelecionado={eventoSelecionado}
              onEvento={(id) => onEvento(id)}
            />

            <div className="cabeca-secao">
              <h3>Linha do tempo</h3>
              <div className="alternador">
                <button type="button" className={escala === "sequencia" ? "ativo" : ""} onClick={() => setEscala("sequencia")}>
                  Sequência
                </button>
                <button type="button" className={escala === "tempo" ? "ativo" : ""} onClick={() => setEscala("tempo")}>
                  Tempo real
                </button>
              </div>
            </div>
            <LinhaDoTempo
              tarefa={selecionada}
              escala={escala}
              passoAtual={passoAtual}
              eventoSelecionado={eventoSelecionado}
              onEvento={(id) => onEvento(id)}
            />
          </>
        )}
      </section>
    </div>
  );
}
