# AGENTS.md

Guía para agentes (y humanos) que trabajan en este repo. Léela entera antes de cambiar código.

## Qué es

Pipeline de datos para el dashboard de la DAII (Dirección Académica, de Investigación e Innovación) de la FCFM
(Facultad de Ciencias Físicas y Matemáticas), U. de Chile. Usa **scrapers custom en código**, no
extracción con LLM en cada run: las páginas cambian poco y un parser determinista es barato, testeable y auditable.

El modelo conceptual está en [docs/modelo_datos.md](docs/modelo_datos.md). Es el modelo objetivo: lo que gold
implementa hoy está en `src/daii/gold/models.py`, y si difieren, manda el código.

## Comandos

`make help` lista los atajos (`make install`, `make check`, `make run`, `make crawl SPIDER=… PERSONA=…`).
`make check` corre lint, tipos y tests, pero **no** pre-commit: antes de subir cambios corre también
`uv run pre-commit run --all-files` (ver "Flujo de cambios y revisión").

```bash
uv sync                                   # instalar
uv run playwright install chromium        # una vez, para spiders con Playwright
uv run pre-commit install --allow-missing-config  # instala los hooks de código y de mensaje
uv run pre-commit run --all-files          # Ruff, ty y checks estándar de pre-commit
uv run pytest                             # tests (parsers contra fixtures, sin red)
uv run ruff check --fix && uv run ruff format
uv run ty check src
uv run scrapy list                        # spiders disponibles
uv run scrapy crawl <spider> [-a persona=<slug>]   # un spider; escribe en data/bronze/<spider>/<run_id>/
uv run daii run [--spiders a,b]           # pipeline completo: bronze → quality → silver → gold (flow Prefect)
uv run daii serve                         # deployment programado (cron) en Prefect
uv run daii explorar                      # explorador local (Streamlit) de bronze, silver y gold: http://localhost:8501
```

Pasos sueltos del pipeline, para trabajar con datos ya recopilados:

```bash
uv run daii silver                        # prepara un candidato de silver desde bronze e imprime su build_id
uv run daii gold [--build-id <build_id>]  # publica un candidato en gold
uv run daii versions                      # lista las versiones de datos (manifiestos)
uv run daii diff <anterior> <posterior>   # compara dos versiones publicadas
uv run daii aceptar <spider> <run_id>     # acepta un run en warn que revisaste a mano (caída legítima)
uv run daii logs [--nivel WARNING]        # consulta data/logs.sqlite
```

Variables de entorno (en `.env`, ver `.env.example`): `DAII_DATA` (reemplaza a `data/`), `OPENALEX_API_KEY`
(opcional), `LOG_LEVEL` (por defecto `INFO`) y las de alertas por correo (ver "Observabilidad").

## Arquitectura (medallion, por capas)

```
config/academicos.yaml  ──semillas──▶  src/daii/bronze/      Scrapy (+Playwright) → data/bronze/<spider>/<run_id>/
                                        src/daii/quality/  checks por run → quality.json + email si falla
                                        src/daii/silver/   Polars: normaliza/deduplica → data/versions/<build_id>/silver/
                                        src/daii/gold/     SQLModel + Alembic → data/gold/daii.sqlite
                                        src/daii/flows/    Prefect: el flow que encadena las cuatro capas anteriores
                                        src/daii/explorar/ Streamlit: explorador local, lee data/
```

- **bronze** = lo que dice la fuente, casi sin tocar. Cada run guarda `items.jsonl`, `pages/` (HTML/PDF gzip
  original), `pages.jsonl` (índice), `stats.json` (stats Scrapy) y `quality.json`.
- **silver** usa el último run `ok` de cada spider y omite las fuentes que nunca tuvieron uno. Si ninguna tiene
  un run `ok`, no se prepara una versión nueva. Los runs `warn` y `fail` quedan fuera de la publicación.
  Si un `warn` es una caída legítima, revísalo y acéptalo con `uv run daii aceptar <spider> <run_id>`.
  El correo de alertas indica qué run se está usando.
- **gold** se construye desde una versión de silver.
  - Se reutiliza el snapshot de gold de un build publicado si su esquema sigue vigente.
  - No editar la SQLite a mano.
  - El esquema lo crean las migraciones de Alembic (`src/daii/gold/migrations/`). Al cambiar `gold/models.py`, correr
    `make migration MSG="..."`, revisar el archivo generado y commitearlo (un test exige que coincidan).
