# Modelo do aceite

O aceite é o contrato de entrada de um card: o que precisa ser verdade para a mudança estar pronta. Ele fica **na descrição do card**, no formato abaixo. O analista do card rascunha, o humano revisa, ajusta e confirma movendo o card para Todo, e tudo que vem depois (testes, verificação, relatório) parte dele.

O porteiro do aceite lê exatamente esta estrutura: um título `Aceite`, a tabela logo abaixo e, dentro da mesma seção, os subtítulos `Fora do escopo` e `Passos de reprodução`.

```markdown
## Aceite

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| C1 | Situação inicial, com os dados que importam | O que o usuário ou o sistema faz | Resultado observável, com valores e mensagens quando houver |

### Fora do escopo

- O que este card deliberadamente não faz.

### Passos de reprodução

1. Só em defeito: passos numerados que mostram o defeito hoje, com o resultado atual e o esperado.
```

## Regras de escrita

- Um comportamento por critério; IDs C1, C2, … sem repetir.
- O **esperado** é observável por quem está de fora: resposta, tela, registro. Nada de "funciona corretamente".
- Inclua os casos que mais quebram: limite, vazio, duplicado, sem permissão, concorrência.
- Regra que já existe no sistema e não pode mudar vira critério também.

## O que o porteiro exige para o card ficar em Todo

- O card tem prioridade.
- A descrição tem uma única seção `Aceite`, com pelo menos um critério.
- Cada critério tem ID no formato C1, C2, …, sem repetir, e Dado, Ação e Esperado preenchidos.
- Card com o rótulo Bug (ou defeito) tem pelo menos um passo de reprodução.
