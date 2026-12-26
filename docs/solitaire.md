# Chess Solitaire

Chess Solitaire es un modo de entrenamiento inspirado en las partidas modelo
de grandes maestros. El usuario reproduce una partida histórica jugando con el
color del ganador: en cada turno **propone** una jugada y el sistema la
compara con las mejores alternativas de Stockfish y con la jugada que el gran
maestro jugó realmente. Después se revela la línea histórica y el rival
responde automáticamente.

No es necesario acertar la jugada exacta del GM: una jugada distinta puede
recibir una calificación excelente si su calidad es suficientemente cercana a
la mejor del motor.

Chess Solitaire **no modifica** los Elo globales ni por tema. Tiene sus propias
estadísticas.

## 1. Idea general

- Las partidas y sus análisis viven en una base SQLite independiente:
  `solitaire_games.sqlite3`.
- La preparación (importar PGN y analizar con Stockfish) es **offline**.
- El servidor web **nunca ejecuta Stockfish**: solo consulta la base y valida
  jugadas con `python-chess`.
- Los datos de los usuarios (sesiones e intentos) se guardan en la base
  principal de Django.

## 2. Instalación de `python-chess`

Ya está en `requirements.txt`:

```bash
pip install -r requirements.txt
```

El proyecto lo importa directamente (`import chess`). El helper
`chess_mentor.utils.get_chess_lib()` existe por compatibilidad histórica.

## 3. Instalación de Stockfish en Linux

Solo hace falta para **preparar** la base, no para ejecutar la web.

```bash
# Debian / Ubuntu / Linux Mint
sudo apt update
sudo apt install stockfish
```

El binario suele quedar en `/usr/bin/stockfish` o `/usr/games/stockfish`.
También puedes descargar un binario oficial desde
<https://github.com/official-stockfish/Stockfish/releases> y colocarlo, por
ejemplo, en `~/.local/bin/stockfish`.

Verifica que responde al protocolo UCI:

```bash
echo "uci" | stockfish | head -5
```

## 4. Instalación de Stockfish en Windows

1. Descarga un binario para Windows desde
   <https://github.com/official-stockfish/Stockfish/releases>
   (por ejemplo, `stockfish-windows-x86-64-avx2.exe`).
2. Descomprímelo en una carpeta estable, por ejemplo
   `C:\tools\stockfish\stockfish.exe`.
3. Comprueba que arranca:

```bat
C:\tools\stockfish\stockfish.exe
uci
quit
```

## 5. Configuración de la ruta del motor

Hay dos formas equivalentes:

1. Variable de entorno (recomendada):

```bash
# Linux / macOS
export STOCKFISH_PATH=/usr/bin/stockfish

# Windows (PowerShell)
$env:STOCKFISH_PATH = "C:\tools\stockfish\stockfish.exe"
```

2. Argumento directo del comando:

```bash
python manage.py prepare_solitaire_games --stockfish /usr/bin/stockfish
```

El comando comprueba que el ejecutable existe, tiene permisos de ejecución y
responde al protocolo UCI antes de empezar. Si no lo encuentra, se detiene con
un mensaje claro y no genera datos ficticios.

## 6. Localización y preparación del PGN base

El proyecto incluye el archivo semilla **`morphy.pgn`** en la raíz
(188 partidas de Paul Morphy). No es necesario modificarlo: el comando lo lee
tal cual.

Si el archivo no está en la raíz, indícalo con `--pgn`:

```bash
python manage.py prepare_solitaire_games --pgn ruta/a/partidas.pgn
```

El PGN puede contener una o varias partidas. El comando:

- Lee y reproduce legalmente cada partida con `python-chess`.
- Extrae `White`, `Black`, `Event`, `Date`, `Year`, `Round`, `Result` y `ECO`.
- Deja `opening` vacío (el PGN base no trae el nombre de la apertura).
- Descarta las partidas con resultado inválido, PGN inválido o demasiado
  cortas.
- Conserva el PGN original de cada partida.

