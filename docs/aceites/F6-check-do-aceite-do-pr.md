# Aceite F6 — Check do aceite do PR

> Contrato de entrada da primeira fatia da fase 6. Revisão 1 (2026-12-05). Desenho na decisão 0009.

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| A1 | Teste com `@pytest.mark.criterio("LAB-12", "C1")`, ou com o prefixo `[LAB-12 C1]` no título (Vitest, Playwright) | Execução do `esteira` | O `resultado-<job>.json` traz a citação, com o estado do teste, e `formato_evidencia = 2`. |
| A2 | Relatório de coletor antigo, ausente ou ilegível, ou com citação fora do formato | Registrar o resultado do job | `citacoes` fica nulo e `formato_evidencia = 1`; não vira lista vazia. |
| A2b | Teste que cita um critério e é marcado para falhar (`xfail`, `test.fails`, `test.fail`) | Execução do `esteira` | A citação sai com o estado "outro": não conta como teste aprovado. |
| A3 | PR do próprio repositório, branch `LAB-<n>-…`, card com aceite confirmado, esteira aprovada, cada critério com um teste que o cita e passou | `aceite-do-pr` | Resultado aprovado; status `aceite` de sucesso no SHA do PR. |
| A4 | O mesmo, com um critério sem teste aprovado que o cite | `aceite-do-pr` | Resultado reprovado, com o ID do critério. |
| A5 | PR sem card (branch fora da convenção), card sem registro do porteiro, com registro não confirmado, com o aceite alterado depois da confirmação, incompleto ou fora de andamento | `aceite-do-pr` | Resultado inconclusivo, com o motivo, e status `aceite` de erro. |
| A6 | Evidência ausente, de outra versão, execução ou tentativa, sem citações ou com citação malformada, execução sem sucesso, decisão ou resultado obrigatório não aprovado, ou decisão de simulação | `aceite-do-pr` | Resultado inconclusivo, mesmo que haja critério sem teste. |
| A7 | Execução que já não é a oficial mais recente, tentativa superada, PR que avançou ou fechou, na conferência ou entre ela e a publicação | `aceite-do-pr` | Resultado inconclusivo e nenhum status publicado. |
| A8 | Execução de outro workflow ou de outro repositório, PR de fork, indeterminado ou para outro destino, pedido manual que não bate com a execução | `aceite-do-pr` | Nenhum status publicado em SHA nenhum; nenhuma leitura do Linear. |
| A9 | Política com `[aceite] modo = "observacao"` | `mesclar.sh` | Mostra o último status `aceite` do SHA e não bloqueia. |
| A10 | Política com `[aceite] modo = "obrigatorio"` | `mesclar.sh` | Dispara o validador, espera aquela execução e só mescla com o resultado aprovado para o PR, o SHA, a execução e a tentativa da esteira, e a versão da política, e com o PR, a `main` e a execução oficial inalterados. |
| A11 | Política sem `[aceite] modo`, ou com valor desconhecido | `mesclar.sh` | Merge recusado. |

A1, A2 e a lógica de A3 a A8 são cobertos por `esteira/tests/test_aceite_pr.py`, com dados de API e de Linear falsos. A3, A4, A7 e A10 são provados na `main`, num PR de card, com o modo em observação (sequência da decisão 0009).
