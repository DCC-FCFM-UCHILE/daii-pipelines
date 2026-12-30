"""Modelo relacional gold (SQLModel/SQLite). Implementa parte del modelo objetivo de docs/modelo_datos.md, con dos
simplificaciones:

- Solo los académicos son filas propias (`Academico`). Coautores y estudiantes quedan como texto
  (`Publicacion.autores`, `MemoriaTesis.estudiante`) hasta que haga falta identificarlos.
- Las organizaciones de las afiliaciones quedan como texto (`Afiliacion.organizacion`). Falta normalizarlas
  a una tabla `Organizacion` con ROR.

Nombres: los que se muestran públicamente en el Portafolio Académico y en la base de proyectos de ANID. Bronze y silver
conservan los suyos (`dictacion`, `formacion`, `tesis`, `fuente`): así los datos ya descargados siguen sirviendo.

Entidades compartidas (publicación, proyecto, memoria o tesis, asignatura, producto) tienen clave estable (DOI, código o
hash) y una tabla puente hacia `Academico`. Así se arma la red de colaboración.

Trazabilidad: toda fila (salvo `ScrapeRun` y `DataRelease`) tiene `Evidencia` hacia los ítems bronze que la respaldan
y, cuando hubo que elegir entre fuentes, hacia el ítem del que salió cada campo. Fusionar dos filas (deduplicador) es
unir sus evidencias.
"""

from sqlmodel import Field, SQLModel


class Academico(SQLModel, table=True):
    id: str = Field(primary_key=True)  # identificador (slug) de config/academicos.yaml
    nombre: str
    unidad: str | None = Field(default=None, index=True)  # unidad principal (config)
    jerarquia: str | None = Field(default=None, index=True)  # titular|asociado|asistente|instructor
    cargo: str | None = None  # función que ejerce: Director, Vicedecano...
    orcid: str | None = None
    email: str | None = None
    foto_url: str | None = None
    bio: str | None = None


