from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    """Configuração lida das variáveis de ambiente com prefixo LAB_."""

    model_config = SettingsConfigDict(env_prefix="LAB_")

    database_url: str = "postgresql+psycopg://lab:lab@127.0.0.1:41432/lab"
    jwt_segredo: str = ""
    jwt_minutos: int = 60
    build_sha: str = "desconhecido"
    build_em: str = ""


@lru_cache
def config() -> Config:
    return Config()
