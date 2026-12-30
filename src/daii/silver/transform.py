"""Silver: une el último run bueno de cada spider, normaliza y deduplica. Salida: data/silver/<tipo>.parquet.

Silver sigue siendo "por persona": una fila dice "según la fuente X, la persona P tiene Y".
La consolidación entre personas (p. ej. un paper compartido por dos académicos) ocurre en gold.

Trazabilidad: cada ítem bronze tiene `item_id = "<spider>/<run_id>#<línea>"` (item.parquet guarda su procedencia).
Cada fila silver lleva `item_ids` (los ítems que fusiona); publicaciones además `origen` (campo → item_id).
"""

import json
import re
from collections import defaultdict
from collections.abc import Collection
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

import polars as pl

from daii.bronze import all_spiders
from daii.bronze.items import TIPOS
from daii.config import BRONZE, SILVER, fuentes_activas, prioridad_fuente
from daii.log import logger
from daii.quality.checks import last_good
from daii.silver import dedup
from daii.silver.dedup import doi_limpio, norm_text

TIPO_PUB = [
    ("revista", r"journal|^article$|revista"),
    ("conferencia", r"inproceedings|proceedings|conference|congreso|workshop|symposium"),
    ("capitulo", r"chapter|incollection|capitulo"),
    ("libro", r"^book$|libro|monograph"),
    ("preprint", r"preprint|arxiv|posted-content|informal"),
    ("tesis", r"thesis|tesis|dissertation"),
]
ROL_TESIS = [  # orden importa: "co-guía" antes que "guía"; \b evita leer "co" dentro de "como"
    ("coguia", r"\bco-?(gu[ií]a|supervis|advis)"),
    ("guia", r"gu[ií]a|supervis|advis"),
    ("comision", r"comisi[oó]n|committee"),
]
SEMESTRES = {
    "Primer Semestre": "Otoño",
    "Segundo Semestre": "Primavera",
    "Semester 1": "Otoño",
    "Semester 2": "Primavera",
    "Autumn": "Otoño",
    "Fall": "Otoño",
    "Spring": "Primavera",
}
NIVEL_FORMACION = [
    ("postdoctorado", r"post-?doc"),
    ("doctorado", r"doct|ph\.? ?d|dr\.|doktor|d\.? ?phil"),
    ("magister", r"mag[ií]ster|master|m\.? ?sc|msc|\bm\.?s\.?\b|dea"),
    ("titulo_profesional", r"ingenier|engineer|t[ií]tulo"),
    ("licenciatura", r"licenci|bachelor|b\.? ?sc|bachiller"),
]
PROGRAMA = [  # el plan que financia
    ("fondecyt", r"fondecyt"),
    ("fondef", r"fondef|\bidea\b|\bid\d{2}i"),
    ("milenio", r"milenio|millennium|\bncn"),
    ("fondap", r"fondap"),  # antes que PIA: también financia «centros de excelencia»
    ("pia", r"basal|centros? de excelencia|afb|anillo|\bpia\b|act\d"),
    ("fondequip", r"fondequip"),
    ("corfo", r"corfo"),
    ("anid_otro", r"anid|conicyt|subdirecci[oó]n de investigaci[oó]n aplicada"),
]
INSTRUMENTO = [  # la herramienta del programa. Ojo: ni «U-Inicia» ni «Iniciativa Milenio» son Iniciación
    ("regular", r"\bregular\b"),
    ("iniciacion", r"\biniciaci[oó]n\b"),
    ("postdoctorado", r"\bpost-?doc"),
]
# El texto dice el instrumento y nada más («Concurso Regular 2024»): puede ser Fondecyt. «NSF Postdoctoral», no
SOLO_INSTRUMENTO = r"(?:concurso )?(?:regular|iniciaci[oó]n(?: en investigaci[oó]n)?|post-?doc(?:torado)?)[\W\d]*"
# Código Fondecyt = tipo + año (2 cifras) + correlativo (4): 1230456 → Regular, concurso 2023. Comprobado contra la base
# histórica de ANID. Otros fondos usan números parecidos: se lee si la fuente nombra Fondecyt o solo el instrumento.
CODIGO_FONDECYT = r"(?<!\d)(11|13|[12347])-?(\d{2})(\d{4})(?!\d)"
TIPO_FONDECYT = {
    "1": "regular",
    "2": "doctorado",
    "3": "postdoctorado",
    "4": "tesis_doctorado",
    "7": "cooperacion",
    "11": "iniciacion",
    "13": "exploracion",
}
INSTRUMENTO_PIA = [  # como en ANID: Anillos y Basal son instrumentos del Programa de Investigación Asociativa
    ("basal", r"basal|centros? de excelencia|afb"),
    ("anillo", r"anillo|act\d"),
]
# Códigos con letras: el comienzo dice programa e instrumento, y las dos cifras siguientes, el año del concurso.
# Comprobados contra la base histórica de ANID. Las letras son propias de cada fondo: no hace falta mirar el texto.
FAMILIAS = [  # (patrón, programa, instrumento)
    (r"ID(?P<anio>1[4-7])(?:I[12]|A[LM])\d{4}", "fondef", "idea_dos_etapas"),
    (r"ID(?P<anio>1[89]|2\d)I1\d{4}", "fondef", "idea_id"),
    (r"IT(?P<anio>\d\d)(?:I\d{4,5}|[FM]\d{5})", "fondef", "idea_it"),
    (r"TA(?P<anio>\d\d)I\d{5}", "fondef", "idea_ta"),
    (r"CA(?P<anio>\d\d)I\d{5}", "fondef", "ciencia_aplicada"),
    (r"D(?P<anio>\d\d)[EFIST]\d{4,5}", "fondef", "investigacion_desarrollo"),
    (r"VIU(?P<anio>\d\d)(?:[EP]\d{3,4}|\d{4})", "fondef", "viu"),
    (r"NAM(?P<anio>\d\d)I\d{4}", "fondef", "longevidad"),
    (r"EQM(?P<anio>\d\d)\d{4}", "fondequip", "equipamiento_mediano"),
    (r"EQY(?P<anio>\d\d)\d{4}", "fondequip", "equipamiento_mayor"),
    (r"(?:ACT|ATE|ACM|SOC)(?P<anio>\d\d)\d{4}", "pia", "anillo"),
    (r"(?:ACT|SOC)\d{2,4}", "pia", "anillo"),  # numeración antigua, sin año
    (r"A?FB(?P<anio>\d\d)\d{4}", "pia", "basal"),
    (r"P?FB\d{2,4}", "pia", "basal"),
    (r"NC[NS](?:20(?=\d{4}))?(?P<anio>\d\d)\d{2,3}(?:R\d\d)?", "milenio", "nucleo"),
    (r"IC[NS](?:20(?=\d{4}))?(?P<anio>\d\d)\d{2,3}", "milenio", "instituto"),
    (r"15(?P<anio>2\d)A\d{4}", "fondap", "centro_fondap"),
    (r"RED(?:ES|I)(?P<anio>\d\d)\d{4}", "pci", "redes"),
    (r"FOVI(?P<anio>\d\d)\d{4}", "pci", "fovi"),
    (r"(?:AMSUD|STIC|MATH)(?:20(?=\d{5}))?(?P<anio>\d\d)\d{3,4}", "pci", "amsud"),
    (r"ECOS(?P<anio>\d\d)\d{4}", "pci", "ecos"),
    (r"BMBF(?:20(?=\d{6}))?(?P<anio>\d\d)\d{4}", "pci", "bmbf"),
    (r"QUIMAL(?P<anio>\d\d)\d{4}", "astronomia", "quimal"),
    (r"CIA(?P<anio>\d\d)\d{4}", "scia", "centro_aplicado"),
]
# Rol en un proyecto, sobre el texto normalizado (minúsculas, sin tildes ni signos: "Co-PI" → "co pi").
# El orden importa: "deputy director" antes que "director", y "co pi" antes que "pi".
_ROL = r"(?:a| a)?"  # investigador, investigadora, investigador/a
_REEMPLAZA = (
    r"(?:altern(?:[oa]|ate)|adjunt[oa]|adjoint?|suplente|subrogante|interin[oa]|interim|acting|deputy|assistant)"
)
ROL_PROYECTO = [
    (
        "director_alterno",
        # «Adjunto al Director», «Director Científico Adjunto», «Directora (S)»
        rf"\b(?:vice|sub) ?director|\b{_REEMPLAZA}(?: \w+){{0,2}} director"
        rf"|\bdirector{_ROL}(?: \w+)? {_REEMPLAZA}\b|\bdirector{_ROL} s\b",
    ),
    # dirige junto a otra persona, o reemplaza a alguien que no es el director: no es el titular de ese cargo
    ("otro", rf"\bco ?(?:director|coordina)|\b(?:suplente|subrogante)\b|\bcoordinador{_ROL} {_REEMPLAZA}\b"),
    ("director", rf"\bdirector{_ROL}\b|\bdireccion general\b"),
    ("coordinador", r"\bcoordina(?:dor|tor)"),  # antes que «responsable»: «Coordinador Responsable» (Fondequip)
    ("coinvestigador", r"\bco ?(?:investiga|research|principal|respons|pis?\b|i[pr]\b)|\bprincipal co ?investig"),
    ("investigador_responsable", r"\brespons(?:able|ible)\b|\bir\b"),
    (
        "investigador_principal",
        rf"\bpis?\b|\bip\b|\binvestigador{_ROL} principal|\b(?:principal|main) (?:investigator|researcher)",
    ),
    ("investigador_asociado", rf"\binvestigador{_ROL} asociad|\bassociated? (?:investigator|researcher)"),
    ("investigador_adjunto", rf"\binvestigador{_ROL} adjunt|\badjunct (?:investigator|researcher)"),
    ("investigador_joven", rf"\binvestigador{_ROL} joven|\byoung (?:investigator|researcher)"),
    ("investigador_patrocinante", rf"\binvestigador{_ROL} patrocinant|\bsponsoring (?:investigator|researcher)"),
    # «Fondecyt Postdoctoral Fellow» nombra el concurso, no el rol: ahí el postdoctorado es el responsable
    ("postdoctorado", r"(?<!fondecyt )\bpost ?doc"),
    ("tesista", r"\btesista|\bestudiante de (?:doctorado|magister|postgrado)|\b(?:phd|msc|master|doctoral) student"),
]
SIN_ROL = "sin_informar"
# Inicio de los proyectos Milenio cuyo «asociado» es el «principal» de hoy. Antes había además «asociados clave».
MILENIO_ASOCIADO_ES_PRINCIPAL = range(2010, 2021)  # de 2010 a 2020
_PROF = r"\b(?:prof\.|profesor(?:a|/a)?)\s+"
JERARQUIA = [  # exige «profesor»: un «investigador titular» o un «associate director» no son jerarquías académicas
    ("titular", _PROF + r"titular\b|\bfull professor\b"),
    ("asociado", _PROF + r"asociad[oa]\b|\bassociate professor\b"),
    ("asistente", _PROF + r"asistente\b|\bassistant professor\b"),
    ("instructor", r"\binstructora?\b"),
]
UNIDAD = r"(?:the )?(?:depart|dept|facult|school|escuela|institut|universi|centro|cent(?:er|re))"  # dónde, no qué cargo


