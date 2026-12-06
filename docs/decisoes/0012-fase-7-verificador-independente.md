# 0012 — Fase 7: o verificador independente

- **Data:** 2026-12-05
- **Estado:** aceita

## Contexto

A fase 7 verifica a versão num preview com dados sintéticos, por um verificador que não é quem implementou e que não pode escrever no código. O desenho pede um agente com navegador. Um agente que navega precisa da chave do modelo e de um preview vivo da candidata ao mesmo tempo, e os runners do GitHub não se enxergam. Pôr os dois na mesma máquina quebraria a fronteira da decisão 0004: código da candidata nunca roda onde há segredo.

## Decisão

- **O agente escreve, o navegador executa, o código julga.** O verificador é dividido em três papéis, cada um num job, com uma credencial só:
  1. **Roteiro (agente).** Num job com a chave de leitura do Linear e a do modelo, e sem nenhum código da candidata rodando, o agente lê o aceite confirmado e o código da versão (como texto, só para achar os elementos) e escreve o roteiro: uma lista fechada de ações (`abrir`, `clicar`, `preencher`, `tecla`) e asserções (`esperar_visivel`, `esperar_ausente`, `esperar_texto`, `esperar_caminho`, `geometria`, `sem_sobreposicao`), um cenário por critério. Critério que não aparece no navegador vai para "fora do navegador", com um motivo de uma lista fechada. O roteiro é dado, não código, e é conferido antes de seguir (`esteira/bin/roteiro.py`), inclusive no tamanho.
     - **O roteiro é público por desenho.** Só tem localizadores, textos de interface, dados sintéticos e códigos; não tem título, descrição nem prosa do card. Por isso segue como artefato da execução. O hash dele segue como saída do job e amarra o que o executor roda e o que o publicador julga. Isso só vale para cards cujo conteúdo possa ser público, como os do laboratório, com dados sintéticos: os textos esperados podem repetir trechos do aceite. Antes de sair, o roteiro é conferido contra as duas chaves do passo.
  2. **Execução (sem chave nenhuma).** O único job que roda código da candidata não tem environment nem segredo, e o token só lê. O compose é o da `main` (`esteira/verificador/compose.yml`): a candidata entra só pelos contextos de build.
     - A imagem do navegador (Playwright, da `main`) é construída antes de qualquer build da candidata, e o job confere que ela não mudou antes de rodar.
     - O build da candidata tem rede, para as dependências.
     - O preview (banco, API, front) e o navegador rodam numa rede Docker interna com o gateway isolado: sem saída para fora, sem porta no host e sem endereço da bridge no host, para não alcançar serviços do runner. O job confere a rede antes de rodar.
     - O navegador roda com o usuário comum da imagem, sem capabilities, sem ganho de privilégio e com a raiz só de leitura. Só aceita requisições ao próprio preview e bloqueia service workers.
     - O login é pela tela, com os usuários sintéticos por perfil; a senha é gerada a cada execução e nunca passa pelo modelo.
     - Antes do roteiro, confere que a API e o front servem o SHA da candidata.
     - Só o tempo esgotado conta como observação da página; página fechada ou erro do navegador viram erro do executor, nunca "falhou"
  3. **Julgamento e relatório (publicador).** O roteiro e o resultado são lidos pela API, em memória e com limite de tamanho; nada é extraído em disco. O resultado vem de uma máquina que rodou a candidata: é lido como dado e conferido contra o roteiro (mesma execução, mesmo SHA, mesmo hash de roteiro, mesmos cenários e passos, só códigos conhecidos, medidas numéricas, prontidão e identidade coerentes). O julgamento é determinístico: um critério passa quando todos os cenários dele terminam com todas as asserções aprovadas; falha quando alguma asserção foi avaliada e não aprovou; fica "não verificado" quando o alvo não foi achado, uma ação falhou ou o login não entrou. O geral só é "aprovado" com todos os critérios conferidos no navegador: critério fora do navegador deixa o geral inconclusivo. O relatório vai para um comentário único no card.
