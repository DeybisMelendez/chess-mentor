"""
Normalización de partidas externas a un diccionario común.

Funciones puras (sin Django) para poder reutilizarlas y probarlas de forma
aislada. El resultado de cada normalizador es un ``dict`` con las claves que
espera ``ChessGame``.
"""

import io
import re
from datetime import datetime, timezone as dt_timezone

import chess
import chess.pgn
from django.conf import settings

# Resultados normalizados desde la perspectiva del usuario.
RESULT_WIN = "win"
RESULT_DRAW = "draw"
RESULT_LOSS = "loss"
RESULT_UNKNOWN = "unknown"

# Ritmos de juego normalizados.
TIME_BULLET = "bullet"
TIME_BLITZ = "blitz"
TIME_RAPID = "rapid"
TIME_CLASSICAL = "classical"
TIME_CORRESPONDENCE = "correspondence"
TIME_OTHER = "other"

# Velocidades de Lichess (``speed``) usadas solo como respaldo si la partida
# no trae reloj (``clock``).
LICHESS_SPEED_MAP = {
    "bullet": TIME_BULLET,
    "blitz": TIME_BLITZ,
    "rapid": TIME_RAPID,
    "classical": TIME_CLASSICAL,
    "correspondence": TIME_CORRESPONDENCE,
}

# Etiquetas para mostrar en la interfaz.
TIME_CLASS_LABELS = {
    TIME_BULLET: "Bullet",
    TIME_BLITZ: "Blitz",
    TIME_RAPID: "Rapid",
    TIME_CLASSICAL: "Classical",
    TIME_CORRESPONDENCE: "Correspondence",
    TIME_OTHER: "Otros",
}

# Límites por defecto (segundos iniciales) si no están en ``settings``.
DEFAULT_TIME_CLASS_LIMITS = {
    "bullet": 180,
    "blitz": 480,
    "rapid": 3600,
    "classical": None,
}


def time_class_label(value):
    """Etiqueta legible de un ritmo de juego."""
    if not value:
        return ""
    return TIME_CLASS_LABELS.get(value, value)


def _time_class_limits():
    limits = getattr(settings, "CHESS_GAMES_TIME_CLASS_LIMITS", None)
    return limits or DEFAULT_TIME_CLASS_LIMITS


def time_class_from_seconds(initial, limits=None):
    """
    Clasifica un ritmo a partir de los segundos iniciales del reloj.

    Los umbrales salen de ``settings.CHESS_GAMES_TIME_CLASS_LIMITS`` (por
    defecto: bullet < 3 min, blitz < 8 min, rapid < 60 min, classical >= 60
    min). Se aplican por orden: el primer ritmo cuyo límite supera el tiempo
    inicial; ``None`` en un ritmo significa "sin límite" y el resto cae en
    ``classical``.
    """
    if initial is None:
        return TIME_OTHER
    try:
        seconds = int(initial)
    except (TypeError, ValueError):
        return TIME_OTHER
    limits = limits or _time_class_limits()
    for time_class in (TIME_BULLET, TIME_BLITZ, TIME_RAPID):
        limit = limits.get(time_class)
        if limit is not None and seconds < limit:
            return time_class
    return TIME_CLASSICAL


def result_from_perspective(result_raw, user_color):
    """Convierte un resultado ``1-0`` / ``0-1`` / ``1/2-1/2`` a la perspectiva del usuario."""
    raw = (result_raw or "").strip()
    if raw == "1-0":
        return RESULT_WIN if user_color == "w" else RESULT_LOSS
    if raw == "0-1":
        return RESULT_WIN if user_color == "b" else RESULT_LOSS
    if raw in ("1/2-1/2", "½-½", "0.5-0.5"):
        return RESULT_DRAW
    return RESULT_UNKNOWN


def _raw_from_winner(winner):
    if winner == "white":
        return "1-0"
    if winner == "black":
        return "0-1"
    if winner is None:
        return "1/2-1/2"
    return "*"


def _normalize_raw_result(value):
    value = (value or "").strip()
    if value in ("1-0", "0-1", "1/2-1/2"):
        return value
    return "*"


def _ms_to_datetime(ms):
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=dt_timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def _normalize_username_matches(candidate, username):
    return (candidate or "").strip().lower() == (username or "").strip().lower()


# ---------------------------------------------------------------------------
# Lichess
# ---------------------------------------------------------------------------

def normalize_lichess(line, account_username):
    """
    Normaliza una partida NDJSON de Lichess.

    Devuelve ``None`` si la partida no es de ajedrez estándar, está abortada
    o no pertenece a la cuenta indicada.
    """
    if not isinstance(line, dict):
        return None
    if (line.get("variant") or "").strip().lower() != "standard":
        return None
    status = (line.get("status") or "").strip().lower()
    if status in ("aborted", "nostart", "started", "created"):
        return None

    game_id = line.get("id")
    if not game_id:
        return None

    players = line.get("players") or {}
    white = players.get("white") or {}
    black = players.get("black") or {}
    white_user = white.get("user") or {}
    black_user = black.get("user") or {}

    white_name = white_user.get("name") or "Anonymous"
    black_name = black_user.get("name") or "Anonymous"
    white_id = white_user.get("id") or white_user.get("name") or ""
    black_id = black_user.get("id") or black_user.get("name") or ""

    if _normalize_username_matches(white_id, account_username) or (
        _normalize_username_matches(white_name, account_username)
    ):
        user_color = "w"
    elif _normalize_username_matches(black_id, account_username) or (
        _normalize_username_matches(black_name, account_username)
    ):
        user_color = "b"
    else:
        return None

    result_raw = _raw_from_winner(line.get("winner"))
    played_at = _ms_to_datetime(line.get("createdAt"))
    if played_at is None:
        return None

    clock = line.get("clock") or {}
    initial = clock.get("initial") if clock else None
    time_control = ""
    if clock:
        time_control = f"{initial or 0}+{clock.get('increment', 0)}"

    speed = (line.get("speed") or "").strip().lower()
    if speed == "correspondence":
        time_class = TIME_CORRESPONDENCE
    elif initial is not None:
        # Regla uniforme por tiempo inicial (60 min rapid/classical) en todas
        # las plataformas.
        time_class = time_class_from_seconds(initial)
    else:
        time_class = LICHESS_SPEED_MAP.get(speed, TIME_OTHER)

    opening = line.get("opening") or {}
    moves_str = (line.get("moves") or "").strip()
    moves = moves_str.split() if moves_str else []

    return {
        "external_game_id": str(game_id),
        "played_at": played_at,
        "white_player": white_name[:150],
        "black_player": black_name[:150],
        "white_rating": white.get("rating"),
        "black_rating": black.get("rating"),
        "user_color": user_color,
        "result": result_from_perspective(result_raw, user_color),
        "result_raw": result_raw,
        "time_control": time_control[:50],
        "time_class": time_class,
        "eco": (opening.get("eco") or "")[:10],
        "opening_name": (opening.get("name") or "")[:255],
        "moves": moves,
        "plies": len(moves),
        "pgn": line.get("pgn") or "",
    }


