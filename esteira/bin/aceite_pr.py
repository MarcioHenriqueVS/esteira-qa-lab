"""Check do aceite do PR (decisão 0009): o PR tem card com aceite confirmado, e cada critério
do aceite tem um teste que o cita e passou na execução oficial da esteira.

Roda num workflow confiável (só código da main; nunca baixa o código do PR), em três passos,
cada um com a credencial de que precisa:

    coletar   (token do GitHub, leitura)  confere a execução da esteira e lê a evidência dela, como dado
    conferir  (chave de leitura do Linear) lê o card e decide: aprovado, reprovado ou inconclusivo
    publicar  (token do GitHub, status)   publica o commit status `aceite` no SHA conferido

Log, artefato e eventos levam códigos, identificadores e contagens, nunca texto do card.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

import aceite as ac
import analise as an
import github_api as gh
import linear
from analista_card import REPO, agora, execucao, gravar, ler, saida_do_passo, url_execucao

RAIZ = Path(__file__).resolve().parents[2]
WORKFLOW = ".github/workflows/esteira.yml"
CONTEXTO = "aceite"
SHA = re.compile(r"^[0-9a-f]{40}$")
NUMERO = re.compile(r"^[0-9]{1,12}$")
PEDIDO = re.compile(r"^[a-z0-9-]{0,64}$")
ESTADOS_DE_CITACAO = ("passou", "falhou", "outro")
ESTADOS_DO_CARD = ("unstarted", "started")  # depois de confirmado e antes de entregue
STATUS = {"aprovado": "success", "reprovado": "failure", "inconclusivo": "error"}
DESCRICAO = {
    "aprovado": "Card com aceite confirmado e critérios cobertos por testes",
    "reprovado": "Há critério do aceite sem teste aprovado que o cite",
    "inconclusivo": "Não foi possível confirmar o aceite do card para este PR",
}


def politica() -> dict[str, Any]:
    return tomllib.loads((RAIZ / "esteira" / "politicas" / "avanco.toml").read_text(encoding="utf-8"))


def _json(bruto: bytes | None) -> dict[str, Any] | None:
    try:
        dados = json.loads(bruto) if bruto is not None else None
    except ValueError:
        return None
    return dados if isinstance(dados, dict) else None


# --- identidade da execução (dados da API do GitHub) -----------------------------------

def conferir_identidade(run: dict[str, Any], pr: dict[str, Any] | None, do_sha: list[dict[str, Any]],
                        pedido: dict[str, str]) -> tuple[dict[str, Any], list[str]]:
    """Identidade (repositório, execução, tentativa, SHA, PR, branch) e os problemas que a invalidam.

    `sha_confiavel` só é preenchido quando a execução é mesmo do workflow `esteira` deste
    repositório: é o único SHA em que um status pode ser publicado.
    """
    problemas: list[str] = []
    do_repo = (run.get("repository") or {}).get("full_name") == REPO and run.get("path") == WORKFLOW
    sha = run.get("head_sha") if isinstance(run.get("head_sha"), str) and SHA.match(run["head_sha"]) else None
    identidade: dict[str, Any] = {
        "execucao": str(run.get("id")), "tentativa": str(run.get("run_attempt")), "sha": sha,
        "sha_confiavel": sha if do_repo else None, "pr": None, "branch": None, "pr_url": None,
    }
    if not do_repo or sha is None:
        return identidade, ["execucao-de-outro-workflow"]
    if run.get("event") != "pull_request":
        problemas.append("execucao-sem-pr")
    if run.get("status") != "completed":
        problemas.append("execucao-em-andamento")
    if pedido.get("tentativa") and pedido["tentativa"] != identidade["tentativa"]:
        problemas.append("tentativa-superada")
    if (run.get("head_repository") or {}).get("full_name") != REPO:
        problemas.append("pr-de-fork")
    if pr is None:
        return identidade, problemas + ["pr-indeterminado"]
    cabeca, base = pr.get("head") or {}, pr.get("base") or {}
    identidade.update(pr=str(pr.get("number")), branch=cabeca.get("ref"), pr_url=pr.get("html_url"))
    if base.get("ref") != "main" or (base.get("repo") or {}).get("full_name") != REPO:
        problemas.append("pr-para-outro-destino")
    if (cabeca.get("repo") or {}).get("full_name") != REPO and "pr-de-fork" not in problemas:
        problemas.append("pr-de-fork")
    if pr.get("state") != "open":
        problemas.append("pr-fechado")
    if cabeca.get("sha") != sha:
        problemas.append("pr-avancou")
    # A execução conferida tem de ser a oficial mais recente daquele PR e daquele SHA.
    do_pr = [r for r in do_sha if any(p.get("number") == pr.get("number") for p in r.get("pull_requests") or [])]
    mais_recente = max(do_pr, key=lambda r: (r.get("created_at") or "", r.get("id") or 0), default=None)
    if mais_recente is None or mais_recente.get("id") != run.get("id"):
        problemas.append("execucao-superada")
    if (pedido.get("pr") and pedido["pr"] != identidade["pr"]) or (pedido.get("sha") and pedido["sha"] != sha):
        problemas.append("pedido-divergente")
    return identidade, problemas


# --- evidência da execução (artefatos, lidos como dado) --------------------------------

def checks_obrigatorios(pol: dict[str, Any]) -> list[str]:
    return [c["nome"] for c in pol.get("checks", []) if c.get("obrigatorio")]


def _citacao_valida(c: Any) -> bool:
    return (isinstance(c, dict) and isinstance(c.get("card"), str) and isinstance(c.get("criterio"), str)
            and bool(linear.CARD_VALIDO.match(c["card"])) and bool(re.fullmatch(r"C[0-9]{1,3}", c["criterio"]))
            and c.get("estado") in ESTADOS_DE_CITACAO
            and all(isinstance(c.get(campo), str) and 0 < len(c[campo]) <= 200 for campo in ("runner", "teste")))


def ler_evidencia(arquivos: dict[str, bytes | None], identidade: dict[str, Any], jobs: list[str]) -> tuple[list[dict[str, str]], list[str]]:
    """Citações de critério dos resultados dos jobs e os problemas da evidência.

    `arquivos` mapeia `decisao` e cada job ao conteúdo bruto do JSON esperado (None se ausente).
    Só conta evidência da mesma versão, execução e tentativa, coerente entre si: decisão aprovada
    e cada resultado obrigatório aprovado. Qualquer citação fora do esquema invalida o relatório.
    """
    problemas: list[str] = []
    citacoes: list[dict[str, str]] = []

    def da_tentativa(dados: dict[str, Any]) -> bool:
        return (dados.get("sha") == identidade["sha"] and str(dados.get("run_id")) == identidade["execucao"]
                and str(dados.get("run_attempt")) == identidade["tentativa"])

    decisao = _json(arquivos.get("decisao"))
    if decisao is None:
        problemas.append("decisao-ausente")
    elif not da_tentativa(decisao) or str(decisao.get("pr")) != identidade["pr"] or decisao.get("simulacao"):
        problemas.append("decisao-de-outra-execucao")
    elif decisao.get("resultado") != "aprovado":
        problemas.append("candidata-nao-aprovada")
    for job in jobs:
        dados = _json(arquivos.get(job))
        if dados is None:
            problemas.append("resultado-ausente")
        elif dados.get("job") != job or not da_tentativa(dados):
            problemas.append("resultado-de-outra-execucao")
        elif dados.get("estado") != "aprovado":
            problemas.append("resultado-nao-aprovado")
        elif dados.get("formato_evidencia") != 2:
            problemas.append("evidencia-sem-citacoes")
        elif not isinstance(dados.get("citacoes"), list) or not all(_citacao_valida(c) for c in dados["citacoes"]):
            problemas.append("citacoes-malformadas")
        else:
            citacoes += [{"card": c["card"], "criterio": c["criterio"], "estado": c["estado"]} for c in dados["citacoes"]]
    return citacoes, sorted(set(problemas))


# --- decisão ---------------------------------------------------------------------------

def situacao_do_aceite(card: dict[str, Any], autor: str) -> tuple[dict[str, Any], dict[str, str] | None, list[str]]:
    """O aceite lido da descrição, o registro do porteiro e os problemas que impedem tratá-lo como confirmado."""
    aceite = ac.extrair(card.get("description"))
    _, rodape = ac.comentario_do_porteiro(card, autor)
    problemas: list[str] = []
    if an.estado_do_card(card) not in ESTADOS_DO_CARD:
        problemas.append("card-fora-do-fluxo")
    if rodape is None:
        problemas.append("aceite-sem-registro")
    elif rodape["situacao"] != "confirmado":
        problemas.append("aceite-nao-confirmado")
    elif rodape["contrato"] != ac.contrato(aceite):
        problemas.append("aceite-alterado-depois-da-confirmacao")
    if ac.conferir(aceite, card):  # prioridade e reprodução podem mudar sem mudar o contrato
        problemas.append("aceite-incompleto")
    return aceite, rodape, problemas


def cobertura(aceite: dict[str, Any], card_id: str, citacoes: list[dict[str, str]]) -> tuple[list[dict[str, Any]], int]:
    """Por critério do aceite, quantos testes que o citam passaram; e quantas citações são de critério que não existe."""
    do_card = [c for c in citacoes if c["card"] == card_id]
    ids = [c["id"] for c in aceite["criterios"]]
    criterios = [{"id": i, "aprovados": sum(1 for c in do_card if c["criterio"] == i and c["estado"] == "passou"),
                  "citacoes": sum(1 for c in do_card if c["criterio"] == i)} for i in ids]
    return criterios, sum(1 for c in do_card if c["criterio"] not in ids)


def decidir(entrada: dict[str, Any], card: dict[str, Any] | None, autor: str, problema_do_card: str | None) -> dict[str, Any]:
    """Resultado do check. Qualquer falta de confirmação ou de evidência deixa inconclusivo; reprovado só com
    tudo conferido e algum critério sem teste aprovado."""
    saida: dict[str, Any] = {"resultado": "inconclusivo", "motivos": [], "card": entrada.get("card"), "card_uuid": None,
                             "contrato": None, "versao_contrato": None, "criterios": [], "citacoes_sem_criterio": 0}
    if entrada["problemas_identidade"]:
        return {**saida, "motivos": entrada["problemas_identidade"]}
    if not entrada.get("card"):
        return {**saida, "motivos": ["sem-card"]}
    if card is None:
        return {**saida, "motivos": [problema_do_card or "card-indisponivel"]}
    aceite, rodape, problemas = situacao_do_aceite(card, autor)
    saida.update(card_uuid=card["id"], contrato=rodape["contrato"] if rodape else None,
                 versao_contrato=int(rodape["versao"]) if rodape else None)
    motivos = problemas + entrada["problemas_evidencia"]
    if motivos:
        return {**saida, "motivos": motivos}
    criterios, sem_criterio = cobertura(aceite, entrada["card"], entrada["citacoes"])
    saida.update(criterios=criterios, citacoes_sem_criterio=sem_criterio)
    faltando = [c["id"] for c in criterios if c["aprovados"] == 0]
    if faltando:
        return {**saida, "resultado": "reprovado", "motivos": ["criterio-sem-teste-aprovado: " + ", ".join(faltando)]}
    return {**saida, "resultado": "aprovado"}


# --- passos ----------------------------------------------------------------------------

def _pedido() -> dict[str, str]:
    """Entradas do disparo, só as que têm o formato esperado.

    O valor é conferido como chegou, sem aparar espaços: o grupo de concorrência do workflow é
    montado com o SHA bruto, e um SHA com espaço cairia em outra fila publicando no mesmo commit.
    """
    bruto = {nome: os.environ.get(variavel, "") for nome, variavel in
             (("execucao", "ESTEIRA_EXECUCAO"), ("tentativa", "ESTEIRA_TENTATIVA"), ("pr", "PEDIDO_PR"),
              ("sha", "PEDIDO_SHA"), ("pedido", "PEDIDO_ID"))}
    formatos = {"execucao": NUMERO, "tentativa": NUMERO, "pr": NUMERO, "sha": SHA, "pedido": PEDIDO}
    for nome, valor in bruto.items():
        if valor and not formatos[nome].fullmatch(valor):
            raise gh.ErroGitHub(f"entrada '{nome}' fora do formato")
    return bruto


def buscar_identidade(token: str, pedido: dict[str, str]) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Lê da API a execução, o PR e as execuções do mesmo SHA, e devolve (execução, identidade, problemas)."""
    numero_da_execucao = pedido.get("execucao") or ""
    if not numero_da_execucao:  # disparo manual só com o PR: a execução oficial mais recente do head atual
        if not pedido.get("pr"):
            raise gh.ErroGitHub("informe a execução da esteira ou o PR")
        pr_pedido = gh.chamar(token, f"repos/{REPO}/pulls/{pedido['pr']}")
        sha_do_pr = ((pr_pedido or {}).get("head") or {}).get("sha") or ""
        if not SHA.match(sha_do_pr):
            raise gh.ErroGitHub("PR sem head legível")
        lista = gh.chamar(token, f"repos/{REPO}/actions/workflows/esteira.yml/runs?event=pull_request&head_sha={sha_do_pr}&per_page=50")
        candidatas = [r for r in lista.get("workflow_runs", []) if any(str(p.get("number")) == pedido["pr"] for p in r.get("pull_requests") or [])]
        if not candidatas:
            raise gh.ErroGitHub("nenhuma execução da esteira para o head atual do PR")
        numero_da_execucao = str(max(candidatas, key=lambda r: (r.get("created_at") or "", r.get("id") or 0))["id"])
    run = gh.chamar(token, f"repos/{REPO}/actions/runs/{numero_da_execucao}")
    numeros = [p.get("number") for p in run.get("pull_requests") or [] if (p.get("base") or {}).get("ref") == "main"]
    pr = gh.chamar(token, f"repos/{REPO}/pulls/{int(numeros[0])}") if len(numeros) == 1 and isinstance(numeros[0], int) else None
    do_sha: list[dict[str, Any]] = []
    if isinstance(run.get("head_sha"), str) and SHA.match(run["head_sha"]):
        do_sha = gh.chamar(token, f"repos/{REPO}/actions/workflows/esteira.yml/runs?event=pull_request&head_sha={run['head_sha']}&per_page=50").get("workflow_runs", [])
    identidade, problemas = conferir_identidade(run, pr, do_sha, pedido)
    return run, identidade, problemas


