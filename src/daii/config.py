"""Rutas y semillas compartidas por todas las capas."""

import os
from collections.abc import Collection
from functools import cache
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("DAII_DATA", ROOT / "data"))
BRONZE, SILVER, GOLD = DATA / "bronze", DATA / "silver", DATA / "gold"
GOLD_DB = GOLD / "daii.sqlite"
FUENTES = ROOT / "config" / "fuentes_personalizadas.yaml"
ENCABEZADO_FUENTES = (
    "# Excepciones a las fuentes activas por defecto (ver NIVELES en src/daii/config.py).\n"
    "# Formato: <slug>: [spiders activos]. Lista vacía = ninguna. Sin entrada = el valor por defecto.\n"
    "# Ejemplo: aidan-hogan: [orcid, dblp]\n"
    "# Se puede editar a mano o desde el explorador (modo Pipeline → Fuentes), que reescribe este archivo.\n"
)

# Niveles de fuente, del más al menos prioritario. Una sola regla para conciliar (gana el nivel más alto) y para
# decidir qué fuentes están activas por defecto (solo el nivel más alto que la persona tenga). `sitio` es cualquier
# `sitio_<slug>`; `cmm` y `cr2` son las páginas de los centros. Dentro de un nivel manda el orden escrito.
NIVELES = (("sitio", "cmm", "cr2"), ("portafolio",), ("orcid", "ucurriculum", "dblp", "openalex", "anid"))
ORDEN = [fuente for nivel in NIVELES for fuente in nivel]


def academicos() -> list[dict]:
    return yaml.safe_load((ROOT / "config" / "academicos.yaml").read_text())


def catalogos() -> dict[str, dict[str, str]]:
    """`<tabla>.<columna>` → código → nombre legible (config/catalogos.yaml). Sin caché: `daii serve` corre días y
    un nombre editado debe verse en la siguiente publicación."""
    return yaml.safe_load((ROOT / "config" / "catalogos.yaml").read_text())


def fusiones_revisadas() -> dict | None:
    """Decisiones a mano sobre fusiones (config/fusiones_revisadas.yaml). Sin caché, como `catalogos`."""
    return yaml.safe_load((ROOT / "config" / "fusiones_revisadas.yaml").read_text())


@cache
def whitelist() -> list[str]:
    return yaml.safe_load((ROOT / "config" / "whitelist.yaml").read_text())["dominios"]


def academico(slug: str) -> dict:
    return next(a for a in academicos() if a["slug"] == slug)


def con_perfil(plataforma: str) -> list[dict]:
    return [a for a in academicos() if plataforma in a.get("perfiles", {})]


def fuentes_disponibles(persona: dict, spiders: Collection[str]) -> set[str]:
    perfiles = set(persona.get("perfiles", {})) - {"openalex"}
    if "orcid" in perfiles:
        perfiles.add("openalex")
    perfiles.add("sitio_" + persona["slug"].replace("-", "_"))
    return perfiles.intersection(spiders)


def _clave(spider: str) -> str:
    return "sitio" if spider.startswith("sitio_") else spider


def nivel_fuente(spider: str) -> int:
    """Índice en `NIVELES`; una fuente fuera de ellos queda después del último."""
    return next((i for i, nivel in enumerate(NIVELES) if _clave(spider) in nivel), len(NIVELES))


def prioridad_fuente(spider: str) -> int:
    """Menor = más confiable. Una fuente fuera de `ORDEN` va al final."""
    clave = _clave(spider)
    return ORDEN.index(clave) if clave in ORDEN else len(ORDEN)


def fuentes_por_defecto(persona: dict, spiders: Collection[str]) -> set[str]:
    """Sin excepción: solo las fuentes del nivel más prioritario que la persona tenga."""
    disponibles = fuentes_disponibles(persona, spiders)
    mejor = min(map(nivel_fuente, disponibles), default=0)
    return {s for s in disponibles if nivel_fuente(s) == mejor}


def fuentes_activas(spiders: Collection[str]) -> dict[str, set[str]]:
    """Fuentes activas de cada persona: su excepción (config/fuentes_personalizadas.yaml) o el valor por defecto."""
    return {a["slug"]: fuentes_por_defecto(a, spiders) for a in academicos()} | fuentes_configuradas()


def fuentes_configuradas() -> dict[str, set[str]]:
    """Excepciones de config/fuentes_personalizadas.yaml: solo las personas que se apartan del valor por defecto."""
    config = yaml.safe_load(FUENTES.read_text(encoding="utf-8")) if FUENTES.exists() else None
    if config is None:
        return {}
    if not isinstance(config, dict) or any(
        not isinstance(slug, str) or not isinstance(f, list) or any(not isinstance(x, str) or not x for x in f)
        for slug, f in config.items()
    ):
        raise ValueError(
            f"{FUENTES.name} no tiene el formato esperado: cada línea debe ser «slug: [spider1, spider2]»."
        )
    return {slug: set(f) for slug, f in config.items()}


def guardar_fuentes(slug: str, fuentes: list[str], spiders: Collection[str]) -> None:
    """Guarda la selección de la persona; si coincide con el valor por defecto, borra su excepción."""
    persona = next((a for a in academicos() if a["slug"] == slug), None)
    if persona is None or not set(fuentes) <= fuentes_disponibles(persona, spiders):
        raise ValueError("El académico o las fuentes ya no están disponibles. Vuelve a seleccionar.")
    excepciones = {s: sorted(f) for s, f in fuentes_configuradas().items()}
    if set(fuentes) == fuentes_por_defecto(persona, spiders):
        excepciones.pop(slug, None)
    else:
        excepciones[slug] = sorted(set(fuentes))
    FUENTES.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=FUENTES.parent, delete_on_close=False) as temporal:
        pendiente = Path(temporal.name)
        try:
            temporal.write(
                ENCABEZADO_FUENTES + (yaml.safe_dump(dict(sorted(excepciones.items()))) if excepciones else "")
            )
            temporal.close()
            pendiente.replace(FUENTES)
        finally:
            pendiente.unlink(missing_ok=True)
