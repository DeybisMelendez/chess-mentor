"""
Lógica de entrenamiento de Chess Solitaire.

Orquesta la sesión: elegir partida y color, validar jugadas contra la base
preparada, clasificarlas y avanzar por la línea histórica de la partida.

El servidor NO ejecuta Stockfish: solo consulta ``solitaire_games.sqlite3``.
"""

import random

import chess
from django.utils import timezone

from .models import SolitaireAttempt, SolitaireSession
from .solitaire_evaluation import (
    ACCEPTABLE_CPL,
    BLUNDER_CODE,
    UNREGISTERED_CODE,
    classification_label,
    classify,
    estimate_unregistered_cpl,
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


def _create_session_from_game(user, game, db, rng=random):
    """
    Crea una sesión a partir de una partida concreta.

    Elige el color del ganador (o aleatorio en tablas) y deja la sesión en el
    primer ply del usuario (16 si juega blancas, 17 si juega negras).

    Devuelve ``None`` si la partida no permite un estado inicial válido.
    """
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
        user_color=color,
        status=SolitaireSession.STATUS_ACTIVE,
        current_ply=start_ply,
        total_plies=game["total_plies"],
    )


def start_session(user, game_id=None, rng=random):
    """
    Crea una nueva sesión.

    Si ``game_id`` se indica, entrena esa partida concreta; si no, elige una
    partida al azar (comportamiento por defecto). En ambos casos el color se
    asigna automáticamente con ``select_color``.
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

        session = _create_session_from_game(user, game, db, rng)
        if session is None:
            raise SolitaireUnavailable(
                "La partida seleccionada no es válida para entrenar."
            )
        return session

    for _ in range(MAX_START_ATTEMPTS):
        game = db.get_random_game()
        if not game:
            break

        session = _create_session_from_game(user, game, db, rng)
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


def build_history(session, positions, attempts_by_ply):
    """
    Construye las filas del historial con las tres jugadas y sus
    evaluaciones (desde la perspectiva del usuario).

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
            "side_to_move": side,
            "by_user": side == user_color,
            "historical_san": row["historical_move_san"],
            "historical_eval": _eval_text(
                row["historical_evaluation"], sign
            ),
            "best_san": _safe_san(row["fen"], row["best_move_uci"]),
            "best_eval": _eval_text(row["evaluation_before"], sign),
        }

        attempt = attempts_by_ply.get(row["ply"])
        if attempt is not None:
            item["user_san"] = attempt.move_san
            item["user_eval"] = _eval_text(attempt.user_evaluation, 1)
            item["classification"] = attempt.classification
            item["classification_label"] = classification_label(
                attempt.classification
            )
            item["cpl"] = attempt.cpl
            item["is_historical"] = attempt.is_historical
            item["is_acceptable"] = attempt.is_acceptable
            item["is_best"] = attempt.move_uci == row["best_move_uci"]
            item["is_better_than_gm"] = (
                attempt.user_evaluation is not None
                and row["historical_evaluation"] is not None
                and attempt.user_evaluation > row["historical_evaluation"]
            )
            item["is_estimated"] = (
                attempt.cpl is not None
                and attempt.user_evaluation is None
                and not attempt.is_historical
            )
            item["mate_note"] = mate_note(
                row["evaluation_before"], attempt.user_evaluation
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
    game = db.get_game(session.game_id)
    position = db.get_position(session.game_id, session.current_ply)

    if position is None or game is None:
        return None

    played = db.get_played_positions(
        session.game_id, START_PLY, session.current_ply - 1
    )
    attempts_by_ply = {
        attempt.ply: attempt for attempt in session.attempts.all()
    }

    history = build_history(session, played, attempts_by_ply)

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
        "moves_made": session.moves_made,
    }


