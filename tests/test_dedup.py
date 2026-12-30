"""silver/dedup.py: casos reales (gold del 2026-11-24), cada regla con un caso que fusiona y uno que no."""
# ruff: noqa: E501  (los casos son registros reales completos: partirlos los vuelve ilegibles)

from itertools import permutations

import polars as pl
import pytest

from daii.silver import dedup
from daii.silver.transform import publicaciones

PUB = {"url": "u", "run_id": "r", "scraped_at": "s", "tipo": "publicacion", "tipo_publicacion": None, "venue": None}
PUB |= {"autores": [], "url_destino": None, "estado": None, "citas": None, "ids": "{}"}


def _pubs(*rows: dict) -> pl.DataFrame:
    return publicaciones(
        pl.DataFrame([PUB | {"item_id": f"x#{i}"} | r for i, r in enumerate(rows)], infer_schema_length=None)
    )


def _aplicar(tipo: str, *filas: dict) -> pl.DataFrame:
    rows = [
        {"persona": "p", "spider": "s", "item_id": f"s/r#{i}", "item_ids": [f"s/r#{i}"]} | f
        for i, f in enumerate(filas)
    ]
    return dedup.aplicar(tipo, pl.DataFrame(rows, infer_schema_length=None))


def _reglas(df: pl.DataFrame) -> set[str]:
    return set(df["fusiones"].explode().drop_nulls().struct.field("regla"))


def test_similar_exige_mismos_numeros_y_palabras_parecidas():
    assert dedup.similar(
        "A Particle Filter Framework for Failure Prognosis", "A Particle Filtering Framework for Failure Prognosis"
    )
    assert dedup.similar("Gradual Probabilistic Lambda Calculus", "A Gradual Probabilistic Lambda Calculus")
    assert not dedup.similar("Transient Discovery Report for 2018-02-14", "Transient Discovery Report for 2018-04-21")
    assert not dedup.similar(
        "WWW2011 Tutorial on Scalable Integration of Linked Data",
        "ISWC2011 Tutorial on Scalable Integration of Linked Data",
    )
    assert not dedup.similar(
        "Simple Low-Overhead Communication-Efficient String Reconciliation",
        "Improved Low-Overhead Communication-Efficient String Reconciliation",
    )
    assert not dedup.similar("Preface", "Prefaces")  # títulos cortos: solo igualdad


# fmt: skip


def test_doi_escrito_distinto_es_la_misma_obra():
    out = _pubs(
        {"persona": "a", "spider": "x", "titulo": "A Zipf-Like Distant Supervision Approach", "anio": 2012, "doi": "10.1007/978-3-642-34109-0_15"},
        {"persona": "a", "spider": "y", "titulo": "A zipf-like distant supervision approach", "anio": 2012, "doi": "https://doi.org/10.1007/978-3-642-34109-0-15/pdf"},
    )  # fmt: skip
    assert out.height == 1 and out["pub_key"][0] == "10.1007/978-3-642-34109-0_15"
    assert _reglas(out) == {"doi_canonico"}


def test_arxiv_se_fusiona_con_la_version_publicada():
    out = _pubs(
        {"persona": "a", "spider": "dblp", "titulo": "Emotion Intensities in Tweets", "anio": 2017, "doi": "10.48550/arXiv.1708.03696", "tipo_publicacion": "informal"},
        {"persona": "a", "spider": "openalex", "titulo": "Emotion Intensities in Tweets", "anio": 2017, "doi": "10.18653/v1/s17-1007", "tipo_publicacion": "proceedings-article"},
        {"persona": "b", "spider": "orcid", "titulo": "Emotion intensities in tweets.", "anio": 2017, "doi": None},
    )  # fmt: skip
    assert out["pub_key"].unique().to_list() == ["10.18653/v1/s17-1007"]
    assert out.filter(pl.col("persona") == "a")["tipo_publicacion"][0] == "conferencia"  # no "preprint"
    assert out["doi"].unique().to_list() == ["10.18653/v1/s17-1007"]
    assert _reglas(out) == {"arxiv_titulo", "titulo_sin_doi"}


