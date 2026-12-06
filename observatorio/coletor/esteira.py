"""Fonte esteira: eventos que os próprios jobs da esteira publicam como artefato.

Só entram artefatos `eventos-<job>-<tentativa>` de execuções dos workflows `analista-card`,
`porteiro-aceite`, `aceite-do-pr`, `conflito-do-pr`, `triagem-da-falha`, `revisao-do-pr`, `verificador` e `qa-agente` deste
repositório, na `main`, disparadas por agenda, manualmente, pela conclusão do `esteira` ou, no check de
conflito, por um comentário de confirmação no PR. Cada artefato é
validado sozinho (contrato v1, origem, execução e tentativa); um artefato inválido é
descartado com aviso e não atrapalha os demais. O que já foi baixado fica no cache local,
então os eventos continuam visíveis depois que a execução sai da listagem recente.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Tuple

from observatorio.coletor.evento import EventoInvalido, fases_do_processo, validar_evento
from observatorio.coletor.github import REPO, _gh_json

WORKFLOWS = ("analista-card.yml", "porteiro-aceite.yml", "aceite-do-pr.yml", "conflito-do-pr.yml", "triagem-da-falha.yml",
             "revisao-do-pr.yml", "verificador.yml", "qa-agente.yml")
DISPAROS = ("schedule", "workflow_dispatch", "workflow_run", "issue_comment")
NOME = re.compile(r"eventos-(analise|publicacao|porteiro|aceite|conflito|explicacao|triagem|revisao|roteiro|verificador|qa)-([0-9]+)")
PAGINAS = 3


def _execucoes(repo: str, avisos: List[str]) -> List[Dict[str, Any]]:
    todas: List[Dict[str, Any]] = []
    for workflow in WORKFLOWS:
        for pagina in range(1, PAGINAS + 1):
            try:
                lote = _gh_json(["api", f"repos/{repo}/actions/workflows/{workflow}/runs?branch=main&per_page=100&page={pagina}"])
            except subprocess.CalledProcessError as erro:
                if "404" not in (erro.stderr or ""):
                    raise
                avisos.append(f"O workflow {workflow} ainda não está na main.")  # durante a implantação de uma fase
                break
            todas.extend(lote["workflow_runs"])
            if len(lote["workflow_runs"]) < 100:
                break
    return [
        e for e in todas
        if e.get("event") in DISPAROS and e.get("head_branch") == "main" and e.get("status") == "completed"
        and (e.get("head_repository") or {}).get("full_name") == repo
    ]


def _baixar(repo: str, execucao: Dict[str, Any], pasta: Path, anteriores: List[str]) -> List[str]:
    """Baixa os artefatos de eventos que ainda faltam e registra baixados e pendentes. Devolve os pendentes."""
    artefatos = _gh_json(["api", f"repos/{repo}/actions/runs/{execucao['id']}/artifacts?per_page=100"])["artifacts"]
    baixados = [n for n in anteriores if (pasta / n).is_dir()]  # o que já está no disco nunca sai do índice
    pendentes: List[str] = []
    for nome in sorted({a["name"] for a in artefatos if NOME.fullmatch(a["name"]) and not a.get("expired")}):
        if nome in baixados:
            continue
        try:
            feito = subprocess.run(["gh", "run", "download", str(execucao["id"]), "-R", repo, "-n", nome, "-D", str(pasta / nome)],
                                   capture_output=True, text=True, timeout=120)
            baixou = feito.returncode == 0
        except (subprocess.TimeoutExpired, OSError):
            baixou = False
        (baixados if baixou else pendentes).append(nome)
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "coletado.json").write_text(json.dumps(
        {"tentativas": execucao.get("run_attempt") or 1, "nomes": baixados, "pendentes": pendentes}))
    return pendentes


def _eventos_do_artefato(arquivo: Path, execucao: str, tentativa: str, fases: List[str]) -> List[Dict[str, Any]]:
    lista = json.loads(arquivo.read_text(encoding="utf-8"))
    if not isinstance(lista, list):
        raise EventoInvalido("o artefato não é uma lista de eventos")
    for evento in lista:
        validar_evento(evento, fases)
        ref = evento.get("ref") or {}
        # O que aconteceu no Linear (card criado, card movido para Todo ou visto lá) não pertence a uma execução.
        criacao = evento["id"].startswith(("card-", "aceite-pedido-", "aceite-observado-")) and "execucao" not in ref
        if evento["origem"] != "esteira" or not (criacao or (ref.get("execucao") == execucao and ref.get("tentativa") == tentativa)):
            raise EventoInvalido(f"evento {evento['id']}: não é desta execução e tentativa")
    return lista


def coletar_esteira(cache: Path, repo: str = REPO) -> Tuple[List[Dict[str, Any]], List[str]]:
    avisos: List[str] = []
    fases = fases_do_processo()
    for execucao in _execucoes(repo, avisos):
        pasta = cache / str(execucao["id"])
        marcador = pasta / "coletado.json"
        estado = json.loads(marcador.read_text()) if marcador.exists() else {}
        if estado.get("tentativas") != (execucao.get("run_attempt") or 1) or estado.get("pendentes"):
            pendentes = _baixar(repo, execucao, pasta, estado.get("nomes", []))
            if pendentes:
                avisos.append(f"Execução {execucao['id']}: {len(pendentes)} artefato(s) não baixado(s); tento de novo na próxima coleta.")

    eventos: Dict[str, Dict[str, Any]] = {}
    for marcador in sorted(cache.glob("*/coletado.json"), key=lambda m: int(m.parent.name)):
        for nome in json.loads(marcador.read_text()).get("nomes", []):
            tentativa = NOME.fullmatch(nome).group(2)
            try:
                for arquivo in sorted((marcador.parent / nome).rglob("eventos.json")):
                    for evento in _eventos_do_artefato(arquivo, marcador.parent.name, tentativa, fases):
                        eventos.setdefault(evento["id"], evento)  # "card criado" vem em toda execução do card
            except Exception as erro:  # um artefato ruim, de qualquer jeito, não derruba a fonte
                avisos.append(f"Execução {marcador.parent.name}, artefato {nome} descartado: {str(erro)[:160]}")
    return list(eventos.values()), avisos
