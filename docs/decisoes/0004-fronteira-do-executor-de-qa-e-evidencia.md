# 0004 — Fronteira do executor de QA, evidência e merge

- **Data:** 2026-11-29
- **Estado:** aceita

## Decisão

### Candidata e identidade

- A candidata é resolvida uma vez por execução: em `pull_request`, o `head.sha` (checkout explícito desse SHA, porque o `GITHUB_SHA` do evento é o merge de teste); em `push`, o `github.sha`. O relatório declara qual SHA foi testado. O merge com a base fica para a fila de merge, em fatia futura.
- O SHA é gravado no build da API (`/api/version`) e no build do front (`/versao.json` e rodapé). A verificação confere os dois antes das asserções.

### Política e decisão

- A política vive em `esteira/politicas/avanco.toml` e é lida com a biblioteca padrão.
- Cada job obrigatório publica `resultado-<job>.json` (SHA, estado, motivo). Falha de preparação é `inconclusivo`; asserção reprovada é `reprovado`.
- O decisor roda sempre. Ordem: valida a identidade das evidências; falha obrigatória comprovada → `reprovado`; evidência ausente, inválida ou de outra versão → `inconclusivo`; tudo passou → `aprovado`. Política inválida → `inconclusivo`. Só `aprovado` deixa o check verde.
- Em PR, o decisor e a política vêm da **base**, não da candidata: uma candidata não pode aprovar a si mesma mudando a política. Exceção única: a PR que introduz a esteira (bootstrap), sinalizada no relatório e revisada por humano.

### Evidência e credenciais

- Sem trace bruto (pode conter senha e token). A verificação publica resultado por critério, captura da tela inicial e manifesto (SHA esperado, SHAs observados, versão da política, semente dos dados, motivo).
- No CI, senha de semeadura e segredo do JWT são gerados a cada execução e mascarados antes de qualquer uso; não aparecem em log nem em artefato.

### Gabarito

- Gabaritos e variantes com defeitos semeados ficam em repositório privado separado, criado quando o E001 começar, acessível ao executor da avaliação e ao adjudicador, nunca ao checkout do verificador. `esteira/oraculos/` guarda só o que o verificador pode ver.

### Merge

- O GitHub não aplica rulesets nem proteção de branch em repositório privado de conta gratuita (403 verificado em 2026-11-29). O bloqueio pelo GitHub depende de decisão sobre o plano.
- Até lá, regra do laboratório: merge só por `esteira/bin/mesclar.sh`, que exige decisão `aprovado` de execução oficial do PR (não simulação), para o mesmo SHA do head, e mescla com `--match-head-commit`. Novo push exige nova aprovação.
