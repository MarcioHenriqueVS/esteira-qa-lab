"""C1: health responde 503 dentro do prazo, mesmo com o banco travado."""

import asyncio
import socket
import threading
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from distribuidora import saude
from distribuidora.main import app


@pytest.fixture
def porta_que_nunca_responde() -> Iterator[int]:
    """Servidor TCP que aceita a conexão e nunca responde (banco travado)."""
    servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    servidor.bind(("127.0.0.1", 0))
    servidor.listen()
    aceitas: list[socket.socket] = []
    parar = threading.Event()

    def aceitar() -> None:
        servidor.settimeout(0.2)
        while not parar.is_set():
            try:
                conexao, _ = servidor.accept()
                aceitas.append(conexao)
            except TimeoutError:
                continue
            except OSError:
                break

    fio = threading.Thread(target=aceitar, daemon=True)
    fio.start()
    yield servidor.getsockname()[1]
    parar.set()
    fio.join(timeout=2)
    for conexao in aceitas:
        conexao.close()
    servidor.close()


def test_c1_banco_que_aceita_e_nao_responde_da_503_no_prazo(
    porta_que_nunca_responde: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        "LAB_DATABASE_URL", f"postgresql+psycopg://lab:lab@127.0.0.1:{porta_que_nunca_responde}/lab"
    )
    with TestClient(app) as cliente:
        inicio = time.monotonic()
        resposta = cliente.get("/api/health")
        decorrido = time.monotonic() - inicio
    assert resposta.status_code == 503
    assert decorrido < 5, f"passou do limite do aceite ({decorrido:.1f}s)"


def test_c1_checagem_lenta_responde_no_prazo_e_nao_acumula(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chamadas = 0

    async def checagem_que_demora_a_cancelar() -> None:
        nonlocal chamadas
        chamadas += 1
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            await asyncio.sleep(5)  # limpeza demorada
            raise

    monkeypatch.setattr(saude, "checar_banco", checagem_que_demora_a_cancelar)
    monkeypatch.setattr(saude, "PRAZO_SEGUNDOS", 1.0)

    with TestClient(app) as cliente:
        inicio = time.monotonic()
        primeira = cliente.get("/api/health")
        decorrido = time.monotonic() - inicio
        segunda = cliente.get("/api/health")

    assert primeira.status_code == 503
    assert primeira.json()["banco"] == "prazo esgotado"
    assert decorrido < 2.5, f"a resposta esperou a limpeza ({decorrido:.1f}s)"
    assert segunda.status_code == 503
    assert segunda.json()["banco"] == "checagem anterior ainda pendente"
    assert chamadas == 1


def test_c1_chamadas_concorrentes_compartilham_a_checagem_saudavel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chamadas = 0

    async def checagem_saudavel_e_lenta() -> None:
        nonlocal chamadas
        chamadas += 1
        await asyncio.sleep(0.5)

    monkeypatch.setattr(saude, "checar_banco", checagem_saudavel_e_lenta)

    async def duas_ao_mesmo_tempo() -> list[tuple[bool, str]]:
        return list(await asyncio.gather(saude.banco_saudavel(), saude.banco_saudavel()))

    resultados = asyncio.run(duas_ao_mesmo_tempo())
    assert resultados == [(True, "ok"), (True, "ok")]
    assert chamadas == 1
