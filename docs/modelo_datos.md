# Modelo de datos — Dashboard DAII (FCFM, U. de Chile)

Objetivo: que la Dirección Académica, de Investigación e Innovación (DAII) pueda ver, por académico/a, unidad o área: afiliaciones, áreas de investigación, publicaciones, tesis guiadas, proyectos y fondos, cursos, vinculación con el medio, productos (software, datos, patentes) y perfiles en la web.

> **Estado.** Este documento describe el modelo **objetivo**. Lo que el pipeline publica hoy es un subconjunto,
> definido en [`src/daii/gold/models.py`](../src/daii/gold/models.py), que es la referencia de lo implementado; ver
> [«Implementación actual (gold)»](#9-implementación-actual-gold). Donde difieren, la nota **Hoy:** dice qué hay. En
> resumen: no existen, entre otras, `PERSONA`, `ORGANIZACION`, `VENUE`, `AUTORIA`, `INSTRUMENTO` ni `FUENTE`. Solo los académicos
> son filas propias (`Academico`); coautores, estudiantes, organizaciones y venues quedan como texto.

Construido a partir de los sitios de ejemplo (Bravo-Marquez, Toro, Ruiz del Solar, López Moncada, Förster, Verschae, Silva, Orchard) y de la ficha institucional del DCC de Cerda. Lo que aparece en esos sitios y define el modelo:

| Lo que vimos | Ejemplo | Dónde queda en el modelo |
|---|---|---|
| Muchas afiliaciones a la vez, con roles | Bravo: Prof. Asociado DCC + Director IDIA + Investigador Principal CENIA + Investigador IMFD + fundador ReLeLa | `AFILIACION` (persona ↔ organización, rol, fechas) |
| Trayectoria previa en otras universidades | Verschae: Kyoto → UOH → UTFSM → IDIA (2026) | `AFILIACION` con `hasta` |
| Organizaciones anidadas | IDIA ⊂ FCFM ⊂ U. de Chile; grupos PLEIAD, ReLeLa | `ORGANIZACION.padre_id` |
| Proyectos con roles y códigos | Silva: Fondecyt 1170044, Co-PI, PI = Orchard | `PROYECTO` + `PARTICIPACION_PROYECTO` (conecta académicos entre sí) |
| Publicaciones con DOI y PDF | Toro: OOPSLA, POPL, TOPLAS, ICFP… | `PUBLICACION` + `VENUE` + `AUTORIA` |
| Cargos editoriales y comités | Orchard: Editor-in-Chief IJPHM; López: Senior PC CSCW 2026; Silva: AE IEEE TSP | `ACTIVIDAD` (tipo `editorial`, `comite_programa`) |
| Charlas y divulgación | Orchard: keynotes, escuelas de verano; Ruiz del Solar: robótica con niños | `ACTIVIDAD` (tipo `charla`, `divulgacion`) |
| Software y plataformas | ALeRCE (Förster), dashAI (López), Gredex (Toro) | `PRODUCTO` |
| Premios | Silva: IEEE Senior Member, Top 25 Speech Communication | `DISTINCION` |
| Grados y tesis propias | Silva: PhD USC 2008 + título de la tesis | `FORMACION` |
| Muchos perfiles externos | ORCID, Scholar, DBLP, Scopus, WoS, ADS, ACL Anthology, GitHub… | `PERFIL_EXTERNO` (también es la semilla del scraper) |
| Noticias de adjudicaciones | DCC: Toro y Barriere ganan Fondecyt de Iniciación 2025 | `ACTIVIDAD` (tipo `prensa`) enlazada a `PROYECTO` |
| Ficha institucional estructurada (DCC) | Cerda: nombramiento "Profesor Asociado (DCC/IDIA)", grados con año, cursos con código y semestres impartidos, memorias y tesis guiadas con año, proyectos y publicaciones | `ACADEMICO`, `FORMACION`, `CURSO` + `DICTACION`, `TESIS` + `DIRECCION_TESIS`, `PROYECTO` |
| Docencia fuera de la FCFM | Cerda: cursos de Medicina (ME…, TM…, Magíster en Informática Médica) | `CURSO.organizacion_id` puede apuntar a otra facultad |
| Doble adscripción | Cerda, Bravo, López: DCC + IDIA | `AFILIACION` con dos filas vigentes y `ACADEMICO.unidad_principal_id` |

## Decisiones de diseño

1. **Usamos `PERSONA` para todos y `ACADEMICO` como extensión.** Los coautores externos, los estudiantes tesistas y los co-PI de otras universidades también son personas. Así una autoría, una tesis o un proyecto apuntan siempre a `PERSONA`, y el dashboard filtra por `ACADEMICO` cuando corresponde. Esto permite armar redes de colaboración (por ejemplo Silva ↔ Orchard) sin duplicar datos. *Hoy:* solo hay `Academico` (su id es el `slug` de `config/academicos.yaml`); las tablas puente apuntan a él y los coautores van como texto en `Publicacion.autores`.
2. **Una sola tabla `ORGANIZACION` con `tipo` y `padre_id`.** Cubre universidades, facultades, departamentos, centros, institutos Milenio, laboratorios, agencias (ANID, CORFO), empresas y sociedades (IEEE, PHM Society). *Hoy:* no existe; las organizaciones son texto (`Afiliacion.organizacion`).
3. **Trazabilidad en todo.** Toda fila extraída lleva `fuente_id` (→ `FUENTE`), `extraido_en` y `confianza`. El dato puede venir de un scrapeo, de una API (ORCID/OpenAlex) o de ingreso manual.
   - *Hoy:* gold no tiene `fuente_id`; usa `Evidencia` por fila y campo (ver §9).
   - Cuando dos fuentes no coinciden, gana la de mayor nivel en `NIVELES` (`src/daii/config.py`, ver README «Fuentes»).
   - La validación humana (`verificado`) es diseño pendiente; hoy solo se puede decidir una fusión o una separación en `config/fusiones_revisadas.yaml`.
4. **Deduplicación en silver, con identificadores primero.** Se une por identificador cuando existe (DOI de la publicación, código del proyecto, ORCID de `config/academicos.yaml`) y, si no, por reglas por tipo de registro: título normalizado, similitud textual y año.
   - Toda la lógica vive en `src/daii/silver/dedup.py` y cada unión heurística queda en la tabla `fusion` (regla y similitud) para auditarla; las dudosas quedan en `candidato_fusion`. Las reglas están en el README, sección «Deduplicación».
   - *Hoy:* no se deduplica por ROR ni por ISSN/ISBN porque no existen `ORGANIZACION` ni `VENUE`.
5. **Usamos catálogos y no texto libre** donde el dashboard agrega: jerarquía, tipo de publicación, instrumento de financiamiento, área (OCDE/FORD) y nivel de tesis. En gold, los datos guardan el código y la tabla `CATALOGO(campo, codigo, nombre)` trae el nombre que se muestra. Se edita en `config/catalogos.yaml`.

---

## 1. Vista general (relaciones)

```mermaid
erDiagram
    PERSONA ||--o| ACADEMICO : "es (si es académico/a)"
    PERSONA ||--o{ PERFIL_EXTERNO : tiene
    PERSONA ||--o{ AFILIACION : tiene
    ORGANIZACION ||--o{ AFILIACION : recibe
    ORGANIZACION ||--o{ ORGANIZACION : contiene
    PERSONA ||--o{ FORMACION : obtuvo
    ACADEMICO ||--o{ ACADEMICO_AREA : declara
    AREA ||--o{ ACADEMICO_AREA : clasifica
    AREA ||--o{ AREA : subarea

    PUBLICACION ||--|{ AUTORIA : tiene
    PERSONA ||--o{ AUTORIA : firma
    VENUE ||--o{ PUBLICACION : publica
    PUBLICACION ||--o{ PUBLICACION_AREA : clasifica
    AREA ||--o{ PUBLICACION_AREA : agrupa

    TESIS ||--|{ DIRECCION_TESIS : tiene
    PERSONA ||--o{ DIRECCION_TESIS : guia
    PERSONA ||--o{ TESIS : "autor (estudiante)"
    ORGANIZACION ||--o{ TESIS : otorga_grado

    PROYECTO ||--|{ PARTICIPACION_PROYECTO : tiene
    PERSONA ||--o{ PARTICIPACION_PROYECTO : participa
    INSTRUMENTO ||--o{ PROYECTO : financia
    ORGANIZACION ||--o{ INSTRUMENTO : "agencia de"
    PROYECTO ||--o{ PRODUCTO_VINCULO : genera
    PROYECTO }o--o{ PUBLICACION : "financia (PROYECTO_PUBLICACION)"

    CURSO ||--o{ DICTACION : "se dicta en"
    PERSONA ||--o{ DICTACION : dicta
    ORGANIZACION ||--o{ CURSO : imparte

    PERSONA ||--o{ ACTIVIDAD_PARTICIPANTE : realiza
    ACTIVIDAD ||--|{ ACTIVIDAD_PARTICIPANTE : tiene
    ORGANIZACION ||--o{ ACTIVIDAD : "contraparte / organiza"

    PRODUCTO ||--o{ PRODUCTO_VINCULO : vincula
    PERSONA ||--o{ PRODUCTO_AUTOR : crea
    PRODUCTO ||--|{ PRODUCTO_AUTOR : tiene

    PERSONA ||--o{ DISTINCION : recibe
    ORGANIZACION ||--o{ DISTINCION : otorga

    PERFIL_EXTERNO ||--o{ FUENTE : "genera extracciones"
```

> Por legibilidad, el diagrama no dibuja las flechas `fuente_id` → `FUENTE`, pero en el modelo objetivo todas las entidades extraídas tienen esa columna. *Hoy:* gold no tiene `FUENTE`; la trazabilidad la dan `ItemBronze` y `Evidencia` (§9).

---

## 2. Personas, afiliaciones y áreas

```mermaid
erDiagram
    PERSONA {
        uuid id PK
        string nombres
        string apellidos
        string nombre_citacion "ej. Bravo-Marquez, F."
        string orcid UK "nullable"
        string email
        string genero "nullable, para indicadores de equidad"
        string pais
        url foto_url
        text bio
        uuid fuente_id FK
        datetime actualizado_en
    }
    ACADEMICO {
        uuid persona_id PK, FK
        string rut UK "solo si DAII lo provee"
        uuid unidad_principal_id FK "-> ORGANIZACION (depto/IDIA)"
        string jerarquia "Titular|Asociado|Asistente|Instructor|Adjunto"
        string carrera "ordinaria|docente|adjunta"
        int jornada_horas "22|33|44"
        date fecha_ingreso
        date fecha_salida "nullable"
        url sitio_web
        url cv_url
        bool activo
    }
    ORGANIZACION {
        uuid id PK
        string nombre
        string sigla "DCC, DIE, IDIA, CENIA, IMFD, MAS"
        string tipo "universidad|facultad|departamento|iniciativa|centro|instituto_milenio|centro_basal|laboratorio|grupo|agencia|empresa|sociedad|editorial"
        uuid padre_id FK "nullable"
        string ror_id UK "nullable"
        string pais
        url url
        bool es_interna "pertenece a FCFM"
    }
    AFILIACION {
        uuid id PK
        uuid persona_id FK
        uuid organizacion_id FK
        string rol "profesor|director|subdirector|investigador_principal|investigador_asociado|investigador_adjunto|miembro_fundador|coordinador_academico|postdoc|visitante"
        string cargo_texto "texto original"
        date desde
        date hasta "nullable = vigente"
        bool es_principal
        uuid fuente_id FK
    }
    FORMACION {
        uuid id PK
        uuid persona_id FK
        string grado "licenciatura|titulo_profesional|magister|doctorado|postdoctorado"
        string disciplina
        uuid organizacion_id FK
        int anio_inicio
        int anio_fin
        string titulo_tesis
        string supervisor_texto
    }
    AREA {
        uuid id PK
        string nombre
        string taxonomia "OCDE_FORD|ANID|ACM_CCS|libre"
        string codigo "ej. 1.2 / 2.2"
        uuid padre_id FK
    }
    ACADEMICO_AREA {
        uuid persona_id PK, FK
        uuid area_id PK, FK
        bool declarada "true=autodeclarada, false=inferida de publicaciones"
        float peso
    }
    PERFIL_EXTERNO {
        uuid id PK
        uuid persona_id FK
        string plataforma "orcid|scholar|dblp|scopus|wos|openalex|semantic_scholar|researchgate|ads|acl_anthology|github|linkedin|bluesky|youtube|sitio_personal|cv_pdf|portafolio_uchile|ucampus"
        string identificador "ej. 0000-0002-2153-4306"
        url url
        datetime ultima_extraccion
        string estado "pendiente|ok|error|bloqueado"
    }

    PERSONA ||--o| ACADEMICO : es
    PERSONA ||--o{ AFILIACION : tiene
    ORGANIZACION ||--o{ AFILIACION : recibe
    ORGANIZACION ||--o{ ORGANIZACION : contiene
    ORGANIZACION ||--o{ ACADEMICO : "unidad principal"
    PERSONA ||--o{ FORMACION : obtuvo
    ORGANIZACION ||--o{ FORMACION : otorga
    ACADEMICO ||--o{ ACADEMICO_AREA : declara
    AREA ||--o{ ACADEMICO_AREA : clasifica
    AREA ||--o{ AREA : subarea
    PERSONA ||--o{ PERFIL_EXTERNO : tiene
```

> **Hoy:** `Academico` (id = `slug`; nombre, unidad, jerarquía, cargo, ORCID, email, foto y bio, con nombre y unidad que vienen de `config/academicos.yaml`), `PerfilExterno`, `Afiliacion` (la organización es texto), `TituloGrado` (institución como texto) y `Area` (solo el nombre, por académico). No hay `PERSONA`, `ORGANIZACION` ni `ACADEMICO_AREA`.

---

## 3. Producción científica

```mermaid
erDiagram
    PUBLICACION {
        uuid id PK
        string titulo
        string tipo "articulo_revista|conferencia|libro|capitulo|preprint|tesis_publicada|reporte_tecnico|editorial"
        int anio
        date fecha
        string estado "publicado|aceptado|en_revision"
        string doi UK
        string arxiv_id
        string openalex_id
        uuid venue_id FK
        string volumen
        string paginas
        text resumen
        url url_pdf
        bool acceso_abierto
        int citas "snapshot, ver citas_en"
        date citas_en
        bool indexada_wos
        bool indexada_scopus
        uuid fuente_id FK
    }
    VENUE {
        uuid id PK
        string nombre "ej. OOPSLA, TOPLAS, PASP"
        string sigla
        string tipo "revista|conferencia|workshop|editorial_libros"
        string issn
        string isbn
        string editorial "ACM, IEEE, Elsevier, Springer"
        string cuartil_sjr "Q1..Q4 (por año, ver nota)"
        string ranking_core "A*|A|B|C"
        url url
    }
    AUTORIA {
        uuid publicacion_id PK, FK
        int orden PK
        uuid persona_id FK
        string nombre_como_aparece
        bool correspondiente
        uuid organizacion_declarada_id FK "afiliación en el paper"
    }
    PUBLICACION_AREA {
        uuid publicacion_id PK, FK
        uuid area_id PK, FK
    }
    PROYECTO_PUBLICACION {
        uuid proyecto_id PK, FK
        uuid publicacion_id PK, FK
    }

    VENUE ||--o{ PUBLICACION : publica
    PUBLICACION ||--|{ AUTORIA : tiene
    PERSONA ||--o{ AUTORIA : firma
    PUBLICACION ||--o{ PUBLICACION_AREA : clasifica
    PUBLICACION ||--o{ PROYECTO_PUBLICACION : "agradece a"
```

> El cuartil y el ranking CORE cambian cada año. Si el dashboard debe mostrar el cuartil vigente al publicar, conviene una tabla `VENUE_METRICA(venue_id, anio, cuartil, sjr, jif)`. Por ahora queda como atributo simple.

> **Hoy:** `Publicacion` (id = DOI o `t:<título normalizado>`; venue y autores como texto) y la tabla puente `PublicacionAcademico` con `confianza`. Además `Metrica` (valores de OpenAlex por académico). No hay `VENUE`, `AUTORIA` ni vínculos con áreas o proyectos.

---

## 4. Formación de capital humano (tesis)

```mermaid
erDiagram
    TESIS {
        uuid id PK
        string titulo
        uuid estudiante_id FK "-> PERSONA"
        string nivel "memoria_titulo|magister|doctorado|postdoctorado"
        string programa "ej. Magíster en Ciencia de Datos (MDS)"
        uuid organizacion_id FK "unidad que otorga"
        int anio_inicio
        int anio_fin
        string estado "en_curso|aprobada|abandonada"
        url url_repositorio "repositorio.uchile.cl"
        uuid fuente_id FK
    }
    DIRECCION_TESIS {
        uuid tesis_id PK, FK
        uuid persona_id PK, FK
        string rol "guia|coguia|comision|supervisor_postdoc"
    }
    TESIS ||--|{ DIRECCION_TESIS : tiene
    PERSONA ||--o{ DIRECCION_TESIS : guia
    PERSONA ||--o{ TESIS : escribe
```

> **Hoy:** `MemoriaTesis` (el estudiante es texto: `estudiante`) y `DireccionTesis` (académico ↔ tesis, con rol).

---

## 5. Proyectos y financiamiento

```mermaid
erDiagram
    INSTRUMENTO {
        uuid id PK
        uuid agencia_id FK "-> ORGANIZACION (ANID, CORFO, ERC, empresa)"
        string programa "Fondecyt|Fondef|Milenio|Basal|PIA|Anillo|Fondequip|IDeA|Startup|Internacional|Industria|Interno_UChile"
        string nombre "ej. Fondecyt Regular, Fondecyt Iniciación, Fondecyt Postdoctorado"
    }
    PROYECTO {
        uuid id PK
        string codigo UK "ej. 1170854, 14IDL4-30327"
        string titulo
        uuid instrumento_id FK
        uuid institucion_ejecutora_id FK
        date inicio
        date fin
        string estado "postulado|adjudicado|en_ejecucion|finalizado"
        decimal monto_total
        string moneda "CLP|USD|EUR"
        text resumen
        url url
        uuid fuente_id FK
    }
    PARTICIPACION_PROYECTO {
        uuid proyecto_id PK, FK
        uuid persona_id PK, FK
        string rol "investigador_responsable|coinvestigador|director|director_alterno|investigador_asociado|investigador_principal|coordinador|investigador_adjunto|investigador_joven|investigador_patrocinante|tesista|postdoctorado"
        date desde
        date hasta
    }
    INSTRUMENTO ||--o{ PROYECTO : financia
    PROYECTO ||--|{ PARTICIPACION_PROYECTO : tiene
    PERSONA ||--o{ PARTICIPACION_PROYECTO : participa
```

> Los centros Basal o Milenio (CENIA, IMFD, MAS, AMTC) son a la vez `ORGANIZACION` (para afiliarse) y `PROYECTO` (para contar la adjudicación y el monto). Ambos registros se conectan con `PROYECTO.institucion_ejecutora_id`, o se reconocen por compartir la sigla.

> **Hoy:** `Proyecto` (id = código o hash del título; programa e instrumento como códigos cerrados, financiamiento con el texto de la fuente y monto como texto) y `ParticipacionProyecto` (una fila por proyecto, persona y rol; `rol` es un código y el texto de cada página está en `Evidencia.valor`). No hay `INSTRUMENTO` ni ejecutora.

---

## 6. Docencia

```mermaid
erDiagram
    CURSO {
        uuid id PK
        string codigo UK "CC5205, CC6205, EL4106"
        string nombre
        uuid organizacion_id FK "departamento"
        string nivel "pregrado|magister|doctorado|diplomado|educacion_continua"
        int creditos
        url url_programa
        url url_repositorio "ej. github.com/dccuchile/CC6205"
    }
    DICTACION {
        uuid id PK
        uuid curso_id FK
        uuid persona_id FK
        int anio
        string semestre "otono|primavera|verano"
        string seccion
        string rol "profesor|coprofesor|auxiliar"
        int inscritos
        float evaluacion_docente "si DAII la provee"
    }
    CURSO ||--o{ DICTACION : "se dicta en"
    PERSONA ||--o{ DICTACION : dicta
```

> **Hoy:** `Asignatura` (solo código y nombre) y `Docencia` (año, período, rol e institución como texto, apuntando a `Academico`).

---

## 7. Vinculación con el medio, productos y distinciones

```mermaid
erDiagram
    ACTIVIDAD {
        uuid id PK
        string tipo "ver TipoActividad en src/daii/bronze/items.py (charla|keynote|tutorial|editorial|comite_programa|...)"
        string titulo
        text descripcion
        uuid organizacion_id FK "contraparte o evento"
        string evento "ej. CSCW 2026, ICCA 2011"
        date fecha_inicio
        date fecha_fin
        string ambito "nacional|internacional"
        string publico "academico|escolar|industria|estado|general"
        url url
        uuid proyecto_id FK "nullable, ej. noticia de una adjudicación"
        uuid fuente_id FK
    }
    ACTIVIDAD_PARTICIPANTE {
        uuid actividad_id PK, FK
        uuid persona_id PK, FK
        string rol "expositor|editor_jefe|editor_asociado|chair|miembro|mencionado"
    }
    PRODUCTO {
        uuid id PK
        string tipo "software|dataset|patente|spin_off|plataforma|modelo|licencia"
        string nombre "ALeRCE, dashAI, Gredex"
        text descripcion
        url url
        url repositorio "GitHub/Zenodo"
        string identificador "DOI Zenodo, n° patente"
        date fecha
        string estado "activo|archivado|solicitada|concedida"
    }
    PRODUCTO_AUTOR {
        uuid producto_id PK, FK
        uuid persona_id PK, FK
        string rol "lider|desarrollador|inventor|subdirector"
    }
    PRODUCTO_VINCULO {
        uuid producto_id PK, FK
        uuid proyecto_id FK "nullable"
        uuid publicacion_id FK "nullable"
    }
    DISTINCION {
        uuid id PK
        uuid persona_id FK
        string nombre "IEEE Senior Member, Top 25 paper"
        uuid otorgante_id FK "-> ORGANIZACION"
        int anio
        string tipo "premio|beca|membresia_honor|reconocimiento"
        url url
    }
    ACTIVIDAD ||--|{ ACTIVIDAD_PARTICIPANTE : tiene
    PERSONA ||--o{ ACTIVIDAD_PARTICIPANTE : realiza
    PRODUCTO ||--|{ PRODUCTO_AUTOR : tiene
    PERSONA ||--o{ PRODUCTO_AUTOR : crea
    PRODUCTO ||--o{ PRODUCTO_VINCULO : vincula
    PERSONA ||--o{ DISTINCION : recibe
```

> **Hoy:** `Actividad` (una fila por académico, con su rol), `Producto` + `ProductoAcademico`, `Distincion` (otorgante como texto), y dos tablas que el modelo objetivo no tiene: `LinkDescubierto` y `PaginaRelacionada`, con los links y páginas que los spiders encuentran. No hay `PRODUCTO_VINCULO` ni `ACTIVIDAD_PARTICIPANTE`.

---

## 8. Trazabilidad y scraping

```mermaid
erDiagram
    FUENTE {
        uuid id PK
        uuid perfil_externo_id FK "nullable"
        string tipo "scrape_html|api|pdf|manual|planilla_daii"
        url url
        datetime extraido_en
        string hash_contenido "detecta cambios"
        string parser "nombre y versión del extractor"
        string estado "ok|error|parcial"
        text log
    }
    PERFIL_EXTERNO ||--o{ FUENTE : "genera"
```

Columnas comunes en el modelo objetivo, para todas las entidades extraídas: `fuente_id`, `extraido_en`, `confianza` (0–1) y `verificado` (bool, validación humana).

> **Hoy:** gold no tiene `FUENTE` ni columnas comunes. La procedencia está en `ItemBronze` y `Evidencia` (sección siguiente). `confianza` existe solo en `PublicacionAcademico` y `verificado` no existe. El estado de cada spider está en `ScrapeRun`.

---

## 9. Implementación actual (gold)

El esquema real está en [`src/daii/gold/models.py`](../src/daii/gold/models.py) y lo crean las migraciones de Alembic. Estas son sus tablas:

| Grupo | Tablas | Qué guardan |
|---|---|---|
| Académico | `Academico`, `PerfilExterno`, `Afiliacion`, `TituloGrado`, `Area`, `Metrica` | Una fila por académico (id = `slug`) y lo que se sabe de él/ella. Organizaciones e instituciones son texto |
| Producción | `Publicacion` + `PublicacionAcademico`, `Proyecto` + `ParticipacionProyecto`, `MemoriaTesis` + `DireccionTesis` | Entidades compartidas con clave estable (DOI, código o hash) y una tabla puente hacia `Academico` |
| Docencia | `Asignatura` + `Docencia` | La asignatura es compartida; cada docencia apunta a un académico |
| Vinculación | `Actividad`, `Producto` + `ProductoAcademico`, `Distincion` | Actividades, productos y distinciones |
| Links | `LinkDescubierto`, `PaginaRelacionada` | Lo que los spiders encuentran en los sitios (no están en el modelo objetivo) |
| Trazabilidad | `ItemBronze`, `Evidencia` | De qué ítem bronze salió cada fila y cada campo |
| Auditoría de la deduplicación | `Fusion`, `CandidatoFusion` (`candidato_fusion`) | Qué unió el deduplicador y qué dejó pendiente |
| Operación | `Catalogo`, `ScrapeRun`, `DataRelease` | Nombres legibles de los códigos, estado de cada spider y versión publicada |

**Nombres.** Gold usa los que se muestran públicamente en el Portafolio Académico y en la base de proyectos de ANID.
Bronze y silver conservan los suyos, para que los datos ya descargados sigan sirviendo.

| Gold | Bronze y silver | De dónde viene el nombre |
|---|---|---|
| `Asignatura` | `dictacion` (código y nombre) | Portafolio: «Nombre de asignatura» |
| `Docencia` | `dictacion` | Portafolio: pestaña «Docencia» |
| `Docencia.periodo` | `semestre` | Portafolio: «Periodo» |
| `TituloGrado` | `formacion` | Portafolio: «Títulos o grados académicos» |
| `MemoriaTesis` | `tesis` | Portafolio: pestaña «Memorias y tesis» |
| `Proyecto.programa` | silver `programa` (del código o de `fuente`) | Portafolio: «Programa»; ANID: `PROGRAMA` |
| `Proyecto.instrumento` | silver `instrumento` (del código o de `fuente`) | ANID: `INSTRUMENTO`; en el Portafolio, «Fuente» |
| `Proyecto.anio_concurso` | silver `anio_concurso` (del código o de `fuente`) | ANID: el año del nombre del concurso («Regular 2023»), no `AGNO_CONCURSO` |
| `Proyecto.financiamiento` | `fuente` | Nombre propio: el texto original, sin equivalente público |
| `ParticipacionProyecto.rol` | silver `rol_norm` (de `rol`; un texto puede decir varios) | Bases de ANID: Investigador/a Responsable, Director/a, Coordinador/a (Fondequip), Coinvestigador/a… Un «PI» de Fondecyt se lee como responsable. En Milenio, un «asociado» de un proyecto que empezó entre 2010 y 2020 se lee como principal, porque en 2021 cambió el nombre |
| `Academico.jerarquia` y `cargo` | `cargo` | Portafolio: jerarquía en la cabecera y tabla «Cargos» |

### Trazabilidad

Gold usa dos tablas para conservar los ítems de origen de cada fila, incluso después de fusionar registros
de distintas fuentes.

- **`ItemBronze`**: un ítem bronze usado en la versión. Su id `<spider>/<run_id>#<n>` es la línea `n` de
  `bronze/<spider>/<run_id>/items.jsonl`. Guarda la `url` y el `observacion_id` de la página archivada en
  `pages.jsonl`. Los datos que vienen de `config/academicos.yaml` usan el ítem `config:academicos.yaml`.
- **`Evidencia(tabla, fila_id, item_id, campo, valor)`**: `fila_id` es el `json_array` de la PK de la fila, por ejemplo
  `'[3]'` o `'["10.1/x","slug"]'`. En claves compuestas, pasa las columnas a `json_array` en el orden de la clave primaria.
  - `campo = ''` significa que el ítem respalda la fila completa.
  - Si `campo` contiene un nombre, por ejemplo `venue`, el ítem aportó el valor de ese campo. También hay evidencia
    por campo en tablas como `titulogrado` y `docencia`.
  - `valor` es el texto que dice ese ítem cuando gold guarda un código en su lugar. Hoy solo lo usa
    `participacionproyecto.rol`: si ORCID dice «PI» y DBLP «Principal Investigator», la fila tiene un solo
    `investigador_principal` y la evidencia, los dos textos.

Para consultar los ítems que respaldan cada publicación, filtra por tabla, clave y tipo de evidencia.

```sql
SELECT p.id, e.item_id
FROM publicacion p
JOIN evidencia e ON e.tabla = 'publicacion' AND e.fila_id = json_array(p.id) AND e.campo = '';
```

Para ver con qué texto dijo cada página el rol de una persona en un proyecto:

```sql
SELECT r.proyecto_id, r.academico_id, r.rol, i.spider, e.valor
FROM participacionproyecto r
JOIN evidencia e ON e.tabla = 'participacionproyecto' AND e.campo = 'rol'
  AND e.fila_id = json_array(r.proyecto_id, r.academico_id, r.rol)
JOIN itembronze i ON i.id = e.item_id;
```

Al fusionar filas se reúnen sus evidencias de fila y se conserva el origen de cada valor elegido.
Silver guarda los ítems de origen en `item_ids` y, en las publicaciones, identifica en `origen` el ítem que aportó cada campo.

### Auditoría de la deduplicación

- **`Fusion(tabla, fila_id, item_a, item_b, regla, similitud)`**: una arista por cada unión hecha por una heurística.
  Las uniones por clave idéntica (mismo DOI, filas iguales) no la dejan. `regla` es un código con nombre en
  `config/catalogos.yaml`.
- **`CandidatoFusion`**: pares que la heurística no unió por dudosos (`similitud` y `diferencia`). Siguen siendo dos
  filas hasta que alguien decida en `config/fusiones_revisadas.yaml` (`fusionar` o `separar`).

### Operación

- **`Catalogo(campo, codigo, nombre)`**: el nombre que se muestra de cada código. Se edita en `config/catalogos.yaml`.
- **`ScrapeRun`**: último run evaluado de cada spider (`estado`, `problemas`, `conteos`) y el `run_en_uso` que alimenta silver.
- **`DataRelease`**: una fila con el `build_id` publicado y su fecha; enlaza la SQLite con `data/versions/<build_id>/`.

---

## 10. Preguntas que el dashboard debe poder responder

Cada pregunta indica si el modelo implementado ya la responde (*hoy: sí, parcial o no*).

- ¿Cuántas publicaciones WoS/Scopus Q1 tuvo cada departamento o área en los últimos 5 años? → `PUBLICACION` × `AUTORIA` × `ACADEMICO.unidad_principal_id` × `VENUE`. *Hoy: parcial.* Hay `indexada_wos`, `indexada_scopus` y la unidad, pero no hay cuartil (no existe `VENUE`).
- ¿Quiénes tienen un Fondecyt vigente como IR y cuánto suman los montos? → `PROYECTO` × `PARTICIPACION_PROYECTO` × `INSTRUMENTO`. *Hoy: parcial.* `Proyecto` trae programa, instrumento (si la fuente lo dice) y años, y `ParticipacionProyecto` el `rol` normalizado, pero el monto es texto y no todas las fuentes dicen el rol.
- ¿Qué académicos colaboran entre sí, dentro o fuera de su departamento? → `AUTORIA` y `PARTICIPACION_PROYECTO` (grafo persona–persona). *Hoy: parcial.* Las tablas puente unen a los académicos de la lista; los coautores externos son texto.
- ¿Cuántas tesis de doctorado o magíster guía cada académico? → `DIRECCION_TESIS` × `TESIS`. *Hoy: sí.*
- ¿Quiénes trabajan en IA, astro o energía y en qué centros participan? → `ACADEMICO_AREA` + `AFILIACION`. *Hoy: parcial.* Áreas y organizaciones son texto sin normalizar.
- ¿Cuántas dictaciones registra cada académico por semestre? → `DICTACION`. *Hoy: parcial.* Se pueden contar las dictaciones con año y semestre conocidos. La cobertura histórica es incompleta y no se registran horas de docencia.
- ¿Qué vinculación con el medio y qué productos de transferencia hay? → `ACTIVIDAD`, `PRODUCTO`. *Hoy: sí.*
- ¿Qué perfiles están desactualizados o tienen datos sin verificar? → `PERFIL_EXTERNO.ultima_extraccion`, `verificado`. *Hoy: no.* Esas columnas no existen; `ScrapeRun` solo dice si cada spider está sano.

---

## 11. Fuentes de datos

La columna **Hoy** dice qué spider la usa; «—» es una fuente identificada que el pipeline todavía no extrae. La lista de spiders y su prioridad están en el README, sección «Fuentes».

### 11.1 Fuentes generales (para todo el cuerpo académico)

| Fuente | URL | Qué entrega | Cómo | Hoy |
|---|---|---|---|---|
| Cuerpo académico FCFM | https://ingenieria.uchile.cl/sobre-la-fcfm/organizacion/personas/cuerpo-academico | Lista de académicos por departamento (semilla de `ACADEMICO`) | HTML | — (la lista sale de `config/academicos.yaml`) |
| Ejemplo por depto. (DCC) | http://ingenieria.uchile.cl/sobre-la-fcfm/organizacion/personas/cuerpo-academico/ciencias-de-la-computacion | Ficha individual (`?qui_id=`) | HTML | — |
| Portafolio académico U. de Chile | https://portafolio-academico.uchile.cl/perfil/{id}-{nombre} | Nombramientos, cargos, docencia U-Campus, publicaciones con indexación WoS/Scopus, proyectos, tesis y extensión | HTML (SPA: Playwright y paginación por clics) | `portafolio` |
| IDIA – Iniciativa de Datos e IA | https://idia.uchile.cl/ | Académicos IDIA | HTML | — |
| **DCC – fichas de académicos** | https://dcc.uchile.cl/nosotros/academicos/ → https://dcc.uchile.cl/nosotros/academico/{slug}/ | Fichas estructuradas con nombramiento, grados, cursos por semestre (últimos 7 años), tesis guiadas, proyectos y publicaciones. El índice enlaza a decenas de fichas; solo algunos académicos de `config/academicos.yaml` tienen `ucurriculum` | HTML | `ucurriculum` |
| U-Cursos (público) | http://www.u-cursos.cl/ingenieria/{codigo}/ | Página y programa de cada curso | HTML | — |
| uPapers DCC | https://upapers.dcc.uchile.cl/ | Publicaciones del DCC | HTML | — |
| DCC – Fondecyt/Fondef/Laboratorios | https://dcc.uchile.cl/ (menú Investigación) | Proyectos y laboratorios del depto. | HTML | — |
| DCC – académicos y noticias | https://dcc.uchile.cl/ · https://comunicaciones.dcc.uchile.cl/news/ | Personas y prensa (adjudicaciones) | HTML | — |
| Noticias FCFM | https://ingenieria.uchile.cl/noticias/ | Prensa, vinculación | HTML | — |
| Repositorio de tesis U. de Chile | https://repositorio.uchile.cl/ | Tesis, guías, año | OAI-PMH: https://repositorio.uchile.cl/oai/request | — |
| U-Campus / catálogo de cursos | https://ucampus.uchile.cl/ | Cursos y dictaciones (requiere acceso; mejor exportado por DAII) | manual/API interna | — (el portafolio ya trae la docencia U-Campus) |
| ANID – Portal del Investigador | https://investigadores.anid.cl/es/public_search/researcher?id={n} | Currículo, producción con DOI y proyectos con fuente y años (sin código ni rol) | HTML | `anid` |
| ANID – Repositorio | https://repositorio.anid.cl/ | Proyectos Fondecyt/Fondef con código, IR y monto | HTML/OAI | — |
| ANID – Datos abiertos | https://github.com/ANID-GITHUB | Bases históricas de proyectos adjudicados (CSV) | CSV | — |
| ORCID API pública | https://pub.orcid.org/v3.0/{orcid}/record | Trabajos, empleos, educación, fondos | JSON | `orcid` |
| OpenAlex | https://api.openalex.org/authors?filter=orcid:{orcid} · https://api.openalex.org/works?filter=author.id:{id} | Publicaciones, citas, venues, temas, instituciones (ROR) | JSON, gratis | `openalex` |
| OpenAlex – institución U. de Chile | https://api.openalex.org/institutions/ror:047gc3g35 | Toda la producción UChile para cruzar | JSON | — |
| Crossref | https://api.crossref.org/works/{doi} | Metadatos por DOI y fondos declarados (funder) | JSON | — |
| DBLP | https://sparql.dblp.org/sparql | Publicaciones de computación | SPARQL. Las páginas de dblp.org están detrás de Anubis, que bloquea navegadores headless, y no se evade | `dblp` |
| Semantic Scholar | https://api.semanticscholar.org/graph/v1/author/{id}/papers | Papers y citas | JSON | — |
| NASA ADS | https://ui.adsabs.harvard.edu/ (API: https://api.adsabs.harvard.edu/v1/) | Astronomía (Förster) | JSON, requiere token | — |
| ACL Anthology | https://aclanthology.org/people/ | NLP | HTML/BibTeX | — |
| ROR | https://api.ror.org/organizations?query={nombre} | Normalizar `ORGANIZACION` | JSON | — |
| Scimago (SJR) | https://www.scimagojr.com/journalrank.php | Cuartiles por año | CSV | — |
| CORE Rankings | https://portal.core.edu.au/conf-ranks/ | Ranking de conferencias | CSV | — |
| Google Scholar | https://scholar.google.com/citations?user={id} | Citas, índice h | **No se scrapea:** bloquea y sus términos lo prohíben (AGENTS.md). Solo se guarda el enlace del perfil | — |
| CMM | https://www.cmm.uchile.cl | Fichas de investigadores del CMM | HTML | `cmm` |
| CR2 | https://www.cr2.cl | Fichas del CR2: papers con línea CR2, indexación y acceso abierto | HTML | `cr2` |
| CENIA / IMFD / MAS / AMTC | https://www.cenia.cl · https://imfd.cl · https://astrofisicamas.cl · http://www.amtc.cl | Afiliaciones a centros | HTML | — |
| Sitios personales y CV | el `sitio` de cada perfil en `config/academicos.yaml` | Secciones del sitio, subpáginas y CV (HTML o PDF) | HTML/PDF | `sitio_<slug>` |

### 11.2 Lista de académicos

La lista vigente es [`config/academicos.yaml`](../config/academicos.yaml): cada entrada tiene `slug`, `nombre`, `unidad` y sus `perfiles` (la cabecera del archivo explica cada clave). Es también la semilla de los spiders. Para agregar a alguien, ver README, «Agregar un académico». Los sitios personales tienen un spider por persona en `src/daii/bronze/spiders/sites/`.

### 11.3 Cómo se obtiene cada dato hoy

Todos los scrapers son deterministas y están escritos en código, uno por fuente o por sitio. No se usa un LLM en los runs.

| Dato | De dónde sale hoy |
|---|---|
| Lista de académicos, nombre, unidad y ORCID | `config/academicos.yaml`, a mano |
| Identificadores | El ORCID se escribe en la config; OpenAlex busca el autor por ORCID y DBLP usa el `dblp` de la config |
| Publicaciones | `orcid`, `openalex`, `dblp`, `portafolio`, `ucurriculum`, `cr2`, `anid` y los sitios personales. Se deduplican por DOI o título (ver README, «Deduplicación»). La indexación WoS/Scopus viene de `portafolio` y `cr2` |
| Proyectos | `orcid`, `portafolio`, `ucurriculum`, `anid` (sin código ni rol) y los sitios personales. No se usa el CSV de ANID |
| Tesis | `portafolio`, `ucurriculum` y los sitios personales. No se cosecha `repositorio.uchile.cl` |
| Cursos y dictaciones | `ucurriculum` (cursos por semestre), la docencia U-Campus del `portafolio` y los sitios personales. No se pide exportación a DAII |
| Sitios personales y CVs | Un spider por persona (`sitio_<slug>`); los PDFs se leen con `pypdf`. Sin datos sensibles (RUT, nacimiento, dirección) |
| Cuartiles SJR y ranking CORE | No se extraen |

---

## Apéndice. Notas de los sitios de ejemplo

Observaciones del análisis inicial de los sitios, antes de escribir los spiders. Pueden haber cambiado.

- **Bravo-Marquez:** sitio con CV web y PDF; muchos perfiles externos (ORCID, DBLP, Scopus, WoS, ACL, GitHub).
- **Toro:** sitio con secciones Papers, Students, Projects y Teaching; los PDFs del grupo PLEIAD siguen el patrón `{anio}/{autor}-{venue}{anio}.pdf`.
- **Ruiz del Solar:** sitio antiguo y con poca información; hay que completarlo con ORCID, OpenAlex y portafolio.
- **López Moncada:** el sitio responde 429 si se piden muchas páginas seguidas; hace falta limitar la tasa.
- **Silva:** el CV es un PDF de ~2019 con formación, proyectos con código Fondecyt y rol, distinciones y publicaciones; hay que contrastarlo con ORCID y OpenAlex.
- **Orchard:** sitio WordPress; el contenido también sale en JSON desde `/wp-json/wp/v2/pages`, que es más fácil que parsear el HTML.
- **Cerda:** la ficha del DCC trae títulos y grados, docencia, memorias y tesis, proyectos y publicaciones. Dicta cursos en Medicina y guía tesis aplicadas a salud.
