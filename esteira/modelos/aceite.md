# Modelo do aceite

O aceite é o contrato de entrada de um card: o que precisa ser verdade para a mudança estar pronta. O analista do card rascunha neste formato, o humano revisa e confirma, e tudo que vem depois (testes, verificação, relatório) parte dele.

## Critérios

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| C1 | Situação inicial, com os dados que importam | O que o usuário ou o sistema faz | Resultado observável, com valores e mensagens quando houver |

Regras de escrita:

- Um comportamento por critério; IDs C1, C2, … sem repetir.
- O **esperado** é observável por quem está de fora: resposta, tela, registro. Nada de "funciona corretamente".
- Inclua os casos que mais quebram: limite, vazio, duplicado, sem permissão, concorrência.
- Regra que já existe no sistema e não pode mudar vira critério também.

## Fora do escopo

O que este card deliberadamente não faz.

## Passos de reprodução (só em defeito)

Passos numerados que mostram o defeito hoje, com o resultado atual e o esperado.
