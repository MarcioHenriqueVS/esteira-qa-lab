# Guia de implementação — backend (FastAPI + PostgreSQL)

> Régua para quem implementa e para a IA que confere uma mudança no `app/backend`. Cada regra tem um ID e
> uma verificação objetiva: a revisão aponta o ID da regra violada. Vale para código novo; o que já existe
> converge quando for tocado (o M0 ainda vive em `main.py`; o primeiro domínio novo já nasce na estrutura de
> BE-10). Stack: FastAPI, Pydantic, SQLAlchemy 2, Alembic, PostgreSQL, pytest, ruff. Decisões de domínio em
> `docs/decisoes/` (0001 estoque, 0002 identidade e autorização, 0003 dinheiro e tempo).

## Invariantes

Violar uma destas não é "fora do padrão": é defeito.

| ID | Invariante | Como conferir |
|---|---|---|
| BE-1 | **A API é o único caminho até os dados.** O front não fala com o banco; nenhuma rota devolve linha crua do banco: a resposta é um schema de saída (Pydantic) com só os campos permitidos. | Rota que devolve modelo SQLAlchemy ou `dict` montado à mão é desvio. |
| BE-2 | **Regra de negócio no código, garantia no banco.** Regras e cálculos ficam no service; o banco reforça o que não pode quebrar nunca, com `CHECK`, `UNIQUE` e `FK` (ex.: estoque nunca negativo, decisão 0001). Trigger só com motivo escrito em decisão. | Constraint correspondente na migration; teste que tenta violar e recebe erro. |
| BE-3 | **Autorização em toda rota.** Toda rota de negócio depende do usuário autenticado (`Depends`) e confere o perfil exigido; rota pública é declarada como tal no código. | Busca por rota sem a dependência de usuário; teste sem token → 401 e com perfil errado → 403. |
| BE-4 | **Ator e empresa vêm do token, nunca do corpo.** O filtro por empresa é aplicado na consulta (repository); recurso de outra empresa responde **404**, igual a inexistente (decisão 0002). | Teste: usuário da empresa A pede recurso da empresa B → 404, sem efeito. |
| BE-5 | **Entrada validada na borda.** Pydantic com `extra="forbid"`, tamanhos máximos em texto, faixas em número, enum para valores fechados; mensagens em português. | Teste com campo a mais, texto longo e número fora da faixa → 422 com o campo. |
| BE-6 | **Uma transação por comando, sem rede dentro.** O service abre uma transação para o comando inteiro; operação que disputa o mesmo registro (reservar estoque, confirmar pedido) trava a linha (`SELECT … FOR UPDATE`) ou usa `UPDATE` condicional; nenhuma chamada HTTP ou e-mail dentro da transação. | Teste de concorrência: duas reservas do último item → uma passa, a outra recebe 409. |
| BE-7 | **Operação que pode chegar duas vezes não duplica.** Comando sensível (confirmar pedido, baixar estoque) é idempotente por chave enviada pelo cliente ou por identidade natural; repetir devolve o mesmo resultado, sem segundo efeito. | Teste: mesma requisição duas vezes → um efeito só. |
| BE-8 | **Listas têm teto.** Toda listagem tem paginação com valor padrão e máximo; ordenação estável (com `id` de desempate). | Teste pedindo acima do máximo → 422 ou o teto aplicado. |
| BE-9 | **Dinheiro em centavos, tempo com fuso.** Valores monetários são `int` de centavos (nunca `float`); eventos são `timestamptz`, com fuso; vencimento é `date`, sem hora; rotina que depende do relógio o recebe por injeção, para teste com relógio fixo (decisão 0003). | Busca por `float`/`Numeric` em valor monetário e por `datetime.now()` sem fuso ou fora da injeção. |

## Organização

| ID | Regra | Como conferir |
|---|---|---|
| BE-10 | **Por domínio, em camadas.** `src/distribuidora/<dominio>/` com `rotas.py` (só HTTP: dependências, validação, chama o service), `servico.py` (regras e transação), `repositorio.py` (SQL e filtro por empresa), `esquemas.py` (Pydantic de entrada e saída). `main.py` só monta a aplicação. Rota não tem SQL; repositório não conhece HTTP. | Import de `sqlalchemy` em `rotas.py`, ou de `fastapi` em `repositorio.py`, é desvio. |
| BE-11 | **Erros por dentro, HTTP na borda.** Service sinaliza falha esperada com exceção de domínio própria (ex.: `EstoqueInsuficiente`), traduzida para status na rota ou num `exception_handler`; nunca `HTTPException` dentro do service. O corpo de erro segue o formato que o app já usa: `{"detail": ...}` (texto em português, ou a lista de campos no 422). | Busca por `HTTPException` fora das rotas e dos tratadores. |
| BE-12 | **Status certos.** 401 sem login, 403 sem permissão, 404 inexistente ou de outra empresa, 409 conflito de estado (estoque, pedido já confirmado), 422 entrada inválida, 500 só para o inesperado, com mensagem genérica, sem stack nem SQL. | Teste por status. |
| BE-13 | **Idioma.** Tabelas, colunas, rotas, enums e mensagens em português (`pedidos`, `/api/pedidos`, `'confirmado'`); termos técnicos em inglês (`service`, `handler`, `token`). | Leitura do diff. |

