"""Auditoría del deduplicador: qué registros unió cada heurística de silver/dedup.py (tabla `fusion` de gold)."""

import polars as pl
import streamlit as st

from daii.explorar import datos, ui
from daii.silver.dedup import TEXTO

# tabla gold → (tipo bronze, campos que identifican el registro para mostrarlo)
REGISTRO = {
    "publicacion": ("publicacion", ["titulo", "anio", "doi"]),
    "proyecto": ("proyecto", ["titulo", "codigo", "anio_inicio"]),
    "memoriatesis": ("tesis", ["titulo", "estudiante", "nivel", "anio"]),
    "titulogrado": ("formacion", ["grado", "institucion", "anio"]),
    "afiliacion": ("afiliacion", ["organizacion", "rol", "desde", "hasta"]),
    "area": ("area", ["nombre"]),
    "distincion": ("distincion", ["nombre", "otorgante", "anio"]),
    "actividad": ("actividad", ["titulo", "fecha", "rol"]),
    "perfilexterno": ("perfil", ["plataforma", "url_destino", "identificador"]),
    "docencia": ("dictacion", ["codigo_curso", "nombre_curso", "anio", "semestre", "rol"]),
    "linkdescubierto": ("link", ["url_destino", "texto"]),
    "paginarelacionada": ("pagina", ["url", "titulo"]),
}


def registro(tabla: str) -> tuple[str, list[str]]:
    """`fusion` nombra la tabla de gold (`docencia`) y `candidato_fusion` el tipo de silver (`dictacion`)."""
    return REGISTRO.get(tabla) or next((r for r in REGISTRO.values() if r[0] == tabla), (tabla, []))


SQL = (
    "SELECT f.tabla, "
    + datos.nombre("fusion.regla", "f.regla")
    + ", f.similitud, ia.persona, f.item_a, ia.spider AS fuente_a, f.item_b, ib.spider AS fuente_b, f.fila_id"
    " FROM fusion f JOIN itembronze ia ON ia.id = f.item_a JOIN itembronze ib ON ib.id = f.item_b"
)


def _textos(tabla: str, ids: list[str], solo_principal: bool = False) -> dict[str, str]:
    """item_id → los campos que identifican el registro, tal como los trajo la fuente.

    `solo_principal`: solo el texto con que config/fusiones_revisadas.yaml identifica el registro (dedup.TEXTO).
    """
    tipo, campos = registro(tabla)
    if solo_principal:
        campos = [TEXTO[tipo]] if tipo in TEXTO else []
    # el run del que salió cada ítem ("<spider>/<run_id>#<n>"; gold usa un run por spider), no el último en uso
    runs = {i.split("/")[0]: i.split("/")[1].split("#")[0] for i in ids}
    df = datos.bronze(tipo, run_ids=runs)
    if df.is_empty():
        return {}
    df = df.filter(pl.col("item_id").is_in(ids))
    partes = [pl.col(c).cast(pl.String) for c in campos if c in df.columns]
    if not partes:
        return {}
    texto = pl.concat_str(partes, separator=" · ", ignore_nulls=True)
    return dict(df.select("item_id", texto.alias("t")).iter_rows())


SQL_CANDIDATOS = (
    "SELECT c.tabla, c.similitud, c.diferencia, ia.persona, c.item_a, ia.spider AS fuente_a, c.item_b,"
    " ib.spider AS fuente_b FROM candidato_fusion c"
    " JOIN itembronze ia ON ia.id = c.item_a JOIN itembronze ib ON ib.id = c.item_b"
)


def _existe(tabla: str) -> bool:
    return not datos.gold_sql(f"SELECT name FROM sqlite_master WHERE type = 'table' AND name = '{tabla}'").is_empty()


def _consulta(tabla: str, sql: str) -> pl.DataFrame:
    return datos.gold_sql(sql) if _existe(tabla) else pl.DataFrame()


def _nombre_tabla(tabla: str) -> str:
    """`perfilexterno` → `Perfiles`: el nombre que ya usa el resto de la app para ese tipo de dato."""
    tipo = registro(tabla)[0]
    return datos.TIPOS[tipo][0] if tipo in datos.TIPOS else tabla


AYUDAS = {
    "similitud": "De 0 a 1: 1 es idéntico. Los casos más dudosos son los de menor similitud.",
    "diferencia": "Palabras con contenido que un texto trae y el otro no.",
    "registro_a": "Lo que trajo la primera fuente, tal como lo escribió.",
    "registro_b": "Lo que trajo la segunda fuente, tal como lo escribió.",
    "texto_a": "Cópialo como `a` en `config/fusiones_revisadas.yaml`.",
    "texto_b": "Cópialo como `b` en `config/fusiones_revisadas.yaml`.",
    "item_a": "Ítem de bronze: `<spider>/<run>#<línea>`.",
    "item_b": "Ítem de bronze: `<spider>/<run>#<línea>`.",
}


def fusiones() -> pl.DataFrame:
    return _consulta("fusion", SQL)


def candidatos() -> pl.DataFrame:
    return _consulta("candidato_fusion", SQL_CANDIDATOS)


