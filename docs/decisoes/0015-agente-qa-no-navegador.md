# 0015 — Agente QA no navegador

- **Data:** 2026-12-06
- **Estado:** aceita

## Contexto

O objetivo central do laboratório é um agente em nuvem que faça o trabalho de QA de uma empresa: usar o sistema pelo navegador como uma pessoa, testar o que o card pede e o que pode quebrar em volta, avaliar a interface e juntar evidências. O verificador da fase 7 (decisão 0012) roda um roteiro fechado e deixou para depois a navegação interativa e as capturas, porque o agente precisa da chave do modelo e de um preview vivo ao mesmo tempo, e a decisão 0004 não deixa código da candidata rodar onde há segredo.

Na Meetal cada PR tem um preview com URL própria: o agente só recebe o link, e o preview já é outra máquina. No laboratório não há preview por PR; ele é simulado dentro do job.

A divisão do trabalho segue a de uma empresa: o code review fica com outro agente, na fase 6, e o QA testa a partir do aceite, sem ler o código.

## Decisão

- **Workflow `qa-agente`, fase 7, disparo manual** com o card em "Ready to test". Confere o mesmo que o verificador: aceite confirmado pelo porteiro, PR aberto único da branch do card e execução oficial da esteira no head com decisão aprovada.
- **Modelo:** Opus (`claude-opus-5-5`, esforço médio), num loop de ferramentas: uma ação por vez, a captura volta ao modelo como imagem, cache no último bloco da conversa.
- **O que o agente lê:** o aceite, o título e a descrição do PR e só os nomes dos arquivos alterados. Nunca o código. O esperado vem do aceite.
- **Ferramentas:** abrir caminho, entrar com um perfil sintético (o login é feito pelo navegador; a senha nunca passa pelo modelo), sair, ver a estrutura acessível da tela, clicar por papel e nome, preencher e selecionar por rótulo, tecla, rolar, trocar entre desktop e celular, esperar, capturar e concluir. Cada resposta traz o caminho, o perfil, os erros de console e as requisições com falha.
- **Exceção à decisão 0004, só no laboratório:** o preview da candidata roda na mesma VM do runner que o agente. O que reduz o alcance:
  - o navegador roda num contêiner sem chave, só na rede interna e isolada do preview, sem porta, sem privilégios e com a raiz só de leitura;
  - o navegador fala com o agente por stdin/stdout, com cada mensagem limitada antes de virar JSON;
  - o processo do navegador é iniciado com ambiente explícito, sem a chave do modelo, que só existe no passo do agente;
  - aceite e PR são lidos num passo anterior, sem a chave do modelo;
  - só disparo manual, nunca para PR de fork.
- **Veredito em código.** O modelo relata, por critério, o perfil, o resultado, como testou, o que observou e as capturas. "Passou" ou "falhou" só valem com captura do mesmo perfil, tirada depois de login bem-sucedido (se o critério é autenticado) e depois de alguma interação naquela sessão; senão o critério fica "não verificado". Todos passaram: aprovado; algum falhou: reprovado; senão, inconclusivo. Relatório fora do formato volta ao modelo uma vez para correção.
- **Orçamento da sessão:** tetos de turnos, ações, capturas, tempo e custo estimado. Perto do teto, o agente recebe o pedido de concluir; se não concluir, a rodada fica inconclusiva com o que foi registrado.
- **Publicação:** um comentário novo no card por rodada, com o relatório e as capturas anexadas pelo upload do Linear, e um resumo no PR com o link. O `run_id` identifica a rodada nos dois; republicar atualiza o comentário dela. Se o PR ou o aceite mudou antes da publicação, o comentário avisa que trata de uma versão anterior. Se uma captura não sobe, o relatório sai mesmo assim. O bot não move o card.
- **Observatório:** um evento com custo por chamada ao modelo, mais o evento de resumo da rodada, na fase "verifica".

## Limites

- **Sem o sandbox interno do Chromium** (exige o perfil seccomp do Playwright, ainda pendente). Um navegador comprometido pela página da candidata fica preso num contêiner sem chave e sem rede para fora, mas pode adulterar as próprias observações e capturas: o veredito confere a consistência dos registros, e os dois vêm da mesma sessão.
- **A VM é compartilhada.** O isolamento entre a candidata e a chave do modelo é o dos contêineres; quem abre PR aqui já tem escrita no repositório. A chave deve ter limite de gasto.
- **As capturas passam do job do agente ao publicador por artefato.** O repositório é público: os dados são sintéticos e a retenção é de um dia.
- **O agente pode errar a leitura da tela.** O relatório é consultivo e traz as capturas para conferir.

## Na Meetal

O passo que sobe o preview vira o link do preview do PR, e a rota do navegador passa a aceitar só aquela origem. A exceção à 0004 deixa de existir, porque o preview é outra máquina.
