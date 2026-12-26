# Modelo de datos

Todos los modelos están en `chess_mentor/models.py`. Las tablas de la app usan
el ORM de Django sobre `db.sqlite3`; los puzzles viven en una base aparte
(ver [arquitectura.md](./arquitectura.md)).

## Resumen de entidades

### Configuración del plan

**`TrainingPlanConfig`** — Configuración personalizada del plan semanal
(uno por usuario, creado bajo demanda). Si no existe o está inactiva se usan
los valores por defecto de la plataforma.

| Campo | Default | Descripción |
| --- | --- | --- |
| `is_active` | `False` | Usa esta configuración en lugar de los defaults. |
| `puzzles_per_cycle` | `100` | Puzzles objetivo del ciclo semanal. |
| `themes_per_cycle` | `10` | Temas del ciclo. |
| `theme_selection_mode` | `weakest` | `weakest` o `custom`. |
| `selected_themes` | — | M2M; solo se usa en modo `custom`. |
| `blitz_puzzles` | `30` | Puzzles por sesión de Blitz Tactics. |
| `vision_exercises` | `15` | Ejercicios por sesión de Vision Rush. |
| `blitz_sessions_per_cycle` | `5` | Sesiones de Blitz esperadas por ciclo. |
| `vision_sessions_per_cycle` | `5` | Sesiones de Vision Rush esperadas por ciclo. |

### Temas

**`ThemeCategory`** — Agrupación de temas. `lichess_name` puede ser
`opening`, `middlegame`, `endgame` o `mate`.

**`Theme`** — Tema entrenable. Tiene `name` (visible), `lichess_name`
(identificador en Lichess, usado para filtrar la base de puzzles),
`category` (FK a `ThemeCategory`) y `description`.

### Ciclo de entrenamiento

**`TrainingCycle`** — Ciclo semanal por usuario (lunes a domingo).
Restricción única `(user, start_date)`.

| Campo | Descripción |
| --- | --- |
| `start_date`, `end_date` | Rango del ciclo. |
| `total_puzzles` | Objetivo del ciclo. |
| `completed_puzzles` | Acumulado de puzzles resueltos. |

**`TrainingCycleTheme`** — Relación ciclo ↔ tema. Restricción única
`(cycle, theme)`.

### Elo

**`BaseElo`** (abstracto) — Lógica común de rating.

| Campo | Default |
| --- | --- |
| `elo` | `1500` |
| `puzzles_played` | `0` |
| `last_updated` | `auto_now` |

Métodos:

- `expected_score(opponent_elo)` → `1 / (1 + 10^((oponente - propio) / 400))`.
- `k_factor()` → `40` si `puzzles_played < 30`; `20` si `elo < 2000`; `10` en
  caso contrario.
- `update_elo(opponent_elo, score)` → ajusta `elo` con
  `elo + k * (score - expected)` e incrementa `puzzles_played`.

**`Elo`** — Elo global del usuario (`OneToOne`, `related_name="elo"`).

**`ThemeElo`** — Elo por tema y usuario. Restricción única `(user, theme)`.
Incluye `last_trained` (`auto_now`).

**`EloSnapshot`** — Foto diaria del Elo global y por tema. Restricción única
`(user, date)`. `theme_elos` es un JSON `{nombre_tema: elo}`. Se usa para las
gráficas de progreso.

### Historial de intentos

**`PuzzleAttempt`** — Intento en el ciclo o en Blitz.

| Campo | Descripción |
| --- | --- |
| `puzzle_id` | ID del puzzle de Lichess. |
| `solved` | Resuelto o no. |
| `theme` | FK opcional (`SET_NULL`). |
| `puzzle_rating` | Rating del puzzle. |
| `elo_change` | Cambio de Elo global tras el intento. |
| `mode` | `cycle` o `blitz`. |
| `is_retry` | Si era un puzzle reintentado. |
| `time_taken` | Tiempo de resolución en segundos (opcional; lo registra el ciclo). |

Índices por `(user, created_at)`, `puzzle_id`, `(user, mode, created_at)` y
`(user, theme, created_at)`.

