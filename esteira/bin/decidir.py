"""Aplica a política de avanço aos resultados dos jobs obrigatórios (decisão 0004).

Ordem: valida a identidade das evidências (job, SHA, execução e tentativa); falha
obrigatória comprovada → reprovado; evidência ausente, inválida, de outra versão ou de
outra tentativa → inconclusivo; tudo passou → aprovado. Para checks que exigem, confere
critérios obrigatórios e o manifesto pelo hash. Política inválida → inconclusivo.
Saída: decisao.json, decisao.md e código (0 aprovado, 1 reprovado, 2 inconclusivo).
"""

import argparse
import hashlib
import json
import os
import re
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

CODIGO_SAIDA = {"aprovado": 0, "reprovado": 1, "inconclusivo": 2}
ESTADOS_VALIDOS = ("aprovado", "reprovado", "inconclusivo")
SHA_VALIDO = re.compile(r"^[0-9a-f]{40}$")


@dataclass
class Execucao:
    sha: str
    run_id: str
    run_attempt: str
    pr: str | None = None


@dataclass
class Decisao:
    resultado: str
    motivo: str
    sha: str
    run_id: str
    run_attempt: str
    pr: str | None
    politica_versao: str | None
    simulacao: str | None = None
    checks: list[dict[str, str]] = field(default_factory=list)


def carregar_politica(caminho: Path) -> dict:
    dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    versao = dados.get("versao")
    checks = dados.get("checks")
    if not isinstance(versao, str) or not versao:
        raise ValueError("campo 'versao' ausente ou vazio")
    if not isinstance(checks, list) or not checks:
        raise ValueError("lista 'checks' ausente ou vazia")
    nomes: set[str] = set()
    for check in checks:
        if not isinstance(check, dict):
            raise ValueError("cada item de 'checks' precisa ser uma tabela")
        nome = check.get("nome")
        if not isinstance(nome, str) or not nome:
            raise ValueError("check sem 'nome'")
        if nome in nomes:
            raise ValueError(f"check '{nome}' repetido")
        nomes.add(nome)
        if not isinstance(check.get("obrigatorio"), bool):
            raise ValueError(f"check '{nome}' sem 'obrigatorio' booleano")
        criterios = check.get("criterios_obrigatorios", [])
        if not isinstance(criterios, list) or not all(isinstance(c, str) for c in criterios):
            raise ValueError(f"check '{nome}': 'criterios_obrigatorios' precisa ser lista de texto")
        if not isinstance(check.get("exige_manifesto", False), bool):
            raise ValueError(f"check '{nome}': 'exige_manifesto' precisa ser booleano")
    if not any(c["obrigatorio"] for c in checks):
        raise ValueError("nenhum check obrigatório: a política aprovaria sem evidência")
    return dados


def _ler_json(caminho: Path) -> tuple[dict | None, str | None]:
    if not caminho.is_file():
        return None, "evidência ausente"
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "evidência ilegível"
    if not isinstance(dados, dict):
        return None, "evidência em formato inválido"
    return dados, None


def _validar_resultado(dados: dict, nome: str, execucao: Execucao) -> str | None:
    if dados.get("job") != nome:
        return f"evidência de outro job ({dados.get('job')!r})"
    estado = dados.get("estado")
    if not isinstance(estado, str) or estado not in ESTADOS_VALIDOS:
        return f"estado inválido: {estado!r}"
    if not isinstance(dados.get("motivo"), str):
        return "evidência sem motivo"
    if dados.get("sha") != execucao.sha:
        return f"evidência de outra versão ({str(dados.get('sha'))[:12]})"
    if str(dados.get("run_id")) != execucao.run_id:
        return f"evidência de outra execução ({dados.get('run_id')})"
    if str(dados.get("run_attempt")) != execucao.run_attempt:
        return f"evidência de outra tentativa ({dados.get('run_attempt')})"
    return None


def _conferir_criterios(dados: dict, obrigatorios: list[str]) -> str | None:
    criterios = dados.get("criterios")
    if not isinstance(criterios, list):
        return "resultado sem critérios"
    por_id = {c.get("criterio"): c for c in criterios if isinstance(c, dict)}
    faltando = [c for c in obrigatorios if c not in por_id]
    if faltando:
        return "critério obrigatório sem evidência: " + ", ".join(faltando)
    if dados["estado"] == "aprovado":
        nao_passaram = [c for c in obrigatorios if por_id[c].get("estado") != "passou"]
        if nao_passaram:
            return "aprovado sem os critérios obrigatórios passarem: " + ", ".join(nao_passaram)
    return None


def _conferir_manifesto(dados: dict, caminho: Path, execucao: Execucao) -> str | None:
    if not caminho.is_file():
        return "manifesto ausente"
    conteudo = caminho.read_bytes()
    if hashlib.sha256(conteudo).hexdigest() != dados.get("manifesto_sha256"):
        return "manifesto não corresponde ao resultado (hash diferente)"
    try:
        manifesto = json.loads(conteudo)
    except ValueError:
        return "manifesto ilegível"
    if not isinstance(manifesto, dict):
        return "manifesto em formato inválido"
    if manifesto.get("sha_esperado") != execucao.sha:
        return "manifesto de outra versão"
    if str(manifesto.get("run_id")) != execucao.run_id or str(
        manifesto.get("run_attempt")
    ) != execucao.run_attempt:
        return "manifesto de outra execução ou tentativa"
    if manifesto.get("estado") != dados["estado"]:
        return "manifesto e resultado divergem no estado"
    return None


