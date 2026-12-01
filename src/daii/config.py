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
FUENTES = ROOT / "config" / "fuentes"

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
    """Sin archivo en config/fuentes: solo las fuentes del nivel más prioritario que la persona tenga."""
    disponibles = fuentes_disponibles(persona, spiders)
    mejor = min(map(nivel_fuente, disponibles), default=0)
    return {s for s in disponibles if nivel_fuente(s) == mejor}


def fuentes_activas(spiders: Collection[str]) -> dict[str, set[str]]:
    """Fuentes activas de cada persona: su archivo en config/fuentes si existe, si no el valor por defecto."""
    return {a["slug"]: fuentes_por_defecto(a, spiders) for a in academicos()} | fuentes_configuradas()


def fuentes_configuradas() -> dict[str, set[str]]:
    """Lee los archivos de config/fuentes (solo las personas que tienen uno)."""
    seleccion = {}
    for archivo in sorted(FUENTES.glob("*.yaml")):
        config = yaml.safe_load(archivo.read_text(encoding="utf-8"))
        fuentes = config.get("fuentes") if isinstance(config, dict) else None
        if not isinstance(fuentes, list) or any(not isinstance(f, str) or not f for f in fuentes):
            raise ValueError(f"{archivo.name} debe contener una lista «fuentes».")
        seleccion[archivo.stem] = set(fuentes)
    return seleccion


def guardar_fuentes(slug: str, fuentes: list[str], spiders: Collection[str]) -> None:
    persona = next((a for a in academicos() if a["slug"] == slug), None)
    if persona is None or not set(fuentes) <= fuentes_disponibles(persona, spiders):
        raise ValueError("El académico o las fuentes ya no están disponibles. Vuelve a seleccionar.")
    FUENTES.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=FUENTES, delete_on_close=False) as temporal:
        pendiente = Path(temporal.name)
        try:
            yaml.safe_dump({"fuentes": sorted(set(fuentes))}, temporal)
            temporal.close()
            pendiente.replace(FUENTES / f"{slug}.yaml")
        finally:
            pendiente.unlink(missing_ok=True)