def test_dos_dois_reales_nunca_se_fusionan():
    out = _pubs(
        {"persona": "a", "spider": "x", "titulo": "Determining Word-Emotion Associations from Tweets by Multi-label Classification", "anio": 2016, "doi": "10.1109/wi.2016.0091"},
        {"persona": "a", "spider": "y", "titulo": "Determining Word--Emotion Associations from Tweets by Multi-Label Classification", "anio": 2016, "doi": "10.1109/wi.2016.90"},
        {"persona": "a", "spider": "z", "titulo": "Determining word emotion associations from tweets by multi-label classification", "anio": 2016, "doi": None},
    )  # fmt: skip
    # el título sin DOI es ambiguo (dos DOIs): no se le asigna a ninguno
    assert sorted(out["pub_key"]) == ["10.1109/wi.2016.0091", "10.1109/wi.2016.90", "t:determining word emotion associations from tweets by multi label classification"]  # fmt: skip


def test_palabras_distintivas_impiden_fusion_difusa():
    paper = "Application of Graph Neural Networks for Representing and Analyzing Internet Topology via the BGP Protocol"
    assert not dedup.similar(
        paper,
        "Poster: Application of Graph Neural Networks for Representing and Analyzing the Internet Topology via the BGP Protocol",
    )
    assert dedup.similar(
        paper,
        "Application of Graph Neural Networks for Representing and Analyzing the Internet Topology via the BGP Protocol",
    )


def _revisadas(monkeypatch, *pares: tuple[str, str, str]) -> None:
    yaml = {"pares": [{"a": a, "b": b, "decision": d} for a, b, d in pares]}
    monkeypatch.setattr(dedup.config, "fusiones_revisadas", lambda: yaml)


ADOLESCENT = "Adolescent Cognition in the Era of Generative AI: Unveiling the Cognitive Consequences of Human–LLM Interaction in High-School Students"
ADOLESCENT_LANG = "Adolescent Language and Cognition in the Era of Generative AI: Unveiling the Cognitive Consequences of Human¿LLM Interaction in High-School Students"


def test_dudoso_solo_si_agrega_palabras_con_contenido():
    n = dedup.norm_text
    assert dedup.dudoso(n(ADOLESCENT), n(ADOLESCENT_LANG)) == "language"
    assert (
        dedup.dudoso(n("Gradual Probabilistic Lambda Calculus"), n("A Gradual Probabilistic Lambda Calculus")) is None
    )
    assert dedup.dudoso(n("A Particle Filter Framework"), n("A Particle Filtering Framework")) is None


def test_union_dudosa_queda_como_candidato_hasta_que_se_decide(monkeypatch):
    _revisadas(monkeypatch)
    filas = ({"titulo": ADOLESCENT}, {"titulo": ADOLESCENT_LANG, "codigo": "X123456"}, {"titulo": ADOLESCENT_LANG})
    dedup.recoger_candidatos()
    out = _proyectos(*filas)
    # la fila sin código con el mismo título no la vuelve a juntar con la otra
    assert out["clave"].to_list() == ["t:" + dedup.norm_text(ADOLESCENT), "X123456", "X123456"]
    assert _reglas(out) == {"titulo_sin_codigo"}
    [c] = dedup.recoger_candidatos()
    assert (c["tabla"], c["item_a"], c["diferencia"]) == ("proyecto", "s/r#0", "language") and 0.95 <= c[
        "similitud"
    ] < 1

    _revisadas(monkeypatch, (ADOLESCENT.upper(), ADOLESCENT_LANG, "fusionar"))
    out = _proyectos(*filas)
    assert out["clave"].n_unique() == 1 and "revisada" in _reglas(out)
    assert dedup.recoger_candidatos() == []


def test_separar_deshace_una_fusion_segura(monkeypatch):
    area, otra = {"nombre": "Knowledge Graphs and Semantic Web"}, {"nombre": "Knowledge Graph and Semantic Web"}
    _revisadas(monkeypatch)
    assert _aplicar("area", area, otra).height == 1
    _revisadas(monkeypatch, ("knowledge graph and semantic web", "Knowledge Graphs and Semantic Web", "separar"))
    assert _aplicar("area", area, otra).height == 2


