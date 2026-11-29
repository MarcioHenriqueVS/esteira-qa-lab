# Esteira

Configuração versionada da esteira, separada por tipo de regra:

- `politicas/`: política de avanço (`avanco.toml`): checks obrigatórios, critérios obrigatórios, manifesto exigido, prazos. Consumida pelo decisor como configuração.
- `bin/`: peças determinísticas da esteira (só biblioteca padrão do Python):
  - `resultado.py` classifica cada job obrigatório a partir de evidência estruturada e, na verificação, gera o manifesto;
  - `pytest_resultado.py` é o plugin do pytest que grava fase, desfecho e tipo da exceção por teste;
  - `decidir.py` aplica a política e decide aprovado, reprovado ou inconclusivo;
  - `mesclar.sh` faz o merge só com decisão aprovada da execução oficial mais recente.
- `agentes/`: instruções, ferramentas permitidas, modelo e orçamento de cada papel (analista técnico, redator de aceite, planejador de verificação, verificador independente, revisor, triador de falhas, observador). Mudança exige requalificação.
- `oraculos/`: dados sintéticos versionados e modelos de referência que o verificador pode ver.
- `tests/`: testes das próprias peças da esteira.

Os coletores do front e do navegador ficam junto dos testes: `app/frontend/vitest-resultado.ts` e `e2e/reporter-resultado.ts`.

Gabaritos e variantes com defeitos semeados **não** ficam aqui: vão para um repositório privado separado, fora do alcance do verificador (decisão 0004).
