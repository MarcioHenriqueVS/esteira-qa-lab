import os
from collections.abc import Iterator
from pathlib import Path

import pytest

# Valores só de teste (nunca usados fora da suíte).
os.environ.setdefault("LAB_JWT_SEGREDO", "segredo-de-teste-da-suite-com-32-bytes-ou-mais")
SENHA_TESTE = "senha-de-teste-da-suite"
RAIZ = Path(__file__).resolve().parents[1]


def _limpar_caches() -> None:
    from distribuidora.config import config
    from distribuidora.db import engine

    config.cache_clear()
    engine.cache_clear()


@pytest.fixture(autouse=True)
def caches_limpos() -> Iterator[None]:
    _limpar_caches()
    yield
    _limpar_caches()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.environ.get("LAB_DATABASE_URL"):
        return
    if os.environ.get("LAB_EXIGIR_INTEGRACAO") == "1":
        raise pytest.UsageError(
            "LAB_EXIGIR_INTEGRACAO=1, mas LAB_DATABASE_URL não está definida: "
            "testes de integração não podem ser pulados."
        )
    pular = pytest.mark.skip(reason="LAB_DATABASE_URL não definida")
    for item in items:
        if "integracao" in item.keywords:
            item.add_marker(pular)


@pytest.fixture(scope="session")
def banco_migrado() -> str:
    from alembic import command
    from alembic.config import Config as AlembicConfig

    alembic_cfg = AlembicConfig(str(RAIZ / "alembic.ini"))
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    return os.environ["LAB_DATABASE_URL"]


@pytest.fixture
def cliente(banco_migrado: str):
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from distribuidora.db import engine
    from distribuidora.main import app
    from distribuidora.seed import semear

    with Session(engine()) as db:
        db.execute(text("truncate usuario, filial, empresa restart identity cascade"))
        db.commit()
        semear(db, SENHA_TESTE)
    with TestClient(app) as c:
        yield c
