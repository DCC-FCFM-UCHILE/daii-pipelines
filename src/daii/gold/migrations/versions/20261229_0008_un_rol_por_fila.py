"""un rol por fila en participacionproyecto, y en evidencia lo que dijo cada página

El rol pasa a la clave: una persona puede tener varios en un proyecto. Una clave no se puede cambiar en SQLite, así que
se crea la tabla nueva, se copian las filas y se reemplaza. Los textos no se interpretan aquí (eso lo hace silver): la
fila queda con el código `otro` y el texto pasa a `evidencia.valor`.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-29 12:40:00
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TEXTO = sqlmodel.sql.sqltypes.AutoString


def _filas() -> list[tuple[str, str, str | None]]:
    consulta = (
        "SELECT proyecto_id, academico_id, rol FROM participacionproyecto ORDER BY proyecto_id, academico_id, rol"
    )
    return [(proyecto, academico, rol) for proyecto, academico, rol in op.get_bind().execute(sa.text(consulta))]


def _reemplazar(filas: list[dict], *, rol_en_clave: bool) -> None:
    """Cambia `participacionproyecto` por una tabla con la otra clave y con estas filas."""
    clave = ["proyecto_id", "academico_id", *(["rol"] if rol_en_clave else [])]
    nueva = op.create_table(
        "participacion_nueva",
        sa.Column("proyecto_id", TEXTO(), nullable=False),
        sa.Column("academico_id", TEXTO(), nullable=False),
        sa.Column("rol", TEXTO(), nullable=not rol_en_clave),
        sa.ForeignKeyConstraint(["academico_id"], ["academico.id"]),
        sa.ForeignKeyConstraint(["proyecto_id"], ["proyecto.id"]),
        sa.PrimaryKeyConstraint(*clave),
    )
    op.bulk_insert(nueva, filas)
    op.drop_table("participacionproyecto")
    op.rename_table("participacion_nueva", "participacionproyecto")


def _fila(*clave: str) -> str:
    """La clave como la escribe `evidencia.fila_id`: '["1230456","slug"]'."""
    return json.dumps(clave, ensure_ascii=False, separators=(",", ":"))


def _evidencia(cambio: str, **datos: str | None) -> None:
    """Actualiza la evidencia de una fila: la encuentra por la clave, así que si la clave cambia hay que moverla."""
    donde = " WHERE tabla = 'participacionproyecto' AND fila_id = :antes"
    op.get_bind().execute(sa.text(f"UPDATE evidencia SET {cambio}{donde}"), datos)


def upgrade() -> None:
    op.add_column("evidencia", sa.Column("valor", TEXTO(), nullable=True))
    nuevas = []
    for proyecto, academico, texto in _filas():
        rol = "sin_informar" if texto is None else "otro"
        nuevas.append({"proyecto_id": proyecto, "academico_id": academico, "rol": rol})
        antes, despues = _fila(proyecto, academico), _fila(proyecto, academico, rol)
        _evidencia(
            "fila_id = :despues, valor = CASE campo WHEN 'rol' THEN :texto END",
            antes=antes,
            despues=despues,
            texto=texto,
        )
    _reemplazar(nuevas, rol_en_clave=True)


def downgrade() -> None:
    # vuelve a una fila por persona: si tenía varios roles, conserva el texto de uno
    dichos = "SELECT fila_id, MIN(valor) FROM evidencia WHERE tabla = 'participacionproyecto' GROUP BY fila_id"
    textos = {fila: texto for fila, texto in op.get_bind().execute(sa.text(dichos))}
    anteriores: dict[tuple[str, str], str | None] = {}
    for proyecto, academico, rol in _filas():
        antes = _fila(proyecto, academico, str(rol))
        anteriores[proyecto, academico] = anteriores.get((proyecto, academico)) or textos.get(antes)
        _evidencia("fila_id = :despues", antes=antes, despues=_fila(proyecto, academico))
    _reemplazar(
        [{"proyecto_id": p, "academico_id": a, "rol": texto} for (p, a), texto in anteriores.items()],
        rol_en_clave=False,
    )
    op.drop_column("evidencia", "valor")
