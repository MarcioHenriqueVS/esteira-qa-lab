"""Plugin do pytest que grava o resultado estruturado de cada teste (decisão 0004).

Carregado com `-p pytest_resultado` (esteira/bin no PYTHONPATH). Grava em
$LAB_RESULTADO_PYTEST, por teste: fase (setup, call, teardown), desfecho e o tipo da
exceção registrado na origem, e as citações de critério do teste, vindas do marcador
`criterio(card, id)` (decisão 0008). Não grava mensagens, tracebacks nem valores.
"""

import json
import os
from pathlib import Path

import pytest

FORMATO = 2  # 2: cada teste traz `citacoes`

_testes: dict[str, dict[str, dict[str, str | None]]] = {}
_citacoes: dict[str, list[dict[str, str]]] = {}
_falha_esperada: dict[str, bool] = {}
_erros_coleta: list[str] = []


def citacoes_do_item(item: pytest.Item) -> list[dict[str, str]]:
    """Pares (card, critério) dos marcadores `criterio` do teste; marcador fora do formato é ignorado."""
    pares = []
    for marcador in item.iter_markers("criterio"):
        if len(marcador.args) == 2 and all(isinstance(a, str) for a in marcador.args):
            pares.append({"card": marcador.args[0], "criterio": marcador.args[1]})
    return pares


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):  # type: ignore[no-untyped-def]
    resultado = yield
    relatorio = resultado.get_result()
    tipo = call.excinfo.typename if call.excinfo is not None else None
    _citacoes.setdefault(item.nodeid, citacoes_do_item(item))
    # xfail: o teste declara que espera falhar; passe ou falhe, não serve de cobertura de critério.
    if item.get_closest_marker("xfail") is not None or hasattr(relatorio, "wasxfail"):
        _falha_esperada[item.nodeid] = True
    _testes.setdefault(item.nodeid, {})[relatorio.when] = {
        "desfecho": relatorio.outcome,
        "tipo": tipo,
    }


def pytest_collectreport(report: pytest.CollectReport) -> None:
    if report.failed:
        _erros_coleta.append(report.nodeid)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    destino = os.environ.get("LAB_RESULTADO_PYTEST")
    if not destino:
        return
    caminho = Path(destino)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conteudo = {
        "formato": FORMATO,
        "codigo_saida": int(exitstatus),
        "erros_coleta": _erros_coleta,
        "testes": [{"id": nodeid, "fases": fases, "citacoes": _citacoes.get(nodeid, []),
                    "falha_esperada": _falha_esperada.get(nodeid, False)}
                   for nodeid, fases in _testes.items()],
    }
    caminho.write_text(json.dumps(conteudo, ensure_ascii=False, indent=2), encoding="utf-8")
