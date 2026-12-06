# 0008 — Fase 5: implementação

- **Data:** 2026-12-05
- **Estado:** aceita

## Contexto

Na fase 5 o card já está em Todo, com o aceite confirmado pelo porteiro (decisão 0007), e alguém implementa. No desenho enxuto, esta fase não tem bot nem agente próprios: o agente interativo é ferramenta de cada dev, e o que barra um PR sem card ou sem aceite confirmado é o CI da fase 6. O que a fase 5 precisa fixar são as convenções em que as fases seguintes se apoiam.

## Decisão

- **Sem automação própria.** Nada desta decisão bloqueia sozinho; são convenções de quem implementa, cobradas na revisão do PR e, a partir da fase 6, pelo CI.
- **Contrato:** o aceite confirmado no card, isto é, a seção `Aceite` da descrição com o registro "Aceite confirmado" do porteiro. O método é de quem implementa; a esteira não prescreve a ordem entre teste e código.
- **Um card por branch e por PR.** A branch chama-se `LAB-<n>-descricao-curta`: o identificador do card como no Linear, e a descrição em minúsculas, números e hifens.
- **Teste cita o critério** que cobre, com o par (card, critério). Um teste pode citar mais de um.
  - pytest: `@pytest.mark.criterio("LAB-12", "C1")`, marcador registrado em `app/backend/pyproject.toml`.
  - Vitest e Playwright: prefixo `[LAB-12 C1]` no título do teste.
  - O smoke do M0 continua com o título `C6: …`, que o coletor atual lê. A leitura das novas referências pelos coletores, num campo estruturado comum, entra com a fase 6.
- **Defeito:** a correção vem com um teste de regressão, citando o critério, que falha sem ela. Quem implementa demonstra isso; a prova automática segue em standby.
- **Mudou o esperado durante a implementação:** edita-se o aceite na descrição do card e o card volta para Backlog e depois para Todo, para uma nova confirmação. O porteiro só confere cards em Todo; editar o aceite com o card em In Progress, sozinho, deixa a mudança sem confirmação.
- **Estado no Linear:** quem implementa move o card para In Progress ao começar, depois da confirmação do aceite.
- **Integração do Linear com o GitHub:** ainda não conectada. Quando for, entra só o vínculo entre card e PR: as mudanças automáticas de estado ficam em "No action" (um PR em rascunho tiraria o card de Todo antes de o porteiro passar; e mover para entregue é sempre ação humana) e os linkbacks ficam desligados, porque num repositório público eles publicariam no GitHub o título e a descrição do card.
- **PR:** segue `.github/pull_request_template.md`: o card, a tabela critério → teste e o que ficou sem cobertura. O aceite não é copiado para o PR; a fonte é o card.
- **Observatório:** os eventos do GitHub passam a levar o número do PR e, quando a branch segue a convenção inteira e é do próprio repositório, o card. O PR junta-se à tarefa do card só quando existe evento desse card vindo da esteira; senão aparece como tarefa própria. Numa tarefa unida, o merge e o fechamento do PR são marcos do PR e não encerram o card. Uma execução só entra num PR quando a branch e o repositório de origem dela são os do PR, de modo que a execução de um fork nunca aparece no card de um PR interno. O CI pós-merge só é ligado ao PR e ao card quando o SHA do merge confere; achado só pelo "(#N)" do commit, fica na tarefa do próprio push, com o número do PR como referência.

## Consequências

- Os PRs anteriores a esta decisão não seguem a convenção de branch; o PR que a introduz é a implantação dela.
- O observatório mostra da implementação só a abertura do PR. O tempo de implementação não é medido: os commits não viram eventos, porque a data de um commit não diz quando alguém começou ou parou de trabalhar.
- Uma citação de critério num teste é só uma citação. Saber se o teste rodou e passou depende dos coletores, na fase 6.
