"""
Lógica de salas de entrenamiento en vivo (multijugador) sobre Chess Solitaire.

Una sala agrupa a varios jugadores que entrenan la **misma** partida y el
mismo color, cada uno a su ritmo. El visor (público, por ``viewer_token``)
muestra la posición del jugador **más atrasado** (la "frontera segura") para
no revelar jugadas futuras a nadie.

Reutiliza la lógica de ``solitaire_service`` (``start_session``,
``session_stats``, ``_opening_positions``) sin tocar el flujo de juego
individual: el jugador juega exactamente igual que en Chess Solitaire normal.
"""

import secrets

from django.db import transaction
from django.utils import timezone

from .models import GroupParticipant, GroupSession, SolitaireSession
from .solitaire_repository import SolitaireDB
from .solitaire_service import (
    MAX_START_ATTEMPTS,
    START_PLY,
    SolitaireUnavailable,
    _opening_positions,
    get_active_session,
    select_color,
    session_stats,
    start_session,
)

# Alfabeto sin caracteres confundibles (0/O, 1/I/L) para el código de unión.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6

# Tamaño del token público del visor (no adivinable).
VIEWER_TOKEN_BYTES = 32


class GroupError(Exception):
    """Error de sala: código inválido, sala terminada, partida activa, etc."""


def _generate_code():
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def _generate_viewer_token():
    return secrets.token_urlsafe(VIEWER_TOKEN_BYTES)


def resolve_group_game(group, db=None):
    """
    Resuelve la partida de una sala de forma estable.

    Busca por ``game_fingerprint`` (no cambia al regenerar la base) y, si no
    aparece, cae al ``game_id`` guardado. Devuelve ``None`` si no existe.
    """
    db = db or SolitaireDB()
    fingerprint = (group.game_fingerprint or "").strip()
    if fingerprint:
        game = db.get_game_by_fingerprint(fingerprint)
        if game is not None:
            return game
    return db.get_game(group.game_id)


def _is_playable(game, db, color):
    """Indica si una partida permite un estado inicial válido para el color."""
    start_ply = START_PLY if color == "w" else START_PLY + 1
    if start_ply >= game["total_plies"]:
        return False
    position = db.get_position(game["id"], start_ply)
    return position is not None and position["side_to_move"] == color


