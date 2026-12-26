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

- La cabecera de la partida es un `.panel` centrado que agrupa: título de
  jugadores, badges de meta (evento, año y color con `.badge--accent`), badges
  de progreso (`.badge--info` con "Jugada N de M" y ⏱ tiempo) y apertura
  (`.opening-context`). La narración del intercambio se muestra encima del
  tablero, en el lugar del antiguo mensaje de estado.
- `.solitaire-actions` es la barra superior del tablero de Chess Solitaire:
  agrupa **Abandonar**, **Eliminar**, **Continuar** y **Ver resultados** arriba,
  para no tener que bajar hasta el panel de resultado (sobre todo en móvil). En
  pantallas de ≤480px los botones se apilan a ancho completo.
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
- `.confirm-modal` es el diálogo nativo `<dialog>` de confirmación de la
  jugada propuesta (con `::backdrop`). `.board-column` envuelve el tablero y la
  barra de navegación; `.move-nav` es la barra **siempre visible** bajo el
  tablero, con botones emoji (`⏮ ◀ ▶ ⏭` y `↩ Volver`) en `.move-nav__btn` y
  el indicador en `.move-nav__info`. `.pv` es el bloque desplegable de la línea
  del motor (con wrap); el panel de resultado (`#result`) tiene `max-width`
  para que la línea larga haga saltos en lugar de estirar la columna `auto`
  del layout. `.opening-context` es la línea de apertura, que se
  ajusta en varias líneas. `.replayer__controls` agrupa los botones del
  replayer de resultados y `.review-row.is-current` / `.history-row.is-current`
  resaltan la jugada en revisión.
- `markers.js` es un módulo compartido (`showMarkers`/`clearMarkers`) que
  dibuja los marcadores de colores sobre el tablero; lo usan
  `SolitaireSession` y el replayer de resultados.

## Aperturas y Opening Explorer

- **Sin AlpineJS**: las páginas del módulo de aperturas usan HTML plano y
  **JavaScript vanilla** (módulo ES `static/js/chess/opening-explorer.js`).
  Reutilizan el tablero `<chess-board>` en modo lectura y el adaptador `Board`
  existente para mostrar posiciones; no introducen frameworks nuevos.
- **Clases nuevas** en `style.css` (sección «Aperturas»): `.opening-layout`
  (rejilla tablero + estadísticas; una columna en ≤992px), `.opening-moves`
  (secuencia SAN con `font-family` mono), `.continuation-item` (botón de
  continuación con `.continuation-item__move` y `__meta`),
  `.confidence-badge` con modificadores `--insufficient`, `--low`,
  `--moderate`, `--high`, `.badge--muted`, `.badge--warning`,
  `.diagnosis-item`, `.inline-form`, `.messages` (mensajes de Django en
  `base.html`), `.stat__value--text`, `.filter-panel` (filtros colapsables con
  `.filter-panel__summary`, `__title` y `__current`) y `.fen-bar` (barra FEN
  con `.fen-bar__label` y `.fen-bar__input` para copiar la posición y abrirla
  en Lichess).
- Los filtros del dashboard, reporte y explorador van dentro de un
  `<details class="filter-panel">`, cerrado por defecto; se abre solo si hay
  filtros no por defecto. El resumen muestra el filtro activo. El formulario
  compartido `_filter_fields.html` admite `show_color_filter` (oculto en el
  dashboard, que no filtra por color) y `show_eco_filter` (oculto en el
  reporte, que ya está ligado a un ECO). El color por defecto es «Blancas» en
  reporte y explorador.
- **Gráficos**: `static/js/chess/opening-charts.js` (módulo ES, Chart.js global
  por CDN) expone `buildEvolutionChart` (línea blancas/negras). La paleta se
  lee de los tokens `--cm-*`; los datos viajan con `json_script` desde el
  contexto (`evolution_chart`) y se dibujan en `.chart-box`.
- El reporte y el explorador muestran el **FEN** de la posición con botón
  «Copiar» (`navigator.clipboard`) y enlace «Analizar en Lichess»
  (`https://lichess.org/analysis/<fen>` con espacios → `_`). En el explorador
  las «Partidas asociadas» van debajo del tablero.
- El dashboard incluye la sección **«Tu repertorio de aperturas»** (una sola
  tabla con columna de color y badge de estado) y una leyenda reutilizada
  `.legend` («¿Cómo leer estos números?», ahora en el parcial
  `games/_stats_legend.html`). El repertorio se renderiza con
  `games/_repertoire_table.html` y el badge de estado con
  `games/_verdict_badge.html` (clase `.verdict-badge` y modificadores
  `--strong`, `--problematic`, `--neutral`, `--insufficient`).