- **Trazabilidad:** cada fila de datos académicos de gold debe tener registros en `evidencia` que apunten a
  `itembronze`. Quedan fuera de esta regla las tablas de metadatos, referencia, auditoría y trazabilidad.
  - El id de un ítem extraído es `<spider>/<run_id>#<n>`, donde `n` es la línea de
    `bronze/<spider>/<run_id>/items.jsonl`. Los datos de configuración usan `config:academicos.yaml`.
  - Si la fila fusiona fuentes, también se registra de qué ítem salió cada campo.
  - Una tabla de datos o fusión nueva en gold debe generar su evidencia con `_evidencia()` (`gold/load.py`).
    Un test verifica que no queden filas de datos sin evidencia.
- **Deduplicación:** toda heurística de "esto es el mismo registro" vive en `src/daii/silver/dedup.py` (nunca en
  `transform.py`, `gold/load.py` ni en un spider).
  - Cada heurística tiene su caso real en `tests/test_dedup.py`: uno que fusione y uno que no.
  - Cada unión hecha por una heurística deja una arista en la tabla gold `fusion` (regla y similitud) para auditarla.
  - Las uniones difusas dudosas quedan como candidatos (`candidato_fusion`). Un candidato o una fusión equivocada se
    decide en `config/fusiones_revisadas.yaml` (`fusionar`/`separar`), no con una excepción en el código.
  - Una regla nueva usa un código de `REGLAS_FUSION` con nombre en `config/catalogos.yaml`.
  - **Todo cambio a la deduplicación se documenta en la sección "Deduplicación" del README en el mismo cambio**; sin
    eso no está terminado.
- **Nombres legibles:** gold guarda códigos (`DII`, `revista`, `fondecyt`…) y la tabla `catalogo` trae su nombre
  desde `config/catalogos.yaml`.
  - Para renombrar algo se edita ese archivo, nunca la SQLite. El cambio se ve en la próxima publicación.
  - Al agregar un código a un vocabulario cerrado hay que agregarle nombre: `tests/test_catalogos.py` falla si falta
    (no cubre las métricas de OpenAlex, cuyos nombres pone la API).
  - En el explorador, los códigos se muestran con `datos.nombre()` (SQL) o `datos.catalogo()`.
- Las capas solo dependen hacia atrás (gold lee de silver y bronze, silver lee de bronze). Nunca al revés.
- `explorar/` lee las tres capas, nada del pipeline lo importa y nunca escribe en `data/`. Su única escritura es
  `config/fuentes_personalizadas.yaml`, desde el modo Pipeline. Su diseño (identidad FCFM, estados, gráficos) está en
  `DESIGN.md` y el producto en `PRODUCT.md`.

## Prioridad de fuentes

Una sola, para todos, en `NIVELES` de `src/daii/config.py` (no hay orden por persona):
1. página personal y/o del centro (`sitio_<slug>`, `cmm`, `cr2`);
2. si no, portafolio académico (`portafolio`);
3. si no tiene ninguna de las anteriores, el resto (`orcid`, `ucurriculum`, `dblp`, `openalex`, `anid`).

La misma regla decide qué fuentes están **activas por defecto**: solo el nivel más prioritario que la persona tenga.
Por ejemplo, quien tiene un spider de sitio personal y ORCID solo corre su sitio; quien tiene portafolio y ORCID, solo el
portafolio; quien solo tiene ORCID, corre `orcid` y `openalex`.

La selección en `config/fuentes_personalizadas.yaml` (`<slug>: [spiders]`) reemplaza las fuentes activas por defecto
de esa persona. Guarda solo las excepciones.

Agrega a `NIVELES` cada plataforma o fuente institucional nueva. Los spiders `sitio_<slug>` ya usan la prioridad
de `sitio`. Las fuentes sin nivel explícito comparten la última prioridad y solo se activan por defecto si la
persona no tiene fuentes de mayor prioridad.

## Cómo escribir un spider

Hay tres tipos:

1. **Plataforma** (`spiders/orcid.py`, `openalex.py`, `dblp.py`): consulta una API o un endpoint público. Usar la API
   oficial cuando exista.
2. **Institucional** (`spiders/ucurriculum.py`, `portafolio.py`, `anid.py`, `cmm.py`, `cr2.py`): lee la ficha de cada
   persona en el sitio de una institución.
3. **Sitio personal** (`spiders/sites/<slug>.py`): uno por académico/a. Cubre su sitio, sus subpáginas
   y su CV.

Los tipos 1 y 2 son un spider para *todos* los académicos que tengan ese perfil en `config/academicos.yaml` y la
fuente activa (por defecto según la prioridad de arriba, o su excepción en `config/fuentes_personalizadas.yaml`).

