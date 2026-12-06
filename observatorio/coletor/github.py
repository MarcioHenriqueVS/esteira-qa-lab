"""Fonte GitHub: execuções reais da esteira do laboratório (aceite O1, critério O4).

Só leitura, pelo `gh` já autenticado. O mapeamento (`eventos_do_github`) é puro; a
coleta (`coletar_github`) só busca os dados, com cache por tentativa concluída.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO = "MarcioHenriqueVS/esteira-qa-lab"
WORKFLOW = "esteira.yml"

Chave = Tuple[int, int]  # (execução, tentativa)

# Job -> (fase, tipo de participante, nome, ação)
MAPA_JOBS = {
    "candidata": ("valida", "bot", "candidata", "Identifica a candidata"),
    "backend": ("valida", "teste", "backend", "Lint, formatação e testes do backend"),
    "frontend": ("valida", "teste", "frontend", "Typecheck, build e testes do front"),
    "verificacao": ("verifica", "teste", "verificação", "Sobe o ambiente efêmero e roda o smoke"),
    "decisao": ("verifica", "regra", "política de avanço", "Aplica a política de avanço"),
}
ESTADO_CHECK = {"aprovado": "ok", "reprovado": "falha", "inconclusivo": "inconclusivo"}
CONCLUSAO_JOB = {
    "success": "ok",
    "failure": "falha",
    "cancelled": "cancelado",
    "skipped": "info",
    "neutral": "info",
    "timed_out": "inconclusivo",
    "action_required": "bloqueado",
    "stale": "cancelado",
}
_PR_NO_COMMIT = re.compile(r"\(#(\d+)\)")
# Convenção da fase 5 (decisão 0008): a branch de um card é LAB-<n>-descricao-curta.
_BRANCH_DO_CARD = re.compile(r"^(LAB-[0-9]{1,6})-[a-z0-9]+(?:-[a-z0-9]+)*$")


def _tarefa_pr(pr: Dict[str, Any]) -> Dict[str, str]:
    return {"id": f"PR-{pr['number']}", "titulo": pr["title"], "tipo": "pr", "url": pr["html_url"]}


def _vinculo(pr: Optional[Dict[str, Any]], repo: str) -> Dict[str, str]:
    """PR e, quando a branch segue a convenção inteira e é do próprio repositório, o card. Vai no `ref` do evento."""
    if not pr:
        return {}
    vinculo = {"pr": str(pr["number"])}
    cabeca = pr.get("head") or {}
    achado = _BRANCH_DO_CARD.match(cabeca.get("ref") or "")
    if achado and (cabeca.get("repo") or {}).get("full_name") == repo:
        vinculo["card"] = achado.group(1)
    return vinculo


def _pr_da_execucao(
    execucao: Dict[str, Any],
    decisoes_da_execucao: List[Optional[Dict[str, Any]]],
    prs_por_numero: Dict[int, Dict[str, Any]],
    prs_por_branch: Dict[str, List[Dict[str, Any]]],
) -> Optional[Dict[str, Any]]:
    """O PR associado pelo GitHub; senão o número numa decisão da execução; senão o da branch, aberto na execução.

    Em qualquer caso, o PR só vale se a branch e o repositório de origem da execução forem os do PR: a
    execução de um fork nunca entra no PR (nem no card) de outro repositório. Na divergência, fica separada.
    """
    momento = execucao["created_at"]
    origem = (execucao.get("head_repository") or {}).get("full_name")
    branch = execucao.get("head_branch") or ""

    def compativel(pr: Dict[str, Any]) -> bool:
        cabeca = pr.get("head") or {}
        return origem is not None and cabeca.get("ref") == branch and (cabeca.get("repo") or {}).get("full_name") == origem

    for associado in execucao.get("pull_requests") or []:
        pr = prs_por_numero.get(associado.get("number"))
        if pr:
            return pr if compativel(pr) else None
    for decisao in decisoes_da_execucao:
        numero = (decisao or {}).get("pr")
        if isinstance(numero, (int, str)) and str(numero).isdigit() and int(numero) in prs_por_numero:
            pr = prs_por_numero[int(numero)]
            return pr if compativel(pr) else None
    # Fallback pela branch: só PR aberto naquele momento, do mesmo repositório de origem, e único.
    candidatos = [p for p in prs_por_branch.get(branch, [])
                  if p["created_at"] <= momento and (not p.get("closed_at") or p["closed_at"] >= momento) and compativel(p)]
    return candidatos[0] if len(candidatos) == 1 else None


def _pr_do_push(execucao: Dict[str, Any], prs: List[Dict[str, Any]]):
    """Entre os PRs mesclados na main: (PR, conferido pelo SHA do merge?). Na falta do SHA, o "(#N)" do commit,
    que é só indicação: vira referência no evento, sem ligar o push ao PR nem a um card."""
    mesclados = {p["number"]: p for p in prs if p.get("merged_at") and (p.get("base") or {}).get("ref") == "main"}
    for pr in mesclados.values():
        if pr.get("merge_commit_sha") == execucao["head_sha"]:
            return pr, True
    linhas = ((execucao.get("head_commit") or {}).get("message") or "").splitlines()
    achado = _PR_NO_COMMIT.search(linhas[0]) if linhas else None
    return (mesclados.get(int(achado.group(1))) if achado else None), False


def eventos_do_github(
    prs: List[Dict[str, Any]],
    execucoes: List[Dict[str, Any]],
    jobs: Dict[Chave, List[Dict[str, Any]]],
    decisoes: Dict[Chave, Optional[Dict[str, Any]]],
    repo: str = REPO,
) -> List[Dict[str, Any]]:
    eventos: List[Dict[str, Any]] = []
    prs_por_numero = {p["number"]: p for p in prs}
    prs_por_branch: Dict[str, List[Dict[str, Any]]] = {}
    for pr in prs:
        prs_por_branch.setdefault(pr["head"]["ref"], []).append(pr)

    for pr in sorted(prs, key=lambda p: p["number"]):
        tarefa = _tarefa_pr(pr)
        base = {"versao": 1, "origem": "github", "tarefa": tarefa, "motivo": None, "simulacao": False,
                "evidencias": [{"rotulo": f"PR #{pr['number']}", "url": pr["html_url"]}], "ref": _vinculo(pr, repo)}
        eventos.append({**base, "id": f"gh-pr-{pr['number']}-aberto", "fase": "implementa",
                        "participante": {"tipo": "humano", "nome": "autor do PR"},
                        "acao": f"Abre o PR #{pr['number']}", "resultado": "info",
                        "inicio": pr["created_at"], "fim": pr["created_at"]})
        if pr.get("merged_at"):
            eventos.append({**base, "id": f"gh-pr-{pr['number']}-mesclado", "fase": "integra",
                            "participante": {"tipo": "bot", "nome": "GitHub"},
                            "acao": f"GitHub registra o merge do PR #{pr['number']}", "resultado": "ok",
                            "inicio": pr["merged_at"], "fim": pr["merged_at"], "fecha_tarefa": "integrada"})
        elif pr.get("state") == "closed" and pr.get("closed_at"):
            eventos.append({**base, "id": f"gh-pr-{pr['number']}-fechado", "fase": "integra",
                            "participante": {"tipo": "humano", "nome": "autor do PR"},
                            "acao": f"Fecha o PR #{pr['number']} sem merge", "resultado": "info",
                            "inicio": pr["closed_at"], "fim": pr["closed_at"], "fecha_tarefa": "descartada"})

    for execucao in sorted(execucoes, key=lambda e: (e["created_at"], e["id"])):
        ident = execucao["id"]
        tentativas = range(1, (execucao.get("run_attempt") or 1) + 1)
        decisoes_da_execucao = [decisoes.get((ident, n)) for n in tentativas]
        # Vínculo resolvido uma vez por execução e aplicado a todas as tentativas.
        contexto = _contexto_da_execucao(execucao, decisoes_da_execucao, prs, prs_por_numero, prs_por_branch, repo)
        for tentativa in tentativas:
            chave = (ident, tentativa)
            if chave in jobs:
                eventos.extend(_eventos_da_tentativa(execucao, tentativa, jobs[chave], decisoes.get(chave), *contexto))
    return eventos


def _contexto_da_execucao(execucao, decisoes_da_execucao, prs, prs_por_numero, prs_por_branch, repo):
    """(tarefa, fase fixa, prefixo da ação, simulação, vínculo com PR e card) da execução inteira."""
    vinculo: Dict[str, str] = {}
    ident = execucao["id"]
    evento_gh = execucao.get("event")
    fase_fixa: Optional[str] = None
    prefixo = ""
    simulacao = False
    if evento_gh == "pull_request":
        pr = _pr_da_execucao(execucao, decisoes_da_execucao, prs_por_numero, prs_por_branch)
        vinculo = _vinculo(pr, repo)
        branch = execucao.get("head_branch")
        tarefa = _tarefa_pr(pr) if pr else {"id": f"EXEC-{ident}", "titulo": f"Execução {ident} (branch {branch}, sem PR vinculado)",
                                            "tipo": "execucao", "url": execucao["html_url"]}
    elif evento_gh == "push":
        pr, pelo_sha = _pr_do_push(execucao, prs)
        sha7 = execucao["head_sha"][:7]
        if pr and pelo_sha:
            vinculo = _vinculo(pr, repo)
            tarefa = _tarefa_pr(pr)
        else:  # sem o SHA do merge conferido, o push fica na tarefa dele; o "(#N)" do commit vai só como referência
            vinculo = {"pr": str(pr["number"])} if pr else {}
            tarefa = {"id": f"MAIN-{sha7}", "titulo": f"Push na main {sha7}", "tipo": "main"}
        fase_fixa = "integra"
        prefixo = "CI pós-merge: "
    else:
        simular = next((d.get("simulacao") for d in decisoes_da_execucao if d and d.get("simulacao")), None)
        simulacao = bool(simular) and simular != "nenhuma"
        tarefa = {
            "id": f"SIM-{ident}",
            "titulo": f"Simulação: {simular}" if simulacao else f"Disparo manual {ident}",
            "tipo": "simulacao" if simulacao else "disparo",
            "url": execucao["html_url"],
        }
    return tarefa, fase_fixa, prefixo, simulacao, vinculo


def _eventos_da_tentativa(execucao, tentativa, jobs_tentativa, decisao, tarefa, fase_fixa, prefixo, simulacao, vinculo):
    ident = execucao["id"]
    checks = {c.get("check"): c for c in (decisao or {}).get("checks") or [] if isinstance(c, dict)}
    eventos = []
    for job in sorted(jobs_tentativa, key=lambda j: (j.get("started_at") or j.get("created_at") or "", j["id"])):
        if not job.get("started_at"):
            continue  # na fila: não é trabalho; o intervalo fica como tempo sem atividade
        # A decisão tem outro nome fora do PR (decisao-main, decisao-manual; decisão 0013).
        nome_job = "decisao" if str(job["name"]).startswith("decisao-") else job["name"]
        fase, tipo, nome, acao = MAPA_JOBS.get(nome_job, ("valida", "bot", nome_job, f"Job {nome_job}"))
        motivo = None
        if job.get("status") != "completed" or job.get("completed_at") is None:
            resultado = "em_andamento"
        elif nome_job == "decisao" and decisao and decisao.get("resultado") in ESTADO_CHECK:
            resultado = ESTADO_CHECK[decisao["resultado"]]
            motivo = decisao.get("motivo")
            acao = f"{acao}: {decisao['resultado']}"
        elif nome_job in checks and checks[nome_job].get("estado") in ESTADO_CHECK:
            resultado = ESTADO_CHECK[checks[nome_job]["estado"]]
            motivo = checks[nome_job].get("motivo")
        elif nome_job == "decisao":
            resultado = "info"
            acao = f"{acao}: decisão desconhecida"
            motivo = f"sem decisao.json; o job terminou como {job.get('conclusion') or 'desconhecido'}"
        else:
            resultado = CONCLUSAO_JOB.get(job.get("conclusion") or "", "info")
            if nome_job in MAPA_JOBS:
                motivo = "sem decisao.json: resultado pela conclusão do job"
        inicio = job["started_at"]
        fim = None if resultado == "em_andamento" else (job.get("completed_at") or inicio)
        if fim is not None and fim < inicio:
            fim = inicio
        eventos.append({
            "versao": 1,
            "id": f"gh-{ident}-{tentativa}-{job['id']}",
            "origem": "github",
            "tarefa": tarefa,
            "fase": fase_fixa or fase,
            "participante": {"tipo": tipo, "nome": nome},
            "acao": prefixo + acao,
            "resultado": resultado,
            "inicio": inicio,
            "fim": fim,
            "motivo": motivo,
            "evidencias": [{"rotulo": f"execução {ident}, tentativa {tentativa}",
                            "url": job.get("html_url") or execucao["html_url"]}],
            "simulacao": simulacao,
            "ref": {"sha": execucao["head_sha"], "execucao": str(ident), "tentativa": str(tentativa), **vinculo},
        })
    return eventos


def _gh_json(argumentos: List[str]) -> Any:
    saida = subprocess.run(["gh", *argumentos], capture_output=True, text=True, timeout=90, check=True)
    return json.loads(saida.stdout)


def _decisao(repo: str, ident: int, tentativa: int, pasta: Path) -> Optional[Dict[str, Any]]:
    arquivo = pasta / "decisao.json"
    if not arquivo.exists():
        baixou = subprocess.run(
            ["gh", "run", "download", str(ident), "-R", repo, "-n", f"decisao-{tentativa}", "-D", str(pasta)],
            capture_output=True, text=True, timeout=120,
        )
        achados = sorted(pasta.rglob("decisao.json")) if baixou.returncode == 0 else []
        if not achados:
            return None
        arquivo = achados[0]
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except ValueError:
        return None
    return dados if isinstance(dados, dict) else None


def coletar_github(cache: Path, repo: str = REPO) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Busca PRs, execuções, jobs e decisões de todas as tentativas; devolve (eventos, avisos)."""
    avisos: List[str] = []
    prs = _gh_json(["api", f"repos/{repo}/pulls?state=all&per_page=100"])
    execucoes = _gh_json(["api", f"repos/{repo}/actions/workflows/{WORKFLOW}/runs?per_page=100"])["workflow_runs"]
    if len(execucoes) == 100:
        avisos.append("Só as 100 execuções mais recentes foram lidas.")
    jobs: Dict[Chave, List[Dict[str, Any]]] = {}
    decisoes: Dict[Chave, Optional[Dict[str, Any]]] = {}
    for execucao in execucoes:
        ident = execucao["id"]
        ultima = execucao.get("run_attempt") or 1
        for tentativa in range(1, ultima + 1):
            # Tentativas anteriores à última já terminaram; a última só quando a execução terminou.
            concluida = tentativa < ultima or execucao.get("status") == "completed"
            pasta = cache / f"{ident}-{tentativa}"
            arquivo_jobs = pasta / "jobs.json"
            if concluida and arquivo_jobs.exists():
                jobs[(ident, tentativa)] = json.loads(arquivo_jobs.read_text(encoding="utf-8"))
            else:
                caminho = f"repos/{repo}/actions/runs/{ident}/attempts/{tentativa}/jobs?per_page=100"
                jobs[(ident, tentativa)] = _gh_json(["api", caminho])["jobs"]
                if concluida:
                    pasta.mkdir(parents=True, exist_ok=True)
                    arquivo_jobs.write_text(json.dumps(jobs[(ident, tentativa)]), encoding="utf-8")
            if concluida:
                pasta.mkdir(parents=True, exist_ok=True)
                decisoes[(ident, tentativa)] = _decisao(repo, ident, tentativa, pasta)
                if decisoes[(ident, tentativa)] is None:
                    avisos.append(f"Execução {ident}, tentativa {tentativa}: sem decisao.json; resultados pela conclusão dos jobs.")
    na_fila = sum(1 for lista in jobs.values() for j in lista if not j.get("started_at") and j.get("status") != "completed")
    if na_fila:
        avisos.append(f"{na_fila} job(s) ainda na fila: não entram como trabalho.")
    return eventos_do_github(prs, execucoes, jobs, decisoes, repo), avisos
