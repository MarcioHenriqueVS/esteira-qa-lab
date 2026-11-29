"""Grava o resultado de um job obrigatório e, na verificação, o manifesto (decisão 0004).

Classificação, sempre a partir de evidência estruturada:
- fase (preparação) que não termina em sucesso → inconclusivo;
- checagem determinística (lint, typecheck, build) que falha → reprovado;
- pytest/vitest: falha de asserção na execução do teste → reprovado; erro de outra
  natureza, teste pulado, zero testes ou relatório ausente → inconclusivo;
- Playwright: critério obrigatório reprovado só com afirmação avaliada e não aprovada
  (matcher registrado); qualquer outra falha, ausência ou status → inconclusivo.
Falha comprovada prevalece sobre falta de evidência; sem nenhuma evidência de execução,
o resultado é inconclusivo.
"""

import argparse
import hashlib
import json
import tomllib
from dataclasses import dataclass
from pathlib import Path

APROVADO, REPROVADO, INCONCLUSIVO = "aprovado", "reprovado", "inconclusivo"


@dataclass(frozen=True)
class Achado:
    estado: str
    motivo: str


def _par(texto: str) -> tuple[str, str]:
    nome, _, valor = texto.partition("=")
    if not nome:
        raise argparse.ArgumentTypeError(f"esperado nome=valor, recebido {texto!r}")
    return nome, valor


def _ler_json(caminho: str | Path | None) -> dict | None:
    if not caminho:
        return None
    try:
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def classificar_fase(nome: str, desfecho: str) -> Achado:
    if desfecho == "success":
        return Achado(APROVADO, f"fase {nome} ok")
    return Achado(INCONCLUSIVO, f"fase '{nome}' terminou como '{desfecho or 'não executada'}'")


def classificar_checagem(nome: str, desfecho: str) -> Achado:
    if desfecho == "success":
        return Achado(APROVADO, f"{nome} ok")
    if desfecho == "failure":
        return Achado(REPROVADO, f"{nome} falhou")
    return Achado(INCONCLUSIVO, f"{nome} sem desfecho válido ('{desfecho or 'não executada'}')")


def _combinar(achados: list[Achado], vazio: str) -> Achado:
    if not achados:
        return Achado(INCONCLUSIVO, vazio)
    reprovados = [a.motivo for a in achados if a.estado == REPROVADO]
    inconclusivos = [a.motivo for a in achados if a.estado == INCONCLUSIVO]
    if reprovados:
        return Achado(REPROVADO, "; ".join(reprovados))
    if inconclusivos:
        return Achado(INCONCLUSIVO, "; ".join(inconclusivos))
    return Achado(APROVADO, "; ".join(a.motivo for a in achados))


def classificar_pytest(nome: str, dados: dict | None) -> Achado:
    if dados is None:
        return Achado(INCONCLUSIVO, f"{nome}: relatório ausente ou ilegível")
    if dados.get("erros_coleta"):
        return Achado(INCONCLUSIVO, f"{nome}: erro de coleta")
    testes = dados.get("testes")
    if not isinstance(testes, list) or not testes:
        return Achado(INCONCLUSIVO, f"{nome}: nenhum teste executado")
    achados: list[Achado] = []
    for teste in testes:
        fases = teste.get("fases") if isinstance(teste, dict) else None
        if not isinstance(fases, dict) or not fases:
            achados.append(Achado(INCONCLUSIVO, f"{nome}: teste sem fases registradas"))
            continue
        nao_aprovadas = [
            f for f in fases.values() if not isinstance(f, dict) or f.get("desfecho") != "passed"
        ]
        if "call" not in fases and not nao_aprovadas:
            achados.append(Achado(INCONCLUSIVO, f"{nome}: {teste['id']} sem execução registrada"))
            continue
        for fase, info in fases.items():
            desfecho = info.get("desfecho") if isinstance(info, dict) else None
            tipo = info.get("tipo") if isinstance(info, dict) else None
            if desfecho == "passed":
                continue
            if desfecho == "failed" and fase == "call" and tipo == "AssertionError":
                achados.append(Achado(REPROVADO, f"{nome}: asserção falhou em {teste['id']}"))
            elif desfecho == "skipped":
                achados.append(Achado(INCONCLUSIVO, f"{nome}: teste pulado ({teste['id']})"))
            else:
                achados.append(
                    Achado(INCONCLUSIVO, f"{nome}: erro em {fase} ({tipo}) em {teste['id']}")
                )
    codigo = dados.get("codigo_saida")
    if codigo not in (0, 1):
        achados.append(Achado(INCONCLUSIVO, f"{nome}: execução interrompida (código {codigo})"))
    if not achados:
        return Achado(APROVADO, f"{nome}: {len(testes)} testes passaram")
    return _combinar(achados, "")


def classificar_vitest(nome: str, dados: dict | None) -> Achado:
    if dados is None:
        return Achado(INCONCLUSIVO, f"{nome}: relatório ausente ou ilegível")
    testes = dados.get("testes")
    if not isinstance(testes, list) or not testes:
        return Achado(INCONCLUSIVO, f"{nome}: nenhum teste executado")
    achados: list[Achado] = []
    for teste in testes:
        estado = teste.get("estado") if isinstance(teste, dict) else None
        if estado == "pass":
            continue
        if estado == "fail" and teste.get("erro") == "AssertionError":
            achados.append(Achado(REPROVADO, f"{nome}: asserção falhou em {teste.get('id')}"))
        else:
            achados.append(Achado(INCONCLUSIVO, f"{nome}: {teste.get('id')} terminou como {estado}"))
    if not achados:
        return Achado(APROVADO, f"{nome}: {len(testes)} testes passaram")
    return _combinar(achados, "")


