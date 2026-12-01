"""Versiones de datos (data/versions): builds Silver, cuál está publicada y qué cambió entre dos."""

import polars as pl
import streamlit as st

from daii import versions
from daii.explorar import datos, ui


@st.cache_data(show_spinner="Comparando versiones…")
def _diff(anterior: str, posterior: str) -> dict:
    return versions.diff(anterior, posterior)  # las versiones publicadas son inmutables: el caché no envejece


def _detalle(m: dict) -> None:
    st.subheader(f"Versión del {ui.fecha_run(m['build_id'])}")
    commit = (m.get("commit") or "desconocido")[:10] + (" con cambios sin commitear" if m.get("dirty") else "")
    st.caption(f"ID: {m['build_id']}. Se preparó con el commit {commit} del código.")
    corridas = pl.DataFrame(m.get("runs", []))
    if not corridas.is_empty():
        st.markdown("**Runs de bronze usados**")
        st.caption("La versión queda atada al run de bronze que usó cada spider.")
        ui.tabla(
            corridas.select(
                "spider",
                "estado",
                pl.col("ultimo_run").map_elements(ui.fecha_run, return_dtype=pl.String).alias("último run"),
                pl.col("run_en_uso")
                .map_elements(lambda r: ui.fecha_run(r) if r else "ninguno", return_dtype=pl.String)
                .alias("run usado"),
            ),
            key=f"runs_{m['build_id']}",
        )
    silver = m.get("silver") or {}
    if silver:
        st.markdown(
            f"**Silver:** {ui.plural(len(silver), 'tabla', 'tablas')} · "
            f"**Configuración usada:** {', '.join(m.get('config', {}))}"
        )


def _comparar(publicables: list[str]) -> None:
    st.subheader("Comparar versiones")
    if len(publicables) < 2:
        st.caption("Hacen falta al menos dos versiones publicadas para comparar. Se publican con `make gold`.")
        return
    izquierda, derecha = st.columns(2)
    anterior = izquierda.selectbox(
        "Versión anterior", publicables, index=len(publicables) - 2, key="diff_a", format_func=ui.fecha_run
    )
    posterior = derecha.selectbox(
        "Versión posterior", publicables, index=len(publicables) - 1, key="diff_b", format_func=ui.fecha_run
    )
    if anterior == posterior:
        st.caption("Elige dos versiones distintas para compararlas.")
        return
    cambios = _diff(anterior, posterior)["cambios"]
    if not cambios:
        st.success("Las dos versiones tienen exactamente los mismos datos.", icon=":material/check_circle:")
        return
    st.caption(
        "Filas que están en una versión y no en la otra, por tabla. «Salen» estaban solo en la anterior; "
        "«entran» están solo en la posterior."
    )
    resumen = pl.DataFrame(
        [
            {
                "tabla": t,
                "filas que salen": len(c["observaciones_anteriores"]),
                "filas que entran": len(c["observaciones_posteriores"]),
            }
            for t, c in cambios.items()
        ]
    )
    ui.tabla(resumen, key="diff_resumen")
    for tabla, c in cambios.items():
        with st.expander(f"{tabla}: −{len(c['observaciones_anteriores'])} / +{len(c['observaciones_posteriores'])}"):
            for titulo, filas in (
                ("Filas que salen", c["observaciones_anteriores"]),
                ("Filas que entran", c["observaciones_posteriores"]),
            ):
                if filas:
                    st.markdown(f"**{titulo}**")
                    ui.tabla(pl.DataFrame(filas, infer_schema_length=None), key=f"diff_{tabla}_{titulo}")


def pagina() -> None:
    st.title("Versiones")
    st.caption(
        "Cada vez que corre el pipeline se prepara una versión de los datos. Aquí ves cuál está publicada, "
        "con qué runs y código se hizo, y qué cambió entre dos versiones publicadas."
    )
    lista = versions.versions() if versions.VERSIONS.exists() else []
    if not lista:
        st.info(
            "Todavía no hay versiones. `make silver` prepara una desde bronze y `make gold` la publica.",
            icon=":material/history:",
        )
        return
    publicada = (datos.release() or {}).get("build_id")
    publicables = [m["build_id"] for m in lista if (versions.VERSIONS / m["build_id"] / "daii.sqlite").exists()]
    tabla = pl.DataFrame(
        [
            {
                "build_id": m["build_id"],
                "fecha": ui.fecha_run(m["build_id"]),
                "estado": "publicada"
                if m["build_id"] == publicada
                else "reemplazada"
                if m["build_id"] in publicables
                else "sin publicar",
                "commit": (m.get("commit") or "")[:10],
                "código con cambios sin commitear": bool(m.get("dirty")),
                "runs usados": sum(1 for r in m.get("runs", []) if r.get("run_en_uso")),
            }
            for m in reversed(lista)
        ]
    )
    st.caption(
        "Elige una versión para ver los runs y la configuración que usó. «Reemplazada» es una versión que se "
        "publicó antes y ya no es la vigente; «sin publicar» se preparó pero nunca se publicó."
    )
    fila = ui.tabla(
        tabla,
        key=f"versiones_{lista[-1]['build_id']}",
        seleccion=True,
        ayudas={"runs usados": "Cantidad de spiders que tenían un run `ok` cuando se preparó la versión."},
    )
    if fila:
        _detalle(next(m for m in lista if m["build_id"] == fila["build_id"]))
    _comparar(publicables)
