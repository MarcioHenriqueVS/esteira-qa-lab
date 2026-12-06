"""Contrato do evento v1 do observatório (aceite O1, critério O2).

Todo participante do processo (humano, bot, agente, teste, regra) é representado por
eventos neste formato, venham de que fonte real vierem.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List

RAIZ = Path(__file__).resolve().parents[1]
ARQUIVO_PROCESSO = RAIZ / "processo" / "processo.json"

VERSAO = 1
PARTICIPANTES = ("humano", "bot", "agente", "teste", "regra")
RESULTADOS = ("ok", "falha", "inconclusivo", "bloqueado", "cancelado", "info", "em_andamento")
ORIGENS = ("github", "esteira")  # esteira: eventos publicados pelos próprios jobs
MODOS = ("nuvem", "interativo")
AVALIACOES = ("util", "nao_util")
FECHAMENTOS = ("entregue", "integrada", "descartada")


class EventoInvalido(ValueError):
    """Evento fora do contrato v1."""


def carregar_processo() -> Dict[str, Any]:
    return json.loads(ARQUIVO_PROCESSO.read_text(encoding="utf-8"))


def fases_do_processo(processo: Dict[str, Any] | None = None) -> List[str]:
    dados = processo if processo is not None else carregar_processo()
    return [f["id"] for f in sorted(dados["fases"], key=lambda f: f["ordem"])]


def ler_data(valor: Any, campo: str) -> datetime:
    """Data ISO 8601 com fuso; aceita o sufixo Z."""
    if not isinstance(valor, str):
        raise EventoInvalido(f"{campo}: esperada data ISO 8601 em texto")
    try:
        data = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        raise EventoInvalido(f"{campo}: data inválida ({valor!r})") from None
    if data.tzinfo is None:
        raise EventoInvalido(f"{campo}: data sem fuso ({valor!r})")
    return data


def _texto(dados: Dict[str, Any], campo: str, rotulo: str) -> str:
    valor = dados.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        raise EventoInvalido(f"{rotulo}: texto obrigatório")
    return valor


def _participante(valor: Any, rotulo: str) -> None:
    if not isinstance(valor, dict):
        raise EventoInvalido(f"{rotulo}: objeto obrigatório")
    if valor.get("tipo") not in PARTICIPANTES:
        raise EventoInvalido(f"{rotulo}.tipo: participante desconhecido ({valor.get('tipo')!r})")
    _texto(valor, "nome", f"{rotulo}.nome")
    if "modo" in valor and valor["modo"] is not None and valor["modo"] not in MODOS:
        raise EventoInvalido(f"{rotulo}.modo: desconhecido ({valor['modo']!r})")


SEM_PRECO = ("sem-resposta", "fallback", "recusa", "modelo-sem-preco")


def _custo(valor: Any) -> None:
    """Custo de IA de uma chamada ao modelo: modelo, tokens, a estimativa em dólares e, sem ela, o motivo."""
    if not isinstance(valor, dict) or set(valor) != {"modelo", "tokens_entrada", "tokens_saida", "usd", "sem_preco"}:
        raise EventoInvalido("custo: objeto com modelo, tokens_entrada, tokens_saida, usd e sem_preco")
    _texto(valor, "modelo", "custo.modelo")
    sem_preco, usd = valor["sem_preco"], valor["usd"]
    if sem_preco is not None and sem_preco not in SEM_PRECO:
        raise EventoInvalido(f"custo.sem_preco: fora da lista ({sem_preco!r})")
    for campo in ("tokens_entrada", "tokens_saida"):
        quantidade = valor[campo]
        if quantidade is None and sem_preco == "sem-resposta":
            continue
        if not isinstance(quantidade, int) or isinstance(quantidade, bool) or quantidade < 0:
            raise EventoInvalido(f"custo.{campo}: inteiro não negativo (null só sem resposta)")
    if (usd is None) != (sem_preco is not None):
        raise EventoInvalido("custo.usd: null exatamente quando há motivo em sem_preco")
    if usd is not None and (not isinstance(usd, (int, float)) or isinstance(usd, bool) or not 0 <= usd < 1000):
        raise EventoInvalido("custo.usd: número não negativo")


def validar_evento(evento: Any, fases: Iterable[str]) -> None:
    """Levanta EventoInvalido com o motivo; não devolve nada quando o evento é válido."""
    if not isinstance(evento, dict):
        raise EventoInvalido("evento não é um objeto")
    ident = evento.get("id")
    if not isinstance(ident, str) or not ident:
        raise EventoInvalido("id: texto obrigatório")
    try:
        if evento.get("versao") != VERSAO:
            raise EventoInvalido(f"versao: esperado {VERSAO}")
        if evento.get("origem") not in ORIGENS:
            raise EventoInvalido(f"origem: desconhecida ({evento.get('origem')!r})")

        tarefa = evento.get("tarefa")
        if not isinstance(tarefa, dict):
            raise EventoInvalido("tarefa: objeto obrigatório")
        for campo in ("id", "titulo", "tipo"):
            _texto(tarefa, campo, f"tarefa.{campo}")

        if not isinstance(evento.get("fase"), str) or evento["fase"] not in set(fases):
            raise EventoInvalido(f"fase: desconhecida ({evento.get('fase')!r})")
        _participante(evento.get("participante"), "participante")
        _texto(evento, "acao", "acao")

        resultado = evento.get("resultado")
        if resultado not in RESULTADOS:
            raise EventoInvalido(f"resultado: fora da lista ({resultado!r})")

        inicio = ler_data(evento.get("inicio"), "inicio")
        if "fim" not in evento:
            raise EventoInvalido("fim: campo obrigatório (null só em andamento)")
        if evento["fim"] is None:
            if resultado != "em_andamento":
                raise EventoInvalido("fim: ausente sem estar em andamento")
        else:
            if resultado == "em_andamento":
                raise EventoInvalido("fim: evento em andamento não tem fim")
            if ler_data(evento["fim"], "fim") < inicio:
                raise EventoInvalido("fim: anterior ao início")

        if "motivo" in evento and evento["motivo"] is not None and not isinstance(evento["motivo"], str):
            raise EventoInvalido("motivo: texto ou null")
        evidencias = evento.get("evidencias", [])
        if not isinstance(evidencias, list):
            raise EventoInvalido("evidencias: lista")
        for i, ev in enumerate(evidencias):
            if not isinstance(ev, dict):
                raise EventoInvalido(f"evidencias[{i}]: objeto")
            _texto(ev, "rotulo", f"evidencias[{i}].rotulo")
            url = _texto(ev, "url", f"evidencias[{i}].url")
            if not url.startswith("https://"):
                raise EventoInvalido(f"evidencias[{i}].url: só https")
        if evento.get("aguarda") is not None:
            _participante(evento["aguarda"], "aguarda")
        if evento.get("avaliacao") is not None and evento["avaliacao"] not in AVALIACOES:
            raise EventoInvalido(f"avaliacao: desconhecida ({evento['avaliacao']!r})")
        if evento.get("fecha_tarefa") is not None and evento["fecha_tarefa"] not in FECHAMENTOS:
            raise EventoInvalido(f"fecha_tarefa: desconhecido ({evento['fecha_tarefa']!r})")
        if not isinstance(evento.get("simulacao", False), bool):
            raise EventoInvalido("simulacao: booleano")
        ref = evento.get("ref", {})
        if not isinstance(ref, dict) or not all(isinstance(v, str) for v in ref.values()):
            raise EventoInvalido("ref: objeto de textos")
        if evento.get("custo") is not None:
            if evento["participante"]["tipo"] != "agente":
                raise EventoInvalido("custo: só em evento de agente (chamada ao modelo)")
            _custo(evento["custo"])
    except EventoInvalido as erro:
        raise EventoInvalido(f"evento {ident}: {erro}") from None


def validar_lote(eventos: List[Any], fases: Iterable[str]) -> None:
    fases = list(fases)
    vistos = set()
    for evento in eventos:
        validar_evento(evento, fases)
        if evento["id"] in vistos:
            raise EventoInvalido(f"evento {evento['id']}: id repetido")
        vistos.add(evento["id"])
