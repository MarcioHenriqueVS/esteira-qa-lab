# Aceite F3 — Porteiro do aceite

> Contrato de entrada da fase 3 do processo. Revisão 1 (2026-12-01). Desenho na decisão 0007.

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| P1 | Card em Todo, com prioridade e aceite completo na descrição | Execução do `porteiro-aceite` | Um comentário "Aceite (esteira)" dizendo que o aceite foi confirmado, com os IDs dos critérios, o contrato e a versão 1. O card continua em Todo. |
| P2 | Card já confirmado, sem mudança | Nova execução | Nada é escrito. |
| P3 | Card em Todo sem seção Aceite, com seção repetida, sem critério, com a tabela sem o cabeçalho do modelo ou sem a linha separadora, com linhas de tabela separadas do bloco, com linha fora das 4 colunas, com ID inválido ou repetido, com Dado, Ação ou Esperado vazio, sem prioridade, ou defeito sem passos de reprodução | Execução | O comentário único lista o que falta, sem repetir o texto do card, e o card volta para Backlog. |
| P4 | Card confirmado cujo aceite foi alterado em Todo | Execução | O card volta para Backlog uma vez, com o aviso de que o aceite mudou; a última versão confirmada continua registrada. |
| P5 | O card do P4, movido de novo para Todo | Execução | A nova versão do contrato é registrada (versão 2). |
| P6 | Card alterado entre o registro do bloqueio e a devolução | Execução | O card não é movido; fica para a próxima execução. |
| P7 | O Linear não confirma o comentário ou a devolução, ou a resposta se perde | Execução | A execução falha, os eventos mostram o que foi barrado e o que não foi devolvido, e a próxima execução devolve o card. Enquanto a devolução não for confirmada, o card não é confirmado, mesmo que o texto seja corrigido em Todo. Se o card foi movido mas o registro não, a execução seguinte só acerta o registro, sem devolver de novo. |
| P8 | Card descartável, card em Backlog ou em outra coluna | Execução | O porteiro não toca no card. |
| P9 | Rascunho do aceite no comentário do analista | Copiar o bloco para a descrição | O porteiro lê os mesmos critérios, fora do escopo e passos de reprodução que o analista propôs. |
| P10 | Qualquer conferência com ação | Fim da execução | Eventos da fase do aceite no contrato do observatório: o pedido de Pronta do humano, a conferência do porteiro e, quando houve, a devolução. |

P1 a P10 são cobertos por `esteira/tests/test_porteiro_aceite.py`, com Linear falso. P1, P3 e P9 são provados também na `main`, com a chave real e o editor do Linear.