def classify(value: str | None, rules: list[tuple[str, str]], default: str = "otro") -> str:
    v = (value or "").lower()
    return next((k for k, rx in rules if re.search(rx, v)), default)


def instrumento(financiamiento: str | None) -> str | None:
    """Instrumento que nombra la fuente ("Fondecyt Regular 2024" → regular). None si no lo dice: no se adivina."""
    return classify(financiamiento, INSTRUMENTO, default="") or None


def _anio_posible(anio: int) -> int | None:
    """Fondecyt parte en 1982 y los concursos se abren a lo más un año antes: fuera de eso, es un error de copia."""
    return anio if 1982 <= anio <= datetime.now(UTC).year + 1 else None


def _anio(cifras: str) -> int | None:
    """Año de dos cifras: "96" → 1996, "25" → 2025."""
    return _anio_posible(int(cifras) + (1900 if int(cifras) >= 82 else 2000))


def concurso(codigo: str | None, financiamiento: str | None) -> dict[str, str | int | None]:
    """Instrumento y año del concurso. Manda el código Fondecyt; si no hay, lo que diga el texto. No se adivina.

    Si se leyó el código, trae también `programa`: una página que solo dice «Regular» no nombra a Fondecyt.
    """
    texto = financiamiento or ""
    nombrado = instrumento(texto)
    solo_instrumento = re.fullmatch(SOLO_INSTRUMENTO, texto.strip(), re.IGNORECASE)
    if "fondecyt" in texto.lower() or solo_instrumento:
        limpio = re.sub(r"[\s-]", "", codigo or "")  # "1-93-0765"
        m = re.fullmatch(CODIGO_FONDECYT, limpio) if limpio else re.search(CODIGO_FONDECYT, texto)
        if m and (anio := _anio(m[2])):
            return {"programa": "fondecyt", "instrumento": TIPO_FONDECYT[m[1]], "anio_concurso": anio}
    # en «Horizon 2020» o «Ingeniería 2030» el año es parte del nombre: solo vale con un programa conocido.
    # Tampoco dice el concurso una fecha (1-12-2019), un período (2013-2023) ni un código (129-2018-X)
    anios = re.findall(r"(?<![\d/–-])(?:19|20)\d{2}(?![\d/–-])", texto)
    vale = len(anios) == 1 and (solo_instrumento or classify(texto, PROGRAMA) != "otro")
    return {"instrumento": nombrado, "anio_concurso": _anio_posible(int(anios[0])) if vale else None}


