# Aceite F7 — Verificador independente

> Contrato de entrada da fase 7. Revisão 1 (2026-12-05). Desenho na decisão 0012.

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| V1 | Card em "Ready to test", aceite confirmado, PR aberto único na branch do card, esteira aprovada no head | `verificador` (manual ou agenda) | O card é escolhido e a verificação é reservada no comentário único do card antes da chamada ao modelo. |
| V2 | Card fora da coluna, aceite não confirmado ou alterado, sem PR, mais de um PR, PR de fork, esteira sem decisão aprovada no head | `descobrir` | O card não é verificado; o log diz o código do motivo. |
| V3 | Mesma versão e mesmo aceite já reservados, ou cinco reservas no card | `descobrir` e `reservar` | Não há reserva nova. Pedir para repetir libera a mesma versão, dentro do teto. |
| V4 | Aceite confirmado | `roteirizar` | Um cenário por critério, ou o critério em "fora do navegador" com um motivo da lista. Roteiro fora do formato, grande demais, com título, descrição, critério de fora do aceite ou texto com formato de segredo é recusado. O roteiro vira artefato e o hash dele, saída do job. |
| V5 | Roteiro aceito | `executar` | Imagem do navegador construída antes da candidata e inalterada; preview e navegador numa rede interna com gateway isolado, sem saída, sem porta e sem acesso ao host; navegador sem privilégios; nenhum segredo no job. A API e o front servem o SHA da candidata, ou nada é executado. Erro do navegador nunca vira "falhou". |
| V6 | Asserção avaliada e não aprovada | Julgamento | O critério falha e o resultado é "reprovado". |
| V7 | Alvo não achado, ação que falha, login que não entra, preview sem prontidão, resultado ausente, inválido ou de outra execução | Julgamento | O critério fica "não verificado" e o resultado é "inconclusivo". Nunca reprovado. |
| V8 | Todos os critérios em cenários, e todas as asserções aprovadas | Julgamento | O resultado é "aprovado". Com algum critério fora do navegador, o resultado é "inconclusivo", e o relatório mostra os que passaram. |
| V9 | Card saiu da verificação, aceite mudou ou deixou de estar confirmado, PR avançou, ou a execução da esteira deixou de ser a vigente e aprovada | `reservar` e `publicar` | Na reserva, não há reserva; na publicação, a verificação é registrada como superada, sem relatório. |
| V10 | Outra execução reservou o card depois desta | `publicar` | Nada é publicado. |
| V12 | Agenda com o navegador sem o sandbox do Chromium | `descobrir` | Recusada; só o disparo manual verifica. |
| V13 | `abrir` com resposta de erro (4xx, 5xx), ou login cuja autenticação responde com erro | `executar` | A ação falha e o cenário para; nunca passa sobre a página de erro nem segue sem estar autenticado. |
| V11 | Relatório | Comentário no card | Resultado, tabela por critério, passos de cada cenário com o código de cada um e o rodapé com o histórico das reservas. Texto do agente entra como texto simples. Nenhum card, prompt ou resposta bruta em log ou artefato. |

V2 a V4 e V6 a V11 são cobertos por `esteira/tests/test_verificador.py`. V5 e o caminho da execução rodaram no Docker local com roteiro escrito à mão; V1 e o resto são provados na `main`, na sequência da decisão 0012.
