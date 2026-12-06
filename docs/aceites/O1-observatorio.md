# Aceite O1 — Observatório da esteira

> Contrato de entrada da fatia O1. Revisão 1 (2026-11-30). Ferramenta local de desenvolvimento, sem efeito na esteira: mostra o processo do card à produção como diagrama interativo e o que cada participante fez em cada tarefa, para achar gargalos, falhas e retrabalho.

## Objetivo

Ver, num só lugar, o processo desenhado (fases × participantes) e o que de fato aconteceu em cada tarefa, a partir de eventos reais num contrato único. Sem dados inventados: hoje a fonte é a esteira do laboratório no GitHub; Linear, bots e agentes entram como fontes novas no mesmo contrato.

## Critérios

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| O1 | Definição do processo versionada (`observatorio/processo/processo.json`) | Abrir a visão "Processo" | Grade com as 11 fases nas colunas, na ordem do processo, e os 5 participantes (humano, bot, agente, teste, regra) nas linhas. Cada célula mostra o papel definido ou fica vazia. A fase rígida é marcada. Clicar numa célula mostra o detalhe do papel e os eventos daquela célula nos dados filtrados. |
| O2 | Evento fora do contrato v1: campo obrigatório ausente, fase ou participante desconhecido, resultado fora da lista, data sem fuso, fim antes do início, fim ausente sem estar em andamento, ou id repetido | Coletar | O coletor recusa, informa o motivo e não grava o arquivo de eventos. |
| O4 | Execuções do workflow `esteira` no repositório do laboratório | Coletar | Cada job vira um evento na fase e no participante da tabela de mapeamento abaixo. O resultado vem do check correspondente na decisão quando existe, senão da conclusão do job. A decisão vira evento da regra "política de avanço", com o motivo. Execução de PR liga-se ao PR pelo `pr` da decisão, depois pelos PRs associados pela API e, por último, pela branch (só PR único, aberto naquele momento, do mesmo repositório de origem conhecido); sem vínculo, a tarefa é a própria execução. Push na `main` liga-se, entre os PRs mesclados na `main`, pelo SHA do merge ou pelo "(#N)", e vai para a fase Integra; sem vínculo seguro, fica sem PR. Disparo manual vira simulação só quando a decisão diz qual; sem isso, fica fora do recorte padrão, como as simulações. Job na fila não vira evento. Sem `decisao.json`, o job `decisao` é só informação (decisão desconhecida) e os demais usam a conclusão do job; a coleta segue. Falha de acesso ao GitHub mantém a última coleta dele, marcada como desatualizada. |
| O5 | Uma tarefa | Selecioná-la | Eventos numerados na ordem, cada um na célula fase × participante; o caminho liga os eventos em ordem e destaca o retrabalho. Linha do tempo por participante com atividade e espera, em escala de tempo real ou sequencial. O detalhe de cada evento mostra ação, resultado, motivo, duração, espera antes dele, quem a tarefa aguarda e links de evidência. |
| O6 | Conjunto de referência com valores calculados à mão | Calcular as métricas | Espera, tempo ativo, retrabalho, estado, lead time, mediana e p90 batem com o cálculo manual, pelas definições abaixo. |
| O7 | Dados filtrados por fonte | Abrir a visão "Gargalos" | Por fase: mediana e p90 de tempo ativo e de espera por tarefa. Por participante: volume, falhas, inconclusivos, bloqueios, tempo ativo e espera atribuída. Motivos mais frequentes de falha, inconclusivo e bloqueio. Retrabalho de → para. Tarefas paradas agora, com tempo parado e quem aguardam. Avaliação dos agentes (útil × não útil). |
| O8 | Uma métrica escolhida | Ligar o calor no mapa | Cada célula colorida pela métrica sobre os dados filtrados, com o valor visível. |
| O9 | Uma tarefa selecionada | Reproduzir | O caminho avança evento a evento, automaticamente ou passo a passo. |
| O10 | Uso local | Iniciar e coletar | Servidor só em `127.0.0.1`. A coleta usa o `gh` já autenticado, só leitura. Nenhum segredo é lido ou gravado. Dados gerados ficam fora do Git. |
| O11 | Evento de uma chamada ao modelo (analista do card, agente do PR, verificador), com `custo`: modelo, tokens de entrada e de saída, a estimativa em dólares (`usd`) e, quando ela não sai, o motivo (`sem_preco`: sem resposta, fallback, recusa ou modelo sem preço) | Coletar e abrir | O coletor recusa `custo` fora desse formato ou em evento que não é de agente. Erro ou tempo esgotado conta como chamada, com tokens e custo desconhecidos. O detalhe do evento mostra o custo daquela chamada; a tarefa, a soma; os gargalos, o total do recorte, a média por tarefa com IA, o custo por agente (chamadas, total, por chamada, tokens) e por fase. Só custo de IA: minutos do GitHub Actions não entram. Soma com chamada sem estimativa aparece marcada com "+"; sem nenhum preço conhecido, "sem estimativa"; a média por tarefa usa só as tarefas com custo completo. |