def familia_en_texto(texto: str | None) -> dict[str, str | int | None] | None:
    """El código con letras que viene dentro del texto: «Fondef IDeA 2023 - IT23I0012». None si no hay."""
    palabras = re.split(r"[\s,;:()/]+", texto or "")
    # partido en dos: «VIU23P 0110». La primera parte ya trae cifras, así «Act 2020» no se lee como un Anillo
    pares = [a + b for a, b in pairwise(palabras) if re.search(r"\d", a) and b.isdigit()]
    return next((leido for p in [*palabras, *pares] if (leido := familia(p))), None)


def familia(codigo: str | None) -> dict[str, str | int | None] | None:
    """Programa, instrumento y año que dice un código con letras (ID25I10330). None si no calza completo."""
    limpio = re.sub(r"[^A-Z0-9]", "", (codigo or "").upper())  # "EQM-120111" y "NCN2024_068" sin guiones ni espacios
    limpio = re.sub(r"^(?:ANID|CONICYT|FONDEF|FONDEQUIP|PIA)", "", limpio)  # "PIA/ACT192015"
    for patron, programa, instr in FAMILIAS:
        if m := re.fullmatch(patron, limpio):
            cifras = m.groupdict().get("anio")
            return {"programa": programa, "instrumento": instr, "anio_concurso": _anio(cifras) if cifras else None}
    return None


