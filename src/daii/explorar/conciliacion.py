"""Cómo se resuelven las distintas fuentes de verdad. La prioridad sale de `config.NIVELES` y los spiders de
la tabla `scraperun` publicada; las reglas de identidad están escritas a mano y deben seguir a silver y gold."""

import polars as pl
import streamlit as st

from daii.config import ORDEN, nivel_fuente, prioridad_fuente
from daii.explorar import datos, ui
from daii.silver.dedup import TITULO_MIN_PALABRAS

FLUJO = """
flowchart LR
    B["Bronze: lo que dijo cada fuente<br/>(último run en estado ok<br/>de cada spider)"] --> S1
    subgraph Silver["Silver: persona por persona"]
        S1["Las filas idénticas de<br/>distintas fuentes se dejan una vez"]
        S2["Los registros escritos distinto<br/>se unen en una fila; cada campo<br/>sale de la fuente más prioritaria"]
    end
    S1 --> S2
    subgraph Gold["Gold: entre personas"]
        G1["Académico: datos de la configuración<br/>y campos de la fuente más prioritaria"]
        G2["Obras compartidas (publicación, proyecto,<br/>memoria, asignatura, producto):<br/>una fila por obra"]
        G3["Enlace entre cada persona<br/>y cada obra"]
        G4["Evidencia: de qué ítem de bronze<br/>salió cada fila y cada campo"]
    end
    S2 --> G1 & G2
    G2 --> G3
    G1 & G2 & G3 --> G4
"""

IDENTIDAD = [
    (
        "Publicación",
        "DOI (sin puntuación) → mismo título con un solo DOI real (suma las filas sin DOI y el preprint arXiv) → "
        "título casi igual (similitud de 0,95 o más, en una escala de 0 a 1) con año ±1 (±2 si es arXiv); "
        f"títulos de menos de {TITULO_MIN_PALABRAS} palabras: misma persona y año",
        "Silver, entre personas",
        "Campo a campo por prioridad; el tipo prefiere la versión publicada. Citas: la mayor cifra. "
        "Indexación en Web of Science o Scopus: si alguna fuente la indica",
    ),
    (
        "Proyecto",
        "Código canónico → mismo título con códigos compatibles",
        "Silver (clave) y gold",
        "Fila de la fuente más prioritaria; de cada persona se guardan todos sus roles",
    ),
    (
        "Memoria o tesis",
        "Título (o casi igual) con año ±1; sin título: el mismo estudiante",
        "Silver (clave) y gold",
        "Fila de la fuente más prioritaria",
    ),
    ("Asignatura", "Código → nombre normalizado", "Silver", "Gana la primera fila que llegó"),
    ("Producto", "Nombre normalizado", "Gold", "Fila de la fuente más prioritaria"),
    (
        "Académico",
        "Identificador (`slug`) de config/academicos.yaml",
        "Gold",
        "Nombre, unidad y ORCID salen de la configuración; el resto, por prioridad",
    ),
    (
        "Título o grado, afiliación, área, distinción, actividad, docencia, perfil, link, página",
        "Regla propia de cada tabla (ver la sección «Deduplicación» del README)",
        "Silver, por persona",
        "Campo a campo por prioridad; en docencia los roles se unen",
    ),
]

LIMITES = """
- **Fuentes sin nivel** (las que dicen «sin nivel» en la tabla de prioridades) van después de todas las demás: si
  chocan entre ellas, gana la que llegó primero.
- **Similitud difusa:** puede unir dos obras de título casi idéntico y sin DOI que las distinga. Cada unión queda en
  **Fusiones** (modo Pipeline) para revisarla.
- **Publicación compartida por varias personas:** el título y el tipo salen de la primera persona, no de la fuente
  más confiable.
- **Revisión humana, solo en parte:** una persona puede decidir que dos registros se fusionen o se separen
  (`config/fusiones_revisadas.yaml`). Lo que todavía no se puede es fijar a mano qué fuente gana un campo
  (`verificado`, en `docs/modelo_datos.md`, es solo un diseño).
"""


