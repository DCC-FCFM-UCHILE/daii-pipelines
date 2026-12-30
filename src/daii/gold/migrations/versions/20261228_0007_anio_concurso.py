"""año del concurso en proyecto

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-28 12:35:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("proyecto", sa.Column("anio_concurso", sa.Integer(), nullable=True))
    op.create_index("ix_proyecto_anio_concurso", "proyecto", ["anio_concurso"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_proyecto_anio_concurso", "proyecto")
    op.drop_column("proyecto", "anio_concurso")