def concursos(df: pl.DataFrame) -> pl.DataFrame:
    """Programa, instrumento y año de cada fila. `codigo_leido`: los tres salieron del código, no del texto."""
    leidos = []
    for codigo, fuente, titulo, programa in df.select(
        pl.col("codigo", "fuente", "titulo", "programa").cast(pl.String)
    ).iter_rows():
        # el código manda, también sobre el programa que se dedujo del texto
        leido = familia(codigo) or (None if codigo else familia_en_texto(fuente)) or concurso(codigo, fuente)
        r = {"programa": programa, "codigo_leido": "programa" in leido} | leido
        if r["programa"] == "pia" and not r["instrumento"]:
            r["instrumento"] = classify(f"{fuente or ''} {titulo or ''}", INSTRUMENTO_PIA, default="") or None
        leidos.append(r)
    return df.with_columns(
        pl.Series("programa", [r["programa"] for r in leidos], pl.String),
        pl.Series("instrumento", [r["instrumento"] for r in leidos], pl.String),
        pl.Series("anio_concurso", [r["anio_concurso"] for r in leidos], pl.Int64),
        pl.Series("codigo_leido", [r["codigo_leido"] for r in leidos], pl.Boolean),
    )


def rol_proyecto(texto: str | None, programas: Collection[str] = (), inicio: int | None = None) -> str:
    """Código del rol que nombra la fuente. «PI» y «Investigador principal» son el mismo.

    En Fondecyt quien lidera es el «Investigador Responsable», así que un «PI» se lee como responsable. En un centro
    (Basal, Milenio) hay varios investigadores principales y uno de ellos es el director: ahí se conservan aparte.

    En Milenio, el «asociado» de un proyecto que empezó entre 2010 y 2020 es el «principal» de hoy: cambió el nombre.
    """
    limpio = norm_text(texto)
    if not limpio:
        return SIN_ROL
    rol = classify(limpio, ROL_PROYECTO)
    if rol == "investigador_principal" and "fondecyt" in programas:
        return "investigador_responsable"
    if rol == "investigador_asociado" and "milenio" in programas and inicio in MILENIO_ASOCIADO_ES_PRINCIPAL:
        return "investigador_principal"
    return rol


