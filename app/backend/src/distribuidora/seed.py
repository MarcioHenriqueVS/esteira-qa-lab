"""Semeadura determinística e idempotente dos dados sintéticos do laboratório."""

import os
import sys

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import engine
from .models import Empresa, Filial, Usuario
from .security import gerar_hash

SEMENTE_DADOS = "m0-v1"

EMPRESAS = (
    (
        "Kits Alfa",
        "Filial Centro",
        (
            ("Ana Operadora", "ana@alfa.example", "operador"),
            ("Caio Consulta", "caio@alfa.example", "consulta"),
        ),
    ),
    (
        "Kits Beta",
        "Filial Norte",
        (
            ("Bia Operadora", "bia@beta.example", "operador"),
            ("Davi Consulta", "davi@beta.example", "consulta"),
        ),
    ),
)


def semear(db: Session, senha: str) -> dict[str, int]:
    """Cria o que faltar, pela chave natural; nunca duplica nem regrava hash existente."""
    for nome_empresa, nome_filial, usuarios in EMPRESAS:
        empresa = db.scalar(select(Empresa).where(Empresa.nome == nome_empresa))
        if empresa is None:
            empresa = Empresa(nome=nome_empresa)
            db.add(empresa)
            db.flush()

        filial = db.scalar(
            select(Filial).where(Filial.empresa_id == empresa.id, Filial.nome == nome_filial)
        )
        if filial is None:
            db.add(Filial(empresa_id=empresa.id, nome=nome_filial))

        for nome, email, perfil in usuarios:
            usuario = db.scalar(select(Usuario).where(Usuario.email == email))
            if usuario is None:
                db.add(
                    Usuario(
                        empresa_id=empresa.id,
                        nome=nome,
                        email=email,
                        perfil=perfil,
                        senha_hash=gerar_hash(senha),
                    )
                )
    db.commit()
    return {
        "empresas": db.scalar(select(func.count()).select_from(Empresa)) or 0,
        "filiais": db.scalar(select(func.count()).select_from(Filial)) or 0,
        "usuarios": db.scalar(select(func.count()).select_from(Usuario)) or 0,
    }


def main() -> None:
    senha = os.environ.get("LAB_SENHA_SEED", "")
    if not senha:
        sys.exit("LAB_SENHA_SEED não definida")
    with Session(engine()) as db:
        contagens = semear(db, senha)
    print(f"semeadura {SEMENTE_DADOS}: {contagens}")


if __name__ == "__main__":
    main()
