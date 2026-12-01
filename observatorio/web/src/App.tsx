import { useCallback, useEffect, useMemo, useState } from "react";
import { DetalheCelula, DetalheEvento } from "./componentes/Detalhe";
import { Gargalos } from "./componentes/Gargalos";
import { MapaProcesso, ROTULO_METRICA, type Metrica } from "./componentes/MapaProcesso";
import { chaveTarefa, Tarefas } from "./componentes/Tarefas";
import { dataHora, ROTULO_RESULTADO } from "./formato";
import { agregar, analisarTodas, chaveCelula } from "./metricas";
import { ORDEM_FASE, PROCESSO } from "./processo";
import type { DocumentoEventos, Resultado, TipoParticipante } from "./tipos";

type Aba = "processo" | "tarefas" | "gargalos";
const ABAS: { id: Aba; rotulo: string }[] = [
  { id: "processo", rotulo: "Processo" },
  { id: "tarefas", rotulo: "Tarefas" },
  { id: "gargalos", rotulo: "Gargalos" },
];
const RESULTADOS: Resultado[] = ["ok", "falha", "inconclusivo", "bloqueado", "cancelado", "info", "em_andamento"];

export default function App() {
  const [documento, setDocumento] = useState<DocumentoEventos | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [coleta, setColeta] = useState<{ rodando: boolean; saida?: string; falhou?: boolean }>({ rodando: false });
  const [comSimulacoes, setComSimulacoes] = useState(false);
  const [aba, setAba] = useState<Aba>("processo");
  const [metrica, setMetrica] = useState<Metrica>("eventos");
  const [tarefaChave, setTarefaChave] = useState<string | null>(null);
  const [eventoId, setEventoId] = useState<string | null>(null);
  const [celula, setCelula] = useState<{ fase: string; tipo: TipoParticipante } | null>(null);

  const carregar = useCallback(async () => {
    try {
      const resposta = await fetch("/eventos.json", { cache: "no-store" });
      if (!resposta.ok) throw new Error(`eventos.json respondeu ${resposta.status}`);
      setDocumento((await resposta.json()) as DocumentoEventos);
      setErro(null);
    } catch (e) {
      setErro(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  const coletar = async () => {
    setColeta({ rodando: true });
    try {
      const resposta = await fetch("/acoes/coletar", { method: "POST" });
      const corpo = (await resposta.json()) as { codigo?: number; saida?: string; erro?: string };
      const falhou = !resposta.ok || corpo.codigo !== 0;
      setColeta({ rodando: false, saida: corpo.saida ?? corpo.erro, falhou });
      if (!falhou) await carregar();
    } catch (e) {
      setColeta({ rodando: false, saida: e instanceof Error ? e.message : String(e), falhou: true });
    }
  };

  const analises = useMemo(() => {
    if (!documento) return [];
    // Simulações e disparos manuais de finalidade desconhecida só entram quando ligados.
    const eventos = documento.eventos.filter((e) => comSimulacoes || (!e.simulacao && e.tarefa.tipo !== "disparo"));
    const agora = Object.fromEntries(
      Object.entries(documento.fontes).map(([origem, fonte]) => [origem, Date.parse(fonte!.agora)]),
    );
    return analisarTodas(eventos, ORDEM_FASE, agora);
  }, [documento, comSimulacoes]);

  const agregado = useMemo(() => agregar(analises), [analises]);
  const tarefa = analises.find((t) => chaveTarefa(t) === tarefaChave) ?? null;
  const passo = tarefa?.passos.find((p) => p.evento.id === eventoId) ?? null;

  const abrirTarefa = (chave: string, evento: string | null = null) => {
    setTarefaChave(chave);
    setEventoId(evento);
    setAba("tarefas");
  };

  const painel =
    aba === "processo" && celula ? (
      <DetalheCelula
        fase={celula.fase}
        tipo={celula.tipo}
        celula={agregado.celulas[chaveCelula(celula.fase, celula.tipo)]}
        onTarefa={(t, id) => abrirTarefa(chaveTarefa(t), id)}
        onFechar={() => setCelula(null)}
      />
    ) : aba === "tarefas" && tarefa && passo ? (
      <DetalheEvento tarefa={tarefa} passo={passo} onFechar={() => setEventoId(null)} />
    ) : null;

  const avisos = documento
    ? Object.entries(documento.fontes).flatMap(([origem, f]) => (f?.avisos ?? []).map((a) => `${origem}: ${a}`))
    : [];

  return (
    <div className="app">
      <header className="topo">
        <div className="marca-app">
          <span className="logo" aria-hidden="true">◎</span>
          <div>
            <h1>Observatório da esteira</h1>
            <span className="sub">
              {PROCESSO.titulo} · processo {PROCESSO.versao}
              {documento && <> · dados de {dataHora(Date.parse(documento.gerado_em))}</>}
            </span>
          </div>
        </div>
        <nav className="abas" aria-label="Visões">
          {ABAS.map((a) => (
            <button key={a.id} type="button" className={aba === a.id ? "ativo" : ""} onClick={() => setAba(a.id)}>
              {a.rotulo}
            </button>
          ))}
        </nav>
        <div className="fontes">
          {documento && (
            <span className="fonte-real">
              {Object.entries(documento.fontes)
                .map(([origem, f]) => `${origem} ${f!.eventos}${f!.desatualizada ? " (desatualizado)" : ""}`)
                .join(" · ")}{" "}
              eventos
            </span>
          )}
          <label className={comSimulacoes ? "ligado" : ""}>
            <input type="checkbox" checked={comSimulacoes} onChange={(e) => setComSimulacoes(e.target.checked)} />
            Incluir simulações e disparos manuais
          </label>
          <button type="button" className="botao-coletar" onClick={() => void coletar()} disabled={coleta.rodando}>
            {coleta.rodando ? "Coletando…" : "↻ Atualizar dados"}
          </button>
        </div>
      </header>

      {(coleta.falhou || avisos.length > 0) && (
        <div className={`faixa-aviso ${coleta.falhou ? "erro" : ""}`}>
          {coleta.falhou ? <pre>{coleta.saida}</pre> : avisos.map((a) => <div key={a}>{a}</div>)}
        </div>
      )}

      {erro && !documento ? (
        <div className="sem-dados">
          <h2>Ainda não há dados coletados</h2>
          <p>O coletor grava <code>observatorio/dados/eventos.json</code> com os eventos reais (hoje, as execuções da esteira no GitHub).</p>
          <button type="button" className="botao-coletar" onClick={() => void coletar()} disabled={coleta.rodando}>
            {coleta.rodando ? "Coletando…" : "Coletar agora"}
          </button>
          <p className="suave">Detalhe: {erro}</p>
        </div>
      ) : (
        <main className={`corpo ${painel ? "com-painel" : ""}`}>
          <div className="visao">
            {aba === "processo" && (
              <>
                <div className="barra-visao">
                  <p className="suave">
                    Cada célula é o papel do participante na fase; clique para ver o que aconteceu ali. Só dados reais: o GitHub cobre do PR
                    ao CI pós-merge, e os jobs da esteira publicam os próprios eventos (hoje, o analista do card).
                  </p>
                  <label className="seletor">
                    Calor:
                    <select value={metrica} onChange={(e) => setMetrica(e.target.value as Metrica)}>
                      {(Object.keys(ROTULO_METRICA) as Metrica[]).map((m) => (
                        <option key={m} value={m}>{ROTULO_METRICA[m]}</option>
                      ))}
                    </select>
                  </label>
                </div>
                <MapaProcesso
                  agregado={agregado}
                  metrica={metrica}
                  celulaSelecionada={celula}
                  onCelula={(fase, tipo) => setCelula({ fase, tipo })}
                />
                <div className="rodape-processo">
                  <section className="bloco">
                    <h3>Princípios</h3>
                    <ul>{PROCESSO.principios.map((p) => <li key={p}>{p}</li>)}</ul>
                  </section>
                  <section className="bloco">
                    <h3>Onde nunca há agente</h3>
                    <div className="etiquetas">{PROCESSO.nunca_agente.map((n) => <span key={n} className="etiqueta">{n}</span>)}</div>
                  </section>
                  <section className="bloco">
                    <h3>As três aprovações humanas</h3>
                    <table className="tabela">
                      <thead><tr><th>Aprovação</th><th>Hoje</th><th>Como sai</th></tr></thead>
                      <tbody>
                        {PROCESSO.aprovacoes_humanas.map((a) => (
                          <tr key={a.nome}><td>{a.nome}</td><td>{a.hoje}</td><td>{a.como_sai}</td></tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                </div>
              </>
            )}
            {aba === "tarefas" && (
              <Tarefas
                analises={analises}
                agregado={agregado}
                selecionada={tarefa}
                eventoSelecionado={eventoId}
                onTarefa={(chave) => {
                  setTarefaChave(chave);
                  setEventoId(null);
                }}
                onEvento={setEventoId}
              />
            )}
            {aba === "gargalos" && <Gargalos analises={analises} agregado={agregado} onTarefa={(chave) => abrirTarefa(chave)} />}
          </div>
          {painel && <aside className="painel">{painel}</aside>}
        </main>
      )}

      <footer className="legenda">
        {RESULTADOS.map((r) => (
          <span key={r}><span className={`ponto r-${r}`} /> {ROTULO_RESULTADO[r]}</span>
        ))}
      </footer>
    </div>
  );
}
