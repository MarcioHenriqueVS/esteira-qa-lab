// Painel lateral: detalhe de um evento (O5) ou de uma célula do mapa (O1).
import { dataHora, dolares, duracao, milhares, MOTIVO_SEM_PRECO, ROTULO_ESTADO, ROTULO_RESULTADO } from "../formato";
import type { AnaliseTarefa, Celula, Passo } from "../metricas";
import { FASES, NOME_FASE, NOME_PARTICIPANTE, papel } from "../processo";
import type { TipoParticipante } from "../tipos";

export function DetalheEvento({ tarefa, passo, onFechar }: { tarefa: AnaliseTarefa; passo: Passo; onFechar: () => void }) {
  const e = passo.evento;
  const p = e.participante;
  return (
    <div className="detalhe">
      <div className="detalhe-topo">
        <span className="sobretitulo">Passo {passo.indice + 1} de {tarefa.passos.length} · {tarefa.id}</span>
        <button type="button" className="fechar" onClick={onFechar} aria-label="Fechar">×</button>
      </div>
      <h3>{e.acao}</h3>
      <div className="selos">
        <span className={`selo r-${e.resultado}`}>{ROTULO_RESULTADO[e.resultado]}</span>
        <span className="selo neutro">{NOME_FASE[e.fase]}</span>
        <span className={`selo p-${p.tipo}`}>{NOME_PARTICIPANTE[p.tipo]}</span>
        {passo.retrabalho && <span className="selo r-falha">retrabalho</span>}
        {e.simulacao && <span className="selo neutro">simulação da esteira</span>}
      </div>
      <dl className="campos">
        <dt>Quem</dt>
        <dd>{p.nome}{p.modo ? ` (${p.modo})` : ""}</dd>
        <dt>Início</dt>
        <dd>{dataHora(passo.inicio)}</dd>
        <dt>Fim</dt>
        <dd>{e.fim ? dataHora(passo.fim) : "em andamento"}</dd>
        <dt>Duração</dt>
        <dd>{duracao(passo.fim - passo.inicio)}</dd>
        <dt>Espera antes</dt>
        <dd>
          {passo.esperaAntes
            ? `${duracao(passo.esperaAntes)}${passo.dono ? `, aguardando ${passo.dono.nome}` : ", sem dono registrado"}`
            : "—"}
        </dd>
        {passo.novaExecucao && (<><dt>CI</dt><dd>começa uma nova execução ou tentativa</dd></>)}
        {e.motivo && (<><dt>Motivo</dt><dd>{e.motivo}</dd></>)}
        {e.aguarda && (<><dt>Aguarda</dt><dd>{NOME_PARTICIPANTE[e.aguarda.tipo]}: {e.aguarda.nome}</dd></>)}
        {e.avaliacao && (<><dt>Avaliação</dt><dd>{e.avaliacao === "util" ? "útil" : "não útil"}</dd></>)}
        {e.custo && (
          <>
            <dt>Custo de IA</dt>
            <dd>
              {e.custo.usd === null || e.custo.sem_preco ? `sem estimativa: ${MOTIVO_SEM_PRECO[e.custo.sem_preco ?? "modelo-sem-preco"]}` : dolares(e.custo.usd)}
              <span className="suave">
                {" · "}{e.custo.modelo}
                {e.custo.tokens_entrada !== null && e.custo.tokens_saida !== null
                  ? ` · ${milhares(e.custo.tokens_entrada)} tokens de entrada, ${milhares(e.custo.tokens_saida)} de saída`
                  : ""}
              </span>
            </dd>
          </>
        )}
        {e.ref?.sha && (<><dt>Versão</dt><dd className="mono">{e.ref.sha.slice(0, 12)}</dd></>)}
        {e.ref?.execucao && (<><dt>Execução</dt><dd className="mono">{e.ref.execucao} · tentativa {e.ref.tentativa}</dd></>)}
      </dl>
      {(e.evidencias?.length ?? 0) > 0 && (
        <div className="evidencias">
          <h4>Evidências</h4>
          <ul>
            {e.evidencias!.map((ev) => (
              <li key={ev.url}>
                <a href={ev.url} target="_blank" rel="noopener noreferrer">{ev.rotulo} ↗</a>
              </li>
            ))}
          </ul>
        </div>
      )}
      <PapelDaCelula fase={e.fase} tipo={p.tipo} />
    </div>
  );
}