NOTAS_NIVEL = (  # uno por nivel de `NIVELES` y uno más para lo que no está en ninguno
    "nivel 1: página personal o del centro",
    "nivel 2: portafolio académico",
    "nivel 3: otras fuentes",
    "sin nivel: va al final",
)


def _prioridades() -> pl.DataFrame:
    spiders, legibles = datos.gold_sql("SELECT spider FROM scraperun"), datos.catalogo("itembronze.spider")
    nombres = sorted((set(ORDEN) - {"sitio"}) | set(spiders["spider"].to_list() if not spiders.is_empty() else []))
    sitios = [s for s in nombres if s.startswith("sitio_")]
    filas = [
        {
            "prioridad": prioridad_fuente(s),
            "fuente": legibles.get(s, s),
            "nota": NOTAS_NIVEL[min(nivel_fuente(s), len(NOTAS_NIVEL) - 1)],
        }
        for s in nombres
        if not s.startswith("sitio_")
    ]
    filas.append({"prioridad": 0, "fuente": f"Sitios personales ({len(sitios)})", "nota": NOTAS_NIVEL[0]})
    return pl.DataFrame(filas).sort("prioridad", "fuente")


def _publicaciones_por_fuente() -> pl.DataFrame:
    df = datos.gold_sql(
        "SELECT fuentes, COUNT(*) AS publicaciones, ROUND(AVG(confianza), 2) AS confianza FROM (SELECT confianza, "
        + datos.fuentes("publicacionacademico", "pa.publicacion_id", "pa.academico_id")
        + " FROM publicacionacademico pa) GROUP BY fuentes ORDER BY publicaciones DESC"
    )
    if df.is_empty():
        return df
    legibles = datos.catalogo("itembronze.spider")
    return df.with_columns(
        pl.col("fuentes").str.json_decode(pl.List(pl.String)).list.eval(pl.element().replace(legibles)).list.join(" · ")
    )


def pagina() -> None:
    st.title("Combinación de fuentes")
    st.caption(
        "Varias fuentes describen a la misma persona. Aquí se ve cómo decide el pipeline cuáles registros son el "
        "mismo dato y, cuando difieren, qué fuente gana."
    )
    st.mermaid_chart(
        FLUJO,
        alt=(
            "Flujo en tres etapas: bronze guarda lo que dijo cada fuente; silver une, persona por persona, los "
            "registros repetidos; gold comparte las obras entre personas y guarda la evidencia de cada fila."
        ),
    )

    st.subheader("Prioridad de fuentes")
    st.caption(
        "Gana el número más bajo. Se aplica campo a campo (publicaciones, académico) o a la fila completa "
        "(proyecto, memoria o tesis)."
    )
    ui.tabla(_prioridades(), key="conciliacion_prioridad", altura="content")
    st.caption(
        "El orden es el mismo para todos: página personal o del centro, luego portafolio académico y luego el resto. "
        "Qué fuentes se usan para cada persona se elige en **Fuentes** (modo Pipeline)."
    )

    st.subheader("Cómo se reconoce el mismo dato")
    ui.tabla(
        pl.DataFrame(IDENTIDAD, schema=["entidad", "se reconoce por", "etapa", "si difieren"], orient="row"),
        key="conciliacion_identidad",
        altura="content",
    )

    st.subheader("Publicaciones según cuántas fuentes las respaldan")
    pubs = _publicaciones_por_fuente()
    if pubs.is_empty():
        ui.sin_gold()
    else:
        st.caption(
            "Confianza va de 0 a 1. Vale 0,5 cuando solo OpenAlex reporta la publicación (podría ser un homónimo) "
            "y 1 cuando otra fuente la respalda."
        )
        ui.tabla(pubs, key="conciliacion_pubs", altura="content")

    st.subheader("Límites conocidos")
    st.markdown(LIMITES)