## 7. Ejecución del comando de análisis

```bash
# Preparación recomendada para empezar (rápida)
python manage.py prepare_solitaire_games \
    --pgn morphy.pgn \
    --stockfish ~/.local/bin/stockfish \
    --depth 12 --multipv 10 --threads 2 --hash 256

# Análisis de mayor calidad (más lento)
python manage.py prepare_solitaire_games \
    --pgn morphy.pgn \
    --stockfish /usr/bin/stockfish \
    --depth 20 --multipv 10 --cpl-threshold 30
```

El comando muestra al terminar:

- Partidas encontradas / importadas / descartadas (con el motivo).
- Posiciones analizadas.
- Jugadas aceptables almacenadas.
- Tiempo total.

> **Rendimiento:** con `--depth 20` y MultiPV 10 una posición puede tardar
> ~20 s. Para una primera construcción usa `--depth 12`; luego puedes
> reanalizar con `--force-reanalyze` y mayor profundidad.

## 8. Parámetros disponibles

| Argumento | Por defecto | Descripción |
| --- | --- | --- |
| `--pgn RUTA` | `morphy.pgn` (raíz) | Archivo PGN de entrada. |
| `--stockfish RUTA` | `$STOCKFISH_PATH` | Ejecutable del motor. |
| `--db RUTA` | `solitaire_games.sqlite3` | Base SQLite de salida. |
| `--depth N` | `20` | Profundidad de análisis. |
| `--multipv N` | `10` | Variantes MultiPV. |
| `--time-limit S` | — | Tiempo máximo por posición (s). |
| `--cpl-threshold N` | `30` | CPL de referencia que se guarda en `analysis_runs` (ya no filtra: se almacenan todas las variantes de MultiPV). |
| `--threads N` | `1` | Hilos de Stockfish. |
| `--hash N` | `256` | Memoria hash en MB. |
| `--force-reanalyze` | — | Reanaliza partidas ya importadas. |
| `--limit N` | `0` | Procesa solo las primeras N partidas (pruebas). |

## 9. Generación de la base SQLite

`prepare_solitaire_games` crea/actualiza `solitaire_games.sqlite3` con estas
tablas:

| Tabla | Contenido |
| --- | --- |
| `games` | Metadatos de la partida, PGN original, total de plies, firma (`fingerprint`) y `rnd` para selección aleatoria. |
| `positions` | Una fila por ply desde el 16; incluye FEN, turno, jugada histórica (UCI/SAN) y, si se analizó, evaluaciones y CPL. |
| `acceptable_moves` | Jugadas aceptables de cada posición analizada (`move_uci`, SAN, evaluación, CPL, línea principal). |
| `analysis_runs` | Versión del motor y parámetros de cada proceso. |

Índices: `games(rnd)`, `games(result)`, `positions(game_id, side_to_move)` y
los índices únicos de `(game_id, ply)` y `(position_id, move_uci)`.

### Estrategia de análisis

- Para partidas con ganador se analizan **solo los turnos del ganador** (las
  jugadas que debe encontrar el usuario).
- Para tablas se analizan **ambos colores**, porque el color del usuario se
  asigna al azar en cada sesión.
- Se guardan todas las posiciones desde el ply 16, incluso las del rival;
  solo las del usuario llevan análisis y jugadas.
- Se almacenan **todas las variantes que devuelve MultiPV** (10 por defecto) y,
  si no está entre ellas, también la **jugada histórica**. Ya no se filtra por
  CPL al guardar: la calidad se clasifica al entrenar. Al entrenar, una jugada
  es "aceptable" si su CPL ≤ 30.

### CPL y mates

- Todas las evaluaciones se normalizan a la perspectiva del bando que mueve.
- `CPL = evaluación_mejor − evaluación_jugada` (nunca negativo).
- Los mates se codifican como `±(100000 − distancia)` y no se convierten en
  centipeones normales.
