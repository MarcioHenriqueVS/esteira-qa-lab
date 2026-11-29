from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session

from .config import config


class Base(DeclarativeBase):
    pass


@lru_cache
def engine() -> Engine:
    # connect_timeout curto: com a API de pé, banco inacessível vira 503 em poucos segundos (C1).
    return create_engine(
        config().database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
    )


def sessao() -> Iterator[Session]:
    with Session(engine()) as db:
        yield db
