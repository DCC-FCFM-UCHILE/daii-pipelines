# Producto: Explorador DAII

App local (Streamlit) para explorar los datos del pipeline DAII (FCFM, U. de Chile) en sus tres capas:
bronze (lo que dijo cada fuente), silver (normalizado) y gold (la SQLite publicada).

Se abre con `uv run daii explorar` (o `make explorar`) en <http://localhost:8501>. Parte en el modo DAII; el selector
«Modo» de la barra lateral cambia a Pipeline.

## Audiencias y modos

| Modo | Quién | Qué necesita | Ve |
|---|---|---|---|
| **DAII** | Personal de la Dirección Académica, de Investigación e Innovación; no técnico | Consultar a un/a académico/a y la producción de la facultad, con confianza en el dato | Solo los datos publicados (gold), con el contacto de cada académico visible. Las páginas de Pipeline le piden cambiar de modo |
| **Pipeline** | Equipo de datos que mantiene los scrapers | Configurar las fuentes por académico, verificar su salud y rastrear el origen de los datos | Las tres capas, configuración de fuentes, salud de runs, fusiones del deduplicador, versiones/diff, logs |

## Tareas principales

1. Encontrar a un/a académico/a y ver todo lo que sabemos de esa persona, por tipo de dato.
2. (Pipeline) Rastrear una fila hasta su origen: gold → silver → ítem bronze (spider, run, URL).
3. Ver resúmenes por tipo y capa: producción en el tiempo; en modo Pipeline, además cobertura por fuente, calidad de campos y filas por capa.
4. (Pipeline) Saber qué spider falló, desde cuándo, y qué run alimenta lo publicado.
5. (Pipeline) Comparar dos versiones publicadas y leer los logs de un run.
6. Entender el modelo de datos y cómo se combinan las fuentes: tablas gold y sus relaciones, y la página «Combinación de fuentes» (ambos modos); contrato bronze y esquema silver (Pipeline).
   La página «Modelo de datos» obtiene los esquemas de los modelos de gold y bronze y de los archivos Parquet de silver.
   En «Combinación de fuentes», la prioridad proviene de la configuración. El equipo de datos debe actualizar
   a mano las reglas de identidad en `src/daii/explorar/conciliacion.py` cuando cambien en silver o gold.

## Tono y principios

- Español, vocabulario del modelo de datos (`docs/modelo_datos.md`): académico, publicación, tesis, dictación, run.
- Herramienta institucional sobria: usa los colores y las tipografías de la FCFM (ver `DESIGN.md`), sin adornos.
- Honesta con el dato: mostrar de qué fuente y versión viene cada cifra; los vacíos se ven, no se esconden.
- La app nunca modifica `data/`. El editor de fuentes guarda en `config/fuentes_personalizadas.yaml`.

## Restricciones

- Local, sin autenticación. Python 3.14, Streamlit, Polars, Altair (incluido en Streamlit).
- Datos chicos (decenas de académicos, miles de filas): sin paginación de servidor.
