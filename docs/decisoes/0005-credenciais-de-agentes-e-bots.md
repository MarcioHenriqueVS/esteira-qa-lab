# 0005 — Credenciais de agentes e bots

- **Data:** 2026-11-29
- **Estado:** aceita

## Contexto

Os agentes e bots do laboratório vão usar modelos da Anthropic e da OpenAI e, mais adiante, ler o Linear. O repositório é público.

## Decisão

- **De quem são as chaves:** contas pessoais do dono do laboratório, na Anthropic e na OpenAI, para desenvolvimento pessoal, sem uso comercial. Quando a esteira for para uso comercial numa empresa, ela usa chaves da própria empresa, fora destas contas.
- **Tipo de acesso:** chave de API (não login de assinatura), cada uma num workspace ou projeto do laboratório, com limite de gasto mensal.
- **Onde ficam:**
  - localmente, em `.env.agentes` (ignorado pelo git, permissão 600), a partir de `.env.agentes.example`;
  - no CI, como segredos do environment `agentes` do GitHub (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY` e, opcionalmente, `LINEAR_API_KEY`).
- **Cadastro:** `scripts/configurar-credenciais.sh` valida o arquivo (sem duplicadas, aspas emparelhadas, sem espaço no valor), faz um teste de autenticação de cada chave contra o fornecedor (listagem de modelos na Anthropic e na OpenAI, consulta `viewer` no Linear exigindo `data.viewer.id`; sem custo) e cadastra só as que autenticaram. Arquivo e repositório são fixos; chaves passam só por pipe, com rastreio desligado e `umask 077`.
- **Quem pode usar o environment:** só a branch `main` (política de branches do environment). Jobs com chaves rodam código confiável da `main` e tratam o conteúdo da candidata como dado, separados do executor de PR da decisão 0004. O desenho desses jobs é parte do E001.
- **Uso no CI:** só jobs que declaram `environment: agentes` recebem as chaves; a chave entra apenas no passo do agente, nunca como variável do job inteiro; o agente nunca recebe token de escrita (decisão 0004). PR de fork não recebe segredos, e workflows de colaboradores externos exigem aprovação.
- **Linear:** chave com permissão só de leitura e acesso só ao time de teste, configurados no próprio Linear (o teste do script prova só a autenticação); escrita, se necessária, numa chave separada usada só pelo publicador.
- **Proteções do repositório:** varredura de segredos e proteção de push ativas.
- **Depois:** migrar a Anthropic para federação de identidade (token de curta duração emitido pelo GitHub Actions, sem chave guardada) quando os agentes estiverem rodando.

## Consequências

Rotação: trocar a chave no fornecedor, atualizar `.env.agentes` e rodar o script de novo. Suspeita de vazamento: revogar no fornecedor primeiro.