def process_guess(session, position_id, move_uci):
    """
    Valida y clasifica la jugada del usuario, y avanza por la línea histórica.

    Devuelve un diccionario con el resultado del intento y los movimientos a
    revelar (jugada histórica y respuesta del rival).
    """
    db = SolitaireDB()

    if session.status != SolitaireSession.STATUS_ACTIVE:
        raise SolitaireError("La sesión no está activa.")

    try:
        position_id = int(position_id)
    except (TypeError, ValueError):
        raise SolitaireError("Posición inválida.")

    position = db.get_position_by_id(position_id)
    if position is None:
        raise SolitaireError("La posición no existe.")

    if position["game_id"] != session.game_id:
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
    acceptable = {
        row["move_uci"]: row
        for row in db.get_acceptable_moves(position["id"])
    }

    is_historical = move_uci == historical_uci
    is_estimated = False

    if move_uci in acceptable:
        cpl = acceptable[move_uci]["cpl"]
        user_evaluation = acceptable[move_uci]["evaluation"]
    elif is_historical:
        cpl = position["historical_cpl"]
        user_evaluation = position["historical_evaluation"]
    else:
        # Fuera del top-10: se estima a partir de la peor jugada analizada.
        worst_cpl = max(
            (
                row["cpl"]
                for row in acceptable.values()
                if row["cpl"] is not None
            ),
            default=None,
        )
        estimated = estimate_unregistered_cpl(worst_cpl)
        if estimated is None:
            cpl = None
            user_evaluation = None
        else:
            cpl = estimated
            user_evaluation = None
            is_estimated = True

    # "Aceptable" = dentro del umbral de calidad (no solo estar en el top-10).
    is_acceptable = cpl is not None and cpl <= ACCEPTABLE_CPL

    code, label = classify(cpl)

    SolitaireAttempt.objects.create(
        session=session,
        position_id=position["id"],
        ply=position["ply"],
        move_uci=move_uci,
        move_san=move_san,
        cpl=cpl,
        user_evaluation=user_evaluation,
        classification=code,
        is_historical=is_historical,
        is_acceptable=is_acceptable,
    )

    # --- Revelado y avance por la línea histórica ---
    reveal = [
        {
            "ply": position["ply"],
            "uci": historical_uci,
            "san": position["historical_move_san"],
            "kind": "player",
        }
    ]

    new_ply = session.current_ply + 1
    if new_ply < session.total_plies:
        opponent = db.get_position(session.game_id, new_ply)
        if opponent is not None:
            reveal.append(
                {
                    "ply": opponent["ply"],
                    "uci": opponent["historical_move_uci"],
                    "san": opponent["historical_move_san"],
                    "kind": "opponent",
                }
            )
            new_ply += 1

    next_position = (
        db.get_position(session.game_id, new_ply)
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

    return {
        "ply": position["ply"],
        "classification": code,
        "classification_label": label,
        "cpl": cpl,
        "is_historical": is_historical,
        "is_acceptable": is_acceptable,
        "is_estimated": is_estimated,
        "is_best": move_uci == position["best_move_uci"],
        "is_better_than_gm": (
            user_evaluation is not None
            and position["historical_evaluation"] is not None
            and user_evaluation > position["historical_evaluation"]
        ),
        "user_move_san": move_san,
        "historical_move_san": position["historical_move_san"],
        "historical_move_uci": historical_uci,
        "best_move_san": _safe_san(position["fen"], position["best_move_uci"]),
        "best_move_uci": position["best_move_uci"],
        "user_evaluation": user_evaluation,
        "historical_evaluation": position["historical_evaluation"],
        "best_evaluation": position["evaluation_before"],
        "user_evaluation_text": format_evaluation(user_evaluation),
        "historical_evaluation_text": format_evaluation(
            position["historical_evaluation"]
        ),
        "best_evaluation_text": format_evaluation(
            position["evaluation_before"]
        ),
        "mate_note": mate_note(
            position["evaluation_before"], user_evaluation
        ),
        "reveal": reveal,
        "finished": finished,
        "next_fen": next_position["fen"] if next_position else None,
        "next_position_id": next_position["id"] if next_position else None,
        "next_ply": new_ply if not finished else None,
    }


def session_stats(session):
    """
    Estadísticas de una sesión a partir de sus intentos.
    """
    attempts = list(session.attempts.all())
    total = len(attempts)

    counts = {
        "excellent": 0,
        "very_good": 0,
        "good": 0,
        "inaccuracy": 0,
        "mistake": 0,
        BLUNDER_CODE: 0,
        UNREGISTERED_CODE: 0,
    }
    for attempt in attempts:
        counts[attempt.classification] = counts.get(
            attempt.classification, 0
        ) + 1

    acceptable = sum(1 for attempt in attempts if attempt.is_acceptable)
    historical = sum(1 for attempt in attempts if attempt.is_historical)
    cpls = [attempt.cpl for attempt in attempts if attempt.cpl is not None]
    avg_cpl = round(sum(cpls) / len(cpls), 1) if cpls else None

    return {
        "attempts": attempts,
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
        "blunder_label": "Error grave",
    }
