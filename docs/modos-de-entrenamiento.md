# Modos de entrenamiento

La plataforma tiene cinco modos de entrenamiento más una biblioteca de
documentos. Todas las vistas de entrenamiento requieren sesión iniciada.

## 1. Ciclo semanal

Es el modo principal. El ciclo va de **lunes a domingo** y se crea/obtiene al
entrar en la home o al pedir un puzzle.

### Selección del puzzle (`get_puzzle`)

1. **Puzzle activo**: si el usuario ya tiene un `ActiveExercise`, se reutiliza.
2. **Retry**: con un **20 %** de probabilidad se sirve un `RetryPuzzle`
   (priorizando los que más fallos acumulan).
3. **Puzzle del ciclo**: si el ciclo tiene temas:
   - se rota el tema para no repetir el último,
   - se elige un tema ponderado por debilidad (menor Elo → más peso),
   - se calcula una **ventana de rating adaptativa** (±100, centrada en el Elo
     del tema; se desplaza +50 si el acierto reciente supera el 65 % y −50 si
     baja del 35 %).
4. **Fallback absoluto**: cualquier puzzle aleatorio en ±200 del Elo del
   jugador, sin filtro de tema.

El puzzle elegido se guarda como `ActiveExercise`.

### Envío del resultado (`submit_puzzle`)

- Valida que el puzzle enviado coincide con el `ActiveExercise`.
- Registra el intento en `PuzzleAttempt` (`mode="cycle"`), incluido el
  `time_taken` (segundos) medido en el navegador.
- Actualiza el Elo global y el Elo de cada tema del puzzle.
- Gestiona `RetryPuzzle` (se borra si se resuelve; se incrementa si se falla).
- Si se resuelve, incrementa `completed_puzzles` del ciclo.
- Guarda un `EloSnapshot` del día.

### Home

El dashboard muestra: Elo global, Elo por categoría (apertura, mediojuego,
finales, mate), temas del ciclo con su Elo, temas más débiles/fuertes, progreso
del ciclo y de las sesiones de Blitz y Vision Rush, y días restantes.

## 2. Blitz Tactics

Modo contrarreloj inspirado en Puzzle Rush/Puzzle Storm.

- Se crea una **sesión diaria** (`BlitzTacticsSession`) con una lista de IDs
  (`puzzles`), 180 segundos iniciales y `failures = 0`.
- Los puzzles se eligen con `select_blitz_puzzles`: temas más débiles del
  jugador y rating cercano a `Elo − 300`, con varios reintentos y fallbacks.
- **Cada acierto suma 2 segundos**; cada fallo cuenta (`máximo 3`).
- La sesión termina al llegar a 3 fallos, agotar el tiempo o acabar los puzzles.
- Cada intento actualiza el Elo global y por tema (igual que el ciclo) y se
  registra también en `PuzzleAttempt` con `mode="blitz"`.
- El tiempo de cada puzzle se muestra en vivo y se guarda en
  `BlitzTacticsAttempt.time_taken`; los resultados muestran el tiempo medio por
  puzzle.
- Pantallas: inicio, puzzle, resultados.

## 3. Vision Rush

Entrenamiento de **percepción visual** del tablero con ejercicios generados al
vuelo, sin depender de la base de puzzles.

- Se crea una sesión diaria con `vision_exercises` ejercicios (por defecto 15).
- `select_vision_rush_exercises` genera posiciones válidas con
  `generate_random_position` y lanza preguntas aleatorias, por ejemplo:
  - cuántas piezas de un color hay,
  - cuántas capturas se pueden hacer,
  - cuántos jaques se pueden dar,
  - cuántas jugadas legales tiene una pieza en cierta casilla,
  - en qué casilla está una pieza concreta.
- La **dificultad progresa**: los primeros ejercicios usan piezas menores y
  pocas piezas; los últimos incluyen todas las piezas.
- `máximo 3` fallos; la sesión también termina al resolver todos los
  ejercicios.
- Se guardan tiempos de memorización y respuesta por intento, y se muestran
  **contadores en vivo** (en segundos) durante la memorización y la respuesta.
- Pantallas: inicio, ejercicio, resultados (con promedios de memorización,
  respuesta y tiempo total).

## 4. Entrenamiento libre

Práctica sin presión: **no afecta Elo, `ThemeElo` ni el ciclo**.

- Se elige un tema (opcional) y una dificultad con rangos absolutos de rating:

| Dificultad | Rango |
| --- | --- |
| Principiante | 399–800 |
| Novato | 800–1200 |
| Intermedio | 1200–1600 |
| Avanzado | 1600–2000 |
| Experto | 2000–2400 |
| Maestro | 2400–2800 |
| Gran Maestro | 2800–3100 |

- `free_training_new` crea un `FreeActiveExercise` con el puzzle elegido.
- Al enviar un resultado (`free_training_submit`) se registra en
  `FreePuzzleAttempt`, incluido el `time_taken` (segundos). Se puede
  **reintentar** el mismo puzzle o pedir otro del mismo tema y dificultad.
- `free_training_skip` descarta el puzzle actual (no cuenta como fallo).
- `free_training_puzzle_detail` permite abrir un puzzle concreto por URL
  (`/free/puzzle/<puzzle_id>/`) para compartirlo.
- Si el tema no tiene puzzles en el rango, se reintenta sin filtro de tema.

## 5. Biblioteca de documentos

Colección de PDFs con categorías y etiquetas.

- Listado público para usuarios autenticados, con filtros por categoría y
  etiqueta.
- Subida, edición y borrado restringidos a **superusuarios**
  (`superuser_required`).
- Gestión de categorías y etiquetas también para superusuarios.
- Solo se aceptan archivos `.pdf`.

## 6. Chess Solitaire

Entrenamiento con **partidas modelo** de grandes maestros. El usuario juega
con el color del ganador y propone jugadas que se comparan con el catálogo de
alternativas de Stockfish y con la jugada histórica.

- La partida y sus análisis viven en `solitaire_games.sqlite3`, preparada
  offline con `prepare_solitaire_games` (ver [solitaire.md](./solitaire.md)).
- El servidor **no ejecuta Stockfish**: valida con `python-chess` y consulta
  las jugadas aceptables almacenadas.
- La partida empieza en el ply 16 (8 jugadas completas). Si el usuario juega
  negras, el rival (blancas) mueve primero hasta el ply 17.
- El usuario **propone** una jugada; el servidor la clasifica (CPL) y luego se
  revela la jugada histórica y la respuesta automática del rival.
- Una jugada no registrada se muestra como "No recomendada por el motor", sin
  afirmar que sea mala en términos absolutos.
- No modifica el Elo global ni por tema. Tiene estadísticas propias (jugadas
  aceptables, coincidencias con el GM, CPL medio, tiempo medio por jugada y
  clasificaciones). El tiempo de cada jugada se muestra en vivo y se guarda en
  `SolitaireAttempt.time_taken`.

## Historial y progreso

- **`puzzle_history`**: por ciclo, con estadísticas y paginación de los puzzles
  del ciclo, sesiones de Blitz, de Vision Rush y del entrenamiento libre.
  Incluye columna de tiempo por intento y tiempo medio por modo.
- **`theme_overview`**: todas las categorías con sus temas y el Elo del usuario.
- **`elo_progress`**: series históricas de Elo (global y por tema) a partir de
  `EloSnapshot`, con rangos de 7, 30, 90 días y 1 año.
