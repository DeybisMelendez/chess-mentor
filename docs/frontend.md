# Frontend y design system

El proyecto **no usa frameworks CSS** (ni Bootstrap, ni Tailwind). Todo el
estilo vive en `static/style.css` (design system) y `static/drawer.css`
(navegación lateral). El JS interactivo usa **AlpineJS**.

## Reglas generales

- Tema **oscuro** por defecto. Paleta con verde esmeralda como acento principal
  y ámbar para Elo/highlights.
- Los colores, espaciados, radios y sombras se declaran como custom properties
  con prefijo `--cm-` en `:root`. **No** se hardcodean colores en los templates.
- Los componentes se nombran con clases propias (`.btn`, `.btn--ghost`,
  `.btn--outline`, `.btn--primary`, `.panel`, `.stat`, `.cols`,
  `.theme-pill`, etc.).
- **No** usar `style="..."` inline en templates ni `element.style.color` desde
  JS. Para colores usar clases (`text-green`, `text-red`, `text-warning`).
- HTML/CSS/JS siguen el estilo de Prettier (`.prettierignore` excluye `*.html`).

## Estructura de las páginas

- `base.html` define el documento, carga `style.css`, `drawer.css`, AlpineJS
  desde CDN y `drawer.js`, e incluye `nav.html`.
- El contenido va dentro de `<main class="page">` con
  `{% block content %}`.
- La clase `.page` se declara como `container: page / inline-size` para las
  container queries de los modos de puzzle.

## Tablas

- Toda tabla va dentro de `.table-wrap` (contenedor con scroll horizontal y
  marco) y lleva la clase `.table`.
- `.table-wrap .table` anula el borde propio para no duplicarlo.
- Las filas de resultado usan `.bg-solved` / `.bg-failed` (no `.row-solved` /
  `.row-failed`).

## Utilidades de espaciado

- La escala numérica sigue los tokens `--cm-space-*`: `.mt-3` = `0.75rem`,
  `.mt-5` = `1.5rem`, `.mt-6` = `2rem`, etc. El número de la utilidad **es** el
  del token.
- Solo se definen los pasos que se usan. Al añadir una utilidad nueva hay que
  actualizar los templates que la necesiten para no romper el ritmo visual.

## Componentes de Chess Solitaire

- `.solitaire-actions` es la barra superior del tablero de Chess Solitaire:
  agrupa **Abandonar**, **Continuar** y **Ver resultados** arriba, para no
  tener que bajar hasta el panel de resultado (sobre todo en móvil). En pantallas
  de ≤480px los botones se apilan a ancho completo.
- `.classification-badge` es la insignia de clasificación de una jugada
  (emoji + etiqueta). Sus modificadores (`--gold`, `--success`, `--warning`,
  `--danger`, `--muted`) usan los tokens semánticos del design system, con
  texto claro sobre fondo oscuro para mantener el contraste. El mapeo
  código → (emoji, clase) vive en `chess_mentor/templatetags/solitaire_tags.py`;
  las filas que añade el JS usan un mapa paralelo.
- `.move-badges` agrupa los marcadores de relación con el GM y el motor que
  aparecen junto a "Tu jugada" en el historial: **GM** (`.badge--gold`),
  **↑ GM** (`.badge--info`, mejor que el GM) y **Mejor** (`.badge--success`,
  mejor del motor). Los modificadores `.badge--info` y `.badge--success` se
  añadieron al componente `.badge`.
- `.legend` es la leyenda desplegable del historial (`<details>`/`<summary>`,
  sin JS) que explica esos marcadores al hacer clic.

## Tablero de ajedrez

El tablero se implementa con **Chessboard Element** (`<chess-board>`, variante
de Chessboard.js con etiqueta HTML personalizada) y **ChessJS** para la lógica.

- Se tema desde CSS con `--light-color`, `--dark-color` y
  `--highlight-color`, que apuntan a `--cm-board-light`, `--cm-board-dark` y
  `--cm-board-highlight`.
