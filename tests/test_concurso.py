"""Concurso de un proyecto: qué instrumento de Fondecyt es y de qué año, según la fuente y el código."""

import pytest
from test_nombres import _gold

from daii.silver.transform import concurso


@pytest.mark.parametrize(
    ("codigo", "financiamiento", "instrumento", "anio"),
    [
        # lo dice el código, aunque la página solo ponga "Fondecyt"
        ("1230456", "Fondecyt", "regular", 2023),
        ("3240123", "FONDECYT", "postdoctorado", 2024),
        ("11240123", "Fondecyt_Anid", "iniciacion", 2024),
        ("1-080019", "Fondecyt", "regular", 2008),
        ("1980909", "Fondecyt", "regular", 1998),
        ("1-93-0765", "Fondecyt", "regular", 1993),  # caso real: con dos guiones
        (None, "Fondecyt, desde el 1-12-2019", None, None),  # una fecha en el texto no es un código
        ("7100001", "Fondecyt", "cooperacion", 2010),
        # el largo distingue un Regular 2012 de una Iniciación 2025
        ("1125001", "Fondecyt", "regular", 2012),
        ("11250001", "Fondecyt", "iniciacion", 2025),
        # el código viene dentro del texto
        (None, "FONDECYT Regular 1250098", "regular", 2025),
        # lo dice el texto
        (None, "Fondecyt de Iniciación en Investigación 2025", "iniciacion", 2025),
        (None, "Fondecyt Regular", "regular", None),
        # si se contradicen, manda el código
        ("1230456", "Fondecyt de Iniciación 2021", "regular", 2023),
        # no se adivina
        ("1598741", "Google", None, None),  # la forma calza, pero no es Fondecyt
        ("1250001", None, None, None),
        # el año del texto vale si nombra un programa conocido; en «Horizon 2020» es parte del nombre
        (None, "Concurso IDeA I+D 2025", None, 2025),  # caso real
        ("1-2", "Proyectos ANID Chile - DFG Alemania 2022", None, 2022),
        (None, "Regular 2024", "regular", 2024),
        (None, "Horizon 2020 Marie Curie Postdoctoral Fellowship", "postdoctorado", None),
        (None, "Centro FONDAP 2013-2023", None, None),  # un período no dice de qué año es el concurso
        (None, "Project Ingeniería 2030", None, None),
        (None, "U-Inicia 2024", None, None),
        ("12500", "Fondecyt", None, None),
        ("1990001", "Fondecyt Regular 1999", "regular", 1999),
        ("1500001", "Fondecyt", None, None),  # sería el concurso 2050: el código está mal copiado
        (None, "Fondecyt Regular 2050", "regular", None),
    ],
)
def test_concurso(codigo, financiamiento, instrumento, anio):
    leido = concurso(codigo, financiamiento)
    assert (leido["instrumento"], leido["anio_concurso"]) == (instrumento, anio)


@pytest.mark.parametrize(
    ("codigo", "financiamiento", "programa"),
    [
        ("1230456", "Regular", "fondecyt"),  # la página nombra el instrumento, pero no el fondo
        ("11240123", "Iniciación en Investigación", "fondecyt"),
        (None, "Regular 1250098", "fondecyt"),  # el código viene dentro del texto
        (None, "Regular", None),  # sin código no hay prueba: queda lo que diga el texto
        ("1500001", "Regular", None),  # código mal copiado (sería el concurso 2050)
        ("1598741", "Google", None),  # la forma calza, pero nada nombra a Fondecyt
        ("1106400", "NSF Postdoctoral Fellowship", None),  # nombra a otro fondo, no solo el instrumento
        ("1106400", "Marie Curie, regular call", None),
        ("3240123", "Postdoctorado", "fondecyt"),
        ("1230456", "Concurso Regular 2023", "fondecyt"),
    ],
)
def test_un_codigo_fondecyt_tambien_dice_el_programa(codigo, financiamiento, programa):
    assert concurso(codigo, financiamiento).get("programa") == programa