def roles_proyecto(texto: str | None, programas: Collection[str] = (), inicio: int | None = None) -> list[str]:
    """Todos los roles que nombra el texto: «Director e Investigador Principal» son dos. Lo demás no es un rol."""
    partes = re.split(r"[,;&]|\b(?:y|e|and)\b", texto or "")
    leidos = dict.fromkeys(rol_proyecto(p, programas, inicio) for p in partes)
    return [r for r in leidos if r not in ("otro", SIN_ROL)] or [rol_proyecto(texto, programas, inicio)]


def roles(df: pl.DataFrame) -> pl.DataFrame:
    """`rol_norm` por fila: una lista de códigos.

    Basta que una fuente diga el programa o el inicio, por eso va después de `clave`.
    """
    df = df.with_columns(
        rol=pl.col("rol").cast(pl.String).str.strip_chars().replace("", None),
        _programas=pl.col("programa").unique().over("clave", mapping_strategy="join"),
        _inicio=pl.col("anio_inicio").cast(pl.Int64).min().over("clave"),
    )
    codigos = [roles_proyecto(*fila) for fila in df.select("rol", "_programas", "_inicio").iter_rows()]
    return df.with_columns(rol_norm=pl.Series(codigos, dtype=pl.List(pl.String))).drop("_programas", "_inicio")


def separar_cargo(texto: str | None) -> dict[str, str | None]:
    """Las fuentes escriben juntos la jerarquía (Profesor Titular) y el cargo (Vicedecano).

    Si nombra ambas cosas, el cargo es lo que va aparte: tras una coma, una barra o una «y». Lo que sigue pegado a la
    jerarquía es el área o la unidad (Profesor Titular Mercados Eléctricos), no un cargo; una unidad suelta, tampoco.
    """
    jerarquia = classify(texto, JERARQUIA, default="") or None
    if not texto or not jerarquia:
        return {"jerarquia": jerarquia, "cargo": texto}
    cargos = []
    for parte in re.split(r"\s*[,;|·]\s*|\s+[-–—]\s+", texto):
        if m := re.search(dict(JERARQUIA)[jerarquia], parte, re.IGNORECASE):
            antes = re.fullmatch(r"(.+?)\s+(?:y|e|and|&)\s+", parte[: m.start()])
            despues = re.match(r"\s*(?:y|e|and|&)\s+(.+)", parte[m.end() :])
            cargos += [x[1] for x in (antes, despues) if x]
        else:
            cargos.append(parte)
    cargos = [x for x in cargos if x and not re.match(UNIDAD, x, re.IGNORECASE)]
    return {"jerarquia": jerarquia, "cargo": ", ".join(cargos) or None}


