# 0013 — Fase 8: integrar com uma regra e um clique

- **Data:** 2026-12-05
- **Estado:** aceita

## Contexto

No desenho, a fase 8 não tem bot nem agente próprios: o ruleset exige a decisão verde e a branch atualizada, e uma pessoa faz o merge pelo GitHub. Hoje a proteção real do merge está no `mesclar.sh` (decisão 0004). O botão do GitHub só vê o ruleset, e o ruleset atual tem brechas que o script cobre:

- qualquer job chamado `decisao`, de qualquer workflow, satisfaz o check obrigatório: o ruleset identifica a integração (GitHub Actions), não o workflow. Um PR que mexe em `.github/workflows/` pode criar o próprio verde; o mesmo vale para um commit status com o nome exigido;
- um disparo manual do `esteira` na branch do PR cria outra check run `decisao` no mesmo SHA, que compete com a do PR;
- o script confere a execução oficial mais recente do PR, a tentativa, o artefato da decisão, a base usada pelo CI e, no modo obrigatório, o aceite na hora do merge. O botão não confere nada disso.

## Decisão

- **Controles com dono.** O `.github/CODEOWNERS` lista os controles da esteira: o que executa os checks obrigatórios, produz evidência, decide ou define quem decide (`.github/` inteiro, `esteira/`, `e2e/`, o compose, as configurações e os lockfiles usados pelo CI). É a mesma lista do `mesclar.sh`, agora ampliada para `.github/` e os lockfiles; um teste confere que os dois classificam igual cada arquivo do repositório.
- **Dois rulesets como código**, em `esteira/regras/`:
  - **"main protegida pela esteira"** (o atual): PR obrigatório, check `decisao` estrito, sem ninguém que contorne, e só squash (um card por PR, como o `mesclar.sh` já faz).
  - **"controles exigem autorização explícita"**: aprovação de code owner nos PRs que mexem em controle, e só neles; o papel admin pode contornar, em PR. Como o dono dos controles é também o autor dos PRs, um PR de controle só entra com o "merge sem esperar os requisitos" marcado por ele. Isso é a **autorização explícita do autor**, o gesto que hoje é o `--controles-revisados`; não é revisão independente. Os rulesets se agregam e o contorno vale por ruleset: contornar o segundo não contorna a decisão obrigatória do primeiro.
- **Conferência só de leitura.** `esteira/bin/regras.py` compara por inteiro os campos de política dos rulesets do repositório com os arquivos versionados. Um parâmetro a mais devolvido pelo GitHub conta como diferença. Se a leitura não trouxer quem pode contornar, ou trouxer algo que não é uma lista, a conferência fica incompleta.
- **`decisao` é só do PR oficial.** No `esteira`, o job de decisão se chama `decisao` só no `pull_request` para a `main`; no push da `main` é `decisao-main` e no disparo manual, `decisao-manual`. Um disparo manual não compete mais com o check do PR.
- **O `mesclar.sh` continua obrigatório** até a troca pelo botão ser provada. O merge continua humano.

## Para trocar o `mesclar.sh` pelo botão

1. Com o OK do dono do repositório, aplicar os dois rulesets:

   ```bash
   gh api -X PUT repos/MarcioHenriqueVS/esteira-qa-lab/rulesets/28351438 --input esteira/regras/main.json
   gh api -X POST repos/MarcioHenriqueVS/esteira-qa-lab/rulesets --input esteira/regras/controles.json
   GH_TOKEN=$(gh auth token) python3 esteira/bin/regras.py   # tem de sair 0 ("igual"), não 3 ("incompleta")
   ```

2. Provar a matriz, com PRs de teste: PR comum verde entra pelo botão; PR de controle verde só entra com a autorização explícita; PR vermelho fica bloqueado inclusive para o admin; um disparo manual na branch do PR não mexe no check `decisao`.
3. Decidir, com o OK dele, o que fazer com o que o botão ainda não confere: a execução oficial e a tentativa (o modo estrito usa a check run mais recente com o nome), a evidência e o aceite na hora do merge. Até lá, o `mesclar.sh` fica.

## Limites

- A lista de controles é uma camada de revisão, não de isolamento: testes, código da candidata e dependências continuam rodando nos jobs que produzem evidência (decisão 0004).
- O ruleset vincula o check à integração GitHub Actions, não a um workflow. Fora dos controles, nenhum workflow da candidata muda, e é isso que o code owner protege.
- A esteira roda quando o PR para a `main` é aberto, reaberto ou recebe push. Trocar a base de um PR já aberto para a `main` não dispara nada, e o check `decisao` fica pendente: o procedimento é fechar e reabrir o PR (ou fazer um push). Ouvir a edição do PR não resolve com segurança: um job pulado conta como check aprovado.
- O aceite obrigatório no botão exige que o status `aceite` acompanhe as mudanças do card; mesmo com reconferência, a atualização é assíncrona e sobra uma janela. Fica para quando o aceite sair da observação.
