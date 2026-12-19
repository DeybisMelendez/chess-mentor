# Comandos de gestión y scripts

## Comandos de Django

### `python manage.py sync_themes`

Sincroniza los temas de Django con la tabla `themes` de
`lichess_puzzles.sqlite3`.

Qué hace:

- Lee los temas de la base de puzzles y los filtra contra la lista interna
  `CHESS_THEMES` (táctica, mates, finales y apertura).
- Crea las categorías `opening`, `middlegame`, `endgame` y `mate` si faltan.
- Crea `Theme` que no existan y corrige la categoría de los existentes.
- Elimina los temas entrenables que ya no están en la base de puzzles, con
  cuidado de no romper dependencias.

Opciones:

```bash
python manage.py sync_themes --dry-run   # muestra los cambios sin aplicarlos
python manage.py sync_themes --force     # elimina temas aun con dependencias
```

### `python manage.py ensure_theme_elos`

Garantiza que **todos los usuarios** tengan un `ThemeElo` por cada tema
existente. Es útil después de crear temas nuevos.

```bash
python manage.py ensure_theme_elos
```

Imprime cuántos `ThemeElo` se crearon.

### `python manage.py prepare_solitaire_games`

Importa partidas PGN y genera `solitaire_games.sqlite3` con los análisis de
Stockfish para Chess Solitaire. Es **offline**: el servidor web nunca ejecuta
el motor.

```bash
python manage.py prepare_solitaire_games \
    --pgn morphy.pgn \
    --stockfish /usr/bin/stockfish \
    --depth 12 --multipv 10 --threads 2
```

Opciones principales: `--pgn`, `--stockfish`, `--db`, `--depth`, `--multipv`,
`--time-limit`, `--cpl-threshold`, `--threads`, `--hash`, `--force-reanalyze`
y `--limit`. Se almacenan todas las variantes de MultiPV más la jugada
histórica; `--cpl-threshold` ya no filtra el almacenamiento (solo queda
registrado en `analysis_runs`). El comando valida el motor por UCI, es
incremental (omite duplicados por firma) y registra cada proceso en
`analysis_runs`.

Para **agregar** partidas sin tocar las ya importadas, ejecútalo **sin**
`--force-reanalyze`: las existentes se saltan y conservan `id`, evaluaciones y
`analysis_run_id`; solo se analizan las nuevas (con el `--depth`/`--multipv`
que indiques). Ver [solitaire.md](./solitaire.md#12-actualización-de-la-biblioteca).

Ver [solitaire.md](./solitaire.md) para el detalle completo.

### `python manage.py sync_chess_games`

Sincroniza las partidas de las cuentas activas de Lichess y Chess.com. Es
idempotente y registra cada ejecución en `SyncRun`.

```bash
python manage.py sync_chess_games              # todos los usuarios con cuentas activas
python manage.py sync_chess_games --user alice  # solo un usuario
python manage.py sync_chess_games --force       # ignora el intervalo de 24 h
```

La sincronización habitual es por usuario y perezosa al abrir Aperturas, o
manual con el botón «Sincronizar ahora». Este comando queda para uso admin o
como tarea programada opcional en PythonAnywhere. Ver
[aperturas.md](./aperturas.md).

### `python manage.py apply_games_retention`

Aplica la política de retención: elimina partidas de más de ~12 meses
(`CHESS_GAMES_MAX_AGE_DAYS`) y conserva como máximo 500 recientes por usuario
de forma conjunta entre plataformas (`CHESS_GAMES_MAX_GAMES`). Conserva las
estadísticas históricas y los IDs importados.

```bash
python manage.py apply_games_retention
python manage.py apply_games_retention --user alice
```

## Scripts de la raíz

### `run.sh`

Arranca el servidor de desarrollo. Activa el entorno virtual `.env/` si existe,
comprueba que Django está disponible, avisa si falta `.secret` y ejecuta
`python manage.py runserver`.

```bash
./run.sh                 # http://127.0.0.1:8000/
./run.sh 0.0.0.0:8080    # host y puerto personalizados
./run.sh --noreload      # argumentos extra para runserver
PORT=8001 ./run.sh       # puerto por variable de entorno
```

Variables soportadas: `HOST` y `PORT` (por defecto `127.0.0.1` y `8000`).

### `import_lichess_puzzles.py`

Convierte `lichess_db_puzzle.csv` en `lichess_puzzles.sqlite3`.

Qué hace:

- Filtra por estabilidad: descarta puzzles con `RatingDeviation >= 120`.
- Recorta el rango de rating a `399–3100`.
- Filtra los temas a `CHESS_THEMES` y limita a `14000` puzzles por tema.
- Limita el total a `510000` puzzles.
- Comprime `fen` y `moves` con `zlib` (`Z_BEST_COMPRESSION`) para ahorrar
  espacio.
- Crea las tablas `puzzles`, `themes` y `puzzle_themes` con índices
  (incluida la columna `rnd` para selección aleatoria).
- Ajusta `PRAGMA`s para lectura rápida y compacta con `VACUUM`.

```bash
python import_lichess_puzzles.py
```

Al terminar imprime un resumen con puzzles insertados, descartados y el conteo
por tema.

### `check_spanish.py`

Script de diagnóstico que genera ejercicios de Vision Rush y verifica que las
preguntas usen nombres de piezas en español (peón, caballo, alfil, torre, dama,
rey) y no símbolos (`P`, `N`, `B`, `R`, `Q`, `K`).

```bash
python check_spanish.py
```

Es una herramienta de desarrollo, no parte del flujo de la aplicación.

## Flujo recomendado tras clonar

```bash
python manage.py migrate
python manage.py createsuperuser
python import_lichess_puzzles.py
python manage.py sync_themes
python manage.py ensure_theme_elos
./run.sh
```

Ver [instalacion.md](./instalacion.md) para el detalle del entorno y las
variables de `.secret`.
