# 0005 — Credenciais de agentes e bots

- **Data:** 2026-11-29
- **Estado:** aceita

## Contexto

Os agentes e bots do laboratório vão usar modelos da Anthropic e da OpenAI e, mais adiante, ler o Linear. O repositório é público.

## Decisão

- **De quem são as chaves:** contas pessoais do dono do laboratório, na Anthropic e na OpenAI, para desenvolvimento pessoal, sem uso comercial. Quando a esteira for para uso comercial numa empresa, ela usa chaves da própria empresa, fora destas contas.
- **Tipo de acesso:** chave de API (não login de assinatura), cada uma num workspace ou projeto do laboratório, com limite de gasto mensal.
- **Onde ficam:**
  - localmente, em `.env.agentes` (ignorado pelo git, permissão 600), a partir de `.env.agentes.example`. É um arquivo de provisionamento, não de uso: `.gitignore` e permissão 600 não impedem a leitura por outro processo da mesma conta. Depois do cadastro, apague dele o valor de `LINEAR_API_KEY_PUBLICADOR` (a chave fica só no GitHub; para trocar, gera-se outra no Linear), e nenhum agente local trabalha nesta pasta enquanto esse valor estiver lá;
  - no CI, como segredos de environments do GitHub: `agentes` (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY` e, opcionalmente, `LINEAR_API_KEY`) e `publicador` (opcionalmente, `LINEAR_API_KEY_PUBLICADOR`).
- **Cadastro:** `scripts/configurar-credenciais.sh` valida o arquivo (sem duplicadas, aspas emparelhadas, sem espaço no valor), faz um teste de autenticação de cada chave contra o fornecedor (listagem de modelos na Anthropic e na OpenAI, consulta `viewer` no Linear exigindo `data.viewer.id`; sem custo) e cadastra só as que autenticaram, cada uma no seu environment; recusa o mesmo valor nas duas chaves do Linear, antes de qualquer requisição. Arquivo e repositório são fixos; chaves passam só por pipe, com rastreio desligado e `umask 077`.
- **Quem pode usar os environments:** só a branch `main` (política de branches de cada environment). Jobs com chaves rodam código confiável da `main` e tratam o conteúdo da candidata como dado, separados do executor de PR da decisão 0004. O desenho desses jobs é parte do E001.
- **Uso no CI:** cada job recebe só as credenciais do environment que declara, e só no passo que as usa, nunca como variável do job inteiro; o agente nunca recebe token de escrita (decisão 0004). PR de fork não recebe segredos, e workflows de colaboradores externos exigem aprovação.
- **Linear:** workspace próprio do laboratório, separado de qualquer workspace de empresa. Duas chaves, com permissões configuradas no próprio Linear (o teste do script prova só a autenticação):
  - `LINEAR_API_KEY`, dos agentes: só leitura (`Read`) e só o time de teste;
  - `LINEAR_API_KEY_PUBLICADOR`, do bot publicador, que grava no card o que a política decidiu: `Read`, `Create and update issues` e `Create comments`, sem o `Write` amplo e sem `Admin`, só o time de teste. Fica no environment `publicador`, que nenhum job de agente declara; o agente nunca a recebe. Antes de ativar o publicador, confirmar o workspace e o time de cada chave e, com as credenciais já cadastradas em cada environment, exercitar num card descartável do time de teste: com a de `agentes`, a leitura funciona e mudar o estado ou comentar é recusado por permissão; com a de `publicador`, as duas operações funcionam. O teste de cadastro não prova as permissões, e este exercício pega também uma chave com escrita cadastrada por engano só em `agentes`.
- **Proteções do repositório:** varredura de segredos e proteção de push ativas.
- **Depois:**
  - migrar a Anthropic para federação de identidade (token de curta duração emitido pelo GitHub Actions, sem chave guardada) quando os agentes estiverem rodando;
  - trocar a chave pessoal do publicador por um app OAuth do Linear com ator de aplicação, para o que o bot grava aparecer como do bot, e não como do dono da conta.

## Consequências

Rotação: trocar a chave no fornecedor, atualizar `.env.agentes` e rodar o script de novo. Suspeita de vazamento: revogar no fornecedor primeiro.
