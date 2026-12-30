# daii

Este repositorio recopila datos académicos para el dashboard de la **Dirección Académica, de Investigación e Innovación (DAII)**
de la FCFM, Universidad de Chile. El pipeline guarda los datos tal como llegan de cada fuente (`bronze`), los normaliza
y deduplica (`silver`) y publica una base SQLite (`gold`). El explorador local (`daii explorar`) permite consultar las
tres capas.

Cinco términos que se repiten:

- **Spider:** programa que extrae los datos de una fuente (ORCID, OpenAlex, el sitio de una persona…).
- **Run:** una ejecución de un spider. Deja sus archivos en `data/bronze/<spider>/<run_id>/`.
- **Quality:** evaluación automática de cada run. Un run `ok` se puede publicar. Un `warn` requiere revisión y
  aceptación con `daii aceptar`. Un `fail` queda fuera de la publicación.
- **Flow:** el pipeline completo orquestado con Prefect: bronze → quality → silver → gold.
- **Versión (`build_id`):** conjunto de datos de silver preparado en un momento dado; `gold` publica una de ellas.

Más documentación:

- Modelo conceptual: [`docs/modelo_datos.md`](docs/modelo_datos.md)
- Guía para contribuir y para agentes de código: [`AGENTS.md`](AGENTS.md)

## Inicio rápido

Con `uv` instalado, ejecuta estos comandos desde la raíz del repositorio.

```bash
uv sync
uv run playwright install chromium
uv run daii run        # ejecuta las fuentes activas y prepara la publicación
uv run daii explorar
```

`daii run` necesita red y puede tardar. Muestra su avance en la consola y en Prefect. La base publicada queda en
`data/gold/daii.sqlite`. Si algún spider queda en `fail`, el flow termina en `Failed`, pero puede publicar con el
último run `ok` de ese spider. Si el spider nunca tuvo un run `ok`, se omite esa fuente. Si ninguna fuente tiene
un run `ok`, no se genera una nueva publicación.

Abre <http://localhost:8501> para consultar los datos. El explorador parte en el modo **DAII** (datos publicados); el
selector «Modo» de la barra lateral cambia a **Pipeline** (bronze, silver, fuentes, runs, fusiones, versiones y logs).
Para configurar alertas por correo o usar una clave de OpenAlex, ejecuta `make env` y edita `.env`.

### Ejecución y depuración

```bash
uv run daii spiders
uv run daii run --spiders orcid,ucurriculum
uv run scrapy crawl sitio_marcos_orchard -a persona=marcos-orchard
```

`--spiders` limita la extracción. La publicación usa el último run `ok` disponible de cada fuente.
Un run directo con `scrapy crawl` queda sin evaluar (no pasa por quality) y sirve para depurar el spider.

Para publicar con los datos ya recopilados, ejecuta `uv run daii silver`: imprime el `build_id` del candidato. Pásalo
a `uv run daii gold --build-id <build_id>`. Si no lo anotaste, `uv run daii versions` lista los `build_id`.
Sin `--build-id`, `uv run daii gold` elige el `build_id` más reciente, aunque ya se haya publicado. En ese caso,
restaura su SQLite si está íntegra y usa el esquema vigente.

`make check` corre lint, tipos y tests. Antes de subir cambios, `AGENTS.md` pide además
`uv run pre-commit run --all-files`. Consulta los demás atajos con `make help`.

### Programar ejecuciones

`uv run prefect server start` abre la interfaz de Prefect en <http://127.0.0.1:4200>.
`uv run daii serve` inicia el servicio programado. Su cron por defecto es `0 6 * * 1`, los lunes a las 06:00;
`--cron "<expresión>"` lo cambia. El cron se crea sin zona horaria, así que Prefect lo interpreta en UTC.
El comando queda en primer plano: no lo cierres mientras quieras que las ejecuciones sigan programadas.

## Arquitectura

