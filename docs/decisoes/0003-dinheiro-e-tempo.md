# 0003 — Contratos de dinheiro e de tempo

- **Data:** 2026-11-29
- **Estado:** aceita (aplica-se a partir do M2)

## Decisão

- Dinheiro sempre em **centavos inteiros**, no banco, na API e no front.
- Na fronteira com o front, valores e totais trafegam como `number` dentro do intervalo de inteiros seguros (`Number.MAX_SAFE_INTEGER`). Se um experimento exigir valores maiores, define-se outro formato de transporte antes.
- A distribuição de centavos entre parcelas e o efeito de desconto e pagamento parcial são definidos no aceite de M2, com exemplo cujo total não divide exatamente.
- Vencimento é **data civil** explícita (sem hora nem fuso). Eventos são **instantes com fuso**.
- Rotinas que dependem do tempo recebem o relógio por injeção, para testes com relógio fixo.

## Consequências

Testes de propriedade sobre somas que precisam fechar e sobre datas de fronteira ficam possíveis sem depender do relógio real.
