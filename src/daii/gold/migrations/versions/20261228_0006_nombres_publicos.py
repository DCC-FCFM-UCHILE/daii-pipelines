"""nombres públicos: los del Portafolio Académico y la base de ANID

Escrita a mano: autogenerate ve cada renombre como borrar y crear. Renombra tablas y columnas sin tocar las filas.
`evidencia` y `fusion` guardan esos nombres como texto: también se actualizan, para no perder el origen de cada fila.
`catalogo` se renueva en cada publicación. `jerarquia` y el `instrumento` nuevo quedan vacíos hasta volver a publicar.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-28 11:50:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


TABLAS = {"curso": "asignatura", "dictacion": "docencia", "formacion": "titulogrado", "tesis": "memoriatesis"}
CAMPOS = [  # (tabla nueva, campo anterior, campo nuevo). `tesis_id` no: la evidencia no lo registra
    ("docencia", "curso_id", "asignatura_id"),
    ("docencia", "semestre", "periodo"),
    ("proyecto", "instrumento", "programa"),
    ("proyecto", "fuente_texto", "financiamiento"),
]


def _tabla(antes: str, despues: str) -> None:
    for t in ("evidencia", "fusion"):
        op.execute(
            sa.text(f"UPDATE {t} SET tabla = :despues WHERE tabla = :antes").bindparams(antes=antes, despues=despues)
        )


def _campo(tabla: str, antes: str, despues: str) -> None:
    sql = "UPDATE evidencia SET campo = :despues WHERE tabla = :tabla AND campo = :antes"
    op.execute(sa.text(sql).bindparams(tabla=tabla, antes=antes, despues=despues))


def upgrade() -> None:
    with op.batch_alter_table("dictacion", schema=None) as batch_op:
        batch_op.drop_index("ix_dictacion_academico_id")
        batch_op.drop_index("ix_dictacion_curso_id")
    with op.batch_alter_table("formacion", schema=None) as batch_op:
        batch_op.drop_index("ix_formacion_academico_id")
    with op.batch_alter_table("proyecto", schema=None) as batch_op:
        batch_op.drop_index("ix_proyecto_instrumento")

    op.rename_table("curso", "asignatura")
    op.rename_table("dictacion", "docencia")
    op.rename_table("formacion", "titulogrado")
    op.rename_table("tesis", "memoriatesis")

    op.alter_column("docencia", "curso_id", new_column_name="asignatura_id")
    op.alter_column("docencia", "semestre", new_column_name="periodo")
    op.alter_column("direcciontesis", "tesis_id", new_column_name="memoria_tesis_id")
    # el `instrumento` anterior guardaba el programa (Fondecyt): se renombra antes de crear el nuevo (Regular)
    op.alter_column("proyecto", "instrumento", new_column_name="programa")
    op.alter_column("proyecto", "fuente_texto", new_column_name="financiamiento")
    op.add_column("proyecto", sa.Column("instrumento", sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    op.add_column("academico", sa.Column("jerarquia", sqlmodel.sql.sqltypes.AutoString(), nullable=True))

    op.create_index("ix_docencia_academico_id", "docencia", ["academico_id"], unique=False)
    op.create_index("ix_docencia_asignatura_id", "docencia", ["asignatura_id"], unique=False)
    op.create_index("ix_titulogrado_academico_id", "titulogrado", ["academico_id"], unique=False)
    op.create_index("ix_proyecto_programa", "proyecto", ["programa"], unique=False)
    op.create_index("ix_proyecto_instrumento", "proyecto", ["instrumento"], unique=False)
    op.create_index("ix_academico_jerarquia", "academico", ["jerarquia"], unique=False)

    for antes, despues in TABLAS.items():
        _tabla(antes, despues)
    for tabla, antes, despues in CAMPOS:
        _campo(tabla, antes, despues)


def downgrade() -> None:
    # columnas que no existen en el esquema anterior
    op.execute("DELETE FROM evidencia WHERE tabla = 'proyecto' AND campo = 'instrumento'")
    op.execute("DELETE FROM evidencia WHERE tabla = 'academico' AND campo = 'jerarquia'")
    for tabla, antes, despues in CAMPOS:
        _campo(tabla, despues, antes)
    for antes, despues in TABLAS.items():
        _tabla(despues, antes)

    op.drop_index("ix_academico_jerarquia", "academico")
    op.drop_index("ix_proyecto_instrumento", "proyecto")
    op.drop_index("ix_proyecto_programa", "proyecto")
    op.drop_index("ix_titulogrado_academico_id", "titulogrado")
    op.drop_index("ix_docencia_asignatura_id", "docencia")
    op.drop_index("ix_docencia_academico_id", "docencia")

    op.drop_column("academico", "jerarquia")
    op.drop_column("proyecto", "instrumento")
    op.alter_column("proyecto", "financiamiento", new_column_name="fuente_texto")
    op.alter_column("proyecto", "programa", new_column_name="instrumento")
    op.alter_column("direcciontesis", "memoria_tesis_id", new_column_name="tesis_id")
    op.alter_column("docencia", "periodo", new_column_name="semestre")
    op.alter_column("docencia", "asignatura_id", new_column_name="curso_id")

    op.rename_table("memoriatesis", "tesis")
    op.rename_table("titulogrado", "formacion")
    op.rename_table("docencia", "dictacion")
    op.rename_table("asignatura", "curso")

    op.create_index("ix_proyecto_instrumento", "proyecto", ["instrumento"], unique=False)
    op.create_index("ix_formacion_academico_id", "formacion", ["academico_id"], unique=False)
    op.create_index("ix_dictacion_curso_id", "dictacion", ["curso_id"], unique=False)
    op.create_index("ix_dictacion_academico_id", "dictacion", ["academico_id"], unique=False)