```mermaid
flowchart LR
    cfg[config/academicos.yaml<br/>config/whitelist.yaml] --> bronze
    subgraph bronze [bronze · Scrapy]
      p[Fuentes institucionales y bibliográficas]
      s[Sitios personales<br/>sitio_&lt;slug&gt;]
      r[Páginas relacionadas<br/>un salto · mismo dominio o dominio permitido]
    end
    bronze -->|items.jsonl, pages/, stats.json| q[quality<br/>ok / warn / fail]
    q -->|último run ok por spider| silver[silver · Polars<br/>parquet por tipo]
    silver --> gold[gold · SQLModel<br/>SQLite]
    q -->|problemas| mail[email]
    gold --> dash[consumidores<br/>dashboard DAII · explorador]
```

| Capa | Dónde | Qué contiene |
|---|---|---|
| bronze | `data/bronze/<spider>/<run_id>/` | Ítems validados (`items.jsonl`), respuestas archivadas (`pages/`, gzip), índice de páginas (`pages.jsonl`), estadísticas (`stats.json`) y evaluación de calidad (`quality.json`) |
| silver | `data/versions/<build_id>/silver/<tipo>.parquet` | Datos normalizados y deduplicados por tipo. Las publicaciones incluyen `fuentes` y `confianza` |
| gold | `data/gold/daii.sqlite` | Modelo relacional (`src/daii/gold/models.py`): entidades compartidas (publicación, proyecto, memoria o tesis, asignatura, producto), con los nombres del Portafolio Académico y ANID ([equivalencias](docs/modelo_datos.md)), con tablas puente a `academico` y estado de cada scraper (`scraperun`) |

## Fuentes

**Prioridad.** Siempre es la misma, para todos los académicos (`NIVELES` en `src/daii/config.py`):

1. **Página personal y/o del centro:** `sitio_<slug>`, `cmm`, `cr2`.
2. **Portafolio académico:** `portafolio`.
3. **El resto de las fuentes posibles:** `orcid`, `ucurriculum`, `dblp`, `openalex`, `anid`.

Al conciliar, cada campo sale de la fuente más prioritaria que lo trae. Dentro de un nivel manda el orden en que
está escrito (el sitio personal antes que el centro). No hay orden propio por persona.

**Activas por defecto.** De las fuentes disponibles de una persona (las de sus perfiles en
[`config/academicos.yaml`](config/academicos.yaml) más su sitio personal), solo está activo el nivel más prioritario que
tenga:

- Si tiene página personal o de centro, solo esas.
- Si no, el portafolio.
- Si no tiene ninguna de las dos, el resto.

Las demás quedan desactivadas.

**Excepciones.** En el explorador, abre **Pipeline → Fuentes**, elige un académico y guarda sus fuentes activas.
La selección se guarda en `config/fuentes_personalizadas.yaml`, un único archivo de excepciones con
`<slug>: [spiders activos]`, y reemplaza al valor por defecto de esa persona.

- Una lista vacía desactiva todas sus fuentes.
- Guardar desde el explorador exactamente el valor por defecto borra la excepción.
- Quien no tiene entrada usa el valor por defecto, así que agregar un perfil o un sitio nuevo se refleja solo.
  El archivo está vacío mientras nadie se aparte de la regla.

**Cuándo se aplica.** La siguiente ejecución solo recolecta fuentes activas. Al volver a preparar silver y publicar
gold, las fuentes desactivadas quedan fuera de la nueva publicación, incluso si hay runs `ok` anteriores.
Los runs archivados y las publicaciones históricas se conservan.
Si reactivas una fuente y su último run `ok` omitió a esa persona, sus datos vuelven cuando un run `ok` la incluya y
se publique el resultado.