Reglas:

- Heredar de `AcademicSpider` (`spiders/base.py`). Pedir las páginas propias con `self.page(url, callback, persona)`
  desde `async def start(self)`. Así quedan registradas y `related()` no las duplica.
- Emitir ítems **solo** con `self.item(tipo, response, **campos)`. Los campos válidos por tipo están en
  `bronze/items.py` (pydantic, `extra="forbid"`). Un ítem inválido se descarta y quality lo reporta.
- Llamar `yield from self.related(response)` en cada página propia: registra todos los links salientes (`link`)
  y sigue (profundidad 1) los del mismo dominio o de `config/whitelist.yaml` (`pagina`). Pasar `region=` si la
  página tiene menús de navegación ajenos al académico.
- Bronze guarda **texto como aparece**: no traducir, no mapear a catálogos, no inferir. Solo `clean()`/`texts()` y,
  cuando sea obvio, separar campos (título/venue/año). Lo demás va en silver.
- Declarar `expect = {"tipo": mínimo}` con los mínimos que un run sano debe traer (con margen, por ejemplo
  ~50% de lo que hay hoy). Es la alarma principal cuando un sitio cambia de estructura.
- Usar Playwright (`meta={"playwright": True}`) solo si hace falta JS: hoy, entre otros, `portafolio` (una SPA). Ante un desafío
  anti-bot, buscar la API oficial: DBLP bloquea navegadores headless con Anubis, así que `dblp.py` consulta su
  endpoint SPARQL.
- Logs con `daii.log.logger` y un `evento` (ver "Logs"), nunca `self.logger` ni `print`. Si el problema debe alertar,
  además sumar una stat que `quality` lea (p. ej. `daii/page_error`): los logs no cambian el estado del run.
- PDFs: el `Response` no es texto. Usar `pypdf` sobre `response.body`.
- Helpers compartidos van en `spiders/base.py`, nunca se importan de otro spider. Ya existen: `clean`, `texts`,
  `plain`, `anio`/`anios`, `autores`, `email`, `abs_url`, `pdf_texto`, `latex_acentos`, `redact`.
- URLs: pasar el href **crudo** (o `None`) en `url_destino`, `url_organizacion`, `url_curso` y `foto_url`; `item()` las
  vuelve absolutas. Nunca `response.urljoin(x.get(""))`: con href vacío devuelve la URL de la página (dato falso).
- `tipo_actividad` es un vocabulario cerrado (`TipoActividad` en `bronze/items.py`): mapear la sección de la fuente a
  ese vocabulario y dejar el texto original en `descripcion` o `rol`.
- Si no hay título de tesis, `titulo=None`. Nunca rellenar con el programa, el nivel o la línea completa del CV.
- Páginas con datos sensibles en el documento (CVs con RUT): pedirlas con `self.page(..., guardar=False)` para que no
  se archiven en `pages/`.
- No extraer datos sensibles (RUT, fecha de nacimiento, dirección particular, datos de terceros como emails de referencias).
- Nombre del spider: `sitio_<slug_con_guiones_bajos>` para sitios personales (p. ej. `sitio_felipe_bravo`).

### Test obligatorio por spider

- Guardar las páginas en `tests/fixtures/` (HTML o PDF). Conservar el original si puede versionarse. Para páginas
  con datos sensibles, usar una copia anonimizada o una fixture sintética que reproduzca la estructura del parser.
- `tests/spiders/test_<spider>.py`: construir la respuesta con `fixture_response(...)` y validar con
  `run_parse(...)` (ver `tests/spiders/test_ucurriculum.py`). Verificar valores concretos (un título, un año,
  un DOI) y cantidades mínimas, no solo que "algo" salió.
- Cuando un sitio cambie, actualizar la fixture con el mismo criterio de anonimización, ajustar el parser y correr
  el test.

## Observabilidad