- `chessboard-element` pinta la notación con el color contrario al de la casilla
  (ilegible); se corrige con `chess-board::part(notation)`. El borde gris se
  corrige con `chess-board::part(board)`.
- El tamaño interno lo calcula la librería a partir del `offsetWidth` del host,
  así que el `aspect-ratio` del host no manda.
- El resaltado de jugadas usa `--cm-move-player` (jugada del usuario),
  `--cm-move-opponent` (jugada del rival), `--cm-move-historical` (jugada del
  GM) y `--cm-move-best` (mejor de Stockfish). El JS lee esos valores con
  `getComputedStyle` en lugar de escribir el hex a mano. Los tonos son claros y
  con matices bien separados (ámbar, verde, azul y violeta) para contrastar
  tanto con las casillas claras como con las oscuras; el relleno es tenue para
  no lavar el tablero.
- Cuando dos o tres jugadas comparten casilla (por ejemplo, si la del usuario
  coincide con la histórica), `SolitaireSession.showMarkers` agrupa los colores
  por casilla y dibuja **anillos concéntricos**, uno por color, sobre un
  relleno mezclado. Así ningún color pisa a otro; las casillas de una sola
  jugada mantienen el anillo + relleno clásico.
- En Chess Solitaire, tras proponer una jugada se marcan simultáneamente en el
  tablero la jugada del usuario, la histórica y la mejor del motor, con la
  leyenda `.marker-legend` debajo del panel.
- El marcado estándar del tablero vive en `chess_mentor/templates/chess/_board.html`
  y la carga de dependencias en `_board_scripts.html`.
- Los scripts de integración están en `static/js/chess/`: `board.js`,
  `engine.js`, `highlight.js`, `index.js`, `promotion.js`,
  `puzzle-session.js`, `solitaire-session.js`, `sound.js`.
- `solitaire-session.js` implementa el flujo "propón y revela" de Chess
  Solitaire: el usuario propone una jugada, el servidor la clasifica, se
  marcan las tres jugadas y el avance se hace con el botón **Continuar**
  (que revela la histórica y la respuesta del rival).

## Layouts de los modos de puzzle

- `.puzzle-layout`: tablero a columna completa y resultado al lado cuando hay
  sitio. `.board-wrap` centra el tablero con sus controles.
- `.vision-layout`: dos columnas para Vision Rush.
- `.puzzle-layout` usa dos container queries contra `.page`:
  - `@container page (min-width: 700px)` activa la segunda columna del
    resultado.
  - `@container page (min-width: 780px)` da ancho mínimo al panel de resultado.
- La columna del resultado usa `auto` para colapsar a `0px` cuando el panel está
  oculto (`display:none`). Con una columna fija el espacio se reservaría siempre
  y el tablero quedaría centrado y aplastado.
- Se consulta el contenedor y no el viewport porque el drawer lateral ocupa
  260px en escritorio.

## Drawer lateral

- En escritorio (≥769px) el drawer es fijo y el botón de cerrar lo **colapsa** a
  un rail de 56px (`body.drawer-collapsed`), no lo oculta.
- En móvil el mismo botón cierra el drawer.
- El icono visible (`×` / `«`) y el `aria-label` los sincroniza `drawer.js`
  según el breakpoint: el JS es la única fuente de verdad para no contradecir al
  CSS.
- En móvil el botón del drawer está fijo arriba a la izquierda, así que `.page`
  reserva su altura con `padding-top` en el breakpoint de 768px.

## Estáticos y caché

- Django en desarrollo no envía `Cache-Control` ni `ETag`, por lo que el
  navegador puede servir versiones antiguas de CSS/JS.
- Por eso los estáticos se referencian con `{% static_versioned 'archivo.css' %}`
  (`templatetags/static_version.py`), que añade el `mtime` del archivo como
  parámetro de versión y fuerza la descarga al cambiar el archivo.
- AlpineJS se carga desde `base.html`; al usar bindings (`:class`, `x-show`)
  hay que cuidar de no duplicar el atributo `class`.
