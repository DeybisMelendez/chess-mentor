# Arquitectura

## Estructura del proyecto

```text
entrena-chess/
├── core/                  # Configuración del proyecto Django
│   ├── settings.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── chess_mentor/          # App principal (label de Django: "chess")
│   ├── models.py          # Modelos de dominio (+ partidas y cuentas externas)
│   ├── views.py           # Vistas de entrenamiento, historial y documentos
│   ├── games_views.py     # Vistas de cuentas, aperturas y Opening Explorer
│   ├── games/             # Repositorio de partidas y análisis de aperturas
│   │   ├── normalizer.py  # PGN/NDJSON -> dict normalizado (puro)
│   │   ├── importers.py   # Clientes Lichess/Chess.com (reintentos, cursor)
│   │   ├── service.py     # Sync por usuario, dedup, retención, stats mensuales
│   │   ├── opening.py     # Árbol/grafo Zobrist y transposiciones
│   │   ├── stats.py       # Métricas puras y diagnóstico
│   │   └── report.py      # Filtros, agregados, dashboard y explorador
│   ├── solitaire_views.py # Vistas de Chess Solitaire
│   ├── group_service.py   # Lógica de salas de entrenamiento en vivo
│   ├── group_views.py     # Vistas de salas y visor público
│   ├── urls.py            # Rutas de la app
│   ├── forms.py           # Formulario de configuración del plan
│   ├── admin.py           # Registro de modelos en el admin
│   ├── repository.py      # Acceso a la SQLite de puzzles de Lichess
│   ├── solitaire_repository.py # Acceso a solitaire_games.sqlite3
│   ├── solitaire_service.py    # Lógica de sesiones de Chess Solitaire
│   ├── solitaire_evaluation.py # CPL, perspectiva y clasificación
│   ├── solitaire_analysis.py   # Análisis con Stockfish (offline)
│   ├── utils.py           # Selección de puzzles, Elo adaptativo, Vision Rush
│   ├── signals.py         # Creación automática de Elo/ThemeElo/temas del ciclo
│   ├── templatetags/      # static_version, dict_filters
│   ├── management/commands/  # sync_themes, ensure_theme_elos, prepare_solitaire_games,
│   │                         # sync_chess_games, apply_games_retention
│   ├── migrations/        # Migraciones (no modificar las existentes)
│   └── templates/         # Templates HTML (+ subcarpeta chess/ para el tablero)
├── static/                # CSS, JS y recursos del design system
│   ├── style.css          # Design system (tokens + componentes)
│   ├── drawer.css         # Navegación lateral
│   ├── drawer.js
│   └── js/chess/          # Integración del tablero (ChessJS + Chessboard Element)
├── media/                 # Archivos subidos (PDF), fuera de control de versiones
├── lichess_db_puzzle.csv  # Dataset original (no versionado)
├── lichess_puzzles.sqlite3# Base de puzzles reducida (no versionada)
├── solitaire_games.sqlite3# Base de partidas y análisis de Chess Solitaire
├── import_lichess_puzzles.py
├── check_spanish.py
├── db.sqlite3             # Base de la app (no versionada)
├── manage.py
└── requirements.txt
```

> La app se llama `chess_mentor` pero en `apps.py` declara `label = "chess"`.
> Por eso en algunos contextos de Django (por ejemplo el `app_label`) la app
> aparece como `chess` y no como `chess_mentor`.

## Flujo de una petición

1. `core/urls.py` incluye `chess_mentor.urls` y añade `login`/`logout` y el
   admin. En desarrollo también sirve `MEDIA_URL`.
2. Las vistas de `chess_mentor/views.py` consultan la SQLite de la app
   (`db.sqlite3`) a través del ORM.
3. Para los puzzles se usa `LichessDB` (`repository.py`), que abre una conexión
   **persistente de solo lectura** a `lichess_puzzles.sqlite3`.
4. Los resultados se renderizan con templates de `chess_mentor/templates/` o se
   devuelven como JSON (los envíos de resultados).
5. El estado de Elo y progreso se persiste en los modelos y se refleja en
   `home`, `puzzle_history`, `theme_overview` y `elo_progress`.

## Piezas clave

### `core/settings.py`

- Carga `.secret` con `python-dotenv`.
- SQLite como base por defecto (`db.sqlite3`).
- Estáticos: `static/` (desarrollo) y `staticfiles/` (`collectstatic`).
- `LOGIN_URL = "login"`, `LOGIN_REDIRECT_URL = "home"`.

### `chess_mentor/repository.py` — `LichessDB`

Capa de acceso a la base de puzzles de Lichess:

- Conexión SQLite única y persistente (`_conn` de clase), con `PRAGMA`s
  orientados a lectura rápida (`WAL`, `mmap`, `cache_size`, `busy_timeout`).
- FEN y jugadas se guardan comprimidos con `zlib` y se descomprimen al leer.
- Selección aleatoria eficiente mediante la columna precomputada `rnd`.
- Métodos: `get_random_puzzle`, `get_random_puzzles`, `get_puzzle_by_id`,
  `get_board_orientation`.

Ver [modelo-de-datos.md](./modelo-de-datos.md) para las entidades y
[modos-de-entrenamiento.md](./modos-de-entrenamiento.md) para el uso de cada
método.

### `chess_mentor/games/` — repositorio de partidas y aperturas

Capa transversal para importar y analizar partidas. `ExternalAccount` guarda
el cursor de cada cuenta; `ChessGame` es el repositorio central reutilizable;
`ImportedGameId`, `SyncRun` y `MonthlyOpeningStat` completan deduplicación,
trazabilidad y estadísticas históricas. Ver [aperturas.md](./aperturas.md).

### `chess_mentor/utils.py`

Lógica de selección y generación:

- `get_week_cycle_dates`, `pick_cycle_theme`, `adaptive_rating_window`,
  `get_weakest_themes`.
- `select_blitz_puzzles` y `select_vision_rush_exercises`.
- `generate_random_position` y `get_chess_lib` (importa `python-chess` evitando
  conflicto con el nombre de la app).