- Cada flow y task es visible en la UI de Prefect (`uv run prefect server start` → http://127.0.0.1:4200).
- `quality` evalúa cada run:
  - `fail`: el spider no terminó bien, no trajo ítems o no alcanzó `expect`.
  - `warn`: cayó >50% respecto al run `ok` anterior (por tipo y por persona+tipo), hubo ítems inválidos, excepciones
    en parsers, páginas propias que no bajaron o pestañas incompletas (los links relacionados caídos no alertan).
- Al final del flow se manda **un email** con la tabla de problemas (si hubo). Variables: `SMTP_HOST`,
  `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `ALERT_FROM`, `ALERT_TO` (ver `.env.example`). Sin SMTP
  configurado solo se loguea.

## Logs

Todo el código emite con loguru vía `daii.log` (configuración única en `src/daii/log.py`):

```python
from daii.log import logger

logger.bind(evento="pagina_fallida", persona=slug, url=url).error(f"página propia falló: {err}")
```

- **Campos estándar** (`log.CAMPOS`): `componente`, `evento`, `spider`, `persona`, `run_id`, `build_id`,
  `flow_run_id`, `url`. Cualquier otro campo enlazado queda en `extra` (JSON). Pasar contexto con `bind()`, no con
  kwargs del mensaje (loguru formatearía las llaves del texto).
- **`evento`**: código estable en snake_case que describe qué pasó (`pagina_fallida`, `pestania_incompleta`,
  `run_evaluado`, `silver_preparado`, `gold_publicado`…). Sin `evento` queda `log`. Reutilizar los existentes.
- Solo los puntos de entrada llaman `setup()` (CLI, flow, extensión `Logs` de Scrapy); las librerías solo emiten.
  `logging` estándar (Scrapy, Playwright, etc.) se intercepta y llega con `componente` = nombre del logger.
- **Dónde queda:** consola (texto; dentro de Prefect, en su UI), `bronze/<spider>/<run_id>/log.jsonl` y
  `versions/<build_id>/log.jsonl` (JSON por línea) y `data/logs.sqlite` (todo desde INFO; solo crece).
  Consultar con `uv run daii logs [--run-id X] [--spider S] [--nivel WARNING] [--desde 2026-11-01]`.
- `logs.sqlite` es persistente: su esquema cambia solo con una migración (`make migration ESQUEMA=logs MSG="..."`).

## Diseño del código

Seguimos los principios SOLID, con énfasis en la responsabilidad única (S) y las interfaces pequeñas (I). Son una guía
para que el código sea fácil de leer y cambiar, no una meta que cumplir al pie de la letra.

- **Nombres.** Cada función empieza con un verbo en español y dice sobre qué actúa: `extraer_primer_anio`, no `anio`.
  Las que responden sí o no empiezan con `es_`, `son_`, `tiene_` o `tienen_`. Se exceptúan los nombres que exige una
  librería (`parse` y `start` en Scrapy, `upgrade` en Alembic).
- **Documentación.** Toda función y clase, también las privadas, lleva un docstring de al menos dos líneas: la primera
  dice qué hace y las siguientes aclaran lo que podría quedar ambiguo (qué recibe, qué devuelve, por qué existe o qué
  hace en los casos borde). No repite los tipos de la firma. Un método que sobrescribe a otro se marca con `@override`
  (de `typing`) y no repite el docstring de la clase abstracta; solo lo lleva si agrega algo.
- **Tipos.** Toda función anota lo que recibe y lo que devuelve, para que calce con las que la usan. Los datos del dominio
  viajan en su clase (`Publicacion`, `Proyecto`), no en un `dict`. Un método que sobrescribe a otro respeta los tipos
  que promete la clase abstracta. Excepción por ahora: los spiders emiten con `self.item()`, que devuelve un `dict`.
- **Una responsabilidad.** Una función hace una sola cosa y una clase tiene un solo motivo para cambiar. Si para
  describirla hace falta un "y además", se divide. Una función que responde una pregunta no modifica datos.
  Si una función pasa de unas 40 líneas, revisar si conviene dividirla: es una señal, no un límite.
- **Interfaces pequeñas.** Ninguna clase implementa métodos que no usa. Es preferible tener varias interfaces cortas
  que una que lo pida todo.
- **Clases abstractas.** Se crean solo cuando hay dos o más implementaciones reales, y todas cumplen lo que la clase
  promete: reciben y devuelven lo mismo. Quien las usa depende de la clase abstracta, no de una implementación.
- **Código anterior a estas reglas.** Se adapta por partes, en cambios que no alteran su comportamiento.

```python
def extraer_primer_anio(texto: str | None) -> int | None:
    """Busca el primer año (19xx o 20xx) que aparece en un texto.

    Ignora los números que son parte de un código, como 1240954. Si no hay ningún año, devuelve None.
    """
```

Ruff exige las anotaciones de tipos (reglas `ANN`) y el docstring en módulos, clases y funciones públicas (`D100` a
`D103`), y `ty` comprueba que los tipos calcen. Ninguno revisa el docstring de las funciones privadas, su largo ni los
nombres: eso se mira al revisar el PR. Los archivos anteriores a estas reglas están exentos en `pyproject.toml`; al
ordenar uno, se corrige completo y se quita de esa lista. No se agregan archivos nuevos.

Ponytail pide no crear abstracciones que nadie pidió. Si contradice esta sección, manda esta sección.

## Convenciones

- Python 3.14 (parche exacto en `.python-version`, nunca 3.15), `uv`, `ruff` (line-length 120), `ty`. Polars, no pandas.
- Al cambiar la versión de Python o las dependencias, correr `uv lock` y commitear `uv.lock`: el CI usa
  `uv sync --locked`. Ver "Python y dependencias" en el README.
- Identificadores estables: `slug` de persona (config), DOI, ORCID, código de proyecto.
- Código y nombres de dominio en español (como el modelo de datos). Nombres técnicos en inglés cuando son de librería.
- `data/` no se versiona.
- No scrapear Google Scholar (bloquea y sus términos lo prohíben). Respetar `robots.txt`.

## Skills del repositorio

Las seis skills de Ponytail están en [`.agents/skills/`](.agents/skills) (copia de
[Ponytail v5.3.3](https://github.com/DietrichGebert/ponytail/releases/tag/v5.3.3), con su
[licencia MIT](.agents/skills/LICENSE-ponytail)), disponibles desde cada worktree. Invoca `$ponytail` para implementar,
`$ponytail-review` para revisar un cambio y `$ponytail-audit` para una auditoría; `$ponytail-help` lista las demás.
Las reglas de este archivo siguen aplicando.

## Flujo de cambios y revisión

1. **Aislar el trabajo.** Un worktree por tarea, con su rama propia.
   - Si el entorno ya entregó un worktree, reutilizarlo y crear una rama allí si está en detached HEAD.
   - Para crear uno nuevo, hacerlo dentro de `.worktrees/` en la carpeta principal del proyecto (su `.gitignore` debe
     incluir `/.worktrees/`). Desde esa carpeta, después de `git fetch origin`:
     `git worktree add -b feat/mi-cambio .worktrees/mi-cambio origin/main`.
   - Ejecutar los comandos desde el worktree. Para runs locales, usar su directorio `data/` o un `DAII_DATA` propio.
2. **Implementar por rondas.** Dividir el alcance en cambios coherentes. Para un bug o un comportamiento nuevo con
   lógica, aplicar TDD ligero: escribir o ajustar un caso de pytest, confirmar que falla por el motivo esperado,
   implementar lo mínimo y volver a correrlo. Usar fixtures y pruebas sin red. Para cambios triviales de texto o
   formato basta la comprobación correspondiente. Mantener los tests obligatorios de spiders y deduplicación.
3. **Commitear por funcionalidad y hacer push.** Juntar cada cambio con sus tests, fixtures o documentación
   asociados en un commit verificable. Usar Conventional Commits en los commits y el título del PR.
   - Antes de subir, correr `uv run pre-commit run --all-files` y `make test`. Subir la rama de trabajo al remoto.
   - En cada commit intermedio, agregar `[skip ci]` en una línea del cuerpo, separada del título por una línea en blanco.
   - El push de una rama sin PR ya queda fuera del CI de este repo. Con un PR abierto, GitHub usa el marcador del
     último commit para omitir el CI del PR. [Documentación de GitHub](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/skip-workflow-runs).
4. **Revisar con Ponytail.** Revisar el diff de la rama subida contra su base con `$ponytail-review`. Hacer handoffs
   independientes y sin contexto previo por grupo de módulos afectado (núcleo bronze, spiders de plataforma e institucionales,
   spiders de sitios, quality/silver/gold/flows). Entregar al revisor la base, el commit y los archivos a revisar.
   Si la revisión independiente no está disponible, revisar el diff y dejar constancia en el PR.
5. **Resolver hallazgos.** Corregir o justificar cada hallazgo. Validar de nuevo, commitear las correcciones y
   subirlas. Revisar el diff resultante y repetir si quedan hallazgos pendientes.
6. **Abrir el PR.** Cuando el cambio esté listo para integrar, subir un último commit sin marcador de omisión.
   Usar la [plantilla de GitHub](.github/pull_request_template.md) e incluir el resultado de la revisión y las
   comprobaciones ejecutadas. Si ya existe un PR en borrador, marcarlo como listo para revisión.
7. **Integrar.** Durante las rondas intermedias no esperes el CI. Antes de un merge solicitado, confirma que el CI del
   último commit pasó, revisa el diff final y quita el marcador de omisión del mensaje de squash para que corra el CI
   de `main`.
