# Instruções para agentes neste repositório

- Responda e documente em português do Brasil.
- Este é um laboratório: o objetivo é aprender e medir. Registre o que for tentado em `docs/experimentos/`, inclusive o que não funcionou.
- Nunca traga código, dados ou segredos de sistemas reais para cá. Dados de teste são sempre sintéticos.

## Guias de implementação

- Código do app segue `docs/guias/frontend.md` (React + Vite) e `docs/guias/backend.md` (FastAPI + PostgreSQL). Cada regra tem um ID (`FE-n`, `BE-n`) e uma forma de conferir; a revisão de uma mudança aponta o ID da regra violada.

## Contrato e testes

- **Aceite antes da implementação.** Cada fatia tem o aceite em `docs/aceites/` (ou no card do Linear, quando existir). Mudança no resultado esperado gera nova revisão do aceite.
- Testes saem dos critérios de aceite, não do código. Alterar uma asserção ou uma referência visual exige o motivo registrado no commit.
- O oráculo é independente: o esperado vem do aceite, de exemplos aprovados ou de referência independente, nunca da função testada.

## Implementação a partir de um card

Decisão 0008. Vale para qualquer pessoa ou agente que implemente um card.

- O contrato é o aceite confirmado no card do Linear: a seção `Aceite` da descrição, com o registro "Aceite confirmado" do porteiro. Card sem esse registro ainda não está pronto para implementar.
- Um card por branch e por PR. A branch chama-se `LAB-<n>-descricao-curta`.
- Ao começar, o card vai para In Progress.
- Cada critério do aceite tem pelo menos um teste que o cita: `@pytest.mark.criterio("LAB-12", "C1")` no pytest; prefixo `[LAB-12 C1]` no título do teste, no Vitest e no Playwright.
- Em defeito, a correção vem com um teste de regressão que falha sem ela. Confira isso antes de abrir o PR e diga no PR como conferiu.
- Se o esperado mudar, não ajuste o teste por conta própria: o aceite é editado no card, que volta para Backlog e depois para Todo, para nova confirmação.
- O PR segue o modelo de `.github/pull_request_template.md`. O aceite não é copiado para o PR.
- Se a esteira listar itens da resolução de conflito no PR (decisão 0010), quem confirma com `/conferi` é uma pessoa, depois de olhar cada item. Agente não confirma: mostra o item a quem vai conferir.
- A triagem de falha, a explicação de conflito e a revisão pelo guia que a esteira publica são consultivas (decisões 0011 e 0014): aplique o que fizer sentido. Não enfraqueça, pule nem remova um teste para o CI passar.
- Com o PR pronto e a esteira aprovada, o card vai para "Ready to test": o verificador independente confere o aceite no navegador (decisão 0012) e o agente QA usa o sistema pela tela e relata com capturas (decisão 0015). Quem move o card depois do relatório é uma pessoa.
- Agente não mescla PR, não contorna ruleset e não aplica ruleset. Mexer em controle (`.github/CODEOWNERS`) exige a autorização explícita do dono (decisão 0013).

## Evidência e esteira

- O status de uma verificação vem de artefatos executados, nunca de afirmação do agente.
- Toda execução registra candidata (SHA), aceite, versão da política e semente dos dados. Ambiente indisponível ou versão divergente produz resultado inconclusivo.
- Políticas, instruções de agentes e rubricas são configuração versionada: mudança nelas é mudança de comportamento da esteira e precisa de justificativa no commit.
- Sem trace bruto de navegador nos artefatos: pode carregar senha e token.

## Gabarito

- Gabaritos e variantes com defeitos semeados ficam em repositório privado separado, nunca neste. Defeitos semeados rodam em cópias descartáveis; o registro do experimento preserva a identidade da variante, o esperado e a prova executada.

## Merge

- Merge só por `esteira/bin/mesclar.sh` (decisão 0004): exige decisão `aprovado` da execução oficial mais recente do PR para o SHA atual.
- PR que altera controles da esteira (lista na decisão 0004) exige `--controles-revisados=<sha>`, que representa revisão humana explícita: nunca passe essa flag sem a revisão ter acontecido.
