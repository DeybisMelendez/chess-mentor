# Rutas y endpoints

Las rutas de la app se definen en `chess_mentor/urls.py` y se incluyen desde
`core/urls.py`. Casi todas requieren sesión iniciada (`@login_required`).

## Rutas principales

| Método | Ruta | Vista (`name`) | Descripción |
| --- | --- | --- | --- |
| GET | `/` | `home` | Dashboard del ciclo actual. |
| GET | `/puzzle/` | `get_puzzle` | Muestra el puzzle actual del ciclo. |
| POST | `/puzzle/submit/` | `submit_puzzle` | Envía el resultado del puzzle del ciclo. |
| GET | `/history/` | `puzzle_history` | Historial del ciclo más reciente. |
| GET | `/history/<cycle_id>/` | `puzzle_history_cycle` | Historial de un ciclo concreto. |
| GET | `/themes/` | `theme_overview` | Temas por categoría con su Elo. |
| GET | `/progress/` | `elo_progress` | Gráficas de progreso de Elo. |
| GET/POST | `/configurar-plan/` | `training_plan_config` | Configuración del plan semanal. |
| GET | `/analysis/` | `analysis` | Página de análisis. |

## Blitz Tactics

| Método | Ruta | Vista |
| --- | --- | --- |
| GET | `/blitz-tactics/` | `blitz_tactics_start` |
| GET | `/blitz-tactics/new/` | `blitz_tactics_new` |
| GET | `/blitz-tactics/puzzle/` | `blitz_tactics_puzzle` |
| POST | `/blitz-tactics/submit/` | `blitz_tactics_submit` |
| GET | `/blitz-tactics/results/<session_id>/` | `blitz_tactics_results` |
| GET | `/blitz-tactics/history/` | redirige a `puzzle_history` |

## Vision Rush

| Método | Ruta | Vista |
| --- | --- | --- |
| GET | `/vision-rush/` | `vision_rush_start` |
| GET | `/vision-rush/new/` | `vision_rush_new` |
| GET | `/vision-rush/puzzle/` | `vision_rush_puzzle` |
| POST | `/vision-rush/submit/` | `vision_rush_submit` |
| GET | `/vision-rush/results/<session_id>/` | `vision_rush_results` |
| GET | `/vision-rush/history/` | redirige a `puzzle_history` |

## Entrenamiento libre

| Método | Ruta | Vista |
| --- | --- | --- |
| GET | `/free/` | `free_training_start` |
| POST | `/free/new/` | `free_training_new` |
| GET | `/free/puzzle/` | `free_training_puzzle` |
| GET | `/free/puzzle/<puzzle_id>/` | `free_training_puzzle_detail` |
| POST | `/free/submit/` | `free_training_submit` |
| POST | `/free/skip/` | `free_training_skip` |
| GET | `/free/retry/<puzzle_id>/` | `free_training_retry` |
| GET | `/free/history/` | redirige a `puzzle_history` |

## Chess Solitaire

| Método | Ruta | Vista |
| --- | --- | --- |
| GET | `/solitaire/` | `solitaire_start` |
| GET | `/solitaire/games/` | `solitaire_games` |
| POST | `/solitaire/new/` | `solitaire_new` |
| GET | `/solitaire/puzzle/` | `solitaire_puzzle` |
| POST | `/solitaire/submit/` | `solitaire_submit` |
| POST | `/solitaire/abandon/` | `solitaire_abandon` |
| POST | `/solitaire/delete/` | `solitaire_delete` |
| GET | `/solitaire/results/<session_id>/` | `solitaire_results` |

`/solitaire/games/` acepta los parámetros de búsqueda `q` (jugador o evento),
`result`, `year`, `eco`, `min_moves`/`max_moves` (rango de jugadas completas)
y `page`. Cada partida se inicia con `POST /solitaire/new/` enviando
`game_id`; si se omite, la partida es aleatoria. El color siempre se asigna
automáticamente.

`POST /solitaire/abandon/` marca la sesión como abandonada; si aún tiene cero
jugadas, la elimina en lugar de conservarla. `POST /solitaire/delete/` elimina
la sesión activa (partida aún no terminada).

## Salas de entrenamiento en vivo

El panel (`/salas/`) requiere sesión iniciada; el visor es público (por token).

