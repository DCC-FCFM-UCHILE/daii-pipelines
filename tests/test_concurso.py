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
        ("ID25I10330", "FONDEF IDeA I+D 2025", None, None),
        (None, "Project Ingeniería 2030", None, None),
        (None, "U-Inicia 2024", None, None),
        ("12500", "Fondecyt", None, None),
        ("1990001", "Fondecyt Regular 1999", "regular", 1999),
        ("1500001", "Fondecyt", None, None),  # sería el concurso 2050: el código está mal copiado
        (None, "Fondecyt Regular 2050", "regular", None),
    ],
)
def test_concurso(codigo, financiamiento, instrumento, anio):
    assert concurso(codigo, financiamiento) == {"instrumento": instrumento, "anio_concurso": anio}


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