- El JS escapa los datos externos (nombres de jugadores, aperturas) antes de
  insertarlos en el DOM.

## Salas de entrenamiento en vivo (visor)

- **Sin AlpineJS**: el visor es una página HTML independiente
  (`group_session_viewer.html`, no extiende `base.html` porque es público) y
  JavaScript vanilla (`static/js/chess/group-viewer.js`). Reutiliza el
  `<chess-board>` de solo lectura y el adaptador `Board`.
- **Frontera segura**: el tablero muestra la posición del jugador más atrasado
  (`min_ply`), navegable hacia atrás hasta la apertura con la barra `.move-nav`
  (⏮ ◀ ▶ ⏭ + ↩ Volver). Nunca avanza más allá del jugador más lento.
- **Polling**: el JS consulta `/salas/visor/<token>/estado/` cada 2,5 s
  (`POLL_INTERVAL_MS`) y actualiza el leaderboard y las posiciones. El estado
  inicial viaja con `json_script`.
- **Clases nuevas** en `style.css` (sección «Salas»): `.viewer` (página a
  pantalla completa), `.viewer__header`, `.viewer__title`, `.viewer-layout`
  (rejilla tablero + leaderboard; una columna en <900px) y
  `.viewer-layout__board`/`__side`. No usa `style=` inline ni colores
  hardcodeados; todo con tokens `--cm-*`.
- El JS escapa el nombre de usuario y cualquier dato externo antes de
  insertarlo en el DOM.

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
- El ancho del tablero se limita a `min(560px, 100%, calc(100dvh - 10%))`:
  así se encaja al ancho de la columna y al alto útil del viewport (es
  cuadrado), de modo que se ve completo en cualquier pantalla.
- El `<chess-board>` de `_board.html` es enfocable (`tabindex="0"`) y los
  modos con sesión (`PuzzleSession` y `SolitaireSession`) lo enfocan al cargar
  (`Board.focus()` con `preventScroll`). `chess-board:focus` muestra siempre el
  anillo de acento.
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
- `board.js` implementa el **tap-to-move** (`enableTapToMove`): detecta un
  toque sobre una casilla (sin desplazamiento), lo valida con un `drag-start`
  sintético y ejecuta la jugada con un `drop` sintético, reutilizando el mismo
  contrato que el arrastre. Lo activan `PuzzleSession` y `SolitaireSession`,
  así que está disponible en **ciclo semanal, entrenamiento libre, Blitz
  Tactics y Chess Solitaire**. Vision Rush (tablero de percepción) y Análisis
  (tablero de armado con piezas de repuesto) no lo usan.
- `solitaire-session.js` implementa el flujo "propón y revela" de Chess
  Solitaire: el usuario propone una jugada, el servidor la clasifica, se
  marcan las tres jugadas y el avance se hace con el botón **Continuar**
  (que revela la histórica y la respuesta del rival).

## Contadores de tiempo en vivo

- Todos los modos muestran un contador `⏱` en segundos mientras se resuelve el
  ejercicio: ciclo semanal, entrenamiento libre, Chess Solitaire (por jugada,
  se reinicia al avanzar), Vision Rush (memorización y respuesta) y Blitz
  Tactics (además del countdown de sesión, el tiempo del puzzle actual).
- Los contadores son texto plano en el header con los estilos existentes
  (`<strong><span id="timer">`); no requieren CSS nuevo.
- El tiempo tardado (`time_taken`) **sobrevive a la recarga**: los modos de
  puzzle/jugada (ciclo semanal, entrenamiento libre, Blitz por puzzle y
  Solitaire por jugada) guardan el instante de inicio en `sessionStorage`
  mediante el módulo `static/js/chess/timer.js` (`resumeStartTime`,
  `elapsedSeconds`, `clearTimer`). Se persiste el instante de inicio (no los
  segundos), de modo que se cuenta también el tiempo transcurrido durante la
  recarga. La clave es única por ejercicio/jugada (`cm:timer:<modo>:<id>`) y
  se limpia al enviar, saltar o avanzar para que el siguiente arranque en 0.
  `sessionStorage` se vacía al cerrar la pestaña, evitando que un ejercicio
  abandonado arrastre un tiempo antiguo.
- Vision Rush no persiste sus contadores: sus fases (memorización/respuesta)
  son del lado cliente y vuelven a empezar al recargar. El countdown de sesión
  de Blitz tampoco lo necesita, porque `time_remaining` se guarda en el
  servidor (`BlitzTacticsSession`).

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
