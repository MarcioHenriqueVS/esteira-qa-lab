# 0001 — Estoque: estados do pedido e invariantes

- **Data:** 2026-11-29
- **Estado:** aceita (aplica-se a partir do M1)

## Contexto

O app de exemplo precisa de regras de estoque que gerem oráculos claros, inclusive sob concorrência, sem exceções que enfraqueçam a verificação.

## Decisão

- **Em mãos** = soma dos movimentos de estoque da filial (entrada, saída, ajuste).
- **Disponível** = em mãos − reservas ativas.
- Ciclo do pedido: `rascunho → confirmado → faturado`; cancelamento só a partir de `rascunho` ou `confirmado`. `faturado` é terminal.
- Confirmar cria a reserva; cancelar um confirmado libera a reserva; faturar consome a reserva e registra a saída física na mesma transação.
- Não existe estoque negativo, nem exceção por perfil.
- Duas operações disputando a última unidade disponível: no máximo uma vence; o estado final precisa ser consistente (testado em Postgres real, com duas conexões).
- Repetir uma confirmação já aplicada não cria nova reserva.

## Alternativas consideradas

- Permitir negativo por perfil: rejeitada no início, porque introduz uma segunda política para explicar cada falha.
- Estorno de faturado: adiado; se entrar, precisa de operação compensatória especificada, inclusive para recebíveis já pagos.

## Consequências

Regras de cálculo em funções puras (bom para propriedade e mutação) e garantia de concorrência demonstrada na transação do banco.
