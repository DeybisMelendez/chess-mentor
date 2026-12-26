"""
Vistas de las salas de entrenamiento en vivo (multijugador).

El anfitrión crea/cierra salas y retira jugadores; los jugadores se unen con
un código y juegan en su sesión de Solitaire normal. El visor es público (por
``viewer_token``) y muestra la posición del jugador más atrasado.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .group_service import (
    GroupError,
    close_group,
    create_group,
    get_viewer_state,
    join_group,
    remove_participant,
)
from .models import GroupSession, SolitaireSession
from .solitaire_repository import SolitaireDB
from .solitaire_service import SolitaireUnavailable
from .solitaire_views import games_context


def _start_context(request, error=None):
    """Contexto de la página del anfitrión/jugador."""
    available = SolitaireDB().is_available()

    hosted = list(
        GroupSession.objects
        .filter(host=request.user)
        .order_by("-created_at")
    )
    for group in hosted:
        group.viewer_url = request.build_absolute_uri(
            reverse("group_session_viewer", args=[group.viewer_token])
        )
        participants = list(
            group.participants.select_related("user", "solitaire_session")
        )
        group.participant_list = participants
        group.player_count = len(participants)

        host_participant = next(
            (p for p in participants if p.user_id == request.user.id),
            None,
        )
        group.host_can_continue = (
            host_participant is not None
            and host_participant.solitaire_session is not None
            and host_participant.solitaire_session.status
            == SolitaireSession.STATUS_ACTIVE
        )

    participations = list(
        GroupSession.objects
        .filter(participants__user=request.user)
        .exclude(host=request.user)
        .order_by("-created_at")
    )

    return {
        "library_available": available,
        "hosted": hosted,
        "participations": participations,
        "error": error,
    }


@login_required
def group_session_start(request):
    """Panel de salas: crear, unirse y listar las salas del usuario."""
    return render(request, "group_session_start.html", _start_context(request))


@login_required
def group_session_games(request):
    """Navegador de partidas para crear una sala (igual que Solitaire)."""
    return render(
        request, "group_session_games.html", games_context(request)
    )


@login_required
@require_POST
def group_session_create(request):
    """Crea una sala (partida aleatoria por defecto, o una concreta)."""
    raw_game_id = request.POST.get("game_id", "").strip()
    game_id = None
    if raw_game_id:
        try:
            game_id = int(raw_game_id)
        except (TypeError, ValueError):
            return render(
                request,
                "group_session_start.html",
                _start_context(
                    request, error="La partida seleccionada no es válida."
                ),
            )

    try:
        group = create_group(request.user, game_id=game_id)
    except (GroupError, SolitaireUnavailable) as exc:
        return render(
            request,
            "group_session_start.html",
            _start_context(request, error=str(exc)),
        )

    messages.success(
        request,
        f"Sala creada con el código {group.code}. "
        f"Comparte el código para que se unan los jugadores o pulsa "
        f"«Jugar en esta sala» para participar tú mismo.",
    )
    return redirect("group_session_start")


@login_required
@require_POST
def group_session_join(request):
    """Une al usuario a una sala y redirige a su partida de Solitaire."""
    code = request.POST.get("code", "")
    try:
        join_group(request.user, code)
    except (GroupError, SolitaireUnavailable) as exc:
        return render(
            request,
            "group_session_start.html",
            _start_context(request, error=str(exc)),
        )

    return redirect("solitaire_puzzle")


@login_required
@require_POST
def group_session_remove(request, code, participant_id):
    """El anfitrión retira a un jugador de la sala."""
    try:
        remove_participant(request.user, code, participant_id)
    except GroupError as exc:
        messages.error(request, str(exc))
    return redirect("group_session_start")


@login_required
@require_POST
def group_session_close(request, code):
    """El anfitrión cierra la sala."""
    try:
        close_group(request.user, code)
    except GroupError as exc:
        messages.error(request, str(exc))
    return redirect("group_session_start")


def _get_group_by_token(token):
    group = (
        GroupSession.objects
        .filter(viewer_token=token)
        .first()
    )
    if group is None:
        raise Http404("Sala no encontrada.")
    return group


def group_session_viewer(request, token):
    """Visor público (pantalla grande) de una sala. Sin login."""
    group = _get_group_by_token(token)
    state = get_viewer_state(group)
    positions = state["positions"]
    response = render(
        request,
        "group_session_viewer.html",
        {
            "state": state,
            "live_fen": positions[-1]["fen"] if positions else "",
            "state_url": reverse(
                "group_session_viewer_state", args=[group.viewer_token]
            ),
        },
    )
    response["Cache-Control"] = "no-store"
    return response


def group_session_viewer_state(request, token):
    """Estado JSON del visor, para el polling en vivo. Sin login."""
    group = _get_group_by_token(token)
    state = get_viewer_state(group)
    response = JsonResponse({"status": "ok", **state})
    response["Cache-Control"] = "no-store"
    return response