def publicavel(problemas: list[str], pedido: dict[str, str]) -> bool:
    """O status só é publicado com a identidade inteira confirmada e com o SHA no pedido.

    É o SHA do pedido que põe a execução na fila daquele SHA (uma conferência por vez, na ordem).
    Disparo manual só com o PR é diagnóstico: mostra o resultado e não publica.
    """
    return not problemas and bool(pedido.get("sha"))


def coletar(args: argparse.Namespace) -> int:
    token = gh.token_do_ambiente()
    pedido = _pedido()
    pol = politica()
    run, identidade, problemas = buscar_identidade(token, pedido)

    citacoes: list[dict[str, str]] = []
    problemas_evidencia: list[str] = []
    if not problemas:  # só lê a evidência de uma execução cuja identidade foi confirmada
        jobs = checks_obrigatorios(pol)
        tentativa = identidade["tentativa"]
        artefatos = gh.chamar(token, f"repos/{REPO}/actions/runs/{identidade['execucao']}/artifacts?per_page=100").get("artifacts", [])
        por_nome: dict[str, list[dict[str, Any]]] = {}
        for artefato in artefatos:
            por_nome.setdefault(str(artefato.get("name")), []).append(artefato)

        def conteudo(nome_do_artefato: str, arquivo: str) -> bytes | None:
            achados = por_nome.get(nome_do_artefato, [])
            return gh.ler_do_artefato(token, REPO, achados[0], arquivo) if len(achados) == 1 else None

        arquivos = {"decisao": conteudo(f"decisao-{tentativa}", "decisao.json")}
        arquivos.update({job: conteudo(f"resultado-{job}-{tentativa}", f"resultado-{job}.json") for job in jobs})
        citacoes, problemas_evidencia = ler_evidencia(arquivos, identidade, jobs)
        if run.get("conclusion") != "success":  # a execução inteira tem de ter terminado com sucesso
            problemas_evidencia = sorted(set(problemas_evidencia + ["candidata-nao-aprovada"]))

    card = linear.card_da_branch(identidade["branch"] or "") if not problemas else None
    gravar(Path(args.privado) / "entrada.json", {
        "identidade": identidade, "problemas_identidade": problemas, "problemas_evidencia": problemas_evidencia,
        "citacoes": citacoes, "card": card, "pedido": pedido["pedido"], "politica_versao": pol.get("versao"),
        "modo": (pol.get("aceite") or {}).get("modo"),
    })
    if not problemas and not pedido["sha"]:
        print("Pedido sem SHA: conferência de diagnóstico, nenhum status será publicado.")
    print(f"execução {identidade['execucao']}/{identidade['tentativa']} | PR {identidade['pr']} | card {card} | "
          f"identidade: {', '.join(problemas) or 'ok'} | evidência: {', '.join(problemas_evidencia) or 'ok'} | "
          f"citações: {len(citacoes)}")
    if publicavel(problemas, pedido):
        saida_do_passo(sha=identidade["sha_confiavel"], pr=identidade["pr"], execucao=identidade["execucao"],
                       tentativa=identidade["tentativa"])
    return 0


