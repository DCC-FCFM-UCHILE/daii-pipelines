"""Selección de fuentes de extracción por académico."""

import streamlit as st
import yaml

from daii.bronze import all_spiders
from daii.config import academicos, catalogos, fuentes_configuradas, fuentes_disponibles, guardar_fuentes


def pagina() -> None:
    st.title("Fuentes por académico")
    st.caption("Elige las fuentes que usará el pipeline en la próxima corrida y publicación.")
    personas = {p["slug"]: p for p in sorted(academicos(), key=lambda p: p["nombre"])}
    slug = st.selectbox("Académico/a", list(personas), format_func=lambda s: personas[s]["nombre"])
    if slug is None:
        st.info("Agrega un académico en `config/academicos.yaml`.")
        return

    spiders = all_spiders()
    opciones = fuentes_disponibles(personas[slug], spiders)
    if not opciones:
        st.info("Configura un perfil compatible o un scraper de sitio personal para este académico.")
        return
    try:
        activas = fuentes_configuradas().get(slug, opciones)
    except (OSError, ValueError, yaml.YAMLError) as error:
        st.error(f"Revisa los archivos en `config/fuentes/`: {error}")
        return
    nombres = catalogos()["itembronze.spider"]
    with st.form(f"fuentes_{slug}"):
        elegidas = st.multiselect(
            "Fuentes activas",
            sorted(opciones),
            default=sorted(activas & opciones),
            key=f"fuentes_activas_{slug}",
            format_func=lambda s: "Sitio personal y CV" if s.startswith("sitio_") else nombres.get(s, s),
            help="Deja la lista vacía para desactivar todas las fuentes de este académico.",
        )
        guardar = st.form_submit_button("Guardar fuentes", type="primary")
    if guardar:
        try:
            guardar_fuentes(slug, elegidas, spiders)
        except (OSError, ValueError) as error:
            st.error(f"No se guardaron los cambios. {error}")
        else:
            st.success(f"Fuentes guardadas para {personas[slug]['nombre']}.")