| Método | Ruta | Vista (`name`) | Descripción |
| --- | --- | --- | --- |
| GET | `/salas/` | `group_session_start` | Panel: crear, unirse y listar salas. |
| GET | `/salas/elegir-partida/` | `group_session_games` | Navegador de partidas para crear una sala (filtros y paginación como Solitaire). |
| POST | `/salas/crear/` | `group_session_create` | Crea una sala (`game_id` opcional; aleatoria por defecto). |
| POST | `/salas/unirse/` | `group_session_join` | Une al usuario con un `code` y crea su sesión. |
| POST | `/salas/<code>/retirar/<participant_id>/` | `group_session_remove` | El anfitrión retira a un jugador. |
| POST | `/salas/<code>/cerrar/` | `group_session_close` | El anfitrión cierra la sala. |
| GET | `/salas/visor/<token>/` | `group_session_viewer` | Visor público (HTML). |
| GET | `/salas/visor/<token>/estado/` | `group_session_viewer_state` | JSON del visor para el polling. |

Ver [salas.md](./salas.md) para el detalle.

## Repositorio de partidas, aperturas y Opening Explorer

Todas requieren sesión iniciada y operan solo sobre el usuario autenticado.

| Método | Ruta | Vista (`name`) | Descripción |
| --- | --- | --- | --- |
| GET | `/aperturas/` | `opening_dashboard` | Dashboard «Mi rendimiento en aperturas» (sync perezosa si toca). |
| GET | `/aperturas/apertura/<eco>/` | `opening_report` | Reporte por apertura; admite `opening` y `moves` (navegación de continuaciones). |
| GET | `/aperturas/explorador/` | `opening_explorer` | Página del Opening Explorer. |
| GET | `/aperturas/explorador/nodo/` | `opening_explorer_node` | JSON del nodo: `moves`, filtros y `page`. |
| GET | `/aperturas/cuentas/` | `accounts_list` | Listado/gestión de cuentas vinculadas y sync recientes. |
| POST | `/aperturas/cuentas/agregar/` | `account_add` | Valida y vincula una cuenta (`platform`, `username`). |
| POST | `/aperturas/cuentas/<id>/toggle/` | `account_toggle` | Activa/desactiva la sincronización. |
| POST | `/aperturas/cuentas/<id>/eliminar/` | `account_delete` | Elimina la cuenta y sus partidas importadas. |
| POST | `/aperturas/sincronizar/` | `sync_now` | Fuerza la sincronización del usuario. |

Filtros comunes (`GET`): `color` (`w`/`b`), `platform`
(`lichess`/`chesscom`/`pgn`), `time_class`, `date_from`, `date_to`,
`opp_rating_min`, `opp_rating_max`, `eco`, `opening` y `min_games`.

### `GET /aperturas/explorador/nodo/`

Parámetros: `moves` (UCI separadas por comas), `page` y los filtros comunes.
Respuesta:

```json
{
  "status": "ok",
  "fen": "...",
  "lichess_url": "https://lichess.org/analysis/...",
  "key": "0x...",
  "turn": "w",
  "moves": ["e2e4"],
  "san_path": ["e4"],
  "move_number": 2,
  "stats": {
    "games": 12, "wins": 6, "draws": 3, "losses": 3,
    "score": 62.5, "performance": 1612, "avg_opp_rating": 1520.0,
    "evidence": "low", "confidence_label": "Baja"
  },
  "continuations": [
    {
      "uci": "e7e5", "san": "e5", "games": 8,
      "wins": 4, "draws": 2, "losses": 2, "score": 62.5,
      "performance": 1590, "avg_opp_rating": 1500.0, "evidence": "insufficient",
      "confidence_label": "Datos insuficientes"
    }
  ],
  "games": [
    {
      "id": 1, "white_player": "...", "black_player": "...",
      "result": "win", "result_label": "Victoria", "user_color": "w",
      "played_at": "2026-01-01T12:00:00+00:00", "eco": "C20",
      "opening_name": "...", "time_class": "blitz",
      "source_platform": "lichess"
    }
  ],
  "games_total": 12,
  "page": 1,
  "has_next": false
}
```

Error `400`: `{"status": "error", "message": "..."}` si la secuencia de
jugadas es inválida o ilegal.

## Documentos

| Método | Ruta | Vista | Acceso |
| --- | --- | --- | --- |
| GET | `/documents/` | `documents` | Autenticado |
| GET/POST | `/documents/upload/` | `document_upload` | Superusuario |
| GET/POST | `/documents/<id>/edit/` | `document_edit` | Superusuario |
| POST | `/documents/<id>/delete/` | `document_delete` | Superusuario |
| GET/POST | `/documents/categories/` | `categories` | Superusuario |
| GET/POST | `/documents/tags/` | `tags` | Superusuario |

## Autenticación y admin (`core/urls.py`)

| Ruta | Descripción |
| --- | --- |
| `/admin/` | Panel de administración de Django. |
| `/login/` | Inicio de sesión (`login.html`). |
| `/logout/` | Cierre de sesión. |

