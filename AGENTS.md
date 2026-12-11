# Chess Mentor

Chess Mentor es una plataforma de entrenamiento de ajedrez, desarrollada con Django, con un design system propio en CSS puro (tema oscuro), sin frameworks CSS de terceros.
Utiliza AlpineJS como microframework javascript.
Para visualizar puzzles utiliza ChessJS y Chessboard Element JS, este ultimo es una variación de Chessboard.js pero utilizando una etiqueta html personalizada llamada "chess-board".

El objetivo es Chess Mentor es utilizar temas y asignarles puntuación Elo a cada una, de manera que se puede saber donde un jugador es mas fuerte o debil, que se puede interpretar como en que temas conoce mejor o peor el patrón para resolver. Cada semana se elige un set de temas que el usuario debe entrenar.

Los puzzles se eligen de una base de datos de puzzles de lichess.

# Estructura del proyecto

- "core/" es el núcleo del proyecto, donde se ubica settings.py, urls.py
- "chess/" es la app principal, donde se trabaja la logica de negocio.
- "lichess_db_puzzle.csv" es la base de datos original de puzzles de lichess.
- "lichess_puzzles.sqlite3" es la base de datos importada a sqlite y reducido su tamaño.
- ".env/" es el entorno virtual del proyecto.
- ".secret" es donde se ubica las variables de entorno.
- "static/style.css" es el design system (tokens + componentes). "static/drawer.css" es la navegación lateral.

# Frontend y design system

- No se usan frameworks CSS. Todo el estilo vive en "static/style.css" y "static/drawer.css".
- Los colores, espaciados, radios y sombras se declaran como custom properties con el prefijo `--cm-` en `:root`. No hardcodear colores en los templates.
- Tema oscuro por defecto. La paleta usa verde esmeralda como acento principal y ámbar para Elo/highlights.
- Los componentes se nombran con clases propias (`.btn`, `.btn--ghost`, `.btn--outline`, `.btn--primary`, `.panel`, `.stat`, `.cols`, `.theme-pill`, etc.), no con clases de terceros.
- No usar atributos `style=` inline en los templates: todo se resuelve con clases del design system. Tampoco usar `element.style.color` desde el JS: se aplican clases (`text-green`, `text-red`, `text-warning`).
- AlpineJS se carga desde `base.html`. Al usar bindings (`:class`, `x-show`) tener cuidado de no duplicar el atributo `class`.

## Tablas

- Toda tabla va dentro de `.table-wrap` (contenedor con scroll horizontal y el marco) y lleva la clase `.table`. `.table-wrap .table` anula el borde propio para no duplicarlo.
- Las filas de resultado usan `.bg-solved` / `.bg-failed` (no `.row-solved` / `.row-failed`).

## Utilidades de espaciado

- La escala numérica sigue a los tokens `--cm-space-*`: `.mt-3` = 0.75rem, `.mt-5` = 1.5rem, `.mt-6` = 2rem, etc. El número de la utilidad **es** el del token.
- Solo se definen los pasos que se usan. Al añadir una utilidad nueva, hay que actualizar los templates que la necesiten para no romper el ritmo visual.

## Tablero de ajedrez

- El tablero `<chess-board>` se tema desde CSS con `--light-color`, `--dark-color` y `--highlight-color`, que apuntan a los tokens `--cm-board-light`, `--cm-board-dark` y `--cm-board-highlight`.
- `chessboard-element` define dentro de su shadow DOM el color de la notación como el color contrario al de su casilla, lo que la deja ilegible. Se corrige con `chess-board::part(notation)`; el borde gris `#404040` se corrige con `chess-board::part(board)`.
- El tamaño interno del tablero lo calcula la librería a partir de `offsetWidth` del host, por lo que el `aspect-ratio` del host no es lo que manda.
- El resaltado de jugadas usa los tokens `--cm-move-player` (jugada del usuario) y `--cm-move-opponent` (jugada del rival). El JS los lee con `getComputedStyle` del tablero en lugar de escribir el hex a mano.
- Layout de los modos de puzzle: `.puzzle-layout` (tablero a columna completa, resultado al lado cuando hay sitio) y `.board-wrap` para centrar el tablero con sus controles. Vision Rush usa `.vision-layout` para las dos columnas.
- `.puzzle-layout` usa dos container queries contra `.page` (declarado como `container: page / inline-size`):
  - `@container page (min-width: 700px)` activa la segunda columna para el resultado.
  - `@container page (min-width: 780px)` da ancho mínimo al panel de resultado.
  - La columna del resultado usa `auto` para que colapse a 0px cuando el panel está oculto (`display:none`). Con una columna fija (`320px`) el espacio se reservaba siempre y el tablero quedaba descentrado y aplastado.
  - Se consulta el contenedor y no el viewport porque el drawer lateral ocupa 260px en escritorio: el espacio real disponible es menor que el del viewport.

## Drawer lateral

- En escritorio (>=769px) el drawer es fijo y el botón de cerrar lo **colapsa** a un rail de 56px (`body.drawer-collapsed`), no lo oculta.
- En móvil el mismo botón cierra el drawer.
- El icono visible (`×` / `«`) y el `aria-label` los sincroniza `static/drawer.js` según el breakpoint: el JS es la única fuente de verdad para no contradecir al CSS.
- En móvil el botón del drawer está fijo arriba a la izquierda, así que `.page` reserva su altura con `padding-top` en el breakpoint de 768px.
- En desarrollo Django no envía `Cache-Control` ni `ETag` para los archivos estáticos, por lo que el navegador puede servir versiones antiguas del CSS/JS. Por eso los archivos se referencian con `{% static_versioned 'archivo.css' %}`, que añade el mtime como parámetro de versión y fuerza la descarga al cambiar el archivo.

# Documentación

- Después de cada cambio en la plataforma (modelos, vistas, rutas, comandos, frontend o configuración) hay que actualizar la documentación en "docs/".
- Los archivos "docs/*.md" están declarados en "opencode.json" como instrucciones del proyecto, así que una documentación desactualizada también afecta al contexto de trabajo.
- Cada documento de "docs/" cubre un tema; al añadir una funcionalidad nueva, actualiza el documento correspondiente y, si aplica, el índice "docs/README.md".

# Instrucciones de pruebas (testing)

- No agregar tests.py, las pruebas debe realizarla el usuario que te de las instrucciones.
- No modifiques las migraciones ya generadas.

# Estilo de código y convenciones

- html, js y css siguiendo el estilo y convenciones de Prettier.
- En código python seguir las convenciones de PEP8.
- Agregar documentación y comentarios donde sea necesario.
- No escribir código complejo, siempre debe ser simple, sencillo, facil de leer y comprender.