def test_por_persona_candidato_y_separar_no_se_rehacen_con_una_tercera_fila(monkeypatch):
    _revisadas(monkeypatch)
    dedup.recoger_candidatos()
    a = {"nombre": "Knowledge Graphs and Semantic Web Technologies for Data Integration"}
    b = {"nombre": "Knowledge Graphs and Semantic Web Technologies for Data Integration Chile"}
    out = _aplicar("area", a, b, b | {"spider": "otra"})
    assert out["nombre"].to_list() == [a["nombre"], b["nombre"]]  # la copia de b se une a b, no a a
    assert {c["diferencia"] for c in dedup.recoger_candidatos()} == {"chile"}

    g, gs, gss = (
        {"nombre": n}
        for n in (
            "Knowledge Graph and Semantic Web",
            "Knowledge Graphs and Semantic Web",
            "Knowledge Graphs and Semantic Webs",
        )
    )
    assert _aplicar("area", g, gs, gss).height == 1
    _revisadas(monkeypatch, (g["nombre"], gs["nombre"], "separar"))
    assert _aplicar("area", g, gs, gss).height == 2  # la tercera, typo de ambas, no los vuelve a juntar


def test_revision_no_separa_el_mismo_doi(monkeypatch):
    _revisadas(monkeypatch, ("Titulo uno de la obra", "Otro titulo distinto", "separar"))
    out = _pubs(
        {"persona": "a", "spider": "x", "titulo": "Titulo uno de la obra", "anio": 2020, "doi": "10.1007/978-3-642-34109-0_15"},
        {"persona": "a", "spider": "y", "titulo": "Otro titulo distinto", "anio": 2020, "doi": "10.1007/978-3-642-34109-0-15"},
    )  # fmt: skip
    assert out.height == 1 and _reglas(out) == {"doi_canonico"}


def test_distintivas_toleran_plural():
    assert dedup.similar("Immune Response to Viral Infection in Mice", "Immune Responses to Viral Infection in Mice")


def test_revisadas_del_repo_es_valido(monkeypatch):
    dedup.revisadas()  # lanza ValueError si un par está incompleto, repetido en ambas decisiones o con textos iguales
    _revisadas(monkeypatch, ("uno dos tres", "uno dos cuatro", "quizas"))
    with pytest.raises(ValueError):
        dedup.revisadas()


def test_titulo_difuso_une_y_registra_similitud():
    out = _pubs(
        {"persona": "a", "spider": "x", "titulo": "A Particle Filter Framework for Failure Prognosis", "anio": 2005, "doi": None},
        {"persona": "b", "spider": "y", "titulo": "A Particle Filtering Framework for Failure Prognosis", "anio": 2006, "doi": None},
        {"persona": "b", "spider": "y", "titulo": "A Particle Filtering Framework for Failure Prognosis", "anio": 2015, "doi": "10.1/otra"},
    )  # fmt: skip
    # año a ±1: las dos primeras; la de 2015 tiene DOI propio y su título exacto ya está tomado por la de 2006
    aristas = out["fusiones"].explode().drop_nulls().unique()
    difusas = aristas.filter(aristas.struct.field("regla") == "titulo_difuso")
    assert difusas.len() == 1 and 0.95 <= difusas.struct.field("similitud")[0] < 1


def test_formacion_mismo_nivel_anio_e_institucion():
    waikato = {"nivel": "doctorado", "anio": 2017, "institucion": "University of Waikato"}
    out = _aplicar(
        "formacion",
        waikato | {"grado": "PhD. Computer Science"},
        waikato | {"grado": "PhD"},
        waikato | {"grado": "Doctor", "institucion": None},
        {"grado": "Doctorado en Matemáticas Aplicadas", "nivel": "doctorado", "anio": 2005, "institucion": "École Polytechnique, Francia"},
        {"grado": "Doctorado en Modelado Matemático", "nivel": "doctorado", "anio": 2005, "institucion": "Universidad de Chile"},
        {"grado": "Computer Science Engineer", "nivel": "titulo_profesional", "anio": 2010, "institucion": "Universidad de Chile"},
        {"grado": "Ingeniero Civil Industrial", "nivel": "titulo_profesional", "anio": 2010, "institucion": "University of Chile"},
    )  # fmt: skip
    assert out.height == 5
    fusion = out.filter(pl.col("anio") == 2017)
    assert fusion["grado"][0] == "PhD. Computer Science" and len(fusion["item_ids"][0]) == 3
    assert fusion["origen"][0]["institucion"] == "s/r#0" and fusion["origen"][0]["grado"] == "s/r#0"
    assert out.filter(pl.col("anio") == 2005)["origen"].null_count() == 2  # sin fusión no hay origen por campo


