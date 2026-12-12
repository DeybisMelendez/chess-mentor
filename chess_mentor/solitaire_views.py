"""
Vistas de Chess Solitaire.

Todas requieren sesión iniciada. El envío de jugadas es JSON, igual que el
resto de modos de entrenamiento.
"""

import json

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import SolitaireSession
from .solitaire_evaluation import (
    BLUNDER_CODE,
    UNREGISTERED_CODE,
    classification_label,
)
from .solitaire_repository import SolitaireDB
from .solitaire_service import (
    SolitaireError,
    SolitaireUnavailable,
    START_PLY,
    abandon_session,
    build_page_context,
    get_active_session,
    process_guess,
    session_stats,
    start_session,
)


def _start_context(request, error=None):
    """Contexto común de la página de inicio."""
    db = SolitaireDB()
    available = db.is_available()
    context = {
        "library_available": available,
        "total_games": db.count_games() if available else 0,
        "active_session": get_active_session(request.user),
        "recent_sessions": (
            SolitaireSession.objects
            .filter(user=request.user)
            .exclude(status=SolitaireSession.STATUS_ACTIVE)
            .order_by("-started_at")[:5]
        ),
        "error": error,
    }
    return context


@login_required
def solitaire_start(request):
    """Página de inicio de Chess Solitaire."""
    return render(request, "solitaire_start.html", _start_context(request))


@login_required
@require_POST
def solitaire_new(request):
    """Crea una nueva sesión (o retoma la activa)."""
    existing = get_active_session(request.user)
    if existing:
        return redirect("solitaire_puzzle")

    try:
        start_session(request.user)
    except SolitaireUnavailable as exc:
        return render(
            request,
            "solitaire_start.html",
            _start_context(request, error=str(exc)),
        )

    return redirect("solitaire_puzzle")


@login_required
def solitaire_puzzle(request):
    """Muestra el tablero de la sesión activa."""
    session = get_active_session(request.user)
    if not session:
        return redirect("solitaire_start")

    context = build_page_context(session)
    if context is None:
        # No hay posición para jugar: la partida terminó.
        session.status = SolitaireSession.STATUS_COMPLETED
        session.finished_at = timezone.now()
        session.result = session.result or "Completada"
        session.save(update_fields=["status", "finished_at", "result"])
        return redirect("solitaire_results", session_id=session.id)

    return render(request, "solitaire_puzzle.html", context)


@login_required
@require_POST
@transaction.atomic
def solitaire_submit(request):
    """Valida y clasifica la jugada del usuario."""
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse(
            {"status": "error", "message": "Cuerpo JSON inválido"},
            status=400,
        )

    session = (
        SolitaireSession.objects
        .select_for_update()
        .filter(
            user=request.user,
            status=SolitaireSession.STATUS_ACTIVE,
        )
        .order_by("-started_at")
        .first()
    )

    if not session:
        return JsonResponse(
            {"status": "error", "message": "No hay sesión activa"},
            status=400,
        )

    try:
        result = process_guess(
            session,
            data.get("position_id"),
            data.get("move_uci"),
        )
    except SolitaireError as exc:
        return JsonResponse(
            {"status": "error", "message": str(exc)},
            status=400,
        )

    return JsonResponse(
        {
            "status": "ok",
            "result": result,
            "session_status": {
                "status": session.status,
                "finished": session.status != SolitaireSession.STATUS_ACTIVE,
                "moves_made": session.moves_made,
                "current_ply": session.current_ply,
            },
            "results_url": f"/solitaire/results/{session.id}/",
        }
    )


@login_required
@require_POST
def solitaire_abandon(request):
    """Abandona la sesión activa y muestra sus resultados parciales."""
    session = get_active_session(request.user)
    if not session:
        return redirect("solitaire_start")

    abandon_session(session)
    return redirect("solitaire_results", session_id=session.id)


@login_required
def solitaire_results(request, session_id):
    """Resumen de una sesión: estadísticas y jugadas."""
    session = get_object_or_404(
        SolitaireSession, id=session_id, user=request.user
    )
    db = SolitaireDB()
    game = db.get_game(session.game_id)
    stats = session_stats(session)

    # Histórico de jugadas del GM para comparar en la tabla.
    positions = db.get_played_positions(
        session.game_id, START_PLY, session.total_plies
    )
    historical_by_ply = {
        row["ply"]: row["historical_move_san"] for row in positions
    }

    rows = [
        {
            "ply": attempt.ply,
            "user_san": attempt.move_san,
            "historical_san": historical_by_ply.get(attempt.ply, ""),
            "cpl": attempt.cpl,
            "classification_label": classification_label(
                attempt.classification
            ),
            "is_historical": attempt.is_historical,
            "is_acceptable": attempt.is_acceptable,
        }
        for attempt in stats["attempts"]
    ]

    classification_rows = [
        ("Excelente", stats["counts"]["excellent"]),
        ("Muy buena", stats["counts"]["very_good"]),
        ("Buena", stats["counts"]["good"]),
        ("Imprecisión", stats["counts"]["inaccuracy"]),
        ("Error", stats["counts"]["mistake"]),
        ("Error grave", stats["counts"][BLUNDER_CODE]),
        ("No recomendada", stats["counts"][UNREGISTERED_CODE]),
    ]

    return render(
        request,
        "solitaire_results.html",
        {
            "session": session,
            "game": game,
            "stats": stats,
            "rows": rows,
            "classification_rows": classification_rows,
        },
    )
