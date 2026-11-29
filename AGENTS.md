# Instruções para agentes neste repositório

- Responda e documente em português do Brasil.
- Este é um laboratório: o objetivo é aprender e medir. Registre o que for tentado em `docs/experimentos/`, inclusive o que não funcionou.
- Nunca traga código, dados ou segredos de sistemas reais para cá. Dados de teste são sempre sintéticos.

## Contrato e testes

- **Aceite antes da implementação.** Cada fatia tem o aceite em `docs/aceites/` (ou no card do Linear, quando existir). Mudança no resultado esperado gera nova revisão do aceite.
- Testes saem dos critérios de aceite, não do código. Alterar uma asserção ou uma referência visual exige o motivo registrado no commit.
- O oráculo é independente: o esperado vem do aceite, de exemplos aprovados ou de referência independente, nunca da função testada.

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
