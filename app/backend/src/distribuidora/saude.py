"""Checagem de saúde do banco com prazo para a operação inteira (C1).

- Conexão nova a cada checagem (sem pool), com connect_timeout curto.
- Prazo único para conectar e consultar: se estourar, responde na hora e a limpeza
  segue em segundo plano.
- No máximo uma checagem pendente por instância: enquanto a anterior não terminar
  (inclusive a limpeza), novas chamadas respondem indisponível sem abrir conexão.
"""

import asyncio

import psycopg

from .config import config

PRAZO_SEGUNDOS = 4.0
CONNECT_TIMEOUT_SEGUNDOS = 3

_pendente: asyncio.Task[None] | None = None


def _conninfo(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


async def checar_banco() -> None:
    conexao = await psycopg.AsyncConnection.connect(
        _conninfo(config().database_url), connect_timeout=CONNECT_TIMEOUT_SEGUNDOS
    )
    try:
        async with conexao.cursor() as cursor:
            await cursor.execute("select 1")
    finally:
        await conexao.close()


def _ao_terminar(tarefa: asyncio.Task[None]) -> None:
    global _pendente
    if _pendente is tarefa:
        _pendente = None
    if not tarefa.cancelled():
        tarefa.exception()  # recolhe a exceção para não virar aviso de tarefa esquecida


def _ha_checagem_pendente() -> bool:
    global _pendente
    if _pendente is None:
        return False
    if _pendente.get_loop() is not asyncio.get_running_loop():
        _pendente = None  # sobra de outro loop (ex.: cliente de teste encerrado)
        return False
    return not _pendente.done()


async def banco_saudavel() -> tuple[bool, str]:
    global _pendente
    if _ha_checagem_pendente():
        return False, "checagem anterior ainda pendente"
    tarefa = asyncio.create_task(checar_banco())
    _pendente = tarefa
    tarefa.add_done_callback(_ao_terminar)
    concluidas, _ = await asyncio.wait({tarefa}, timeout=PRAZO_SEGUNDOS)
    if tarefa not in concluidas:
        tarefa.cancel()
        return False, "prazo esgotado"
    if tarefa.cancelled() or tarefa.exception() is not None:
        return False, "inacessivel"
    return True, "ok"