def decidir(
    politica: dict | Exception, resultados: Path, evidencias: Path, execucao: Execucao
) -> Decisao:
    def decisao(resultado: str, motivo: str, versao: str | None, checks=None) -> Decisao:
        return Decisao(resultado, motivo, execucao.sha, execucao.run_id, execucao.run_attempt,
                       execucao.pr, versao, checks=checks or [])

    if isinstance(politica, Exception):
        return decisao("inconclusivo", f"política inválida: {politica}", None)
    versao = politica["versao"]
    if not SHA_VALIDO.match(execucao.sha):
        return decisao("inconclusivo", f"candidata não identificada: {execucao.sha!r}", versao)
    if not execucao.run_id or not execucao.run_attempt:
        return decisao("inconclusivo", "execução ou tentativa não identificada", versao)

    reprovados: list[str] = []
    inconclusivos: list[str] = []
    linhas: list[dict[str, str]] = []
    for check in politica["checks"]:
        if not check["obrigatorio"]:
            continue
        nome = check["nome"]
        dados, erro = _ler_json(resultados / f"resultado-{nome}.json")
        if dados is not None:
            erro = _validar_resultado(dados, nome, execucao)
        if dados is not None and erro is None and check.get("criterios_obrigatorios"):
            erro = _conferir_criterios(dados, check["criterios_obrigatorios"])
        if dados is not None and erro is None and check.get("exige_manifesto"):
            caminho = evidencias / f"evidencia-{nome}-{execucao.run_attempt}" / "manifesto.json"
            erro = _conferir_manifesto(dados, caminho, execucao)
        if erro:
            inconclusivos.append(f"{nome}: {erro}")
            linhas.append({"check": nome, "estado": "inconclusivo", "motivo": erro})
            continue
        assert dados is not None
        linhas.append({"check": nome, "estado": dados["estado"], "motivo": dados["motivo"]})
        if dados["estado"] == "reprovado":
            reprovados.append(f"{nome}: {dados['motivo']}")
        elif dados["estado"] == "inconclusivo":
            inconclusivos.append(f"{nome}: {dados['motivo']}")

    if reprovados:
        motivo = "falha obrigatória comprovada — " + "; ".join(reprovados)
        if inconclusivos:
            motivo += " | também sem evidência válida — " + "; ".join(inconclusivos)
        return decisao("reprovado", motivo, versao, linhas)
    if inconclusivos:
        return decisao("inconclusivo", "; ".join(inconclusivos), versao, linhas)
    return decisao("aprovado", "todos os checks obrigatórios passaram", versao, linhas)


def em_markdown(decisao: Decisao, origem_politica: str) -> str:
    icone = {"aprovado": "✅", "reprovado": "❌", "inconclusivo": "⚠️"}[decisao.resultado]
    linhas = [f"## Decisão da esteira: {icone} {decisao.resultado}", ""]
    if decisao.simulacao:
        linhas += [f"> Execução de **simulação** (`{decisao.simulacao}`): não autoriza merge.", ""]
    linhas += [
        f"- **Candidata:** `{decisao.sha}`",
        f"- **Execução:** `{decisao.run_id}`, tentativa `{decisao.run_attempt}`"
        + (f", PR #{decisao.pr}" if decisao.pr else ""),
        f"- **Política:** `{decisao.politica_versao}` ({origem_politica})",
        f"- **Motivo:** {decisao.motivo}",
        "",
    ]
    if decisao.checks:
        linhas += ["| Check | Estado | Motivo |", "|---|---|---|"]
        linhas += [f"| {c['check']} | {c['estado']} | {c['motivo']} |" for c in decisao.checks]
    return "\n".join(linhas) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--politica", required=True, type=Path)
    parser.add_argument("--resultados", required=True, type=Path)
    parser.add_argument("--evidencias", required=True, type=Path)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-attempt", required=True)
    parser.add_argument("--pr", default="")
    parser.add_argument("--saida", required=True, type=Path)
    parser.add_argument("--simulacao", default="")
    parser.add_argument("--origem-politica", default="base")
    args = parser.parse_args(argv)

    try:
        politica: dict | Exception = carregar_politica(args.politica)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as erro:
        politica = erro
    execucao = Execucao(args.sha, args.run_id, args.run_attempt, args.pr or None)
    decisao = decidir(politica, args.resultados, args.evidencias, execucao)
    decisao.simulacao = args.simulacao if args.simulacao not in ("", "nenhuma") else None

    args.saida.mkdir(parents=True, exist_ok=True)
    (args.saida / "decisao.json").write_text(
        json.dumps(asdict(decisao), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    texto = em_markdown(decisao, args.origem_politica)
    (args.saida / "decisao.md").write_text(texto, encoding="utf-8")
    print(texto)
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as arquivo:
            arquivo.write(texto)
    return CODIGO_SAIDA[decisao.resultado]


if __name__ == "__main__":
    raise SystemExit(main())
