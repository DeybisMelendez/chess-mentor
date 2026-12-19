"""
Vistas de cuentas externas, sincronización, reporte de aperturas y Opening
Explorer.

Todas requieren sesión iniciada y filtran por ``request.user``. La
sincronización es por usuario: perezosa al abrir Aperturas (si alguna cuenta
está vencida) y manual mediante el botón "Sincronizar ahora".
"""

import logging
import re
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .games import report
from .games.importers import SourceError, check_account_exists
from .games.service import ensure_synced, sync_user
from .models import ChessGame, ExternalAccount, SyncRun

logger = logging.getLogger(__name__)

USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{2,50}$")

FILTER_KEYS = (
    "color",
    "platform",
    "time_class",
    "date_from",
    "date_to",
    "opp_rating_min",
    "opp_rating_max",
    "eco",
    "opening",
    "min_games",
    "sort",
)


def _lazy_sync(request):
    """
    Sincroniza al usuario si alguna cuenta está vencida.

    Nunca rompe la página: ``sync_user`` ya aísla los errores por cuenta y
    aquí se captura cualquier fallo inesperado.
    """
    try:
        summary = ensure_synced(request.user)
    except Exception:
        logger.exception("Error en la sincronización perezosa")
        return None
    if summary and summary.get("games_imported"):
        messages.success(
            request,
            f"Se importaron {summary['games_imported']} partida(s) nueva(s).",
        )
    return summary


def _parse_moves(raw):
    """Convierte ``moves`` (UCI separadas por comas) en una lista."""
    if not raw:
        return []
    parts = [part.strip() for part in str(raw).split(",") if part.strip()]
    return parts[:60]


def _query_base(filters, exclude=()):
    """Construye una query string con los filtros activos (sin vacíos)."""
    exclude = set(exclude)
    data = {}
    for key in FILTER_KEYS:
        if key in exclude:
            continue
        value = filters.get(key)
        if value in (None, "", 0):
            continue
        if hasattr(value, "isoformat"):
            value = value.isoformat()
        data[key] = value
    return urlencode(data)


def _eco_options(user):
    """Aperturas distintas (ECO) del usuario para los selectores de filtro."""
    mapping = {}
    for row in report.opening_options(user):
        mapping.setdefault(row["eco"], row["opening_name"])
    return [
        {"eco": eco, "name": name}
        for eco, name in sorted(mapping.items())
    ]


# ---------------------------------------------------------------------------
# Cuentas externas y sincronización
# ---------------------------------------------------------------------------

@login_required
def accounts_list(request):
    context = {
        "accounts": request.user.external_accounts.all(),
        "platform_choices": ExternalAccount.PLATFORM_CHOICES,
        "last_runs": SyncRun.objects.filter(user=request.user)[:5],
    }
    return render(request, "games/accounts.html", context)


@login_required
@require_POST
def account_add(request):
    platform = (request.POST.get("platform") or "").strip().lower()
    username = (request.POST.get("username") or "").strip()

    if platform not in ("lichess", "chesscom"):
        messages.error(request, "Plataforma no válida.")
        return redirect("accounts_list")

    if not USERNAME_RE.match(username):
        messages.error(
            request,
            "Nombre de usuario inválido. Usa solo letras, números, guiones "
            "o guion bajo (2 a 50 caracteres).",
        )
        return redirect("accounts_list")

    normalized = username.lower()
    if request.user.external_accounts.filter(
        platform=platform, username=normalized
    ).exists():
        messages.info(request, "Esa cuenta ya está vinculada.")
        return redirect("accounts_list")

    try:
        exists = check_account_exists(platform, username)
    except SourceError as exc:
        messages.error(request, f"No se pudo validar la cuenta: {exc}")
        return redirect("accounts_list")

    if not exists:
        messages.error(
            request, "La cuenta no existe en esa plataforma."
        )
        return redirect("accounts_list")

    ExternalAccount.objects.create(
        user=request.user,
        platform=platform,
        username=normalized,
    )
    messages.success(request, "Cuenta vinculada correctamente.")
    return redirect("accounts_list")


@login_required
@require_POST
def account_toggle(request, account_id):
    account = get_object_or_404(
        ExternalAccount, id=account_id, user=request.user
    )
    account.is_active = not account.is_active
    account.save(update_fields=["is_active", "updated_at"])
    if account.is_active:
        messages.success(request, "Sincronización activada.")
    else:
        messages.success(request, "Sincronización desactivada.")
    return redirect("accounts_list")


@login_required
@require_POST
def account_delete(request, account_id):
    account = get_object_or_404(
        ExternalAccount, id=account_id, user=request.user
    )
    ChessGame.objects.filter(user=request.user, account=account).delete()
    account.delete()
    messages.success(request, "Cuenta eliminada.")
    return redirect("accounts_list")


