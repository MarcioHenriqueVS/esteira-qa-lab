"""Aplica a política de avanço aos resultados dos jobs obrigatórios (decisão 0004).

Ordem: valida a identidade das evidências; falha obrigatória comprovada → reprovado;
evidência ausente, inválida ou de outra versão → inconclusivo; tudo passou → aprovado.
Política inválida → inconclusivo. Saída: decisao.json, decisao.md e código de saída
(0 aprovado, 1 reprovado, 2 inconclusivo); só aprovado deixa o check verde.
"""

import argparse
import json
import os
import re
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

CODIGO_SAIDA = {"aprovado": 0, "reprovado": 1, "inconclusivo": 2}
ESTADOS_VALIDOS = {"aprovado", "reprovado", "inconclusivo"}
SHA_VALIDO = re.compile(r"^[0-9a-f]{40}$")


@dataclass
class Decisao:
    resultado: str
    motivo: str
    sha: str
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
    for check in checks:
        if not isinstance(check, dict):
            raise ValueError("cada item de 'checks' precisa ser uma tabela")
        if not isinstance(check.get("nome"), str) or not check["nome"]:
            raise ValueError("check sem 'nome'")
        if not isinstance(check.get("obrigatorio"), bool):
            raise ValueError(f"check '{check['nome']}' sem 'obrigatorio' booleano")
    return dados


def _ler_resultado(pasta: Path, nome: str) -> tuple[dict | None, str | None]:
    caminho = pasta / f"resultado-{nome}.json"
    if not caminho.is_file():
        return None, "evidência ausente"
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "evidência ilegível"
    if not isinstance(dados, dict):
        return None, "evidência em formato inválido"
    if dados.get("estado") not in ESTADOS_VALIDOS:
        return None, f"estado inválido: {dados.get('estado')!r}"
    if not isinstance(dados.get("sha"), str):
        return None, "evidência sem SHA"
    return dados, None


def decidir(politica: dict | Exception, pasta: Path, sha: str) -> Decisao:
    if isinstance(politica, Exception):
        return Decisao("inconclusivo", f"política inválida: {politica}", sha, None)
    versao = politica["versao"]
    if not SHA_VALIDO.match(sha):
        return Decisao("inconclusivo", f"candidata não identificada: {sha!r}", sha, versao)

    reprovados: list[str] = []
    inconclusivos: list[str] = []
    linhas: list[dict[str, str]] = []
    for check in politica["checks"]:
        if not check["obrigatorio"]:
            continue
        nome = check["nome"]
        dados, erro = _ler_resultado(pasta, nome)
        if erro:
            inconclusivos.append(f"{nome}: {erro}")
            linhas.append({"check": nome, "estado": "inconclusivo", "motivo": erro})
            continue
        assert dados is not None
        if dados["sha"] != sha:
            motivo = f"evidência de outra versão ({dados['sha'][:12]})"
            inconclusivos.append(f"{nome}: {motivo}")
            linhas.append({"check": nome, "estado": "inconclusivo", "motivo": motivo})
            continue
        motivo = str(dados.get("motivo", ""))
        linhas.append({"check": nome, "estado": dados["estado"], "motivo": motivo})
        if dados["estado"] == "reprovado":
            reprovados.append(f"{nome}: {motivo}")
        elif dados["estado"] == "inconclusivo":
            inconclusivos.append(f"{nome}: {motivo}")

    if reprovados:
        motivo = "falha obrigatória comprovada — " + "; ".join(reprovados)
        if inconclusivos:
            motivo += " | também sem evidência válida — " + "; ".join(inconclusivos)
        return Decisao("reprovado", motivo, sha, versao, checks=linhas)
    if inconclusivos:
        return Decisao("inconclusivo", "; ".join(inconclusivos), sha, versao, checks=linhas)
    return Decisao("aprovado", "todos os checks obrigatórios passaram", sha, versao, checks=linhas)


def em_markdown(decisao: Decisao, origem_politica: str) -> str:
    icone = {"aprovado": "✅", "reprovado": "❌", "inconclusivo": "⚠️"}[decisao.resultado]
    linhas = [f"## Decisão da esteira: {icone} {decisao.resultado}", ""]
    if decisao.simulacao:
        linhas += [f"> Execução de **simulação** (`{decisao.simulacao}`): não autoriza merge.", ""]
    linhas += [
        f"- **Candidata:** `{decisao.sha}`",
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
    parser.add_argument("--sha", required=True)
    parser.add_argument("--saida", required=True, type=Path)
    parser.add_argument("--simulacao", default="")
    parser.add_argument("--origem-politica", default="base")
    args = parser.parse_args(argv)

    try:
        politica: dict | Exception = carregar_politica(args.politica)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as erro:
        politica = erro
    decisao = decidir(politica, args.resultados, args.sha)
    simulacao = args.simulacao if args.simulacao not in ("", "nenhuma") else None
    decisao.simulacao = simulacao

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
