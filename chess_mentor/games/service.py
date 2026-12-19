"""
Orquestación de la sincronización de partidas, deduplicación, retención y
agregados históricos mensuales.

La sincronización se hace por usuario y es idempotente: reprocesar las mismas
partidas no crea duplicados gracias a ``ImportedGameId`` y a la restricción
única de ``ChessGame``.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from ..models import (
    ChessGame,
    ExternalAccount,
    ImportedGameId,
    MonthlyOpeningStat,
    SyncRun,
)
from .importers import get_importer

logger = logging.getLogger(__name__)


def should_sync(account):
    """Indica si una cuenta está activa y ya toca volver a sincronizarla."""
    if not account.is_active:
        return False
    last_attempt = account.last_attempt_at or account.last_synced_at
    if last_attempt is None:
        return True
    hours = getattr(settings, "CHESS_GAMES_SYNC_INTERVAL_HOURS", 24)
    return timezone.now() - last_attempt >= timedelta(hours=hours)


def _claim_account(account):
    """
    Marca la cuenta como ``syncing`` de forma atómica.

    Devuelve ``True`` si este proceso la reclamó; ``False`` si ya estaba
    siendo sincronizada por otra ejecución.
    """
    updated = (
        ExternalAccount.objects
        .filter(pk=account.pk)
        .exclude(status=ExternalAccount.STATUS_SYNCING)
        .update(status=ExternalAccount.STATUS_SYNCING)
    )
    return updated == 1


def import_games(account, rows):
    """
    Inserta las partidas nuevas de una cuenta.

    Devuelve ``(imported_rows, duplicated_count)``. ``imported_rows`` son los
    diccionarios normalizados que se insertaron (para actualizar estadísticas);
    las partidas ya importadas se cuentan como duplicadas y no se reinsertan.
    """
    if not rows:
        return [], 0

    # Deduplicar dentro del propio lote por external_game_id.
    unique_rows = {}
    for row in rows:
        game_id = row.get("external_game_id")
        if not game_id:
            continue
        unique_rows[str(game_id)] = row

    ids = list(unique_rows.keys())
    existing = set(
        ImportedGameId.objects
        .filter(account=account, external_game_id__in=ids)
        .values_list("external_game_id", flat=True)
    )

    game_objects = []
    imported_ids = []
    imported_rows = []
    duplicated = 0

    for game_id in ids:
        row = unique_rows[game_id]
        if game_id in existing:
            duplicated += 1
            continue
        game_objects.append(ChessGame(
            user=account.user,
            account=account,
            source_platform=account.platform,
            external_game_id=game_id,
            played_at=row["played_at"],
            white_player=row["white_player"],
            black_player=row["black_player"],
            white_rating=row["white_rating"],
            black_rating=row["black_rating"],
            user_color=row["user_color"],
            result=row["result"],
            result_raw=row["result_raw"],
            time_control=row["time_control"],
            time_class=row["time_class"],
            eco=row["eco"],
            opening_name=row["opening_name"],
            moves=row["moves"],
            plies=row["plies"],
            pgn=row["pgn"],
        ))
        imported_ids.append(
            ImportedGameId(account=account, external_game_id=game_id)
        )
        imported_rows.append(row)

    if game_objects:
        with transaction.atomic():
            ChessGame.objects.bulk_create(game_objects, batch_size=200)
            ImportedGameId.objects.bulk_create(imported_ids, batch_size=500)

    return imported_rows, duplicated


def record_monthly_stats(user, rows):
    """
    Actualiza los agregados históricos mensuales de forma incremental.

    Por cada partida se acumulan cuatro filas: el color del usuario y
    ``all``, cada uno con el ritmo concreto de la partida y con ``""``
    (agregado de todos los ritmos). Se usa ``F()`` para incrementar sin leer
    y reescribir en Python.
    """
    if not rows:
        return

    aggregates = {}
    for row in rows:
        played_at = row["played_at"]
        period = played_at.date().replace(day=1)
        eco = row.get("eco") or ""
        opening_name = row.get("opening_name") or ""
        color = row["user_color"]
        result = row["result"]
        game_time_class = row.get("time_class") or ""
        time_classes = (
            ("", game_time_class) if game_time_class else ("",)
        )

        user_rating = (
            row["white_rating"] if color == "w" else row["black_rating"]
        )
        opp_rating = (
            row["black_rating"] if color == "w" else row["white_rating"]
        )

        for key_color in (color, "all"):
            for key_time_class in time_classes:
                key = (period, eco, key_color, key_time_class)
                agg = aggregates.get(key)
                if agg is None:
                    agg = {
                        "opening_name": opening_name,
                        "games": 0,
                        "wins": 0,
                        "draws": 0,
                        "losses": 0,
                        "user_rating_sum": 0,
                        "opponent_rating_sum": 0,
                    }
                    aggregates[key] = agg
                agg["games"] += 1
                if result == "win":
                    agg["wins"] += 1
                elif result == "draw":
                    agg["draws"] += 1
                elif result == "loss":
                    agg["losses"] += 1
                if user_rating:
                    agg["user_rating_sum"] += int(user_rating)
                if opp_rating:
                    agg["opponent_rating_sum"] += int(opp_rating)

    with transaction.atomic():
        for (period, eco, color, key_time_class), agg in aggregates.items():
            obj, created = MonthlyOpeningStat.objects.get_or_create(
                user=user,
                period=period,
                eco=eco,
                user_color=color,
                time_class=key_time_class,
                defaults={
                    "opening_name": agg["opening_name"],
                    "games": agg["games"],
                    "wins": agg["wins"],
                    "draws": agg["draws"],
                    "losses": agg["losses"],
                    "user_rating_sum": agg["user_rating_sum"],
                    "opponent_rating_sum": agg["opponent_rating_sum"],
                },
            )
            if not created:
                MonthlyOpeningStat.objects.filter(pk=obj.pk).update(
                    games=F("games") + agg["games"],
                    wins=F("wins") + agg["wins"],
                    draws=F("draws") + agg["draws"],
                    losses=F("losses") + agg["losses"],
                    user_rating_sum=F("user_rating_sum")
                    + agg["user_rating_sum"],
                    opponent_rating_sum=F("opponent_rating_sum")
                    + agg["opponent_rating_sum"],
                )


def apply_retention(user):
    """
    Aplica la política de retención al usuario y devuelve cuántas se borraron.

    - Elimina partidas con antigüedad mayor al límite (12 meses).
    - Entre las recientes, conserva como máximo las ``CHESS_GAMES_MAX_GAMES``
      más nuevas (límite conjunto entre todas las cuentas).
    - No borra ``ImportedGameId``, para no reimportar lo eliminado.
    """
    max_age_days = getattr(settings, "CHESS_GAMES_MAX_AGE_DAYS", 365)
    max_games = getattr(settings, "CHESS_GAMES_MAX_GAMES", 500)
    cutoff = timezone.now() - timedelta(days=max_age_days)

    old_games = ChessGame.objects.filter(user=user, played_at__lt=cutoff)
    deleted_old, _ = old_games.delete()

    recent = ChessGame.objects.filter(user=user, played_at__gte=cutoff)
    deleted_extra = 0
    if recent.count() > max_games:
        keep_ids = list(
            recent.order_by("-played_at", "-id")
            .values_list("id", flat=True)[:max_games]
        )
        extra = recent.exclude(id__in=keep_ids)
        deleted_extra, _ = extra.delete()

    return deleted_old + deleted_extra


def sync_user(user, force=False):
    """
    Sincroniza todas las cuentas activas de un usuario.

    Si ``force`` es ``False`` solo procesa cuentas cuyo intervalo ya venció.
    Devuelve un resumen con los contadores y el detalle por cuenta. Los
    errores de una cuenta no impiden procesar las demás.
    """
    summary = {
        "accounts_processed": 0,
        "games_imported": 0,
        "games_duplicated": 0,
        "games_deleted": 0,
        "errors": [],
        "accounts": [],
    }

    accounts = list(
        ExternalAccount.objects.filter(user=user, is_active=True)
    )
    eligible = [
        account for account in accounts
        if force or should_sync(account)
    ]
    if not eligible:
        return summary

    run = SyncRun.objects.create(
        user=user,
        status=SyncRun.STATUS_RUNNING,
    )

    for account in eligible:
        if not _claim_account(account):
            summary["accounts"].append({
                "account_id": account.id,
                "platform": account.platform,
                "username": account.username,
                "imported": 0,
                "duplicated": 0,
                "error": "",
                "skipped": "syncing",
            })
            continue

        imported_rows = []
        duplicated = 0
        try:
            importer = get_importer(account)
            rows, next_cursor = importer.fetch()

            with transaction.atomic():
                imported_rows, duplicated = import_games(account, rows)
                record_monthly_stats(user, imported_rows)

            account.cursor = next_cursor
            account.last_synced_at = timezone.now()
            account.last_attempt_at = timezone.now()
            account.last_error = ""
            account.status = ExternalAccount.STATUS_IDLE
            summary["accounts_processed"] += 1
            summary["games_imported"] += len(imported_rows)
            summary["games_duplicated"] += duplicated
        except Exception as exc:
            logger.exception("Error sincronizando la cuenta %s", account.pk)
            account.status = ExternalAccount.STATUS_ERROR
            account.last_attempt_at = timezone.now()
            account.last_error = str(exc)[:2000]
            summary["errors"].append(str(exc))
        finally:
            account.save(
                update_fields=[
                    "status",
                    "cursor",
                    "last_synced_at",
                    "last_attempt_at",
                    "last_error",
                    "updated_at",
                ]
            )

        summary["accounts"].append({
            "account_id": account.id,
            "platform": account.platform,
            "username": account.username,
            "imported": len(imported_rows),
            "duplicated": duplicated,
            "error": account.last_error
            if account.status == ExternalAccount.STATUS_ERROR
            else "",
        })

    summary["games_deleted"] = apply_retention(user)

    if summary["errors"] and summary["accounts_processed"] == 0:
        run_status = SyncRun.STATUS_FAILED
    elif summary["errors"]:
        run_status = SyncRun.STATUS_PARTIAL
    else:
        run_status = SyncRun.STATUS_SUCCESS

    run.status = run_status
    run.finished_at = timezone.now()
    run.accounts_processed = summary["accounts_processed"]
    run.games_imported = summary["games_imported"]
    run.games_duplicated = summary["games_duplicated"]
    run.games_deleted = summary["games_deleted"]
    run.summary = summary
    run.error = "; ".join(summary["errors"])[:2000]
    run.save()
    return summary


def ensure_synced(user):
    """
    Sincroniza el usuario si alguna cuenta está vencida.

    Se usa al abrir las páginas de Aperturas (sincronización lazy). Si ninguna
    cuenta necesita actualizarse, no hace ninguna petición ni crea ``SyncRun``.
    """
    accounts = list(
        ExternalAccount.objects.filter(user=user, is_active=True)
    )
    if not any(should_sync(account) for account in accounts):
        return None
    return sync_user(user, force=False)


def sync_all_users(force=False):
    """Sincroniza todos los usuarios con cuentas activas (uso admin/cron)."""
    User = get_user_model()
    totals = {
        "users": 0,
        "accounts_processed": 0,
        "games_imported": 0,
        "games_duplicated": 0,
        "games_deleted": 0,
        "errors": [],
    }
    user_ids = (
        ExternalAccount.objects.filter(is_active=True)
        .values_list("user_id", flat=True)
        .distinct()
    )
    for user in User.objects.filter(id__in=user_ids):
        summary = sync_user(user, force=force)
        totals["users"] += 1
        totals["accounts_processed"] += summary["accounts_processed"]
        totals["games_imported"] += summary["games_imported"]
        totals["games_duplicated"] += summary["games_duplicated"]
        totals["games_deleted"] += summary["games_deleted"]
        totals["errors"].extend(summary["errors"])
    return totals
