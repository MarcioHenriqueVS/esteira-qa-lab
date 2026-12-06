# Aceite F6b — Check de resolução de conflito e agente consultivo do PR

> Contrato de entrada da segunda e da terceira fatias da fase 6. Revisão 1 (2026-12-05). Desenho nas decisões 0010 e 0011.

## Check de resolução de conflito

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| B1 | Branch que recebeu a `main` num merge com conflito resolvido à mão | Execução do `esteira` | A coleta traz um item `resolucao-a-revisar` por arquivo em que o merge gravado difere da reconstrução do git, com o trecho e os commits da base naquele arquivo. |
| B2 | Merge limpo da `main`, ou branch sem merge | Execução do `esteira` | Nenhum item de resolução. |
| B3 | Merge de outra branch, ou de mais de dois pais | Execução do `esteira` | Item `merge-de-outra-origem` ou `merge-nao-reconhecido`. |
| B4 | Arquivo de teste da base comum removido, ou com linha tirada ou trocada | Execução do `esteira` | Item `teste-removido` ou `teste-alterado`. Arquivo de teste que só ganhou linhas não é item. |
| B5 | Commit novo depois do merge, sem tocar no que foi resolvido | Nova execução | O item da resolução mantém o mesmo ID. |
| B6 | Falha do job de coleta, ou coletor ausente da base | Execução do `esteira` | A execução não fica vermelha por isso; o check de conflito fica inconclusivo. |
| B7 | Item sem confirmação | `conflito-do-pr` | Resultado inconclusivo; status `conflito` de erro; comentário único com os itens e o comando `/conferi`. |
| B8 | Comentário só com a linha `/conferi K-…`, de pessoa com escrita no repositório, para todos os itens | `conflito-do-pr` | Resultado aprovado; status de sucesso; o comentário mostra quem conferiu. |
| B9 | Comentário de quem não tem escrita, de bot, com qualquer outro texto além do comando, ou para ID que não é item | `conflito-do-pr` | Não vale como confirmação; no disparo por comentário, nem entra na fila do PR. |
| B9b | A API de permissões não responde | `conflito-do-pr` | A conferência falha e nada é publicado. |
| B10 | Coleta ausente, inválida, de outra execução ou com erro | `conflito-do-pr` | Resultado inconclusivo. |
| B11 | PR de fork, PR que avançou ou fechou, execução ou tentativa superada | `conflito-do-pr` | Nenhum status e nenhum comentário publicados. |
| B12 | Trecho com cercas de código, marcas do comentário, menção ou link; nome de arquivo com barra vertical; assunto de commit com endereço | Comentário do bot | O trecho fica dentro de um bloco de código que ele não fecha e não é lido como marca do comentário; a tabela não ganha coluna; nenhum texto vira link. |
| B13 | Sessenta itens, com trechos e commits no máximo | Comentário do bot | Cabe no limite do GitHub, com todos os IDs, o comando e as marcas de cada item; o que ficou de fora é avisado. |

## Agente consultivo

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| G1 | `AGENTE_DO_PR` diferente de `ligado` | Qualquer execução | Nenhuma chamada ao modelo; o check de conflito e a esteira seguem iguais. |
| G2 | Itens aguardando conferência, agente ligado | `conflito-do-pr` | A tentativa é reservada no comentário antes da chamada ao modelo; depois a explicação de cada item entra no comentário, como texto simples. |
| G3 | Mesmo conjunto de itens numa execução seguinte | `conflito-do-pr` | Nenhuma chamada nova ao modelo; a explicação já anexada é mantida. |
| G4 | Explicação que não cobre exatamente os itens, com risco fora da lista, texto longo demais ou com formato de segredo; falha do modelo | `explicar` | Recusada; nada entra no comentário; a tentativa continua contada. |
| G5 | PR, execução ou conjunto de itens que mudou entre a conferência e a explicação | `anexar` | Nada é anexado. |
| G6 | `esteira` com falha e decisão "reprovado" naquela tentativa, PR do próprio repositório, agente ligado | `triagem-da-falha` | A tentativa é reservada no comentário único "Triagem da falha (esteira)"; depois ele traz classificação, causa provável, testes e arquivos do pacote, correção proposta e confiança. |
| G7 | Decisão inconclusiva, de simulação ou de outra tentativa; PR de fork; tentativa já triada; teto de triagens atingido | `triagem-da-falha` | Nenhuma chamada ao modelo. |
| G8 | Triagem que cita teste ou arquivo fora do pacote, classificação fora da lista ou texto com formato de segredo; falha do modelo | `triar` | Recusada; o comentário passa a dizer que a triagem não saiu, e a tentativa continua contada. |
| G9 | Teste que falhou | Registrar o resultado do job | `falhas` traz runner, identificador, fase e tipo do erro, sem mensagem nem saída do teste. |

B1 a B5, B7 a B13, G2 a G9 são cobertos por `esteira/tests/test_conflito.py`: a coleta com repositórios git de teste, e o lado confiável e o agente com API e modelo falsos. B6 e G1 dependem do GitHub; tudo é provado de novo na `main`, na sequência das decisões 0010 e 0011.
