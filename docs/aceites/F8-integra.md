# Aceite F8 — Integrar

> Contrato de entrada da fase 8. Revisão 1 (2026-12-05). Desenho na decisão 0013.

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| I1 | Qualquer arquivo do repositório | Classificar como controle | O CODEOWNERS e o `mesclar.sh` dão a mesma resposta; `.github/` inteiro e os lockfiles do CI são controles. |
| I2 | Os rulesets versionados e os ativos no GitHub | `regras.py` | "igual" (0) quando o ativo é o versionado por inteiro; "diferente" (1), campo a campo, inclusive parâmetro que o arquivo não declara; "incompleta" (3) quando a leitura não mostra quem pode contornar. Nunca altera nada. |
| I3 | Execução do `esteira` | Job de decisão | Chama-se `decisao` só no PR para a `main`; `decisao-main` no push e `decisao-manual` no disparo manual. |
| I4 | Rulesets aplicados (com OK) | PR comum com a decisão verde | Entra pelo botão, só em squash. |
| I5 | Rulesets aplicados | PR que mexe em controle, com a decisão verde | Só entra com a autorização explícita do dono (contornar o ruleset dos controles). |
| I6 | Rulesets aplicados | PR com a decisão vermelha | Bloqueado, inclusive para o admin. |
| I7 | Rulesets aplicados | Disparo manual do `esteira` na branch do PR | O check `decisao` do PR não muda. |

I1 a I3 são cobertos por `esteira/tests/test_regras.py` e pelo `esteira.yml`. I4 a I7 são provados depois de aplicar os rulesets, com o OK do dono, na sequência da decisão 0013.