## Endpoints JSON

Los envíos de resultados se hacen con `POST` y cuerpo JSON. Responden con
`JsonResponse`.

### `POST /puzzle/submit/`

```json
{ "puzzle_id": "abc123", "solved": true, "time_taken": 12 }
```

Respuesta:

```json
{
  "status": "ok",
  "solved": true,
  "elo_changes": [
    { "name": "General", "old": 1500, "new": 1512 }
  ]
}
```

Errores: `400` si no hay puzzle activo o no coincide; `404` si el puzzle no
existe en la base.

### `POST /blitz-tactics/submit/`

```json
{ "puzzle_id": "abc123", "solved": false, "time_taken": 7 }
```

Respuesta:

```json
{
  "status": "ok",
  "solved": false,
  "elo_changes": [],
  "session_status": {
    "completed": false,
    "is_active": true,
    "score": 3,
    "failures": 1,
    "time_remaining": 150,
    "current_puzzle_index": 4
  }
}
```

### `POST /vision-rush/submit/`

```json
{
  "user_answer": "5",
  "solved": true,
  "memorization_time": 2.4,
  "response_time": 3.1
}
```

Respuesta:

```json
{
  "status": "ok",
  "session_status": {
    "completed": false,
    "is_active": true,
    "score": 2,
    "failures": 0,
    "current_exercise_index": 3
  }
}
```

### `POST /free/submit/`

```json
{ "puzzle_id": "abc123", "solved": true, "retry": false, "time_taken": 12 }
```

Respuesta (con siguiente puzzle):

```json
{
  "status": "ok",
  "solved": true,
  "next_puzzle": "def456",
  "next_puzzle_url": "/free/puzzle/"
}
```

Si `retry` es `true`, se mantiene el mismo puzzle. Si no hay siguiente puzzle,
`next_puzzle` es `null`.

### `POST /free/skip/`

Sin cuerpo relevante. Descarta el puzzle actual (no cuenta como fallo) y
devuelve el siguiente, o `{ "status": "ok", "next_puzzle": null, "redirect": "/free/" }`.

### `POST /solitaire/submit/`

```json
{ "position_id": 123, "move_uci": "d2d4", "time_taken": 8 }
```

Respuesta:

```json
{
  "status": "ok",
  "result": {
    "ply": 16,
    "classification": "excellent",
    "classification_label": "Excelente",
    "cpl": 8,
    "is_historical": false,
    "is_acceptable": true,
    "is_estimated": false,
    "user_move_san": "d4",
    "historical_move_san": "h3",
    "historical_move_uci": "h2h3",
    "best_move_san": "h3",
    "best_move_uci": "h2h3",
    "user_evaluation": 8,
    "historical_evaluation": -11,
    "best_evaluation": 25,
    "user_evaluation_text": "+0.08",
    "historical_evaluation_text": "-0.11",
    "best_evaluation_text": "+0.25",
    "mate_note": null,
    "user_pv": "9. d4 cxd4 10. Nxd4 ...",
    "best_pv": "9. h3 Nb8 10. d4 ...",
    "reveal": [
      { "ply": 16, "uci": "h2h3", "san": "h3", "kind": "player" },
      { "ply": 17, "uci": "c6b8", "san": "Nb8", "kind": "opponent" }
    ],
    "finished": false,
    "next_fen": "...",
    "next_position_id": 124,
    "next_ply": 18,
    "narration": "Jugaste 9. d4, una imprecisión. White Player jugó 9. h3, la mejor jugada del motor. Black Player respondió 9... Nb8."
  },
  "session_status": { "status": "active", "finished": false },
  "results_url": "/solitaire/results/1/"
}
```

Errores: `400` si no hay sesión activa, la posición no es la del turno o la
jugada es ilegal. La clasificación `unregistered` indica que la jugada no está
en el catálogo del motor (no implica que sea mala en términos absolutos).

## Templates relevantes

- `base.html`, `nav.html`, `home.html`, `login.html`
- `puzzle.html`, `puzzle_history.html`, `theme_overview.html`,
  `elo_progress.html`, `training_plan_config.html`, `analysis.html`
- `blitz_tactics_*.html`, `vision_rush_*.html`, `free_training_*.html`
- `documents.html`, `document_upload.html`, `document_edit.html`,
  `categories.html`, `tags.html`
- `solitaire_start.html`, `solitaire_games.html`, `solitaire_puzzle.html`,
  `solitaire_results.html`
- `chess/_board.html`, `chess/_board_scripts.html` (tablero reutilizable)