def create_group(host, game_id=None):
    """
    Crea una sala de entrenamiento en vivo.

    ``game_id`` indica una partida concreta; si se omite se elige una al azar
    (con reintentos para evitar estados iniciales inválidos). El color se fija
    una sola vez para toda la sala.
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
            raise GroupError("La partida seleccionada no existe.")
        color = select_color(game["result"])
        if not _is_playable(game, db, color):
            raise GroupError("La partida seleccionada no es válida para entrenar.")
    else:
        game = None
        color = None
        for _ in range(MAX_START_ATTEMPTS):
            candidate = db.get_random_game()
            if not candidate:
                break
            candidate_color = select_color(candidate["result"])
            if _is_playable(candidate, db, candidate_color):
                game = candidate
                color = candidate_color
                break
        if game is None:
            raise GroupError("No hay partidas disponibles para iniciar una sala.")

    return GroupSession.objects.create(
        host=host,
        code=_generate_code(),
        viewer_token=_generate_viewer_token(),
        game_id=game["id"],
        game_fingerprint=game.get("fingerprint", ""),
        user_color=color,
    )


def join_group(user, code):
    """
    Une a un usuario a una sala y crea su sesión individual.

    Es idempotente: si el usuario ya es participante, devuelve su participación
    sin duplicar. Rechaza si el usuario ya tiene una partida de Solitaire
    activa (debe terminarla o abandonarla antes).
    """
    code = (code or "").strip().upper()
    group = GroupSession.objects.filter(code=code).first()
    if group is None:
        raise GroupError("No existe una sala con ese código.")
    if group.status == GroupSession.STATUS_FINISHED:
        raise GroupError("La sala ya terminó.")

    # Idempotente: si ya es participante, devolver su participación aunque su
    # sesión esté activa (no debe chocar con el chequeo de sesión activa).
    participant = (
        GroupParticipant.objects
        .select_related("solitaire_session")
        .filter(group_session=group, user=user)
        .first()
    )
    if participant is not None:
        return participant

    existing = get_active_session(user)
    if existing is not None:
        raise GroupError(
            "Ya tienes una partida de Solitaire activa. Termínala o "
            "abandónala antes de unirte a una sala."
        )

    with transaction.atomic():
        participant = GroupParticipant.objects.filter(
            group_session=group, user=user
        ).first()
        if participant is not None:
            return participant

        session = start_session(
            user, game_id=group.game_id, color=group.user_color
        )

        participant = GroupParticipant.objects.create(
            group_session=group,
            user=user,
            solitaire_session=session,
        )

        if group.status == GroupSession.STATUS_WAITING:
            group.status = GroupSession.STATUS_LIVE
            group.started_at = timezone.now()
            group.save(update_fields=["status", "started_at"])

        return participant


def _get_participant(group, participant_id, host):
    participant = (
        GroupParticipant.objects
        .select_related("solitaire_session")
        .filter(group_session=group, id=participant_id)
        .first()
    )
    if participant is None:
        raise GroupError("El jugador no está en esta sala.")
    if participant.user_id == host.id:
        raise GroupError("No puedes retirarte a ti mismo de la sala.")
    return participant


def remove_participant(host, code, participant_id):
    """
    El anfitrión retira a un jugador de la sala.

    Si su sesión sigue activa se marca abandonada (para que no quede
    bloqueada) y se borra la participación, de modo que la frontera segura
    del visor se recalcula sin ese jugador.
    """
    group = GroupSession.objects.filter(code=code, host=host).first()
    if group is None:
        raise GroupError("Sala no encontrada.")

    participant = _get_participant(group, participant_id, host)

    session = participant.solitaire_session
    if session is not None and session.status == SolitaireSession.STATUS_ACTIVE:
        session.status = SolitaireSession.STATUS_ABANDONED
        session.finished_at = timezone.now()
        session.result = session.result or "Abandonada"
        session.save(update_fields=["status", "finished_at", "result"])

    participant.delete()


def close_group(host, code):
    """El anfitrión cierra la sala."""
    group = GroupSession.objects.filter(code=code, host=host).first()
    if group is None:
        raise GroupError("Sala no encontrada.")
    if group.status != GroupSession.STATUS_FINISHED:
        group.status = GroupSession.STATUS_FINISHED
        group.finished_at = timezone.now()
        group.save(update_fields=["status", "finished_at"])


def _participant_status(session):
    """Etiqueta y código de estado de un participante según su sesión."""
    if session is None:
        return "waiting", "Esperando"
    if session.status == SolitaireSession.STATUS_ACTIVE:
        return "playing", "Jugando"
    if session.status == SolitaireSession.STATUS_COMPLETED:
        return "finished", "Terminada"
    return "abandoned", "Abandonó"


def get_viewer_state(group):
    """
    Estado completo del visor de una sala.

    Devuelve la metadatos de la partida, la "frontera segura" (ply del jugador
    más atrasado), las posiciones navegables (apertura + jugadas hasta esa
    frontera) y el leaderboard por participante.
    """
    db = SolitaireDB()
    game = resolve_group_game(group, db)

    participants = list(
        group.participants.select_related("solitaire_session", "user")
    )

    active_plies = [
        participant.solitaire_session.current_ply
        for participant in participants
        if participant.solitaire_session_id is not None
        and participant.solitaire_session.status == SolitaireSession.STATUS_ACTIVE
    ]
    if active_plies:
        # Frontera segura: el jugador activo más atrasado.
        min_ply = min(active_plies)
    else:
        all_plies = [
            participant.solitaire_session.current_ply
            for participant in participants
            if participant.solitaire_session_id is not None
        ]
        if all_plies:
            # Todos terminaron/abandonaron: mostrar el punto más avanzado.
            min_ply = max(all_plies)
        else:
            min_ply = START_PLY

    positions = []
    if game is not None:
        for position in _opening_positions(game.get("pgn", "")):
            positions.append(
                {
                    "ply": position["ply"],
                    "fen": position["fen"],
                    "san": position["historical_san"],
                    "uci": position["historical_uci"],
                }
            )
        for row in db.get_played_positions(game["id"], START_PLY, min_ply):
            positions.append(
                {
                    "ply": row["ply"],
                    "fen": row["fen"],
                    "san": row["historical_move_san"],
                    "uci": row["historical_move_uci"],
                }
            )

    leaderboard = []
    for participant in participants:
        session = participant.solitaire_session
        status_code, status_label = _participant_status(session)

        entry = {
            "username": participant.user.username,
            "status": status_code,
            "status_label": status_label,
            "current_ply": session.current_ply if session is not None else None,
        }

        if session is not None:
            stats = session_stats(session)
            entry.update(
                {
                    "moves_made": session.moves_made,
                    "accuracy": stats["accuracy"],
                    "avg_cpl": stats["avg_cpl"],
                    "acceptable_pct": stats["acceptable_pct"],
                    "historical_pct": stats["historical_pct"],
                    "avg_time": stats["avg_time"],
                    "counts": stats["counts"],
                }
            )
        else:
            entry.update(
                {
                    "moves_made": 0,
                    "accuracy": None,
                    "avg_cpl": None,
                    "acceptable_pct": 0,
                    "historical_pct": 0,
                    "avg_time": None,
                    "counts": {},
                }
            )

        leaderboard.append(entry)

    # Orden: precisión descendente, con los que no tienen precisión al final.
    leaderboard.sort(
        key=lambda item: (
            item["accuracy"] is not None,
            item["accuracy"] or 0,
        ),
        reverse=True,
    )

    return {
        "group_status": group.status,
        "group_status_label": group.get_status_display(),
        "code": group.code,
        "game": (
            {
                "white_player": game["white_player"],
                "black_player": game["black_player"],
                "event": game.get("event", ""),
                "year": game.get("year"),
                "result": game["result"],
                "total_plies": game["total_plies"],
            }
            if game is not None
            else None
        ),
        "orientation": "white" if group.user_color == "w" else "black",
        "min_ply": min_ply,
        "positions": positions,
        "participants": leaderboard,
    }
