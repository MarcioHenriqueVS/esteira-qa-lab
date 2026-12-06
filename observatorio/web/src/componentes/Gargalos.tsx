// Gargalos: onde as tarefas esperam, falham e voltam (O7).
import { dolares, duracao, porcento, ROTULO_ESTADO, ROTULO_RESULTADO, textoCusto, textoTokens } from "../formato";
import { ESTADOS_FECHADOS, estatistica, TIPOS, type Agregado, type AnaliseTarefa } from "../metricas";
import { FASES, NOME_FASE, NOME_PARTICIPANTE } from "../processo";
import type { Resultado } from "../tipos";
import { chaveTarefa } from "./Tarefas";

interface Props {
  analises: AnaliseTarefa[];
  agregado: Agregado;
  onTarefa: (chave: string) => void;
}

export function Gargalos({ analises, agregado, onTarefa }: Props) {
  // Mesmo recorte das tabelas (simulações só quando ligadas no topo); rotinas contínuas fora dos KPIs de tarefa.
  const tarefas = analises.filter((t) => t.tipo !== "continuo");
  const fechadas = tarefas.filter((t) => ESTADOS_FECHADOS.includes(t.estado));
  const leadTime = estatistica(fechadas.map((t) => t.leadTime));
  const ocioso = tarefas.reduce((s, t) => s + t.ocioso, 0);
  const total = tarefas.reduce((s, t) => s + t.leadTime, 0);
  const fases = FASES.filter((f) => agregado.porFase[f.id]);
  const maiorFase = Math.max(
    1,
    ...fases.filter((f) => f.id !== "continuo").map((f) => agregado.porFase[f.id].ativo.mediana + agregado.porFase[f.id].espera.mediana),
  );
  const maiorEspera = Math.max(1, agregado.esperaSemDono, ...TIPOS.map((t) => agregado.porParticipante[t].espera));
  const porId = new Map(analises.map((t) => [t.id, t]));
  // A média só usa tarefas com o custo completo: nenhuma chamada sem estimativa.
  const completas = tarefas.filter((t) => t.custoIa.chamadas > 0 && t.custoIa.semEstimativa === 0);
  const mediaCompletas = completas.length ? completas.reduce((s, t) => s + t.custoIa.usd, 0) / completas.length : 0;
  const fasesComCusto = FASES.filter((f) => agregado.custoPorFase[f.id]);
  const irPara = (id: string) => {
    const t = porId.get(id);
    if (t) onTarefa(chaveTarefa(t));
  };

  return (
    <div className="gargalos">
      <div className="kpis">
        <div className="kpi"><strong>{tarefas.length}</strong><span>tarefas no recorte</span></div>
        <div className="kpi"><strong>{fechadas.length}</strong><span>entregues, integradas ou descartadas</span></div>
        <div className="kpi alerta"><strong>{agregado.abertas.length}</strong><span>abertas agora</span></div>
        <div className="kpi"><strong>{duracao(leadTime.mediana)}</strong><span>lead time mediano das fechadas (p90 {duracao(leadTime.p90)})</span></div>
        <div className="kpi"><strong>{porcento(ocioso, total)}</strong><span>do lead time sem nenhuma atividade</span></div>
        <div className="kpi">
          <strong>{agregado.custoIa.chamadas ? textoCusto(agregado.custoIa) : dolares(0)}</strong>
          <span>
            de IA em {agregado.custoIa.chamadas} chamada(s) ao modelo
            {completas.length ? `; ${dolares(mediaCompletas)} por tarefa com custo completo (${completas.length})` : ""}
          </span>
        </div>
      </div>

      <section className="bloco">
        <h3>Tempo por fase</h3>
        <p className="suave">Mediana por tarefa de trabalho e de espera em cada fase, p90 entre parênteses. A espera conta na fase para onde a tarefa ia, inclusive a espera em curso.</p>
        <table className="tabela">
          <thead>
            <tr><th>Fase</th><th className="coluna-barra">Trabalho × espera (medianas)</th><th>Trabalho</th><th>Espera</th><th>OK</th><th>Problemas</th><th>Tarefas</th></tr>
          </thead>
          <tbody>
            {fases.map((f) => {
              const s = agregado.porFase[f.id];
              return (
                <tr key={f.id}>
                  <td>{f.id === "continuo" ? "∞" : f.ordem}. {f.nome}</td>
                  <td className="coluna-barra">
                    <div className="barra-dupla">
                      <span className="parte-ativo" style={{ width: `${Math.min(100, (100 * s.ativo.mediana) / maiorFase)}%` }} />
                      <span className="parte-espera" style={{ width: `${Math.min(100, (100 * s.espera.mediana) / maiorFase)}%` }} />
                    </div>
                  </td>
                  <td>{duracao(s.ativo.mediana)} <span className="suave">({duracao(s.ativo.p90)})</span></td>
                  <td>{duracao(s.espera.mediana)} <span className="suave">({duracao(s.espera.p90)})</span></td>
                  <td className="texto-ok">{s.ok || "—"}</td>
                  <td className={s.problemas ? "texto-alerta" : ""}>{s.problemas || "—"}</td>
                  <td>{s.ativo.n}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <div className="legenda-barras"><span className="parte-ativo" /> trabalho <span className="parte-espera" /> espera</div>
      </section>

      <div className="duas-colunas">
        <section className="bloco">
          <h3>Abertas agora</h3>
          {agregado.abertas.length === 0 ? (
            <p className="suave">Nenhuma tarefa parada ou em andamento.</p>
          ) : (
            <ul className="lista-simples">
              {agregado.abertas.map((t) => {
                const desde = t.paradaDesde ?? t.passos[t.passos.length - 1].inicio;
                return (
                  <li key={chaveTarefa(t)}>
                    <button type="button" className="linha-clicavel" onClick={() => onTarefa(chaveTarefa(t))}>
                      <span><span className="mono">{t.id}</span> {t.titulo}</span>
                      <span className="meta-direita">
                        <span className={`selo e-${t.estado}`}>{ROTULO_ESTADO[t.estado]}</span>
                        <strong>{duracao(t.agora - desde)}</strong>
                        <span className="suave">
                          {t.aguarda ? `aguarda ${t.aguarda.nome}` : `sem dono · ${NOME_FASE[t.faseAtual]}`}
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="bloco">
          <h3>Retrabalho</h3>
          <p className="suave">Volta a uma fase anterior depois de terminada a etapa. Novas execuções do CI ficam à parte, abaixo.</p>
          {agregado.retrabalho.length === 0 ? (
            <p className="suave">Nenhuma volta a fase anterior.</p>
          ) : (
            <ul className="lista-simples">
              {agregado.retrabalho.map((r) => (
                <li key={`${r.de}|${r.para}`} className="linha-retrabalho">
                  <span>{NOME_FASE[r.de]} <span className="seta-texto">→</span> {NOME_FASE[r.para]}</span>
                  <span className="meta-direita">
                    <strong>{r.quantidade}×</strong>
                    {r.tarefas.map((id) => (
                      <button key={id} type="button" className="mini" onClick={() => irPara(id)}>{id}</button>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {agregado.reexecucoes.length > 0 && (
            <>
              <h4 className="subtitulo">Novas execuções do CI</h4>
              <ul className="lista-simples">
                {agregado.reexecucoes.map((r) => (
                  <li key={chaveTarefa(r.tarefa)} className="linha-retrabalho">
                    <span><span className="mono">{r.tarefa.id}</span> {r.tarefa.titulo}</span>
                    <span className="meta-direita">
                      <strong>+{r.quantidade}</strong>
                      <button type="button" className="mini" onClick={() => onTarefa(chaveTarefa(r.tarefa))}>ver</button>
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      </div>

      <section className="bloco">
        <h3>Participantes</h3>
        <p className="suave">A espera só tem dono quando o dado diz quem a tarefa aguardava; o resto aparece como "sem dono".</p>
        <table className="tabela">
          <thead>
            <tr>
              <th>Participante</th><th>Eventos</th><th>Falhas</th><th>Inconclusivos</th><th>Bloqueios</th>
              <th>Taxa de problema</th><th>Trabalho</th><th className="coluna-barra">Espera por ele</th>
            </tr>
          </thead>
          <tbody>
            {TIPOS.map((tipo) => {
              const c = agregado.porParticipante[tipo];
              return (
                <tr key={tipo}>
                  <td><span className={`marca-inline p-${tipo}`} />{NOME_PARTICIPANTE[tipo]}</td>
                  <td>{c.eventos}</td>
                  <td>{c.falhas || "—"}</td>
                  <td>{c.inconclusivos || "—"}</td>
                  <td>{c.bloqueios || "—"}</td>
                  <td>{porcento(c.falhas + c.inconclusivos + c.bloqueios, c.definitivos)}</td>
                  <td>{duracao(c.ativo)}</td>
                  <td className="coluna-barra">
                    <div className="barra-simples"><span style={{ width: `${(100 * c.espera) / maiorEspera}%` }} /></div>
                    <span className="valor-barra">{duracao(c.espera)}</span>
                  </td>
                </tr>
              );
            })}
            <tr>
              <td className="suave">Sem dono</td>
              <td colSpan={6} className="suave">espera sem registro de quem era aguardado</td>
              <td className="coluna-barra">
                <div className="barra-simples"><span style={{ width: `${(100 * agregado.esperaSemDono) / maiorEspera}%` }} /></div>
                <span className="valor-barra">{duracao(agregado.esperaSemDono)}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <div className="duas-colunas">
        <section className="bloco">
          <h3>Motivos de falha, inconclusivo e bloqueio</h3>
          {agregado.motivos.length === 0 ? (
            <p className="suave">Nenhum motivo registrado.</p>
          ) : (
            <ul className="lista-simples">
              {agregado.motivos.map((m) => (
                <li key={`${m.resultado}|${m.motivo}`} className="linha-motivo">
                  <span className={`selo r-${m.resultado}`}>{ROTULO_RESULTADO[m.resultado as Resultado]}</span>
                  <span className="texto-motivo">{m.motivo}</span>
                  <span className="meta-direita">
                    <strong>{m.quantidade}×</strong>
                    {m.tarefas.slice(0, 4).map((id) => (
                      <button key={id} type="button" className="mini" onClick={() => irPara(id)}>{id}</button>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="bloco">
          <h3>Agentes</h3>
          {agregado.agentes.length === 0 ? (
            <p className="suave">Nenhum agente nos dados filtrados.</p>
          ) : (
            <table className="tabela">
              <thead>
                <tr><th>Agente</th><th>Eventos</th><th>Útil</th><th>Não útil</th><th>Útil (%)</th><th>Chamadas</th><th>Custo de IA</th><th>Por chamada</th><th>Tokens (entrada / saída)</th></tr>
              </thead>
              <tbody>
                {agregado.agentes.map((a) => (
                  <tr key={a.nome}>
                    <td>{a.nome}</td>
                    <td>{a.eventos}</td>
                    <td>{a.util}</td>
                    <td className={a.naoUtil ? "texto-alerta" : ""}>{a.naoUtil}</td>
                    <td>{porcento(a.util, a.util + a.naoUtil)}</td>
                    <td>{a.custo.chamadas}</td>
                    <td>{textoCusto(a.custo)}</td>
                    <td>{a.custo.chamadas > a.custo.semEstimativa ? dolares(a.custo.usd / (a.custo.chamadas - a.custo.semEstimativa)) : "—"}</td>
                    <td>{textoTokens(a.custo)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="suave">
            Custo de IA: só as chamadas ao modelo, pela tabela de preços de cada agente; minutos do GitHub Actions não entram.
            "+" indica soma parcial: há chamadas sem estimativa (sem resposta, fallback, recusa ou modelo sem preço), que contam em chamadas mas não em dólares.
          </p>
          {fasesComCusto.length > 0 && (
            <p className="suave">
              Por fase: {fasesComCusto.map((f) => `${f.nome} ${textoCusto(agregado.custoPorFase[f.id])}`).join(" · ")}
            </p>
          )}
        </section>
      </div>
    </div>
  );
}