@login_required
@require_POST
def sync_now(request):
    try:
        summary = sync_user(request.user, force=True)
    except Exception:
        logger.exception("Error en la sincronización manual")
        messages.error(request, "No se pudo completar la sincronización.")
        return redirect("accounts_list")

    if summary["accounts_processed"] == 0 and summary["errors"]:
        messages.error(
            request, f"No se pudo sincronizar: {summary['errors'][0]}"
        )
    else:
        message = (
            "Sincronización completada: "
            f"{summary['games_imported']} importadas, "
            f"{summary['games_duplicated']} duplicadas, "
            f"{summary['games_deleted']} eliminadas."
        )
        details = []
        for item in summary.get("accounts", []):
            if item.get("skipped"):
                continue
            platform = item.get("platform", "")
            if platform == "chesscom":
                label = "Chess.com"
            elif platform == "lichess":
                label = "Lichess"
            else:
                label = platform.title()
            if item.get("error"):
                details.append(f"{label}: error")
            else:
                details.append(
                    f"{label}: {item.get('imported', 0)} importadas, "
                    f"{item.get('duplicated', 0)} duplicadas"
                )
        if details:
            message += " (" + " · ".join(details) + ")"
        messages.success(request, message)
    return redirect("accounts_list")


# ---------------------------------------------------------------------------
# Dashboard y reporte de aperturas
# ---------------------------------------------------------------------------

@login_required
def opening_dashboard(request):
    _lazy_sync(request)
    filters = report.parse_filters(request.GET)
    thresholds = report.get_thresholds()
    data = report.dashboard_data(request.user, filters, thresholds)
    has_active_filters, filters_label = report.filters_summary(filters)
    diagnosis = data["diagnosis"]
    diagnosis_sections = [
        (
            "Aperturas fuertes",
            "Resultados consistentemente por encima de lo esperado.",
            diagnosis["strong_openings"],
        ),
        (
            "Aperturas problemáticas",
            "Resultados por debajo de lo esperado con evidencia suficiente.",
            diagnosis["problematic_openings"],
        ),
        (
            "Variantes prometedoras",
            "Continuaciones propias con buenos resultados.",
            diagnosis["promising_variants"],
        ),
        (
            "Variantes problemáticas",
            "Continuaciones propias con dificultades repetidas.",
            diagnosis["problem_variants"],
        ),
        (
            "Respuestas difíciles",
            "Movimientos del rival que te generan peores resultados.",
            diagnosis["hard_responses"],
        ),
        (
            "Variantes poco exploradas",
            "Posiciones frecuentes con poca variedad de continuaciones.",
            diagnosis["underexplored"],
        ),
    ]

    context = {}
    context.update(data)
    context.update({
        "filters": filters,
        "thresholds": thresholds,
        "eco_options": _eco_options(request.user),
        "has_accounts": request.user.external_accounts.exists(),
        "query_base": _query_base(filters),
        "query_base_no_sort": _query_base(filters, exclude=("sort",)),
        "diagnosis_sections": diagnosis_sections,
        "has_active_filters": has_active_filters,
        "filters_label": filters_label,
    })
    return render(request, "games/opening_dashboard.html", context)


@login_required
def opening_report(request, eco):
    _lazy_sync(request)
    filters = report.parse_filters(request.GET)
    thresholds = report.get_thresholds()
    opening_name = (request.GET.get("opening") or "").strip()
    moves = _parse_moves(request.GET.get("moves"))
    try:
        page = max(1, int(request.GET.get("page", 1)))
    except (TypeError, ValueError):
        page = 1

    data = report.opening_report_data(
        request.user,
        eco,
        opening_name,
        filters,
        thresholds,
        moves_uci=moves,
        page=page,
    )

    report_filters = dict(data["filters"])
    report_filters.pop("opening_exact", None)
    if opening_name:
        report_filters["opening"] = opening_name

    moves_uci = data["moves_uci"]
    previous_moves = ",".join(moves_uci[:-1]) if moves_uci else ""
    has_active_filters, filters_label = report.filters_summary(report_filters)

    context = {}
    context.update(data)
    context.update({
        "filters": report_filters,
        "thresholds": thresholds,
        "eco_options": _eco_options(request.user),
        "has_accounts": request.user.external_accounts.exists(),
        "query_base": _query_base(report_filters),
        "previous_moves_param": previous_moves,
        "has_active_filters": has_active_filters,
        "filters_label": filters_label,
    })
    return render(request, "games/opening_report.html", context)


# ---------------------------------------------------------------------------
# Opening Explorer
# ---------------------------------------------------------------------------

@login_required
def opening_explorer(request):
    _lazy_sync(request)
    filters = report.parse_filters(request.GET)
    has_active_filters, filters_label = report.filters_summary(filters)
    context = {
        "filters": filters,
        "eco_options": _eco_options(request.user),
        "has_accounts": request.user.external_accounts.exists(),
        "has_active_filters": has_active_filters,
        "filters_label": filters_label,
    }
    return render(request, "games/opening_explorer.html", context)


@login_required
def opening_explorer_node(request):
    filters = report.parse_filters(request.GET)
    thresholds = report.get_thresholds()
    moves = _parse_moves(request.GET.get("moves"))
    try:
        page = max(1, int(request.GET.get("page", 1)))
    except (TypeError, ValueError):
        page = 1

    try:
        data = report.explorer_node_data(
            request.user,
            moves,
            filters,
            thresholds,
            page=page,
        )
    except ValueError as exc:
        return JsonResponse(
            {"status": "error", "message": str(exc)}, status=400
        )

    payload = {"status": "ok"}
    payload.update(data)
    return JsonResponse(payload)