**`ActiveExercise`** — Puzzle activo del ciclo (uno por usuario, `OneToOne`).

**`RetryPuzzle`** — Puzzle fallado que debe repetirse. Restricción única
`(user, puzzle_id)`; guarda `fail_count` y `last_attempt_at`.

### Entrenamiento libre

**`FreePuzzleAttempt`** — Intento en modo libre (no afecta Elo). Guarda
`theme_lichess_name`, `rating_min`, `rating_max` y `time_taken` (segundos de
resolución).

**`FreeActiveExercise`** — Puzzle activo del modo libre (`OneToOne`). Se separa
de `ActiveExercise` para no interferir con el ciclo semanal.

### Blitz Tactics

**`BlitzTacticsSession`** — Sesión diaria. `puzzles` es un JSON con los IDs
seleccionados. `time_remaining` arranca en `180` segundos.

Propiedades y métodos: `total_puzzles`, `is_active`, `add_time`,
`record_success` (+2 s), `record_failure` (máximo 3 fallos).

**`BlitzTacticsAttempt`** — Intento individual dentro de la sesión
(`puzzle_id`, `solved`, `time_taken`).

### Vision Rush

**`VisionRushSession`** — Sesión diaria. `exercises` es un JSON de ejercicios
generados.

Propiedades y métodos: `total_exercises`, `is_active`, `record_success`,
`record_failure`.

**`VisionRushAttempt`** — Intento individual (`exercise_data` JSON,
`user_answer`, `solved`, `memorization_time`, `response_time`).

### Documentos

**`DocumentCategory`** — Categoría de documentos.

**`DocumentTag`** — Etiqueta de documentos.

**`Document`** — PDF de la biblioteca.

| Campo | Descripción |
| --- | --- |
| `title`, `description` | Metadatos. |
| `category` | FK (`PROTECT`). |
| `tags` | M2M a `DocumentTag`. |
| `file` | PDF subido a `documents/%Y/%m/`, con validador de extensión. |
| `uploaded_by` | FK al usuario (`PROTECT`). |
| `is_active` | Visible en la biblioteca. |

`Document.delete()` borra también el archivo físico antes de eliminar el
registro.

## Chess Solitaire

**`SolitaireSession`** — Sesión de entrenamiento sobre una partida histórica.
La partida y sus análisis viven en `solitaire_games.sqlite3`; aquí solo se
guarda la referencia y el estado.

| Campo | Descripción |
| --- | --- |
| `user` | FK al usuario. |
| `game_id` | ID de la partida en `solitaire_games.sqlite3` (cache). |
| `game_fingerprint` | **Identidad estable** de la partida (`games.fingerprint`). Se usa para resolverla aunque cambien los `id` al regenerar o re-analizar la base. |
| `user_color` | `w` o `b`, color del ganador (o aleatorio en tablas). |
| `status` | `active`, `completed` o `abandoned`. |
| `current_ply` | Ply de la posición que toca jugar al usuario. |
| `moves_made` | Jugadas enviadas por el usuario. |
| `total_plies` | Total de plies de la partida (caché). |
| `result` | Resultado resumido al finalizar. |
| `started_at`, `finished_at` | Marcas de tiempo. |

**`SolitaireAttempt`** — Intento individual dentro de una sesión. Solo guarda
la jugada: la clasificación, el CPL y las comparaciones se **recalculan al
ver la sesión** contra el análisis vigente (ver
[solitaire.md](./solitaire.md)).

| Campo | Descripción |
| --- | --- |
| `session` | FK a `SolitaireSession`. |
| `ply` | Ply del intento (identifica la posición junto con la partida). |
| `move_uci` | Jugada enviada por el usuario (UCI). |
| `time_taken` | Tiempo en segundos que tardó el usuario en elegir la jugada. |
| `created_at` | Marca de tiempo. |

## Salas de entrenamiento en vivo

**`GroupSession`** — sala multijugador sobre Chess Solitaire.