def personas(df: pl.DataFrame) -> pl.DataFrame:
    if "cargo" not in df.columns:
        return df
    partes = [separar_cargo(t) for t in df["cargo"].to_list()]
    return df.with_columns(pl.Series(c, [p[c] for p in partes], pl.String) for c in ("jerarquia", "cargo"))


def prio_expr() -> pl.Expr:
    """`prioridad_fuente` por fila (columna `spider`): menor = más confiable."""
    return pl.col("spider").map_elements(prioridad_fuente, return_dtype=pl.Int64)


def load_bronze(selected: list[Path] | None = None) -> dict[str, list[dict]]:
    """Ítems del último run bueno de cada spider, agrupados por tipo."""
    by_tipo: dict[str, list[dict]] = defaultdict(list)
    fuentes = fuentes_activas(all_spiders())
    if selected is None:
        selected = [run for d in sorted(BRONZE.glob("*")) if (run := last_good(d.name))]
    for run in selected:
        if run and (run / "items.jsonl").exists():
            for n, line in enumerate((run / "items.jsonl").open(), 1):
                try:
                    it = json.loads(line)
                except json.JSONDecodeError:  # última línea a medio escribir (proceso matado)
                    continue
                persona = it.get("persona")
                if persona in fuentes and run.parent.name not in fuentes[persona]:
                    continue
                it["item_id"] = f"{run.parent.name}/{run.name}#{n}"
                if "ids" in it:
                    it["ids"] = json.dumps(it["ids"], sort_keys=True)
                by_tipo[it["tipo"]].append(it)
    return by_tipo


def _de(cond: pl.Expr) -> pl.Expr:
    """item_id de la primera fila que cumple `cond`: de dónde sale un valor elegido con filter/drop_nulls().first()."""
    return pl.col("item_id").filter(cond).first()


