import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from distribuidora import models  # noqa: F401  (registra as tabelas no metadata)
from distribuidora.db import Base

cfg = context.config
if cfg.config_file_name:
    fileConfig(cfg.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    url = os.environ.get("LAB_DATABASE_URL")
    if not url:
        raise RuntimeError("LAB_DATABASE_URL não definida")
    return url


def rodar_online() -> None:
    conectavel = create_engine(_url())
    with conectavel.connect() as conexao:
        context.configure(connection=conexao, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


rodar_online()