def _con_registros(vista: pl.DataFrame, tabla: str) -> pl.DataFrame:
    """Agrega lo que trajo cada fuente (registro_a/b) y el nombre legible de la fuente."""
    ids = vista["item_a"].to_list() + vista["item_b"].to_list()
    textos, principal = _textos(tabla, ids), _textos(tabla, ids, solo_principal=True)
    legibles = datos.catalogo("itembronze.spider")
    return vista.with_columns(
        registro_a=pl.col("item_a").replace_strict(textos, default=None),
        registro_b=pl.col("item_b").replace_strict(textos, default=None),
        # lo que se copia a config/fusiones_revisadas.yaml (a/b)
        texto_a=pl.col("item_a").replace_strict(principal, default=None),
        texto_b=pl.col("item_b").replace_strict(principal, default=None),
        fuente_a=pl.col("fuente_a").replace(legibles),
        fuente_b=pl.col("fuente_b").replace(legibles),
    ).sort("similitud", nulls_last=True)  # los difusos más dudosos primero


def pagina() -> None:
    st.title("Fusiones")
    st.caption(
        "El deduplicador junta en una sola fila los registros que son el mismo dato escrito distinto por varias "
        "fuentes. Aquí puedes auditar lo que unió y lo que dejó por decidir."
    )
    t_fus, t_cand = st.tabs(["Fusiones hechas", "Candidatos por decidir"])
    with t_fus:
        _fusiones()
    with t_cand:
        _candidatos()


def _candidatos() -> None:
    st.caption(
        "Pares de registros que el deduplicador no unió, porque uno trae palabras con contenido que el otro no "
        "(columna Diferencia). Pueden ser el mismo registro mal escrito o dos registros distintos. "
        "Siguen siendo dos filas hasta que alguien decida."
    )
    st.caption(
        "Para decidir, agrega el par a `config/fusiones_revisadas.yaml` como `fusionar` o `separar`, copiando "
        "Texto A y Texto B como `a` y `b`. Después corre `make silver` y `make gold`."
    )
    df = candidatos()
    if df.is_empty():
        if not datos.GOLD_DB.exists():
            ui.sin_gold()
        elif not _existe("candidato_fusion"):
            st.info(
                "La versión publicada es anterior al registro de candidatos. Se crea al publicar de nuevo: "
                "`make silver` y luego `make gold`.",
                icon=":material/history:",
            )
        else:
            st.info("No hay candidatos por decidir.", icon=":material/task_alt:")
        return
    for tabla in sorted(df["tabla"].unique()):
        vista = _con_registros(df.filter(pl.col("tabla") == tabla), tabla)
        st.subheader(f"{_nombre_tabla(tabla)} ({vista.height})")
        ui.tabla(
            vista.select(
                "persona",
                "similitud",
                "diferencia",
                "registro_a",
                "fuente_a",
                "registro_b",
                "fuente_b",
                "texto_a",
                "texto_b",
                "item_a",
                "item_b",
            ),
            key=f"candidatos_{tabla}",
            ayudas=AYUDAS,
        )


def _fusiones() -> None:
    st.caption(
        "Registros que el deduplicador unió en una sola fila, y con qué regla. Las uniones por clave idéntica "
        "(mismo DOI, filas iguales) no aparecen aquí: se ven en la evidencia de cada fila."
    )
    st.caption(
        "Las reglas están en `src/daii/silver/dedup.py` y se describen en la sección «Deduplicación» del README."
    )
    df = fusiones()
    if df.is_empty():
        if not datos.GOLD_DB.exists():
            ui.sin_gold()
        elif not _existe("fusion"):
            st.info(
                "La versión publicada es anterior al registro de fusiones. Se crea al publicar de nuevo: "
                "`make silver` y luego `make gold`.",
                icon=":material/history:",
            )
        else:
            st.info("La versión publicada no tiene fusiones registradas.", icon=":material/merge:")
        return

    resumen = df.group_by("tabla", "regla").agg(
        pl.len().alias("fusiones"), pl.col("similitud").min().alias("similitud mínima")
    )
    resumen = resumen.sort("tabla", "fusiones", descending=[False, True]).with_columns(
        pl.col("tabla").map_elements(_nombre_tabla, return_dtype=pl.String)
    )
    ui.tabla(resumen, key="fusiones_resumen", altura="content")

    c1, c2 = st.columns(2)
    tablas = sorted(df["tabla"].unique())
    tabla = c1.selectbox(
        "Tipo de dato",
        tablas,
        index=tablas.index("publicacion") if "publicacion" in tablas else 0,
        format_func=_nombre_tabla,
    )
    vista = df.filter(pl.col("tabla") == tabla)
    reglas = c2.multiselect("Regla", sorted(vista["regla"].unique()), placeholder="Todas")
    if reglas:
        vista = vista.filter(pl.col("regla").is_in(reglas))

    vista = _con_registros(vista, tabla)
    st.caption(
        f"{ui.plural(vista.height, 'fusión', 'fusiones')}, de menor a mayor similitud (las más dudosas primero). "
        "«Registro» es lo que trajo cada fuente."
    )
    st.caption(
        "Para deshacer una, agrega sus dos textos (Texto A y Texto B) a `config/fusiones_revisadas.yaml` con "
        "`decision: separar` y corre `make silver` y `make gold`."
    )
    ui.tabla(
        vista.select(
            "persona",
            "regla",
            "similitud",
            "registro_a",
            "fuente_a",
            "registro_b",
            "fuente_b",
            "texto_a",
            "texto_b",
            "item_a",
            "item_b",
        ),
        key="fusiones_detalle",
        ayudas=AYUDAS,
    )
