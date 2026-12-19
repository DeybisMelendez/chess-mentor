"""
Clientes HTTP para las APIs públicas de Lichess y Chess.com.

Cada importador descarga las partidas nuevas de una cuenta y las devuelve ya
normalizadas junto al siguiente cursor. Los reintentos (429/5xx) y los timeouts
se centralizan en ``_request_with_retries``.
"""

import json
import logging
import random
import time
from datetime import datetime, timezone as dt_timezone

import requests
from django.conf import settings

from .normalizer import normalize_chesscom, normalize_lichess

logger = logging.getLogger(__name__)

USER_AGENT = "ChessMentor/1.0"

# Lichess devuelve como máximo 200 partidas por petición.
LICHESS_MAX_GAMES = 200


class SourceError(Exception):
    """Error al consultar o descargar datos de una fuente externa."""


def _new_session():
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def _backoff(attempt):
    """Espera exponencial con jitter (segundos)."""
    return min((2 ** attempt) + random.uniform(0, 0.5), 30)


def _request_with_retries(
    session,
    method,
    url,
    *,
    timeout=None,
    retries=None,
    **kwargs,
):
    """
    Realiza una petición HTTP reintentando ante 429 y errores 5xx.

    Devuelve la ``Response`` para que el llamador decida qué hacer con los
    códigos 4xx (por ejemplo, 404). Lanza ``SourceError`` si se agotan los
    reintentos o hay un error de conexión persistente.
    """
    timeout = timeout or settings.CHESS_GAMES_HTTP_TIMEOUT
    retries = retries or settings.CHESS_GAMES_HTTP_RETRIES
    last_exception = None

    for attempt in range(retries):
        try:
            response = session.request(
                method, url, timeout=timeout, **kwargs
            )
        except requests.RequestException as exc:
            last_exception = exc
            if attempt == retries - 1:
                break
            time.sleep(_backoff(attempt))
            continue

        if response.status_code == 429:
            if attempt == retries - 1:
                raise SourceError(
                    "La fuente externa limitó las peticiones (HTTP 429)."
                )
            retry_after = response.headers.get("Retry-After")
            try:
                wait = float(retry_after)
            except (TypeError, ValueError):
                wait = _backoff(attempt)
            time.sleep(min(wait, 30))
            continue

        if 500 <= response.status_code < 600:
            if attempt == retries - 1:
                raise SourceError(
                    f"Error del servidor externo (HTTP {response.status_code})."
                )
            time.sleep(_backoff(attempt))
            continue

        return response

    if last_exception is not None:
        raise SourceError(
            f"No se pudo conectar con la fuente externa: {last_exception}"
        )
    raise SourceError("No se pudo completar la petición a la fuente externa.")


def check_account_exists(platform, username):
    """
    Comprueba si una cuenta existe en la plataforma indicada.

    Lanza ``SourceError`` si la API no responde correctamente (para no
    confundir un fallo de red con una cuenta inexistente).
    """
    username = (username or "").strip()
    if platform == "lichess":
        url = (
            f"{settings.CHESS_GAMES_LICHESS_BASE_URL}"
            f"/api/user/{username}"
        )
    elif platform == "chesscom":
        url = (
            f"{settings.CHESS_GAMES_CHESSCOM_BASE_URL}"
            f"/player/{username}"
        )
    else:
        return False

    session = _new_session()
    response = _request_with_retries(session, "GET", url)
    if response.status_code == 404:
        return False
    if response.status_code >= 400:
        raise SourceError(
            f"No se pudo validar la cuenta (HTTP {response.status_code})."
        )
    return True


class BaseImporter:
    """Interfaz común de los importadores por plataforma."""

    platform = None

    def __init__(self, account):
        self.account = account
        self.session = _new_session()

    def fetch(self):
        """
        Descarga las partidas nuevas de la cuenta.

        Devuelve ``(rows, next_cursor)``: lista de diccionarios normalizados y
        el cursor actualizado para la próxima sincronización.
        """
        raise NotImplementedError


