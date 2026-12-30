"""Rol de una persona en un proyecto: una fila por rol, con un código, y en `evidencia` lo que dijo cada página."""

import sqlite3

import pytest
from test_nombres import _gold

from daii.explorar import datos as explorador
from daii.gold import load
from daii.silver.transform import rol_proyecto, roles_proyecto


@pytest.mark.parametrize(
    ("texto", "programa", "rol"),
    [
        ("PI", "pia", "investigador_principal"),
        ("As Principal Investigator", "otro", "investigador_principal"),
        ("INVESTIGADOR PRINCIPAL", "fondef", "investigador_principal"),
        ("Investigadora Principal", "milenio", "investigador_principal"),
        ("Main researcher", "otro", "investigador_principal"),
        # en Fondecyt quien lidera es el «Investigador Responsable»: «PI» es otra forma de decirlo
        ("PI", "fondecyt", "investigador_responsable"),
        ("Investigador Responsable", "fondecyt", "investigador_responsable"),
        ("IR", "fondecyt", "investigador_responsable"),
        ("responsible - IP", "otro", "investigador_responsable"),
        ("Co-PI", "fondecyt", "coinvestigador"),
        ("Co-investigator (Co-PI)", "corfo", "coinvestigador"),
        ("co - IP", "otro", "coinvestigador"),
        ("Principal Co-Investigator", "pia", "coinvestigador"),
        ("Coinvestigadora", "otro", "coinvestigador"),
        ("Co-Principal Investigator", "fondecyt", "coinvestigador"),
        ("Co-Principal Investigator", "pia", "coinvestigador"),
        ("Co-IR", "fondecyt", "coinvestigador"),
        ("Co-responsable", "fondecyt", "coinvestigador"),
        ("Project director", "otro", "director"),
        ("DIRECCION GENERAL DEL PROYECTO", "fondef", "director"),
        ("Directora", "pia", "director"),
        ("Director Alterno", "fondef", "director_alterno"),
        ("Directora alterna", "fondef", "director_alterno"),
        ("Director(alternate)", "fondef", "director_alterno"),
        ("Vice-director", "fondef", "director_alterno"),
        ("deputy director & senior investigator", "fondef", "director_alterno"),
        ("Associate Researcher", "pia", "investigador_asociado"),
        ("Investigador/a Asociado/a", "milenio", "investigador_asociado"),
        # no se adivina
        ("Researcher", "otro", "otro"),
        ("PhD Researcher", "otro", "otro"),
        ("Co-director", "corfo", "otro"),
        ("PO", "fondecyt", "otro"),
        ("  ", "fondecyt", "sin_informar"),
        (None, "fondecyt", "sin_informar"),
        # quien reemplaza no es el titular del cargo
        ("Director Adjunto", "otro", "director_alterno"),
        ("Director(a) adjunto(a)", "otro", "director_alterno"),
        ("Directora suplente", "otro", "director_alterno"),
        ("Investigador Responsable Suplente", "milenio", "otro"),
        ("Coordinador Alterno", "fondequip", "otro"),
        ("Director Subrogante", "otro", "director_alterno"),
        ("Directora (S)", "otro", "director_alterno"),
        ("Director Interino", "otro", "director_alterno"),
        ("Director Científico Adjunto", "otro", "director_alterno"),
        ("Adjunto al Director", "otro", "director_alterno"),
        ("Acting Director", "otro", "director_alterno"),
        ("Investigadora Responsable Subrogante", "fondecyt", "otro"),
        ("Coordinadora Adjunta", "fondequip", "otro"),
        # la palabra se parece, pero sí es quien dirige
        ("Director de Energías Alternativas", "otro", "director"),
        ("Director Científico", "otro", "director"),
        # cargos de otros programas: Fondequip, redes, Milenio, FONDAP y Fondecyt de Postdoctorado
        ("Coordinador(a) Responsable", "fondequip", "coordinador"),
        ("foreign coordinator", "otro", "coordinador"),
        ("Investigador/a Patrocinante", "fondecyt", "investigador_patrocinante"),
        ("Sponsoring Researcher", "fondecyt", "investigador_patrocinante"),
        ("Investigadora Adjunta", "milenio", "investigador_adjunto"),
        ("Adjunct researcher", "fondecyt", "investigador_adjunto"),
        ("Investigador(a) Joven", "milenio", "investigador_joven"),
        ("Young Researcher", "otro", "investigador_joven"),
        ("Postdoctoral Researcher", "otro", "postdoctorado"),
        ("Investigador Postdoctoral", "fondap", "postdoctorado"),
        ("Alumno tesista", "fondecyt", "tesista"),
        ("PhD Student", "fondecyt", "tesista"),
        ("MSc. Student", "milenio", "tesista"),
        ("Estudiante de magíster", "pia", "tesista"),
        # el concurso Fondecyt de Postdoctorado no dice el rol: ahí el postdoctorado es el responsable
        ("Fondecyt Postdoctoral Fellow", "fondecyt", "otro"),
    ],
)
def test_rol_proyecto(texto, programa, rol):
    assert rol_proyecto(texto, {programa}) == rol


