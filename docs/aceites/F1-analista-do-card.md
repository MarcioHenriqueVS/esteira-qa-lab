# Aceite F1 — Analista do card

> Contrato de entrada da fase 1 do processo. Revisão 1 (2026-11-30). Desenho na decisão 0006.

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| F1 | Card novo no time LAB, em Backlog, sem análise | Execução do `analista-card` | Um comentário "Análise técnica (esteira)" no card, com resumo, onde mexe, regras com fonte, riscos, tamanho, perguntas e rascunho do aceite (ID, dado, ação, esperado). |
| F2 | Card já analisado, sem mudança | Nova execução | Nada é chamado nem publicado para esse card. |
| F3 | Card analisado cujo título, descrição, prioridade ou rótulos mudaram | Nova execução | O mesmo comentário é atualizado; não surge um segundo. |
| F4 | Card na coluna Todo ou adiante, ou de outro time | Execução agendada | O card não é analisado. |
| F5 | Saída do agente com caminho inexistente, regra sem fonte recebida, duplicado fora da lista, formato inválido ou texto com formato de segredo | Conferência | A análise é recusada e a execução falha com o motivo, sem repetir o que o modelo escreveu. O comentário único registra que aquela versão do card não pôde ser analisada, e a agenda não tenta de novo a mesma revisão; o disparo manual reabre. |
| F6 | Card alterado entre a análise e a publicação | Publicação | Nada é publicado; a próxima execução analisa a versão nova. |
| F7 | Texto do agente com imagem, HTML, menção, link ou outra sintaxe de markdown | Publicação | O comentário sai como texto simples, com a sintaxe escapada; só os links gerados pelo bot para arquivos do repositório são clicáveis. |
| F8 | Chave dos agentes e chave do publicador cadastradas, e os UUIDs do workspace, do time e do card descartável fixados | Workflow `linear-permissoes`, modo `exercitar` | A dos agentes lê e recebe recusa explícita de permissão ao comentar e ao mover o estado; a do publicador comenta, edita o próprio comentário e move o card para outro estado e de volta. Erro que não é recusa de permissão deixa o exercício inconclusivo. Sem os UUIDs fixados, ou com outro card, nada é escrito. |
| F9 | Qualquer execução que escolheu um card | Fim da execução | Eventos no contrato do observatório: card criado, análise, conferência e, quando houve, publicação. Card, prompt e resposta bruta não aparecem em log nem artefato. |

F2 a F7 e F9 são cobertos pelos testes de `esteira/tests/test_analista_card.py`, com Linear e modelo falsos. F1 e F8 são provados na `main`, com as chaves reais.
