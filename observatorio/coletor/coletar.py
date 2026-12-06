"""Coleta os eventos reais e grava observatorio/dados/eventos.json.

Uso, na raiz do repositório:
    python3 -m observatorio.coletor.coletar

Fontes: `github` (PRs, execuções e decisões da esteira) e `esteira` (eventos que os jobs
publicam como artefato). Valida o lote inteiro contra o contrato v1 antes de gravar:
qualquer evento inválido interrompe a coleta e o arquivo anterior fica como estava. Se
uma fonte falhar, a última coleta dela é mantida e marcada como desatualizada.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from observatorio.coletor import esteira, github
from observatorio.coletor.evento import EventoInvalido, carregar_processo, fases_do_processo, validar_lote

RAIZ = Path(__file__).resolve().parents[1]
DADOS = RAIZ / "dados"
CACHE = RAIZ / "cache-github"  # fora de dados/, que o servidor web publica

Coletor = Callable[[Path], Tuple[List[Dict[str, Any]], List[str]]]
FONTES: Dict[str, Coletor] = {
    "github": lambda cache: github.coletar_github(cache),
    "esteira": lambda cache: esteira.coletar_esteira(cache / "esteira"),
}


def _anterior(destino: Path, origem: str) -> Tuple[List[Dict[str, Any]], str | None]:
    try:
        anterior = json.loads(destino.read_text(encoding="utf-8"))
        eventos = [e for e in anterior.get("eventos", []) if e.get("origem") == origem]
        return eventos, (anterior.get("fontes", {}).get(origem) or {}).get("agora")
    except (OSError, ValueError, AttributeError):
        return [], None


def executar(destino: Path, fontes: Dict[str, Coletor] | None = None, agora: datetime | None = None) -> int:
    processo = carregar_processo()
    todos: List[Dict[str, Any]] = []
    resumo: Dict[str, Any] = {}
    for origem, coletor in (fontes or FONTES).items():
        desatualizada = False
        try:
            eventos, avisos = coletor(CACHE)
            momento = (agora or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()  # fim da leitura
        except Exception as erro:  # rede, gh sem login, resposta inesperada
            avisos = [f"fonte indisponível: {type(erro).__name__}: {erro}".strip()[:300]]
            eventos, anterior = _anterior(destino, origem)
            momento = (agora or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
            if eventos:
                desatualizada = True
                momento = anterior or momento
                avisos.append(f"Mostrando a coleta anterior, de {momento}.")
        todos.extend(eventos)
        resumo[origem] = {"agora": momento, "eventos": len(eventos), "avisos": avisos, "desatualizada": desatualizada}
    try:
        validar_lote(todos, fases_do_processo(processo))
    except EventoInvalido as erro:
        print(f"Coleta recusada, nada foi gravado: {erro}", file=sys.stderr)
        return 2

    documento = {
        "versao_contrato": 1,
        "gerado_em": (agora or datetime.now(timezone.utc)).replace(microsecond=0).isoformat(),
        "versao_processo": processo["versao"],
        "fontes": resumo,
        "eventos": todos,
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(".tmp")
    temporario.write_text(json.dumps(documento, ensure_ascii=False, indent=1), encoding="utf-8")
    temporario.replace(destino)
    for origem, fonte in resumo.items():
        print(f"{origem}: {fonte['eventos']} eventos")
        for aviso in fonte["avisos"]:
            print(f"  aviso: {aviso}")
    print(f"Gravado em {destino}")
    return 0


def main() -> int:
    return executar(DADOS / "eventos.json")


if __name__ == "__main__":
    sys.exit(main())
