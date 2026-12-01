"""Cliente mínimo do GraphQL do Linear para os bots da esteira (decisões 0005 e 0006).

Só biblioteca padrão. A chave vem de uma variável de ambiente cujo NOME é passado por
quem chama; o valor nunca é impresso nem gravado. Para fora (log, evento, artefato) só
sai o tipo do erro; a mensagem do Linear só aparece no log, depois de conferida.
"""

from __future__ import annotations

import json
import os
import re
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
MAX_CANDIDATOS = 200


class ErroLinear(Exception):
    """Falha de transporte, resposta inesperada ou destino errado. A mensagem é pública."""


UUIDS = {  # campo → variável do repositório, entregue ao passo como variável de ambiente
    "workspace_uuid": "LINEAR_WORKSPACE_UUID", "time_uuid": "LINEAR_TIME_UUID",
    "publicador_usuario_uuid": "LINEAR_PUBLICADOR_USUARIO_UUID", "card_descartavel_uuid": "LINEAR_CARD_DESCARTAVEL_UUID",
}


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


def graphql(chave: str, consulta: str, variaveis: dict[str, Any] | None = None) -> Resposta:
    corpo = json.dumps({"query": consulta, "variables": variaveis or {}}).encode()
    pedido = urllib.request.Request(
        URL, data=corpo, method="POST",
        headers={"Authorization": chave, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=30) as resposta:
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


# Só os comentários com a marca da esteira: o comentário único nunca sai da primeira página.
CAMPOS_CARD = """id identifier title description priority priorityLabel url createdAt updatedAt
    state { id name type } team { id key } labels(first: 50) { nodes { name } }
    comments(first: 50, filter: { body: { contains: $marca } }) {
      nodes { id body url createdAt user { id } } pageInfo { hasNextPage }
    }"""

CONSULTA_CARD = "query Card($id: String!, $marca: String!) { issue(id: $id) { " + CAMPOS_CARD + " } }"

CONSULTA_CANDIDATOS = """
query Candidatos($time: String!, $estados: [String!], $marca: String!, $depois: String) {
  issues(first: 50, after: $depois, filter: { team: { key: { eq: $time } }, state: { type: { in: $estados } } }) {
    nodes { """ + CAMPOS_CARD + """ }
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


def ler_card(chave: str, identificador: str) -> dict[str, Any]:
    if not CARD_VALIDO.match(identificador):
        raise ErroLinear("identificador de card fora do formato LAB-<número>")
    resposta = graphql(chave, CONSULTA_CARD, {"id": identificador, "marca": MARCA})
    card = (resposta.dados or {}).get("issue")
    if not resposta.ok or not isinstance(card, dict):
        raise ErroLinear(f"card não encontrado ({resposta.tipos})")
    return _conferir_card(card, identificador)


def candidatos(chave: str, estados: list[str]) -> list[dict[str, Any]]:
    """Todos os cards do time nos estados dados, paginando; recusa se passar do teto do laboratório."""
    cards: list[dict[str, Any]] = []
    depois: str | None = None
    while True:
        resposta = graphql(chave, CONSULTA_CANDIDATOS,
                           {"time": config()["time"], "estados": estados, "marca": MARCA, "depois": depois})
        pagina = (resposta.dados or {}).get("issues") or {}
        if not resposta.ok or not isinstance(pagina.get("nodes"), list):
            raise ErroLinear(f"lista de candidatos indisponível ({resposta.tipos})")
        cards.extend(_conferir_card(n) for n in pagina["nodes"])
        info = pagina.get("pageInfo") or {}
        if not info.get("hasNextPage"):
            return cards
        if len(cards) >= MAX_CANDIDATOS:
            raise ErroLinear(f"mais de {MAX_CANDIDATOS} cards elegíveis; fora do previsto para o laboratório")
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
