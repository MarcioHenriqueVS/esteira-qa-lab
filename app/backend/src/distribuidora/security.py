import datetime as dt
from dataclasses import dataclass
from functools import lru_cache

import bcrypt
import jwt

from .config import config

MAX_SENHA_BYTES = 72  # limite do bcrypt
ALGORITMO = "HS256"


class TokenInvalido(Exception):
    """Token ausente de claims obrigatórias, adulterado, expirado ou malformado."""


@dataclass(frozen=True)
class DadosToken:
    usuario_id: int
    empresa_id: int
    perfil: str


def gerar_hash(senha: str) -> str:
    return bcrypt.hashpw(senha.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


@lru_cache
def _hash_ficticio() -> str:
    return gerar_hash("hash-ficticio-para-equalizar-tempo")


def conferir_senha(senha: str, senha_hash: str | None) -> bool:
    """Confere a senha; sem usuário, compara com um hash fictício para equalizar o tempo."""
    alvo = senha_hash or _hash_ficticio()
    confere = bcrypt.checkpw(senha.encode("utf-8"), alvo.encode("ascii"))
    return confere and senha_hash is not None


def _segredo() -> str:
    segredo = config().jwt_segredo
    if not segredo:
        raise RuntimeError("LAB_JWT_SEGREDO não definido")
    return segredo


def emitir_token(
    usuario_id: int, empresa_id: int, perfil: str, agora: dt.datetime | None = None
) -> str:
    agora = agora or dt.datetime.now(dt.UTC)
    payload = {
        "sub": str(usuario_id),
        "emp": empresa_id,
        "perfil": perfil,
        "iat": agora,
        "exp": agora + dt.timedelta(minutes=config().jwt_minutos),
    }
    return jwt.encode(payload, _segredo(), algorithm=ALGORITMO)


def ler_token(token: str) -> DadosToken:
    try:
        dados = jwt.decode(
            token,
            _segredo(),
            algorithms=[ALGORITMO],
            options={"require": ["exp", "iat", "sub"]},
        )
        return DadosToken(
            usuario_id=int(dados["sub"]),
            empresa_id=int(dados["emp"]),
            perfil=str(dados["perfil"]),
        )
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError) as erro:
        raise TokenInvalido from erro
