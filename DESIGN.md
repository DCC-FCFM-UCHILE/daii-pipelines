# Diseño: Explorador DAII

El explorador es una herramienta de trabajo, no una vitrina: usa la identidad institucional de la FCFM con contención y
da prioridad a que los datos se lean rápido.

## Fuente de la identidad

Colores y tipografías extraídos de la hoja de estilos oficial de ingenieria.uchile.cl
(`/.resources/portal-ingenieria/styles/main106.css`, noviembre 2026):

| Token | Hex | Uso en el sitio FCFM | Uso aquí |
|---|---|---|---|
| `rojo-fcfm` | `#da291c` | Color de marca (174 usos) | Nombre de la app en la barra lateral. Es el mismo token que el estado `fail` (`redColor` en `config.toml`): en un botón o una selección se leería como error, así que no se usa en controles |
| `azul-fcfm` | `#324366` | Azul institucional | `primaryColor`: selección, botones, foco, serie única de gráficos |
| `azul-noche` | `#17203e` | Fondos oscuros | Extremo oscuro de la rampa secuencial |
| `tinta` | `#2d2d2d` | Texto | `textColor` |
| `gris` | `#5b5858` | Texto secundario | Captions |
| `gris-claro` | `#e6e6e6` | Bordes y fondos | `borderColor` |

Tipografía: **Lato** (cuerpo, como el sitio FCFM) y **Barlow** (títulos). Ambas de Google Fonts, cargadas por el tema
de Streamlit (`.streamlit/config.toml`), sin CSS propio.

## Reglas

- **Tema solo por `config.toml`.** Nada de `unsafe_allow_html` ni CSS inyectado: Streamlit cambia su DOM entre
  versiones y el CSS a mano se rompe en silencio.
- **Íconos:** Material Symbols de Streamlit (`:material/...:`). Nunca emoji ni glifos Unicode como íconos.
- **Estados de calidad:** siempre ícono y texto, nunca solo color, con `st.badge`.

  | Estado | Color | Ícono |
  |---|---|---|
  | `ok` | verde | `:material/check_circle:` |
  | `warn` | naranja | `:material/warning:` |
  | `fail` | rojo | `:material/error:` |
  | `sin evaluar` | gris | `:material/help:` |
- **Jerarquía:** un `st.title` por página; secciones con `st.subheader`; sin kickers ni etiquetas sobre títulos;
  sin tarjetas de métricas como estructura de página (las métricas solo donde la cifra es la respuesta).
- **Densidad:** tablas `st.dataframe` a todo el ancho, `hide_index=True`, columnas con `column_config`
  (links como `LinkColumn`, años sin separador de miles).
- **Vacíos:** cada estado vacío dice qué falta y qué hacer. Para el equipo de datos (modo Pipeline) es un comando
  (`make run`, `make gold`); para el personal de la DAII (modo DAII), avisar al equipo de datos.

## Gráficos

- Serie única (producción por año, filas por capa): `azul-fcfm`.
- Secuencial (heatmaps de cobertura y % de nulos): rampa de un solo tono `#eef0f5` → `#17203e`.
- Categórico (varias series, p. ej. conteos por tipo en el historial de runs): paleta de referencia
  `#2a78d6 #eb6834 #1baf7a #eda100 #e87ba4 #008300 #6250d6`, en ese orden, sin el rojo (reservado a `fail`).
  Máximo 7 series. Agrupa el resto en «otros». Sobre el fondo blanco (`#ffffff`), tres colores tienen una relación de
  contraste inferior a 3:1 según su luminancia relativa: `#1baf7a` (2,82:1), `#eda100` (2,17:1) y `#e87ba4` (2,69:1).
  Acompaña siempre estos gráficos con una leyenda y la tabla al lado.
- Un solo eje Y, tooltips en cada marca, grilla tenue.
