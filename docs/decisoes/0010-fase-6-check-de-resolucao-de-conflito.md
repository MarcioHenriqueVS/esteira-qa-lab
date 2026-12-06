# 0010 — Fase 6, segunda fatia: o check de resolução de conflito

- **Data:** 2026-12-05
- **Estado:** aceita

## Contexto

Quando a branch de um PR recebe a `main`, o git resolve sozinho o que consegue e deixa o resto para quem faz o merge. Essa decisão manual fica dentro de um commit de merge, misturada ao diff do PR, e é onde some código ou teste que acabou de chegar da base. O mesmo risco existe fora do merge: um commit qualquer pode apagar ou afrouxar um teste que a base tinha. O desenho pede que a esteira isole essas decisões e que cada uma seja conferida por uma pessoa.

## Decisão

- **Coleta no `esteira`, como dado.** O job `coleta-conflito` roda o `conflito.py` dos controles (a base) sobre o histórico da candidata. Nada da candidata é executado: só objetos do git são lidos. O job não é check de decisão e não bloqueia: se falhar, a execução continua verde, e a falta da coleta é julgada depois.
- **O que vira item a revisar:**
  - `resolucao-a-revisar`: nos merges da linha principal do PR (`--first-parent`) cujo segundo pai vem da base, cada arquivo em que o merge gravado difere da reconstrução automática do git (`--remerge-diff`).
  - `merge-de-outra-origem` e `merge-nao-reconhecido`: merge cujo segundo pai não vem da base, com mais de dois pais, ou cujo primeiro pai já é da base.
  - `teste-removido` e `teste-alterado`: arquivo de teste que existia na base comum e que a versão final removeu, ou em que tirou ou trocou alguma linha. Vale também para branch que fez rebase. Arquivo de teste que só ganhou linhas não é item.
- **Item a revisar não é erro.** A diferença pode ser uma adaptação intencional. O check só garante que alguém olhou.
- **Identificador pela evidência.** O ID de cada item (`K-` e dez dígitos) sai do tipo, do merge, do arquivo e do conteúdo inteiro da evidência, antes de qualquer corte para exibição. Enquanto a evidência for a mesma, o ID é o mesmo; commit novo sem merge novo não invalida a confirmação de uma resolução; mudança no arquivo de teste gera outro ID.
- **Confirmação humana por comentário.** A pessoa confirma com um comentário do PR que tem só a linha do comando: `/conferi K-… K-…`. Vale o comentário de uma pessoa (não de bot) com permissão efetiva de escrita no repositório, conferida pela API de permissões. Se a API não responder, a conferência falha sem publicar nada: "não foi possível conferir" não vira "sem permissão". O disparo por comentário usa o mesmo leitor do comando e confere a permissão antes de entrar na fila do PR.
- **Workflow confiável `conflito-do-pr`.** Roda só código da `main` e nunca baixa o código do PR. Dispara quando o `esteira` termina, quando chega um comentário que começa com `/conferi` e manualmente. Confere a identidade da execução como o check do aceite (decisão 0009), lê a coleta campo a campo, lê os comentários e decide:
  - *aprovado*: nenhum item, ou todos confirmados;
  - *inconclusivo*: item sem confirmação, coleta ausente, inválida, de outra execução ou com erro.
- **Publica o commit status `conflito`** no SHA conferido, depois de conferir a identidade de novo, e mantém **um comentário único** no PR com os itens, o trecho de cada um, os commits da base que mexeram no arquivo e o comando de confirmação. A tabela, o comando e as marcas de cada item entram sempre; trechos e explicações entram até o limite de tamanho do comentário, e a coleta completa fica no artefato do CI. As conferências de um mesmo PR rodam uma por vez, com o número do PR já resolvido pela API.
- **Observação.** O status é publicado e não bloqueia: não entra no ruleset nem no `mesclar.sh` nesta fatia.

## Limites

- A coleta roda numa execução cujo workflow é o da candidata. Um PR que altere o `esteira.yml` pode forjar a coleta; isso é mudança de controle e já exige revisão humana no merge (decisão 0004).
- Rebase não deixa merge a isolar: ali só os itens de teste se aplicam. Comparar a branch antes e depois do rebase (`range-diff`) fica em espera.
- Os itens de teste olham arquivos, não testes. Acrescentar uma linha que pula um teste, ou mudar a configuração que seleciona os testes, não vira item. O passo seguinte, quando isso pesar, é comparar os testes executados na base com os executados na candidata.
- Quem tem escrita no repositório pode confirmar o próprio item. O check garante o gesto, não a qualidade da conferência.
- Quem tem escrita também pode editar o comentário do bot. O conteúdo dele não decide nada: a decisão sai da coleta e dos comentários de confirmação.

## Sequência

1. Entra depois do check do aceite (decisão 0009), no mesmo regime de observação.
2. Provar num PR real: merge com conflito resolvido à mão; teste da base alterado; confirmação por `/conferi`; push novo que mantém os itens; push que muda um item.
3. Só então decidir, com aprovação, se `conflito` vira obrigatório no ruleset e no `mesclar.sh`.
