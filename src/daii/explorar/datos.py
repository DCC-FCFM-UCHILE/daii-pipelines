"""Lectura de las tres capas para el explorador. Solo lee: nunca escribe en data/.

Cada loader cacheado recibe la firma (ruta, mtime) de lo que lee: si el pipeline publica de nuevo, el caché se invalida
solo y la app no muestra datos viejos.
"""

import json
import sqlite3
from pathlib import Path

import polars as pl
import streamlit as st

from daii.bronze.items import MODELOS
from daii.config import BRONZE, GOLD_DB, SILVER, academicos, catalogos
from daii.gold.load import run_manifest
from daii.log import NIVELES, logs_db
from daii.quality.checks import runs
from daii.versions import VERSIONS


def fuentes(tabla: str, *pk: str) -> str:
    """Spiders que respaldan la fila (lista JSON ordenada), desde la evidencia de gold. `pk` en el orden de la PK."""
    return (
        "(SELECT json_group_array(DISTINCT i.spider ORDER BY i.spider) FROM evidencia e"
        f" JOIN itembronze i ON i.id = e.item_id WHERE e.tabla = '{tabla}' AND e.campo = ''"
        f" AND e.fila_id = json_array({', '.join(pk)})) AS fuentes"
    )


def nombre(campo: str, expr: str) -> str:
    """SQL: nombre legible del código `expr` según el catálogo de gold (config/catalogos.yaml), o el código."""
    alias = expr.split(".")[-1]
    return f"COALESCE((SELECT nombre FROM catalogo WHERE campo = '{campo}' AND codigo = {expr}), {expr}) AS {alias}"


def _de_la_pareja(campos: str, joins: str = "") -> str:
    """Subconsulta sobre las filas de `participacionproyecto` (una por rol) de la persona y el proyecto de `pp`."""
    return (
        f"(SELECT {campos} FROM participacionproyecto r {joins}"
        " WHERE r.proyecto_id = pp.proyecto_id AND r.academico_id = pp.academico_id)"
    )


def _dicho(texto: str) -> str:
    """Lo que dijeron las páginas sobre el rol de la fila `r`, sin repetir. `e` es la evidencia; `i`, su ítem."""
    return (
        f"(SELECT group_concat(dicho, '; ') FROM (SELECT DISTINCT {texto} AS dicho FROM evidencia e"
        " JOIN itembronze i ON i.id = e.item_id WHERE e.tabla = 'participacionproyecto' AND e.campo = 'rol'"
        " AND e.fila_id = json_array(r.proyecto_id, r.academico_id, r.rol) ORDER BY dicho))"
    )


# Primero quien está a cargo: el orden de config/catalogos.yaml. `instr` da la posición del código en esa lista.
_ORDEN = f"instr(',{','.join(catalogos()['participacionproyecto.rol'])},', ',' || r.rol || ',')"
# Un proyecto se muestra una vez por persona, con todos sus roles. «Otro» no dice nada: se muestra el texto original.
ROLES_PROYECTO = _de_la_pareja(
    f"group_concat(CASE r.rol WHEN 'sin_informar' THEN NULL WHEN 'otro' THEN {_dicho('e.valor')}"
    f" ELSE COALESCE(c.nombre, r.rol) END, '; ' ORDER BY {_ORDEN})",
    "LEFT JOIN catalogo c ON c.campo = 'participacionproyecto.rol' AND c.codigo = r.rol",
)
# Qué escribió cada página: deja ver cuándo el código no es igual al texto («Asociado» → principal)
_FUENTE = "COALESCE((SELECT nombre FROM catalogo WHERE campo = 'itembronze.spider' AND codigo = i.spider), i.spider)"
ROL_POR_FUENTE = _de_la_pareja(f"group_concat({_dicho(_FUENTE + " || ': ' || e.valor")}, '; ' ORDER BY {_ORDEN})")
FUENTES_PROYECTO = _de_la_pareja(
    "json_group_array(DISTINCT i.spider ORDER BY i.spider)",
    # CROSS JOIN: SQLite respeta el orden escrito. Si no, recorre toda la evidencia por cada proyecto (3 s con 2.400)
    "CROSS JOIN evidencia e ON e.tabla = 'participacionproyecto' AND e.campo = ''"
    " AND e.fila_id = json_array(r.proyecto_id, r.academico_id, r.rol) JOIN itembronze i ON i.id = e.item_id",
)

