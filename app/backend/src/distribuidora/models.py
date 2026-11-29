from sqlalchemy import CheckConstraint, ForeignKey, Identity, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

PERFIS = ("operador", "consulta")


class Empresa(Base):
    __tablename__ = "empresa"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    nome: Mapped[str] = mapped_column(String(120), unique=True)


class Filial(Base):
    __tablename__ = "filial"
    __table_args__ = (UniqueConstraint("empresa_id", "nome", name="uq_filial_empresa_nome"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="RESTRICT"))
    nome: Mapped[str] = mapped_column(String(120))


class Usuario(Base):
    __tablename__ = "usuario"
    __table_args__ = (
        CheckConstraint("perfil in ('operador', 'consulta')", name="ck_usuario_perfil"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="RESTRICT"))
    nome: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    perfil: Mapped[str] = mapped_column(String(20))
    senha_hash: Mapped[str] = mapped_column(String(100))
