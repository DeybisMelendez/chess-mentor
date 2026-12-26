"""
Lógica de entrenamiento de Chess Solitaire.

Orquesta la sesión: elegir partida y color, validar jugadas contra la base
preparada, clasificarlas y avanzar por la línea histórica de la partida.

El servidor NO ejecuta Stockfish: solo consulta ``solitaire_games.sqlite3``.
"""

import io
import math
import random

import chess
import chess.pgn
from django.utils import timezone

from .models import SolitaireAttempt, SolitaireSession
from .solitaire_evaluation import (
    BLUNDER_CODE,
    UNREGISTERED_CODE,
    classify,
    evaluate_move,
    format_evaluation,
    mate_note,
)
from .solitaire_repository import SolitaireDB

# Ply desde el que empieza el entrenamiento (8 jugadas completas).
START_PLY = 16

# Reintentos al elegir una partida para evitar estados iniciales inválidos.
MAX_START_ATTEMPTS = 10


class SolitaireUnavailable(Exception):
    """La biblioteca de partidas no está preparada o no hay partidas."""


class SolitaireError(Exception):
    """Jugada o estado de sesión inválido."""


def side_to_move(ply):
    """Color que mueve en un ply (0 = blancas)."""
    return "w" if ply % 2 == 0 else "b"


def select_color(result, rng=random):
    """
    Color del usuario según el resultado: el ganador; en tablas, aleatorio.
    """
    if result == "1-0":
        return "w"
    if result == "0-1":
        return "b"
    return rng.choice(("w", "b"))


def get_active_session(user):
    return (
        SolitaireSession.objects
        .filter(user=user, status=SolitaireSession.STATUS_ACTIVE)
        .order_by("-started_at")
        .first()
    )


def resolve_game(session, db=None):
    """
    Resuelve la partida de la sesión de forma estable.

    Busca por ``game_fingerprint`` (que no cambia al regenerar o re-analizar
    la base) y, si no la encuentra, cae al ``game_id`` guardado para las
    sesiones antiguas. Devuelve ``None`` si la partida ya no existe.
    """
    db = db or SolitaireDB()
    fingerprint = (session.game_fingerprint or "").strip()
    if fingerprint:
        game = db.get_game_by_fingerprint(fingerprint)
        if game is not None:
            return game
    return db.get_game(session.game_id)


def _create_session_from_game(user, game, db, rng=random, color=None):
    """
    Crea una sesión a partir de una partida concreta.

    Elige el color del ganador (o aleatorio en tablas) a menos que ``color``
    venga indicado (p. ej. fijado por una sala). Deja la sesión en el primer
    ply del usuario (16 si juega blancas, 17 si juega negras).

    Devuelve ``None`` si la partida no permite un estado inicial válido.
    """
    if color not in ("w", "b"):
        color = select_color(game["result"], rng)
    start_ply = START_PLY if color == "w" else START_PLY + 1

    if start_ply >= game["total_plies"]:
        return None

    position = db.get_position(game["id"], start_ply)
    if position is None or position["side_to_move"] != color:
        return None

    return SolitaireSession.objects.create(
        user=user,
        game_id=game["id"],
        game_fingerprint=game.get("fingerprint", ""),
        user_color=color,
        status=SolitaireSession.STATUS_ACTIVE,
        current_ply=start_ply,
        total_plies=game["total_plies"],
    )


def start_session(user, game_id=None, rng=random, color=None):
    """
    Crea una nueva sesión.

    Si ``game_id`` se indica, entrena esa partida concreta; si no, elige una
    partida al azar (comportamiento por defecto). El color se asigna
    automáticamente con ``select_color`` salvo que ``color`` venga indicado
    (p. ej. fijado por una sala de entrenamiento en vivo).
    """
    db = SolitaireDB()
    if not db.is_available():
        raise SolitaireUnavailable(
            "La biblioteca de Chess Solitaire no está preparada. Ejecuta "
            "prepare_solitaire_games."
        )

    if game_id is not None:
        game = db.get_game(game_id)
        if game is None:
            raise SolitaireUnavailable("La partida seleccionada no existe.")

        session = _create_session_from_game(user, game, db, rng, color)
        if session is None:
            raise SolitaireUnavailable(
                "La partida seleccionada no es válida para entrenar."
            )
        return session

    for _ in range(MAX_START_ATTEMPTS):
        game = db.get_random_game()
        if not game:
            break

        session = _create_session_from_game(user, game, db, rng, color)
        if session is not None:
            return session

    raise SolitaireUnavailable(
        "No hay partidas disponibles para iniciar una sesión."
    )