def test_el_programa_no_contradice_al_instrumento(tmp_path, monkeypatch):
    p = {"tipo": "proyecto", "rol": "IR"}
    q = _gold(
        tmp_path,
        monkeypatch,
        {
            "orcid": [
                p | {"titulo": "A redes inventadas", "codigo": "1230456", "fuente": "Regular"},
                # «basal» en el título no lo vuelve PIA: manda el código
                p | {"titulo": "B metabolismo basal de peces", "codigo": "3240123", "fuente": "Postdoctorado"},
                p | {"titulo": "C sin código", "fuente": "Regular"},
            ]
        },
    )
    assert q("SELECT programa, instrumento, anio_concurso FROM proyecto ORDER BY titulo") == [
        ("fondecyt", "regular", 2023),
        ("fondecyt", "postdoctorado", 2024),
        ("otro", "regular", None),
    ]


def test_se_puede_contar_por_concurso_y_no_se_confunde_con_el_inicio(tmp_path, monkeypatch):
    p = {"tipo": "proyecto", "fuente": "Fondecyt", "rol": "IR"}
    q = _gold(
        tmp_path,
        monkeypatch,
        {
            "orcid": [
                p | {"titulo": "Uno", "codigo": "1230001", "anio_inicio": 2023},
                p | {"titulo": "Dos bien distinto", "codigo": "1230002", "anio_inicio": 2024},  # empezó después
                p | {"titulo": "Tres es otra cosa", "codigo": "11230003", "anio_inicio": 2023},
            ]
        },
    )
    assert q("SELECT COUNT(*) FROM proyecto WHERE instrumento = 'regular' AND anio_concurso = 2023") == [(2,)]
    assert q("SELECT anio_inicio, anio_concurso FROM proyecto WHERE codigo = '1230002'") == [(2024, 2023)]
    # el dato deducido también dice de qué ítem salió
    assert q("SELECT COUNT(*) FROM evidencia WHERE tabla = 'proyecto' AND campo = 'anio_concurso'") == [(3,)]


def test_el_concurso_sale_de_la_fuente_que_trae_el_codigo(tmp_path, monkeypatch):
    """Caso real: DashAI está en dos sitios y solo el menos prioritario escribe el código."""
    p = {"tipo": "proyecto", "titulo": "Plataforma inventada de aprendizaje automático"}
    q = _gold(
        tmp_path,
        monkeypatch,
        {
            "sitio_aidan_hogan": [p | {"fuente": "ANID IDeA I+D", "anio_inicio": 2025}],
            "orcid": [p | {"codigo": "I D25I10330", "fuente": "Subdirección de Investigación Aplicada"}],
        },
    )
    assert q("SELECT programa, instrumento, anio_concurso, financiamiento FROM proyecto") == [
        ("fondef", "idea_id", 2025, "ANID IDeA I+D")
    ]
    # los tres apuntan al ítem del código; el resto sigue saliendo de la fuente prioritaria
    campos = dict(q("SELECT campo, item_id FROM evidencia WHERE tabla = 'proyecto' AND campo != ''"))
    assert {campos[c] for c in ("programa", "instrumento", "anio_concurso")} == {"orcid/r1#1"}
    assert {campos[c] for c in ("titulo", "financiamiento", "anio_inicio")} == {"sitio_aidan_hogan/r1#1"}


def test_un_codigo_sin_anio_no_se_mezcla_con_el_de_otra_fuente(tmp_path, monkeypatch):
    p = {"tipo": "proyecto", "titulo": "Anillo inventado de física de plasmas"}
    q = _gold(
        tmp_path,
        monkeypatch,
        {"sitio_aidan_hogan": [p | {"fuente": "Fondecyt Regular 2014"}], "orcid": [p | {"codigo": "ACT1405"}]},
    )
    assert q("SELECT programa, instrumento, anio_concurso FROM proyecto") == [("pia", "anillo", None)]
