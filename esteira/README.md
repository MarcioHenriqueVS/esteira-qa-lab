# Esteira

Configuração versionada da esteira, separada por tipo de regra:

- `politicas/`: política de avanço (`avanco.toml`): checks obrigatórios, critérios obrigatórios, manifesto exigido, prazos. Consumida pelo decisor como configuração.
- `bin/`: peças determinísticas da esteira (só biblioteca padrão do Python):
  - `resultado.py` classifica cada job obrigatório a partir de evidência estruturada e, na verificação, gera o manifesto;
  - `pytest_resultado.py` é o plugin do pytest que grava fase, desfecho e tipo da exceção por teste;
  - `decidir.py` aplica a política e decide aprovado, reprovado ou inconclusivo;
  - `mesclar.sh` faz o merge só com decisão aprovada da execução oficial mais recente;
  - `analista_card.py`, `analise.py` e `linear.py` são os passos do analista do card (decisão 0006): escolher o card, conferir a saída do agente e publicar o comentário único. O passo que chama o modelo é o único com dependência externa (o SDK fixado na configuração do agente);
  - `porteiro_aceite.py` e `aceite.py` são o porteiro do aceite (decisão 0007): leem o aceite na descrição do card, conferem a completude e registram a confirmação ou devolvem o card;
  - `aceite_pr.py` e `github_api.py` são o check do aceite do PR (decisão 0009): conferem a execução da esteira pela API, leem a evidência como dado, leem o card e publicam o status `aceite`;
  - `conflito.py` é a coleta do check de resolução de conflito, e `conflito_pr.py` o lado confiável dele: lê a coleta como dado, confere as confirmações `/conferi` e publica o status `conflito` e o comentário único (decisão 0010);
  - `agente_pr.py` é o agente consultivo do PR: explica os itens do conflito e tria a falha do CI (decisão 0011);
  - `verificador.py`, `roteiro.py` e `navegador.py` são o verificador independente (decisão 0012): o agente escreve o roteiro, o navegador o executa no preview isolado (`esteira/verificador/`) e o publicador julga e publica no card;
  - `regras.py` confere os rulesets ativos contra os versionados em `esteira/regras/`, só leitura (decisão 0013);
  - `linear_permissoes.py` é o exercício de permissões das chaves do Linear (decisão 0005).
- `agentes/`: instruções, formato da saída, modelo e limites de cada agente. Hoje: `analista-card/`. Mudança exige requalificação.
- `modelos/`: modelos de documento da esteira, como o do aceite (`aceite.md`).
- `oraculos/`: dados sintéticos versionados e modelos de referência que o verificador pode ver.
- `tests/`: testes das próprias peças da esteira.

Os coletores do front e do navegador ficam junto dos testes: `app/frontend/vitest-resultado.ts` e `e2e/reporter-resultado.ts`.

Gabaritos e variantes com defeitos semeados **não** ficam aqui: vão para um repositório privado separado, fora do alcance do verificador (decisão 0004).
