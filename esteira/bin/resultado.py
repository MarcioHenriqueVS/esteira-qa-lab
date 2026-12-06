"""Grava o resultado de um job obrigatório e, na verificação, o manifesto (decisão 0004).

Classificação, sempre a partir de evidência estruturada:
- fase (preparação) que não termina em sucesso → inconclusivo;
- checagem determinística (lint, typecheck, build) que falha → reprovado;
- pytest/vitest: falha de asserção na execução do teste → reprovado; erro de outra
  natureza, teste pulado, zero testes, erro global ou relatório ausente → inconclusivo;
- Playwright: critério obrigatório passa só com registro único e todas as afirmações
  obrigatórias presentes e aprovadas; é reprovado só com afirmação avaliada e não
  aprovada (matcher registrado); qualquer outra situação → inconclusivo;
- runner cujo comando ou status final não terminou em sucesso, sem asserção
  comprovadamente reprovada → inconclusivo.
Falha comprovada prevalece sobre falta de evidência; sem nenhuma evidência de execução,
o resultado é inconclusivo.
"""

import argparse
import hashlib
import json
import re
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

APROVADO, REPROVADO, INCONCLUSIVO = "aprovado", "reprovado", "inconclusivo"

# Formato da evidência do job: 2 quando todos os relatórios trazem as citações de critério
# (decisão 0009); 1 quando algum relatório é de coletor antigo, está ausente ou ilegível.
FORMATO_COM_CITACOES = 2
_CARD = re.compile(r"^[A-Z]{2,10}-[0-9]{1,6}$")
_CRITERIO = re.compile(r"^C[0-9]{1,3}$")
MAX_CITACOES = 2000
MAX_FALHAS = 50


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


def aplicar_desfecho(nome: str, achado: Achado, desfecho: str | None) -> Achado:
    """Comando que não terminou em sucesso não pode resultar em aprovação."""
    if desfecho is None or desfecho == "success" or achado.estado == REPROVADO:
        return achado
    return Achado(
        INCONCLUSIVO,
        f"{nome}: comando terminou como '{desfecho or 'não executado'}' sem asserção reprovada",
    )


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
        identificador = teste.get("id") if isinstance(teste, dict) else "?"
        if not isinstance(fases, dict) or not fases:
            achados.append(Achado(INCONCLUSIVO, f"{nome}: teste sem fases registradas"))
            continue
        nao_aprovadas = [
            f for f in fases.values() if not isinstance(f, dict) or f.get("desfecho") != "passed"
        ]
        if "call" not in fases and not nao_aprovadas:
            achados.append(Achado(INCONCLUSIVO, f"{nome}: {identificador} sem execução registrada"))
            continue
        for fase, info in fases.items():
            desfecho = info.get("desfecho") if isinstance(info, dict) else None
            tipo = info.get("tipo") if isinstance(info, dict) else None
            if desfecho == "passed":
                continue
            if desfecho == "failed" and fase == "call" and tipo == "AssertionError":
                achados.append(Achado(REPROVADO, f"{nome}: asserção falhou em {identificador}"))
            elif desfecho == "skipped":
                achados.append(Achado(INCONCLUSIVO, f"{nome}: teste pulado ({identificador})"))
            else:
                achados.append(
                    Achado(INCONCLUSIVO, f"{nome}: erro em {fase} ({tipo}) em {identificador}")
                )
    codigo = dados.get("codigo_saida")
    if codigo != 0 and not any(a.estado == REPROVADO for a in achados):
        achados.append(Achado(INCONCLUSIVO, f"{nome}: execução terminou com código {codigo}"))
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
        identificador = teste.get("id") if isinstance(teste, dict) else "?"
        if estado == "pass":
            continue
        if estado == "fail" and teste.get("erro") == "AssertionError":
            achados.append(Achado(REPROVADO, f"{nome}: asserção falhou em {identificador}"))
        else:
            achados.append(Achado(INCONCLUSIVO, f"{nome}: {identificador} terminou como {estado}"))
    erros_globais = dados.get("erros_globais")
    if erros_globais != 0 and not any(a.estado == REPROVADO for a in achados):
        achados.append(Achado(INCONCLUSIVO, f"{nome}: erros globais na execução ({erros_globais})"))
    if not achados:
        return Achado(APROVADO, f"{nome}: {len(testes)} testes passaram")
    return _combinar(achados, "")


def _afirmacao_valida(item: object) -> bool:
    return (
        isinstance(item, dict)
        and isinstance(item.get("id"), str)
        and bool(item["id"])
        and isinstance(item.get("ok"), bool)
        and (item.get("matcher") is None or isinstance(item.get("matcher"), str))
    )