@pytest.mark.parametrize(
    ("texto", "programa", "roles"),
    [
        ("Director e Investigador Principal", "pia", ["director", "investigador_principal"]),
        ("Co-investigadora y Directora Alterna", "pia", ["coinvestigador", "director_alterno"]),
        ("Director, IR", "fondecyt", ["director", "investigador_responsable"]),
        ("PI & Principal Investigator", "pia", ["investigador_principal"]),  # sinónimos: un solo rol
        # lo que sobra no es otro rol
        ("deputy director & senior investigator", "fondef", ["director_alterno"]),  # caso real
        ("Director de Investigación y Desarrollo", "otro", ["director"]),
        ("Investigador/a Asociado/a", "pia", ["investigador_asociado"]),
        ("Asesor y colaborador", "otro", ["otro"]),
        (None, "otro", ["sin_informar"]),
    ],
)
def test_un_texto_puede_decir_varios_roles(texto, programa, roles):
    assert roles_proyecto(texto, {programa}) == roles


def test_dos_roles_en_un_texto_son_dos_filas(tmp_path, monkeypatch):
    q = _gold(tmp_path, monkeypatch, {"orcid": [P | {"rol": "Director e Investigador Principal"}]})
    assert q(ROLES) == [("director",), ("investigador_principal",)]
    # las dos filas muestran el texto completo de la página
    texto = "Director e Investigador Principal"
    assert q(DICHOS) == [("director", "orcid/r1#1", texto), ("investigador_principal", "orcid/r1#1", texto)]


@pytest.mark.parametrize(
    ("programa", "inicio", "rol"),
    [
        ("milenio", 2009, "investigador_asociado"),  # había además «asociado clave»: no se sabe cuál es
        ("milenio", 2010, "investigador_principal"),  # de 2010 a 2020 «asociado» era el nombre del principal
        ("milenio", 2020, "investigador_principal"),
        ("milenio", 2021, "investigador_asociado"),
        ("milenio", None, "investigador_asociado"),  # sin año no se adivina
        ("pia", 2014, "investigador_asociado"),  # en Basal, Anillos y FONDAP es otra categoría
    ],
)
def test_asociado_en_milenio_depende_del_anio(programa, inicio, rol):
    assert rol_proyecto("Investigador Asociado", {programa}, inicio) == rol


P = {"tipo": "proyecto", "titulo": "Sensores inventados para glaciares", "codigo": "D08I1060", "fuente": "FONDEF"}
ROLES = "SELECT rol FROM participacionproyecto ORDER BY rol"
DICHOS = (  # lo que dijo cada página: (rol de la fila, registro, texto)
    "SELECT json_extract(fila_id, '$[2]'), item_id, valor FROM evidencia"
    " WHERE tabla = 'participacionproyecto' AND campo = 'rol' ORDER BY 1, 2"
)
RESPALDO = "SELECT item_id FROM evidencia WHERE tabla = 'participacionproyecto' AND campo = '' ORDER BY 1"


def _en_pantalla(q) -> list[dict]:
    """Los proyectos de la persona tal como los lee el explorador."""
    columnas = ("academico_id", "titulo", "rol", "rol_por_fuente", "fuentes")
    return [
        dict(zip(columnas, f, strict=True))
        for f in q(f"SELECT {', '.join(columnas)} FROM ({explorador.TIPOS['proyecto'][1]})")
    ]


def test_dos_roles_son_dos_filas_y_un_solo_proyecto(tmp_path, monkeypatch):
    filas = [P | {"rol": "Director"}, P | {"rol": "Investigador principal"}]
    q = _gold(tmp_path, monkeypatch, {"orcid": filas})
    assert q(ROLES) == [("director",), ("investigador_principal",)]
    assert q(DICHOS) == [
        ("director", "orcid/r1#1", "Director"),
        ("investigador_principal", "orcid/r1#2", "Investigador principal"),
    ]
    assert q("SELECT COUNT(*) FROM proyecto") == [(1,)]
    # en el explorador el proyecto aparece una vez, con sus dos roles
    [fila] = _en_pantalla(q)
    assert fila["rol"] == "Director/a; Investigador/a principal"


