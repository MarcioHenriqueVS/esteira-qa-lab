from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .config import config
from .db import engine, sessao
from .models import Empresa, Usuario
from .security import MAX_SENHA_BYTES, TokenInvalido, conferir_senha, emitir_token, ler_token
from .seed import SEMENTE_DADOS

app = FastAPI(
    title="Distribuidora de kits (laboratório)",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
api = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)

CREDENCIAIS_INVALIDAS = "Credenciais inválidas"


@app.exception_handler(RequestValidationError)
async def erro_de_validacao(_: Request, erro: RequestValidationError) -> JSONResponse:
    # Não ecoa o valor recebido: a validação pode envolver a senha.
    detalhes = [
        {"loc": list(item["loc"]), "msg": item["msg"], "type": item["type"]}
        for item in erro.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detalhes})


@api.get("/health")
def health(response: Response) -> dict[str, str]:
    try:
        with engine().connect() as conexao:
            conexao.execute(text("select 1"))
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "indisponivel", "banco": "inacessivel"}
    return {"status": "ok", "banco": "ok"}


@api.get("/version")
def version() -> dict[str, str]:
    cfg = config()
    return {"sha": cfg.build_sha, "construido_em": cfg.build_em, "dados": SEMENTE_DADOS}


class LoginEntrada(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    senha: str = Field(min_length=1)

    @field_validator("senha")
    @classmethod
    def limite_do_bcrypt(cls, valor: str) -> str:
        if len(valor.encode("utf-8")) > MAX_SENHA_BYTES:
            raise ValueError(f"a senha passa de {MAX_SENHA_BYTES} bytes")
        return valor


class LoginSaida(BaseModel):
    token: str
    tipo: str = "bearer"


@api.post("/auth/login")
def login(entrada: LoginEntrada, db: Annotated[Session, Depends(sessao)]) -> LoginSaida:
    usuario = db.scalar(select(Usuario).where(Usuario.email == entrada.email.strip().lower()))
    if not conferir_senha(entrada.senha, usuario.senha_hash if usuario else None):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=CREDENCIAIS_INVALIDAS)
    assert usuario is not None
    return LoginSaida(token=emitir_token(usuario.id, usuario.empresa_id, usuario.perfil))


def usuario_atual(
    credenciais: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(sessao)],
) -> Usuario:
    nao_autenticado = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Não autenticado",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credenciais is None:
        raise nao_autenticado
    try:
        dados = ler_token(credenciais.credentials)
    except TokenInvalido:
        raise nao_autenticado from None
    usuario = db.get(Usuario, dados.usuario_id)
    if usuario is None or usuario.empresa_id != dados.empresa_id or usuario.perfil != dados.perfil:
        raise nao_autenticado
    return usuario


@api.get("/me")
def me(
    usuario: Annotated[Usuario, Depends(usuario_atual)],
    db: Annotated[Session, Depends(sessao)],
) -> dict[str, dict[str, int | str]]:
    empresa = db.get(Empresa, usuario.empresa_id)
    assert empresa is not None
    return {
        "usuario": {
            "id": usuario.id,
            "nome": usuario.nome,
            "email": usuario.email,
            "perfil": usuario.perfil,
        },
        "empresa": {"id": empresa.id, "nome": empresa.nome},
    }


app.include_router(api)
