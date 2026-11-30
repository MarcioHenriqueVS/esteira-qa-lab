import datetime as dt
import time

import jwt
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from distribuidora.db import engine
from distribuidora.models import Empresa, Filial, Usuario
from distribuidora.security import emitir_token
from distribuidora.seed import semear
from tests.conftest import SENHA_TESTE

pytestmark = pytest.mark.integracao

USUARIOS = {
    "ana@alfa.example": ("Ana Operadora", "Kits Alfa", "operador"),
    "davi@beta.example": ("Davi Consulta", "Kits Beta", "consulta"),
}


def _token(cliente, email: str) -> str:
    resposta = cliente.post("/api/auth/login", json={"email": email, "senha": SENHA_TESTE})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()["token"]


def test_c1_health_ok(cliente) -> None:
    resposta = cliente.get("/api/health")
    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok", "banco": "ok"}


def test_c1_health_503_quando_o_banco_fica_inacessivel(cliente, monkeypatch) -> None:
    from distribuidora.config import config

    monkeypatch.setenv("LAB_DATABASE_URL", "postgresql+psycopg://lab:lab@127.0.0.1:1/lab")
    config.cache_clear()
    engine.cache_clear()
    inicio = time.monotonic()
    resposta = cliente.get("/api/health")
    assert resposta.status_code == 503
    assert time.monotonic() - inicio < 10


def test_c2_version_reflete_o_build(cliente, monkeypatch) -> None:
    from distribuidora.config import config

    monkeypatch.setenv("LAB_BUILD_SHA", "abc123def456")
    config.cache_clear()
    assert cliente.get("/api/version").json()["sha"] == "abc123def456"


@pytest.mark.parametrize("email", sorted(USUARIOS))
def test_c3_login_valido_nas_duas_empresas(cliente, email: str) -> None:
    assert _token(cliente, email)


def test_c3_login_invalido_tem_a_mesma_resposta(cliente) -> None:
    senha_errada = cliente.post(
        "/api/auth/login", json={"email": "ana@alfa.example", "senha": "senha-errada"}
    )
    inexistente = cliente.post(
        "/api/auth/login", json={"email": "ninguem@alfa.example", "senha": "senha-errada"}
    )
    assert senha_errada.status_code == inexistente.status_code == 401
    assert senha_errada.json() == inexistente.json()


@pytest.mark.parametrize("email", sorted(USUARIOS))
def test_c4_me_devolve_a_propria_empresa(cliente, email: str) -> None:
    nome, empresa, perfil = USUARIOS[email]
    resposta = cliente.get("/api/me", headers={"Authorization": f"Bearer {_token(cliente, email)}"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["usuario"]["nome"] == nome
    assert corpo["usuario"]["perfil"] == perfil
    assert corpo["empresa"]["nome"] == empresa


def test_c4_me_sem_token(cliente) -> None:
    assert cliente.get("/api/me").status_code == 401


def test_c4_me_token_adulterado(cliente) -> None:
    token = _token(cliente, "ana@alfa.example")
    adulterado = token[:-3] + ("aaa" if not token.endswith("aaa") else "bbb")
    resposta = cliente.get("/api/me", headers={"Authorization": f"Bearer {adulterado}"})
    assert resposta.status_code == 401


def test_c4_me_token_expirado(cliente) -> None:
    with Session(engine()) as db:
        ana = db.scalar(select(Usuario).where(Usuario.email == "ana@alfa.example"))
        assert ana is not None
        passado = dt.datetime.now(dt.UTC) - dt.timedelta(days=1)
        token = emitir_token(ana.id, ana.empresa_id, ana.perfil, agora=passado)
    assert cliente.get("/api/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_c4_me_token_sem_exp(cliente) -> None:
    with Session(engine()) as db:
        ana = db.scalar(select(Usuario).where(Usuario.email == "ana@alfa.example"))
        assert ana is not None
        token = jwt.encode(
            {
                "sub": str(ana.id),
                "emp": ana.empresa_id,
                "perfil": ana.perfil,
                "iat": dt.datetime.now(dt.UTC),
            },
            "segredo-de-teste-da-suite-com-32-bytes-ou-mais",
            algorithm="HS256",
        )
    assert cliente.get("/api/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_c4_me_token_com_empresa_trocada(cliente) -> None:
    with Session(engine()) as db:
        ana = db.scalar(select(Usuario).where(Usuario.email == "ana@alfa.example"))
        beta = db.scalar(select(Empresa).where(Empresa.nome == "Kits Beta"))
        assert ana is not None and beta is not None
        token = emitir_token(ana.id, beta.id, ana.perfil)
    assert cliente.get("/api/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_c5_semeadura_idempotente(cliente) -> None:
    def retrato(db: Session) -> tuple:
        empresas = db.execute(select(Empresa.id, Empresa.nome).order_by(Empresa.id)).all()
        filiais = db.execute(
            select(Filial.id, Filial.empresa_id, Filial.nome).order_by(Filial.id)
        ).all()
        usuarios = db.execute(
            select(
                Usuario.id, Usuario.empresa_id, Usuario.email, Usuario.perfil, Usuario.senha_hash
            ).order_by(Usuario.id)
        ).all()
        return empresas, filiais, usuarios

    with Session(engine()) as db:
        antes = retrato(db)
        contagens = semear(db, "outra-senha-que-nao-deve-ser-gravada")
        depois = retrato(db)
    assert antes == depois
    assert contagens == {"empresas": 2, "filiais": 2, "usuarios": 4}