def publicaciones(df: pl.DataFrame) -> pl.DataFrame:
    # OpenAlex le atribuye a Richard Weber obras de homónimos: física de 1931 y portadas "On the Cover" de Annals of
    # Allergy. shortcut: excepción en código; pasarla a config/ si aparecen más casos.
    unrelated = (
        (pl.col("persona") == "richard-weber")
        & (pl.col("spider") == "openalex")
        & ((pl.col("titulo").str.to_lowercase() == "on the cover") | (pl.col("anio") < 1950))
    ).fill_null(False)
    df = df.filter(~unrelated).with_columns(
        doi=doi_limpio(pl.col("doi")),
        titulo_norm=pl.col("titulo").map_elements(norm_text, return_dtype=pl.String),
        tipo_publicacion=pl.col("tipo_publicacion").map_elements(
            lambda v: classify(v, TIPO_PUB), return_dtype=pl.String
        ),
        prio=prio_expr(),
    )
    # sin título normalizable (vacío, o solo caracteres no latinos) y sin DOI no hay con qué identificarla
    df = df.filter((pl.col("titulo_norm") != "") | pl.col("doi").is_not_null())
    df = df.sort("prio", maintain_order=True)  # estable: misma prioridad → orden de llegada (determinista)
    df = dedup.clave_publicacion(df)  # pub_key: misma obra entre fuentes y personas (ver dedup.py)
    # tipo: la versión publicada antes que el preprint con que se fusionó; "otro" solo si no hay nada mejor
    publicado, conocido = ~pl.col("tipo_publicacion").is_in(["otro", "preprint"]), pl.col("tipo_publicacion") != "otro"
    out = df.group_by("persona", "pub_key", maintain_order=True).agg(
        pl.col("titulo").first(),
        pl.col("anio").drop_nulls().first(),
        pl.coalesce(
            pl.col("tipo_publicacion").filter(publicado).first(),
            pl.col("tipo_publicacion").filter(conocido).first(),
            pl.lit("otro"),
        ).alias("tipo_publicacion"),
        pl.col("venue").drop_nulls().first(),
        pl.col("autores").filter(pl.col("autores").list.len() > 0).first(),
        pl.col("doi_grupo").first().alias("doi"),
        pl.col("url_destino").drop_nulls().first(),
        pl.col("estado").drop_nulls().first(),
        pl.col("citas").max(),
        pl.col("ids").unique().alias("ids"),
        # Indexación declarada por el portafolio U. de Chile (p. ej. "WOS/SCOPUS/UCH/VID").
        pl.col("ids").str.contains(r'"indexacion": "[^"]*WOS').any().alias("indexada_wos"),
        pl.col("ids").str.contains(r'"indexacion": "[^"]*SCOPUS').any().alias("indexada_scopus"),
        pl.col("spider").unique().sort().alias("fuentes"),
        pl.col("item_id").alias("item_ids"),
        pl.col("fusiones").first(),  # aristas de la obra completa (todas sus filas las comparten)
        pl.struct(
            titulo=pl.col("item_id").first(),
            anio=_de(pl.col("anio").is_not_null()),
            tipo_publicacion=pl.coalesce(_de(publicado), _de(conocido)),
            venue=_de(pl.col("venue").is_not_null()),
            autores=_de(pl.col("autores").list.len() > 0),
            doi=_de(pl.col("doi") == pl.col("doi_grupo")),  # el ítem que trae el DOI, no el que lo heredó
            url_destino=_de(pl.col("url_destino").is_not_null()),
            estado=_de(pl.col("estado").is_not_null()),
            citas=_de(pl.col("citas") == pl.col("citas").max()),
            indexada_wos=_de(pl.col("ids").str.contains(r'"indexacion": "[^"]*WOS')),
            indexada_scopus=_de(pl.col("ids").str.contains(r'"indexacion": "[^"]*SCOPUS')),
        ).alias("origen"),
    )
    # Lo que solo reporta OpenAlex puede ser un homónimo mal desambiguado.
    return out.with_columns(confianza=pl.when(pl.col("fuentes") == ["openalex"]).then(0.5).otherwise(1.0))


TRANSFORMS = {
    "persona": personas,
    "publicacion": publicaciones,
    "formacion": lambda df: df.with_columns(
        nivel=pl.col("grado").map_elements(lambda v: classify(v, NIVEL_FORMACION), return_dtype=pl.String)
    ),
    "proyecto": lambda df: (
        df.with_columns(
            codigo=pl.col("codigo").cast(pl.String).str.strip_chars(),
            programa=pl.concat_str("fuente", "titulo", separator=" ", ignore_nulls=True).map_elements(
                lambda v: classify(v, PROGRAMA), return_dtype=pl.String
            ),
        )
        .pipe(concursos)  # sin mirar el título: "Regular languages" no dice nada del instrumento
        .pipe(dedup.clave_proyecto)
        .pipe(roles)
    ),
    "dictacion": lambda df: df.with_columns(
        codigo_curso=pl.col("codigo_curso").cast(pl.String).str.to_uppercase().str.replace_all(r"\s+", ""),
        # Cada fuente nombra los semestres a su modo; el calendario chileno: 1er semestre = Otoño.
        semestre=pl.col("semestre").cast(pl.String).str.to_titlecase().replace(SEMESTRES),
    ).with_columns(curso_id=dedup.clave_curso()),
    "tesis": lambda df: df.with_columns(
        rol_norm=pl.col("rol").fill_null("").map_elements(lambda v: classify(v, ROL_TESIS), return_dtype=pl.String)
    ).pipe(dedup.clave_tesis),
}
# Campos que definen "la misma fila" para deduplicar (además de persona y tipo).
DEDUP_IGNORA = {"url", "spider", "run_id", "scraped_at", "observacion_id", "tipo", "item_id"}
# Procedencia de cada ítem bronze (item.parquet): gold la publica como ItemBronze.
PROCEDENCIA = ["item_id", "spider", "run_id", "persona", "url", "observacion_id", "scraped_at"]


