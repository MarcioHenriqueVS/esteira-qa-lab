# 0006 — Fase 1: o analista do card

- **Data:** 2026-11-30
- **Estado:** aceita

## Contexto

Na fase 1 do processo, o humano cria o card no Linear, já com a prioridade, e um único agente, só de leitura, publica uma análise técnica com o rascunho do aceite. O agente propõe; bot e política decidem. O repositório é público.

## Decisão

- **Gatilho:** o workflow `analista-card` roda agendado (a cada 10 minutos, quando a variável do repositório `ANALISTA_AGENDA` vale `ligada`) e por disparo manual, para diagnóstico ou para reanalisar um card. Um card por execução, uma execução por vez. O Linear não chama o GitHub sem um servidor no meio; um relay de webhook fica em standby.
- **Quais cards:** time LAB, nos estados que antecedem "Pronta" (tipos `triage` e `backlog`; a coluna Todo é a "Pronta"). O card é reanalisado quando título, descrição, prioridade ou rótulos mudam. A revisão analisada fica registrada na última linha do próprio comentário, então não há estado guardado fora do Linear. A busca lista os cards elegíveis de forma enxuta, paginando até um teto de 60 (acima disso a execução falha em vez de deixar cards sem olhar), e lê em detalhe um card por vez, do mais antigo ao mais novo, a lista inteira se for preciso, até achar um que espera análise.
- **Agente:** uma chamada ao modelo, sem ferramentas. Um bot monta o pacote de contexto da `main` (lista de arquivos, e o conteúdo de decisões, aceites e código, cada fonte com um ID) e o modelo devolve um objeto validado por schema. O card e as fontes entram como dado, nunca como instrução. Limitação conhecida: num repositório grande, o pacote fixo não basta e o agente precisará explorar o código; isso fica para um experimento próprio.
- **Conferência (bot):** antes de qualquer publicação, o formato é validado, todo caminho citado tem de existir no repositório, toda regra tem de citar uma fonte recebida ou o card, todo duplicado tem de estar na lista de cards, e nada com formato de segredo passa. Análise recusada não é publicada. As mensagens de recusa citam só o campo, nunca o que o modelo escreveu.
- **Publicação (bot, outro job e outro environment):** o publicador relê o card e só publica se o card ainda é o mesmo (identidade, estado e revisão) e a análise é desta execução. O comentário é montado a partir dos campos validados, como texto simples: sem imagens, HTML, menções ou links livres; os links para arquivos são gerados pelo bot. Há um comentário único por card, achado pelo marcador na última linha (no formato completo) e pelo autor, e atualizado a cada revisão; se o Linear recusar a edição, a execução falha e o comentário anterior fica como está. O destino (workspace, time e usuário do publicador) é conferido pelo que o Linear devolve; os UUIDs esperados ficam em variáveis do repositório (`LINEAR_WORKSPACE_UUID`, `LINEAR_TIME_UUID`, `LINEAR_PUBLICADOR_USUARIO_UUID`) e são obrigatórios: sem os três, o analista não escolhe card nem publica. A publicação só vale quando o Linear devolve o comentário certo, já com o rodapé da revisão e da tentativa atuais. O publicador não muda o estado do card.
- **Chaves:** cada passo recebe só a sua: a de leitura do Linear na escolha do card, a do modelo na análise (environment `agentes`), a de escrita no publicador (environment `publicador`). Os dois jobs só rodam na `main`.
- **O que é público:** logs e artefatos de um repositório público são públicos. Viram artefato só a análise validada, o manifesto e os eventos (que levam o identificador e o título do card); o card, o prompt e a resposta bruta ficam no runner e são apagados. Eventos e artefatos levam só códigos de erro; mensagens do Linear e do provedor do modelo só vão ao log depois de conferidas contra formatos de segredo. Por isso os cards do laboratório não levam nada sensível.
- **Modelo e custo:** definidos em `esteira/agentes/analista-card/config.json`, com teto de saída, prazo e uma única chamada por execução, sem novas tentativas; tokens e custo estimado saem no log e no manifesto (sem estimativa quando outro modelo responde no lugar do pedido). Mudança nessa pasta é mudança de comportamento da esteira.
- **Uma tentativa por revisão:** se o modelo não responde ou a análise é recusada na conferência, o publicador registra no comentário único que aquela versão do card não pôde ser analisada. A agenda não tenta de novo a mesma revisão; alterar o card ou disparar manualmente reabre. Os outros cards seguem andando.
- **Trava de custo:** se nem esse registro for possível numa execução agendada (o publicador falhou), o workflow se desativa, para a mesma falha não se repetir e gastar modelo a cada 10 minutos. Religa-se com `gh workflow enable analista-card.yml`, depois de ver a causa. Falha antes de escolher um card (Linear fora do ar, por exemplo) não aciona a trava.
- **Observatório:** cada job publica seus eventos no contrato v1 (card criado, análise, conferência, publicação), e o coletor os lê dos artefatos.
- **Utilidade:** o comentário pede uma reação (👍 ou 👎). A coleta dessa avaliação entra depois.

## Consequências

- Entre criar o card e a análise aparecer há a espera da agenda do GitHub, que pode atrasar.
- A agenda só é ligada depois do exercício de permissões das chaves do Linear (decisão 0005, workflow `linear-permissoes`). O exercício tem duas etapas: `identificar`, que só lê e mostra os UUIDs, e `exercitar`, que só escreve no card descartável cujo UUID já foi fixado em `LINEAR_CARD_DESCARTAVEL_UUID`.
- Os comentários saem em nome do dono da chave do publicador; a troca por um app com ator de aplicação está na decisão 0005.
