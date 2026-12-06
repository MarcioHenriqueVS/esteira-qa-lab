"""Check de resolução de conflito do PR (decisão 0010), no workflow confiável.

Roda só código da main e nunca baixa o código do PR. A coleta feita no `esteira`
(`conflito.py`) é lida como dado. Passos:

    identificar  confere a execução da esteira e o PR pela API (token de leitura)
    conferir     lê a coleta e as confirmações `/conferi` nos comentários do PR, decide,
                 publica o commit status `conflito` e o comentário único com os itens
    anexar       acrescenta ao comentário a explicação do agente, se ela ainda vale

Resultado: aprovado (nenhum item a revisar, ou todos conferidos por quem pode escrever no
repositório) ou inconclusivo (item sem confirmação, coleta ausente, inválida ou com erro).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Callable

import aceite_pr as ap
import analise as an
import github_api as gh
import linear
from analista_card import REPO, agora, execucao, gravar, ler, saida_do_passo, url_execucao

CONTEXTO = "conflito"
MARCA = "esteira:conflito"
TITULO = "## Resolução de conflito e testes da base (esteira)"
BOT = "github-actions[bot]"
ID = re.compile(r"K-[0-9a-f]{10}")
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
CONFIRMA = re.compile(r"/conferi((?:[ \t]+K-[0-9a-f]{10})+)")
CODIGO = re.compile(r"[a-z][a-z-]{0,39}")
PERMISSOES = ("admin", "write")
ROTULOS = {
    "resolucao-a-revisar": "Resolução manual de conflito",
    "merge-de-outra-origem": "Merge de outra origem (não é a base)",
    "merge-nao-reconhecido": "Merge que não foi possível classificar",
    "teste-removido": "Arquivo de teste da base removido",
    "teste-alterado": "Arquivo de teste da base alterado",
}
SEM_ARQUIVO = ("merge-de-outra-origem", "merge-nao-reconhecido")
RISCOS = ("baixo", "medio", "alto")
MAX_ACHADOS = 60
MAX_TRECHO = 4000
MAX_COMENTARIO = 60000  # o GitHub aceita 65536; a folga é do marcador e de quem edita
MAX_PAGINAS = 5
MAX_TEXTO = 600
TETO_EXPLICACOES = 5
_MARCADOR = re.compile(
    r"<!-- esteira:conflito · pr ([0-9]{1,12}) · sha ([0-9a-f]{40}) · execução ([0-9]{1,12})/([0-9]{1,12}) · "
    r"itens ([0-9a-f]{12}|vazio) · explicações (nenhuma|[0-9a-f]{12}(?:,[0-9a-f]{12}){0,4}) -->")
_BLOCO = re.compile(r"<!-- e:(K-[0-9a-f]{10}) -->\n(.*?)\n?<!-- /e:\1 -->", re.DOTALL)


# --- coleta (artefato do esteira, lido como dado) ----------------------------------------

def _achado_valido(a: Any) -> bool:
    if (not isinstance(a, dict) or not isinstance(a.get("id"), str) or not ID.fullmatch(a["id"])
            or not isinstance(a.get("tipo"), str) or a["tipo"] not in ROTULOS):
        return False
    arquivo, merge = a.get("arquivo"), a.get("merge")
    if a["tipo"] in SEM_ARQUIVO:
        if arquivo is not None or not (isinstance(merge, str) and ap.SHA.fullmatch(merge)):
            return False
    elif not (isinstance(arquivo, str) and 0 < len(arquivo) <= 400 and "\n" not in arquivo):
        return False
    if merge is not None and not (isinstance(merge, str) and ap.SHA.fullmatch(merge)):
        return False
    commits = a.get("commits_da_main")
    return (isinstance(a.get("teste"), bool) and isinstance(a.get("truncado"), bool)
            and all(isinstance(a.get(c), int) and not isinstance(a.get(c), bool) and a[c] >= 0 for c in ("adicionadas", "removidas"))
            and isinstance(a.get("trecho"), str) and len(a["trecho"]) <= MAX_TRECHO
            and isinstance(commits, list) and len(commits) <= 8
            and all(isinstance(c, dict) and isinstance(c.get("sha"), str) and bool(ap.SHA.fullmatch(c["sha"]))
                    and isinstance(c.get("assunto"), str) and len(c["assunto"]) <= 120 for c in commits))


def ler_coleta(bruto: bytes | None, identidade: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """A coleta desta execução e tentativa, conferida campo a campo, ou o problema que a invalida."""
    if bruto is None:
        return None, "coleta-ausente"
    try:
        dados = json.loads(bruto)
    except ValueError:
        return None, "coleta-invalida"
    if not isinstance(dados, dict) or dados.get("job") != "conflito" or dados.get("formato") != 1:
        return None, "coleta-invalida"
    if (dados.get("sha") != identidade["sha"] or str(dados.get("run_id")) != identidade["execucao"]
            or str(dados.get("run_attempt")) != identidade["tentativa"]):
        return None, "coleta-de-outra-execucao"
    achados, erro = dados.get("achados"), dados.get("erro")
    if (not isinstance(achados, list) or len(achados) > MAX_ACHADOS or not all(_achado_valido(a) for a in achados)
            or len({a["id"] for a in achados}) != len(achados)
            or not (erro is None or (isinstance(erro, str) and CODIGO.fullmatch(erro)))):
        return None, "coleta-invalida"
    return {"achados": achados, "erro": erro}, None


# --- confirmações (comentários do PR) ----------------------------------------------------

def ler_comentarios(token: str, pr: str) -> list[dict[str, Any]]:
    comentarios: list[dict[str, Any]] = []
    for pagina in range(1, MAX_PAGINAS + 1):
        lote = gh.chamar(token, f"repos/{REPO}/issues/{pr}/comments?per_page=100&page={pagina}")
        if not isinstance(lote, list):
            raise gh.ErroGitHub("lista de comentários em formato inesperado")
        comentarios += [c for c in lote if isinstance(c, dict)]
        if len(lote) < 100:
            return comentarios
    raise gh.ErroGitHub("comentários demais no PR para conferir as confirmações")


def pode_escrever(token: str, login: str) -> bool:
    """Permissão efetiva de escrita no repositório, pela API (não pelo vínculo declarado no comentário).

    Se a API não responder, a falha sobe: "não foi possível conferir" não é o mesmo que "não pode".
    """
    if not LOGIN.fullmatch(login):
        return False
    resposta = gh.chamar(token, f"repos/{REPO}/collaborators/{login}/permission")
    return isinstance(resposta, dict) and resposta.get("permission") in PERMISSOES


def ids_confirmados(corpo: Any) -> list[str]:
    """IDs de um comentário de confirmação: o comentário inteiro é a linha `/conferi K-… [K-…]`."""
    achado = CONFIRMA.fullmatch(corpo.rstrip()) if isinstance(corpo, str) else None
    return ID.findall(achado[1]) if achado else []


def confirmacoes(comentarios: list[dict[str, Any]], ids: set[str], autorizado: Callable[[str], bool]) -> dict[str, dict[str, str]]:
    """Item → quem confirmou. Vale o comentário `/conferi K-…` de uma pessoa com escrita no repositório."""
    permitidos: dict[str, bool] = {}
    confirmados: dict[str, dict[str, str]] = {}
    for comentario in comentarios:
        usuario = comentario.get("user") or {}
        login, corpo = usuario.get("login"), comentario.get("body")
        if usuario.get("type") != "User" or not isinstance(login, str):
            continue
        citados = [i for i in ids_confirmados(corpo) if i in ids]
        if not citados:
            continue
        if login not in permitidos:
            permitidos[login] = autorizado(login)
        if not permitidos[login]:
            continue
        for ident in citados:
            confirmados.setdefault(ident, {"login": login, "em": str(comentario.get("created_at") or ""),
                                           "url": str(comentario.get("html_url") or ""), "comentario": str(comentario.get("id"))})
    return confirmados


# --- decisão -----------------------------------------------------------------------------

def conjunto(ids: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()[:12] if ids else "vazio"


def decidir(coleta: dict[str, Any] | None, problema: str | None, confirmados: dict[str, dict[str, str]]) -> dict[str, Any]:
    if coleta is None:
        return {"resultado": "inconclusivo", "motivos": [problema or "coleta-ausente"], "itens": [], "pendentes": [], "conjunto": "vazio"}
    itens = [{"id": a["id"], "tipo": a["tipo"], "arquivo": a["arquivo"], "merge": a["merge"], "teste": a["teste"],
              "confirmado_por": (confirmados.get(a["id"]) or {}).get("login")} for a in coleta["achados"]]
    pendentes = [i["id"] for i in itens if not i["confirmado_por"]]
    motivos = [f"coleta-com-erro: {coleta['erro']}"] if coleta["erro"] else []
    if pendentes:
        motivos.append("item-sem-confirmacao: " + ", ".join(pendentes))
    return {"resultado": "inconclusivo" if motivos else "aprovado", "motivos": motivos, "itens": itens,
            "pendentes": pendentes, "conjunto": conjunto([i["id"] for i in itens])}


def descricao_do_status(decisao: dict[str, Any]) -> str:
    if decisao["resultado"] == "aprovado":
        return "Itens da resolução conferidos pelo dev" if decisao["itens"] else "Nenhum item a revisar"
    if decisao["pendentes"]:
        return f"{len(decisao['pendentes'])} item(ns) a conferir: veja o comentário da esteira no PR"
    return "Não foi possível conferir a resolução de conflito deste PR"


# --- comentário único --------------------------------------------------------------------

def marcador(pr: str, sha: str, esteira: tuple[str, str], itens: str, explicacoes: list[str]) -> str:
    """Última linha do comentário. `explicações` são os conjuntos de itens já reservados para o agente:
    um por conjunto, no máximo TETO_EXPLICACOES por PR, e a lista nunca encolhe."""
    return (f"<!-- {MARCA} · pr {pr} · sha {sha} · execução {esteira[0]}/{esteira[1]} · itens {itens} · "
            f"explicações {','.join(explicacoes) or 'nenhuma'} -->")


def ler_marcador(corpo: str) -> dict[str, Any] | None:
    linhas = corpo.rstrip().splitlines()
    achado = _MARCADOR.fullmatch(linhas[-1]) if linhas else None
    if not achado:
        return None
    return {"pr": achado[1], "sha": achado[2], "execucao": achado[3], "tentativa": achado[4], "itens": achado[5],
            "explicacoes": [] if achado[6] == "nenhuma" else achado[6].split(",")}


def comentario_do_bot(comentarios: list[dict[str, Any]], pr: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """O comentário único da esteira neste PR (o mais recente do bot com o marcador), e o marcador lido."""
    for comentario in reversed(comentarios):
        usuario = comentario.get("user") or {}
        if usuario.get("login") != BOT or usuario.get("type") != "Bot" or not isinstance(comentario.get("body"), str):
            continue
        lido = ler_marcador(comentario["body"])
        if lido and lido["pr"] == pr:
            return comentario, lido
    return None, None


def _codigo(texto: str) -> str:
    limpo = "".join(c for c in texto if c.isprintable()).replace("`", "'").replace("|", "\\|")
    return f"`{limpo[:200]}`"


def _cerca(trecho: str) -> str:
    maior = max((len(m) for m in re.findall(r"`+", trecho)), default=0)
    return "`" * max(3, maior + 1)


def bloco_da_explicacao(item: dict[str, Any]) -> str:
    """Texto do agente como texto simples, em linhas que o bot monta; nunca markdown vindo do modelo."""
    return "\n".join([
        f"**Explicação do agente (consultiva) · risco {item['risco']}**",
        f"- O que veio da base: {an.limpar(item['veio_da_main'])}",
        f"- O que a resolução fez: {an.limpar(item['resolucao'])}",
        *[f"- A conferir: {an.limpar(c)}" for c in item["conferir"]]])


def blocos_existentes(corpo: str) -> dict[str, str]:
    return {ident: texto for ident, texto in _BLOCO.findall(corpo) if texto.strip()}


def _detalhe(item: dict[str, Any], achado: dict[str, Any]) -> list[str]:
    linhas = [f"<details><summary><code>{item['id']}</code> · {ROTULOS[item['tipo']]}</summary>", ""]
    trecho = achado["trecho"].replace("<!--", "<! --")  # um trecho não pode imitar as marcas deste comentário
    if trecho:
        cerca = _cerca(trecho)
        linhas += [f"{cerca}diff", trecho.rstrip("\n"), cerca, ""]
        if achado["truncado"]:
            linhas += ["_Trecho cortado; o restante está no diff do PR._", ""]
    if achado["commits_da_main"]:
        commits = "; ".join(f"[`{c['sha'][:10]}`](https://github.com/{REPO}/commit/{c['sha']}) {an.limpar(c['assunto'])}"
                            for c in achado["commits_da_main"])
        linhas += [f"Commits da base neste arquivo desde a base do merge: {commits}", ""]
    return linhas + ["</details>", ""]


def renderizar(decisao: dict[str, Any], achados: list[dict[str, Any]], ctx: dict[str, Any], blocos: dict[str, str],
               explicacoes: list[str]) -> str:
    """O comentário único. Tabela, comando e marcas entram sempre; trechos e explicações, até o limite de tamanho."""
    por_id = {a["id"]: a for a in achados}
    ci = f"https://github.com/{REPO}/actions/runs/{ctx['execucao']}/attempts/{ctx['tentativa']}"
    linhas = [TITULO, "", f"Versão conferida: `{ctx['sha'][:12]}` · [execução {ctx['execucao']}/{ctx['tentativa']} do CI]({ci}), "
              f"com a coleta completa no artefato `conflito-{ctx['tentativa']}`.", ""]
    rodape = marcador(ctx["pr"], ctx["sha"], (ctx["execucao"], ctx["tentativa"]), decisao["conjunto"], explicacoes)
    if not decisao["itens"]:
        linhas += ["Nenhum item a revisar nesta versão." if not decisao["motivos"]
                   else "Não foi possível conferir esta versão: " + "; ".join(f"`{m}`" for m in decisao["motivos"]) + ".", ""]
        return "\n".join(linhas + [rodape])
    pendentes = decisao["pendentes"]
    if pendentes:
        linhas += [f"**{len(pendentes)} de {len(decisao['itens'])} item(ns) aguardam conferência.** "
                   "Item a revisar não é erro: é uma decisão que o git não tomou sozinho ou um teste da base que mudou. "
                   "Depois de conferir cada um, confirme com um comentário neste PR que tenha só esta linha:", "",
                   "```", "/conferi " + " ".join(pendentes), "```", ""]
    else:
        linhas += [f"**Os {len(decisao['itens'])} item(ns) foram conferidos.**", ""]
    linhas += ["| ID | Item | Onde | Situação |", "|---|---|---|---|"]
    for item in decisao["itens"]:
        onde = _codigo(item["arquivo"]) if item["arquivo"] else ""
        if item["merge"]:
            onde += (" · " if onde else "") + f"merge `{item['merge'][:10]}`"
        situacao = f"conferido por `{item['confirmado_por']}`" if item["confirmado_por"] else "aguardando"
        linhas.append(f"| `{item['id']}` | {ROTULOS[item['tipo']]} | {onde} | {situacao} |")
    linhas.append("")
    aviso = "_Parte dos trechos e das explicações ficou de fora pelo tamanho; a coleta completa está no artefato do CI._"
    marcas = {i["id"]: [f"<!-- e:{i['id']} -->", "", f"<!-- /e:{i['id']} -->", ""] for i in decisao["itens"]}
    # O que entra sempre já está reservado: cabeçalho, tabela, as marcas vazias de cada item, o aviso e o marcador.
    usado = sum(len(linha) + 1 for linha in linhas) + sum(len(linha) + 1 for m in marcas.values() for linha in m) + len(aviso) + len(rodape) + 4
    omitiu = False
    for item in decisao["itens"]:
        detalhe = _detalhe(item, por_id[item["id"]])
        custo = sum(len(linha) + 1 for linha in detalhe)
        if usado + custo <= MAX_COMENTARIO:
            usado += custo
            linhas += detalhe
        else:
            omitiu = True
        bloco = blocos.get(item["id"], "")
        if bloco and usado + len(bloco) <= MAX_COMENTARIO:
            usado += len(bloco)
            marcas[item["id"]][1] = bloco
        elif bloco:
            omitiu = True
        linhas += marcas[item["id"]]
    if omitiu:
        linhas += [aviso, ""]
    return "\n".join(linhas + [rodape])


# --- explicação do agente (conferida aqui, antes de entrar no comentário) -----------------

def validar_explicacao(saida: Any, ids: set[str]) -> list[str]:
    erros: list[str] = []
    itens = saida.get("itens") if isinstance(saida, dict) else None
    if not isinstance(itens, list) or not all(isinstance(i, dict) for i in itens):
        return ["a explicação não traz a lista de itens"]
    if sorted(str(i.get("id")) for i in itens) != sorted(ids):
        erros.append("a explicação não cobre exatamente os itens do pacote")
    for item in itens:
        for campo in ("veio_da_main", "resolucao"):
            if not isinstance(item.get(campo), str) or not 0 < len(item[campo]) <= MAX_TEXTO:
                erros.append(f"{item.get('id')}: campo '{campo}' ausente ou longo demais")
        if item.get("risco") not in RISCOS:
            erros.append(f"{item.get('id')}: risco fora da lista")
        conferir = item.get("conferir")
        if not isinstance(conferir, list) or not 1 <= len(conferir) <= 5 or not all(isinstance(c, str) and 0 < len(c) <= 300 for c in conferir):
            erros.append(f"{item.get('id')}: 'conferir' precisa ter de 1 a 5 frases curtas")
    return erros


# --- passos ------------------------------------------------------------------------------

def _identificado() -> dict[str, str]:
    pedido = {"execucao": os.environ.get("EXECUCAO_IDENTIFICADA", ""), "tentativa": os.environ.get("TENTATIVA_IDENTIFICADA", ""),
              "pr": os.environ.get("PR_IDENTIFICADO", ""), "sha": os.environ.get("SHA_IDENTIFICADO", "")}
    if not ap.SHA.fullmatch(pedido["sha"]) or not all(ap.NUMERO.fullmatch(pedido[c]) for c in ("execucao", "tentativa", "pr")):
        raise gh.ErroGitHub("identidade do passo anterior ausente ou fora do formato")
    return pedido


def comentario_de_confirmacao(token: str, comentario_id: str, pr: str) -> str | None:
    """Motivo para ignorar o comentário que disparou a execução, ou None se ele é uma confirmação que vale."""
    if not ap.NUMERO.fullmatch(comentario_id) or not ap.NUMERO.fullmatch(pr):
        return "comentário ou PR fora do formato"
    comentario = gh.chamar(token, f"repos/{REPO}/issues/comments/{comentario_id}")
    usuario = (comentario or {}).get("user") or {}
    if not str((comentario or {}).get("issue_url") or "").endswith(f"/repos/{REPO}/issues/{pr}"):
        return "o comentário não é deste PR"
    if not ids_confirmados(comentario.get("body")):
        return "o comentário não é só a linha /conferi com os IDs"
    if usuario.get("type") != "User" or not isinstance(usuario.get("login"), str) or not pode_escrever(token, usuario["login"]):
        return "quem comentou não tem escrita no repositório"
    return None


def identificar(_args: argparse.Namespace) -> int:
    token = gh.token_do_ambiente()
    pedido = ap._pedido()
    comentario_id = os.environ.get("COMENTARIO_ID", "")
    if comentario_id:  # disparo por comentário: só segue se for uma confirmação que vale
        motivo = comentario_de_confirmacao(token, comentario_id, pedido["pr"])
        if motivo:
            print(f"Comentário ignorado: {motivo}.")
            return 0
    _, identidade, problemas = ap.buscar_identidade(token, pedido)
    print(f"execução {identidade['execucao']}/{identidade['tentativa']} | PR {identidade['pr']} | "
          f"identidade: {', '.join(problemas) or 'ok'}")
    if not problemas:  # com qualquer problema de identidade, nada é lido nem publicado
        saida_do_passo(pr=identidade["pr"], sha=identidade["sha_confiavel"], execucao=identidade["execucao"],
                       tentativa=identidade["tentativa"])
    return 0


def _publicar_comentario(token: str, pr: str, existente: dict[str, Any] | None, corpo: str) -> None:
    if existente is None:
        gh.chamar(token, f"repos/{REPO}/issues/{pr}/comments", {"body": corpo})
    elif existente.get("body") != corpo:
        gh.chamar(token, f"repos/{REPO}/issues/comments/{int(existente['id'])}", {"body": corpo}, metodo="PATCH")


def conferir(args: argparse.Namespace) -> int:
    token = gh.token_do_ambiente()
    pedido = _identificado()
    inicio = agora()
    _, identidade, problemas = ap.buscar_identidade(token, pedido)
    if problemas:
        print(f"A execução identificada já não é a vigente ({', '.join(problemas)}): nada publicado.")
        return 0
    pr, sha = identidade["pr"], identidade["sha"]
    artefatos = gh.chamar(token, f"repos/{REPO}/actions/runs/{identidade['execucao']}/artifacts?per_page=100").get("artifacts", [])
    do_nome = [a for a in artefatos if a.get("name") == f"conflito-{identidade['tentativa']}"]
    bruto = gh.ler_do_artefato(token, REPO, do_nome[0], "resultado-conflito.json") if len(do_nome) == 1 else None
    coleta, problema = ler_coleta(bruto, identidade)
    achados = coleta["achados"] if coleta else []
    comentarios = ler_comentarios(token, pr)
    confirmados = confirmacoes(comentarios, {a["id"] for a in achados}, lambda login: pode_escrever(token, login))
    decisao = decidir(coleta, problema, confirmados)
    resultado = decisao["resultado"]

    e = execucao()
    gravar(Path(args.saida) / "conflito-pr.json", {
        **{c: decisao[c] for c in ("resultado", "motivos", "itens", "pendentes", "conjunto")}, "pr": pr, "sha": sha,
        "esteira": {"execucao": identidade["execucao"], "tentativa": identidade["tentativa"]},
        "validador": {"execucao": e["execucao"], "tentativa": e["tentativa"], "sha": e["sha"]}, "conferido_em": agora()})
    ref = {"execucao": e["execucao"], "tentativa": e["tentativa"], "sha": sha, "pr": pr}
    card = linear.card_da_branch(identidade["branch"] or "")
    if card:
        ref["card"] = card
    tarefa = {"id": f"PR-{pr}", "titulo": f"PR #{pr}", "tipo": "pr"}
    if isinstance(identidade.get("pr_url"), str) and identidade["pr_url"].startswith("https://"):
        tarefa["url"] = identidade["pr_url"]
    evento = {
        "versao": 1, "id": f"conflito-pr-{e['execucao']}-{e['tentativa']}", "origem": "esteira", "tarefa": tarefa,
        "fase": "valida", "participante": {"tipo": "bot", "nome": "check de conflito"},
        "acao": "Confere a resolução de conflito e os testes da base", "resultado": "ok" if resultado == "aprovado" else "inconclusivo",
        "inicio": inicio, "fim": agora(), "motivo": "; ".join(decisao["motivos"])[:400] or None,
        "evidencias": [{"rotulo": f"execução {e['execucao']}, tentativa {e['tentativa']}", "url": url_execucao()}],
        "simulacao": False, "ref": ref,
    }
    if decisao["pendentes"]:
        evento["aguarda"] = {"tipo": "humano", "nome": "dev"}
    eventos = [evento]
    vistos: set[str] = set()
    for confirmacao in confirmados.values():  # o gesto humano: um evento por comentário de confirmação
        if confirmacao["comentario"] in vistos or not confirmacao["em"]:
            continue
        vistos.add(confirmacao["comentario"])
        evidencias = [{"rotulo": "comentário no PR", "url": confirmacao["url"]}] if confirmacao["url"].startswith("https://") else []
        eventos.append({
            "versao": 1, "id": f"conflito-conferido-{confirmacao['comentario']}", "origem": "esteira", "tarefa": tarefa,
            "fase": "valida", "participante": {"tipo": "humano", "nome": "dev"},
            "acao": "Confirma que conferiu os itens da resolução de conflito", "resultado": "ok",
            "inicio": confirmacao["em"], "fim": confirmacao["em"], "motivo": None, "evidencias": evidencias,
            "simulacao": False, "ref": ref})
    gravar(Path(args.saida) / "eventos.json", eventos)

    # Imediatamente antes de publicar, a identidade é conferida de novo.
    _, de_novo, problemas = ap.buscar_identidade(token, pedido)
    if problemas or de_novo["sha_confiavel"] != sha:
        print(f"A execução deixou de ser a vigente ({', '.join(problemas) or 'outro SHA'}): nada publicado.")
        return 0
    gh.chamar(token, f"repos/{REPO}/statuses/{sha}", {
        "state": ap.STATUS[resultado], "context": CONTEXTO, "description": descricao_do_status(decisao), "target_url": url_execucao()})
    print(f"conflito: {resultado} | itens: {len(decisao['itens'])} | aguardando: {len(decisao['pendentes'])} | "
          f"motivos: {'; '.join(decisao['motivos']) or 'nenhum'}")

    existente, lido = comentario_do_bot(comentarios, pr)
    explicacoes: list[str] = list(lido["explicacoes"]) if existente and lido else []
    blocos = blocos_existentes(existente["body"]) if existente and lido else {}
    # O agente explica uma vez cada conjunto de itens, enquanto houver item aguardando e dentro do teto por PR.
    # A tentativa é reservada aqui, no comentário, sob a trava do PR e antes de o job com a chave rodar:
    # duas conferências não pedem a mesma explicação, e uma chamada que falhe continua contada. Conjunto
    # já reservado não é pedido de novo, mesmo depois de uma versão com outros itens no meio.
    pedir = (os.environ.get("AGENTE_DO_PR") == "ligado" and bool(decisao["pendentes"])
             and decisao["conjunto"] not in explicacoes and len(explicacoes) < TETO_EXPLICACOES)
    if pedir:
        explicacoes.append(decisao["conjunto"])
    if decisao["itens"] or existente:
        ctx = {"pr": pr, "sha": sha, "execucao": identidade["execucao"], "tentativa": identidade["tentativa"]}
        _publicar_comentario(token, pr, existente, renderizar(decisao, achados, ctx, blocos, explicacoes))
    if pedir:
        gravar(Path(args.saida) / "pacote-conflito.json", {
            "pr": pr, "sha": sha, "esteira": {"execucao": identidade["execucao"], "tentativa": identidade["tentativa"]},
            "conjunto": decisao["conjunto"],
            "itens": [{c: a[c] for c in ("id", "tipo", "arquivo", "teste", "trecho", "truncado", "commits_da_main")} for a in achados]})
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as arquivo:
            arquivo.write(f"## Resolução de conflito do PR {pr}: {resultado}\n\n- **Versão conferida:** `{sha[:12]}`\n"
                          f"- **Itens:** {len(decisao['itens'])}, aguardando {len(decisao['pendentes'])}\n"
                          f"- **Motivos:** {'; '.join(decisao['motivos']) or 'nenhum'}\n")
    saida_do_passo(resultado=resultado, explicar="true" if pedir else "false")
    return 0


def anexar(args: argparse.Namespace) -> int:
    """Põe a explicação do agente no comentário, se a execução, o PR e o conjunto de itens ainda são os mesmos.

    A tentativa já foi reservada pelo `conferir`; aqui só entram os textos, até o limite de tamanho.
    """
    token = gh.token_do_ambiente()
    pedido = _identificado()
    pacote = ler(Path(args.entrada) / "explicacao.json")
    manifesto, itens = pacote.get("manifesto") or {}, pacote.get("itens")
    e = execucao()
    if ((manifesto.get("execucao"), manifesto.get("tentativa")) != (e["execucao"], e["tentativa"])
            or manifesto.get("pr") != pedido["pr"] or manifesto.get("sha") != pedido["sha"]):
        print("Explicação de outra execução, tentativa, PR ou versão: nada anexado.")
        return 1
    if manifesto.get("falha"):
        print(f"O agente não explicou ({manifesto['falha']}): nada a anexar; a tentativa já está contada.")
        return 0
    _, _, problemas = ap.buscar_identidade(token, pedido)
    if problemas:
        print(f"A execução deixou de ser a vigente ({', '.join(problemas)}): nada anexado.")
        return 0
    existente, lido = comentario_do_bot(ler_comentarios(token, pedido["pr"]), pedido["pr"])
    if (not existente or not lido or lido["sha"] != pedido["sha"] or lido["itens"] != manifesto.get("conjunto")
            or lido["itens"] not in lido["explicacoes"]):
        print("O comentário mudou ou não reservou esta explicação: nada anexado.")
        return 0
    corpo = existente["body"]
    ids = set(re.findall(r"<!-- e:(K-[0-9a-f]{10}) -->", corpo))
    if validar_explicacao({"itens": itens}, ids) or an.tem_segredo(json.dumps(itens, ensure_ascii=False)):
        print("Explicação recusada na revalidação: nada anexado.")
        return 0
    anexados = 0
    for item in itens:
        vazio = f"<!-- e:{item['id']} -->\n\n<!-- /e:{item['id']} -->"
        bloco = bloco_da_explicacao(item)
        if corpo.count(vazio) == 1 and len(corpo) + len(bloco) <= MAX_COMENTARIO + 4000:
            corpo = corpo.replace(vazio, f"<!-- e:{item['id']} -->\n{bloco}\n<!-- /e:{item['id']} -->")
            anexados += 1
    _publicar_comentario(token, pedido["pr"], existente, corpo)
    print(f"explicação: {anexados} de {len(itens)} item(ns) anexado(s).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="passo", required=True)
    sub.add_parser("identificar").set_defaults(func=identificar)
    p = sub.add_parser("conferir")
    p.add_argument("--saida", required=True)
    p.set_defaults(func=conferir)
    p = sub.add_parser("anexar")
    p.add_argument("--entrada", required=True)
    p.set_defaults(func=anexar)
    args = parser.parse_args()
    try:
        return args.func(args)
    except gh.ErroGitHub as erro:
        print(f"ErroGitHub: {erro}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
