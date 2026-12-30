"""Códigos con letras (ID25I10330, EQM160122...): dicen programa, instrumento y año del concurso."""

import re

import pytest
from test_nombres import _gold

from daii.silver.transform import FAMILIAS, PROGRAMA, classify, familia, familia_en_texto


@pytest.mark.parametrize(
    ("codigo", "programa", "instrumento", "anio"),
    [
        ("ID25I10330", "fondef", "idea_id", 2025),
        ("I D25I10330", "fondef", "idea_id", 2025),  # mal espaciado en una página real
        ("ID17I10140", "fondef", "idea_dos_etapas", 2017),
        ("ID17I20140", "fondef", "idea_dos_etapas", 2017),
        ("IT23I0012", "fondef", "idea_it", 2023),
        ("TA24I10053", "fondef", "idea_ta", 2024),
        ("D96I1022", "fondef", "investigacion_desarrollo", 1996),  # dos cifras altas: siglo XX
        ("VIU14E075", "fondef", "viu", 2014),
        ("EQM-120111", "fondequip", "equipamiento_mediano", 2012),
        ("EQY200021", "fondequip", "equipamiento_mayor", 2020),
        ("ATE230035", "pia", "anillo", 2023),
        ("ACT1405", "pia", "anillo", None),  # numeración antigua: no se lee el año
        ("AFB180003", "pia", "basal", 2018),
        ("FB016", "pia", "basal", None),
        ("NCN2024_068", "milenio", "nucleo", 2024),
        ("NCN17_129", "milenio", "nucleo", 2017),
        ("NCS2025_12", "milenio", "nucleo", 2025),
        ("ICN2021_004", "milenio", "instituto", 2021),
        ("1522A0006", "fondap", "centro_fondap", 2022),
        ("REDES130053", "pci", "redes", 2013),
        ("AMSUD240023", "pci", "amsud", 2024),
        ("STIC2020002", "pci", "amsud", 2020),
        ("BMBF20140019", "pci", "bmbf", 2014),
        ("PIA/ACT192015", "pia", "anillo", 2019),  # con el programa delante
    ],
)
def test_familia(codigo, programa, instrumento, anio):
    assert familia(codigo) == {"programa": programa, "instrumento": instrumento, "anio_concurso": anio}


@pytest.mark.parametrize(
    "codigo",
    [
        "IDI23I10423",  # sobra una letra: no se adivina
        "14I10063",  # faltan las letras
        "1230456",  # Fondecyt: lo lee `concurso`
        "11IDL1-10409",  # CORFO: sin base para comprobarlo
        "D10ER-1008",
        "D13R20035",  # la R es a veces de Fondef y a veces del Programa Regional
        "2019-056",
        "ID25",
        "",
        None,
    ],
)
def test_familia_no_adivina(codigo):
    assert familia(codigo) is None


@pytest.mark.parametrize(
    ("texto", "programa", "anio"),
    [
        ("FONDEF VIU23P 0110", "fondef", 2023),  # casos reales, sin código aparte
        ("Technological Research Fondef IDeA 2023 - IT23I0012", "fondef", 2023),
        ("Proyecto PIA/ACT192015, Conicyt", "pia", 2019),
    ],
)
def test_familia_dentro_del_texto(texto, programa, anio):
    leido = familia_en_texto(texto)
    assert leido and (leido["programa"], leido["anio_concurso"]) == (programa, anio)


@pytest.mark.parametrize("texto", ["Research Act 2020", "ECOS/Conicyt", "Fondecyt Regular 2024", "FB 2014", "", None])
def test_familia_dentro_del_texto_no_adivina(texto):
    assert familia_en_texto(texto) is None


def test_cada_codigo_calza_con_una_sola_familia():
    ejemplos = ["ID25I10330", "ID17I20140", "IT23I0012", "ACT1405", "ACT192015", "FB016", "FB210005", "NCN2024068"]
    for e in ejemplos:
        assert sum(bool(re.fullmatch(patron, e)) for patron, _, _ in FAMILIAS) == 1, e


def test_anillo_y_basal_son_instrumentos_del_pia():
    assert classify("Proyecto Basal AMTC", PROGRAMA) == classify("Anillo de Investigación", PROGRAMA) == "pia"
    # FONDAP es otro programa, aunque también financie «centros de excelencia»
    assert classify("Concurso Apoyo a Centros de Excelencia FONDAP", PROGRAMA) == "fondap"


def test_el_codigo_corrige_el_programa(tmp_path, monkeypatch):
    p = {"tipo": "proyecto", "rol": "IR"}
    q = _gold(
        tmp_path,
        monkeypatch,
        {
            "orcid": [
                p | {"titulo": "A uno", "codigo": "ID25I10328", "fuente": "Subdirección de Investigación Aplicada"},
                p | {"titulo": "B otro tema", "codigo": "AFB230002", "fuente": "ANID PIA"},
                p | {"titulo": "C centro basal inventado"},  # sin código ni fondo: lo dice el título
                p | {"titulo": "D sin relación", "codigo": "1230456", "fuente": "Fondecyt"},
                p | {"titulo": "E extranjero", "codigo": "2019-056", "fuente": "Swedish Research Council"},
                p | {"titulo": "F código en el texto", "fuente": "FONDEF VIU23P 0110"},
            ]
        },
    )
    assert q("SELECT programa, instrumento, anio_concurso FROM proyecto ORDER BY titulo") == [
        ("fondef", "idea_id", 2025),
        ("pia", "basal", 2023),
        ("pia", "basal", None),
        ("fondecyt", "regular", 2023),
        ("otro", None, None),
        ("fondef", "viu", 2023),
    ]