## Banco e migrations

| ID | Regra | Como conferir |
|---|---|---|
| BE-14 | **Migration é sempre arquivo novo.** Migration já aplicada é imutável; mudança de schema é migration nova do Alembic, revisada no PR; o modelo SQLAlchemy e a migration andam juntos. | Diff que altera migration existente é desvio; `alembic upgrade head` em banco limpo funciona. |
| BE-15 | **Remover coluna em dois passos.** Primeiro o código para de usar; só numa migration seguinte a coluna sai. | Leitura do diff. |
| BE-16 | **Semente determinística.** Dados de exemplo só pela semente (`seed.py`), idempotente: rodar de novo não duplica nem altera o que existe. | Teste de semente rodada duas vezes. |

## Segurança e operação

| ID | Regra | Como conferir |
|---|---|---|
| BE-17 | **Configuração pelo `config.py`.** Toda variável de ambiente é lida pela classe de configuração (prefixo `LAB_`); obrigatória ausente derruba a inicialização com mensagem clara; segredo nunca no código nem em arquivo commitado. | Busca por `os.environ` fora do `config.py`. |
| BE-18 | **Senha e token.** Senha com bcrypt, acima de 72 bytes é 422 sem ecoar o valor; JWT com `exp`; usuário, empresa e perfil do token conferidos no banco a cada requisição; login inválido sempre 401 com a mesma mensagem e o tempo igualado (decisão 0002). | Testes de login do M0. |
| BE-19 | **Nada pessoal no log nem no erro.** Log com ids e códigos; nunca senha, token, e-mail, corpo da requisição nem a mensagem crua de exceção do banco; resposta de erro nunca ecoa o valor recebido. | Teste com senha inválida: a resposta não contém o valor enviado. |
| BE-20 | **Limites da requisição.** Campos de texto com tamanho máximo declarado; sem CORS aberto: o front chega pela mesma origem (nginx em `/api`), e se um dia precisar de CORS, só a origem do front. | Leitura da configuração; busca por `allow_origins=["*"]`. |

## Testes

| ID | Regra | Como conferir |
|---|---|---|
| BE-21 | **Cada regra tem teste que a prova**, inclusive o caso negativo: sem token, perfil errado, outra empresa, entrada inválida, conflito. Teste precisa falhar sem a implementação. | Para cada rota nova, os casos negativos de BE-3, BE-4 e BE-5 existem. |
| BE-22 | **Unitário e integração.** Regra pura em teste unitário; repositório, transação e concorrência em teste de integração com PostgreSQL de verdade (`LAB_DATABASE_URL`), nunca com mock do banco. | `pytest` no job `backend` da esteira, com o banco de serviço. |
| BE-23 | **Teste cita o critério.** `@pytest.mark.criterio("LAB-12", "C1")` em todo teste que cobre um critério do aceite (decisão 0008). | Cada critério do aceite tem um teste que o cita e passa. |
| BE-24 | **Lint e formatação.** `ruff check` e `ruff format --check` verdes. | Job `backend` da esteira. |

## Checklist para a IA conferir uma mudança

- [ ] `ruff check`, `ruff format --check` e `pytest` verdes (o job `backend` da esteira).
- [ ] Rota nova com dependência de usuário, filtro por empresa no repositório e testes de 401, 403 e 404 de outra empresa (BE-3, BE-4, BE-21).
- [ ] Entrada com Pydantic `extra="forbid"` e limites; saída por schema, sem linha crua (BE-1, BE-5).
- [ ] Regra no service, SQL no repositório, HTTP na rota (BE-10, BE-11).
- [ ] Comando que disputa estoque com trava de linha ou `UPDATE` condicional, testado com concorrência (BE-6).
- [ ] Comando que pode repetir é idempotente (BE-7); listagem com teto (BE-8).
- [ ] Dinheiro em centavos, eventos com fuso, vencimento como data (BE-9).
- [ ] Migration nova (nunca editar a antiga) e constraint no banco para a regra crítica (BE-2, BE-14).
- [ ] Nada pessoal em log ou erro (BE-19).
- [ ] Cada critério do aceite do card tem um teste que o cita (BE-23).
