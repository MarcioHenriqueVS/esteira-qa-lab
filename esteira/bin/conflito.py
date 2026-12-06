"""Coleta para o check de resolução de conflito (decisão 0010).

Lê o histórico da candidata como dado (objetos do git; nada dela é executado) e registra os
itens que um humano precisa conferir antes do merge:

    resolucao-a-revisar    arquivo em que o merge gravado difere da reconstrução automática do git
    merge-de-outra-origem  merge de dois pais cujo segundo pai não vem da base
    merge-nao-reconhecido  merge com mais de dois pais, ou cujo primeiro pai já é da base
    teste-removido         arquivo de teste que existia na base comum e sumiu na versão final
    teste-alterado         arquivo de teste da base comum com linha removida ou trocada

O que é item a revisar não é erro: a diferença pode ser uma adaptação intencional. O
identificador de cada item sai da evidência inteira (antes de qualquer corte para exibição),
então muda se a evidência mudar e continua o mesmo enquanto ela for a mesma.

Só olha os merges da linha principal do PR (`--first-parent`). Rebase não deixa merge a isolar:
ali só os itens de teste se aplicam. Saída: resultado-conflito.json. Só biblioteca padrão.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

FORMATO = 1
MAX_MERGES = 30
MAX_ACHADOS = 60
MAX_TRECHO = 4000  # caracteres exibidos de cada item
MAX_COMMITS = 8
MAX_ASSUNTO = 120
SHA = re.compile(r"^[0-9a-f]{40}$")
_TESTE = re.compile(
    r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]+\.py$|_test\.py$|(^|/)conftest\.py$|\.(test|spec)\.[cm]?[jt]sx?$")
_AMBIENTE = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}


class ErroGit(Exception):
    """Um comando do git falhou; a mensagem é o código público do problema."""


def eh_teste(caminho: str) -> bool:
    return bool(_TESTE.search(caminho))


def identificador(tipo: str, *partes: str) -> str:
    return "K-" + hashlib.sha256("\0".join((tipo, *partes)).encode()).hexdigest()[:10]


def _git(repo: Path, *args: str, aceitos: tuple[int, ...] = (0,)) -> tuple[int, str]:
    comando = ["git", "-C", str(repo), "--literal-pathspecs", "-c", "core.quotepath=off", *args]
    try:
        feito = subprocess.run(comando, capture_output=True, timeout=120, env=_AMBIENTE, check=False)
    except (subprocess.TimeoutExpired, OSError):
        raise ErroGit("git-falhou") from None
    if feito.returncode not in aceitos:
        raise ErroGit("git-falhou")
    return feito.returncode, feito.stdout.decode("utf-8", "replace")


def _ancestral(repo: Path, antigo: str, novo: str) -> bool:
    return _git(repo, "merge-base", "--is-ancestor", antigo, novo, aceitos=(0, 1))[0] == 0


def _contar(diff: str) -> tuple[int, int]:
    """Linhas acrescentadas e removidas de um diff unificado (cabeçalhos de arquivo não contam)."""
    mais = menos = 0
    no_corpo = False
    for linha in diff.splitlines():
        if linha.startswith("@@"):
            no_corpo = True
        elif no_corpo and linha.startswith("+"):
            mais += 1
        elif no_corpo and linha.startswith("-"):
            menos += 1
    return mais, menos


def _achado(tipo: str, ident: str, *, arquivo: str | None = None, merge: str | None = None, diff: str = "",
            commits: list[dict[str, str]] | None = None) -> dict[str, Any]:
    mais, menos = _contar(diff)
    return {"id": ident, "tipo": tipo, "arquivo": arquivo, "merge": merge, "teste": bool(arquivo and eh_teste(arquivo)),
            "adicionadas": mais, "removidas": menos, "trecho": diff[:MAX_TRECHO], "truncado": len(diff) > MAX_TRECHO,
            "commits_da_main": commits or []}


def _commits_da_main(repo: Path, de: str, ate: str, arquivo: str) -> list[dict[str, str]]:
    _, saida = _git(repo, "log", f"--max-count={MAX_COMMITS}", "--format=%H%x09%s", f"{de}..{ate}", "--", arquivo)
    commits = []
    for linha in saida.splitlines():
        sha, _, assunto = linha.partition("\t")
        if SHA.match(sha):
            commits.append({"sha": sha, "assunto": " ".join(assunto.split())[:MAX_ASSUNTO]})
    return commits


def achados_dos_merges(repo: Path, base: str, head: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Merges da linha principal do PR e os itens a revisar que eles deixam."""
    _, saida = _git(repo, "rev-list", "--merges", "--first-parent", "--parents", f"{base}..{head}")
    linhas = [linha.split() for linha in saida.splitlines() if linha.strip()]
    if len(linhas) > MAX_MERGES:
        raise ErroGit("merges-demais")
    merges: list[dict[str, Any]] = []
    achados: list[dict[str, Any]] = []
    for merge, *pais in linhas:
        if len(pais) != 2 or _ancestral(repo, pais[0], base):
            merges.append({"sha": merge, "tipo": "nao-reconhecido", "lado_da_main": None})
            achados.append(_achado("merge-nao-reconhecido", identificador("merge-nao-reconhecido", merge), merge=merge))
            continue
        if not _ancestral(repo, pais[1], base):
            merges.append({"sha": merge, "tipo": "outra-origem", "lado_da_main": None})
            achados.append(_achado("merge-de-outra-origem", identificador("merge-de-outra-origem", merge, pais[1]), merge=merge))
            continue
        merges.append({"sha": merge, "tipo": "atualizacao", "lado_da_main": pais[1]})
        _, nomes = _git(repo, "show", "--remerge-diff", "--format=", "--name-only", "-z", merge)
        _, base_do_merge = _git(repo, "merge-base", pais[0], pais[1])
        for arquivo in sorted({n for n in nomes.split("\0") if n}):
            _, diff = _git(repo, "show", "--remerge-diff", "--format=", "--no-color", "--no-ext-diff", "--no-textconv",
                           merge, "--", arquivo)
            if not diff.strip():
                continue
            ident = identificador("resolucao-a-revisar", merge, arquivo, hashlib.sha256(diff.encode()).hexdigest())
            achados.append(_achado("resolucao-a-revisar", ident, arquivo=arquivo, merge=merge, diff=diff,
                                   commits=_commits_da_main(repo, base_do_merge.strip(), pais[1], arquivo)))
    return merges, achados