- Si la mejor jugada daba un mate forzado y la tuya no, se muestra la nota
  **"Te pierde un mate forzado"** (o **"Permite mate"** en el caso inverso) en
  lugar de un CPL de 6 dígitos.
- Una jugada **fuera del top-10** no tiene evaluación directa: su CPL se
  estima como `CPL(peor analizada) + 25` y se clasifica igual (Error / Error
  grave), mostrando la marca **"(estimado)"**.

## 10. Integración con Django

- Modelos nuevos en `chess_mentor/models.py`:
  - `SolitaireSession`: usuario, `game_id` (cache), `game_fingerprint`
    (identidad estable), color, estado, ply actual, jugadas y resultado.
  - `SolitaireAttempt`: sesión, ply y jugada. Solo se guarda la jugada; la
    clasificación y el CPL se recalculan al ver la sesión.
- Migraciones: `0030` (sesiones e intentos), `0031` (evaluación del usuario) y
  `0032` (fingerprint + intentos mínimos).
- Lógica: `chess_mentor/solitaire_service.py`.
- Acceso a la base: `chess_mentor/solitaire_repository.py`.
- Evaluación/clasificación: `chess_mentor/solitaire_evaluation.py`.
- Análisis offline: `chess_mentor/solitaire_analysis.py`.
- Vistas: `chess_mentor/solitaire_views.py`.

### Identidad estable de la partida (fingerprint)

El `id` de una partida en `solitaire_games.sqlite3` es un autoincrement que
**cambia** al regenerar la base o al re-analizar con `--force-reanalyze`. Para
no depender de él, la sesión guarda `game_fingerprint` (el `games.fingerprint`,
un SHA-1 de jugadores + fecha + evento + ronda + resultado + movimientos, que
no cambia). `resolve_game()` busca primero por fingerprint y, si no aparece,
cae al `game_id` guardado (compatibilidad).

> El algoritmo de `_game_fingerprint` es un **contrato estable**: si cambia, los
> fingerprints guardados en las sesiones dejarán de coincidir.

### Reportes dinámicos

`SolitaireAttempt` solo persiste `(session, ply, move_uci)`. Al abrir la
partida o los resultados, `build_history` y `session_stats` resuelven la
partida por fingerprint, leen `positions`/`acceptable_moves` vigentes y
recalculan con `evaluate_move` la clasificación, el CPL y las comparaciones con
el GM y el motor. Así, **un re-análisis del motor actualiza automáticamente los
reportes de sesiones antiguas**. Si la partida ya no existe en la base, no hay
de dónde recalcular y ese reporte queda vacío (no se guarda snapshot).

### Elegir partida

Desde `/solitaire/` hay dos formas de empezar:

- **Comenzar nueva sesión** (`POST /solitaire/new/`): elige una partida al azar
  (comportamiento original).
- **Elegir una partida** (`GET /solitaire/games/`): lista paginada de la
  biblioteca con filtros por jugador o evento (`q`), resultado, año, ECO y
  rango de jugadas completas (`min_moves`/`max_moves`). Cada fila muestra la
  cantidad de jugadas de la partida y envía `POST /solitaire/new/` con
  `game_id`, y `start_session` usa esa partida concreta. El color se sigue
  asignando automáticamente.

### Flujo de entrenamiento

1. `start_session` elige una partida (aleatoria por defecto, o la indicada con
   `game_id`) y el color del ganador (o aleatorio en tablas). La sesión empieza
   en el ply 16 (o 17 si el usuario juega negras, tras la primera jugada del
   rival). El color siempre se asigna automáticamente, también al escoger una
   partida concreta.
2. El usuario arrastra una pieza y propone una jugada.
3. El servidor valida que sea legal y que corresponda al turno y a la
   posición actual.
4. Consulta `acceptable_moves` y clasifica la jugada con los umbrales:

| CPL | Clasificación |
| --- | --- |
| 0–10 | Excelente |
| 11–25 | Muy buena |
| 26–50 | Buena |
| 51–100 | Imprecisión |
| 101–300 | Error |
| > 300 | Error grave |
| fuera del top-10 | CPL estimado (peor analizada + 25) → se clasifica igual, con marca "(estimado)" |

