# App de exemplo

Distribuidora fictícia de kits para oficinas, com várias empresas isoladas entre si. É o alvo dos experimentos da esteira.

Stack: API em FastAPI (`backend/`), front em React com Vite e TypeScript (`frontend/`), banco PostgreSQL, tudo em Docker Compose (`docker-compose.yml` na raiz).

Tem, de propósito, o que torna QA difícil num sistema real: regras de negócio com dinheiro e estoque, permissões por perfil, isolamento entre empresas, telas com estados variados e uma integração externa simulada. As fatias e o que cada uma entrega estão em `docs/aceites/`.

## Estado

M0: health, versão, login, `/me`, duas empresas sintéticas, tela de login e tela inicial.