def conferir(args: argparse.Namespace) -> int:
    entrada = ler(Path(args.privado) / "entrada.json")
    identidade = entrada["identidade"]
    inicio = agora()
    card: dict[str, Any] | None = None
    problema_do_card: str | None = None
    autor = ""
    if not entrada["problemas_identidade"] and entrada.get("card"):
        try:
            linear.exigir_destino()
            chave = linear.chave_do_ambiente("LINEAR_API_KEY")
            linear.identidade(chave)
            autor = linear.config()["publicador_usuario_uuid"]
            card = linear.ler_card(chave, entrada["card"], marca=ac.MARCA)
        except linear.ErroLinear as erro:
            print(f"Linear: {erro}")
            problema_do_card = "card-indisponivel"
    decisao = decidir(entrada, card, autor, problema_do_card)
    e = execucao()
    aceite_do_pr = {
        **decisao, "pr": identidade["pr"], "sha": identidade["sha"],
        "esteira": {"execucao": identidade["execucao"], "tentativa": identidade["tentativa"]},
        "validador": {"execucao": e["execucao"], "tentativa": e["tentativa"], "sha": e["sha"]},
        "pedido": entrada.get("pedido") or "", "politica_versao": entrada.get("politica_versao"),
        "modo": entrada.get("modo"), "conferido_em": agora(),
    }
    gravar(Path(args.saida) / "aceite.json", aceite_do_pr)

    resultado = decisao["resultado"]
    motivo = "; ".join(decisao["motivos"])[:400] or None
    if identidade["pr"]:  # sem PR identificado não há tarefa a que ligar o evento
        ref = {"execucao": e["execucao"], "tentativa": e["tentativa"], "sha": identidade["sha"] or "", "pr": identidade["pr"]}
        evidencias = [{"rotulo": f"execução {e['execucao']}, tentativa {e['tentativa']}", "url": url_execucao()}]
        if card is not None:
            tarefa = {"id": card["identifier"], "titulo": card["title"], "tipo": "card", "url": card["url"]}
            ref.update(card_uuid=card["id"], card=card["identifier"])
        else:
            tarefa = {"id": f"PR-{identidade['pr']}", "titulo": f"PR #{identidade['pr']}", "tipo": "pr"}
            if isinstance(identidade.get("pr_url"), str) and identidade["pr_url"].startswith("https://"):
                tarefa["url"] = identidade["pr_url"]
        evento = {
            "versao": 1, "id": f"aceite-pr-{e['execucao']}-{e['tentativa']}", "origem": "esteira", "tarefa": tarefa,
            "fase": "valida", "participante": {"tipo": "bot", "nome": "check do aceite"},
            "acao": "Confere o card, o aceite confirmado e os testes que citam cada critério",
            "resultado": {"aprovado": "ok", "reprovado": "falha", "inconclusivo": "inconclusivo"}[resultado],
            "inicio": inicio, "fim": agora(), "motivo": motivo, "evidencias": evidencias, "simulacao": False, "ref": ref,
        }
        if resultado != "aprovado":
            evento["aguarda"] = {"tipo": "humano", "nome": "dev"}
        gravar(Path(args.saida) / "eventos.json", [evento])

    cobertos = sum(1 for c in decisao["criterios"] if c["aprovados"])
    print(f"aceite: {resultado}" + (f" ({motivo})" if motivo else "") + f" | critérios cobertos: {cobertos}/{len(decisao['criterios'])}")
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as arquivo:
            arquivo.write(f"## Aceite do PR: {resultado}\n\n- **PR:** {identidade['pr']} · **card:** {decisao['card']} · "
                          f"**versão conferida:** `{(identidade['sha'] or '')[:12]}`\n- **Motivos:** {motivo or 'nenhum'}\n"
                          f"- **Critérios cobertos:** {cobertos} de {len(decisao['criterios'])}\n")
    saida_do_passo(resultado=resultado)
    return 0