function PapelDaCelula({ fase, tipo }: { fase: string; tipo: TipoParticipante }) {
  const definicao = papel(fase, tipo);
  return (
    <div className="papel-desenhado">
      <h4>No processo desenhado</h4>
      <p>{definicao ? definicao.texto : "O processo não prevê este participante nesta fase."}</p>
      {definicao?.detalhe && <p className="suave">{definicao.detalhe}</p>}
      {definicao?.standby && <p className="aviso-standby">Em standby: só entra se houver necessidade.</p>}
      {definicao?.em_espera && <p className="aviso-standby">Em standby: {definicao.em_espera}.</p>}
    </div>
  );
}

interface DetalheCelulaProps {
  fase: string;
  tipo: TipoParticipante;
  celula?: Celula;
  onTarefa: (tarefa: AnaliseTarefa, eventoId: string) => void;
  onFechar: () => void;
}

export function DetalheCelula({ fase, tipo, celula, onTarefa, onFechar }: DetalheCelulaProps) {
  const definicao = FASES.find((f) => f.id === fase)!;
  const porTarefa = new Map<string, { tarefa: AnaliseTarefa; passos: Passo[] }>();
  for (const { tarefa, passo } of celula?.passos ?? []) {
    const chave = `${tarefa.origem}|${tarefa.id}`;
    const item = porTarefa.get(chave) ?? { tarefa, passos: [] };
    item.passos.push(passo);
    porTarefa.set(chave, item);
  }
  return (
    <div className="detalhe">
      <div className="detalhe-topo">
        <span className="sobretitulo">{definicao.ordem <= 10 ? `Fase ${definicao.ordem}` : "Contínuo"} · {definicao.estado_linear}</span>
        <button type="button" className="fechar" onClick={onFechar} aria-label="Fechar">×</button>
      </div>
      <h3>{definicao.nome} · {NOME_PARTICIPANTE[tipo]}</h3>
      <p className="suave">{definicao.resumo}</p>
      {definicao.standby && <p className="aviso-standby">Fase em standby. {definicao.nota}</p>}
      <PapelDaCelula fase={fase} tipo={tipo} />
      <div className="numeros">
        <div><strong>{celula?.eventos ?? 0}</strong><span>eventos</span></div>
        <div><strong>{duracao(celula?.ativo ?? 0)}</strong><span>trabalho</span></div>
        <div><strong>{duracao(celula?.espera ?? 0)}</strong><span>espera atribuída</span></div>
        <div><strong>{celula?.problemas ?? 0}</strong><span>problemas</span></div>
      </div>
      {porTarefa.size > 0 && (
        <div className="lista-celula">
          <h4>O que aconteceu aqui</h4>
          {[...porTarefa.values()].map(({ tarefa, passos }) => (
            <div key={`${tarefa.origem}|${tarefa.id}`} className="item-celula">
              <div className="item-celula-titulo">
                <span className="mono">{tarefa.id}</span> {tarefa.titulo}
                <span className={`selo e-${tarefa.estado}`}>{ROTULO_ESTADO[tarefa.estado]}</span>
              </div>
              {passos.map((p) => (
                <button key={p.evento.id} type="button" className="linha-evento" onClick={() => onTarefa(tarefa, p.evento.id)}>
                  <span className={`ponto r-${p.evento.resultado}`} />
                  <span className="linha-evento-texto">{p.indice + 1}. {p.evento.acao}</span>
                  <span className="suave">{duracao(p.fim - p.inicio)}{p.esperaAntes ? ` · espera ${duracao(p.esperaAntes)}` : ""}</span>
                </button>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