class LichessImporter(BaseImporter):
    """Importa partidas de una cuenta de Lichess vía API NDJSON."""

    platform = "lichess"

    def fetch(self):
        cursor = dict(self.account.cursor or {})
        params = {
            "max": LICHESS_MAX_GAMES,
            "opening": "true",
            "moves": "true",
            "clocks": "true",
            "pgnInJson": "true",
            "sort": "dateDesc",
        }
        since = cursor.get("since")
        if since:
            try:
                params["since"] = int(since)
            except (TypeError, ValueError):
                pass

        url = (
            f"{settings.CHESS_GAMES_LICHESS_BASE_URL}"
            f"/api/games/user/{self.account.username}"
        )
        headers = {"Accept": "application/x-ndjson"}

        response = _request_with_retries(
            self.session,
            "GET",
            url,
            params=params,
            headers=headers,
            stream=True,
        )

        if response.status_code == 404:
            raise SourceError("La cuenta de Lichess no existe.")
        if response.status_code >= 400:
            raise SourceError(
                f"Error al descargar las partidas de Lichess "
                f"(HTTP {response.status_code})."
            )

        rows = []
        max_created = None
        try:
            for raw_line in response.iter_lines(decode_unicode=True):
                if not raw_line:
                    continue
                try:
                    data = json.loads(raw_line)
                except (ValueError, TypeError):
                    continue
                row = normalize_lichess(data, self.account.username)
                if row is None:
                    continue
                rows.append(row)
                created = data.get("createdAt")
                if created is not None:
                    try:
                        created = int(created)
                    except (TypeError, ValueError):
                        created = None
                    if created is not None:
                        max_created = (
                            created
                            if max_created is None
                            else max(max_created, created)
                        )
        finally:
            response.close()

        if max_created is not None:
            # El parámetro ``since`` de Lichess es inclusivo (devuelve
            # partidas con ``createdAt >= since``); sumar 1 ms evita volver a
            # descargar la partida del borde en cada sincronización.
            cursor["since"] = max_created + 1
        return rows, cursor


def _available_months(archives):
    """Convierte las URLs de archivo en tuplas ``(year, month, url)`` ordenadas."""
    result = []
    for url in archives or []:
        parts = str(url).rstrip("/").split("/")
        if len(parts) < 2:
            continue
        try:
            year = int(parts[-2])
            month = int(parts[-1])
        except (TypeError, ValueError):
            continue
        result.append((year, month, url))
    result.sort(key=lambda item: (item[0], item[1]))
    return result


def _shift_month(year, month, delta):
    total = (year * 12 + (month - 1)) + delta
    new_year, new_month = divmod(total, 12)
    return new_year, new_month + 1


def _months_to_fetch(available, last_month, today, lookback_months=12):
    """
    Selecciona los meses pendientes de descargar.

    - Si hay cursor ``last_month``, se reanuda desde ese mes (inclusive).
    - Si no, o si el cursor es más antiguo que la ventana de retención, se
      empieza en el mes correspondiente a hace ``lookback_months - 1`` meses.
    """
    min_earliest = _shift_month(
        today.year, today.month, -(lookback_months - 1)
    )
    earliest = min_earliest

    if last_month:
        try:
            parts = str(last_month).split("/")
            parsed = (int(parts[0]), int(parts[1]))
            if parsed > min_earliest:
                earliest = parsed
        except (ValueError, IndexError):
            earliest = min_earliest

    selected = []
    for year, month, url in available:
        if (year, month) < earliest:
            continue
        selected.append((year, month, url))
    return selected


class ChessComImporter(BaseImporter):
    """Importa partidas de una cuenta de Chess.com vía Published Data API."""

    platform = "chesscom"

    def fetch(self):
        cursor = dict(self.account.cursor or {})
        base = settings.CHESS_GAMES_CHESSCOM_BASE_URL
        username = self.account.username

        archives_url = f"{base}/player/{username}/games/archives"
        response = _request_with_retries(self.session, "GET", archives_url)
        if response.status_code == 404:
            raise SourceError("La cuenta de Chess.com no existe.")
        if response.status_code >= 400:
            raise SourceError(
                f"Error al consultar los archivos de Chess.com "
                f"(HTTP {response.status_code})."
            )
        try:
            archives = response.json().get("archives", [])
        except (ValueError, TypeError):
            raise SourceError("Respuesta inválida de Chess.com.")

        today = datetime.now(dt_timezone.utc).date()
        available = _available_months(archives)

        # Self-heal: si la cuenta todavía no tiene ningún ID importado, no
        # confiar en un ``last_month`` que pudo quedar adelantado por una
        # sincronización antigua; re-descargar toda la ventana de retención.
        last_month = cursor.get("last_month")
        if last_month and not self.account.imported_ids.exists():
            last_month = None

        months = _months_to_fetch(available, last_month, today)

        rows = []
        for _year, _month, url in months:
            # La URL del archivo mensual devuelve JSON; el PGN se obtiene
            # añadiendo el sufijo ``/pgn``.
            pgn_url = f"{url.rstrip('/')}/pgn"
            pgn_response = _request_with_retries(
                self.session, "GET", pgn_url
            )
            if pgn_response.status_code == 404:
                continue
            if pgn_response.status_code >= 400:
                raise SourceError(
                    f"Error al descargar un mes de Chess.com "
                    f"(HTTP {pgn_response.status_code})."
                )
            rows.extend(
                normalize_chesscom(pgn_response.text, username)
            )

        cursor["last_month"] = f"{today.year:04d}/{today.month:02d}"
        return rows, cursor


def get_importer(account):
    """Devuelve una instancia del importador según la plataforma de la cuenta."""
    if account.platform == "lichess":
        return LichessImporter(account)
    if account.platform == "chesscom":
        return ChessComImporter(account)
    raise SourceError(f"Plataforma no soportada: {account.platform}")
