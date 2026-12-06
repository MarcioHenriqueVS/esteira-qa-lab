"""Rulesets da main como código (decisão 0013): confere o que está ativo no GitHub contra o versionado.

Só leitura. Para cada arquivo de `esteira/regras/`, procura o ruleset vivo pelo nome e compara, por
inteiro: alvo, situação, condições, regras com todos os parâmetros, e quem pode contornar. O versionado
declara todos os parâmetros: campo que o GitHub mostra e o arquivo não declara é diferença (pode mudar
os requisitos). Se a leitura não mostrar quem pode contornar (só quem administra o repositório vê), a
conferência fica incompleta.

    GH_TOKEN=$(gh auth token) python3 esteira/bin/regras.py
    # 0 igual · 1 diferente · 2 erro de leitura · 3 incompleta (quem pode contornar não verificável)

Aplicar exige o OK do dono do repositório e é feito à mão, pelos comandos da decisão 0013.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import github_api as gh
from analista_card import REPO

RAIZ = Path(__file__).resolve().parents[2]
PASTA = RAIZ / "esteira" / "regras"
NAO_VERIFICAVEL = "não verificável"


def _contem(desejado: Any, vivo: Any, onde: str) -> list[str]:
    """Diferenças entre o desejado e o vivo, por inteiro: chave a mais ou a menos, em qualquer nível, é diferença."""
    if isinstance(desejado, dict):
        if not isinstance(vivo, dict):
            return [f"{onde}: esperado um objeto"]
        caminho = (lambda chave: f"{onde}.{chave}" if onde else chave)  # noqa: E731
        diferencas = [d for chave, valor in desejado.items() for d in _contem(valor, vivo.get(chave), caminho(chave))]
        return diferencas + [f"{caminho(chave)}: a mais no GitHub (versione o valor)" for chave in vivo if chave not in desejado]
    if isinstance(desejado, list):
        if not isinstance(vivo, list) or len(desejado) != len(vivo):
            return [f"{onde}: esperado {json.dumps(desejado, ensure_ascii=False)}, está {json.dumps(vivo, ensure_ascii=False)}"]
        return [d for i, (a, b) in enumerate(zip(desejado, vivo)) for d in _contem(a, b, f"{onde}[{i}]")]
    return [] if desejado == vivo else [f"{onde}: esperado {json.dumps(desejado, ensure_ascii=False)}, está {json.dumps(vivo, ensure_ascii=False)}"]


def comparar(desejado: dict[str, Any], vivo: dict[str, Any] | None) -> list[str]:
    """Diferenças de um ruleset; lista vazia quando o vivo cumpre o versionado."""
    if vivo is None:
        return ["ausente no GitHub"]
    diferencas = []
    for campo in ("target", "enforcement", "conditions"):
        diferencas += _contem(desejado.get(campo), vivo.get(campo), campo)
    regras_vivas = {r.get("type"): r for r in vivo.get("rules") or [] if isinstance(r, dict)}
    tipos = [r["type"] for r in desejado.get("rules", [])]
    for regra in desejado.get("rules", []):
        if regra["type"] not in regras_vivas:
            diferencas.append(f"regra {regra['type']}: ausente")
        else:
            diferencas += _contem(regra.get("parameters", {}), regras_vivas[regra["type"]].get("parameters") or {}, f"regra {regra['type']}")
    diferencas += [f"regra {tipo}: a mais no GitHub" for tipo in regras_vivas if tipo not in tipos]
    if not isinstance(vivo.get("bypass_actors"), list):  # só uma lista (mesmo vazia) confirma quem pode contornar
        diferencas.append(f"bypass_actors: {NAO_VERIFICAVEL} (a leitura não mostra; só quem administra o repositório vê)")
    else:
        chave = lambda a: (a.get("actor_type"), a.get("actor_id"), a.get("bypass_mode"))  # noqa: E731
        esperado = sorted(map(chave, desejado.get("bypass_actors", [])), key=str)
        atual = sorted(map(chave, vivo["bypass_actors"] or []), key=str)
        if esperado != atual:
            diferencas.append(f"bypass_actors: esperado {esperado}, está {atual}")
    return diferencas


def main() -> int:
    try:
        token = gh.token_do_ambiente()
        lista = gh.chamar(token, f"repos/{REPO}/rulesets?per_page=100")
        vivos = {}
        for item in lista if isinstance(lista, list) else []:
            if item.get("source_type") in (None, "Repository"):
                vivos[item.get("name")] = gh.chamar(token, f"repos/{REPO}/rulesets/{int(item['id'])}")
    except (gh.ErroGitHub, KeyError, TypeError, ValueError) as erro:
        print(f"Erro ao ler os rulesets: {erro}", file=sys.stderr)
        return 2
    codigo = 0
    nomes = set()
    for arquivo in sorted(PASTA.glob("*.json")):
        desejado = json.loads(arquivo.read_text(encoding="utf-8"))
        nomes.add(desejado["name"])
        diferencas = comparar(desejado, vivos.get(desejado["name"]))
        so_nao_verificavel = all(NAO_VERIFICAVEL in d for d in diferencas)
        print(f"{arquivo.name} ({desejado['name']}): " + ("igual" if not diferencas else "incompleta" if so_nao_verificavel else "diferente"))
        for diferenca in diferencas:
            print(f"  - {diferenca}")
        if diferencas and not so_nao_verificavel:
            codigo = 1
        elif diferencas and codigo == 0:
            codigo = 3
    for nome in sorted(set(vivos) - nomes):
        print(f"ruleset vivo sem versão em esteira/regras: {nome}")
        codigo = 1
    return codigo


if __name__ == "__main__":
    sys.exit(main())