def _classificar_criterio(registro: dict, exigidas: list[str]) -> tuple[str, str]:
    status = registro.get("status")
    afirmacoes = registro.get("afirmacoes")
    # Tipos e unicidade são validados antes de olhar o status: anexo inválido nunca
    # reprova nem aprova.
    if not isinstance(afirmacoes, list) or not all(_afirmacao_valida(a) for a in afirmacoes):
        return INCONCLUSIVO, "afirmações ausentes, ilegíveis ou com tipo inválido"
    contagem = Counter(a["id"] for a in afirmacoes)
    repetidas = sorted(i for i, n in contagem.items() if n > 1)
    if repetidas:
        return INCONCLUSIVO, "afirmações repetidas: " + ", ".join(repetidas)
    if status == "failed":
        reprovadas = [a for a in afirmacoes if a["ok"] is False and a.get("matcher")]
        if reprovadas:
            ids = ", ".join(a["id"] for a in reprovadas)
            return REPROVADO, f"afirmação reprovada: {ids}"
        return INCONCLUSIVO, "falha sem afirmação avaliada (erro de execução)"
    if status != "passed":
        return INCONCLUSIVO, f"status '{status}'"
    if any(a["ok"] is not True for a in afirmacoes):
        return INCONCLUSIVO, "status 'passed' com afirmação não aprovada"
    faltando = [i for i in exigidas if i not in contagem]
    if faltando:
        return INCONCLUSIVO, "afirmação obrigatória sem evidência: " + ", ".join(faltando)
    return APROVADO, "passou"


def classificar_playwright(
    dados: dict | None,
    obrigatorios: list[str],
    afirmacoes_exigidas: dict[str, list[str]] | None = None,
) -> tuple[Achado, list[dict[str, str]]]:
    afirmacoes_exigidas = afirmacoes_exigidas or {}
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
    for criterio in obrigatorios:
        encontrados = [r for r in registros if isinstance(r, dict) and r.get("criterio") == criterio]
        if not encontrados:
            estado, motivo = INCONCLUSIVO, "critério não executado"
        elif len(encontrados) > 1:
            estado, motivo = INCONCLUSIVO, "critério registrado mais de uma vez"
        else:
            estado, motivo = _classificar_criterio(
                encontrados[0], afirmacoes_exigidas.get(criterio, [])
            )
        criterios.append({"criterio": criterio,
                          "estado": "passou" if estado == APROVADO else estado,
                          "motivo": motivo})
        achados.append(Achado(estado, f"{criterio}: {motivo}"))

    final = _combinar(achados, "nenhum critério obrigatório declarado")
    status_execucao = dados.get("status_execucao") if dados else None
    if status_execucao != "passed" and final.estado == APROVADO:
        final = Achado(INCONCLUSIVO, f"execução do navegador terminou como '{status_execucao}'")
        criterios = [{**c, "estado": INCONCLUSIVO, "motivo": final.motivo} for c in criterios]
    return final, criterios


def _estado_pytest(teste: dict) -> str:
    fases = teste.get("fases")
    if teste.get("falha_esperada") or not isinstance(fases, dict) or "call" not in fases:
        return "outro"
    desfechos = [f.get("desfecho") if isinstance(f, dict) else None for f in fases.values()]
    if all(d == "passed" for d in desfechos):
        return "passou"
    return "falhou" if "failed" in desfechos else "outro"


def reunir_citacoes(pytests: list[tuple[str, dict | None]], vitests: list[tuple[str, dict | None]],
                    playwright: dict | None, tem_playwright: bool) -> list[dict[str, str]] | None:
    """Citações (card, critério, runner, teste, estado) de todos os relatórios do job, num formato comum.

    None quando não dá para afirmar nada: algum relatório não é do formato com citações (antigo,
    ausente, ilegível), alguma citação está fora do formato, ou há citações demais. Lista vazia é
    resposta completa: nenhum teste cita critério. Teste que espera falhar nunca conta como "passou".
    """
    relatorios = [d for _, d in pytests] + [d for _, d in vitests] + ([playwright] if tem_playwright else [])
    if any(not d or d.get("formato") != FORMATO_COM_CITACOES for d in relatorios):
        return None
    brutas: list[tuple[str, object, object, str]] = []
    for nome, dados in pytests:
        for teste in dados.get("testes") or []:
            if not isinstance(teste, dict) or not isinstance(teste.get("citacoes"), list) or not isinstance(teste.get("falha_esperada"), bool):
                return None
            brutas += [(nome, c, teste.get("id"), _estado_pytest(teste)) for c in teste["citacoes"]]
    for nome, dados in vitests:
        for teste in dados.get("testes") or []:
            if not isinstance(teste, dict) or not isinstance(teste.get("citacoes"), list) or not isinstance(teste.get("falha_esperada"), bool):
                return None
            estado = {"pass": "passou", "fail": "falhou"}.get(teste.get("estado"), "outro")
            brutas += [(nome, c, teste.get("id"), "outro" if teste.get("falha_esperada") else estado) for c in teste["citacoes"]]
    if tem_playwright:
        if not isinstance(playwright.get("citacoes"), list):
            return None
        for c in playwright["citacoes"]:
            if not isinstance(c, dict):
                return None
            status, esperado = c.get("status"), c.get("esperado")
            if esperado != "passed":
                estado = "outro"
            else:
                estado = "passou" if status == "passed" else "falhou" if status in ("failed", "timedOut") else "outro"
            brutas.append(("navegador", c, c.get("teste"), estado))
    if len(brutas) > MAX_CITACOES:
        return None
    citacoes = []
    for runner, citacao, teste, estado in brutas:
        card = citacao.get("card") if isinstance(citacao, dict) else None
        criterio = citacao.get("criterio") if isinstance(citacao, dict) else None
        if not (isinstance(card, str) and _CARD.match(card) and isinstance(criterio, str) and _CRITERIO.match(criterio)):
            return None
        if not isinstance(teste, str) or not teste:
            return None
        citacoes.append({"card": card, "criterio": criterio, "runner": runner, "teste": teste[:200], "estado": estado})
    return citacoes


