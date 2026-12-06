# esteira-qa-lab

Laboratório para experimentar, elaborar e validar ideias, fluxos e ferramentas de uma esteira de desenvolvimento e QA com IA: do nascimento de uma tarefa até a mudança observada em produção.

## Para que serve

- Testar na prática os processos desenhados: contrato de entrada, política de avanço, trilhas por risco, verificação independente, evidência por critério, auditoria.
- Comparar abordagens, modelos e configurações de agentes com medição, antes de levar qualquer coisa para um sistema real.
- Errar barato: aqui pode quebrar.

## Regras do laboratório

1. **Nenhum código, dado ou segredo de sistema real.** O app de exemplo é próprio e todos os dados são sintéticos.
2. **Tudo versionado:** políticas, instruções de agentes, rubricas, gabaritos e resultados de experimentos.
3. **Cada experimento tem hipótese, método, critério de sucesso e resultado,** registrados em `docs/experimentos/`.
4. **Agente propõe, bot e política decidem.** Nada que um agente produz tem efeito direto sem passar por teste, regra ou humano.
5. **Segredos só em variáveis do CI ou no ambiente local,** nunca no repositório.

## Estrutura

| Pasta | O que vai ali |
|---|---|
| `app/` | App de exemplo (API + front + banco) usado como alvo dos experimentos |
| `esteira/politicas/` | Política de risco, de avanço, trilhas e checks obrigatórios, como configuração versionada |
| `esteira/agentes/` | Instruções e configuração de cada papel de agente |
| `esteira/modelos/` | Modelos de documento, como o do aceite |
| `esteira/oraculos/` | Dados sintéticos, modelos de referência, rubricas e gabaritos de avaliação |
| `.github/workflows/` | Automação: CI, verificação, publicação de resultados |
| `docs/decisoes/` | Decisões de arquitetura e processo |
| `docs/experimentos/` | Registro de cada experimento |
| `observatorio/` | Visualização local do processo e do que aconteceu em cada tarefa, só com dados reais |

## Como rodar localmente

