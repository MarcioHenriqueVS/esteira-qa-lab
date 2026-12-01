"""Coleta os eventos reais e grava observatorio/dados/eventos.json.

Uso, na raiz do repositório:
    python3 -m observatorio.coletor.coletar

Valida o lote inteiro contra o contrato v1 antes de gravar: qualquer evento inválido
interrompe a coleta e o arquivo anterior fica como estava. Se o GitHub falhar, a
última coleta dele é mantida e marcada como desatualizada.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from observatorio.coletor import github
from observatorio.coletor.evento import EventoInvalido, carregar_processo, fases_do_processo, validar_lote

RAIZ = Path(__file__).resolve().parents[1]
DADOS = RAIZ / "dados"
CACHE_GITHUB = RAIZ / "cache-github"  # fora de dados/, que o servidor web publica

ColetorGithub = Callable[[Path], Tuple[List[Dict[str, Any]], List[str]]]


def _github_anterior(destino: Path) -> Tuple[List[Dict[str, Any]], str | None]:
    try:
        anterior = json.loads(destino.read_text(encoding="utf-8"))
        eventos = [e for e in anterior.get("eventos", []) if e.get("origem") == "github"]
        return eventos, (anterior.get("fontes", {}).get("github") or {}).get("agora")
    except (OSError, ValueError, AttributeError):
        return [], None


def executar(destino: Path, coletar_github: ColetorGithub = github.coletar_github, agora: datetime | None = None) -> int:
    processo = carregar_processo()
    momento = (agora or datetime.now(timezone.utc)).replace(microsecond=0)
    desatualizada = False
    try:
        eventos, avisos = coletar_github(CACHE_GITHUB)
        momento = (agora or datetime.now(timezone.utc)).replace(microsecond=0)  # fim da leitura
        agora_github = momento.isoformat()
    except Exception as erro:  # rede, gh sem login, resposta inesperada
        avisos = [f"GitHub indisponível: {type(erro).__name__}: {erro}".strip()[:300]]
        eventos, agora_anterior = _github_anterior(destino)
        if eventos:
            desatualizada = True
            agora_github = agora_anterior or momento.isoformat()
            avisos.append(f"Mostrando a coleta anterior do GitHub, de {agora_github}.")
        else:
            agora_github = momento.isoformat()
    try:
        validar_lote(eventos, fases_do_processo(processo))
    except EventoInvalido as erro:
        print(f"Coleta recusada, nada foi gravado: {erro}", file=sys.stderr)
        return 2

    documento = {
        "versao_contrato": 1,
        "gerado_em": momento.isoformat(),
        "versao_processo": processo["versao"],
        "fontes": {"github": {"agora": agora_github, "repo": github.REPO, "eventos": len(eventos),
                              "avisos": avisos, "desatualizada": desatualizada}},
        "eventos": eventos,
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(".tmp")
    temporario.write_text(json.dumps(documento, ensure_ascii=False, indent=1), encoding="utf-8")
    temporario.replace(destino)
    print(f"github: {len(eventos)} eventos")
    for aviso in avisos:
        print(f"  aviso: {aviso}")
    print(f"Gravado em {destino}")
    return 0


def main() -> int:
    return executar(DADOS / "eventos.json")


if __name__ == "__main__":
    sys.exit(main())