5. Se muestra la comparación (jugada del usuario / histórica / mejor del
   motor) con la evaluación del motor de cada una, una explicación del
   resultado y las tres jugadas marcadas en el tablero con colores (leyenda
   incluida).
6. El tablero **no avanza solo**: el usuario revisa la posición y pulsa
   "Continuar (jugada histórica: …)" para revelar la línea y pasar al
   siguiente turno. El botón **Continuar** (y **Ver resultados** al terminar)
   está en la barra superior `.solitaire-actions`, junto a **Abandonar** y
   **Eliminar**, para que quede accesible sin bajar hasta el panel de resultado
   (sobre todo en móvil). Al continuar se oculta y vacía el panel de la jugada
   anterior para que no se mezcle con el nuevo turno.
7. Se avanza hasta el siguiente turno del usuario o el final de la partida.
8. **Abandonar** una sesión sin jugadas la elimina (no guarda registro); con
   jugadas la marca como abandonada y muestra los resultados parciales.
   **Eliminar** borra la sesión activa (partida aún no terminada) desde el
   tablero o desde el panel «Sesión en curso» de `/solitaire/`.

El historial (en la partida y en los resultados) muestra, por cada ply, tu
jugada, la histórica y la mejor del motor, cada una con su evaluación, más la
clasificación y el CPL. La clasificación se muestra como una insignia con
emoji y color (verde, ámbar, rojo o gris según la calidad) para identificarla
de un vistazo. Junto a **tu jugada** aparecen marcadores de relación:

- **GM** (dorado): coincidiste con la jugada histórica del gran maestro.
- **↑ GM** (azul): jugaste mejor que el gran maestro.
- **Mejor** (verde): fue la mejor jugada del motor.

Una leyenda desplegable (`<details class="legend">`, sin JS) explica estos
marcadores. Las evaluaciones se muestran desde la perspectiva del usuario
(positivo = mejor para él).

### Interfaz de entrenamiento (UI/UX)

- **Confirmación antes de juzgar**: al soltar una pieza (o al tocar origen y
  destino) la jugada se **propone** y aparece un diálogo `<dialog>`
  (`.confirm-modal`) con Confirmar/Cancelar, en lugar de enviarse al instante.
  Esc o clic fuera del diálogo equivale a cancelar. Evita que un arrastre
  accidental cuente.
- **Línea del motor (PV)**: el panel de resultado muestra, en un `<details>`,
  la línea esperada tras tu jugada y la mejor línea. El `pv` ya está guardado
  en `acceptable_moves` y se devuelve en el envío (`user_pv`/`best_pv`). La
  línea se ajusta al ancho (wrap).
- **Cabecera de la partida**: panel (`.panel`) centrado con la información
  agrupada por zonas: título con los jugadores; badges con evento, año y el
  color que juegas (`.badge--accent`); badges de progreso con **Jugada N de M** y
  el tiempo (⏱ `N`s); y debajo la apertura (`.opening-context`).
- **Progreso y apertura**: la cabecera muestra "Jugada N de M" (con
  `session.total_plies`) tanto al cargar como tras «Continuar», y la secuencia
  de apertura completa (plies 1–15, parseada del `pgn` guardado), que se ajusta
  en varias líneas.
- **Narración del intercambio**: tras cada jugada se muestra, encima del
  tablero (en el lugar del antiguo mensaje de estado), una frase natural que
  resume lo sucedido: tu jugada (con su calidad), la jugada histórica del GM
  (con su calidad) y la respuesta del rival. La frase se oculta al enviar una
  nueva jugada (para no confundirla con la recién jugada) y se actualiza al
  pulsar «Continuar». Si tu jugada coincidió con la del GM, la frase se fusiona
  («Coincidiste con …»). La calidad usa los mismos umbrales de CPL (Excelente /
  Muy buena / Buena / Imprecisión / Error / Error grave); las jugadas fuera del
  top-10 se marcan como «(estimado)».
