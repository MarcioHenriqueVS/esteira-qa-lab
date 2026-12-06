# Aceite F5 — Implementação

> Contrato de entrada da fase 5 do processo. Revisão 1 (2026-12-05). Desenho na decisão 0008.

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| I1 | Repositório com esta fase | Abrir um PR | A descrição nasce do modelo, pedindo o card, a tabela critério → teste e o que ficou sem cobertura. |
| I2 | Teste do backend com `@pytest.mark.criterio("LAB-12", "C1")` | Rodar o pytest | O marcador é reconhecido, sem aviso de marcador desconhecido. |
| I3 | PR do próprio repositório, de uma branch `LAB-<n>-descricao-curta` | Coletar no observatório | Os eventos do PR e das execuções dele levam o número do PR e o card. Branch fora da convenção, ou de outro repositório, leva só o PR. |
| I4 | Execução do CI na `main` depois do merge | Coletar | Entra no PR e leva o card só quando o SHA do merge confere; achada só pelo "(#N)" do commit, fica na tarefa do push, com o número do PR como referência. |
| I7 | Execução vinda de um fork, com a mesma branch ou com o número de um PR interno na decisão | Coletar | Fica como execução separada, sem PR nem card. |
| I5 | Eventos de um card vindos da esteira e eventos de um PR com esse card | Abrir a visão de tarefas | Uma tarefa só, com o identificador, o título e o link do card, e os eventos das duas fontes em ordem. O merge do PR não encerra a tarefa. |
| I6 | PR com card nos eventos, sem nenhum evento desse card vindo da esteira | Abrir a visão de tarefas | O PR aparece como tarefa própria, encerrada pelo merge ou pelo fechamento. |

I3, I4 e I7 são cobertos por `observatorio/tests/test_github.py`; I5 e I6, por `observatorio/web/src/metricas.test.ts`. I1 e I2 são conferidos no primeiro PR de um card.
