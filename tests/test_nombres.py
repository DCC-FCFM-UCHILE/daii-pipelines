"""Los nombres de gold son los que la Universidad y ANID muestran públicamente (Portafolio Académico, base de ANID)."""

import json
import sqlite3

import polars as pl
import pytest
from sqlmodel import SQLModel

from daii import config
from daii.bronze.items import bronze_item
from daii.explorar import datos as explorador
from daii.explorar.fusiones import registro
from daii.gold import load  # registra los modelos gold en SQLModel.metadata
from daii.silver import transform
from daii.silver.transform import instrumento, separar_cargo


def test_gold_usa_los_nombres_publicos():
    tablas = {t.name: set(t.columns.keys()) for t in SQLModel.metadata.sorted_tables}
    assert {"asignatura", "docencia", "titulogrado", "memoriatesis"} <= set(tablas)
    assert not {"curso", "dictacion", "formacion", "tesis"} & set(tablas)
    assert {"programa", "instrumento", "financiamiento"} <= tablas["proyecto"]
    assert "fuente_texto" not in tablas["proyecto"]
    assert {"jerarquia", "cargo"} <= tablas["academico"]
    assert {"asignatura_id", "periodo"} <= tablas["docencia"] and "semestre" not in tablas["docencia"]
    assert "memoria_tesis_id" in tablas["direcciontesis"]


@pytest.mark.parametrize(
    ("financiamiento", "esperado"),
    [
        ("Fondecyt Regular 2024", "regular"),
        ("Regular · Fondecyt_Anid", "regular"),
        ("Fondecyt de Iniciación en Investigación 2025", "iniciacion"),
        ("Project FONDECYT (Postdoct)", "postdoctorado"),
        ("Fondecyt", None),  # la fuente no lo dice: vacío, no se adivina
        ("U-INICIA (Concurso de reforzamiento de inserción productiva)", None),  # no es Iniciación
        ("Iniciativa Científica Milenio", None),
        ("FONDEF IDeA I+D 2025", None),
        (None, None),
    ],
)
def test_instrumento(financiamiento, esperado):
    assert instrumento(financiamiento) == esperado


@pytest.mark.parametrize(
    ("texto", "jerarquia", "cargo"),
    [
        ("Profesor Titular", "titular", None),
        ("Profesora Asociada", "asociado", None),
        ("Prof. Asistente", "asistente", None),
        ("Associate Professor, Department of Computer Science & Initiative on Data", "asociado", None),
        ("Full Professor of Physics department at University of Chile.", "titular", None),
        # las dos cosas: el cargo es lo que sobra al quitar la jerarquía
        ("Profesor Titular, Vicedecano", "titular", "Vicedecano"),
        ("Profesora Titular, Vicerrectora de Investigación", "titular", "Vicerrectora de Investigación"),
        ("Directora de Innovación y Transferencia | Profesora Asociada", "asociado",
         "Directora de Innovación y Transferencia"),
        ("Profesora Titular y Secretaria Académica", "titular", "Secretaria Académica"),
        ("Jefa de Carrera y Prof. Asistente", "asistente", "Jefa de Carrera"),
        # casos reales: el área o la unidad no es un cargo
        ("Profesor Titular Mercados Eléctricos", "titular", None),
        ("Profesor Asociado (DCC/IDIA)", "asociado", None),
        ("Associate Professor at the Department of Electrical Engineering", "asociado", None),
        ("Profesor Asociado, Universidad de Chile", "asociado", None),
        ("Investigador Principal | Director de Relaciones Internacionales", None,
         "Investigador Principal | Director de Relaciones Internacionales"),
        ("Investigador Titular", None, "Investigador Titular"),  # titular, pero no de la carrera académica
        ("Associate Director", None, "Associate Director"),
        ("Profesor Adjunto", None, "Profesor Adjunto"),  # otra categoría, no una jerarquía
        ("Professor", None, "Professor"),  # no dice cuál: no se adivina
        (None, None, None),
    ],
)  # fmt: skip
def test_separar_cargo(texto, jerarquia, cargo):
    assert separar_cargo(texto) == {"jerarquia": jerarquia, "cargo": cargo}


