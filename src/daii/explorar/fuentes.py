"""Selección de fuentes de extracción por académico."""

import streamlit as st
import yaml

from daii.bronze import all_spiders
from daii.config import (
    academicos,
    catalogos,
    fuentes_activas,
    fuentes_disponibles,
    fuentes_por_defecto,
    guardar_fuentes,
)


def pagina() -> None:
    st.title("Fuentes por académico")
    st.caption("Elige las fuentes que usará el pipeline en la próxima corrida y publicación.")
    personas = {p["slug"]: p for p in sorted(academicos(), key=lambda p: p["nombre"])}
    slug = st.selectbox("Académico/a", list(personas), format_func=lambda s: personas[s]["nombre"])
    if slug is None:
        st.info("No hay académicos configurados. Agrega uno en `config/academicos.yaml`.")
        return

    spiders = all_spiders()
    opciones = fuentes_disponibles(personas[slug], spiders)
    if not opciones:
        st.info(
            "Este académico no tiene perfiles compatibles ni un scraper de sitio personal. Agrega sus perfiles en "
            "`config/academicos.yaml` o pide un scraper para su sitio."
        )
        return
    try:
        activas = fuentes_activas(spiders)[slug]
    except (OSError, ValueError, yaml.YAMLError) as error:
        st.error(f"No se pueden leer las fuentes: revisa `config/fuentes_personalizadas.yaml` ({error}).")
        return
    nombres = catalogos()["itembronze.spider"]

    def legible(spider: str) -> str:
        return "Sitio personal y CV" if spider.startswith("sitio_") else nombres.get(spider, spider)

    defecto = ", ".join(map(legible, sorted(fuentes_por_defecto(personas[slug], spiders))))
    st.caption(
        "Por defecto se usa solo el nivel más prioritario que tenga el académico: primero su página personal o del "
        "centro; si no tiene, el portafolio académico; si tampoco, las demás fuentes."
    )
    st.caption(f"Por defecto para este académico: {defecto}.")
    with st.form(f"fuentes_{slug}"):
        elegidas = st.multiselect(
            "Fuentes activas",
            sorted(opciones),
            default=sorted(activas & opciones),
            key=f"fuentes_activas_{slug}",
            format_func=legible,
            placeholder="Elige las fuentes",
            help="Deja la lista vacía para desactivar todas las fuentes de este académico.",
        )
        guardar = st.form_submit_button("Guardar fuentes", type="primary")
    if guardar:
        try:
            guardar_fuentes(slug, elegidas, spiders)
        except (OSError, ValueError) as error:
            st.error(f"No se guardaron los cambios: {error}")
        else:
            st.success(
                f"Fuentes guardadas para {personas[slug]['nombre']}. Se usarán en la próxima corrida (`make run`). "
                "Para aplicarlas a datos ya extraídos, corre `make silver` y luego `make gold`."
            )
