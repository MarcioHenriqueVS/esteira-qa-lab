# 0015 — Agente QA no navegador

- **Data:** 2026-12-06
- **Estado:** aceita

## Contexto

O objetivo central do laboratório é um agente em nuvem que faça o trabalho de QA de uma empresa: usar o sistema pelo navegador como uma pessoa, testar o que o card pede e o que pode quebrar em volta, avaliar a interface e juntar evidências. O verificador da fase 7 (decisão 0012) roda um roteiro fechado e deixou para depois a navegação interativa e as capturas, porque o agente precisa da chave do modelo e de um preview vivo ao mesmo tempo, e a decisão 0004 não deixa código da candidata rodar onde há segredo.

Na Meetal cada PR tem um preview com URL própria: o agente só recebe o link, e o preview já é outra máquina. No laboratório não há preview por PR; ele é simulado dentro do job.

A divisão do trabalho segue a de uma empresa: o code review fica com outro agente, na fase 6. O QA trabalha como um QA experiente: lê o código e o diff para entender a mudança e direcionar os testes, consulta o banco para escolher dados e usuários e confirmar efeitos, e entra como qualquer usuário. O esperado continua vindo do aceite.

## Decisão

- **Workflow `qa-agente`, fase 7, disparo manual** com o card em "Ready to test". Confere o mesmo que o verificador: aceite confirmado pelo porteiro, PR aberto único da branch do card e execução oficial da esteira no head com decisão aprovada.
- **Modelo:** Opus (`claude-opus-5-5`, esforço médio), num loop de ferramentas: uma ação por vez, a captura volta ao modelo como imagem, cache no último bloco da conversa.
- **O que o agente lê:** o aceite, o título e a descrição do PR, o diff de cada arquivo alterado e o código da versão. O esperado vem do aceite: o código mostra o que foi feito, não o que é certo.
- **Ferramentas de tela:** abrir caminho, entrar (sair), ver a estrutura acessível da tela, clicar por papel e nome, preencher e selecionar por rótulo, tecla, rolar, trocar entre desktop e celular, esperar, capturar e concluir. Cada resposta traz o caminho, o usuário, os erros de console e as requisições com falha.
- **Entrar como qualquer usuário:** `entrar` aceita a chave de um perfil ou o e-mail de qualquer usuário do banco. O login é o real, pela tela, com a senha da semente (no laboratório, todas as contas semeadas a usam); a senha nunca passa pelo modelo. O login só vale confirmado pelo `/api/me` com o e-mail pedido, e a resposta traz usuário, perfil e empresa. Na Meetal: uma rota de impersonação que só exista no preview, ou uma senha de teste do preview.
- **Código:** a árvore do SHA aprovado, pelos blobs do Git (`git ls-tree`, `git cat-file`, `git grep`): só arquivos regulares, sem symlink, submódulo, `.git`, `.env*`, `node_modules` e binários; nada é executado. Diff do PR, leitura de trechos numerados e busca literal, com teto de bytes por rodada. Referências `arquivo:linha` nos achados só valem para trechos entregues ao agente na sessão.
- **Banco:** consultas só de leitura no preview. O validador (parser do PostgreSQL, pglast) aceita um único `SELECT`, sem escrita, `INTO` ou trava em nenhum nível. A consulta roda por um script fixo do `psql` (o texto entra só como valor de variável citado, nunca como comando do cliente), numa transação READ ONLY com prazo e até 100 linhas, por um papel que só lê as colunas do schema `public` cujo nome não indica segredo (senha, hash, token, chave…). O papel é preparado depois das migrations da candidata. Cada consulta vira uma evidência `Q`; o card publica só as citadas.
- **Exceção à decisão 0004, só no laboratório:** o preview da candidata roda na mesma VM do runner que o agente. O que reduz o alcance:
  - o navegador roda num contêiner sem chave, só na rede interna e isolada do preview, sem porta, sem privilégios e com a raiz só de leitura;
  - o navegador fala com o agente por stdin/stdout, com cada mensagem limitada antes de virar JSON;
  - o processo do navegador é iniciado com ambiente explícito, sem a chave do modelo, que só existe no passo do agente;
  - aceite e PR são lidos num passo anterior, sem a chave do modelo;
  - só disparo manual, nunca para PR de fork.
- **Veredito em código.** O modelo relata, por critério, o usuário, o resultado, como testou, o que observou e as evidências. "Passou" ou "falhou" exigem ao menos uma captura tirada no teste daquele critério, na sessão do usuário do critério, depois de login confirmado (se autenticado) e de alguma ação de teste; consultas ao banco complementam, nunca substituem. Senão o critério fica "não verificado". Todos passaram: aprovado; algum falhou: reprovado; senão, inconclusivo. Relatório fora do formato volta ao modelo uma vez para correção.
- **Orçamento da sessão:** tetos de turnos, ações, capturas, tempo e custo estimado. Perto do teto, o agente recebe o pedido de concluir; se não concluir, a rodada fica inconclusiva com o que foi registrado.
- **Publicação:** um comentário novo no card por rodada, com o relatório e as capturas anexadas pelo upload do Linear, e um resumo no PR com o link. O `run_id` identifica a rodada nos dois; republicar atualiza o comentário dela. Se o PR ou o aceite mudou antes da publicação, o comentário avisa que trata de uma versão anterior. Se uma captura não sobe, o relatório sai mesmo assim. O bot não move o card.
- **Observatório:** um evento com custo por chamada ao modelo, mais o evento de resumo da rodada, na fase "verifica".

## Limites

- **Sem o sandbox interno do Chromium** (exige o perfil seccomp do Playwright, ainda pendente). Um navegador comprometido pela página da candidata fica preso num contêiner sem chave e sem rede para fora, mas pode adulterar as próprias observações e capturas: o veredito confere a consistência dos registros, e os dois vêm da mesma sessão.
- **A VM é compartilhada.** O isolamento entre a candidata e a chave do modelo é o dos contêineres; quem abre PR aqui já tem escrita no repositório. A chave deve ter limite de gasto.
- **As capturas passam do job do agente ao publicador por artefato.** O repositório é público: os dados são sintéticos e a retenção é de um dia.
- **O agente pode errar a leitura da tela.** O relatório é consultivo e traz as capturas para conferir.
- **O banco é da candidata.** A API do preview usa o superusuário do banco; o papel de leitura limita os erros da ferramenta do agente, não a candidata. Separar o papel administrativo do de execução no compose fica para depois. O filtro de colunas é por nome: dados sensíveis dentro de JSON ou de colunas com outros nomes não são filtrados. Vale para dados sintéticos; na Meetal, só com preview de dados sintéticos ou anonimizados.
- **Código e banco são da candidata e podem tentar conduzir o agente.** As instruções tratam tudo como dado; o veredito em código e as capturas limitam o efeito.

## Na Meetal

O passo que sobe o preview vira o link do preview do PR, e a rota do navegador passa a aceitar só aquela origem. A exceção à 0004 deixa de existir, porque o preview é outra máquina.