def abandon_session(session):
    """Marca la sesión como abandonada."""
    session.status = SolitaireSession.STATUS_ABANDONED
    session.finished_at = timezone.now()
    session.result = session.result or "Abandonada"
    session.save(update_fields=["status", "finished_at", "result"])


def _safe_san(fen, uci):
    """SAN de una jugada UCI en una posición FEN (o la propia UCI si falla)."""
    if not uci:
        return ""
    try:
        board = chess.Board(fen)
        return board.san(chess.Move.from_uci(uci))
    except (ValueError, AssertionError):
        return uci


def _eval_text(cp, sign=1):
    """Formatea una evaluación aplicando un signo de perspectiva."""
    if cp is None:
        return "—"
    return format_evaluation(cp * sign)


def _opening_san(pgn_text, max_plies=START_PLY):
    """
    Secuencia SAN de las jugadas previas al inicio del entrenamiento.

    Da contexto de cómo se llegó a la posición inicial (apertura).
    """
    if not pgn_text:
        return ""
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
    except (ValueError, AssertionError):
        return ""
    if game is None:
        return ""

    moves = []
    for index, move in enumerate(game.mainline_moves()):
        if index >= max_plies:
            break
        moves.append(move)
    if not moves:
        return ""
    try:
        return game.board().variation_san(moves)
    except (ValueError, AssertionError):
        return ""


def _opening_positions(pgn_text, max_plies=START_PLY):
    """
    Posiciones de la apertura (plies 0..max_plies-1) para navegarlas.

    Cada entrada es la posición *antes* de la jugada de ese ply, más la
    jugada histórica que se jugó. Permite recorrer los movimientos iniciales
    en el tablero.
    """
    if not pgn_text:
        return []
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
    except (ValueError, AssertionError):
        return []
    if game is None:
        return []

    board = game.board()
    positions = []
    for index, move in enumerate(game.mainline_moves()):
        if index >= max_plies:
            break
        try:
            san = board.san(move)
        except (ValueError, AssertionError):
            break
        positions.append(
            {
                "ply": index,
                "fen": board.fen(),
                "historical_uci": move.uci(),
                "historical_san": san,
            }
        )
        board.push(move)
    return positions


# Frases de calidad para la narración (compartidas por GM y usuario).
_QUALITY_PHRASES = {
    "excellent": "una jugada excelente",
    "very_good": "una jugada muy buena",
    "good": "una buena jugada",
    "inaccuracy": "una imprecisión",
    "mistake": "un error",
    "blunder": "un grave error",
    UNREGISTERED_CODE: "una jugada no recomendada por el motor",
}


def _move_label(ply, san, color):
    """Etiqueta de una jugada: ``19. Nxf6`` (blancas) o ``19... gxf6``."""
    number = ply // 2 + 1
    if color == "w":
        return f"{number}. {san}"
    return f"{number}... {san}"


def _quality_phrase(cpl, estimated=False):
    """Frase natural de calidad de una jugada a partir de su CPL."""
    if cpl == 0:
        phrase = "la mejor jugada del motor"
    else:
        code, _label = classify(cpl)
        phrase = _QUALITY_PHRASES.get(code, "una jugada")
    if estimated:
        phrase = f"{phrase} (estimado)"
    return phrase


def build_narration(
    game, user_color, gm_position, rival_position, user_move=None
):
    """
    Frase natural del último intercambio: tu jugada (opcional), la histórica
    del GM y la respuesta del rival. Devuelve ``""`` si falta la jugada del GM
    o la del rival (p. ej. en la apertura o en la última jugada).
    """
    if gm_position is None or rival_position is None:
        return ""

    gm_name = (
        game["white_player"] if user_color == "w" else game["black_player"]
    )
    rival_name = (
        game["black_player"] if user_color == "w" else game["white_player"]
    )
    rival_color = "b" if user_color == "w" else "w"

    gm_label = _move_label(
        gm_position["ply"], gm_position["historical_move_san"], user_color
    )
    rival_label = _move_label(
        rival_position["ply"], rival_position["historical_move_san"],
        rival_color,
    )
    gm_quality = _quality_phrase(gm_position["historical_cpl"])

    sentences = []
    if user_move and user_move.get("san"):
        if user_move.get("is_historical"):
            sentences.append(
                f"Coincidiste con {gm_name}: {gm_label}, {gm_quality}."
            )
        else:
            user_label = _move_label(
                gm_position["ply"], user_move["san"], user_color
            )
            user_quality = _quality_phrase(
                user_move.get("cpl"), user_move.get("is_estimated")
            )
            sentences.append(f"Jugaste {user_label}, {user_quality}.")
            sentences.append(f"{gm_name} jugó {gm_label}, {gm_quality}.")
    else:
        sentences.append(f"{gm_name} jugó {gm_label}, {gm_quality}.")

    sentences.append(f"{rival_name} respondió {rival_label}.")

    return " ".join(sentences)