| Spider | Fuente | Para quién |
|---|---|---|
| `orcid` | API pública ORCID v3 | quien tenga `orcid` |
| `openalex` | API OpenAlex (autor + obras, métricas) | quien tenga `orcid` |
| `dblp` | SPARQL oficial de DBLP | quien tenga `dblp` |
| `ucurriculum` | Fichas FCFM (`dcc.uchile.cl/nosotros/academico/...`): cursos por semestre, tesis guiadas, proyectos, publicaciones | quien tenga `ucurriculum` |
| `portafolio` | Portafolio Académico U. de Chile (fuente oficial: nombramientos, cargos, docencia U-Campus, publicaciones con indexación WoS/Scopus, proyectos, tesis, extensión). SPA: Playwright + paginación por clics | quien tenga `portafolio` |
| `cmm` | Fichas de investigadores del CMM | quien tenga `cmm` |
| `cr2` | Fichas del CR2 (papers con línea CR2, indexación y acceso abierto) | quien tenga `cr2` |
| `anid` | Portal del Investigador ANID (currículo, producción con DOI, proyectos con fuente y años; sin código ni rol) | quien tenga `anid` |
| `sitio_<slug>` | Sitio personal y CV, un spider por persona | personas con un spider de sitio implementado |

- **OpenAlex.** Puede asociar obras de personas homónimas. Si es la única fuente que vincula una publicación
  con un académico, silver asigna `confianza = 0.5` a ese vínculo.
- **Maisa Rojas.** Su sitio personal no tiene spider: `dgf.uchile.cl` publica un registro DNS `127.0.0.1` y su
  certificado TLS está incompleto. Sus datos vienen de ORCID, y el pipeline usa ese identificador para buscar sus
  obras en OpenAlex.
- **Google Scholar.** Queda fuera de las fuentes del proyecto.

### Agregar un académico

