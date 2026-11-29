"""Monta o manifesto de evidência da verificação (C10).

Contém SHA esperado, SHAs observados, versão da política, semente dos dados,
resultado por critério (só título e estado, sem passos que poderiam carregar
valores digitados) e o motivo do resultado do job.
"""

import argparse
import json
import tomllib
from pathlib import Path


def _ler_json(caminho: Path) -> dict | None:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def criterios_do_playwright(relatorio: dict | None) -> list[dict[str, str]]:
    if not relatorio:
        return []
    criterios: list[dict[str, str]] = []

    def visitar(suite: dict) -> None:
        for spec in suite.get("specs", []):
            estados = [r.get("status", "?") for t in spec.get("tests", [])
                       for r in t.get("results", [])]
            estado = "passou" if estados and all(e == "passed" for e in estados) else "falhou"
            criterios.append({"criterio": spec.get("title", "?"), "estado": estado})
        for filha in suite.get("suites", []):
            visitar(filha)

    for suite in relatorio.get("suites", []):
        visitar(suite)
    return criterios


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--politica", required=True, type=Path)
    parser.add_argument("--identidade", required=True, type=Path)
    parser.add_argument("--playwright", required=True, type=Path)
    parser.add_argument("--resultado", required=True, type=Path)
    parser.add_argument("--simulacao", default="nenhuma")
    parser.add_argument("--saida", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        versao_politica = tomllib.loads(args.politica.read_text(encoding="utf-8")).get("versao")
    except (OSError, ValueError):
        versao_politica = None
    identidade = _ler_json(args.identidade) or {}
    resultado = _ler_json(args.resultado) or {}

    manifesto = {
        "sha_esperado": args.sha,
        "sha_observado_api": identidade.get("api"),
        "sha_observado_web": identidade.get("web"),
        "semente_dados": identidade.get("dados"),
        "politica_versao": versao_politica,
        "simulacao": args.simulacao,
        "estado": resultado.get("estado", "inconclusivo"),
        "motivo": resultado.get("motivo", "resultado do job ausente"),
        "criterios": criterios_do_playwright(_ler_json(args.playwright)),
    }
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    args.saida.write_text(json.dumps(manifesto, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifesto, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