def classificar_playwright(
    dados: dict | None, obrigatorios: list[str]
) -> tuple[Achado, list[dict[str, str]]]:
    criterios: list[dict[str, str]] = []
    registros = dados.get("criterios") if dados else None
    if not isinstance(registros, list):
        for criterio in obrigatorios:
            criterios.append({"criterio": criterio, "estado": INCONCLUSIVO,
                              "motivo": "relatório do navegador ausente"})
        return Achado(INCONCLUSIVO, "relatório do navegador ausente ou ilegível"), criterios
    if not obrigatorios:
        return Achado(INCONCLUSIVO, "nenhum critério obrigatório declarado"), criterios

    achados: list[Achado] = []
    por_id = {r.get("criterio"): r for r in registros if isinstance(r, dict)}
    for criterio in obrigatorios:
        registro = por_id.get(criterio)
        if registro is None:
            estado, motivo = INCONCLUSIVO, "critério não executado"
        elif registro.get("status") == "passed":
            estado, motivo = APROVADO, "passou"
        elif registro.get("status") == "failed":
            afirmacoes = registro.get("afirmacoes") or []
            reprovadas = [a for a in afirmacoes
                          if isinstance(a, dict) and a.get("ok") is False and a.get("matcher")]
            if reprovadas:
                estado = REPROVADO
                motivo = "afirmação reprovada: " + ", ".join(str(a.get("id")) for a in reprovadas)
            else:
                estado, motivo = INCONCLUSIVO, "falha sem afirmação avaliada (erro de execução)"
        else:
            estado, motivo = INCONCLUSIVO, f"status '{registro.get('status')}'"
        rotulo = "passou" if estado == APROVADO else estado
        criterios.append({"criterio": criterio, "estado": rotulo, "motivo": motivo})
        achados.append(Achado(estado, f"{criterio}: {motivo}"))
    return _combinar(achados, "nenhum critério obrigatório declarado"), criterios


def decidir_job(
    fases: list[tuple[str, str]],
    execucoes: list[Achado],
) -> Achado:
    falhas_preparacao = [classificar_fase(n, d) for n, d in fases if d != "success"]
    if falhas_preparacao:
        return falhas_preparacao[0]
    return _combinar(execucoes, "nenhuma evidência de execução registrada")


def _versao_politica(caminho: str | None) -> str | None:
    if not caminho:
        return None
    try:
        return tomllib.loads(Path(caminho).read_text(encoding="utf-8")).get("versao")
    except (OSError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-attempt", required=True)
    parser.add_argument("--fase", type=_par, action="append", default=[])
    parser.add_argument("--checagem", type=_par, action="append", default=[])
    parser.add_argument("--pytest", type=_par, action="append", default=[])
    parser.add_argument("--vitest", type=_par, action="append", default=[])
    parser.add_argument("--playwright")
    parser.add_argument("--criterio", action="append", default=[])
    parser.add_argument("--manifesto")
    parser.add_argument("--identidade")
    parser.add_argument("--politica")
    parser.add_argument("--semente-planejada")
    parser.add_argument("--simulacao", default="nenhuma")
    parser.add_argument("--saida", default="resultados")
    args = parser.parse_args(argv)

    execucoes = [classificar_checagem(n, d) for n, d in args.checagem]
    execucoes += [classificar_pytest(n, _ler_json(c)) for n, c in args.pytest]
    execucoes += [classificar_vitest(n, _ler_json(c)) for n, c in args.vitest]
    criterios: list[dict[str, str]] = []
    if args.playwright is not None:
        achado, criterios = classificar_playwright(_ler_json(args.playwright), args.criterio)
        execucoes.append(achado)
    final = decidir_job(args.fase, execucoes)

    resultado = {
        "job": args.job,
        "sha": args.sha,
        "run_id": args.run_id,
        "run_attempt": args.run_attempt,
        "estado": final.estado,
        "motivo": final.motivo,
        "fases": dict(args.fase),
        "execucoes": [{"estado": a.estado, "motivo": a.motivo} for a in execucoes],
        "criterios": criterios,
    }

    if args.manifesto:
        identidade = _ler_json(args.identidade) or {}
        manifesto = {
            "sha_esperado": args.sha,
            "run_id": args.run_id,
            "run_attempt": args.run_attempt,
            "sha_observado_api": identidade.get("api"),
            "sha_observado_web": identidade.get("web"),
            "semente_planejada": args.semente_planejada,
            "semente_observada": identidade.get("dados"),
            "politica_versao": _versao_politica(args.politica),
            "simulacao": args.simulacao,
            "estado": final.estado,
            "motivo": final.motivo,
            "criterios": criterios,
        }
        caminho = Path(args.manifesto)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        conteudo = json.dumps(manifesto, ensure_ascii=False, indent=2).encode("utf-8")
        caminho.write_bytes(conteudo)
        resultado["manifesto_sha256"] = hashlib.sha256(conteudo).hexdigest()

    destino = Path(args.saida)
    destino.mkdir(parents=True, exist_ok=True)
    (destino / f"resultado-{args.job}.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"{args.job}: {final.estado} — {final.motivo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
