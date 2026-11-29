# esteira-qa-lab

Laboratório para experimentar, elaborar e validar ideias, fluxos e ferramentas de uma esteira de desenvolvimento e QA com IA: do nascimento de uma tarefa até a mudança observada em produção.

## Para que serve

- Testar na prática os processos desenhados: contrato de entrada, política de avanço, trilhas por risco, verificação independente, evidência por critério, auditoria.
- Comparar abordagens, modelos e configurações de agentes com medição, antes de levar qualquer coisa para um sistema real.
- Errar barato: aqui pode quebrar.

## Regras do laboratório

1. **Nenhum código, dado ou segredo de sistema real.** O app de exemplo é próprio e todos os dados são sintéticos.
2. **Tudo versionado:** políticas, instruções de agentes, rubricas, gabaritos e resultados de experimentos.
3. **Cada experimento tem hipótese, método, critério de sucesso e resultado,** registrados em `docs/experimentos/`.
4. **Agente propõe, bot e política decidem.** Nada que um agente produz tem efeito direto sem passar por teste, regra ou humano.
5. **Segredos só em variáveis do CI ou no ambiente local,** nunca no repositório.

## Estrutura

| Pasta | O que vai ali |
|---|---|
| `app/` | App de exemplo (API + front + banco) usado como alvo dos experimentos |
| `esteira/politicas/` | Política de risco, de avanço, trilhas e checks obrigatórios, como configuração versionada |
| `esteira/agentes/` | Instruções e configuração de cada papel de agente |
| `esteira/oraculos/` | Dados sintéticos, modelos de referência, rubricas e gabaritos de avaliação |
| `.github/workflows/` | Automação: CI, verificação, publicação de resultados |
| `docs/decisoes/` | Decisões de arquitetura e processo |
| `docs/experimentos/` | Registro de cada experimento |

## Estado

Estrutura inicial. Próximo passo: o app de exemplo.