CANDIDATO = {
    "tabla": pl.String,
    "item_a": pl.String,
    "item_b": pl.String,
    "similitud": pl.Float64,
    "diferencia": pl.String,
}


def build(destination: Path | None = None, selected: list[Path] | None = None) -> dict[str, int]:
    destination = destination or SILVER
    destination.mkdir(parents=True, exist_ok=True)
    out = {}
    items = []
    candidatos = []
    vistos: set[str] = set()  # textos principales del build, para avisar de revisiones que no calzan con nada
    dedup.recoger_candidatos()  # por si quedó algo de una corrida anterior en el mismo proceso
    for tipo, rows in load_bronze(selected).items():
        df = pl.DataFrame(rows, infer_schema_length=None)
        items.append(df.select(pl.col(c) if c in df.columns else pl.lit(None, pl.String).alias(c) for c in PROCEDENCIA))
        if tipo != "publicacion":
            # filas idénticas salvo procedencia → una, con todos sus ítems (la técnica queda la de la primera)
            claves = [c for c in df.columns if c not in DEDUP_IGNORA]
            df = df.group_by(claves, maintain_order=True).agg(pl.exclude(claves).first(), item_ids=pl.col("item_id"))
        antes = df.height
        if (campo := dedup.TEXTO.get(tipo)) in df.columns:
            vistos |= {norm_text(t) for t in df[campo].drop_nulls().unique().to_list()}
        # estable: misma prioridad → orden de llegada; la fusión toma cada campo de la fila más prioritaria
        df = df.with_columns(_prio=prio_expr()).sort("_prio", maintain_order=True).drop("_prio")
        df = dedup.aplicar(tipo, TRANSFORMS.get(tipo, lambda d: d)(df))
        df.write_parquet(destination / f"{tipo}.parquet")
        out[tipo] = df.height
        candidatos += dedup.recoger_candidatos()
        if "fusiones" in df.columns:
            # varias filas (personas) de una misma entidad comparten aristas: se cuentan una vez
            aristas = df["fusiones"].explode().drop_nulls().unique()
            por_regla = aristas.struct.field("regla").value_counts().rows()
            logger.bind(
                evento="dedup_aplicado", tipo=tipo, antes=antes, despues=df.height, reglas=dict(por_regla)
            ).info(f"{tipo}: {antes} → {df.height} filas, {aristas.len()} fusiones por heurística")
    item = (
        pl.concat(items, how="vertical_relaxed")
        if items
        else pl.DataFrame(schema=dict.fromkeys(PROCEDENCIA, pl.String))
    )
    item.write_parquet(destination / "item.parquet")
    for decision, pares in dedup.revisadas().items():
        for par in pares:
            if faltan := sorted(par - vistos):
                logger.bind(evento="revision_sin_efecto", decision=decision, faltan=faltan).warning(
                    f"config/fusiones_revisadas.yaml ({decision}): ningún registro tiene el texto {faltan}"
                )
    pl.DataFrame(candidatos, schema=CANDIDATO).write_parquet(destination / "candidato.parquet")
    if candidatos:
        logger.bind(evento="candidatos_fusion", n=len(candidatos)).info(
            f"{len(candidatos)} uniones dudosas quedan como candidatos (decidir en config/fusiones_revisadas.yaml)"
        )
    for stale in set(TIPOS) - set(out):  # no dejar parquet viejos de tipos que ya no vienen
        (destination / f"{stale}.parquet").unlink(missing_ok=True)
    return out
