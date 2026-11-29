# 0002 — Identidade e escopo de autorização

- **Data:** 2026-11-29
- **Estado:** aceita

## Contexto

O laboratório precisa exercitar autenticação, isolamento entre empresas e perfis sem depender de provedor externo.

## Decisão

- Autenticação própria: usuários sintéticos semeados, senha com bcrypt, token JWT (HS256) assinado com segredo vindo de `LAB_JWT_SEGREDO`.
- O token carrega `sub` (usuário), `emp` (empresa), `perfil`, `iat` e `exp`; `exp`, `iat` e `sub` são obrigatórios na leitura.
- A cada requisição, o servidor confere que usuário, empresa e perfil do token batem com o banco; divergência é 401.
- A empresa ativa vem sempre do token, nunca de parâmetro do cliente.
- Login inválido responde sempre 401 com a mesma mensagem, e o tempo é equalizado com um hash fictício quando o usuário não existe.
- Senha acima de 72 bytes é rejeitada na validação (422), sem ecoar o valor.
- Perfis no M0/M1: `operador` e `consulta`; `financeiro` entra no M2.

## Consequências

Credenciais existem só para o laboratório. Cadastro público, recuperação de senha e federação ficam fora até virarem objeto de experimento.
