# Repositorio de partidas y análisis de aperturas

Chess Mentor importa automáticamente las partidas del usuario desde las APIs
públicas de **Lichess** y **Chess.com** a un repositorio central y analiza su
rendimiento en aperturas a partir de sus movimientos reales.

No se integra ningún motor, no se piden credenciales y no se gestionan
repertorios manuales. Las partidas importadas son reutilizables por cualquier
módulo presente o futuro de la plataforma.

## Arquitectura (capas separadas)

```text
chess_mentor/
├── models.py                 # + ExternalAccount, ChessGame, ImportedGameId,
│                             #   SyncRun, MonthlyOpeningStat
├── games/
│   ├── normalizer.py         # PGN/NDJSON -> dict normalizado (funciones puras, sin Django)
│   ├── importers.py          # LichessImporter / ChessComImporter (HTTP, reintentos, cursor)
│   ├── service.py            # sync_user, dedup, retención, stats mensuales
│   ├── opening.py            # árbol/grafo de posiciones (Zobrist), transposiciones
│   ├── stats.py              # métricas puras (score, esperado, Wilson, evidencia)
│   └── report.py             # filtros, agregados, dashboard, diagnóstico, nodo del explorador
├── games_views.py            # vistas HTML + endpoint JSON del explorador
├── management/commands/
│   ├── sync_chess_games.py
│   └── apply_games_retention.py
└── templates/games/          # accounts, opening_dashboard, opening_report, opening_explorer
static/js/chess/opening-explorer.js  # JS vanilla (sin AlpineJS) + adaptador Board
```

Separación clave: datos **originales** de la partida (`ChessGame`) frente a
datos **derivados** (estadísticas mensuales, árbol calculado al vuelo). El
resto de módulos puede consultar `ChessGame` o los servicios de `games/`.

## Modelos

| Modelo | Función |
| --- | --- |
| `ExternalAccount` | Cuenta de Lichess/Chess.com del usuario. Guarda `platform`, `username`, `is_active`, `status` (`idle`/`syncing`/`error`), `last_synced_at`, `last_attempt_at`, `last_error` y `cursor` (JSON con `since` en Lichess o `last_month` en Chess.com). Único por `(user, platform, username)`. |
| `ChessGame` | Repositorio central de partidas: jugadores, ratings, color del usuario, resultado normalizado (`win`/`draw`/`loss`/`unknown`), resultado crudo, control/ritmo de tiempo, ECO, nombre de apertura, jugadas en UCI (`moves`), nº de plies y PGN original. Único por `(account, external_game_id)`. Índices por usuario con fecha, resultado, ritmo, ECO y color. |
| `ImportedGameId` | Registro compacto `(account, external_game_id)` que **sobrevive a la retención** para no reimportar partidas eliminadas. |
| `SyncRun` | Registro de cada sincronización: estado, inicio/fin, cuentas procesadas, importadas, duplicadas, eliminadas, resumen y errores. |
| `MonthlyOpeningStat` | Agregado histórico mensual permanente por `(period, eco, user_color, time_class)` y `opening_name`: partidas, V/T/D y sumas de ratings. `time_class=""` es el agregado de todos los ritmos. Se actualiza de forma incremental y sobrevive a la retención. |

## Importación

### Lichess
`GET {CHESS_GAMES_LICHESS_BASE_URL}/api/games/user/{username}` con
`Accept: application/x-ndjson` y parámetros `since` (timestamp ms del cursor),
`max=200`, `opening=true`, `moves=true`, `clocks=true`, `pgnInJson=true`,
`sort=dateDesc`. Se lee en streaming, se descartan partidas no estándar, en
curso o abortadas, y el cursor `since` avanza al mayor `createdAt` recibido.