class PerfilExterno(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", index=True)
    plataforma: str
    url: str | None = None
    identificador: str | None = None


class Afiliacion(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", index=True)
    organizacion: str
    rol: str | None = None
    desde: str | None = None
    hasta: str | None = None
    url_organizacion: str | None = None


class TituloGrado(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", index=True)
    nivel: str  # doctorado|magister|titulo_profesional|licenciatura|postdoctorado|otro
    grado: str
    institucion: str | None = None
    anio: int | None = None
    titulo_tesis: str | None = None


class Area(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", index=True)
    nombre: str


class Publicacion(SQLModel, table=True):
    id: str = Field(primary_key=True)  # DOI o "t:<título normalizado>"
    titulo: str
    anio: int | None = Field(default=None, index=True)
    tipo: str = Field(index=True)  # revista|conferencia|capitulo|libro|preprint|tesis|otro
    venue: str | None = None
    doi: str | None = None
    url: str | None = None
    estado: str | None = None
    citas: int | None = None
    indexada_wos: bool = False
    indexada_scopus: bool = False
    autores: str | None = None  # lista JSON, en orden


class PublicacionAcademico(SQLModel, table=True):
    publicacion_id: str = Field(foreign_key="publicacion.id", primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", primary_key=True)
    confianza: float  # 0.5 si solo la reporta OpenAlex (posible homónimo)


class Proyecto(SQLModel, table=True):
    id: str = Field(primary_key=True)  # código o hash del título
    titulo: str
    codigo: str | None = None
    programa: str = Field(index=True)  # fondecyt|fondef|pia|milenio|fondap|corfo|...|otro
    instrumento: str | None = Field(default=None, index=True)  # regular|idea_id|anillo|basal...; vacío si no se sabe
    anio_concurso: int | None = Field(default=None, index=True)  # "Regular 2023" → 2023; no es el año de inicio
    financiamiento: str | None = None  # quién financia, con el texto de la fuente: "Fondecyt Regular 2024"
    anio_inicio: int | None = None
    anio_fin: int | None = None
    monto: str | None = None


class ParticipacionProyecto(SQLModel, table=True):
    """Una fila por cada rol de una persona en un proyecto. Para contar proyectos, usar COUNT(DISTINCT proyecto_id)."""

    proyecto_id: str = Field(foreign_key="proyecto.id", primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", primary_key=True)
    rol: str = Field(primary_key=True)  # investigador_responsable|coinvestigador|director|...|otro|sin_informar


class MemoriaTesis(SQLModel, table=True):
    id: str = Field(primary_key=True)
    titulo: str | None = None  # varias fuentes listan estudiantes sin título
    anio: int | None = None
    nivel: str | None = None
    estudiante: str | None = None
    programa: str | None = None  # programa de estudios
    estado: str | None = None
    url: str | None = None


class DireccionTesis(SQLModel, table=True):
    memoria_tesis_id: str = Field(foreign_key="memoriatesis.id", primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", primary_key=True)
    rol: str  # guia|coguia|comision|otro


class Asignatura(SQLModel, table=True):
    id: str = Field(primary_key=True)  # código o hash del nombre
    codigo: str | None = None
    nombre: str


class Docencia(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    asignatura_id: str = Field(foreign_key="asignatura.id", index=True)
    academico_id: str = Field(foreign_key="academico.id", index=True)
    anio: int | None = None
    periodo: str | None = None  # Otoño|Primavera|Verano
    rol: str | None = None
    institucion: str | None = None


class Actividad(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", index=True)
    tipo: str = Field(index=True)
    titulo: str
    descripcion: str | None = None
    evento: str | None = None
    fecha: str | None = None
    rol: str | None = None
    url: str | None = None


class Producto(SQLModel, table=True):
    id: str = Field(primary_key=True)
    nombre: str
    tipo: str
    descripcion: str | None = None
    url: str | None = None


class ProductoAcademico(SQLModel, table=True):
    producto_id: str = Field(foreign_key="producto.id", primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", primary_key=True)
    rol: str | None = None


class Distincion(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", index=True)
    nombre: str
    otorgante: str | None = None
    anio: int | None = None


class Metrica(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", index=True)
    plataforma: str
    nombre: str
    valor: float
    anio: int | None = None


class LinkDescubierto(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", index=True)
    url_origen: str
    url_destino: str = Field(index=True)
    texto: str | None = None
    seguido: bool


class PaginaRelacionada(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    academico_id: str = Field(foreign_key="academico.id", index=True)
    url: str
    titulo: str | None = None
    texto: str | None = None


class ItemBronze(SQLModel, table=True):
    """Un ítem bronze usado en esta versión: línea `n` de bronze/<spider>/<run_id>/items.jsonl."""

    id: str = Field(primary_key=True)  # "<spider>/<run_id>#<n>" (línea n de ese run) o "config:academicos.yaml"
    spider: str = Field(index=True)
    run_id: str | None = None
    persona: str | None = None
    url: str | None = None
    observacion_id: str | None = None  # página archivada: bronze/<spider>/<run_id>/pages.jsonl
    scraped_at: str | None = None


class Evidencia(SQLModel, table=True):
    """Qué ítem respalda qué fila (`campo=""`) o de qué ítem salió el valor de un campo (`campo="venue"`)."""

    tabla: str = Field(primary_key=True)  # tabla de la fila respaldada
    fila_id: str = Field(primary_key=True)  # clave de la fila como lista JSON: '["10.1/x"]', '[3]', '["10.1/x","slug"]'
    item_id: str = Field(primary_key=True, foreign_key="itembronze.id", index=True)
    campo: str = Field(default="", primary_key=True)
    valor: str | None = None  # lo que dice ese ítem, si gold guarda un código: rol "investigador_principal" ← "PI"


class Fusion(SQLModel, table=True):
    """Auditoría del deduplicador: por qué dos ítems quedaron en la misma fila (silver/dedup.py).

    Una arista por unión hecha por una heurística; las uniones por clave idéntica (mismo DOI, filas iguales) no la
    dejan. Revisar primero las de menor `similitud`.
    """

    tabla: str = Field(primary_key=True)  # tabla de la fila resultante
    fila_id: str = Field(primary_key=True)  # clave de la fila como lista JSON, igual que Evidencia.fila_id
    item_a: str = Field(primary_key=True, foreign_key="itembronze.id")
    item_b: str = Field(primary_key=True, foreign_key="itembronze.id")
    regla: str = Field(index=True)  # código de la regla de deduplicación (su nombre está en el catálogo `fusion.regla`)
    similitud: float | None = None  # parecido entre los dos textos, de 0 a 1, si la regla es difusa


class CandidatoFusion(SQLModel, table=True):
    """Uniones que el deduplicador no hizo por dudosas: siguen siendo dos filas hasta que alguien decida.

    Se deciden en config/fusiones_revisadas.yaml (`fusionar` → pasa a `fusion` con regla `revisada`; `separar`).
    """

    __tablename__ = "candidato_fusion"
    tabla: str = Field(primary_key=True)  # tipo silver; en uniones difusas, nombre de la tabla
    item_a: str = Field(primary_key=True, foreign_key="itembronze.id")
    item_b: str = Field(primary_key=True, foreign_key="itembronze.id")
    similitud: float
    diferencia: str  # palabras que un texto agrega sobre el otro ("language and")


class Catalogo(SQLModel, table=True):
    """Nombre legible de cada código de las categorías fijas (config/catalogos.yaml): lo que se muestra."""

    campo: str = Field(primary_key=True)  # "<tabla>.<columna>", por ejemplo "academico.unidad"
    codigo: str = Field(primary_key=True)
    nombre: str


class ScrapeRun(SQLModel, table=True):
    """Estado de cada spider (último run evaluado): base de la vista de salud de las fuentes."""

    spider: str = Field(primary_key=True)
    ultimo_run: str
    estado: str
    problemas: str  # lista JSON de problemas detectados
    conteos: str  # JSON con la cantidad de ítems por tipo
    run_en_uso: str | None = None  # run que alimenta silver (el último en estado ok)


class DataRelease(SQLModel, table=True):
    """Versión publicada (una fila): enlaza la SQLite con su manifiesto en data/versions/<build_id>/."""

    build_id: str = Field(primary_key=True)
    published_at: str