def publicar(_args: argparse.Namespace) -> int:
    """Publica o status no SHA conferido. Estado e descrição vêm de tabelas fixas; nada de texto livre.

    Imediatamente antes de publicar, a identidade é conferida de novo: se entre a conferência e este
    passo o PR avançou ou fechou, ou surgiu execução ou tentativa mais nova, nada é publicado
    (um validador atrasado não sobrescreve o do mais recente).
    """
    token = gh.token_do_ambiente()
    sha, resultado = os.environ.get("SHA_CONFERIDO", ""), os.environ.get("RESULTADO", "")
    conferido = {"execucao": os.environ.get("EXECUCAO_CONFERIDA", ""), "tentativa": os.environ.get("TENTATIVA_CONFERIDA", ""),
                 "pr": os.environ.get("PR_CONFERIDO", ""), "sha": sha}
    if not SHA.match(sha) or not all(NUMERO.match(conferido[c]) for c in ("execucao", "tentativa", "pr")):
        print("Sem identidade conferida: nenhum status publicado.")
        return 0
    _, identidade, problemas = buscar_identidade(token, conferido)
    if problemas or identidade["sha_confiavel"] != sha:
        print(f"A execução conferida já não é a vigente ({', '.join(problemas) or 'outro SHA'}): nenhum status publicado.")
        return 0
    if resultado not in STATUS:
        resultado = "inconclusivo"
    gh.chamar(token, f"repos/{REPO}/statuses/{sha}", {
        "state": STATUS[resultado], "context": CONTEXTO, "description": DESCRICAO[resultado], "target_url": url_execucao()})
    print(f"status {CONTEXTO}={STATUS[resultado]} publicado em {sha[:12]}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="passo", required=True)
    p = sub.add_parser("coletar")
    p.add_argument("--privado", required=True, help="pasta só do runner; nunca vira artefato")
    p.set_defaults(func=coletar)
    p = sub.add_parser("conferir")
    p.add_argument("--privado", required=True)
    p.add_argument("--saida", required=True)
    p.set_defaults(func=conferir)
    p = sub.add_parser("publicar")
    p.set_defaults(func=publicar)
    args = parser.parse_args()
    try:
        return args.func(args)
    except (gh.ErroGitHub, linear.ErroLinear) as erro:
        print(f"{type(erro).__name__}: {erro}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