def accuracy_from_cpl(cpl):
    """
    Precisión (0–100) estimada a partir del CPL de una jugada.

    Curva suave: CPL 0 → 100, 25 → 81, 50 → 66, 100 → 43, 300 → 8.
    Devuelve ``None`` si no hay CPL.
    """
    if cpl is None:
        return None
    value = 100.0 * math.exp(-float(cpl) / 120.0)
    return max(0.0, min(100.0, value))


def build_history(session, positions, attempts_by_ply, db):
    """
    Construye las filas del historial con las tres jugadas y sus
    evaluaciones (desde la perspectiva del usuario).

    Solo se guarda la jugada del usuario; la clasificación, el CPL y las
    comparaciones se recalculan aquí contra el análisis vigente de la base.

    Para el turno del usuario se muestran su jugada, la histórica y la mejor
    del motor con sus evaluaciones. Para el turno del rival, su jugada
    histórica (y su evaluación si la partida se analizó completa).
    """
    user_color = session.user_color
    history = []

    for row in positions:
        side = row["side_to_move"]
        sign = 1 if side == user_color else -1

        item = {
            "ply": row["ply"],
            "fen": row["fen"],
            "side_to_move": side,
            "by_user": side == user_color,
            "historical_san": row["historical_move_san"],
            "historical_move_uci": row["historical_move_uci"],
            "historical_eval": _eval_text(
                row["historical_evaluation"], sign
            ),
            "best_san": _safe_san(row["fen"], row["best_move_uci"]),
            "best_eval": _eval_text(row["evaluation_before"], sign),
            "best_move_uci": row["best_move_uci"],
        }

        attempt = attempts_by_ply.get(row["ply"])
        if attempt is not None:
            acceptable = db.get_acceptable_moves(row["id"])
            item["user_move_uci"] = attempt.move_uci
            item["time_taken"] = attempt.time_taken
            evaluation = evaluate_move(row, acceptable, attempt.move_uci)
            item["user_san"] = _safe_san(row["fen"], attempt.move_uci)
            item["user_eval"] = _eval_text(
                evaluation["user_evaluation"], 1
            )
            item["classification"] = evaluation["classification"]
            item["classification_label"] = evaluation["classification_label"]
            item["cpl"] = evaluation["cpl"]
            item["is_historical"] = evaluation["is_historical"]
            item["is_acceptable"] = evaluation["is_acceptable"]
            item["is_best"] = attempt.move_uci == row["best_move_uci"]
            item["is_better_than_gm"] = (
                evaluation["user_evaluation"] is not None
                and row["historical_evaluation"] is not None
                and evaluation["user_evaluation"]
                > row["historical_evaluation"]
            )
            item["is_estimated"] = evaluation["is_estimated"]
            item["mate_note"] = mate_note(
                row["evaluation_before"], evaluation["user_evaluation"]
            )

        history.append(item)

    return history


