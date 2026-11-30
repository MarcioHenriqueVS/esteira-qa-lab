"""Empresas, filiais e usuários.

Revisão: 0001
Anterior:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "empresa",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("nome", sa.String(120), nullable=False, unique=True),
    )
    op.create_table(
        "filial",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column(
            "empresa_id",
            sa.Integer,
            sa.ForeignKey("empresa.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("nome", sa.String(120), nullable=False),
        sa.UniqueConstraint("empresa_id", "nome", name="uq_filial_empresa_nome"),
    )
    op.create_table(
        "usuario",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column(
            "empresa_id",
            sa.Integer,
            sa.ForeignKey("empresa.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("nome", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("perfil", sa.String(20), nullable=False),
        sa.Column("senha_hash", sa.String(100), nullable=False),
        sa.CheckConstraint("perfil in ('operador', 'consulta')", name="ck_usuario_perfil"),
    )


def downgrade() -> None:
    op.drop_table("usuario")
    op.drop_table("filial")
    op.drop_table("empresa")
