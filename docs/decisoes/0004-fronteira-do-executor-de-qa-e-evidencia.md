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
- Checks podem exigir `criterios_obrigatorios` (a aprovação exige cada um com estado `passou`), `afirmacoes_obrigatorias` por critério (o critério só passa com registro único e evidência positiva de cada afirmação listada) e `exige_manifesto`.
- O manifesto precisa existir, bater por hash com o resultado e ter os campos obrigatórios com os tipos certos; SHA, execução, tentativa, estado e critérios iguais aos do resultado. Para aprovação, os SHAs observados (API e front) precisam ser iguais à candidata e a semente observada igual à planejada; valores observados só podem faltar quando não é aprovação.
- Critérios com identificador ou estado de tipo inválido, ou repetidos, tornam a evidência inválida (inconclusivo), sem derrubar o decisor.
- A decisão registra a base usada (`base_sha`).

### Classificação por evidência estruturada

- Fase de preparação que não termina em sucesso → inconclusivo.
- Lint, typecheck e build que falham → reprovado.
- pytest: um plugin versionado (`esteira/bin/pytest_resultado.py`) grava, por teste, fase, desfecho e tipo da exceção. `AssertionError` na fase de execução → reprovado; erro de outro tipo, falha no setup, teste pulado, zero testes, erro de coleta ou execução interrompida → inconclusivo.
- Vitest: um reporter grava estado e nome do erro. `AssertionError` → reprovado; qualquer outra coisa → inconclusivo.
- Playwright: o teste registra cada afirmação (identificador, se passou e o matcher avaliado). Critério obrigatório só é reprovado com afirmação avaliada e não aprovada; falha sem matcher (navegador fechado, navegação, setup), teste pulado, interrompido ou ausente → inconclusivo.
- Estado final do runner: comando de teste que não termina em sucesso, código de saída do pytest diferente de zero, erro global do Vitest ou status final da execução do Playwright diferente de `passed`, sem asserção comprovadamente reprovada → inconclusivo.
- Falha comprovada prevalece sobre falta de evidência.

### Evidência e credenciais

- Sem trace bruto (pode conter senha e token) e sem log bruto, nem em artefato nem no console. Em falha, a verificação publica `diagnostico.json` só com serviço, estado, código de saída e saúde. No CI, o Playwright escreve no console só critério, status e ids das afirmações; o diagnóstico detalhado fica para execução local.
- A verificação publica o manifesto (SHA esperado, execução e tentativa, SHAs observados, versão da política, semente planejada e observada, resultado por critério, motivo), vinculado ao resultado pelo hash, e a captura da tela inicial.
- No CI, senha de semeadura e segredo do JWT são gerados a cada execução e mascarados antes de qualquer uso. Os coletores de resultado não gravam mensagens, tracebacks nem valores digitados.

### Gabarito

- Gabaritos e variantes com defeitos semeados ficam em repositório privado separado, criado quando o E001 começar, acessível ao executor da avaliação e ao adjudicador, nunca ao checkout do verificador. `esteira/oraculos/` guarda só o que o verificador pode ver.

### Merge

- Em 2026-11-29 o repositório passou a ser **público** (decisão do dono do laboratório, até tudo estar testado e validado): o GitHub não aplica rulesets em repositório privado de conta gratuita (403 verificado), e em repositório público os runners padrão hospedados pelo GitHub não consomem cota de minutos.
- Ficaram públicos o código, o histórico e os logs do Actions (sem segredos: as credenciais do CI são efêmeras e mascaradas). Voltar a privado não recolhe forks já criados.
- Ruleset ativo na branch padrão ("main protegida pela esteira"), sem exceções: exige PR (zero aprovações: o objetivo é só tornar o PR obrigatório), exige o check `decisao` da integração GitHub Actions (15368) com a branch atualizada em relação à base (modo estrito) e impede apagar ou reescrever a branch. O ruleset bloqueia a falha desse check; o GitHub também aceita as conclusões `skipped` e `neutral` e identifica o check pela integração, não pelo conteúdo da decisão.
- Repositório público: PR de fork roda com token só de leitura e sem segredos (a esteira não usa segredos), e a execução de workflows de qualquer colaborador externo exige aprovação manual. Runner próprio (self-hosted) nunca neste repositório enquanto ele for público.
- O uso de `esteira/bin/mesclar.sh` é obrigatório pelo procedimento do laboratório: ele exige `aprovado` na execução oficial e confere tentativa, simulação, controles vigentes e revisão humana dos controles, que o ruleset não confere. O script
  - escolhe a execução oficial mais recente daquele PR e daquele SHA, inclusive pendentes, e recusa se ela não terminou ou não concluiu com sucesso;
  - exige no `decisao.json` da mesma tentativa: `aprovado`, mesmo SHA, mesma execução, mesma tentativa, mesmo PR e nenhuma simulação;
  - consulta a lista de arquivos do PR num comando próprio e recusa se a consulta falhar ou se a lista vier vazia ou incompleta (diferente de `changedFiles`);
  - recusa PR que altera controles sem `--controles-revisados=<sha do head>`, que representa revisão humana explícita daquele SHA;
  - exige que as árvores git de `esteira/` e `.github/workflows/` na `main` atual sejam idênticas às da base usada na decisão (pasta ausente nos dois commits conta como igual; presente em só um, ou commit inconsultável, recusa). Se os controles mudaram, é preciso uma execução nova do PR sobre a base atual: repetir a execução antiga preserva a base antiga;
  - mescla com `--match-head-commit`, então novo push exige nova aprovação.
