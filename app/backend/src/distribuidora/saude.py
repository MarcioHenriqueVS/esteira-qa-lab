"""Checagem de saúde do banco com prazo para a operação inteira (C1).

- Conexão nova a cada checagem (sem pool), com connect_timeout curto.
- Prazo único para conectar e consultar.
- Chamadas concorrentes dentro do prazo compartilham a mesma checagem e esperam só
  o tempo que falta.
- Depois do prazo, a checagem é cancelada e a resposta sai na hora; enquanto a limpeza
  não termina, novas chamadas respondem indisponível sem abrir outra conexão.
"""

import asyncio
from dataclasses import dataclass

import psycopg

from .config import config

PRAZO_SEGUNDOS = 4.0
CONNECT_TIMEOUT_SEGUNDOS = 3


@dataclass
class _Checagem:
    tarefa: asyncio.Task[None]
    fim: float
    expirada: bool = False


_atual: _Checagem | None = None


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
    global _atual
    if _atual is not None and _atual.tarefa is tarefa:
        _atual = None
    if not tarefa.cancelled():
        tarefa.exception()  # recolhe a exceção para não virar aviso de tarefa esquecida


def _checagem_em_curso(loop: asyncio.AbstractEventLoop) -> _Checagem | None:
    global _atual
    if _atual is None:
        return None
    if _atual.tarefa.get_loop() is not loop:
        _atual = None  # sobra de outro loop (ex.: cliente de teste encerrado)
        return None
    if _atual.tarefa.done():
        return None
    return _atual


async def banco_saudavel() -> tuple[bool, str]:
    global _atual
    loop = asyncio.get_running_loop()
    checagem = _checagem_em_curso(loop)
    if checagem is not None and checagem.expirada:
        return False, "checagem anterior ainda pendente"
    if checagem is None:
        tarefa = asyncio.create_task(checar_banco())
        checagem = _Checagem(tarefa=tarefa, fim=loop.time() + PRAZO_SEGUNDOS)
        _atual = checagem
        tarefa.add_done_callback(_ao_terminar)

    restante = max(0.0, checagem.fim - loop.time())
    concluidas, _ = await asyncio.wait({checagem.tarefa}, timeout=restante)
    if checagem.tarefa not in concluidas:
        checagem.expirada = True
        checagem.tarefa.cancel()
        return False, "prazo esgotado"
    if checagem.tarefa.cancelled() or checagem.tarefa.exception() is not None:
        return False, "inacessivel"
    return True, "ok"