def build_page_context(session, db=None):
    """
    Contexto para la página del tablero.

    Solo expone movimientos ya jugados (hasta ``current_ply - 1``); nunca
    revela posiciones futuras.
    """
    db = db or SolitaireDB()
    game = resolve_game(session, db)
    if game is None:
        return None

    position = db.get_position(game["id"], session.current_ply)
    if position is None:
        return None

    played = db.get_played_positions(
        game["id"], START_PLY, session.current_ply - 1
    )
    attempts_by_ply = {
        attempt.ply: attempt for attempt in session.attempts.all()
    }

    history = build_history(session, played, attempts_by_ply, db)

    gm_ply = session.current_ply - 2
    rival_ply = session.current_ply - 1
    gm_position = next(
        (row for row in played if row["ply"] == gm_ply), None
    )
    rival_position = next(
        (row for row in played if row["ply"] == rival_ply), None
    )

    user_move = None
    user_history = next(
        (
            row for row in history
            if row["ply"] == gm_ply and row.get("by_user")
        ),
        None,
    )
    if user_history and user_history.get("user_san"):
        user_move = {
            "san": user_history["user_san"],
            "cpl": user_history.get("cpl"),
            "is_historical": user_history.get("is_historical", False),
            "is_estimated": user_history.get("is_estimated", False),
        }

    narration = build_narration(
        game, session.user_color, gm_position, rival_position, user_move
    )

    return {
        "session": session,
        "game": game,
        "position": position,
        "fen": position["fen"],
        "ply": session.current_ply,
        "move_number": session.current_ply // 2 + 1,
        "orientation": "white" if session.user_color == "w" else "black",
        "user_color": session.user_color,
        "user_color_label": (
            "Blancas" if session.user_color == "w" else "Negras"
        ),
        "history": history,
        "total_plies": session.total_plies,
        "total_move_number": session.total_plies // 2,
        "opening_san": _opening_san(game.get("pgn", "")),
        "opening_positions": _opening_positions(game.get("pgn", "")),
        "moves_made": session.moves_made,
        "narration": narration,
    }


def process_guess(session, position_id, move_uci, time_taken=None):
    """
    Valida y clasifica la jugada del usuario, y avanza por la línea histórica.

    ``time_taken`` es el tiempo (en segundos) que tardó el usuario en elegir
    la jugada; se guarda junto al intento.

    Devuelve un diccionario con el resultado del intento y los movimientos a
    revelar (jugada histórica y respuesta del rival).
    """
    db = SolitaireDB()

    if session.status != SolitaireSession.STATUS_ACTIVE:
        raise SolitaireError("La sesión no está activa.")

    game = resolve_game(session, db)
    if game is None:
        raise SolitaireError("La partida ya no está disponible.")
    game_id = game["id"]

    try:
        position_id = int(position_id)
    except (TypeError, ValueError):
        raise SolitaireError("Posición inválida.")

    position = db.get_position_by_id(position_id)
    if position is None:
        raise SolitaireError("La posición no existe.")

    if position["game_id"] != game_id:
        raise SolitaireError("La posición no pertenece a la sesión.")

    if position["ply"] != session.current_ply:
        raise SolitaireError("La posición no corresponde al turno actual.")

    if position["side_to_move"] != session.user_color:
        raise SolitaireError("No es el turno del usuario.")

    board = chess.Board(position["fen"])
    try:
        move = chess.Move.from_uci(move_uci)
    except (ValueError, AttributeError):
        raise SolitaireError("Jugada inválida.")

    if move not in board.legal_moves:
        raise SolitaireError("Jugada ilegal.")

    move_san = board.san(move)

    historical_uci = position["historical_move_uci"]
    acceptable = db.get_acceptable_moves(position["id"])
    evaluation = evaluate_move(position, acceptable, move_uci)

    acceptable_by_uci = {item["move_uci"]: item for item in acceptable}
    user_pv = acceptable_by_uci.get(move_uci, {}).get("pv", "")
    best_pv = acceptable_by_uci.get(
        position["best_move_uci"], {}
    ).get("pv", "")

    # Solo se persiste la jugada (y su tiempo); el resto se recalcula al ver
    # la sesión.
    SolitaireAttempt.objects.create(
        session=session,
        ply=position["ply"],
        move_uci=move_uci,
        time_taken=time_taken,
    )

    # --- Revelado y avance por la línea histórica ---
    reveal = [
        {
            "ply": position["ply"],
            "fen": position["fen"],
            "uci": historical_uci,
            "san": position["historical_move_san"],
            "kind": "player",
        }
    ]

    opponent = None
    new_ply = session.current_ply + 1
    if new_ply < session.total_plies:
        opponent = db.get_position(game_id, new_ply)
        if opponent is not None:
            reveal.append(
                {
                    "ply": opponent["ply"],
                    "fen": opponent["fen"],
                    "uci": opponent["historical_move_uci"],
                    "san": opponent["historical_move_san"],
                    "kind": "opponent",
                }
            )
            new_ply += 1

    next_position = (
        db.get_position(game_id, new_ply)
        if new_ply < session.total_plies
        else None
    )
    finished = next_position is None

    session.moves_made += 1
    session.current_ply = new_ply
    update_fields = ["moves_made", "current_ply"]

    if finished:
        session.status = SolitaireSession.STATUS_COMPLETED
        session.finished_at = timezone.now()
        session.result = session.result or "Completada"
        update_fields += ["status", "finished_at", "result"]

    session.save(update_fields=update_fields)

    user_move = {
        "san": move_san,
        "cpl": evaluation["cpl"],
        "is_historical": evaluation["is_historical"],
        "is_estimated": evaluation["is_estimated"],
    }
    narration = build_narration(
        game, session.user_color, position, opponent, user_move
    )

    return {
        "ply": position["ply"],
        "classification": evaluation["classification"],
        "classification_label": evaluation["classification_label"],
        "cpl": evaluation["cpl"],
        "is_historical": evaluation["is_historical"],
        "is_acceptable": evaluation["is_acceptable"],
        "is_estimated": evaluation["is_estimated"],
        "is_best": move_uci == position["best_move_uci"],
        "is_better_than_gm": (
            evaluation["user_evaluation"] is not None
            and position["historical_evaluation"] is not None
            and evaluation["user_evaluation"]
            > position["historical_evaluation"]
        ),
        "user_move_san": move_san,
        "historical_move_san": position["historical_move_san"],
        "historical_move_uci": historical_uci,
        "best_move_san": _safe_san(position["fen"], position["best_move_uci"]),
        "best_move_uci": position["best_move_uci"],
        "user_evaluation": evaluation["user_evaluation"],
        "historical_evaluation": position["historical_evaluation"],
        "best_evaluation": position["evaluation_before"],
        "user_evaluation_text": format_evaluation(
            evaluation["user_evaluation"]
        ),
        "historical_evaluation_text": format_evaluation(
            position["historical_evaluation"]
        ),
        "best_evaluation_text": format_evaluation(
            position["evaluation_before"]
        ),
        "mate_note": mate_note(
            position["evaluation_before"], evaluation["user_evaluation"]
        ),
        "user_pv": user_pv,
        "best_pv": best_pv,
        "reveal": reveal,
        "finished": finished,
        "next_fen": next_position["fen"] if next_position else None,
        "next_position_id": next_position["id"] if next_position else None,
        "next_ply": new_ply if not finished else None,
        "narration": narration,
    }