### Chess.com
`GET {CHESS_GAMES_CHESSCOM_BASE_URL}/player/{username}/games/archives` para
descubrir los meses disponibles y `GET .../games/{yyyy}/{mm}/pgn` para cada mes
pendiente (desde el cursor `last_month` hasta el mes actual, con tope de la
ventana de retención). **Importante:** la URL del archivo mensual sin `/pgn`
devuelve JSON, no PGN; el importador añade siempre el sufijo `/pgn`. El PGN se
normaliza con `python-chess`; el ID sale de `[Link]`/`[Site]` y el control de
tiempo de `[TimeControl]`. Como Chess.com no incluye etiqueta `[Opening]`, el
nombre de la apertura se deriva del slug de `[ECOUrl]` (p. ej.
`Polish-Opening-1...Nf6...` → «Polish Opening»).

### Reintentos y errores
`_request_with_retries` aplica backoff exponencial con jitter ante `429`
(respetando `Retry-After`) y `5xx`, con timeout configurable. Un error en una
cuenta queda registrado en esa cuenta (`status="error"`, `last_error`) y **no
impide procesar las demás cuentas**.

### Validación de cuentas
Al vincular una cuenta se valida el formato del username
(`^[A-Za-z0-9_-]{2,50}$`, normalizado a minúsculas) y su existencia consultando
el perfil público (`/api/user/{username}` o `/player/{username}`). No se
almacenan credenciales ni se aceptan URLs introducidas por el usuario (sin
SSRF).

### Deduplicación
Los resultados se deduplican en el lote por `external_game_id` y contra
`ImportedGameId`. Las partidas ya procesadas cuentan como duplicadas y no se
reinsertan; la restricción única de `ChessGame` actúa como red de seguridad. La
sincronización es idempotente.

### Clasificación por ritmo (`time_class`)

Se aplica una **regla uniforme** por segundos iniciales del reloj en ambas
plataformas, con umbrales configurables en
`settings.CHESS_GAMES_TIME_CLASS_LIMITS`:

| Ritmo | Segundos iniciales |
| --- | --- |
| `bullet` | < 180 (menos de 3 min) |
| `blitz` | 180 – 479 (3–8 min) |
| `rapid` | 480 – 3599 (8–<60 min) |
| `classical` | ≥ 3600 (60 min o más) |

- **Lichess**: se usa `clock.initial`; `speed="correspondence"` se conserva como
  `correspondence`. Si no hay reloj, se cae al `speed` informado por la API.
- **Chess.com**: `daily`/fraccional → `correspondence`; el resto por tiempo
  inicial.
- `correspondence` y `other` se conservan como ritmos válidos para filtrar,
  pero no se analizan por defecto en el diagnóstico.
- El nombre de apertura de Chess.com se deriva de `[ECOUrl]` porque su PGN no
  trae `[Opening]`.
- La migración `0037` remapeó el `time_class` de las partidas existentes con
  los nuevos límites (recalculado desde `time_control`).

## Sincronización por usuario

La sincronización es **por usuario** (no masiva por defecto):

1. **Lazy al abrir Aperturas** (`ensure_synced`): al cargar el dashboard, el
   reporte o el explorador, si alguna cuenta activa supera el intervalo
   (`CHESS_GAMES_SYNC_INTERVAL_HOURS`, 24 h) se sincroniza antes de renderizar.
   Si no toca, no hace ninguna petición. El login no realiza red.
2. **Botón «Sincronizar ahora»** (`POST /aperturas/sincronizar/`): ejecuta
   `sync_user(user, force=True)` y muestra el resumen.
3. **Comando admin/cron** (`sync_chess_games`): para todos los usuarios con
   cuentas activas, o con `--user`. Admite `--force`.

Detalles:
- El throttle usa `last_attempt_at` (éxito o error), de modo que una cuenta
  con fallo no reintenta en cada carga de página hasta que pasa el intervalo.
- `_claim_account` marca `status="syncing"` de forma atómica para evitar
  ejecuciones simultáneas de la misma cuenta.
- Cada ejecución crea un `SyncRun`.
- No se usan Celery, Redis ni hilos; la ejecución es síncrona y simple.

## Retención

