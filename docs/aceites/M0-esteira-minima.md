# M0 — Esteira mínima

> Contrato de entrada da fatia M0. Revisão 2 (2026-11-29), após a primeira revisão de implementação: C1 com prazo explícito, C6 exigido por evidência estruturada, C9 cobrindo evidência malformada e de outra tentativa, C10 separando semente planejada e observada. Fica no repositório até o time LAB existir no Linear; então vira o bloco de aceite do card.

## Objetivo

A esteira roda de ponta a ponta sobre o app: candidata identificada, ambiente efêmero no runner, smoke com evidência e decisão pela política com resultado **aprovado**, **reprovado** ou **inconclusivo**.

## Escopo

**Entra**

- Compose com `db` (Postgres 16), `api` (FastAPI) e `web` (build do React servido por nginx, com proxy `/api` para a API). Portas locais só em 127.0.0.1: 41080 (web), 41000 (api), 41432 (db).
- API: `GET /api/health`, `GET /api/version`, `POST /api/auth/login`, `GET /api/me`.
- Semeadura determinística: duas empresas fictícias (Kits Alfa e Kits Beta), uma filial cada, dois usuários por empresa (perfis `operador` e `consulta`). A senha dos usuários vem de `LAB_SENHA_SEED`; no CI é gerada a cada execução.
- Front: login; tela inicial com usuário, empresa e perfil; rodapé com o SHA curto do build do front.
- Esteira no CI: jobs `backend`, `frontend`, `verificacao` e `decisao`, aplicando `esteira/politicas/avanco.toml`.
- Decisões 0001 a 0004, `AGENTS.md` atualizado, README de `esteira/` corrigido.

**Fica de fora:** produtos, estoque e pedidos (M1); flags; segunda filial; cadastro pela interface; fila de merge.

## Critérios (dado → ação → esperado)

| # | Dado | Ação | Esperado |
|---|---|---|---|
| C1 | API em execução e banco acessível | `GET /api/health` | 200 com banco ok. Com a API de pé, banco que recusa, que aceita a conexão e não responde, ou checagem que demora a concluir: 503 em até 5 s, sem acumular checagens pendentes. Chamadas simultâneas com o banco saudável compartilham a mesma checagem e recebem 200. Banco indisponível antes de a API subir é falta de prontidão (C9). |
| C2 | Build com `BUILD_SHA=X` | `GET /api/version` | `sha = X` |
| C3 | Usuário semeado | Login com senha certa | 200 e token. Senha errada e usuário inexistente devolvem o mesmo status (401) e o mesmo corpo. Senha acima de 72 bytes devolve 422, sem ecoar o valor. |
| C4 | Token emitido para usuário da empresa A (testado nas duas empresas) | `GET /api/me` | Usuário, empresa A e perfil. Sem token, token adulterado, expirado, sem `exp` ou com empresa trocada: 401. |
| C5 | Banco semeado | Semear de novo | Mesmos IDs, vínculos, perfis e contagens; nenhum registro duplicado; hashes não regravados. |
| C6 | Ambiente da candidata no ar | Login válido no navegador | Tela inicial com usuário, empresa e perfil certos; rodapé com o SHA curto, e o SHA completo do build do front igual ao da candidata. A aprovação exige evidência estruturada de que C6 executou e passou, com evidência positiva de cada afirmação: usuário, empresa, perfil, SHA completo e SHA curto. |
| C7 | Candidata correta | Execução da esteira | Decisão `aprovado`. |
| C8 | Falha de asserção comprovada (afirmação avaliada e não aprovada, ou `AssertionError` na execução do teste) ou falha de lint, typecheck ou build | Execução da esteira | Decisão `reprovado`. |
| C9 | Versão servida diferente da candidata; ambiente sem prontidão no prazo da política; teste pulado, interrompido ou com erro que não é asserção; evidência obrigatória ausente, malformada, de outro job, de outra versão ou de outra tentativa; manifesto ausente ou divergente | Execução da esteira | Decisão `inconclusivo`: check `decisao` vermelho com motivo explícito. |
| C10 | Qualquer execução da verificação que consiga finalizar | Fim da execução | Manifesto vinculado ao resultado por hash, com SHA esperado, execução e tentativa, SHAs observados, versão da política, semente planejada e observada, resultado por critério e motivo; captura da tela inicial quando disponível. Sem trace nem log bruto. |

## Invariantes

- `/me` nunca devolve dado de outra empresa.
- Senha e token nunca aparecem em log nem em artefato; no CI, ambos são mascarados.
- Segredos só por variável de ambiente.

## Risco

Baixo: infraestrutura do laboratório.

## Como C8 e C9 são provados

- Testes unitários do decisor e do classificador cobrem a tabela de decisão, inclusive evidência malformada, de outra tentativa e manifesto divergente.
- O plugin do pytest e os reporters do Vitest e do Playwright foram exercitados com testes descartáveis: asserção → reprovado; erro de outro tipo, setup quebrado ou erro de navegação → inconclusivo.
- Depois do merge, disparos manuais da esteira com `simular` = `falha`, `versao-errada` e `ambiente-fora` provam o encadeamento real. São marcados como simulação e não autorizam merge.
- C9 exige check `decisao` vermelho com motivo. Com o repositório público (desde 2026-11-29), o ruleset da branch padrão exige PR e bloqueia a falha desse check; o conteúdo da decisão (aprovado, execução oficial, tentativa, simulação, controles vigentes) é conferido pelo `mesclar.sh`, obrigatório pelo procedimento da decisão 0004.