def reunir_falhas(pytests: list[tuple[str, dict | None]], vitests: list[tuple[str, dict | None]],
                  criterios: list[dict[str, str]]) -> list[dict[str, str]]:
    """Testes que falharam: runner, identificador, fase e tipo do erro. Sem mensagem nem saída do teste."""
    falhas: list[dict[str, str]] = []

    def registrar(runner: str, teste: object, fase: object, tipo: object) -> None:
        falhas.append({"runner": runner, "teste": str(teste)[:200] or "?", "fase": str(fase)[:20] or "?", "tipo": str(tipo)[:80] or "?"})

    for nome, dados in pytests:
        for teste in (dados or {}).get("testes") or []:
            fases = teste.get("fases") if isinstance(teste, dict) else None
            for fase, info in (fases.items() if isinstance(fases, dict) else []):
                if isinstance(info, dict) and info.get("desfecho") == "failed":
                    registrar(nome, teste.get("id"), fase, info.get("tipo"))
    for nome, dados in vitests:
        for teste in (dados or {}).get("testes") or []:
            if isinstance(teste, dict) and teste.get("estado") == "fail":
                registrar(nome, teste.get("id"), "call", teste.get("erro"))
    for criterio in criterios:
        if criterio.get("estado") == REPROVADO:
            registrar("navegador", criterio.get("criterio"), "call", "criterio-reprovado")
    return falhas[:MAX_FALHAS]


def decidir_job(fases: list[tuple[str, str]], execucoes: list[Achado]) -> Achado:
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
    parser.add_argument("--desfecho", type=_par, action="append", default=[])
    parser.add_argument("--playwright")
    parser.add_argument("--criterio", action="append", default=[])
    parser.add_argument("--afirmacoes", type=_par, action="append", default=[])
    parser.add_argument("--manifesto")
    parser.add_argument("--identidade")
    parser.add_argument("--politica")
    parser.add_argument("--semente-planejada")
    parser.add_argument("--simulacao", default="nenhuma")
    parser.add_argument("--saida", default="resultados")
    args = parser.parse_args(argv)

    desfechos = dict(args.desfecho)
    pytests = [(n, _ler_json(c)) for n, c in args.pytest]
    vitests = [(n, _ler_json(c)) for n, c in args.vitest]
    playwright = _ler_json(args.playwright) if args.playwright is not None else None
    execucoes = [classificar_checagem(n, d) for n, d in args.checagem]
    execucoes += [aplicar_desfecho(n, classificar_pytest(n, d), desfechos.get(n)) for n, d in pytests]
    execucoes += [aplicar_desfecho(n, classificar_vitest(n, d), desfechos.get(n)) for n, d in vitests]
    criterios: list[dict[str, str]] = []
    if args.playwright is not None:
        exigidas = {c: [i for i in ids.split(",") if i] for c, ids in args.afirmacoes}
        achado, criterios = classificar_playwright(playwright, args.criterio, exigidas)
        achado = aplicar_desfecho("navegador", achado, desfechos.get("navegador"))
        if achado.estado == INCONCLUSIVO:
            criterios = [{**c, "estado": INCONCLUSIVO} if c["estado"] == "passou" else c
                         for c in criterios]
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
    citacoes = reunir_citacoes(pytests, vitests, playwright, args.playwright is not None)
    resultado["formato_evidencia"] = FORMATO_COM_CITACOES if citacoes is not None else 1
    resultado["citacoes"] = citacoes
    resultado["falhas"] = reunir_falhas(pytests, vitests, criterios)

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
