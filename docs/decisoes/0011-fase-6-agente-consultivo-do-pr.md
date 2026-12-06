# 0011 — Fase 6, terceira fatia: o agente consultivo do PR

- **Data:** 2026-12-05
- **Estado:** aceita

## Contexto

O desenho da fase 6 tem um agente com duas funções: explicar o impacto de uma resolução de conflito e triar a falha do CI, propondo a correção. Nas duas o agente ajuda uma pessoa a decidir; ele mesmo não decide nada.

## Decisão

- **Um agente, duas funções, o mesmo molde do analista do card** (decisão 0006): uma chamada ao modelo por vez, sem ferramentas, com saída estruturada, conferida por código antes de qualquer uso. Configuração, instruções e esquemas em `esteira/agentes/agente-pr/`.
- **Consultivo de ponta a ponta.** O que o agente escreve entra num comentário do PR, como texto simples montado pelo bot (sem markdown, link, menção ou HTML vindos do modelo). Não altera decisão, status nem arquivo. Se o modelo falhar, demorar ou recusar, o resto da esteira segue igual.
- **Desligado por padrão.** Liga com a variável do repositório `AGENTE_DO_PR=ligado`. Nunca roda para PR de fork.
- **Explicação da resolução de conflito.** Depois que o check de conflito publica o status e a lista (decisão 0010), o job `explicar` recebe os itens e devolve, para cada um, o que veio da base, o que a resolução fez, o risco e o que conferir. O job `anexar` confere de novo o PR, a execução e o conjunto de itens e só então acrescenta a explicação ao comentário. Uma tentativa por conjunto de itens e no máximo cinco por PR: os conjuntos já reservados ficam no próprio comentário, e um conjunto reservado não é pedido de novo, mesmo que outra versão tenha passado no meio.
- **Triagem da falha.** O workflow `triagem-da-falha` roda quando o `esteira` termina com falha num PR do próprio repositório e a decisão daquela tentativa é "reprovado" (falha comprovada; inconclusivo não é triado). O agente recebe o estado e o motivo de cada check, os testes que falharam (runner, identificador, fase e tipo do erro) e o diff do PR, e devolve classificação (defeito na mudança, teste desatualizado, ambiente ou indeterminado), causa provável, testes e arquivos relacionados, correção proposta e confiança. Vira o comentário único "Triagem da falha (esteira)". Uma triagem por tentativa do CI e no máximo oito por PR. Quem aplica a correção é o dev.
- **O teto conta chamadas, não publicações.** A tentativa é reservada no comentário do PR, sob a trava daquele PR (com o número resolvido pela API num job só de leitura), antes de o job com a chave do modelo rodar. Duas execuções não pedem a mesma chamada, e uma chamada que falhe, demore ou seja cancelada continua contada. Na triagem, a reserva aparece como "triagem em andamento" e depois vira a triagem ou o aviso de que ela não saiu.
- **Sem mensagem de erro.** Os coletores passam a registrar em `falhas` só o identificador do teste, a fase e o tipo do erro. Mensagem e saída do teste não vão ao modelo nem ao comentário: podem trazer valor de fixture, credencial ou texto feito para enganar.
- **Credenciais separadas.** A chave do modelo fica num job sem nenhum poder de escrita. O job que escreve o comentário não vê a chave do modelo e confere tudo de novo. Nenhum job do agente tem chave do Linear.

## Limites

- O diff, os nomes de teste e os trechos são texto de quem abriu o PR, e podem tentar conduzir o modelo. O agente não tem ferramenta, a saída tem formato fixo e é conferida (os testes e arquivos citados têm de estar no pacote), e o pior caso é um comentário enganoso no PR do próprio autor.
- Sem a mensagem de erro a triagem é mais fraca. A instrução manda usar "indeterminado" e confiança baixa quando o diff não explica a falha. Uma falha só não prova teste instável.
- A explicação não busca o card de origem de cada trecho. O comentário lista, por arquivo, os commits da base desde a base do merge, com os links montados pelo bot.
- Nada disto rodou ainda com a chave real. O texto das instruções só pode ser avaliado com casos reais.

## Sequência

1. Com o agente desligado, provar o check de conflito (decisão 0010).
2. Ligar `AGENTE_DO_PR` e provar, em PRs de teste: explicação anexada; conjunto de itens que muda entre a conferência e a explicação; falha do modelo; triagem de uma falha de teste e de uma falha de lint; teto por PR.
3. Avaliar com as marcações de "útil / não útil" se as duas funções ficam.