def test_distincion_otorgante_contenido_y_anios_distintos():
    out = _aplicar(
        "distincion",
        {"nombre": "Best Poster Award", "otorgante": "16th International Semantic Web Conference in 2017", "anio": 2017},
        {"nombre": "Best Poster Award", "otorgante": "16th International Semantic Web Conference", "anio": 2017},
        *({"nombre": "Google Research Award para América Latina", "otorgante": None, "anio": a} for a in (2016, 2017, 2019)),
    )  # fmt: skip
    assert out.height == 4


def test_actividad_ignora_url_y_respeta_fecha_y_rol():
    jornada = {"tipo_actividad": "divulgacion", "titulo": "Jornadas de Mecánica Computacional", "fecha": "05/10/2023 - 06/10/2023", "rol": "Responsable Principal"}  # fmt: skip
    out = _aplicar(
        "actividad",
        *(jornada | {"url_destino": f"https://siembraabierta.uchile.cl/initiatives/{n}"} for n in (14317, 14318, 14319)),
        {"tipo_actividad": "comite_programa", "titulo": "AAAI", "fecha": "2013, 2015, 2021", "rol": "PC Memberships", "url_destino": None},
        {"tipo_actividad": "comite_programa", "titulo": "AAAI", "fecha": "2024–2026", "rol": "SPC Memberships", "url_destino": None},
    )  # fmt: skip
    assert out.height == 3 and out["url_destino"][0].endswith("14317")


def test_afiliacion_no_une_cargos_distintos():
    uch = {"organizacion": "Universidad de Chile", "hasta": None, "url_organizacion": None}
    out = _aplicar(
        "afiliacion",
        uch | {"rol": "Professor of Electrical Engineering", "desde": None},
        uch | {"rol": "Assistant Professor of Electrical Engineering", "desde": "March 1998"},
        uch | {"rol": "Professor of Electrical Engineering", "desde": "2011", "url_organizacion": "https://ror.org/x"},
    )
    assert out.height == 2


def test_una_fila_comodin_no_encadena_registros_distintos():
    # sin fechas es compatible con ambos períodos, pero 2005–2010 y 2015–2020 no son el mismo cargo
    uch = {"organizacion": "Universidad de Chile", "rol": "Profesor", "url_organizacion": None}
    out = _aplicar(
        "afiliacion",
        uch | {"desde": None, "hasta": None},
        uch | {"desde": "2005", "hasta": "2010"},
        uch | {"desde": "2015", "hasta": "2020"},
    )
    assert out.height == 2 and sorted(out["desde"].drop_nulls()) == ["2005", "2015"]


def test_dictacion_une_roles_del_mismo_curso_y_semestre():
    curso = {"curso_id": "FI2001", "nombre_curso": "Mecánica", "anio": 2026, "semestre": "Primavera"}
    out = _aplicar(
        "dictacion",
        curso | {"rol": "Profesor Coordinador · PREGRADO", "institucion": "Facultad de Ciencias Físicas y Matemáticas"},
        curso | {"rol": "Profesor de Cátedra · PREGRADO", "institucion": "Facultad de Ciencias Físicas y Matemáticas"},
        curso | {"rol": "Profesor de Cátedra · PREGRADO", "institucion": "Campus Juan Gómez Millas"},
        curso | {"curso_id": "CI41C", "nombre_curso": "Hidrología", "rol": None, "institucion": None},
        curso | {"curso_id": "CI5101", "nombre_curso": "Hidrología", "rol": None, "institucion": None},  # el código manda
    )  # fmt: skip
    assert out.height == 3
    fi = out.filter(pl.col("curso_id") == "FI2001")
    assert fi["rol"][0] == "Profesor Coordinador · PREGRADO; Profesor de Cátedra · PREGRADO"
    assert fi["institucion"][0] == "Facultad de Ciencias Físicas y Matemáticas"


