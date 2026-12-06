# Guia de implementação — frontend (React + Vite)

> Régua para quem implementa e para a IA que confere uma mudança no `app/frontend`. Cada regra tem um ID e
> uma verificação objetiva: a revisão aponta o ID da regra violada. Vale para código novo; o que já existe
> converge quando for tocado. O app é uma SPA (React, TypeScript, Vite) servida por nginx, que fala só
> com a API em `/api`. Decisões de domínio estão em `docs/decisoes/` (0001 estoque, 0002 identidade e
> autorização, 0003 dinheiro e tempo).

## Princípios

1. **Quem decide é o backend.** A tela valida para ajudar o usuário, mas regra de negócio e autorização são
   da API. Esconder um botão não é autorização.
2. **A tela diz a verdade.** Carregando, vazio, erro e sucesso são estados diferentes; sucesso só aparece com
   a resposta da API; dado de exemplo nunca aparece como real.
3. **Tudo que vem de fora é desconhecido** até passar por uma função que confere a forma: resposta da API,
   parâmetro de URL, `sessionStorage`.
4. **Simples primeiro.** Sem biblioteca nova sem motivo escrito no PR.

## Regras

| ID | Regra | Como conferir |
|---|---|---|
| FE-1 | **Estrutura por domínio.** `src/<dominio>/` reúne a chamada à API, os tipos, os componentes e os testes daquele assunto (ex.: `src/pedidos/`). `App.tsx` só compõe telas; regra de negócio não mora em componente de layout. | Arquivo novo fora de um domínio, ou regra de negócio em `App.tsx`, é desvio. |
| FE-2 | **Componentes pequenos e sem efeito no render.** Componente nunca é declarado dentro de outro; efeito (`useEffect`) tem limpeza quando assina ou agenda algo. | Leitura do diff. |
| FE-3 | **TypeScript estrito.** `strict: true` mantido; sem `any`, sem `as` (exceto `as const`), sem `!` de não-nulo; estado com variantes vira união discriminada, nunca vários booleanos. | `npm run typecheck` verde; busca por `any`, ` as `, `!.` no diff. |
| FE-4 | **Uma porta para a API.** Toda chamada passa pelo módulo de API (`src/api.ts` ou `src/<dominio>/api.ts` usando o mesmo cliente): base `/api`, header `Authorization`, tempo limite com `AbortController` e erro tipado (`ErroApi` com o status). Nenhum `fetch` solto em componente. | Busca por `fetch(` fora dos módulos de API. |
| FE-5 | **Resposta da API é conferida na borda.** Cada função de API devolve um tipo estreito depois de conferir os campos que usa; resposta fora da forma vira erro, nunca um objeto pela metade. | Teste da função com resposta malformada. |
| FE-6 | **Mutação nunca é repetida às cegas.** Sem retry automático de POST/PUT/DELETE; o botão fica desabilitado enquanto a operação está pendente. Quando a API aceitar chave de idempotência, ela é gerada uma vez por intenção e reenviada igual. | Teste: duplo clique gera uma chamada só. |
| FE-7 | **Sessão.** O token fica só em `sessionStorage` (chave `lab.token`, como o app já faz); senha nunca é guardada; sair limpa o token e o estado em memória; 401 da API leva de volta ao login com mensagem; 403 mostra "sem permissão", sem tentar de novo. | Teste do fluxo de sair e do 401. |
| FE-8 | **Estados da tela.** Toda tela com dado remoto tem carregando, vazio, erro com "tentar de novo" e conteúdo; erro de atualização não apaga o dado anterior sem avisar. | Teste de componente por estado. |
| FE-9 | **Formulários.** Todo campo tem `label`; erros por campo em português, com foco no primeiro; valores preservados em erro (menos senha); mensagem geral só para erro sem campo. | Teste com erro de validação vindo da API (422 com campos). |
| FE-10 | **Erros para o usuário.** Status e códigos da API viram mensagens de um catálogo em português (como `mensagemErroLogin`); mensagem técnica, stack ou texto em inglês nunca chegam à tela. | Teste de cada código tratado e de um código desconhecido (mensagem genérica). |
| FE-11 | **Acessibilidade.** Elementos com papel certo (botão é `button`, link é `a`); erro em `role="alert"`; tudo alcançável pelo teclado; foco visível; texto com contraste suficiente. | Testes usam `getByRole`/`getByLabelText`; Playwright navega por teclado no fluxo principal. |
| FE-12 | **Dinheiro, datas e números.** Dinheiro chega em centavos (inteiro) e é formatado com `Intl.NumberFormat('pt-BR', {style: 'currency', currency: 'BRL'})`; instantes chegam em ISO com fuso e são exibidos no fuso do usuário com `Intl.DateTimeFormat`; vencimento é data civil (`AAAA-MM-DD`), exibida sem conversão de fuso; nunca conta de dinheiro em ponto flutuante (decisão 0003). | Busca por `toFixed`/`parseFloat` em valor monetário. |
| FE-13 | **Segurança.** Variável `VITE_*` é pública (vai para o bundle): nada de segredo nela; sem `dangerouslySetInnerHTML`; link externo com `rel="noopener noreferrer"`; nenhum dado pessoal ou token em URL, `console.log` ou mensagem de erro. | Busca no diff e no `dist/` pelo padrão de segredo. |
| FE-14 | **URL guarda o estado compartilhável** (filtro, página, aba), conferida ao ler: parâmetro inválido vira estado explícito, não valor inventado. | Teste com parâmetro inválido. |
| FE-15 | **Testes.** Vitest para lógica e componentes (cada estado de FE-8 e cada caminho de erro); Playwright para o fluxo de ponta a ponta. Teste que cobre um critério do aceite cita o critério no título: `[LAB-12 C1] …` (decisão 0008). Teste precisa falhar sem a implementação. | `npx vitest run` verde; cada critério do aceite tem um teste que o cita. |
| FE-16 | **Dependências.** Versões travadas pelo `package-lock.json`; biblioteca nova justificada no PR; nada de dependência para o que a plataforma já faz (`fetch`, `Intl`, `URLSearchParams`). | Diff do `package.json`. |

## Checklist para a IA conferir uma mudança

- [ ] `npm run typecheck`, `npx vitest run` e `npm run build` verdes (o job `frontend` da esteira).
- [ ] Nenhum `fetch` fora do módulo de API; resposta conferida na borda (FE-4, FE-5).
- [ ] Sem `any`, `as` ou `!` novos (FE-3).
- [ ] Cada tela nova tem os quatro estados e cada um tem teste (FE-8, FE-15).
- [ ] Mensagens em português do catálogo; nenhum texto técnico na tela (FE-10).
- [ ] Formulário com `label`, erro por campo e botão desabilitado enquanto pendente (FE-6, FE-9).
- [ ] Dinheiro em centavos e `Intl` para formatar (FE-12).
- [ ] Nenhum segredo, token ou dado pessoal em `VITE_*`, URL ou log (FE-13).
- [ ] Cada critério do aceite do card tem um teste que o cita (FE-15).
