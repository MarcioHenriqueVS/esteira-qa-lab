"""Grava o resultado de um job obrigatório da esteira em resultado-<job>.json.

Fases são preparação (checkout, dependências, ambiente, prontidão, identidade):
qualquer uma que não termine em sucesso torna o resultado inconclusivo.
Execuções são as verificações em si: falha em uma delas reprova.
"""

import argparse
import json
from pathlib import Path

ESTADOS = ("aprovado", "reprovado", "inconclusivo")


def _par(texto: str) -> tuple[str, str]:
    nome, _, desfecho = texto.partition("=")
    if not nome:
        raise argparse.ArgumentTypeError(f"esperado nome=desfecho, recebido {texto!r}")
    return nome, desfecho


def estado_de(fases: list[tuple[str, str]], execucoes: list[tuple[str, str]]) -> tuple[str, str]:
    for nome, desfecho in fases:
        if desfecho != "success":
            return "inconclusivo", f"fase '{nome}' terminou como '{desfecho or 'não executada'}'"
    if not execucoes:
        return "inconclusivo", "nenhuma execução registrada"
    falhas = [nome for nome, desfecho in execucoes if desfecho == "failure"]
    if falhas:
        return "reprovado", "falha confirmada em: " + ", ".join(falhas)
    pendentes = [f"{nome}={desfecho or 'não executada'}" for nome, desfecho in execucoes
                 if desfecho != "success"]
    if pendentes:
        return "inconclusivo", "execução sem desfecho válido: " + ", ".join(pendentes)
    return "aprovado", "todas as execuções passaram"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--fase", type=_par, action="append", default=[])
    parser.add_argument("--execucao", type=_par, action="append", default=[])
    parser.add_argument("--saida", default="resultados")
    args = parser.parse_args(argv)

    estado, motivo = estado_de(args.fase, args.execucao)
    destino = Path(args.saida)
    destino.mkdir(parents=True, exist_ok=True)
    resultado = {
        "job": args.job,
        "sha": args.sha,
        "estado": estado,
        "motivo": motivo,
        "fases": dict(args.fase),
        "execucoes": dict(args.execucao),
    }
    (destino / f"resultado-{args.job}.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"{args.job}: {estado} — {motivo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
