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
- No usar atributos `style=` inline en los templates: todo se resuelve con clases del design system.
- El tablero `<chess-board>` se tema desde CSS con `--light-color`, `--dark-color` y `--highlight-color`.
- AlpineJS se carga desde `base.html`. Al usar bindings (`:class`, `x-show`) tener cuidado de no duplicar el atributo `class`.

# Instrucciones de pruebas (testing)

- No agregar tests.py, las pruebas debe realizarla el usuario que te de las instrucciones.
- No modifiques las migraciones ya generadas.

# Estilo de código y convenciones

- html, js y css siguiendo el estilo y convenciones de Prettier.
- En código python seguir las convenciones de PEP8.
- Agregar documentación y comentarios donde sea necesario.
- No escribir código complejo, siempre debe ser simple, sencillo, facil de leer y comprender.
