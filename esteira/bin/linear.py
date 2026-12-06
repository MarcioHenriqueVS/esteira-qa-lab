"""Cliente mínimo do GraphQL do Linear para os bots da esteira (decisões 0005 e 0006).

Só biblioteca padrão. A chave vem de uma variável de ambiente cujo NOME é passado por
quem chama; o valor nunca é impresso nem gravado. Para fora (log, evento, artefato) só
sai o tipo do erro; a mensagem do Linear só aparece no log, depois de conferida.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

URL = "https://api.linear.app/graphql"
CARD_VALIDO = re.compile(r"^LAB-[0-9]{1,6}$")
MARCA = "esteira:analise-tecnica"
CONFIG = Path(__file__).resolve().parents[1] / "agentes" / "linear.json"
_SEGREDO = re.compile(r"sk-ant-|lin_api_|sk-proj-|ghp_|github_pat_|gho_|xox[bap]-")
MAX_CANDIDATOS = 60  # cards por listagem; acima disso a execução falha, em vez de deixar cards sem olhar


class ErroLinear(Exception):
    """Falha de transporte, resposta inesperada ou destino errado. A mensagem é pública."""


UUIDS = {  # campo → variável do repositório, entregue ao passo como variável de ambiente
    "workspace_uuid": "LINEAR_WORKSPACE_UUID", "time_uuid": "LINEAR_TIME_UUID",
    "publicador_usuario_uuid": "LINEAR_PUBLICADOR_USUARIO_UUID", "card_descartavel_uuid": "LINEAR_CARD_DESCARTAVEL_UUID",
}


def card_da_branch(branch: str) -> str | None:
    """Card de uma branch na convenção da decisão 0008 (LAB-<n>-descricao-curta), ou None."""
    time = json.loads(CONFIG.read_text(encoding="utf-8"))["time"]
    achado = re.fullmatch(rf"({re.escape(time)}-[0-9]{{1,6}})-[a-z0-9]+(?:-[a-z0-9]+)*", branch or "")
    return achado.group(1) if achado else None


def config() -> dict[str, str]:
    """Workspace e time do arquivo versionado; UUIDs esperados das variáveis do repositório (vazio = ainda não fixado)."""
    fixo = json.loads(CONFIG.read_text(encoding="utf-8"))
    return {**fixo, **{campo: os.environ.get(variavel, "").strip() for campo, variavel in UUIDS.items()}}


def publico(texto: str, *segredos: str) -> str:
    """Texto que pode ir para o log: conferido inteiro contra segredos e só depois encurtado."""
    bruto = str(texto)
    if _SEGREDO.search(bruto) or any(s and len(s) >= 8 and s in bruto for s in segredos):
        return "[mensagem omitida: contém texto com formato de segredo]"
    return " ".join(bruto.split())[:200]


@dataclass
class Resposta:
    dados: dict[str, Any] | None
    erros: list[dict[str, str]]  # [{"tipo", "mensagem"}]; vazio quando deu certo

    @property
    def ok(self) -> bool:
        return not self.erros and self.dados is not None

    @property
    def tipos(self) -> str:
        """Só os tipos dos erros: é o que pode ir para evento e artefato."""
        return ", ".join(sorted({e["tipo"] for e in self.erros})) or "sem dados"

    def detalhe(self, chave: str) -> str:
        """Tipos e mensagens, para o log do job, sem nada com formato de segredo."""
        return "; ".join(f"{e['tipo']}: {publico(e['mensagem'], chave)}" for e in self.erros) or "sem dados"

    @property
    def recusa_de_permissao(self) -> bool:
        """Recusa explícita: tipo `forbidden`, ou mensagem de falta de escopo. Erro de autenticação nunca conta."""
        return bool(self.erros) and all(
            "authentication" not in e["tipo"] and (e["tipo"] == "forbidden" or "scope" in e["mensagem"].lower())
            for e in self.erros)


def chave_do_ambiente(nome: str) -> str:
    valor = os.environ.get(nome, "").strip()
    if not valor:
        raise ErroLinear(f"variável {nome} ausente")
    return valor


def _erro(bruto: Any) -> dict[str, str]:
    if not isinstance(bruto, dict):
        return {"tipo": "desconhecido", "mensagem": ""}
    extensoes = bruto.get("extensions") if isinstance(bruto.get("extensions"), dict) else {}
    tipo = str(extensoes.get("type") or extensoes.get("code") or "desconhecido").lower()
    return {"tipo": re.sub(r"[^a-z0-9_ ]", "", tipo)[:40] or "desconhecido", "mensagem": str(bruto.get("message") or "")}


def graphql(chave: str, consulta: str, variaveis: dict[str, Any] | None = None, timeout: float = 30) -> Resposta:
    corpo = json.dumps({"query": consulta, "variables": variaveis or {}}).encode()
    pedido = urllib.request.Request(
        URL, data=corpo, method="POST",
        headers={"Authorization": chave, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
            bruto = resposta.read()
    except urllib.error.HTTPError as erro:
        bruto = erro.read()  # o Linear devolve os erros GraphQL também em 4xx
        if not bruto:
            raise ErroLinear(f"HTTP {erro.code} sem corpo") from None
    except (urllib.error.URLError, TimeoutError) as erro:
        raise ErroLinear(f"sem resposta do Linear ({type(erro).__name__})") from None
    try:
        documento = json.loads(bruto)
    except ValueError:
        raise ErroLinear("resposta do Linear não é JSON") from None
    if not isinstance(documento, dict):
        raise ErroLinear("resposta do Linear fora do formato")
    erros = [_erro(e) for e in documento.get("errors") or []]
    dados = documento.get("data") if isinstance(documento.get("data"), dict) else None
    return Resposta(dados=dados, erros=erros)


# Leitura detalhada, sempre de um card só. Vêm só os comentários com a marca pedida, então o
# comentário único nunca sai da primeira página.
CAMPOS_CARD = """id identifier title description priority priorityLabel url createdAt updatedAt
    state { id name type } team { id key } labels(first: 25) { nodes { name } }
    comments(first: 50, filter: { body: { contains: $marca } }) {
      nodes { id body url createdAt updatedAt user { id } } pageInfo { hasNextPage }
    }
    history(first: 25) { nodes { id createdAt toStateId actorId botActor { id } } }"""

# Listagem enxuta (sem conexões aninhadas), para caber no limite de complexidade do Linear.
CAMPOS_LISTA = "id identifier createdAt state { id type } team { id key }"

CONSULTA_CARD = "query Card($id: String!, $marca: String!) { issue(id: $id) { " + CAMPOS_CARD + " } }"

CONSULTA_CANDIDATOS = """
query Candidatos($time: String!, $estados: [String!], $depois: String) {
  issues(first: 50, after: $depois, filter: { team: { key: { eq: $time } }, state: { type: { in: $estados } } }) {
    nodes { """ + CAMPOS_LISTA + """ }
    pageInfo { hasNextPage endCursor }
  }
}
"""

# Cards num estado com um comentário que tem os dois trechos (a marca e a situação): para o porteiro
# achar só os registros pendentes, sem trazer os já resolvidos.
CONSULTA_COM_COMENTARIO = """
query ComComentario($time: String!, $estado: ID!, $marca: String!, $trecho: String!, $depois: String) {
  issues(first: 50, after: $depois, filter: {
    team: { key: { eq: $time } }, state: { id: { eq: $estado } },
    comments: { some: { and: [{ body: { contains: $marca } }, { body: { contains: $trecho } }] } }
  }) {
    nodes { """ + CAMPOS_LISTA + """ }
    pageInfo { hasNextPage endCursor }
  }
}
"""

CONSULTA_OUTROS = """
query Outros($time: String!) {
  issues(first: 100, orderBy: updatedAt, filter: { team: { key: { eq: $time } } }) {
    nodes { identifier title state { name type } }
  }
}
"""

CONSULTA_ESTADOS = """
query Estados($time: String!) {
  workflowStates(first: 50, filter: { team: { key: { eq: $time } } }) { nodes { id name type } }
}
"""

CONSULTA_IDENTIDADE = "query Identidade { viewer { id } organization { id urlKey } }"

MUTACAO_COMENTAR = """
mutation Comentar($card: String!, $corpo: String!) {
  commentCreate(input: { issueId: $card, body: $corpo }) { success comment { id url body } }
}
"""

MUTACAO_ATUALIZAR_COMENTARIO = """
mutation AtualizarComentario($id: String!, $corpo: String!) {
  commentUpdate(id: $id, input: { body: $corpo }) { success comment { id url body } }
}
"""

MUTACAO_APAGAR_COMENTARIO = "mutation ApagarComentario($id: String!) { commentDelete(id: $id) { success } }"

MUTACAO_MOVER = """
mutation Mover($card: String!, $estado: String!) {
  issueUpdate(id: $card, input: { stateId: $estado }) { success issue { state { id name } } }
}
"""


def exigir_destino() -> None:
    """O analista só roda com workspace, time e usuário do publicador fixados por UUID."""
    cfg = config()
    faltam = [UUIDS[campo] for campo in ("workspace_uuid", "time_uuid", "publicador_usuario_uuid") if not cfg.get(campo)]
    if faltam:
        raise ErroLinear("faltam variáveis do repositório: " + ", ".join(faltam) + " (veja o modo identificar do linear-permissoes)")


def identidade(chave: str) -> dict[str, str]:
    """Usuário da chave e workspace. Recusa qualquer destino que não seja o do laboratório."""
    cfg = config()
    resposta = graphql(chave, CONSULTA_IDENTIDADE)
    dados = resposta.dados or {}
    usuario = (dados.get("viewer") or {}).get("id")
    organizacao = dados.get("organization") or {}
    if not resposta.ok or not usuario:
        raise ErroLinear(f"identidade indisponível ({resposta.tipos})")
    if organizacao.get("urlKey") != cfg["workspace"]:
        raise ErroLinear("a chave não é do workspace do laboratório")
    if cfg.get("workspace_uuid") and organizacao.get("id") != cfg["workspace_uuid"]:
        raise ErroLinear("o UUID do workspace difere do fixado na configuração")
    return {"usuario": usuario, "workspace": organizacao.get("id") or ""}


def _conferir_card(card: Any, identificador: str | None = None) -> dict[str, Any]:
    cfg = config()
    time = (card.get("team") or {}) if isinstance(card, dict) else {}
    if not isinstance(card, dict) or time.get("key") != cfg["time"]:
        raise ErroLinear("card de outro time")
    if cfg.get("time_uuid") and time.get("id") != cfg["time_uuid"]:
        raise ErroLinear("o UUID do time difere do fixado na configuração")
    if identificador is not None and card.get("identifier") != identificador:
        raise ErroLinear("o Linear devolveu outro card")
    if ((card.get("comments") or {}).get("pageInfo") or {}).get("hasNextPage"):
        raise ErroLinear("comentários da esteira demais num card; limpe os duplicados")
    return card


def ler_card(chave: str, identificador: str, marca: str = MARCA) -> dict[str, Any]:
    """Card do time, com os comentários que trazem a marca dada (a da análise, por padrão)."""
    if not CARD_VALIDO.match(identificador):
        raise ErroLinear("identificador de card fora do formato LAB-<número>")
    resposta = graphql(chave, CONSULTA_CARD, {"id": identificador, "marca": marca})
    card = (resposta.dados or {}).get("issue")
    if not resposta.ok or not isinstance(card, dict):
        raise ErroLinear(f"card não encontrado ({resposta.tipos})")
    return _conferir_card(card, identificador)


def candidatos(chave: str, estados: list[str]) -> list[dict[str, Any]]:
    """Lista enxuta (id, identificador, criação, estado) dos cards do time nos estados dados, do mais antigo
    ao mais novo; pagina e recusa se passar do teto do laboratório. Os detalhes vêm de `ler_card`."""
    cards: list[dict[str, Any]] = []
    depois: str | None = None
    while True:
        resposta = graphql(chave, CONSULTA_CANDIDATOS,
                           {"time": config()["time"], "estados": estados, "depois": depois})
        pagina = (resposta.dados or {}).get("issues") or {}
        if not resposta.ok or not isinstance(pagina.get("nodes"), list):
            raise ErroLinear(f"lista de candidatos indisponível ({resposta.tipos})")
        cards.extend(_conferir_card(n) for n in pagina["nodes"])
        info = pagina.get("pageInfo") or {}
        if len(cards) > MAX_CANDIDATOS:
            raise ErroLinear(f"mais de {MAX_CANDIDATOS} cards nesses estados; fora do previsto para o laboratório")
        if not info.get("hasNextPage"):
            return sorted(cards, key=lambda c: (c.get("createdAt") or "", c.get("identifier") or ""))
        depois = info.get("endCursor")


def outros_cards(chave: str, exceto: str) -> list[dict[str, str]]:
    resposta = graphql(chave, CONSULTA_OUTROS, {"time": config()["time"]})
    nos = ((resposta.dados or {}).get("issues") or {}).get("nodes")
    if not resposta.ok or not isinstance(nos, list):
        raise ErroLinear(f"lista de cards indisponível ({resposta.tipos})")
    return [
        {"card": n["identifier"], "titulo": n["title"], "estado": (n.get("state") or {}).get("name", "")}
        for n in nos
        if isinstance(n, dict) and n.get("identifier") != exceto
    ]


def estado_do_time(chave: str, nome: str, tipo: str) -> str:
    """UUID do estado do time com esse nome e tipo; tem de existir exatamente um."""
    resposta = graphql(chave, CONSULTA_ESTADOS, {"time": config()["time"]})
    nos = ((resposta.dados or {}).get("workflowStates") or {}).get("nodes")
    if not resposta.ok or not isinstance(nos, list):
        raise ErroLinear(f"estados do time indisponíveis ({resposta.tipos})")
    achados = [n["id"] for n in nos if isinstance(n, dict) and n.get("name") == nome and n.get("type") == tipo]
    if len(achados) != 1:
        raise ErroLinear(f"o time não tem exatamente um estado {nome!r} do tipo {tipo}")
    return achados[0]


def mover(chave: str, card_uuid: str, estado: str) -> tuple[Resposta, bool]:
    """Move o card e diz se o Linear confirmou que ele chegou ao estado pedido."""
    resposta = graphql(chave, MUTACAO_MOVER, {"card": card_uuid, "estado": estado})
    feito = (resposta.dados or {}).get("issueUpdate") or {}
    chegou = (((feito.get("issue") or {}).get("state") or {}).get("id")) == estado
    return resposta, bool(resposta.ok and feito.get("success") and chegou)


def gravar_comentario(chave: str, card_uuid: str, existente: dict[str, Any] | None, corpo: str) -> tuple[Resposta, dict[str, Any]]:
    """Cria o comentário ou atualiza o existente. Devolve a resposta e o comentário como o Linear o gravou ({} se falhou)."""
    if existente:
        resposta = graphql(chave, MUTACAO_ATUALIZAR_COMENTARIO, {"id": existente["id"], "corpo": corpo})
        feito = (resposta.dados or {}).get("commentUpdate") or {}
    else:
        resposta = graphql(chave, MUTACAO_COMENTAR, {"card": card_uuid, "corpo": corpo})
        feito = (resposta.dados or {}).get("commentCreate") or {}
    comentario = feito.get("comment") or {}
    valido = resposta.ok and feito.get("success") and comentario.get("id") and (not existente or comentario["id"] == existente["id"])
    return resposta, (comentario if valido else {})


MUTACAO_UPLOAD = """
mutation Upload($tipo: String!, $nome: String!, $tamanho: Int!) {
  fileUpload(contentType: $tipo, filename: $nome, size: $tamanho) {
    success uploadFile { uploadUrl assetUrl headers { key value } }
  }
}
"""


def subir_arquivo(chave: str, nome: str, tipo: str, dados: bytes, prazo: float = 90) -> str | None:
    """Sobe um arquivo para o Linear (fileUpload → PUT com os cabeçalhos devolvidos) e devolve o assetUrl, ou None.

    As duas etapas cabem no `prazo` (segundos)."""
    limite = time.monotonic() + prazo
    try:
        resposta = graphql(chave, MUTACAO_UPLOAD, {"tipo": tipo, "nome": nome, "tamanho": len(dados)}, timeout=min(30.0, prazo))
    except ErroLinear as erro:
        print(f"Linear (upload): {erro}")
        return None
    feito = (resposta.dados or {}).get("fileUpload") or {}
    arquivo = feito.get("uploadFile") or {}
    destino, endereco = arquivo.get("uploadUrl"), arquivo.get("assetUrl")
    if not (resposta.ok and feito.get("success") and isinstance(destino, str) and destino.startswith("https://")
            and isinstance(endereco, str) and endereco.startswith("https://")):
        print(f"Linear (upload): {resposta.detalhe(chave)}")
        return None
    cabecalhos = {"Content-Type": tipo, "Cache-Control": "public, max-age=31536000"}
    for item in arquivo.get("headers") or []:
        if isinstance(item, dict) and isinstance(item.get("key"), str) and isinstance(item.get("value"), str):
            cabecalhos[item["key"]] = item["value"]
    restante = limite - time.monotonic()
    if restante < 1:
        return None
    pedido = urllib.request.Request(destino, data=dados, method="PUT", headers=cabecalhos)
    try:
        with urllib.request.urlopen(pedido, timeout=min(60.0, restante)) as envio:
            enviado = 200 <= envio.status < 300
    except (urllib.error.URLError, TimeoutError) as erro:
        print(f"Linear (upload): envio falhou ({type(erro).__name__})")
        return None
    return endereco if enviado else None


def com_comentario(chave: str, estado: str, marca: str, trecho: str) -> list[dict[str, Any]]:
    """Lista enxuta dos cards do time num estado com um comentário que tem a marca e o trecho; pagina até o teto."""
    cards: list[dict[str, Any]] = []
    depois: str | None = None
    while True:
        resposta = graphql(chave, CONSULTA_COM_COMENTARIO,
                           {"time": config()["time"], "estado": estado, "marca": marca, "trecho": trecho, "depois": depois})
        pagina = (resposta.dados or {}).get("issues") or {}
        if not resposta.ok or not isinstance(pagina.get("nodes"), list):
            raise ErroLinear(f"lista de cards com comentário indisponível ({resposta.tipos})")
        cards.extend(_conferir_card(n) for n in pagina["nodes"])
        info = pagina.get("pageInfo") or {}
        if len(cards) > MAX_CANDIDATOS:
            raise ErroLinear(f"mais de {MAX_CANDIDATOS} cards com registro pendente; fora do previsto para o laboratório")
        if not info.get("hasNextPage"):
            return cards
        depois = info.get("endCursor")