Se aplica al final de cada sincronización y también con el comando
independiente `apply_games_retention`:

- Elimina partidas con antigüedad mayor a `CHESS_GAMES_MAX_AGE_DAYS` (365 días,
  ~12 meses).
- Entre las recientes conserva como máximo `CHESS_GAMES_MAX_GAMES` (500) **por
  usuario y de forma conjunta entre todas sus cuentas/plataformas**; conserva
  las más nuevas.
- Las estadísticas mensuales (`MonthlyOpeningStat`) se actualizan **antes** de
  aplicar la retención, por lo que sobreviven al borrado de PGN originales.
- `ImportedGameId` no se borra: las partidas eliminadas no se reimportan.
- Otros datos derivados no se eliminan.

## Análisis de aperturas

- **Posiciones y transposiciones**: cada posición se identifica con el hash
  Zobrist de `python-chess` (`hex(chess.polyglot.zobrist_hash(board))`), que
  considera colocación, turno, derechos de enroque y captura al paso efectiva e
  ignora los contadores de medio movimiento y de jugada. Dos secuencias
  distintas que transponen comparten nodo; un nodo guarda un `set` de
  partidas para **no contar dos veces la misma partida**.
- **Árbol**: se construye con los primeros `CHESS_OPENING_MAX_PLY` plies (30)
  de las partidas filtradas (`games/opening.py: build_tree`). Cada nodo y cada
  arista guardan partidas únicas, V/T/D y rating medio del rival.
- **Caché**: `games/report.py` mantiene una caché en proceso por
  `(usuario, filtros, versión de datos)`, donde la versión se deriva del
  conteo e ids/fecha extremos de las partidas filtradas. Se invalida
  automáticamente al importar o retener.
- **Variantes**: se descubren automáticamente a partir de las secuencias
  (nodos/aristas del árbol) y de las aperturas nombradas (`eco`+
  `opening_name`). No se asume que un ECO tenga una única variante.

## Dashboard «Mi rendimiento en aperturas»

`/aperturas/` es una vista general **sin filtro de color** (el repertorio
muestra blancas y negras en una misma tabla):

- Tarjetas de resumen: partidas, puntuación (con la esperada en el pie),
  **performance** (Elo de rendimiento equivalente) y confianza.
- **Repertorio de aperturas**: una sola tabla con las aperturas más frecuentes,
  su color, partidas, puntuación, performance y un **badge de estado**
  (Fuerte / Problemática / Neutra / Datos insuficientes), derivado del
  rendimiento frente a lo esperado. Sustituye a las antiguas secciones
  separadas de «Aperturas fuertes» y «Aperturas problemáticas».
- **Recomendaciones de estudio**: continuaciones concretas detectadas a partir
  de los movimientos reales (variantes prometedoras, variantes problemáticas,
  respuestas difíciles del rival y posiciones poco exploradas), cada ítem
  etiquetado con su color y ritmo (`time_class`).
- **Gráfico de evolución** del rendimiento mensual (línea, series Blancas y
  Negras).
- Filtros (sin color): plataforma, ritmo, periodo, rating del rival, apertura y
  número mínimo de partidas. El formulario va colapsado en un `<details>` (se
  abre si hay filtros no por defecto) y muestra el resumen activo.
- Una leyenda «¿Cómo leer estos números?» explica Puntuación, Performance,
  Estado y Confianza.

### Reporte por apertura

`/aperturas/apertura/<eco>/` muestra un resumen (partidas, puntuación y
performance), una tabla de **rendimiento** con filas «Ambos / Blancas /
Negras» (partidas, V/T/D, puntuación, performance y rival medio), el
**gráfico de evolución** mensual (blancas/negras) y una sección de
**continuaciones** navegable por URL (`?opening=<variante>&moves=<uci,uci,...>`)
con resultados, performance, continuaciones del rival, partidas asociadas
paginadas, FEN de la posición (con botón «Copiar» y enlace «Analizar en
Lichess») y enlace al explorador.