# tipo (nombre en bronze/silver) → (etiqueta, SQL gold con una fila por académico, columna de año)
TIPOS: dict[str, tuple[str, str, str | None]] = {
    "publicacion": (
        "Publicaciones",
        f"SELECT pa.academico_id, p.titulo, p.anio, {nombre('publicacion.tipo', 'p.tipo')}, p.venue, p.doi, p.url,"
        " p.citas, pa.confianza, "
        + fuentes("publicacionacademico", "pa.publicacion_id", "pa.academico_id")
        + " FROM publicacionacademico pa JOIN publicacion p ON p.id = pa.publicacion_id",
        "anio",
    ),
    "proyecto": (
        "Proyectos",
        f"SELECT pp.academico_id, p.titulo, p.codigo, {nombre('proyecto.programa', 'p.programa')},"
        f" {nombre('proyecto.instrumento', 'p.instrumento')}, p.anio_concurso,"
        f" {ROLES_PROYECTO} AS rol, p.anio_inicio, p.anio_fin, p.monto, {ROL_POR_FUENTE} AS rol_por_fuente,"
        f" {FUENTES_PROYECTO} AS fuentes"
        " FROM (SELECT DISTINCT proyecto_id, academico_id FROM participacionproyecto) pp"
        " JOIN proyecto p ON p.id = pp.proyecto_id",
        "anio_inicio",
    ),
    "tesis": (
        "Memorias y tesis",
        "SELECT d.academico_id, t.titulo, t.estudiante, t.nivel, t.anio, t.programa, "
        + nombre("direcciontesis.rol", "d.rol")
        + ", t.url, "
        + fuentes("direcciontesis", "d.memoria_tesis_id", "d.academico_id")
        + " FROM direcciontesis d JOIN memoriatesis t ON t.id = d.memoria_tesis_id",
        "anio",
    ),
    "dictacion": (
        "Docencia",
        "SELECT d.academico_id, c.codigo, c.nombre, d.anio, d.periodo, d.rol, d.institucion, "
        + fuentes("docencia", "d.id")
        + " FROM docencia d JOIN asignatura c ON c.id = d.asignatura_id",
        "anio",
    ),
    "actividad": (
        "Actividades",
        f"SELECT academico_id, {nombre('actividad.tipo', 'actividad.tipo')}, titulo, evento, fecha, rol, descripcion,"
        " url, " + fuentes("actividad", "actividad.id") + " FROM actividad",
        None,
    ),
    "producto": (
        "Productos",
        "SELECT pa.academico_id, p.nombre, p.tipo, pa.rol, p.descripcion, p.url, "
        + fuentes("productoacademico", "pa.producto_id", "pa.academico_id")
        + " FROM productoacademico pa JOIN producto p ON p.id = pa.producto_id",
        None,
    ),
    "distincion": (
        "Distinciones",
        "SELECT academico_id, nombre, otorgante, anio, " + fuentes("distincion", "distincion.id") + " FROM distincion",
        "anio",
    ),
    "formacion": (
        "Títulos y grados",
        f"SELECT academico_id, {nombre('titulogrado.nivel', 'titulogrado.nivel')}, grado, institucion, anio,"
        " titulo_tesis, " + fuentes("titulogrado", "titulogrado.id") + " FROM titulogrado",
        "anio",
    ),
    "afiliacion": (
        "Afiliaciones",
        "SELECT academico_id, organizacion, rol, desde, hasta, url_organizacion, "
        + fuentes("afiliacion", "afiliacion.id")
        + " FROM afiliacion",
        None,
    ),
    "area": ("Áreas", "SELECT academico_id, nombre, " + fuentes("area", "area.id") + " FROM area", None),
    "metrica": (
        "Métricas",
        f"SELECT academico_id, {nombre('metrica.plataforma', 'metrica.plataforma')},"
        f" {nombre('metrica.nombre', 'metrica.nombre')}, valor, anio, "
        + fuentes("metrica", "metrica.id")
        + " FROM metrica",
        "anio",
    ),
    "perfil": (
        "Perfiles",
        f"SELECT academico_id, {nombre('perfilexterno.plataforma', 'perfilexterno.plataforma')}, url, identificador, "
        + fuentes("perfilexterno", "perfilexterno.id")
        + " FROM perfilexterno",
        None,
    ),
    "link": (
        "Links",
        "SELECT academico_id, url_origen, url_destino, texto, seguido, "
        + fuentes("linkdescubierto", "linkdescubierto.id")
        + " FROM linkdescubierto",
        None,
    ),
    "pagina": (
        "Páginas",
        "SELECT academico_id, url, titulo, "
        + fuentes("paginarelacionada", "paginarelacionada.id")
        + " FROM paginarelacionada",
        None,
    ),
}
CAPAS = ("bronze", "silver", "gold")
# campos de cada tipo según el contrato bronze: un campo que ninguna fuente llena se ve (100% vacío), no se pierde
CAMPOS_BRONZE = {tipo: list(m.model_fields) for tipo, m in MODELOS.items()}


def _firma(path: Path) -> tuple[str, float]:
    return str(path), path.stat().st_mtime if path.exists() else 0.0


