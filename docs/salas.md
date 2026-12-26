# Salas de entrenamiento en vivo (multijugador)

Chess Mentor permite crear **salas de entrenamiento en vivo** sobre Chess
Solitaire: varios jugadores entrenan la **misma partida** (y el mismo color),
cada uno desde su dispositivo y a su propio ritmo, mientras un **visor de
pantalla grande** muestra el estado de la sala.

No se introduce infraestructura nueva: el visor se actualiza por **polling**
(JSON cada 10 s) y el jugador usa la pantalla de Chess Solitaire **sin
cambios**.

## Concepto

- Un **anfitrión** crea una sala (elige una partida o una aleatoria) y obtiene
  un **código** de unión y una **URL de visor**. También puede participar en su
  propia sala con el botón «Jugar en esta sala» de «Mis salas».
- Los **jugadores** (logueados) se unen con el código; al unirse se les crea su
  `SolitaireSession` sobre la partida de la sala y se les redirige a
  `/solitaire/puzzle/`. Juegan igual que en Chess Solitaire normal.
- El **visor** es una URL pública (con token) que muestra el tablero y el
  leaderboard. El tablero muestra siempre la **posición del jugador más
  atrasado** (la "frontera segura") para no revelar jugadas futuras a nadie.

## Frontera segura

En Solitaire todos los jugadores avanzan por la **misma línea histórica** (la
jugada del GM + la respuesta del rival), independientemente de lo que cada uno
proponga. Por eso la posición para un ply dado es idéntica para todos.

- `min_ply = min(current_ply de los participantes con sesión activa)`.
- El visor navega **de la apertura (ply 0) hasta `min_ply`**, nunca más allá.
- Si no hay jugadores activos (todos terminaron o abandonaron), se muestra el
  punto más avanzado.
- El anfitrión puede **retirar** a un jugador para desbloquear la frontera si
  alguien queda inactivo.

## Modelos

| Modelo | Función |
| --- | --- |
| `GroupSession` | La sala: `host`, `code` (código de unión), `viewer_token` (token público del visor), `game_id` + `game_fingerprint` (partida compartida), `user_color` (color fijado), `status` (`waiting`/`live`/`finished`) y marcas de tiempo. |
| `GroupParticipant` | Jugador unido: `group_session`, `user`, `solitaire_session` (OneToOne a su sesión) y `joined_at`. Único por `(group_session, user)`. |

## Flujo

1. **Crear** (`POST /salas/crear/`): elige partida, aleatoria por defecto o
   desde el navegador `GET /salas/elegir-partida/` (mismo selector que
   Solitaire, con filtros, búsqueda y paginación), fija el color con
   `select_color` y genera `code` + `viewer_token`.
2. **Unirse** (`POST /salas/unirse/`): valida el código y que el usuario no
   tenga ya una partida activa; crea la sesión con
   `start_session(user, game_id=..., color=group.user_color)` y el
   `GroupParticipant` (transacción + constraint único). Marca la sala `live` en
   el primer join. Es idempotente.
3. **Jugar**: el jugador usa `/solitaire/puzzle/` sin cambios.
4. **Visor** (`GET /salas/visor/<token>/` y `.../estado/`): página pública que
   hace polling del estado y muestra tablero + leaderboard.

## Seguridad

- `viewer_token` no adivinable (`secrets.token_urlsafe(32)`), distinto del
  `code`.
- El visor es **de solo lectura** y solo expone: metadatos de la partida, la
  línea histórica hasta la frontera segura, y stats agregadas + nombre de
  usuario. Nunca posiciones futuras, correos ni el historial de jugadas ajenas.
- `Cache-Control: no-store` en el HTML y JSON del visor; solo `GET`.
- Las vistas del panel (`/salas/`) requieren login; las acciones de
  retirar/cerrar son solo del anfitrión.

## Configuración

Las constantes viven en `chess_mentor/group_service.py` (sin ajustes de
`settings.py`):

| Constante | Valor | Uso |
| --- | --- | --- |
| `CODE_ALPHABET` | `A-Z` + `2-9` (sin confundibles) | Alfabeto del código de unión. |
| `CODE_LENGTH` | `6` | Longitud del código. |
| `VIEWER_TOKEN_BYTES` | `32` | Entropía del token público. |
| `POLL_INTERVAL_MS` | `10000` | Polling del visor (en `group-viewer.js`). |

## Limitaciones conocidas

- El visor es **en vivo**: no persiste un histórico de la sala, solo el estado
  actual (las sesiones individuales sí quedan en el historial de cada jugador).
- Sin límite de jugadores por sala; para aulas grandes conviene cachear el
  leaderboard por participante e invalidarlo al enviar cada jugada (no hecho).
- El color se fija al crear la sala; en partidas tablas lo decide `select_color`
  una sola vez para toda la sala.

## Pruebas manuales sugeridas

1. Crear una sala desde `/salas/` y anotar el código y la URL del visor.
2. Unirse con otro usuario (o en otra ventana de incógnito) usando el código y
   comprobar que redirige a `/solitaire/puzzle/`.
3. Abrir el visor (sin login) y comprobar que muestra la posición inicial y el
   leaderboard vacío.
4. Avanzar unas jugadas con un jugador y recargar/esperar el visor: la frontera
   debe quedarse en el jugador más atrasado (no avanza hasta que el más lento
   lo haga).
5. Navegar hacia atrás en el visor y volver con «↩ Volver».
6. Retirar a un jugador desde el panel del anfitrión y comprobar que la
   frontera se recalcula.
7. Verificar que un token de visor inválido devuelve 404.