def test_perfil_misma_url_con_y_sin_identificador():
    out = _aplicar(
        "perfil",
        {"plataforma": "dblp", "url_destino": "https://dblp.org/pid/04/8612.html", "identificador": None},
        {"plataforma": "dblp", "url_destino": "http://dblp.org/pid/04/8612.html/", "identificador": "04/8612"},
        {"plataforma": "dblp", "url_destino": "http://www.informatik.uni-trier.de/~ley/db/indices/a-tree/h/Hogan:Aidan.html", "identificador": None},
    )  # fmt: skip
    assert out.height == 2 and out["identificador"][0] == "04/8612"


def _proyectos(*filas: dict) -> pl.DataFrame:
    base = {"persona": "p", "codigo": None, "anio_inicio": None, "anio_fin": None}
    rows = [base | {"item_id": f"s/r#{i}"} | f for i, f in enumerate(filas)]
    return dedup.clave_proyecto(pl.DataFrame(rows, infer_schema_length=None))


def test_proyecto_codigo_canonico_sufijo_y_sin_codigo():
    out = _proyectos(
        {"titulo": "DashAI: plataforma no-code de aprendizaje automático"},
        {"titulo": "DashAI: Plataforma No-code de Aprendizaje Automático", "codigo": "I D25I10330"},
        {"titulo": "DashAI: Plataforma No-code de Aprendizaje Automático", "codigo": "ID25I10330"},
        {"titulo": "Instituto Sistemas Complejos de Ingeniería", "codigo": "PIA AFB230002"},
        {"titulo": "Instituto Sistemas Complejos de Ingeniería", "codigo": "AFB230002"},
        {"titulo": "Instituto Sistemas Complejos de Ingeniería", "codigo": "P-05-004-F"},
        {"titulo": "Basal Excellence Center \"Center for Mathematical Modeling\"", "codigo": "PFB03, AFB170001"},
        {"titulo": "BASAL Excellence Center “Center for Mathematical Modeling”", "codigo": "Basal Grant FB210005"},
    )  # fmt: skip
    assert out["clave"].to_list() == ["I D25I10330"] * 3 + ["PIA AFB230002"] * 2 + ["P-05-004-F", "PFB03, AFB170001", "Basal Grant FB210005"]  # fmt: skip
    assert _reglas(out) == {"codigo_canonico", "titulo_sin_codigo", "codigo_sufijo"}


def test_proyecto_mismo_titulo_en_periodos_separados_no_se_une():
    """Una colaboración que se repite años después es otro proyecto (visto en un sitio personal, sin códigos)."""
    t = "Ecosistemas microbianos y ambientales"
    out = _proyectos(
        {"titulo": t, "anio_inicio": 2014, "anio_fin": 2017},
        {"titulo": t, "anio_inicio": 2010, "anio_fin": 2012},
        {"titulo": t, "anio_inicio": 2014, "anio_fin": 2018},  # se cruza con el primero: es el mismo
    )
    a, b, c = out["clave"].to_list()
    assert a == c != b


def test_proyecto_se_une_si_los_periodos_se_tocan_o_falta_alguno():
    t = "Ecosistemas microbianos y ambientales"
    out = _proyectos(
        {"titulo": t, "anio_inicio": 2014, "anio_fin": 2017},
        {"titulo": t, "anio_inicio": 2017, "anio_fin": 2019},
        {"titulo": t, "anio_inicio": 2015},
    )
    assert out["clave"].to_list() == ["t:ecosistemas microbianos y ambientales"] * 3


def _periodo(inicio: int | None, fin: int | None, **campos) -> dict:
    return {"titulo": "Ecosistemas microbianos y ambientales", "anio_inicio": inicio, "anio_fin": fin} | campos