El reporte mantiene todos los filtros, incluido el de color; la tabla de
rendimiento y la evolución muestran siempre ambos colores, mientras que el
filtro de color controla las **continuaciones** (perspectiva de quién mueve) y
las partidas asociadas. El código ECO no se muestra en la interfaz (solo se
conserva internamente para filtros y URLs).

## Métricas y confianza estadística

- **Puntuación**: `(wins + 0.5 * draws) / games * 100`. Siempre se muestra el
  número de partidas.
- **Puntuación esperada**: `1 / (1 + 10 ** ((rival - propio) / 400))` cuando
  hay ratings del usuario y del rival.
- **Performance**: Elo de rendimiento equivalente. Se obtiene invirtiendo la
  fórmula Elo (`R = rival − 400·log10(1/s − 1)`, con `s` limitado a
  `[0.005, 0.995]` para evitar divergencias en 0 %/100 %). Representa el Elo que
  deberías tener para que tu puntuación real fuera la esperada frente al rival
  medio; si supera tu Elo, rindes por encima de lo esperado.
- **Suavizado y confianza**: puntuación suavizada con prior bayesiano
  (`smoothed_score`), cota inferior de Wilson (`wilson_lower`) y nivel de
  evidencia configurable (`CHESS_OPENING_EVIDENCE_LOW/MODERATE/HIGH` = 5/20/60
  partidas).
- **Veredictos**: aperturas fuertes/problemáticas se emiten desde evidencia
  «Baja» (≥5 partidas); continuaciones concretas del árbol usan el mismo umbral
  bajo (≥5 partidas) y muestran su etiqueta de confianza real (Baja/Media/Alta).
  Las muestras por debajo de 5 partidas se marcan como «Datos insuficientes».
- **Separación**: color, ritmo de juego, plataforma, periodo, rating del rival y
  apertura se filtran siempre; no se mezclan ritmos.
- **Diagnóstico automático**: aperturas fuertes, aperturas problemáticas,
  variantes prometedoras, variantes problemáticas, respuestas difíciles del
  rival y variantes poco exploradas. Cada ítem incluye motivo, evidencia,
  partidas, confianza, color, **ritmo** y acción sugerida. El diagnóstico se
  calcula **por color × ritmo** (por defecto `blitz`, `rapid` y `classical`,
  configurables en `CHESS_DIAGNOSIS_TIME_CLASSES`; si hay filtro de ritmo, solo
  ese), de modo que no se mezclan modalidades. No se recomienda abandonar una
  apertura solo por una racha baja.

## Opening Explorer

- `/aperturas/explorador/`: interfaz con filtros colapsables, tablero
  (`<chess-board>` en solo lectura), navegación por la secuencia, **FEN de la
  posición** con botón «Copiar» y enlace «Analizar en Lichess», panel de
  estadísticas por posición (partidas, puntuación, performance, V/T/D, rival
  medio, confianza), continuaciones seleccionables con sus estadísticas y
  partidas asociadas paginadas **debajo del tablero** (la columna derecha queda
  solo con «Posición actual» y «Continuaciones»).
- `/aperturas/explorador/nodo/`: endpoint JSON (requiere sesión) que recibe
  `moves` (UCI separadas por comas), filtros y `page`; devuelve la FEN, la URL
  de análisis de Lichess, la secuencia SAN, las estadísticas del nodo (con
  performance), las continuaciones (con performance) y las partidas asociadas.
  Valida legalidad de las jugadas y pertenencia al usuario.
- Frontend: **JavaScript vanilla** (módulo ES
  `static/js/chess/opening-explorer.js`) importando el adaptador `Board`
  existente. Sin AlpineJS ni frameworks nuevos.

## Seguridad

- Todas las vistas y el endpoint JSON usan `@login_required` y filtran por
  `request.user`; las cuentas se resuelven con
  `get_object_or_404(..., user=request.user)`.