def achados_dos_testes(repo: Path, base_comum: str, head: str) -> list[dict[str, Any]]:
    """Arquivos de teste da base comum que a versão final removeu, ou em que tirou ou trocou linha."""
    _, bruto = _git(repo, "diff", "--raw", "--no-abbrev", "-z", "--no-renames", "--diff-filter=DM", base_comum, head)
    campos = bruto.split("\0")
    achados = []
    for meta, arquivo in zip(campos[0::2], campos[1::2]):
        partes = meta.split()
        if len(partes) != 5 or not eh_teste(arquivo):
            continue
        antes, depois, estado = partes[2], partes[3], partes[4]
        _, diff = _git(repo, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", base_comum, head, "--", arquivo)
        if estado == "D":
            achados.append(_achado("teste-removido", identificador("teste-removido", arquivo, antes), arquivo=arquivo, diff=diff))
            continue
        _, numeros = _git(repo, "diff", "--numstat", "--no-renames", base_comum, head, "--", arquivo)
        removidas = numeros.split("\t")[1] if numeros.count("\t") >= 2 else "-"
        if removidas == "0":  # só acréscimo: nenhum teste que existia foi tirado ou trocado
            continue
        achados.append(_achado("teste-alterado", identificador("teste-alterado", arquivo, antes, depois), arquivo=arquivo, diff=diff))
    return achados


def analisar(repo: Path, base: str, head: str) -> dict[str, Any]:
    saida: dict[str, Any] = {"base": base, "base_comum": None, "atualizada": None, "merges": [], "achados": [], "erro": None}
    try:
        if not (SHA.match(base) and SHA.match(head)):
            raise ErroGit("versao-invalida")
        for commit in (base, head):
            if _git(repo, "cat-file", "-e", f"{commit}^{{commit}}", aceitos=(0, 1, 128))[0] != 0:
                raise ErroGit("historico-incompleto")
        codigo, comum = _git(repo, "merge-base", base, head, aceitos=(0, 1))
        if codigo != 0 or not SHA.match(comum.strip()):
            raise ErroGit("sem-base-comum")
        saida["base_comum"] = comum.strip()
        saida["atualizada"] = saida["base_comum"] == base
        saida["merges"], achados = achados_dos_merges(repo, base, head)
        achados += achados_dos_testes(repo, saida["base_comum"], head)
        if len(achados) > MAX_ACHADOS:
            saida["erro"] = "achados-demais"
        saida["achados"] = achados[:MAX_ACHADOS]
    except ErroGit as erro:
        saida["erro"] = str(erro)
    return saida


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True, type=Path, help="checkout da candidata, com o histórico completo")
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-attempt", required=True)
    parser.add_argument("--saida", default="resultados", type=Path)
    args = parser.parse_args(argv)

    resultado = {"job": "conflito", "formato": FORMATO, "sha": args.head, "run_id": args.run_id,
                 "run_attempt": args.run_attempt, **analisar(args.repo, args.base, args.head)}
    args.saida.mkdir(parents=True, exist_ok=True)
    (args.saida / "resultado-conflito.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
    tipos: dict[str, int] = {}
    for achado in resultado["achados"]:
        tipos[achado["tipo"]] = tipos.get(achado["tipo"], 0) + 1
    print(f"conflito: {len(resultado['merges'])} merge(s) na linha do PR | itens a revisar: "
          f"{', '.join(f'{n} {t}' for t, n in sorted(tipos.items())) or 'nenhum'} | erro: {resultado['erro'] or 'nenhum'}")
    for achado in resultado["achados"]:
        print(f"  {achado['id']}  {achado['tipo']}  {achado['arquivo'] or achado['merge']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
