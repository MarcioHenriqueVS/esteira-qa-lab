"""Roteiro do verificador independente (decisão 0012): formato e conferência.

O roteiro é dado, não código: uma lista fechada de ações e asserções sobre o preview, um cenário
por critério do aceite. Quem escreve é o agente, no job confiável; quem executa é o `navegador.py`,
no job sem chave. Os dois conferem o roteiro com esta mesma função.

O roteiro é público por desenho (artefato da execução): só tem localizadores, textos de interface,
dados sintéticos e códigos. Não tem título, descrição nem prosa do card.
Só biblioteca padrão: roda também no contêiner do navegador.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

FORMATO = 1
MAX_CENARIOS = 12
MAX_PASSOS = 30
MAX_TEXTO = 120
MAX_ORDEM = 20
MAX_BYTES = 48_000  # roteiro canônico inteiro
MOTIVOS_FORA = ("so-na-api", "so-no-banco", "so-em-log", "desempenho", "outra-tela-fora-do-preview")
CRITERIO = re.compile(r"C[0-9]{1,3}")
ID_CENARIO = re.compile(r"S[0-9]{1,2}")
ID_PASSO = re.compile(r"P[0-9]{1,2}")
ID_DE_TESTE = re.compile(r"[A-Za-z0-9_-]{1,80}")
CAMINHO = re.compile(r"/[A-Za-z0-9/_\-.~%]*(\?[A-Za-z0-9_\-.~%=&]*)?")
TELAS = {"desktop": (1280, 800), "celular": (390, 844)}
TECLAS = ("Enter", "Tab", "Escape")
# Papéis ARIA aceitos nos alvos (os que o Playwright resolve por get_by_role).
PAPEIS = ("alert", "button", "cell", "checkbox", "columnheader", "combobox", "dialog", "heading", "link", "list",
          "listitem", "main", "navigation", "option", "radio", "region", "row", "rowheader", "status", "tab",
          "table", "tabpanel", "textbox", "spinbutton", "term", "definition", "paragraph", "img", "banner",
          "contentinfo", "form", "group", "menu", "menuitem", "progressbar", "searchbox", "switch")
REGRAS_GEOMETRIA = ("visivel", "na_tela", "sem_corte")
ACOES = {
    # ação: (campos obrigatórios além de id e acao, é asserção?)
    "abrir": (("caminho",), False),
    "clicar": (("alvo",), False),
    "preencher": (("alvo", "valor"), False),
    "tecla": (("tecla",), False),
    "esperar_visivel": (("alvo",), True),
    "esperar_ausente": (("alvo",), True),
    "esperar_texto": (("alvo", "modo", "texto"), True),
    "esperar_caminho": (("caminho",), True),
    "geometria": (("alvo", "regras"), True),
    "sem_sobreposicao": (("alvos",), True),
}


def eh_assercao(passo: dict[str, Any]) -> bool:
    return ACOES[passo["acao"]][1]


def _texto(valor: Any, maximo: int = MAX_TEXTO) -> bool:
    return isinstance(valor, str) and 0 < len(valor) <= maximo and valor.isprintable()


def _alvo(valor: Any) -> bool:
    """Um jeito só de achar o elemento: papel e nome acessível, texto exato, rótulo ou id de teste; e a ordem."""
    if not isinstance(valor, dict):
        return False
    ordem = valor.get("ordem", 0)
    if not (isinstance(ordem, int) and not isinstance(ordem, bool) and 0 <= ordem <= MAX_ORDEM):
        return False
    chaves = set(valor) - {"ordem"}
    if chaves == {"papel", "nome"}:
        return valor["papel"] in PAPEIS and _texto(valor["nome"])
    if chaves in ({"texto"}, {"rotulo"}):
        return _texto(valor[next(iter(chaves))])
    if chaves == {"id_de_teste"}:
        return isinstance(valor["id_de_teste"], str) and bool(ID_DE_TESTE.fullmatch(valor["id_de_teste"]))
    return False


def _caminho(valor: Any) -> bool:
    return isinstance(valor, str) and len(valor) <= MAX_TEXTO and bool(CAMINHO.fullmatch(valor)) and "//" not in valor


def _passo(passo: Any, onde: str) -> list[str]:
    if not isinstance(passo, dict) or not isinstance(passo.get("id"), str) or not ID_PASSO.fullmatch(passo["id"]):
        return [f"{onde}: passo sem id P<n>"]
    onde = f"{onde}.{passo['id']}"
    acao = passo.get("acao")
    if not isinstance(acao, str) or acao not in ACOES:
        return [f"{onde}: ação fora da lista"]
    campos = ACOES[acao][0]
    if set(passo) - {"id", "acao", *campos}:
        return [f"{onde}: campo a mais"]
    erros = []
    if "caminho" in campos and not _caminho(passo.get("caminho")):
        erros.append(f"{onde}: caminho fora do formato (só caminho relativo)")
    if "alvo" in campos and not _alvo(passo.get("alvo")):
        erros.append(f"{onde}: alvo fora do formato")
    if "valor" in campos and not (isinstance(passo.get("valor"), str) and len(passo["valor"]) <= MAX_TEXTO
                                  and (passo["valor"] == "" or passo["valor"].isprintable())):
        erros.append(f"{onde}: valor fora do formato")
    if "tecla" in campos and passo.get("tecla") not in TECLAS:
        erros.append(f"{onde}: tecla fora da lista")
    if "modo" in campos and passo.get("modo") not in ("igual", "contem"):
        erros.append(f"{onde}: modo fora da lista")
    if "texto" in campos and not _texto(passo.get("texto")):
        erros.append(f"{onde}: texto esperado fora do formato")
    if "regras" in campos:
        regras = passo.get("regras")
        if not isinstance(regras, list) or not regras or len(set(map(str, regras))) != len(regras) or not set(regras) <= set(REGRAS_GEOMETRIA):
            erros.append(f"{onde}: regras de geometria fora da lista")
    if "alvos" in campos:
        alvos = passo.get("alvos")
        if not isinstance(alvos, list) or len(alvos) != 2 or not all(_alvo(a) for a in alvos):
            erros.append(f"{onde}: sem_sobreposicao precisa de dois alvos")
    return erros


def validar(roteiro: Any, criterios: list[str], perfis: list[str]) -> list[str]:
    """Problemas do roteiro; lista vazia quando ele pode ser executado e julgado."""
    if not isinstance(roteiro, dict) or set(roteiro) - {"cenarios", "fora_do_navegador"}:
        return ["o roteiro não é um objeto com cenarios e fora_do_navegador"]
    cenarios, fora = roteiro.get("cenarios"), roteiro.get("fora_do_navegador")
    if not isinstance(cenarios, list) or len(cenarios) > MAX_CENARIOS or not isinstance(fora, list):
        return ["cenarios e fora_do_navegador precisam ser listas, com até 12 cenários"]
    erros: list[str] = []
    cobertos: set[str] = set()
    ids: set[str] = set()
    for cenario in cenarios:
        if not isinstance(cenario, dict) or not isinstance(cenario.get("id"), str) or not ID_CENARIO.fullmatch(cenario["id"]):
            erros.append("cenário sem id S<n>")
            continue
        onde = cenario["id"]
        if onde in ids:
            erros.append(f"{onde}: id repetido")
        ids.add(onde)
        if set(cenario) - {"id", "criterio", "perfil", "tela", "passos"}:
            erros.append(f"{onde}: campo a mais")
        if cenario.get("perfil") is not None and cenario.get("perfil") not in perfis:
            erros.append(f"{onde}: perfil fora da lista")
        if cenario.get("tela") not in TELAS:
            erros.append(f"{onde}: tela fora da lista")
        if not isinstance(cenario.get("criterio"), str) or cenario["criterio"] not in criterios:
            erros.append(f"{onde}: critério ausente ou fora do aceite")
        else:
            cobertos.add(cenario["criterio"])
        passos = cenario.get("passos")
        if not isinstance(passos, list) or not passos or len(passos) > MAX_PASSOS:
            erros.append(f"{onde}: de 1 a 30 passos")
            continue
        vistos: set[str] = set()
        for passo in passos:
            erros += _passo(passo, onde)
            if isinstance(passo, dict) and isinstance(passo.get("id"), str):
                if passo["id"] in vistos:
                    erros.append(f"{onde}.{passo['id']}: id repetido")
                vistos.add(passo["id"])
        if not any(isinstance(p, dict) and p.get("acao") in ACOES and eh_assercao(p) for p in passos):
            erros.append(f"{onde}: cenário sem nenhuma asserção")
    fora_ids: set[str] = set()
    for item in fora:
        if (not isinstance(item, dict) or set(item) != {"criterio", "motivo"} or item.get("criterio") not in criterios
                or item.get("motivo") not in MOTIVOS_FORA):
            erros.append("fora_do_navegador: item fora do formato ou critério fora do aceite")
            continue
        fora_ids.add(item["criterio"])
    if fora_ids & cobertos:
        erros.append("critério ao mesmo tempo em cenário e fora do navegador")
    faltando = [c for c in criterios if c not in cobertos | fora_ids]
    if faltando:
        erros.append("critério sem cenário e sem motivo: " + ", ".join(faltando))
    if not erros and len(json.dumps(roteiro, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()) > MAX_BYTES:
        erros.append("roteiro grande demais")
    return erros


def impressao(roteiro: dict[str, Any]) -> str:
    """Hash do roteiro em forma canônica: liga o resultado da execução ao roteiro executado."""
    return hashlib.sha256(json.dumps(roteiro, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
