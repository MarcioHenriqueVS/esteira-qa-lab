# Esteira

Configuração versionada da esteira, separada por tipo de regra:

- `politicas/`: política de avanço (`avanco.toml`): checks obrigatórios, prazos e limites. Consumida pelo decisor como configuração.
- `bin/`: peças determinísticas da esteira (só biblioteca padrão do Python):
  - `resultado.py` grava o resultado de cada job obrigatório;
  - `decidir.py` aplica a política e decide aprovado, reprovado ou inconclusivo;
  - `manifesto.py` monta o manifesto de evidência da verificação;
  - `mesclar.sh` faz o merge só com decisão aprovada da execução oficial.
- `agentes/`: instruções, ferramentas permitidas, modelo e orçamento de cada papel (analista técnico, redator de aceite, planejador de verificação, verificador independente, revisor, triador de falhas, observador). Mudança exige requalificação.
- `oraculos/`: dados sintéticos versionados e modelos de referência que o verificador pode ver.
- `tests/`: testes das próprias peças da esteira.

Gabaritos e variantes com defeitos semeados **não** ficam aqui: vão para um repositório privado separado, fora do alcance do verificador (decisão 0004).