def _gold(tmp_path, monkeypatch, items: dict[str, list[dict]]):
    """Bronze inventado → silver → gold, con todas las fuentes activas para la persona."""
    monkeypatch.setattr(config, "FUENTES", tmp_path / "fuentes.yaml")
    for persona in {f.get("persona", "aidan-hogan") for filas in items.values() for f in filas}:
        config.guardar_fuentes(persona, list(items), [*items, f"sitio_{persona.replace('-', '_')}"])
    runs = []
    for spider, filas in items.items():
        run = tmp_path / "bronze" / spider / "r1"
        run.mkdir(parents=True)
        base = {"persona": "aidan-hogan", "url": "https://x", "scraped_at": "s", "spider": spider, "run_id": "r1"}
        lineas = [bronze_item.validate_python(base | f).model_dump_json() for f in filas]
        (run / "items.jsonl").write_text("\n".join(lineas) + "\n")
        runs.append(run)
    transform.build(tmp_path / "silver", runs)
    load.build(tmp_path / "silver", tmp_path / "daii.sqlite", run_rows=[])
    con = sqlite3.connect(tmp_path / "daii.sqlite")
    return lambda sql: con.execute(sql).fetchall()


def test_jerarquia_y_cargo_pueden_salir_de_fuentes_distintas(tmp_path, monkeypatch):
    persona = {"tipo": "persona", "nombre": "Aidan Hogan"}
    q = _gold(
        tmp_path,
        monkeypatch,
        {"orcid": [persona | {"cargo": "Profesor Titular"}], "dblp": [persona | {"cargo": "Vicedecano"}]},
    )
    assert q("SELECT jerarquia, cargo FROM academico WHERE id = 'aidan-hogan'") == [("titular", "Vicedecano")]
    # cada dato apunta a la fuente que lo trajo
    assert q("SELECT campo, item_id FROM evidencia WHERE tabla = 'academico' AND campo IN ('jerarquia', 'cargo')"
             " ORDER BY campo") == [("cargo", "dblp/r1#1"), ("jerarquia", "orcid/r1#1")]  # fmt: skip


def test_proyecto_y_docencia_con_los_nombres_nuevos(tmp_path, monkeypatch):
    proyecto = {"tipo": "proyecto", "rol": "IR"}
    q = _gold(
        tmp_path,
        monkeypatch,
        {
            "orcid": [
                proyecto | {"titulo": "Grafos de conocimiento", "fuente": "Fondecyt Regular 2024"},
                # «regular» en el título no es el instrumento
                proyecto | {"titulo": "Expresiones regulares: regular languages", "fuente": "Fondecyt"},
                {"tipo": "dictacion", "nombre_curso": "Bases de datos", "codigo_curso": "CC3201", "anio": 2024,
                 "semestre": "Primer Semestre"},
                {"tipo": "tesis", "titulo": "Una memoria inventada", "anio": 2020, "rol": "Profesor guía"},
            ]
        },
    )  # fmt: skip
    assert q("SELECT programa, instrumento, financiamiento FROM proyecto ORDER BY titulo") == [
        ("fondecyt", None, "Fondecyt"),
        ("fondecyt", "regular", "Fondecyt Regular 2024"),
    ]
    assert q("SELECT a.nombre, d.periodo FROM docencia d JOIN asignatura a ON a.id = d.asignatura_id") == [
        ("Bases de datos", "Otoño")
    ]
    assert q("SELECT m.titulo, d.rol FROM direcciontesis d JOIN memoriatesis m ON m.id = d.memoria_tesis_id") == [
        ("Una memoria inventada", "guia")
    ]
    # el explorador consulta los nombres nuevos y encuentra la evidencia de cada fila
    for tipo in ("proyecto", "dictacion", "tesis"):
        filas = q(explorador.TIPOS[tipo][1])
        assert filas and all(json.loads(f[-1]) == ["orcid"] for f in filas), tipo