def session_stats(session, rows=None, db=None):
    """
    Estadísticas de una sesión, recalculadas contra el análisis vigente.

    Si no se pasan ``rows`` (salida de ``build_history``), se construyen al
    vuelo a partir de la partida resuelta y los intentos guardados.
    """
    if rows is None:
        db = db or SolitaireDB()
        game = resolve_game(session, db)
        positions = (
            db.get_played_positions(
                game["id"], START_PLY, session.total_plies
            )
            if game is not None
            else []
        )
        attempts_by_ply = {
            attempt.ply: attempt for attempt in session.attempts.all()
        }
        rows = build_history(session, positions, attempts_by_ply, db)

    by_user = [
        row
        for row in rows
        if row.get("by_user") and row.get("classification")
    ]
    total = len(by_user)

    counts = {
        "excellent": 0,
        "very_good": 0,
        "good": 0,
        "inaccuracy": 0,
        "mistake": 0,
        BLUNDER_CODE: 0,
        UNREGISTERED_CODE: 0,
    }
    for row in by_user:
        code = row["classification"]
        counts[code] = counts.get(code, 0) + 1

    acceptable = sum(1 for row in by_user if row["is_acceptable"])
    historical = sum(1 for row in by_user if row["is_historical"])
    cpls = [row["cpl"] for row in by_user if row["cpl"] is not None]
    avg_cpl = round(sum(cpls) / len(cpls), 1) if cpls else None
    accuracies = [
        accuracy_from_cpl(row["cpl"])
        for row in by_user
        if row["cpl"] is not None
    ]
    accuracy = (
        round(sum(accuracies) / len(accuracies), 1) if accuracies else None
    )
    times = [
        row["time_taken"]
        for row in by_user
        if row.get("time_taken") is not None
    ]
    avg_time = round(sum(times) / len(times), 1) if times else None

    return {
        "total": total,
        "counts": counts,
        "acceptable": acceptable,
        "acceptable_pct": (
            round(acceptable / total * 100, 1) if total else 0
        ),
        "historical": historical,
        "historical_pct": (
            round(historical / total * 100, 1) if total else 0
        ),
        "avg_cpl": avg_cpl,
        "accuracy": accuracy,
        "avg_time": avg_time,
        "blunder_label": "Error grave",
    }