1. Agrega en `config/academicos.yaml` el `slug`, el `nombre`, la `unidad` y los `perfiles` disponibles.
   Si la unidad es nueva, registra su nombre en `config/catalogos.yaml`. Las fuentes se activan según la
   prioridad descrita en [Fuentes](#fuentes), salvo que configures una excepción.
2. Para cubrir un sitio personal, crea el módulo en `src/daii/bronze/spiders/sites/` y su prueba según
   [`AGENTS.md`](AGENTS.md). Para `marcos-orchard`, por ejemplo, el archivo es `marcos_orchard.py` y
   el spider se llama `sitio_marcos_orchard`. El spider lee la URL de `perfiles.sitio` y su nombre debe ser
   `sitio_<slug con guiones bajos>`: con otro nombre la fuente queda inactiva sin error.

## Deduplicación

Silver agrupa registros que parecen describir la misma publicación, tesis u otra entidad. Las reglas están en
[`dedup.py`](src/daii/silver/dedup.py) y los casos de prueba en [`test_dedup.py`](tests/test_dedup.py).

1. Para los tipos distintos de publicación, silver agrupa primero las filas idénticas salvo por su procedencia y
   conserva los ítems de origen.
2. Según el tipo de registro, la regla exige igualdad, compatibilidad o similitud textual.
   - **Igualdad.** El texto coincide después de pasarlo a minúsculas y quitar tildes y puntuación.
   - **Compatibilidad.** Para un campo secundario, basta con que falte en una fuente, que coincida o que todas las
     palabras de un texto estén en el otro («16th ISWC» y «16th ISWC in 2017»).
   - **Similitud.** Ambos textos tienen al menos cuatro palabras, los mismos números y una similitud de al menos
     0.95 según `difflib`. Se admiten palabras parecidas («Filter» y «Filtering») o palabras que solo uno de los
     textos añade. Una palabra distintiva como «poster» o «erratum» impide la coincidencia si aparece en un solo
     texto. La lista completa está en `DISTINTIVAS` en `dedup.py`.
3. Como regla general, cada campo toma el primer valor disponible según la prioridad de [Fuentes](#fuentes):
   página personal o del centro, portafolio y las demás fuentes. No hay orden propio por persona. Algunas reglas
   combinan valores. Por ejemplo, se conserva el mayor recuento de citas y se reúnen los roles de una dictación.
   En un proyecto, programa, instrumento y año del concurso salen juntos de la fuente más prioritaria que escribe un
   código reconocido. Cada rol distinto de una persona es una fila de `participacionproyecto`; los sinónimos («PI»,
   «Investigador principal») cuentan como uno (`ROL_PROYECTO` en `src/daii/silver/transform.py`).
   La tabla `evidencia` permite consultar el origen de los datos y, en esos roles, el texto de cada página.

**Candidato a fusión.** Es un par que pasó la comparación difusa, pero en el que un texto añade palabras con
contenido (la columna `diferencia`). No se fusiona solo: queda pendiente de revisión. Esa diferencia puede ser texto
que añadió la fuente, como el nombre de un autor, o lo que distingue a dos registros reales, como «Adolescent
Language and Cognition…» y «Adolescent Cognition…». Las erratas y los artículos o preposiciones añadidos no cuentan
como diferencia: esos pares se fusionan. En todos los casos siguen aplicando las reglas de cada tipo de registro.

| Tabla | Mismo registro si… |
|---|---|
| publicación | ver «Publicación» bajo la tabla |
| proyecto | mismo código (sin espacios ni guiones: `I D25I10330` = `ID25I10330`); o mismo título (o difuso) con códigos compatibles: falta uno o uno es sufijo del otro con ≥ 6 dígitos (`ACT192015` ⊂ `PIA/ACT192015`). Códigos incompatibles nunca se fusionan. Solo por título, tampoco si sus períodos no se tocan (2010–2012 y 2014–2017): la clave lleva entonces el año de inicio. Si un proyecto ya reúne varios períodos, basta con que se toque uno. Un título casi igual se compara con cada proyecto de ese título. Sin término, sigue abierto; sin inicio, el período no se compara |
| tesis | mismo título y año, sin comparar al estudiante (esta unión por clave no queda en `fusion`). También se unen tesis con título igual o similar, año a ±1 o desconocido y estudiante compatible. Sin título, se exige una única tesis de la misma persona y estudiante con nivel (doctorado/magíster/pregrado) y año compatibles |
| curso | manda el código (`clave_curso`): mismo nombre con códigos distintos (`CI41C`, `CI5101`) son cursos distintos; sin código, el nombre |
| dictación | misma persona, curso, año conocido y semestre; los roles se unen ("Profesor Coordinador; Profesor de Cátedra") |
| formación | misma persona, nivel y año, misma institución (sin palabras genéricas: "Universidad de Chile" = "University of Chile") o sin institución; en pregrado además grado compatible (dos carreras el mismo año) |
| afiliación | organización igual o difusa, rol igual o ausente, fechas iguales o ausentes |
| distinción | mismo año, nombre igual o difuso, otorgante compatible (años distintos son premios distintos) |
| actividad | mismo tipo, título igual o difuso, misma fecha, rol compatible (no mira la URL) |
| perfil | misma persona y plataforma, con la misma URL canónica o el mismo identificador |
| área | nombre igual o difuso |
| link | misma persona, página de origen y URL canónica de destino |
| página | misma persona y URL canónica |
| métrica | se agrupan las filas idénticas salvo por su procedencia |
| producto | mismo nombre normalizado, también entre personas (lo fusiona gold y no deja registro en `fusion`) |

**Publicación.** Un título largo tiene al menos cuatro palabras después de normalizarlo. Los demás son cortos.
El deduplicador reconoce los DOI de arXiv por el prefijo `10.48550/arxiv`.

Silver agrupa publicaciones según estas reglas:

- Mismo DOI, comparado sin puntuación y sin `/pdf`.
- Mismo título largo con a lo más un DOI ajeno a arXiv. Se incluyen las filas sin DOI y el preprint de arXiv.
- Título difuso con año desconocido o con una diferencia de hasta un año (dos si interviene arXiv).
- Mismo título corto («Preface»), misma persona y mismo año.

**Dos DOI distintos que no sean de arXiv nunca se fusionan** (una conferencia y su revista extendida quedan separadas).
La clave de publicación usa de preferencia el DOI de la versión publicada y, si falta, el de arXiv.
Sin DOI, la clave es `t:<título normalizado>` para títulos largos y `t:<título normalizado>|<año>` para los cortos
(`?` si falta el año). Como esta última clave omite a la persona, gold puede reunir en una fila publicaciones
de distintos académicos con el mismo título corto y año. El tipo prefiere la versión publicada sobre el preprint.

**Auditoría.** Cada unión hecha por una heurística queda en la tabla gold `fusion` (`tabla`, `fila_id`, `item_a`,
`item_b`, `regla`, `similitud`). Las uniones por clave idéntica no dejan registro: ya se ven en `evidencia`.

- **En el explorador:** modo Pipeline, **Fusiones**. Muestra los dos registros tal como los trajo cada fuente,
  ordenados por similitud.
- **En SQL:** `SELECT * FROM fusion WHERE regla = 'titulo_difuso' ORDER BY similitud`.
- **Nombre legible de cada regla:** `config/catalogos.yaml` (`fusion.regla`).
- **Logs de cada build:** `dedup_aplicado` (filas antes y después por tabla) y `candidatos_fusion` (candidatos
  pendientes).

**Revisar candidatos.** Los pares pendientes quedan en `candidato_fusion`, junto con su similitud y las palabras
añadidas. En el explorador, abre **Pipeline → Fusiones → Candidatos por decidir** y copia las columnas «Texto A» y «Texto B» como `a` y `b` en
`config/fusiones_revisadas.yaml` (el formato está en la cabecera del archivo). Según la tabla, esos textos pueden ser títulos, organizaciones, nombres, grados o URL.

- `decision: fusionar` aprueba el par para la regla que lo propuso. Si se aplica la unión, queda registrada como `revisada`.
- `decision: separar` impide que las reglas agrupen esos textos, incluso a través de una tercera fila. Las uniones
  por DOI o por código de proyecto conservan su identidad.

Ejecuta `uv run daii silver` y publica el `build_id` que imprime con `uv run daii gold --build-id <build_id>`.
Silver rechaza un par incompleto, con textos iguales, con una decisión inválida o marcado con ambas decisiones.

**Cambiar una regla.** Edita `dedup.py`, agrega el caso (uno que fusione y uno que no) a `tests/test_dedup.py`,
actualiza esta sección y, si la regla es nueva, su nombre en `catalogos.yaml`.

## Observabilidad

- **Prefect UI.** Muestra cada ejecución, cada spider (`crawl-<spider>`), sus logs y su duración. Cada flow publica el
  artefacto `calidad-scrapers` con una tabla de estado por spider.
- **Logs** (`src/daii/log.py`, loguru). Un mismo formato para spiders, quality, silver, gold y el flow, con
  `componente`, `evento`, `spider`, `persona` y `run_id`. Se ven en consola y Prefect, quedan en `log.jsonl` de cada
  run y versión, y en `data/logs.sqlite`: `uv run daii logs --nivel WARNING` o `make logs`.
  Un spider registra `persona_omitida` (INFO) por cada persona que no consulta y con qué fuentes se cubre, y
  `sin_solicitudes` (WARNING) si no pidió ninguna página: por prioridad de fuentes, sin perfil o slug inexistente.
- **Calidad por fuente.** Quality evalúa cada run:
  - `fail`: el spider no terminó correctamente, no produjo ítems o quedó por debajo de `expect` (los mínimos que
    declara cada spider).
  - `warn`: se descartaron ítems inválidos, hubo errores de parser, fallaron páginas propias, quedaron pestañas
    incompletas o la cantidad cayó más del 50 % respecto del último run `ok`.
  - Para comparar cantidades se necesitan al menos cinco ítems del tipo en el run anterior. Por persona, la
    comparación omite los links, las páginas, las personas retiradas de la configuración y las caídas ya detectadas
    en el total.
  - Si la configuración de fuentes excluye a algunas personas, quality multiplica los mínimos de `expect` por la
    proporción de personas solicitadas y redondea el resultado. Para comparar con el run anterior, excluye de
    los conteos de ese run los registros de las personas omitidas.
  - Los errores al descargar links relacionados quedan fuera de las alertas.
- **Qué se publica.** Silver usa el último run `ok` disponible de cada spider. Si confirmas que una caída
  marcada como `warn` es legítima, ejecuta `uv run daii aceptar <spider> <run_id>` y vuelve a preparar y publicar
  la versión. La tabla `scraperun` registra el último estado evaluado y el run usado para esa publicación.
- **Estado en Prefect y correo.** El flow puede publicar gold y terminar en `Failed` si algún spider queda en
  `fail`. Con SMTP configurado, envía un resumen de los spiders con alertas y de los runs en uso. Si el
  pipeline falla, envía un aviso de error. Configura las variables `SMTP_*` y `ALERT_*`
  en `.env`.

## Versiones de datos

`uv run daii silver` prepara un candidato en `data/versions/<build_id>/` e imprime su `build_id`. El manifiesto
registra los runs seleccionados al preparar silver. Si defines `DAII_DATA`, esa ruta reemplaza a `data/`.

`uv run daii gold --build-id <build_id>` publica el candidato y actualiza la SQLite vigente. El flow pasa ese
`build_id` automáticamente. `uv run daii versions` lista los manifiestos, incluidos los candidatos.
`uv run daii diff <anterior> <posterior>` compara dos versiones ya publicadas.

Para restaurar una versión publicada, ejecuta `uv run daii gold --build-id <build_id>`. La SQLite histórica debe estar
íntegra y usar la revisión de esquema vigente. Gold rechaza los candidatos sin publicar que sean anteriores a la
versión vigente.

Las migraciones de [Alembic](src/daii/gold/migrations/) crean el esquema de cada SQLite. La tabla
`alembic_version` indica la revisión. Si cambias `src/daii/gold/models.py`, genera y revisa la migración con
`make migration MSG="..."`.

## Pendientes conocidos

- Normalizar organizaciones (tabla `Organizacion` y ROR, el registro abierto de identificadores de instituciones) y
  áreas con una taxonomía de la OCDE o de ANID (Agencia Nacional de Investigación y Desarrollo).
- Representar a coautores y estudiantes como entidades del modelo. Hoy sus nombres se guardan como texto.
- Incorporar montos de proyectos a partir de las bases abiertas de ANID. Falta identificar qué bases contienen los
  montos y qué códigos coinciden con los que guarda el pipeline.
- Completar la cobertura histórica de docencia. Falta identificar qué años y académicos quedan fuera de las fichas
  del DCC (`ucurriculum`) y del Portafolio Académico, y cuáles cubriría una exportación de U-Campus solicitada a la DAII.

## Contribuir

Antes de subir cambios, sigue el flujo de [`AGENTS.md`](AGENTS.md): rama propia, `uv run pre-commit run --all-files`
y `make test`.

### Python y dependencias

El proyecto fija Python 3.14.10 en `.python-version`. `uv` lo descarga si hace falta. En `pyproject.toml`, el rango
`>=3.14.10,<3.15` admite parches posteriores de Python 3.14. Las versiones de las dependencias, incluidos Ruff y ty,
quedan fijadas en `uv.lock`. Para actualizarlas:

```bash
uv lock --upgrade                      # dependencias
uv run pre-commit autoupdate --freeze  # hooks remotos de pre-commit
```

Para subir el parche de Python, cambia `.python-version` y el mínimo de `requires-python` en `pyproject.toml`.
Ejecuta `uv lock` e incluye los tres archivos en el mismo cambio.

### Commits y releases

Instala los hooks locales con `uv run pre-commit install --allow-missing-config`.
Los hooks verifican portabilidad de archivos, sintaxis, claves privadas y formato. Los correctores de texto
preservan las fixtures de los scrapers tal como se descargaron.
Usa Conventional Commits en los commits y en el título de cada PR, por ejemplo `fix(bronze): valida el código de proyecto`.
Usa squash merge y el título del PR como mensaje del commit en `main`.

Tras pasar los chequeos de `main`, el workflow publica una versión nueva si los commits pendientes justifican un
incremento según la tabla. Commitizen actualiza la versión y crea el tag `vX.Y.Z`. GitHub genera las notas de publicación.

| Título del PR | Versión |
|---|---|
| `tipo!:` o `tipo(ámbito)!:` | Major |
| `feat:`, `perf:` | Minor |
| `fix:`, `refactor:` | Patch |
| `chore:`, `docs:`, `style:`, otros | No generan versión por sí solos; quedan incluidos en la siguiente release |

Si la publicación falla después de subir el tag, ejecuta el workflow **CI** manualmente sobre `main` para completarla.