def test_proyecto_con_codigo_en_dos_periodos_se_une_si_alguno_se_toca():
    out = _proyectos(
        _periodo(2018, 2019, codigo="11161026"),
        _periodo(2016, 2016, codigo="11161026"),
        _periodo(2018, 2019),  # basta con que se toque con uno de los dos
        _periodo(2010, 2012),  # no se toca con ninguno
    )
    a, b, c, d = out["clave"].to_list()
    assert a == b == c == "11161026" != d


@pytest.mark.parametrize("orden", list(permutations(range(4))))
def test_proyecto_agrupa_igual_en_cualquier_orden(orden):
    """Tres períodos encadenados son un proyecto; el que empieza después de todos, otro."""
    filas = [_periodo(2010, 2012), _periodo(2012, 2014), _periodo(2014, 2016), _periodo(2018, 2019)]
    claves = _proyectos(*(filas[i] for i in orden))["clave"].to_list()
    t = "t:ecosistemas microbianos y ambientales"
    assert [claves[orden.index(i)] for i in range(4)] == [f"{t}|2010"] * 3 + [f"{t}|2018"]


def test_proyecto_vigente_no_se_une_a_uno_que_termino_antes():
    a, b = _proyectos(_periodo(2010, 2012), _periodo(2020, None))["clave"].to_list()
    assert a != b
    # sin término, sigue abierto: se toca con todo lo que termine después de su inicio
    a, b = _proyectos(_periodo(2010, None), _periodo(2020, 2022))["clave"].to_list()
    assert a == b


def test_proyecto_con_errata_se_une_al_del_mismo_periodo():
    errata = "Ecosistemas microbianos y ambientale"
    a, b, c = _proyectos(_periodo(2010, 2012), _periodo(2014, 2017), _periodo(2014, 2017, titulo=errata))[
        "clave"
    ].to_list()
    assert a != b == c
    # si no se toca con ninguno, tampoco basta con que el título sea casi igual
    a, b = _proyectos(_periodo(2010, 2012), _periodo(2014, 2017, titulo=errata))["clave"].to_list()
    assert a != b


def test_proyecto_mismo_codigo_manda_sobre_los_periodos():
    out = _proyectos(
        {"titulo": "Uno", "codigo": "11161026", "anio_inicio": 2018, "anio_fin": 2019},
        {"titulo": "Uno", "codigo": "11161026", "anio_inicio": 2016, "anio_fin": 2016},
    )
    assert out["clave"].to_list() == ["11161026"] * 2


def _tesis(*filas: dict) -> pl.DataFrame:
    base = {"persona": "p", "titulo": None, "anio": None, "estudiante": None, "nivel": None}
    return dedup.clave_tesis(pl.DataFrame([base | {"item_id": f"s/r#{i}"} | f for i, f in enumerate(filas)]))


def test_tesis_titulo_anio_cercano_y_estudiante_sin_titulo():
    out = _tesis(
        {"titulo": "Gradual System F", "anio": 2023, "estudiante": "Elizabeth Labrada", "nivel": "PhD"},
        {"titulo": "Gradual system F", "anio": 2022},
        {"titulo": "A Compact and Dynamic Caching System for RDF Graph Databases", "anio": 2024, "estudiante": "Cristóbal Miranda", "nivel": "Magíster"},
        {"estudiante": "Cristóbal Miranda", "nivel": "Masters in Computer Science"},
        {"titulo": "Identificación de daño en placas tipo sándwich", "anio": 2016, "estudiante": "Seguel Plaza, Francisco Javier"},
        {"titulo": "Caracterización experimental de las vibraciones", "anio": 2014, "estudiante": "Seguel Plaza, Francisco Javier"},
        {"estudiante": "Paloma Pérez", "anio": 2011, "nivel": "B.Sc."},
        {"estudiante": "Paloma Pérez", "anio": 2018, "nivel": "B.Sc."},
        {"anio": 2020}, {"anio": 2020},  # sin título ni estudiante: nada las identifica
    )  # fmt: skip
    c = out["clave"].to_list()
    assert c[0] == c[1] and c[2] == c[3] and len(set(c[4:])) == 6
    assert _reglas(out) == {"titulo_anio_cercano", "estudiante_sin_titulo"}
