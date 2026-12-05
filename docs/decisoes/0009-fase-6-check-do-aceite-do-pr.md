# 0009 — Fase 6, primeira fatia: o check do aceite do PR

- **Data:** 2026-12-05
- **Estado:** aceita

## Contexto

A fase 6 valida a candidata no CI. O desenho pede que o PR só avance com card vinculado e aceite confirmado, e que os testes cubram os critérios do aceite (decisão 0008). O workflow `esteira` roda em `pull_request`, sem segredos e com código da candidata (decisão 0004); ler o card exige a chave do Linear, que só existe nos environments da `main`. A fase 6 é grande e entra em fatias: esta é a primeira.

## Decisão

- **Citações estruturadas.** Os três coletores passam a registrar, por teste, os critérios que ele cita: o marcador `criterio(card, id)` no pytest e os prefixos `[LAB-12 C1]` no título, no Vitest e no Playwright. O `resultado-<job>.json` ganha um campo comum `citacoes` (card, critério, runner, teste e estado: passou, falhou ou outro) e `formato_evidencia = 2`. Relatório de coletor antigo, ausente ou ilegível, ou com alguma citação fora do formato, deixa `citacoes` nulo, que não é o mesmo que lista vazia: sem citações não se pode afirmar que um critério ficou sem teste.
- **Falha esperada não é cobertura.** Teste marcado para falhar (`xfail` no pytest, `test.fails` no Vitest, `test.fail` no Playwright) nunca conta como "passou", ainda que o runner o dê por aprovado.
- **Coletores da base.** O `esteira` passa a usar os reporters do Vitest e do Playwright dos controles (a base), como já fazia com o plugin do pytest. A candidata não escolhe quem grava a evidência.
- **Workflow confiável `aceite-do-pr`.** Roda só código da `main` e nunca baixa o código do PR. É disparado quando o `esteira` termina num PR, e manualmente. Em passos separados, cada um com a sua credencial:
  1. **Identidade** (token de leitura do GitHub): confere pela API que a execução é do workflow `esteira` deste repositório, de um PR aberto para a `main`, vindo do próprio repositório, cujo head é o SHA da execução, e que ela é a execução oficial mais recente daquele PR e daquele SHA.
  2. **Evidência** (mesmo token): lê em memória, com limite de tamanho, só os arquivos esperados dos artefatos daquela tentativa (`decisao.json` e os `resultado-<job>.json` dos checks obrigatórios) e confere versão, execução, tentativa e PR. A evidência tem de ser coerente: execução concluída com sucesso, decisão aprovada, cada resultado obrigatório aprovado e todas as citações no formato. Nada é extraído em disco.
  3. **Card** (chave de leitura do Linear): o card vem do nome da branch; exige o registro "confirmado" do porteiro, do autor configurado, com o contrato igual ao do aceite atual, o card em andamento (depois de Todo e antes de entregue), e refaz a conferência de completude.
  4. **Status** (outro job, sem a chave do Linear): confere a identidade de novo e publica o commit status `aceite` no SHA conferido.
- **Resultado:** *aprovado* quando o card está confirmado, a decisão da esteira naquela tentativa é "aprovado" e cada critério do aceite tem pelo menos um teste que o cita e passou; *reprovado* quando tudo foi conferido e algum critério ficou sem teste aprovado; *inconclusivo* em qualquer falta de confirmação ou de evidência: sem card, PR de fork, aceite não confirmado ou alterado, card indisponível, evidência ausente, de outra tentativa ou sem citações, candidata não aprovada.
- **Status só com a identidade inteira confirmada.** Qualquer problema de identidade (execução de outro workflow, PR de fork, indeterminado, fechado ou que avançou, execução ou tentativa superada, pedido que não bate) deixa o resultado inconclusivo e não publica nada. A identidade é conferida de novo imediatamente antes da publicação, e as conferências de um mesmo SHA rodam uma por vez: um validador atrasado não sobrescreve o do mais recente. O disparo manual só com o número do PR, sem o SHA, é diagnóstico e não publica.
- **Modo, na política** (`[aceite] modo` em `avanco.toml`): começa em `observacao`, em que o status é publicado e não bloqueia. Em `obrigatorio`, o `mesclar.sh` dispara o validador na hora do merge (o card pode mudar sem push novo), espera exatamente aquela execução e exige o resultado aprovado para o PR, o SHA, a execução e a tentativa da esteira, a versão da política e a versão da `main` com que o validador rodou, e que o último status `aceite` do SHA é de sucesso e aponta para aquela execução; depois confere que o PR, a `main` e a execução oficial da esteira não mudaram. Consulta que falha recusa o merge. O `mesclar.sh` lê a política com um parser de TOML (Python 3.11 ou mais novo) e recusa o merge se o modo estiver ausente ou for inválido.
- **Risco e trilhas ficam em standby.** Hoje todo PR roda os mesmos checks; calcular risco não mudaria nada. Entram quando existir uma segunda trilha.

## Limites

- A evidência vem de um runner que executou código da candidata. Conferir formato, versão e tentativa protege o workflow confiável e a coerência da evidência; não autentica o que o teste fez. Uma citação diz que um teste declarado para o critério passou; a qualidade da asserção é matéria de revisão e, depois, do verificador independente (fase 7). Mudança em controle continua exigindo revisão humana.
- Entre a leitura do Linear e o merge há uma janela curta.
- O status é do SHA. Quem liga o resultado ao PR, à tentativa e à leitura recente do card é o `mesclar.sh`.

## Sequência

1. Este PR entra depois do PR das fases 1, 3 e 5 e da prova delas com as chaves reais.
2. Com o modo em `observacao`, provar num PR de card: aceite válido com cobertura; critério sem teste aprovado; aceite alterado no mesmo SHA depois de um verde; e uma reexecução, para ver a tentativa anterior perder a validade.
3. Só então passar o modo para `obrigatorio` e, com aprovação, tornar `aceite` um check obrigatório do ruleset.

## Próximas fatias da fase 6

- Resolução de conflito: `--remerge-diff` nos merges que trouxeram a `main`, e testes da base removidos ou alterados, como achados a confirmar pelo dev, com a confirmação ligada ao achado e ao SHA.
- Agentes: triador de falhas e analista de conflito, consultivos, sobre a saída estruturada das fatias anteriores.