- Los nombres de usuario externos se validan por formato y existencia; nunca se
  construyen URLs a partir de entradas arbitrarias.
- El JS escapa todo dato externo antes de insertarlo en el DOM (nombres de
  jugadores, aperturas…).
- No se almacenan credenciales externas.

## Configuración (`core/settings.py`)

| Constante | Valor por defecto | Uso |
| --- | --- | --- |
| `CHESS_GAMES_SYNC_INTERVAL_HOURS` | `24` | Throttle de sincronización automática. |
| `CHESS_GAMES_MAX_GAMES` | `500` | Máximo de partidas recientes por usuario (conjunto). |
| `CHESS_GAMES_MAX_AGE_DAYS` | `365` | Antigüedad máxima (~12 meses). |
| `CHESS_GAMES_LICHESS_BASE_URL` | `https://lichess.org` | API de Lichess. |
| `CHESS_GAMES_CHESSCOM_BASE_URL` | `https://api.chess.com/pub` | Published Data API. |
| `CHESS_GAMES_HTTP_TIMEOUT` | `20` | Timeout HTTP (s). |
| `CHESS_GAMES_HTTP_RETRIES` | `3` | Reintentos ante 429/5xx. |
| `CHESS_OPENING_EVIDENCE_LOW/MODERATE/HIGH` | `5`/`20`/`60` | Umbrales de evidencia (partidas). |
| `CHESS_OPENING_MAX_PLY` | `30` | Profundidad máxima del árbol. |
| `CHESS_GAMES_TIME_CLASS_LIMITS` | bullet 180, blitz 480, rapid 3600, classical `None` | Límites en segundos iniciales para clasificar el ritmo (uniforme en Lichess y Chess.com). |
| `CHESS_DIAGNOSIS_TIME_CLASSES` | `["blitz", "rapid", "classical"]` | Ritmos que el diagnóstico analiza por separado (sin bullet/correspondence por defecto). |

## Limitaciones conocidas

- No hay UI de importación de PGN: el modelo central ya admite
  `source_platform="pgn"` (`account=null`), pero la subida se deja como
  extensión futura (deberá limitar el tamaño del archivo y no romper la
  deduplicación).
- La clasificación por ritmo se deriva del tiempo inicial del reloj (uniforme
  en ambas plataformas). En Lichess, una partida que su API llama `classical`
  pero dura menos de 60 min se clasifica como `rapid`, siguiendo la regla de
  los límites configurados.
- Las filas históricas de `MonthlyOpeningStat` por ritmo empiezan a acumularse
  desde la migración `0036`; el agregado de todos los ritmos (`time_class=""`)
  conserva el histórico anterior.
- Las sumas de ratings mensuales (`MonthlyOpeningStat`) no guardan el conteo de
  partidas con rating presente, por lo que el rating medio histórico se calcula
  sobre `games`.
- La caché del árbol es en proceso y de tamaño acotado; no persiste entre
  reinicios.
- Eliminar una cuenta borra sus partidas importadas (las estadísticas mensuales
  históricas permanecen).
- La sincronización es síncrona al abrir Aperturas cuando está vencida; la
  primera carga del día puede tardar unos segundos si hay que descargar
  muchas partidas.
- No hay pruebas automatizadas en el repositorio (las realiza el usuario).

## Pruebas manuales sugeridas

1. Vincular cuenta en `/aperturas/cuentas/` y comprobar estado/última sync.
2. Pulsar «Sincronizar ahora» y revisar el resumen y la tabla de `SyncRun`.
3. Abrir `/aperturas/`, aplicar filtros y ordenar la tabla.
4. Entrar en una apertura y navegar continuaciones (`moves` en la URL).
5. Abrir `/aperturas/explorador/`, navegar con botones y continuaciones, girar
   el tablero y paginar partidas.
6. Ejecutar `python manage.py sync_chess_games --user <usuario> --force` y
   `python manage.py apply_games_retention`. Verificar con un usuario distinto
   que no puede acceder a cuentas ajenas.
