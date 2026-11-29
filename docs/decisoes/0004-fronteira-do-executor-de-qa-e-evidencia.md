# 0004 — Fronteira do executor de QA, evidência e merge

- **Data:** 2026-11-29 (revisada no mesmo dia, após a primeira revisão de implementação)
- **Estado:** aceita

## Decisão

### Candidata e identidade

- A candidata é resolvida uma vez por execução: em `pull_request`, o `head.sha` (checkout explícito desse SHA, porque o `GITHUB_SHA` do evento é o merge de teste); em `push`, o `github.sha`. O relatório declara qual SHA foi testado. O merge com a base fica para a fila de merge, em fatia futura.
- O SHA é gravado no build da API (`/api/version`) e no build do front (`/versao.json` e rodapé). A verificação confere os dois antes das asserções.
- Toda evidência carrega SHA, `run_id` e `run_attempt`; os artefatos levam o número da tentativa no nome. O decisor só aceita evidência da execução e da tentativa correntes: uma nova tentativa só conta com reexecução completa.

### Controles da esteira

- **Controles** são os arquivos que executam os checks obrigatórios, produzem evidência ou decidem: `.github/workflows/`, `esteira/`, `e2e/`, `docker-compose.yml`, `app/backend/pyproject.toml`, `app/backend/tests/conftest.py`, `app/frontend/package.json`, `app/frontend/vite.config.ts` e `app/frontend/vitest-resultado.ts`.
- Os jobs usam os scripts e a política da **base** (checkout em `vigente/`), não os da candidata.
- **Bootstrap:** única exceção, válida só para o PR #1 sobre a base `d1e311be56291cc68ef4077532f2596bbc406e59`, que introduz a esteira. Fora disso, controle vigente ausente torna o resultado inconclusivo.
- Limite conhecido: no evento `pull_request`, o próprio workflow vem da candidata, então o YAML não fecha sozinho esse caminho. A mitigação é o merge (abaixo): PR que toca controles exige revisão humana explícita.

### Política e decisão

- A política vive em `esteira/politicas/avanco.toml`, lida com a biblioteca padrão. Política inválida, sem check obrigatório ou com campos mal formados → inconclusivo.
- Cada job obrigatório publica `resultado-<job>.json`. O decisor roda sempre e aplica: identidade das evidências (job, SHA, execução, tentativa); falha obrigatória comprovada → `reprovado`; evidência ausente, inválida ou de outra versão ou tentativa → `inconclusivo`; tudo passou → `aprovado`. Só `aprovado` deixa o check verde.
- Checks podem exigir `criterios_obrigatorios` (a aprovação exige cada um com estado `passou`) e `exige_manifesto` (o manifesto precisa existir e bater, por hash, SHA, execução e estado, com o resultado).

### Classificação por evidência estruturada

- Fase de preparação que não termina em sucesso → inconclusivo.
- Lint, typecheck e build que falham → reprovado.
- pytest: um plugin versionado (`esteira/bin/pytest_resultado.py`) grava, por teste, fase, desfecho e tipo da exceção. `AssertionError` na fase de execução → reprovado; erro de outro tipo, falha no setup, teste pulado, zero testes, erro de coleta ou execução interrompida → inconclusivo.
- Vitest: um reporter grava estado e nome do erro. `AssertionError` → reprovado; qualquer outra coisa → inconclusivo.
- Playwright: o teste registra cada afirmação (identificador, se passou e o matcher avaliado). Critério obrigatório só é reprovado com afirmação avaliada e não aprovada; falha sem matcher (navegador fechado, navegação, setup), teste pulado, interrompido ou ausente → inconclusivo.
- Falha comprovada prevalece sobre falta de evidência.

### Evidência e credenciais

- Sem trace bruto (pode conter senha e token) e sem log bruto, nem em artefato nem no console. Em falha, a verificação publica `diagnostico.json` só com serviço, estado, código de saída e saúde.
- A verificação publica o manifesto (SHA esperado, execução e tentativa, SHAs observados, versão da política, semente planejada e observada, resultado por critério, motivo), vinculado ao resultado pelo hash, e a captura da tela inicial.
- No CI, senha de semeadura e segredo do JWT são gerados a cada execução e mascarados antes de qualquer uso. Os coletores de resultado não gravam mensagens, tracebacks nem valores digitados.

### Gabarito

- Gabaritos e variantes com defeitos semeados ficam em repositório privado separado, criado quando o E001 começar, acessível ao executor da avaliação e ao adjudicador, nunca ao checkout do verificador. `esteira/oraculos/` guarda só o que o verificador pode ver.

### Merge

- O GitHub não aplica rulesets nem proteção de branch em repositório privado de conta gratuita (403 verificado em 2026-11-29). O bloqueio pelo GitHub depende de decisão sobre o plano.
- Até lá, regra do laboratório: merge só por `esteira/bin/mesclar.sh`, que
  - escolhe a execução oficial mais recente daquele PR e daquele SHA, inclusive pendentes, e recusa se ela não terminou ou não concluiu com sucesso;
  - exige no `decisao.json` da mesma tentativa: `aprovado`, mesmo SHA, mesma execução, mesma tentativa, mesmo PR e nenhuma simulação;
  - recusa PR que altera controles sem `--controles-revisados=<sha do head>`, que representa revisão humana explícita daquele SHA;
  - mescla com `--match-head-commit`, então novo push exige nova aprovação.
