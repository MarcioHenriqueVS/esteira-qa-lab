# Esteira

Configuração versionada da esteira, separada por tipo de regra:

- `politicas/`: risco, trilhas, checks obrigatórios, política de avanço, prazos e limites. Consumida por bots como configuração.
- `agentes/`: instruções, ferramentas permitidas, modelo e orçamento de cada papel (analista técnico, redator de aceite, planejador de verificação, verificador independente, revisor, triador de falhas, observador). Consumida por agentes; mudança exige requalificação.
- `oraculos/`: dados sintéticos versionados, modelos de referência, rubricas e gabaritos (com defeitos semeados e controles) para medir a própria esteira.