Pré-requisitos: Docker, [uv](https://docs.astral.sh/uv/) e Node 20.

```bash
cp .env.example .env            # preencha LAB_SENHA_SEED e LAB_JWT_SEGREDO
docker compose up -d --build    # web em http://127.0.0.1:41080, API em :41000
```

Testes:

```bash
# backend (os de integração precisam de LAB_DATABASE_URL apontando para um banco de teste)
cd app/backend && uv sync && uv run ruff check . && uv run pytest
# front
cd app/frontend && npm ci && npm run typecheck && npm test
# smoke no navegador, com o compose no ar
cd e2e && npm ci && npx playwright install chromium
LAB_SHA_ESPERADO=local LAB_SENHA_SEED=... npx playwright test
# peças da esteira
python3 -m unittest discover -s esteira/tests
```

## Credenciais de agentes e bots

Chaves de API pessoais (desenvolvimento, sem uso comercial), descritas na decisão 0005:

1. Crie `.env.agentes` com permissão 600 **antes** de preencher (`cp .env.agentes.example .env.agentes && chmod 600 .env.agentes`; o arquivo é ignorado pelo git) e preencha as chaves.
2. Rode `scripts/configurar-credenciais.sh`: valida o arquivo, testa a autenticação de cada chave no fornecedor e cadastra as válidas como segredos no GitHub, sem exibir valores. As dos agentes vão para o environment `agentes`; a do bot publicador do Linear, para o environment `publicador`. Só a branch `main` pode usar os dois.

Nunca coloque chave em outro arquivo, em commit, em issue ou em chat. A varredura de segredos e a proteção de push do GitHub estão ativas.

## Esteira

O workflow `.github/workflows/esteira.yml` roda em todo PR para `main`: `backend`, `frontend` e `verificacao` publicam o resultado, e `decisao` aplica `esteira/politicas/avanco.toml`. Só a decisão `aprovado` deixa o check verde. Detalhes na decisão 0004.

## Observatório

Mostra o processo do card à produção (fases × participantes) e o que cada participante fez em cada tarefa, para achar gargalos, falhas e retrabalho. Roda só localmente e só lê.

```bash
python3 -m observatorio.coletor.coletar     # coleta os eventos reais (usa o gh já autenticado)
cd observatorio/web && npm ci && npx vite   # http://127.0.0.1:41090
```

O desenho do processo fica em `observatorio/processo/processo.json`; o contrato dos eventos, em `docs/aceites/O1-observatorio.md`.

## Analista do card

Primeira fase do processo (decisão 0006): um card novo no time LAB do Linear, em Backlog, recebe um comentário "Análise técnica (esteira)" com o rascunho do aceite. O workflow `analista-card` roda agendado e também por disparo manual:

```bash
gh workflow run analista-card.yml -f card=LAB-5   # reanalisa um card específico
gh workflow run linear-permissoes.yml                    # só lê e mostra os UUIDs do Linear
gh workflow run linear-permissoes.yml -f modo=exercitar  # exercício de permissões, no card descartável fixado
gh variable set ANALISTA_AGENDA --body ligada     # liga a agenda (qualquer outro valor desliga)
gh workflow enable analista-card.yml              # religa depois que a trava de custo desativou o workflow
```

## Porteiro do aceite

Terceira fase do processo (decisão 0007): o aceite fica na descrição do card, no formato de `esteira/modelos/aceite.md`, e o humano o confirma movendo o card para Todo. O workflow `porteiro-aceite` confere: aceite completo vira um registro de confirmação com a versão do contrato; aceite incompleto ou alterado devolve o card para Backlog com o que falta.

```bash
gh workflow run porteiro-aceite.yml               # confere agora os cards em Todo
gh variable set PORTEIRO_AGENDA --body ligada     # liga a agenda (qualquer outro valor desliga)
```

## Implementação

Quinta fase do processo (decisão 0008): sem automação própria, só convenções. Um card por PR, numa branch `LAB-<n>-descricao-curta`; cada critério do aceite tem um teste que o cita; o PR segue o modelo de `.github/pull_request_template.md`. No observatório, o PR junta-se à tarefa do card.

## Check do aceite do PR

Primeira fatia da fase 6 (decisão 0009): depois de cada execução do `esteira` num PR, o workflow `aceite-do-pr` confere que o PR tem card com aceite confirmado e que cada critério tem um teste que o cita e passou, e publica o status `aceite`. Começa em observação (`[aceite] modo` em `esteira/politicas/avanco.toml`): não bloqueia o merge.

```bash
gh workflow run aceite-do-pr.yml -f pr=12                              # diagnóstico: confere o PR 12 e não publica status
gh workflow run aceite-do-pr.yml -f pr=12 -f sha=<sha do head do PR>   # confere e publica o status
```

## Check de resolução de conflito e agente do PR

Segunda e terceira fatias da fase 6 (decisões 0010 e 0011). O `esteira` coleta os itens que uma pessoa precisa conferir: arquivo em que o merge da `main` foi resolvido à mão e arquivo de teste da base removido ou com linha trocada. O workflow `conflito-do-pr` publica o status `conflito` e um comentário com os itens. Quem tem escrita no repositório confirma com um comentário do PR que tenha só esta linha:

```
/conferi K-1a2b3c4d5e K-6f7a8b9c0d
```

O agente do PR é consultivo e fica desligado até a variável `AGENTE_DO_PR` valer `ligado`: explica cada item no mesmo comentário e, quando o CI reprova, publica a triagem da falha com a correção proposta. Quando o CI aprova, o workflow `revisao-do-pr` compara o diff do app com os guias de `docs/guias/` e publica até cinco desvios, cada um com a regra e a linha (decisão 0014). Os dois checks estão em observação: não bloqueiam o merge.

## Verificador independente

Fase 7 (decisão 0012). Quando o card vai para "Ready to test", o agente escreve, a partir do aceite confirmado, um roteiro de verificação. Um navegador executa o roteiro num preview da versão, numa rede isolada e sem chave nenhuma, e o relatório vai para o card. Quem move o card para "Test Approved" ou "Test Failed" é a pessoa.

O agente QA no navegador (decisão 0015) é disparado à mão com o card em "Ready to test" (`gh workflow run qa-agente.yml -f card=LAB-n`): lê o diff e o código da versão, consulta o banco do preview só para leitura, entra como qualquer usuário, usa o sistema como uma pessoa, testa cada critério do aceite e explora em volta, avalia a interface e tira capturas como evidência. O relatório, com as capturas, vai para o card; o PR recebe um resumo.

```bash
gh workflow run verificador.yml -f card=LAB-12   # verifica agora o card LAB-12
```

A agenda liga com a variável `VERIFICADOR_AGENDA=ligada`.

## Como mesclar

Fase 8 (decisão 0013). O merge é sempre de uma pessoa. Até a troca pelo botão ser provada, ele passa pelo `mesclar.sh`, que confere a execução oficial, a tentativa e a evidência antes do merge:

```bash
esteira/bin/mesclar.sh <PR>                                   # PR comum
esteira/bin/mesclar.sh <PR> --controles-revisados=<sha do head>   # PR que mexe em controle (.github/CODEOWNERS)
```

Os rulesets da `main` estão versionados em `esteira/regras/`. Para conferir o que está ativo no GitHub:

```bash
GH_TOKEN=$(gh auth token) python3 esteira/bin/regras.py
```

## Estado

M0 (esteira mínima) concluído: ver `docs/aceites/M0-esteira-minima.md`. Fases 1, 3 e 5 do processo (analista do card, porteiro do aceite e convenções da implementação) implementadas: ver `docs/aceites/F1-analista-do-card.md`, `docs/aceites/F3-porteiro-do-aceite.md` e `docs/aceites/F5-implementacao.md`.