- **Navegación de jugadas**: barra `.move-nav` **siempre visible debajo del
  tablero**, con emojis (`⏮ ◀ ▶ ⏭` y `↩ Volver`). Permite recorrer la
  **apertura** (plies 1–8), las jugadas realizadas y el turno actual. Al
  revisar una posición se resalta su fila en la tabla y se dibujan los
  marcadores de **tu jugada** (ámbar), la **histórica** (verde) y la **mejor**
  (violeta). En la página de resultados el replayer usa los mismos botones y
  marcadores.
- **Perspectiva del tablero (girar)**: el botón **Girar tablero** (encima del
  tablero, `#flip-btn`) alterna la orientación blancas/negras mediante
  `session.board.flip()`. La orientación elegida se guarda en `sessionStorage`
  (`cm:solitaire:orientation`) y se restaura al cargar la página, de modo que
  recargar no la reinicia. Si no hay preferencia guardada, se usa el color del
  jugador. Girar es solo visual: el revelado, los marcadores y el tap-to-move
  no se ven afectados. Aplica a la pantalla de entrenamiento (no al replayer de
  resultados, que mantiene la orientación del color del jugador).
- **Precisión**: los resultados muestran una métrica de precisión (0–100)
  derivada del CPL medio (`accuracy_from_cpl`, curva suave).

La página nunca revela jugadas futuras: solo expone los movimientos ya
jugados y, tras cada envío, la jugada histórica inmediata y la respuesta del
rival.

## 11. Despliegue en PythonAnywhere

Stockfish **no** es necesario en producción. Copia `solitaire_games.sqlite3`
(generada en local) junto al proyecto y asegúrate de que la config de la web
apunta a ella (por defecto `BASE_DIR/solitaire_games.sqlite3`).

La base se abre en modo lectura con PRAGMAs de rendimiento. Si actualizas la
biblioteca, sube el nuevo archivo (o usa `--db` para generarlo con otro
nombre y reemplazarlo).

## 12. Actualización de la biblioteca

El comando es incremental: omite las partidas ya importadas (detectadas por
`fingerprint`). Para añadir partidas nuevas:

```bash
python manage.py prepare_solitaire_games --pgn nuevas_partidas.pgn
```

Sin `--force-reanalyze`, las partidas existentes se saltan (`skipped_duplicate`)
y **conservan su `id`, sus evaluaciones y su `analysis_run_id`**; solo se
analizan las nuevas. Es la forma segura de crecer la biblioteca sin perder
trabajo previo. Las partidas nuevas se analizan con el `--depth`/`--multipv`
que pases, de modo que la biblioteca puede quedar con profundidades mixtas
(trazable por `positions.analysis_depth` y `games.analysis_run_id`).

> No uses `--force-reanalyze` para "agregar": borra y reinserta (reasigna `id`
> y re-analiza) todo lo que haya en el PGN. Tras el cambio a fingerprint, una
> sesión antigua seguiría resolviendo su partida aunque cambien los `id`, pero
> es innecesario re-analizar para agregar.

Para reanalizar con otra configuración del motor (versión, profundidad,
MultiPV, umbral…):

```bash
python manage.py prepare_solitaire_games \
    --pgn morphy.pgn --stockfish /usr/bin/stockfish \
    --depth 20 --multipv 12 --cpl-threshold 25 \
    --force-reanalyze
```

`--force-reanalyze` borra y reinserta el análisis de cada partida; nunca
sobrescribe en silencio. Cada ejecución queda registrada en `analysis_runs`.

## Comandos rápidos

```bash
# 1. Preparar la base
python manage.py prepare_solitaire_games --pgn morphy.pgn \
    --stockfish ~/.local/bin/stockfish --depth 12 --threads 2

# 2. Arrancar el servidor
python manage.py runserver

# 3. Entrar en /solitaire/
```