def _ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def nombres() -> dict[str, str]:
    return {a["slug"]: a["nombre"] for a in academicos()}


# --- gold ---------------------------------------------------------------------------------------------------------


@st.cache_data(show_spinner=False)
def _sql(sql: str, firma: tuple[str, float]) -> pl.DataFrame:
    with _ro(Path(firma[0])) as db:
        return pl.read_database(sql, db, infer_schema_length=None)


def gold_sql(sql: str) -> pl.DataFrame:
    """Consulta a la SQLite publicada; DataFrame vacío si todavía no hay gold."""
    return _sql(sql, _firma(GOLD_DB)) if GOLD_DB.exists() else pl.DataFrame()


def gold(tipo: str) -> pl.DataFrame:
    return gold_sql(TIPOS[tipo][1])


def catalogo(campo: str) -> dict[str, str]:
    """Código → nombre legible de un campo (tabla `catalogo` de gold); vacío si todavía no hay gold."""
    return dict(gold_sql(f"SELECT codigo, nombre FROM catalogo WHERE campo = '{campo}'").iter_rows())


def release() -> dict | None:
    """Versión publicada en gold y su manifiesto (si la versión sigue en data/versions)."""
    tablas = gold_sql("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'datarelease'")
    rows = gold_sql("SELECT build_id, published_at FROM datarelease") if not tablas.is_empty() else tablas
    if rows.is_empty():  # gold previo al versionado, o sin publicar
        return None
    row = rows.row(0, named=True)
    manifest = VERSIONS / row["build_id"] / "manifest.json"
    return {**row, "manifest": json.loads(manifest.read_text()) if manifest.exists() else None}


# --- silver -------------------------------------------------------------------------------------------------------


def silver_dir() -> Path:
    """Silver del build publicado; sin release (instalaciones previas al versionado) cae a data/silver."""
    published = release()
    directory = VERSIONS / published["build_id"] / "silver" if published else None
    return directory if directory and directory.is_dir() else SILVER


@st.cache_data(show_spinner=False)
def _parquet(firma: tuple[str, float]) -> pl.DataFrame:
    return pl.read_parquet(firma[0])


def silver(tipo: str) -> pl.DataFrame:
    f = silver_dir() / f"{tipo}.parquet"
    return _parquet(_firma(f)) if f.exists() else pl.DataFrame()


# --- bronze -------------------------------------------------------------------------------------------------------


@st.cache_data(show_spinner=False)
def _bronze(firmas: tuple[tuple[str, float], ...]) -> dict[str, pl.DataFrame]:
    frames = []
    for f, _ in firmas:  # item_id = "<spider>/<run_id>#<línea>", igual que silver.load_bronze
        run = Path(f).parent
        df = pl.read_ndjson(f, infer_schema_length=None).with_row_index("n", offset=1)
        frames.append(df.select(pl.format(f"{run.parent.name}/{run.name}#{{}}", "n").alias("item_id"), pl.exclude("n")))
    if not frames:
        return {}
    todo = pl.concat(frames, how="diagonal_relaxed")
    return {
        tipo: df.select([c for c in df.columns if c in CAMPOS_BRONZE.get(tipo, df.columns) or c == "item_id"])
        for (tipo,), df in todo.partition_by("tipo", as_dict=True).items()
    }


def bronze_runs() -> list[dict]:
    """Estado por spider (`gold.load.run_manifest`): último run evaluado y el run que alimenta silver."""
    return run_manifest() if BRONZE.exists() else []


def bronze(tipo: str, *, run_ids: dict[str, str] | None = None) -> pl.DataFrame:
    """Ítems bronze de un tipo, del run en uso de cada spider (o del run indicado por spider)."""
    elegidos = run_ids or {r["spider"]: r["run_en_uso"] for r in bronze_runs() if r["run_en_uso"]}
    files = [BRONZE / spider / run / "items.jsonl" for spider, run in sorted(elegidos.items())]
    return _bronze(tuple(_firma(f) for f in files if f.is_file())).get(tipo, pl.DataFrame())


# --- trazabilidad y agregados -------------------------------------------------------------------------------------


def con_fuente(df: pl.DataFrame) -> pl.DataFrame:
    """Columna `fuente` = spider. Silver de publicaciones ya fusionó fuentes: una fila por fuente que la reporta."""
    if df.is_empty():
        return df
    if "spider" in df.columns:
        return df.with_columns(fuente=pl.col("spider"))
    if "fuentes" in df.columns:
        fuentes = pl.col("fuentes")
        if df.schema["fuentes"] == pl.String:  # gold guarda la lista como JSON
            fuentes = fuentes.str.json_decode(pl.List(pl.String))
        return df.with_columns(fuente=fuentes).explode("fuente")
    if "fuente" in df.columns:
        return df
    return df.with_columns(fuente=pl.lit(None, pl.String))


