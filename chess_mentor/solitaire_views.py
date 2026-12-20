"""
Vistas de Chess Solitaire.

Todas requieren sesión iniciada. El envío de jugadas es JSON, igual que el
resto de modos de entrenamiento.
"""

import json
import math
from urllib.parse import urlencode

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
)
from .solitaire_repository import SolitaireDB
from .solitaire_service import (
    SolitaireError,
    SolitaireUnavailable,
    START_PLY,
    abandon_session,
    build_history,
    build_page_context,
    get_active_session,
    process_guess,
    resolve_game,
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


# Partidas por página en el selector de partidas.
GAMES_PAGE_SIZE = 20


def _games_context(request, error=None):
    """Contexto de la página para elegir una partida concreta."""
    db = SolitaireDB()
    available = db.is_available()

    context = {
        "library_available": available,
        "games": [],
        "total": 0,
        "page": 1,
        "num_pages": 1,
        "has_previous": False,
        "has_next": False,
        "filters": {
            "q": "",
            "result": "",
            "year": "",
            "eco": "",
            "min_moves": "",
            "max_moves": "",
        },
        "query_base": "",
        "error": error,
    }

    if not available:
        return context

    filters = {
        "q": request.GET.get("q", "").strip(),
        "result": request.GET.get("result", "").strip(),
        "year": request.GET.get("year", "").strip(),
        "eco": request.GET.get("eco", "").strip(),
        "min_moves": request.GET.get("min_moves", "").strip(),
        "max_moves": request.GET.get("max_moves", "").strip(),
    }
    year = int(filters["year"]) if filters["year"].isdigit() else None
    min_moves = (
        int(filters["min_moves"]) if filters["min_moves"].isdigit() else None
    )
    max_moves = (
        int(filters["max_moves"]) if filters["max_moves"].isdigit() else None
    )

    try:
        requested_page = max(1, int(request.GET.get("page", 1)))
    except (TypeError, ValueError):
        requested_page = 1

    filter_kwargs = {
        "search": filters["q"] or None,
        "year": year,
        "result": filters["result"] or None,
        "eco": filters["eco"] or None,
        "min_moves": min_moves,
        "max_moves": max_moves,
    }

    games, total = db.list_games(
        **filter_kwargs,
        page=requested_page,
        page_size=GAMES_PAGE_SIZE,
    )

    num_pages = max(1, math.ceil(total / GAMES_PAGE_SIZE))

    # Si se pide una página fuera de rango, se recarga la última/primera.
    if requested_page > num_pages:
        requested_page = num_pages
        games, total = db.list_games(
            **filter_kwargs,
            page=requested_page,
            page_size=GAMES_PAGE_SIZE,
        )

    for game in games:
        game["moves"] = game["total_plies"] // 2

    query_base = urlencode(
        {key: value for key, value in filters.items() if value}
    )

    context.update(
        {
            "games": games,
            "total": total,
            "page": requested_page,
            "num_pages": num_pages,
            "has_previous": requested_page > 1,
            "has_next": requested_page < num_pages,
            "filters": filters,
            "query_base": query_base,
        }
    )
    return context


@login_required
def solitaire_start(request):
    """Página de inicio de Chess Solitaire."""
    return render(request, "solitaire_start.html", _start_context(request))


@login_required
def solitaire_games(request):
    """Listado de partidas para elegir una concreta."""
    return render(request, "solitaire_games.html", _games_context(request))


@login_required
@require_POST
def solitaire_new(request):
    """Crea una nueva sesión (aleatoria o de una partida concreta)."""
    existing = get_active_session(request.user)
    if existing:
        return redirect("solitaire_puzzle")

    raw_game_id = request.POST.get("game_id")
    game_id = None
    if raw_game_id:
        try:
            game_id = int(raw_game_id)
        except (TypeError, ValueError):
            game_id = None
            return render(
                request,
                "solitaire_games.html",
                _games_context(
                    request, error="La partida seleccionada no es válida."
                ),
            )

    try:
        start_session(request.user, game_id=game_id)
    except SolitaireUnavailable as exc:
        if game_id is not None:
            return render(
                request,
                "solitaire_games.html",
                _games_context(request, error=str(exc)),
            )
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

    raw_time = data.get("time_taken")
    try:
        time_taken = (
            max(0, int(float(raw_time))) if raw_time is not None else None
        )
    except (ValueError, TypeError):
        time_taken = None

    try:
        result = process_guess(
            session,
            data.get("position_id"),
            data.get("move_uci"),
            time_taken=time_taken,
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

    # Si aún no se jugó ninguna jugada, no se conserva el registro.
    if session.moves_made == 0:
        session.delete()
        return redirect("solitaire_start")

    abandon_session(session)
    return redirect("solitaire_results", session_id=session.id)


@login_required
@require_POST
def solitaire_delete(request):
    """Elimina la sesión activa (partida aún no terminada)."""
    session = get_active_session(request.user)
    if session:
        session.delete()
    return redirect("solitaire_start")


@login_required
def solitaire_results(request, session_id):
    """Resumen de una sesión: estadísticas y jugadas."""
    session = get_object_or_404(
        SolitaireSession, id=session_id, user=request.user
    )
    db = SolitaireDB()
    game = resolve_game(session, db)

    # Historial completo, recalculado contra el análisis vigente.
    if game is not None:
        positions = db.get_played_positions(
            game["id"], START_PLY, session.total_plies
        )
    else:
        positions = []
    attempts_by_ply = {
        attempt.ply: attempt for attempt in session.attempts.all()
    }
    rows = build_history(session, positions, attempts_by_ply, db)
    stats = session_stats(session, rows=rows, db=db)

    # Datos para el replayer: cada posición con su FEN y la jugada que la
    # alcanzó. Se serializa en el template con json_script.
    review_data = [
        {
            "ply": row["ply"],
            "fen": row["fen"],
            "san": row.get("user_san") or row["historical_san"],
            "classification": row.get("classification"),
            "label": row.get("classification_label"),
            "user_uci": row.get("user_move_uci"),
            "historical_uci": row.get("historical_move_uci"),
            "best_uci": row.get("best_move_uci"),
            "by_user": row["by_user"],
        }
        for row in rows
    ]

    classification_rows = [
        ("excellent", "Excelente", stats["counts"]["excellent"]),
        ("very_good", "Muy buena", stats["counts"]["very_good"]),
        ("good", "Buena", stats["counts"]["good"]),
        ("inaccuracy", "Imprecisión", stats["counts"]["inaccuracy"]),
        ("mistake", "Error", stats["counts"]["mistake"]),
        (BLUNDER_CODE, "Error grave", stats["counts"][BLUNDER_CODE]),
        (
            UNREGISTERED_CODE,
            "No recomendada",
            stats["counts"][UNREGISTERED_CODE],
        ),
    ]

    return render(
        request,
        "solitaire_results.html",
        {
            "session": session,
            "game": game,
            "stats": stats,
            "rows": rows,
            "review_data": review_data,
            "orientation": (
                "white" if session.user_color == "w" else "black"
            ),
            "classification_rows": classification_rows,
        },
    )
