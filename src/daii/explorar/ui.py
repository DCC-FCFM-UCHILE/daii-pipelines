"""Piezas de interfaz compartidas por las páginas del explorador (vocabulario único: ver DESIGN.md)."""

from datetime import UTC, datetime
from typing import Literal

import polars as pl
import streamlit as st

ESTADOS = {
    "ok": ("green", ":material/check_circle:"),
    "warn": ("orange", ":material/warning:"),
    "fail": ("red", ":material/error:"),
}


def plural(n: int, uno: str, varios: str) -> str:
    """`plural(1, "fila", "filas")` → `1 fila`; `plural(2, "fila", "filas")` → `2 filas`."""
    return f"{n} {uno if n == 1 else varios}"


def fecha_run(run_id: str, *, corta: bool = False) -> str:
    """`20261123T185212Z` → `23/11/2026 18:52 UTC` (o `23/11 18:52` para ejes); los run_id son timestamps UTC."""
    try:
        fecha = datetime.strptime(run_id[:15], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
        return fecha.strftime("%d/%m %H:%M" if corta else "%d/%m/%Y %H:%M UTC")
    except ValueError:
        return run_id


def fecha_iso(texto: str) -> str:
    """`2026-11-23T18:52:12+00:00` → `23/11/2026 18:52 UTC` (published_at de la versión publicada)."""
    try:
        return datetime.fromisoformat(texto).astimezone(UTC).strftime("%d/%m/%Y %H:%M UTC")
    except ValueError:
        return texto


ACENTOS = {
    "anio": "año",
    "titulo": "título",
    "codigo": "código",
    "institucion": "institución",
    "descripcion": "descripción",
    "organizacion": "organización",
    "metrica": "métrica",
    "pagina": "página",
    "publicacion": "publicación",
    "dictacion": "dictación",
    "jerarquia": "jerarquía",
    "periodo": "período",
    "url": "URL",
    "doi": "DOI",
    "id": "ID",
    "item": "ítem",
}
# nombres que no salen bien palabra por palabra
ETIQUETAS = {
    "anio_concurso": "Año del concurso",
    "anio_inicio": "Año de inicio",
    "anio_fin": "Año de término",
    "url_destino": "URL de destino",
    "url_origen": "URL de origen",
    "url_organizacion": "URL de la organización",
    "foto_url": "Foto",
    "scraped_at": "Extraído el",
    "run_id": "ID del run",
    "build_id": "ID de la versión",
    "registro_a": "Registro A",
    "registro_b": "Registro B",
    "fuente_a": "Fuente A",
    "fuente_b": "Fuente B",
    "item_a": "Ítem A",
    "item_b": "Ítem B",
    "texto_a": "Texto A",
    "texto_b": "Texto B",
    "codigo_curso": "Código de la asignatura",
    "nombre_curso": "Asignatura",
}


TECNICAS = (
    "fuente",
    "fuentes",
    "rol_por_fuente",
    "confianza",
    "spider",
    "url",
    "run_id",
    "scraped_at",
    "observacion_id",
    "item_id",
    "item_ids",
    "origen",
)


def procedencia_al_final(df: pl.DataFrame) -> pl.DataFrame:
    """En filas de contenido (publicaciones, tesis…), primero el dato y al final de dónde viene."""
    return df.select(sorted(df.columns, key=lambda c: c in TECNICAS))


def etiqueta(columna: str) -> str:
    """`anio_inicio` → `Año de inicio`: los nombres de columna del modelo, legibles."""
    if columna in ETIQUETAS:
        return ETIQUETAS[columna]
    texto = " ".join(ACENTOS.get(p, p) for p in columna.split("_"))
    return texto[:1].upper() + texto[1:]


def _config(df: pl.DataFrame, ocultas: tuple[str, ...], ayudas: dict[str, str]) -> dict:
    config: dict = dict.fromkeys(("academico_id", *ocultas))  # None oculta la columna; la persona ya está en contexto
    for c in df.columns:
        if c in config:
            continue
        ayuda = ayudas.get(c)
        if c.startswith("url") or c == "foto_url":
            config[c] = st.column_config.LinkColumn(etiqueta(c), help=ayuda)
        elif c.startswith("anio") and df.schema[c].is_integer():
            config[c] = st.column_config.NumberColumn(etiqueta(c), format="%d", help=ayuda)
        else:
            config[c] = st.column_config.Column(etiqueta(c), help=ayuda)
    return config


def tabla(
    df: pl.DataFrame,
    *,
    key: str | None = None,
    seleccion: bool = False,
    altura: int | Literal["content"] | None = None,
    ocultas: tuple[str, ...] = (),
    ayudas: dict[str, str] | None = None,
) -> dict | None:
    """Tabla a todo el ancho con links y años bien formateados; con `seleccion`, devuelve la fila elegida.

    `ayudas`: columna → texto que se ve al pasar el mouse por el encabezado."""
    config, altura_ = _config(df, ocultas, ayudas or {}), altura or "auto"
    if not seleccion:
        st.dataframe(
            df, height=altura_, hide_index=True, width="stretch", column_config=config, key=key, placeholder="—"
        )
        return None
    evento = st.dataframe(
        df,
        height=altura_,
        hide_index=True,
        width="stretch",
        column_config=config,
        key=key,
        placeholder="—",
        on_select="rerun",
        selection_mode="single-row",
    )
    filas = [i for i in evento.selection.rows if i < df.height]  # la selección sobrevive a cambios de datos
    return df.row(filas[0], named=True) if filas else None


def version(build_id: str) -> str:
    """Fecha de preparación más el inicio del id: dos versiones del mismo minuto no se confunden."""
    return f"{fecha_run(build_id)} · {build_id[:15]}"


def sin_gold() -> None:
    if st.session_state.get("modo") == "Pipeline":
        texto = (
            "Todavía no hay datos publicados. Corre `make run` (extrae y publica) o, si ya hay runs en bronze, "
            "`make silver` y luego `make gold`."
        )
    else:
        texto = "Todavía no hay datos publicados. Avisa al equipo de datos: ellos publican la primera versión."
    st.info(texto, icon=":material/database:")
