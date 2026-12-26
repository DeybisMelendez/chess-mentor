# Chess Mentor — Documentación

Chess Mentor es una plataforma de entrenamiento de ajedrez construida con
**Django 5.2**. Su objetivo es asignar un **Elo por tema** (táctica, mates,
finales, aperturas…) para saber en qué patrones el jugador es más fuerte o más
débil, y organizar el entrenamiento semanal alrededor de esos temas.

Los puzzles se obtienen de una base de datos SQLite derivada del dataset
público de puzzles de **Lichess**.

## Funcionalidades principales

- **Ciclo de entrenamiento semanal** con Elo global y Elo por tema.
- **Chess Solitaire**: reproduce partidas históricas y compara tus jugadas con
  el gran maestro y con Stockfish.
- **Salas de entrenamiento en vivo**: varios jugadores entrenan la misma
  partida, cada uno desde su dispositivo, con un visor de pantalla grande.
- **Blitz Tactics** (estilo Puzzle Rush/Puzzle Storm): contrarreloj con fallos.
- **Vision Rush**: ejercicios de percepción del tablero generados al vuelo.
- **Entrenamiento libre**: puzzles por tema y dificultad, sin afectar el Elo.
- **Repositorio de partidas y aperturas**: importa partidas de Lichess y
  Chess.com, aplica retención (500 recientes / 12 meses) y analiza el
  rendimiento en aperturas y variantes con un explorador interactivo.
- **Biblioteca de documentos**: PDFs con categorías y etiquetas.
- **Progreso**: historial de ciclos, gráficas de Elo y vista de temas.

## Stack

- Python + Django 5.2
- SQLite (base de la app) y una segunda SQLite (`lichess_puzzles.sqlite3`)
  para los puzzles.
- `python-chess` para validar posiciones y generar ejercicios.
- Frontend sin frameworks CSS: design system propio en CSS puro (tema oscuro),
  **AlpineJS** como microframework JS y **ChessJS + Chessboard Element** para
  el tablero.

## Índice de la documentación

| Documento | Contenido |
| --- | --- |
| [instalacion.md](./instalacion.md) | Puesta en marcha, entorno, migraciones e importación de puzzles. |
| [arquitectura.md](./arquitectura.md) | Estructura del proyecto y flujo de datos. |
| [modelo-de-datos.md](./modelo-de-datos.md) | Modelos, relaciones y sistema Elo. |
| [modos-de-entrenamiento.md](./modos-de-entrenamiento.md) | Ciclo semanal, Blitz, Vision Rush, entrenamiento libre y documentos. |
| [solitaire.md](./solitaire.md) | Chess Solitaire: preparación offline con Stockfish, base y entrenamiento. |
| [salas.md](./salas.md) | Salas de entrenamiento en vivo (multijugador) y visor de pantalla grande. |
| [aperturas.md](./aperturas.md) | Repositorio central de partidas, importación Lichess/Chess.com, retención, análisis de aperturas y Opening Explorer. |
| [frontend.md](./frontend.md) | Design system, tablero, drawer y estáticos. |
| [endpoints.md](./endpoints.md) | Rutas y endpoints JSON. |
| [comandos.md](./comandos.md) | Comandos de gestión y scripts auxiliares. |

> Los archivos `docs/*.md` están declarados en `opencode.json` como
> instrucciones del proyecto, por lo que también se cargan como contexto en
> cada sesión de trabajo.

> **Después de cada cambio en la plataforma hay que actualizar la
> documentación de `docs/`.** Si el cambio afecta a un solo tema, basta con
> editar el documento correspondiente; si añade una funcionalidad nueva,
> actualiza también este índice.