| Campo | Descripción |
| --- | --- |
| `host` | Usuario que creó la sala. |
| `code` | Código corto de unión (único, indexado). |
| `viewer_token` | Token largo aleatorio del visor público (único, indexado). |
| `game_id`, `game_fingerprint` | Partida compartida (id + identidad estable). |
| `user_color` | Color que juegan todos los participantes (`w`/`b`). |
| `status` | `waiting`, `live` o `finished`. |
| `created_at`, `started_at`, `finished_at` | Marcas de tiempo. |

**`GroupParticipant`** — jugador unido a una sala.

| Campo | Descripción |
| --- | --- |
| `group_session` | FK a la sala. |
| `user` | FK al usuario. |
| `solitaire_session` | OneToOne a su sesión individual (creada al unirse). |
| `joined_at` | Marca de tiempo. |

Único por `(group_session, user)`. Ver [salas.md](./salas.md).

## Repositorio central de partidas y aperturas

**`ExternalAccount`** — cuenta de Lichess o Chess.com del usuario.

| Campo | Descripción |
| --- | --- |
| `platform` | `lichess` o `chesscom`. |
| `username` | Normalizado a minúsculas. Único por `(user, platform, username)`. |
| `is_active` | Activa o desactiva la sincronización. |
| `status` | `idle`, `syncing` o `error`. |
| `last_synced_at`, `last_attempt_at` | Última sync correcta y último intento (éxito o error, usado para el throttle). |
| `last_error` | Último error de la cuenta. |
| `cursor` | JSON propio de la plataforma (`since` en Lichess, `last_month` en Chess.com). |

**`ChessGame`** — modelo central de partida (reutilizable por otros módulos).

| Campo | Descripción |
| --- | --- |
| `user`, `account` | Dueño y cuenta de origen (`account` puede ser nulo, p. ej. PGN futuro). |
| `source_platform` | `lichess`, `chesscom` o `pgn`. |
| `external_game_id` | ID en la fuente. Único por `(account, external_game_id)`. |
| `played_at` | Fecha/hora UTC de creación de la partida. |
| `white_player`, `black_player`, `white_rating`, `black_rating` | Datos de los jugadores. |
| `user_color` | `w` o `b`. |
| `result` | `win`, `draw`, `loss` o `unknown` **desde la perspectiva del usuario**. |
| `result_raw` | Resultado original (`1-0`, `0-1`, `1/2-1/2`, `*`). |
| `time_control`, `time_class` | Control textual y ritmo (`bullet`/`blitz`/`rapid`/`classical`/`correspondence`/`other`). |
| `eco`, `opening_name` | Apertura informada por la fuente. |
| `moves`, `plies` | Jugadas en UCI y número de plies (para el árbol sin reparsear PGN). |
| `pgn` | PGN original. |

Índices: `(user, played_at)`, `(user, result)`, `(user, time_class)`,
`(user, eco)`, `(user, user_color)`.

**`ImportedGameId`** — `(account, external_game_id)` ya procesado; sobrevive a
la retención para no reimportar. Único por `(account, external_game_id)`.

**`SyncRun`** — registro de cada sincronización: `user` (nulo en masiva),
`status`, `started_at`, `finished_at`, `accounts_processed`, `games_imported`,
`games_duplicated`, `games_deleted`, `summary` (JSON) y `error`.

**`MonthlyOpeningStat`** — agregado histórico mensual permanente: `user`,
`period` (día 1 del mes), `eco`, `opening_name`, `user_color`
(`w`/`b`/`all`), `time_class` (`""` = todos los ritmos; o `blitz`/`rapid`/…),
`games`, `wins`, `draws`, `losses`, `user_rating_sum`,
`opponent_rating_sum`. Único por
`(user, period, eco, user_color, time_class)`. Por cada partida se acumulan
cuatro filas (color/`all` × ritmo/`all`).

## Señales (`signals.py`)

- **Nuevo usuario** → crea su `Elo` y un `ThemeElo` por cada tema existente.
- **Nuevo tema** → crea `ThemeElo` para todos los usuarios.
- **Nuevo ciclo** → asigna los temas del ciclo (los más débiles, o los
  seleccionados en modo `custom`).

Se registran en `apps.py` dentro de `ready()`.