def test_cada_pagina_conserva_lo_que_dijo(tmp_path, monkeypatch):
    q = _gold(tmp_path, monkeypatch, {"orcid": [P | {"rol": "PI"}], "dblp": [P | {"rol": "Principal Investigator"}]})
    assert q(ROLES) == [("investigador_principal",)]  # los sinónimos son un solo rol
    assert q(DICHOS) == [
        ("investigador_principal", "dblp/r1#1", "Principal Investigator"),
        ("investigador_principal", "orcid/r1#1", "PI"),
    ]
    [fila] = _en_pantalla(q)
    assert fila["rol"] == "Investigador/a principal"
    assert fila["rol_por_fuente"] == "DBLP: Principal Investigator; ORCID: PI"


def test_dos_paginas_con_el_mismo_texto_quedan_las_dos(tmp_path, monkeypatch):
    # silver junta los registros idénticos en una fila: aun así se anota cada página
    q = _gold(tmp_path, monkeypatch, {"orcid": [P | {"rol": "PI"}, P | {"rol": "PI"}], "dblp": [P | {"rol": "PI"}]})
    assert [(item, valor) for _, item, valor in q(DICHOS)] == [
        ("dblp/r1#1", "PI"),
        ("orcid/r1#1", "PI"),
        ("orcid/r1#2", "PI"),
    ]
    [fila] = _en_pantalla(q)
    assert fila["rol_por_fuente"] == "DBLP: PI; ORCID: PI"  # sin repetir la misma página


def test_un_rol_sin_codigo_se_muestra_con_su_texto(tmp_path, monkeypatch):
    q = _gold(tmp_path, monkeypatch, {"orcid": [P | {"rol": "Researcher"}], "dblp": [P | {"rol": "Asesor"}]})
    assert q(ROLES) == [("otro",)]
    [fila] = _en_pantalla(q)
    assert fila["rol"] == "Asesor; Researcher"


def test_sin_informar_solo_si_ninguna_fuente_dice_el_rol(tmp_path, monkeypatch):
    q = _gold(tmp_path, monkeypatch, {"orcid": [P], "dblp": [P | {"rol": "Coinvestigador"}]})
    assert q(ROLES) == [("coinvestigador",)]
    assert q(DICHOS) == [("coinvestigador", "dblp/r1#1", "Coinvestigador")]
    # orcid no dice el rol, pero sí que la persona participa: también respalda la fila
    assert q(RESPALDO) == [("dblp/r1#1",), ("orcid/r1#1",)]


def test_sin_rol_la_persona_sigue_en_el_proyecto(tmp_path, monkeypatch):
    q = _gold(tmp_path, monkeypatch, {"orcid": [P]})
    assert q(ROLES) == [("sin_informar",)]
    assert q(DICHOS) == []
    [fila] = _en_pantalla(q)
    assert (fila["rol"], fila["rol_por_fuente"]) == (None, None)


def test_primero_se_muestra_quien_esta_a_cargo(tmp_path, monkeypatch):
    filas = [P | {"rol": rol} for rol in ("Asesor", "Coinvestigador", "Investigador principal", "Director")]
    q = _gold(tmp_path, monkeypatch, {"orcid": filas})
    [fila] = _en_pantalla(q)
    assert fila["rol"] == "Director/a; Investigador/a principal; Coinvestigador/a; Asesor"


def test_asociado_en_milenio_usa_el_inicio_que_diga_cualquier_fuente(tmp_path, monkeypatch):
    p = P | {"codigo": None, "fuente": "Iniciativa Científica Milenio"}
    q = _gold(
        tmp_path,
        monkeypatch,
        {"orcid": [p | {"rol": "Investigador Asociado"}], "dblp": [p | {"anio_inicio": 2018}]},
    )
    assert q(ROLES) == [("investigador_principal",)]
    # el código cambia respecto de la página: «Rol por fuente» lo deja a la vista
    [fila] = _en_pantalla(q)
    assert (fila["rol"], fila["rol_por_fuente"]) == ("Investigador/a principal", "ORCID: Investigador Asociado")