- **O gesto humano é o "Ready to test".** O dev move o card para essa coluna. O verificador só começa com: PR aberto único na branch do card, execução oficial da esteira no head com decisão aprovada, e aceite confirmado pelo porteiro. Disparo manual pelo card e agenda que liga com `VERIFICADOR_AGENDA=ligada`.
- **Reserva antes do modelo.** O comentário do card guarda o histórico das reservas (versão, contrato do aceite, execução), a mais recente por último. Uma verificação por versão e aceite (a não ser que se peça para repetir) e no máximo cinco por card. A reserva é gravada antes da chamada ao modelo, depois de reconferir o card e a execução da esteira que a descoberta achou. Antes de publicar, o publicador confere que a reserva vigente é a dele, que o card segue em verificação, que o aceite não mudou e segue confirmado pelo porteiro, que o PR não avançou e que a execução e a tentativa da esteira seguem as vigentes e aprovadas. Se algo mudou, a verificação é registrada como superada.
- **O bot não move o card.** A pessoa lê o relatório e move para "Test Approved (QA)" ou "Test Failed (QA)".
- **Sem commit status.** O resultado depende do SHA e do aceite no Linear; um status verde ficaria velho quando o aceite mudasse sem commit novo. A visibilidade é o comentário no card, a execução e o observatório.

## O que fica de fora

- **Navegação interativa do agente.** Exige um intermediário autenticado e efêmero entre o navegador, que fica com o preview na máquina sem chaves, e o modelo, em outra máquina. Entra quando roteiros fixos se mostrarem curtos demais.
- **Capturas de tela.** Os pixels são da candidata e os artefatos são públicos. O relatório é estruturado. Capturas entram para cenários controlados, quando fizerem falta.
- **Sandbox interno do Chromium.** Exige o perfil seccomp do Playwright (ou a capability SYS_ADMIN, que não entra). Até lá, o isolamento é o do contêiner (acima), e um Chromium comprometido pela página da candidata poderia forjar o próprio resultado. Por isso a agenda fica travada no código (`navegador_sandbox` na configuração): sem o sandbox, só o disparo manual, para um PR que alguém já olhou.
- **Comparação de pixels entre versões e invariantes automáticos.** A geometria entra só por alvo nomeado no roteiro.

## Limites

- O roteiro público depende de o agente seguir a instrução de não pôr prosa do card nele. A conferência fecha o formato (sem campos livres além de alvo, texto esperado e valor, todos curtos), mas não lê intenção.
- O agente lê o código da candidata para achar os elementos. Um código feito para enganar pode induzir um roteiro fraco; o roteiro é conferido no formato, e o esperado tem de vir do aceite. O relatório é consultivo.
- O build da candidata tem rede: o que o build baixar fica na imagem, mas a conectividade do build não passa para o contêiner em execução.
- Um alvo mal escolhido deixa o critério "não verificado", não reprovado: o verificador só reprova com asserção avaliada.
- Nada disto rodou com as chaves reais. O executor rodou de ponta a ponta no Docker local, com roteiro escrito à mão: rede interna com gateway isolado (sem saída e sem acesso ao host), navegador com usuário comum, um critério aprovado, um reprovado por asserção e um não verificado por alvo ausente.

## Sequência

1. Depois das fases 1, 3, 5 e 6 na `main`, disparar à mão para um card em "Ready to test".
2. Provar: critério que passa; asserção que falha; alvo ausente; aceite alterado durante a verificação; PR que avança; repetição pedida; teto; e, no runner, a rede interna com gateway isolado.
3. Trazer o perfil seccomp do Playwright, fixado na versão da imagem e revisado junto com os controles, ligar `navegador_sandbox` e validar `chromium_sandbox` no runner.
4. Só então ligar a agenda.
