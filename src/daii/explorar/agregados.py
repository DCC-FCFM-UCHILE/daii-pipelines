"""Resúmenes por tipo y capa: producción en el tiempo, cobertura por fuente, calidad de campos y filas por capa."""

import altair as alt
import polars as pl
import streamlit as st

from daii.explorar import datos, ui

COMPARTIDAS = {"publicacion", "proyecto", "tesis", "producto"}
AZUL = "#324366"  # azul FCFM: serie única (DESIGN.md)
SECUENCIAL = ["#eef0f5", "#17203e"]


def _produccion(df: pl.DataFrame, tipo: str, nombres: dict[str, str]) -> None:
    columna = datos.TIPOS[tipo][2]
    st.subheader("Producción en el tiempo")
    if not columna or columna not in df.columns:
        st.caption("Este tipo de dato no registra año en esta capa, así que no hay gráfico en el tiempo.")
        return
    personas = st.multiselect(
        "Académicos",
        sorted(nombres, key=lambda s: nombres[s]),
        format_func=lambda s: nombres[s],
        placeholder="Todos",
        key="prod_personas",
    )
    if personas:
        df = df.filter(pl.col("persona").is_in(personas))
    # en gold una entidad compartida aparece una vez por académico: contar entidades distintas, no filas
    # solo las entidades compartidas entre académicos se cuentan una vez (métricas o dictaciones no se fusionan)
    clave = [c for c in ("titulo", "nombre") if c in df.columns][:1] if tipo in COMPARTIDAS else []
    if not clave:
        df = df.with_row_index("_fila")
        clave = ["_fila"]
    por_anio = (
        df.filter(pl.col(columna).is_not_null())
        .unique([columna, *clave])
        .group_by(columna)
        .len("cantidad")
        .rename({columna: "año"})
        .sort("año")
    )
    sin_anio = df.filter(pl.col(columna).is_null()).height
    if por_anio.is_empty():
        st.caption("Ninguna fila trae año, así que no hay gráfico en el tiempo.")
        return
    chart = (
        alt.Chart(por_anio)  # ty: ignore[missing-attribute]  # Altair tipa mal sus mark_*
        .mark_bar(color=AZUL, cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
        .encode(
            x=alt.X("año:O", title="Año", axis=alt.Axis(labelAngle=0, labelOverlap="greedy")),
            y=alt.Y("cantidad:Q", title=f"Cantidad de {datos.TIPOS[tipo][0].lower()}"),
            tooltip=[alt.Tooltip("año:O", title="Año"), alt.Tooltip("cantidad:Q", title="Cantidad")],
        )
        .properties(height=280)
    )
    st.altair_chart(chart, width="stretch")
    total = f"{por_anio['cantidad'].sum():,}".replace(",", ".")
    st.caption(
        f"{total} {datos.TIPOS[tipo][0].lower()} entre {por_anio['año'].min()} y {por_anio['año'].max()}."
        + (" Lo compartido por varios académicos se cuenta una vez." if tipo in COMPARTIDAS else "")
    )
    if sin_anio:
        st.caption(f"{ui.plural(sin_anio, 'fila sin año no aparece', 'filas sin año no aparecen')} en el gráfico.")


def _heatmap(df: pl.DataFrame, x: str, y: str, valor: str, titulo: str, formato: str = "d"):
    return (
        alt.Chart(df)  # ty: ignore[missing-attribute]  # Altair tipa mal sus mark_*
        .mark_rect(stroke="white", strokeWidth=2)
        .encode(
            # sin ocultar ni truncar etiquetas: cada fila y columna es una persona, fuente o campo concreto
            x=alt.X(
                f"{x}:N", title=None, axis=alt.Axis(labelAngle=-40, orient="top", labelOverlap=False, labelLimit=200)
            ),
            y=alt.Y(f"{y}:N", title=None, axis=alt.Axis(labelOverlap=False, labelLimit=260)),
            color=alt.Color(f"{valor}:Q", title=titulo, scale=alt.Scale(range=SECUENCIAL)),
            tooltip=[
                alt.Tooltip(f"{y}:N"),
                alt.Tooltip(f"{x}:N"),
                alt.Tooltip(f"{valor}:Q", title=titulo, format=formato),
            ],
        )
        .properties(height=alt.Step(22))
    )


def _cobertura(df: pl.DataFrame, nombres: dict[str, str]) -> None:
    st.subheader("Cobertura por fuente")
    if "fuente" not in df.columns or df["fuente"].is_null().all():
        st.caption("Esta capa no registra la fuente de este tipo.")
        return
    st.caption(
        "Filas por académico y fuente. Una celda vacía significa que esa fuente no aportó nada para esa persona. "
        "Los sitios personales (un spider por persona) van juntos en «Sitio personal»."
    )
    conteo = (
        df.filter(pl.col("fuente").is_not_null())
        .with_columns(
            fuente=pl.when(pl.col("fuente").str.starts_with("sitio_"))
            .then(pl.lit("Sitio personal"))
            .otherwise(pl.col("fuente").replace(datos.catalogo("itembronze.spider")))
        )
        .group_by("persona", "fuente")
        .len("filas")
        .with_columns(académico=pl.col("persona").replace_strict(nombres, default=pl.col("persona")))
    )
    st.altair_chart(_heatmap(conteo, "fuente", "académico", "filas", "Filas"), width="stretch")


def _calidad(df: pl.DataFrame) -> None:
    st.subheader("Calidad de campos")
    largo = datos.nulos(df)
    if largo.is_empty():
        st.caption("Sin campos para evaluar.")
        return
    st.caption(
        "Porcentaje de filas sin valor en cada campo, por fuente. Una celda oscura (casi 100 % vacío) suele indicar "
        "que el spider de esa fuente no extrae ese campo."
    )
    largo = largo.with_columns(
        fuente=pl.format("{} ({})", pl.col("fuente").replace(datos.catalogo("itembronze.spider")), "filas"),
        campo=pl.col("campo").map_elements(ui.etiqueta, return_dtype=pl.String),
    )
    st.altair_chart(_heatmap(largo, "campo", "fuente", "pct_nulos", "% vacío", ".0f"), width="stretch")


def _filas_por_capa(tipo: str) -> None:
    st.subheader("Filas por capa")
    st.caption(
        "Bronze suma lo que reporta cada fuente, con repeticiones. Silver quita los duplicados dentro de cada "
        "académico. Gold cuenta una fila por cada par académico–dato; puede ser menor que silver cuando se unen "
        "registros de distintos académicos."
    )
    todo = datos.embudo()
    actual = todo.filter(pl.col("tipo") == datos.TIPOS[tipo][0])
    chart = (
        alt.Chart(actual)  # ty: ignore[missing-attribute]  # Altair tipa mal sus mark_*
        .mark_bar(color=AZUL, cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
        .encode(
            y=alt.Y("capa:N", sort=list(datos.CAPAS), title=None),
            x=alt.X("filas:Q", title="Filas"),
            tooltip=["capa", "filas"],
        )
        .properties(height=alt.Step(36))
    )
    st.altair_chart(chart, width="stretch")
    with st.expander("Ver todos los tipos"):
        ancho = todo.pivot("capa", index="tipo", values="filas").with_columns(
            pl.when(pl.col("bronze") > 0)
            .then((100 - pl.col("silver") / pl.col("bronze") * 100).round(1))
            .alias("% de duplicados quitados en silver")
        )
        ui.tabla(ancho, key="embudo_todo")


def pagina() -> None:
    st.title("Resúmenes")
    pipeline = st.session_state.get("modo") == "Pipeline"
    if datos.gold_sql("SELECT 1 FROM academico LIMIT 1").is_empty():
        ui.sin_gold()
        return
    st.caption(
        "Cifras globales de los datos publicados, por tipo de dato."
        + (" Puedes cambiar de capa para ver cada etapa del pipeline." if pipeline else "")
    )
    etiquetas = {t: v[0] for t, v in datos.TIPOS.items()}
    izquierda, derecha = st.columns([2, 3], vertical_alignment="bottom")
    tipo = izquierda.selectbox("Tipo de dato", list(etiquetas), format_func=lambda t: etiquetas[t], key="agr_tipo")
    capa = "gold"
    if pipeline:
        capa = derecha.segmented_control(
            "Capa",
            list(datos.CAPAS),
            default="gold",
            required=True,
            key="agr_capa",
            help="Gold: lo publicado. Silver: normalizado. Bronze: tal como lo dijo cada fuente.",
        )
    df = datos.capa(capa, tipo)
    if df.is_empty():
        st.info(
            f"No hay filas de {etiquetas[tipo].lower()} en {capa}."
            + (" Prueba con otra capa o con otro tipo de dato." if pipeline else " Prueba con otro tipo de dato."),
            icon=":material/info:",
        )
        return
    nombres = datos.nombres()
    _produccion(df, tipo, nombres)
    if pipeline:
        por_fuente = datos.con_fuente(df)  # una fila por fuente que reporta cada dato
        _cobertura(por_fuente, nombres)
        _calidad(por_fuente)
        _filas_por_capa(tipo)
