# 0014 — Revisão do PR pelo guia de implementação

- **Data:** 2026-12-06
- **Estado:** aceita

## Contexto

O CI diz se os testes passam; o check do aceite diz se cada critério tem um teste aprovado. Nenhum dos dois diz se o código foi feito do jeito que o projeto pede. Os guias de `docs/guias/` (frontend e backend) escrevem esse jeito como regras com ID e forma de conferir. O processo já previa um revisor consultivo na fase de validação.

## Decisão

- **Terceira função do agente do PR**, no mesmo molde da triagem (decisão 0011): uma chamada ao modelo, sem ferramentas, saída estruturada conferida por código, texto simples num comentário do PR montado pelo bot. Consultiva: não muda decisão nem status e não bloqueia o merge. Liga com a mesma variável `AGENTE_DO_PR=ligado` e nunca roda para PR de fork.
- **Só para o PR aprovado.** O workflow `revisao-do-pr` roda quando o `esteira` termina com sucesso num PR do próprio repositório e a decisão daquela tentativa é "aprovado", sem simulação. PR reprovado já tem a triagem.
- **O que vai ao modelo.** O diff dos arquivos de `app/frontend/` e `app/backend/` (filtrados antes dos limites de tamanho) e o guia de cada área tocada, lido da `main` pelo workflow, nunca do PR. A lista de arquivos vem da API e é a do head atual: o pacote só é montado se o head do PR continuar no SHA aprovado antes e depois da leitura.
- **Achado conferido.** Até cinco achados, cada um com a regra, o arquivo e a linha. A regra tem de existir nos guias enviados e ser da área do arquivo (`FE-*` no front, `BE-*` no back); a linha tem de estar no trecho enviado, do lado novo. Fora disso, a revisão inteira vira o aviso de que não saiu. A instrução proíbe afirmar falta de teste, cobertura do aceite ou comportamento em execução: o diff não prova ausência.
- **Uma revisão por SHA, até cinco por PR.** O marcador do comentário guarda os SHAs já revisados. A reserva entra no comentário antes do job com a chave, sob a trava do PR; uma chamada que falhe continua contada. Nova tentativa do CI no mesmo SHA não revisa de novo. A trava usa fila sem descarte (`queue: max`): um `publicar` pendente nunca é trocado por um `preparar` mais novo, o que deixaria a reserva presa em andamento.
- **Publicação.** Só se a reserva vigente ainda for a desta corrida; se outra versão reservou no meio, nada é publicado e a reserva posterior fica. Se o head mudou desde a revisão, o comentário abre com o aviso de que trata de uma versão anterior; se a consulta do head falhar, a revisão sai dizendo que ele não foi conferido. Artefato ilegível ou fora do formato vale como revisão que não saiu: a reserva vira o aviso, com a contagem mantida.
- **Cobertura no comentário.** Só entra no pacote o arquivo com alguma linha revisável no trecho (lado novo, separado só por quebra de linha). O trecho cortado termina na última linha inteira, e é esse mesmo texto que vai ao modelo e serve à conferência. O comentário diz quantos arquivos do app foram analisados, quantos tiveram o diff cortado e quantos ficaram sem trecho revisável (sem diff, só remoção ou além do limite), e se a lista de arquivos do PR veio incompleta. Sem nenhum arquivo com trecho revisável, nada é reservado nem pedido ao modelo; lista de arquivos fora do formato interrompe o passo.
- **Os guias viram controle.** `docs/guias/` entra no `CODEOWNERS` e na lista do `mesclar.sh`: mudar a régua é mudar o que o agente cobra, e passa a exigir revisão humana explícita.
- **Observatório.** O evento entra na fase "valida", com o custo da chamada e sem `aguarda`: a revisão não deixa a tarefa parada à espera de ninguém.

## Alternativas consideradas

- Revisar também o PR reprovado: dobraria as chamadas no mesmo PR e misturaria duas leituras num momento em que a triagem é o que ajuda.
- Ler o guia do próprio PR: o PR poderia afrouxar a régua para passar.
- Achado sem linha: mais simples, mas impossível de conferir; o modelo poderia apontar desvio em código que não existe.

## Consequências

- O agente pode errar a leitura; o achado é sugestão para quem desenvolve, com a regra e a linha para conferir.
- Nada disto rodou ainda com a chave real. Avaliar com PRs de teste: achado útil, achado falso, lista vazia, versão anterior, teto.