## Definições (oráculo do O6)

- **Ordem dos eventos de uma tarefa:** início; depois fim; depois id.
- **Espera antes de um evento:** início do evento − maior fim entre os eventos anteriores da tarefa, quando positivo; zero no primeiro evento. Fim ausente (em andamento) conta como "agora". Conta na fase do evento. Tem dono só quando o evento que terminou por último antes dela registra em `aguarda` quem a tarefa esperava; senão fica "sem dono".
- **Espera corrente:** numa tarefa parada ou aberta, de seu maior fim até "agora", com o dono do `aguarda` do último evento.
- **Tempo ativo de uma fase numa tarefa:** duração da união dos intervalos dos eventos da tarefa naquela fase (sobreposição conta uma vez).
- **Retrabalho:** par de eventos consecutivos em que a fase do segundo vem antes da fase do primeiro na ordem do processo e o segundo começa depois do fim do primeiro (eventos em paralelo não contam). A fase contínua não entra.
- **Nova execução:** primeira aparição de uma execução ou tentativa do CI depois da primeira. Troca de execução (inclusive volta a uma já vista) nunca é retrabalho.
- **Estado da tarefa**, nesta ordem:
  1. *simulação*: algum evento é simulação da esteira;
  2. *entregue*, *integrada* ou *descartada*: o último fechamento explícito (`fecha_tarefa`) registrado, mesmo com eventos depois dele;
  3. *em andamento*: algum evento está em andamento;
  4. *parada*: o evento que terminou por último teve falha, inconclusivo, bloqueado ou cancelado, ou indica quem a tarefa aguarda;
  5. *aberta*: nenhum dos anteriores (por exemplo, PR aberto com o CI verde).
- **Lead time:** do primeiro início ao maior fim; para tarefa aberta, parada ou em andamento, até "agora". **Tempo ocioso:** lead time menos a união dos intervalos de todos os eventos.
- **Mediana e p90:** por posição mais próxima (nearest-rank), sobre os valores por tarefa das tarefas que têm eventos na fase.
- **Taxa de um resultado:** eventos com o resultado ÷ eventos com resultado definitivo (ok, falha, inconclusivo, bloqueado).
- **"Agora":** o momento da coleta da fonte.

## Mapeamento da esteira real (O4)

| Job | Fase | Participante |
|---|---|---|
| `candidata` | Valida | bot "candidata" |
| `backend` | Valida | teste "backend" |
| `frontend` | Valida | teste "frontend" |
| `verificacao` | Verifica | teste "verificação" |
| `decisao` | Verifica | regra "política de avanço" (resultado e motivo da decisão) |
| outro | Valida | bot com o nome do job |
| PR aberto | Implementa | humano "autor do PR" |
| PR mesclado (`merged_at`) | Integra | bot "GitHub", fecha a tarefa como integrada |
| Qualquer job de push na `main` (ligado ao PR pelo SHA do merge) | Integra | o mesmo participante, prefixo "CI pós-merge" |

## Fora do escopo

- Escrita em qualquer fonte (GitHub, Linear): o observatório só lê.
- Fonte Linear e eventos emitidos pelos próprios agentes: entram quando existirem, no mesmo contrato.
- Execução no CI: os testes do observatório rodam localmente nesta fatia.