# ---------------------------------------------------------------------------
# Chess.com
# ---------------------------------------------------------------------------

def _time_class_from_chesscom(time_control):
    raw = (time_control or "").strip().lower()
    if not raw:
        return TIME_OTHER
    if raw == "daily" or "/" in raw:
        return TIME_CORRESPONDENCE
    initial = raw.split("+")[0]
    try:
        seconds = int(float(initial))
    except (TypeError, ValueError):
        return TIME_OTHER
    return time_class_from_seconds(seconds)


def _parse_chesscom_datetime(headers):
    date_raw = headers.get("UTCDate") or headers.get("Date") or ""
    if not date_raw:
        return None
    date_part = date_raw.strip().replace(".", "-")
    time_raw = (headers.get("UTCTime") or "").strip()

    candidates = []
    if time_raw:
        candidates.append(f"{date_part} {time_raw}")
    candidates.append(date_part)

    formats = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d")
    for value in candidates:
        for fmt in formats:
            try:
                dt = datetime.strptime(value, fmt)
            except ValueError:
                continue
            return dt.replace(tzinfo=dt_timezone.utc)
    return None


def _chesscom_game_id(headers):
    link = (headers.get("Link") or headers.get("Site") or "").strip()
    if not link:
        return ""
    link = link.rstrip("/")
    return link.rsplit("/", 1)[-1]


def opening_name_from_eco_url(url):
    """
    Deriva un nombre legible desde el slug de ``[ECOUrl]`` de Chess.com.

    Ej.: ``.../openings/Polish-Opening-1...Nf6-2.Bb2-e6-3.a3`` ->
    ``"Polish Opening"``. Se corta antes de la secuencia de movimientos.
    """
    if not url:
        return ""
    slug = str(url).rstrip("/").rsplit("/", 1)[-1]
    if not slug:
        return ""
    name_part = re.split(r"-\d+\.|\.\.\.|\d+\.", slug, maxsplit=1)[0]
    cleaned = name_part.replace("_", " ").replace("-", " ").strip()
    return cleaned[:255]


def _normalize_chesscom_game(game, username):
    headers = game.headers
    variant = (headers.get("Variant") or "").strip().lower()
    if variant and variant not in ("standard", "normal"):
        return None

    white = headers.get("White") or "Anonymous"
    black = headers.get("Black") or "Anonymous"
    if _normalize_username_matches(white, username):
        user_color = "w"
    elif _normalize_username_matches(black, username):
        user_color = "b"
    else:
        return None

    game_id = _chesscom_game_id(headers)
    if not game_id:
        return None

    played_at = _parse_chesscom_datetime(headers)
    if played_at is None:
        return None

    result_raw = _normalize_raw_result(headers.get("Result"))
    moves = [move.uci() for move in game.mainline_moves()]

    opening_name = (headers.get("Opening") or "").strip()
    if not opening_name:
        opening_name = opening_name_from_eco_url(
            headers.get("ECOUrl") or ""
        )

    try:
        white_rating = int(headers.get("WhiteElo")) if headers.get("WhiteElo") else None
    except (TypeError, ValueError):
        white_rating = None
    try:
        black_rating = int(headers.get("BlackElo")) if headers.get("BlackElo") else None
    except (TypeError, ValueError):
        black_rating = None

    return {
        "external_game_id": str(game_id),
        "played_at": played_at,
        "white_player": white[:150],
        "black_player": black[:150],
        "white_rating": white_rating,
        "black_rating": black_rating,
        "user_color": user_color,
        "result": result_from_perspective(result_raw, user_color),
        "result_raw": result_raw,
        "time_control": (headers.get("TimeControl") or "")[:50],
        "time_class": _time_class_from_chesscom(headers.get("TimeControl")),
        "eco": (headers.get("ECO") or "")[:10],
        "opening_name": opening_name[:255],
        "moves": moves,
        "plies": len(moves),
        "pgn": str(game),
    }


def normalize_chesscom(pgn_text, account_username):
    """Normaliza todas las partidas de un PGN mensual de Chess.com."""
    if not pgn_text:
        return []

    results = []
    stream = io.StringIO(pgn_text)
    while True:
        try:
            game = chess.pgn.read_game(stream)
        except (ValueError, AssertionError):
            break
        if game is None:
            break
        row = _normalize_chesscom_game(game, account_username)
        if row is not None:
            results.append(row)
    return results