def test_migracion_conserva_los_datos(tmp_path):
    """Renombrar no es borrar y crear: una base con el esquema anterior conserva sus filas y sus relaciones."""
    from alembic import command
    from alembic.config import Config
    from sqlmodel import create_engine

    engine = create_engine(f"sqlite:///{tmp_path / 'g.sqlite'}")
    cfg = Config()
    cfg.set_main_option("script_location", str(load.MIGRATIONS))

    def hasta(revision: str, accion=command.upgrade) -> None:
        with engine.begin() as con:
            cfg.attributes["connection"] = con
            accion(cfg, revision)

    hasta("0005")
    with engine.begin() as con:
        for sql in (
            "INSERT INTO academico (id, nombre, cargo) VALUES ('ana', 'Ana', 'Vicedecana')",
            "INSERT INTO proyecto (id, titulo, instrumento, fuente_texto) VALUES ('1', 'P', 'fondecyt', 'Fondecyt')",
            "INSERT INTO curso (id, nombre) VALUES ('CC1', 'Intro')",
            "INSERT INTO dictacion (id, curso_id, academico_id, semestre) VALUES (1, 'CC1', 'ana', 'Otoño')",
            "INSERT INTO tesis (id, titulo) VALUES ('t', 'T')",
            "INSERT INTO direcciontesis (tesis_id, academico_id, rol) VALUES ('t', 'ana', 'guia')",
            "INSERT INTO formacion (id, academico_id, nivel, grado) VALUES (1, 'ana', 'doctorado', 'PhD')",
            "INSERT INTO itembronze (id, spider) VALUES ('x#1', 'orcid'), ('x#2', 'orcid')",
            "INSERT INTO fusion (tabla, fila_id, item_a, item_b, regla) VALUES ('tesis', '[\"t\"]', 'x#1', 'x#2', 'r')",
            "INSERT INTO evidencia (tabla, fila_id, item_id, campo) VALUES ('dictacion', '[1]', 'x#1', ''),"
            " ('dictacion', '[1]', 'x#1', 'semestre'), ('dictacion', '[1]', 'x#1', 'curso_id'),"
            " ('curso', '[\"CC1\"]', 'x#1', 'nombre'), ('formacion', '[1]', 'x#1', 'grado'),"
            " ('proyecto', '[\"1\"]', 'x#1', 'instrumento'), ('proyecto', '[\"1\"]', 'x#1', 'fuente_texto')",
        ):
            con.exec_driver_sql(sql)
    rastro = "SELECT tabla, campo FROM evidencia UNION ALL SELECT tabla, 'fusion' FROM fusion ORDER BY 1, 2"
    with engine.connect() as con:
        original = [tuple(r) for r in con.exec_driver_sql(rastro)]
    hasta("head")
    with engine.connect() as con:
        q = lambda sql: [tuple(r) for r in con.exec_driver_sql(sql)]  # noqa: E731
        assert q("SELECT programa, instrumento, financiamiento FROM proyecto") == [("fondecyt", None, "Fondecyt")]
        assert q("SELECT jerarquia, cargo FROM academico") == [(None, "Vicedecana")]
        assert q("SELECT asignatura_id, periodo FROM docencia") == [("CC1", "Otoño")]
        assert q("SELECT memoria_tesis_id FROM direcciontesis") == [("t",)]
        assert q("SELECT grado FROM titulogrado") == [("PhD",)]
        assert q("PRAGMA foreign_key_check") == []
        destinos = {r[2] for t in ("docencia", "direcciontesis") for r in q(f"PRAGMA foreign_key_list({t})")}
        assert destinos == {"asignatura", "memoriatesis", "academico"}
        # cada fila encuentra su origen con los nombres nuevos
        assert q(rastro) == [
            ("asignatura", "nombre"),
            ("docencia", ""),
            ("docencia", "asignatura_id"),
            ("docencia", "periodo"),
            ("memoriatesis", "fusion"),
            ("proyecto", "financiamiento"),
            ("proyecto", "programa"),
            ("titulogrado", "grado"),
        ]
    with engine.begin() as con:  # lo que solo existe en el esquema nuevo no vuelve al anterior
        con.exec_driver_sql(
            "INSERT INTO evidencia (tabla, fila_id, item_id, campo) VALUES"
            " ('academico', '[\"ana\"]', 'x#1', 'jerarquia'),"
            " ('proyecto', '[\"1\"]', 'x#1', 'instrumento')"
        )
    hasta("0005", command.downgrade)
    with engine.connect() as con:
        assert [tuple(r) for r in con.exec_driver_sql("SELECT instrumento, fuente_texto FROM proyecto")] == [
            ("fondecyt", "Fondecyt")
        ]
        assert [tuple(r) for r in con.exec_driver_sql(rastro)] == original


def test_fusiones_reconoce_la_tabla_gold_y_el_tipo_silver():
    """`fusion` guarda la tabla de gold y `candidato_fusion` el tipo de silver: ambos muestran los mismos campos."""
    assert registro("memoriatesis") == registro("tesis") == ("tesis", ["titulo", "estudiante", "nivel", "anio"])
    assert registro("docencia") == registro("dictacion")
    assert registro("titulogrado") == registro("formacion")
    assert registro("perfilexterno") == registro("perfil")
    assert registro("desconocida") == ("desconocida", [])


def test_silver_no_cambia_el_texto_de_bronze(tmp_path, monkeypatch):
    """Los nombres nuevos son de gold: bronze conserva los suyos, así los datos ya descargados siguen sirviendo."""
    _gold(tmp_path, monkeypatch, {"orcid": [{"tipo": "proyecto", "titulo": "P", "fuente": "Fondecyt Regular"}]})
    fila = pl.read_parquet(tmp_path / "silver" / "proyecto.parquet").row(0, named=True)
    assert (fila["fuente"], fila["programa"], fila["instrumento"]) == ("Fondecyt Regular", "fondecyt", "regular")