def con_persona(df: pl.DataFrame) -> pl.DataFrame:
    return df.rename({"academico_id": "persona"}) if "academico_id" in df.columns else df


def capa(nombre: str, tipo: str) -> pl.DataFrame:
    """Filas de un tipo en una capa, con la columna común `persona` (una fila por fila real de la capa)."""
    return con_persona({"bronze": bronze, "silver": silver, "gold": gold}[nombre](tipo))


def origen(fila: dict, tipo: str) -> pl.DataFrame:
    """Ítems bronze que fusiona una fila silver (`item_ids`), si siguen en el run en uso."""
    df = bronze(tipo)
    if df.is_empty() or not fila.get("item_ids"):
        return df.clear()
    return df.filter(pl.col("item_id").is_in(list(fila["item_ids"])))


def embudo() -> pl.DataFrame:
    """Filas por tipo y capa (por académico: gold cuenta las tablas puente, no las entidades deduplicadas)."""
    lectores = {"bronze": bronze, "silver": silver, "gold": gold}
    return pl.DataFrame(
        [{"tipo": TIPOS[t][0], "capa": c, "filas": lectores[c](t).height} for t in TIPOS for c in CAPAS],
        schema={"tipo": pl.String, "capa": pl.String, "filas": pl.Int64},
    )


def nulos(df: pl.DataFrame) -> pl.DataFrame:
    """% de nulos (o texto vacío) por campo y fuente, en formato largo para el heatmap."""
    tecnicas = {
        "persona",
        "url",
        "spider",
        "run_id",
        "scraped_at",
        "tipo",
        "fuente",
        "fuentes",
        "rol_por_fuente",
        "academico_id",
        "observacion_id",
    }
    campos = [c for c in df.columns if c not in tecnicas]
    if df.is_empty() or not campos:
        return pl.DataFrame(
            schema={"fuente": pl.String, "campo": pl.String, "pct_nulos": pl.Float64, "filas": pl.Int64}
        )

    def vacio(c: str) -> pl.Expr:
        col = pl.col(c)
        return (col.is_null() | (col.str.strip_chars() == "")) if df.schema[c] == pl.String else col.is_null()

    return (
        df.group_by("fuente")
        .agg(pl.len().alias("filas"), *[(vacio(c).mean() * 100).alias(c) for c in campos])
        .unpivot(index=["fuente", "filas"], variable_name="campo", value_name="pct_nulos")
        .sort("fuente", "campo")
    )


# --- runs, versiones y logs ---------------------------------------------------------------------------------------


def historial(spider: str) -> pl.DataFrame:
    """Runs de un spider (más reciente primero) con estado, problemas y conteos de quality.json."""
    filas = []
    for run in runs(spider):
        q = run / "quality.json"
        data = json.loads(q.read_text()) if q.exists() else {}
        filas.append(
            {
                "run_id": run.name,
                "estado": data.get("status", "sin_evaluar"),
                "problemas": data.get("problems", []),
                "conteos": data.get("counts", {}),
            }
        )
    return pl.DataFrame(filas, schema_overrides={"problemas": pl.Object, "conteos": pl.Object})


def logs(
    *,
    nivel: str = "INFO",
    spider: str | None = None,
    run_id: str | None = None,
    persona: str | None = None,
    evento: str | None = None,
    desde: str | None = None,
    limite: int = 2000,
) -> pl.DataFrame:
    """Registros de logs.sqlite (más reciente primero), con los mismos filtros que `daii logs` más persona y evento."""
    db = logs_db()
    if not db.exists():
        return pl.DataFrame()
    niveles = NIVELES[NIVELES.index(nivel) :]
    where, params = [f"nivel IN ({', '.join('?' * len(niveles))})"], list(niveles)
    for col, value, op in (
        ("spider", spider, "="),
        ("run_id", run_id, "="),
        ("persona", persona, "="),
        ("evento", evento, "="),
        ("ts", desde, ">="),
    ):
        if value:
            where.append(f"{col} {op} ?")
            params.append(value)
    sql = f"SELECT * FROM log WHERE {' AND '.join(where)} ORDER BY ts DESC LIMIT {int(limite)}"
    with _ro(db) as conn:
        return pl.read_database(sql, conn, execute_options={"parameters": params}, infer_schema_length=None)


def valores_log(columna: str) -> list[str]:
    """Valores distintos de una columna de logs.sqlite, para poblar filtros."""
    if columna not in ("spider", "evento", "persona", "run_id") or not logs_db().exists():
        return []
    with _ro(logs_db()) as conn:
        rows = conn.execute(f"SELECT DISTINCT {columna} FROM log WHERE {columna} IS NOT NULL ORDER BY 1").fetchall()
    return [r[0] for r in rows]