def test_basta_que_una_fuente_diga_que_es_fondecyt(tmp_path, monkeypatch):
    p = P | {"codigo": "1230456"}
    q = _gold(
        tmp_path,
        monkeypatch,
        {"orcid": [p | {"fuente": "ANID", "rol": "PI"}], "dblp": [p | {"fuente": "Fondecyt", "rol": "IR"}]},
    )
    assert q(ROLES) == [("investigador_responsable",)]
    assert [valor for *_, valor in q(DICHOS)] == ["IR", "PI"]


def test_migracion_conserva_las_participaciones(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlmodel import create_engine

    ruta = tmp_path / "g.sqlite"
    engine = create_engine(f"sqlite:///{ruta}")
    cfg = Config()
    cfg.set_main_option("script_location", str(load.MIGRATIONS))

    def hasta(revision: str, accion=command.upgrade) -> None:
        with engine.begin() as con:
            cfg.attributes["connection"] = con
            accion(cfg, revision)

    def q(sql: str) -> list[tuple]:
        with sqlite3.connect(ruta) as con:
            return con.execute(sql).fetchall()

    filas = "SELECT * FROM participacionproyecto ORDER BY academico_id"
    evidencia = "SELECT * FROM evidencia ORDER BY fila_id, campo"
    antes = [
        ("participacionproyecto", '["1","ana"]', "x#1", ""),
        ("participacionproyecto", '["1","ana"]', "x#1", "rol"),
        ("participacionproyecto", '["1","beto"]', "x#2", ""),
        ("proyecto", '["1"]', "x#1", "titulo"),
    ]
    hasta("0007")
    q("INSERT INTO academico (id, nombre) VALUES ('ana', 'Ana'), ('beto', 'Beto')")
    q("INSERT INTO proyecto (id, titulo, programa) VALUES ('1', 'P', 'otro')")
    q("INSERT INTO itembronze (id, spider) VALUES ('x#1', 'x'), ('x#2', 'x')")
    q("INSERT INTO participacionproyecto VALUES ('1', 'ana', 'PI'), ('1', 'beto', NULL)")
    q(f"INSERT INTO evidencia (tabla, fila_id, item_id, campo) VALUES {', '.join(map(str, antes))}")
    hasta("head")
    # la migración no interpreta textos (eso lo hace silver): los pasa a la evidencia para no perderlos
    assert q(filas) == [("1", "ana", "otro"), ("1", "beto", "sin_informar")]
    assert q(evidencia) == [
        ("participacionproyecto", '["1","ana","otro"]', "x#1", "", None),
        ("participacionproyecto", '["1","ana","otro"]', "x#1", "rol", "PI"),
        ("participacionproyecto", '["1","beto","sin_informar"]', "x#2", "", None),
        ("proyecto", '["1"]', "x#1", "titulo", None),
    ]
    assert [c[1] for c in q("PRAGMA table_info(participacionproyecto)") if c[5]] == [
        "proyecto_id",
        "academico_id",
        "rol",
    ]
    assert {f[2] for f in q("PRAGMA foreign_key_list(participacionproyecto)")} == {"proyecto", "academico"}
    hasta("0007", command.downgrade)
    assert q(filas) == [("1", "ana", "PI"), ("1", "beto", None)]
    assert q(evidencia) == antes


def test_cada_persona_ve_solo_su_rol_y_sus_fuentes(tmp_path, monkeypatch):
    """Dos personas en un mismo proyecto: ni el rol ni las fuentes de una aparecen en la fila de la otra."""
    otra = "matias-toro"
    q = _gold(
        tmp_path, monkeypatch, {"orcid": [P | {"rol": "Director"}], "dblp": [P | {"rol": "Co-PI", "persona": otra}]}
    )
    filas = {f["academico_id"]: (f["rol"], f["rol_por_fuente"], f["fuentes"]) for f in _en_pantalla(q)}
    assert filas == {
        "aidan-hogan": ("Director/a", "ORCID: Director", '["orcid"]'),
        otra: ("Coinvestigador/a", "DBLP: Co-PI", '["dblp"]'),
    }


def test_la_consulta_de_proyectos_busca_la_evidencia_por_fila(tmp_path, monkeypatch):
    """Si SQLite recorre toda la evidencia por cada proyecto, la pantalla tarda segundos."""
    q = _gold(tmp_path, monkeypatch, {"orcid": [P | {"rol": "Director"}]})
    plan = [paso[3] for paso in q("EXPLAIN QUERY PLAN " + explorador.TIPOS["proyecto"][1])]
    evidencia = [paso for paso in plan if " e " in paso]
    assert evidencia and all("fila_id=?" in paso for paso in evidencia), plan
