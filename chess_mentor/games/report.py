"""
Servicios de consulta y estadísticas agregadas para aperturas.

Aquí viven los filtros de partidas, los agregados por apertura/color/ritmo,
el dashboard "Mi rendimiento en aperturas", el diagnóstico automático y el
acceso al nodo del explorador. Las vistas HTTP quedan finas.
"""

from datetime import date

from django.conf import settings
from django.db.models import Avg, Case, Count, F, IntegerField, Max, Min, Q, Sum, When

from ..models import ChessGame, MonthlyOpeningStat
from .normalizer import time_class_label
from .opening import build_tree, replay_position, serialize_node
from .stats import (
    DEFAULT_EVIDENCE,
    VERDICT_INSUFFICIENT,
    VERDICT_PROBLEMATIC,
    VERDICT_STRONG,
    aggregate_metrics,
    continuation_verdict,
    evidence_level,
    performance_rating,
    score,
)

VALID_COLORS = ("w", "b")
VALID_PLATFORMS = ("lichess", "chesscom", "pgn")
VALID_TIME_CLASSES = (
    "bullet",
    "blitz",
    "rapid",
    "classical",
    "correspondence",
    "other",
)

# Número de aperturas que se muestran en el "Repertorio de aperturas".
REPERTOIRE_LIMIT = 10


# ---------------------------------------------------------------------------
# Filtros
# ---------------------------------------------------------------------------

def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, TypeError):
        return None


def _parse_int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _parse_color(value):
    """
    Color de partidas.

    ``None`` (parámetro ausente) → blancas por defecto; ``"w"``/``"b"`` se
    conservan; ``""`` (la opción "Ambos") o cualquier valor inválido → "Ambos"
    (cadena vacía). Distingue "ausente" de "vacío" para que la opción "Ambos"
    siga siendo seleccionable.
    """
    if value is None:
        return "w"
    value = str(value).strip().lower()
    if value in VALID_COLORS:
        return value
    return ""


def parse_filters(params):
    """Normaliza los parámetros de filtrado recibidos por la vista."""
    color = _parse_color(params.get("color"))
    platform = (params.get("platform") or "").strip().lower()
    if platform not in VALID_PLATFORMS:
        platform = ""

    time_class = (params.get("time_class") or "").strip().lower()
    if time_class not in VALID_TIME_CLASSES:
        time_class = ""

    min_games = _parse_int(params.get("min_games"))
    if min_games is None or min_games < 0:
        min_games = 0

    sort = (params.get("sort") or "").strip().lower()
    if sort not in ("score_desc", "score_asc", "games_desc", "losses_desc"):
        sort = "games_desc"

    return {
        "color": color,
        "platform": platform,
        "time_class": time_class,
        "date_from": _parse_date(params.get("date_from")),
        "date_to": _parse_date(params.get("date_to")),
        "opp_rating_min": _parse_int(params.get("opp_rating_min")),
        "opp_rating_max": _parse_int(params.get("opp_rating_max")),
        "eco": (params.get("eco") or "").strip().upper(),
        "opening": (params.get("opening") or "").strip(),
        "opening_exact": (params.get("opening_exact") or "").strip(),
        "min_games": min_games,
        "sort": sort,
    }


# Valores por defecto de los filtros, usados para detectar filtros activos.
DEFAULT_FILTERS = {
    "color": "w",
    "platform": "",
    "time_class": "",
    "date_from": None,
    "date_to": None,
    "opp_rating_min": None,
    "opp_rating_max": None,
    "eco": "",
    "min_games": 0,
    "sort": "games_desc",
}

_PLATFORM_LABELS = {
    "lichess": "Lichess",
    "chesscom": "Chess.com",
    "pgn": "PGN",
}


def filters_summary(filters):
    """
    Resumen legible de los filtros y si hay filtros activos.

    Devuelve ``(tiene_activos, etiqueta)``. Se usa en el ``<details>`` de los
    filtros para mostrar en el ``<summary>`` qué está aplicado y abrirlo
    automáticamente cuando el usuario se aparta de los valores por defecto.
    """
    color = filters.get("color")
    parts = [
        "Blancas" if color == "w" else ("Negras" if color == "b" else "Ambos colores")
    ]

    time_class = filters.get("time_class")
    if time_class in VALID_TIME_CLASSES:
        parts.append(time_class_label(time_class))

    platform = filters.get("platform")
    if platform in VALID_PLATFORMS:
        parts.append(_PLATFORM_LABELS.get(platform, platform))

    if filters.get("eco"):
        parts.append(filters["eco"])

    rating_parts = []
    if filters.get("opp_rating_min") is not None:
        rating_parts.append(f"≥{filters['opp_rating_min']}")
    if filters.get("opp_rating_max") is not None:
        rating_parts.append(f"≤{filters['opp_rating_max']}")
    if rating_parts:
        parts.append("rival " + "–".join(rating_parts))

    dates = []
    if filters.get("date_from"):
        dates.append(str(filters["date_from"]))
    if filters.get("date_to"):
        dates.append(str(filters["date_to"]))
    if dates:
        parts.append("–".join(dates))

    has_active = any(
        filters.get(key) != DEFAULT_FILTERS[key] for key in DEFAULT_FILTERS
    )
    return has_active, " · ".join(parts)


def filter_games(user, filters):
    """Devuelve el queryset de partidas del usuario aplicando los filtros."""
    qs = ChessGame.objects.filter(user=user)

    color = filters.get("color")
    if color in VALID_COLORS:
        qs = qs.filter(user_color=color)

    platform = filters.get("platform")
    if platform in VALID_PLATFORMS:
        qs = qs.filter(source_platform=platform)

    time_class = filters.get("time_class")
    if time_class in VALID_TIME_CLASSES:
        qs = qs.filter(time_class=time_class)

    if filters.get("date_from"):
        qs = qs.filter(played_at__date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(played_at__date__lte=filters["date_to"])

    opp_min = filters.get("opp_rating_min")
    opp_max = filters.get("opp_rating_max")
    if opp_min is not None:
        qs = qs.filter(
            Q(user_color="w", black_rating__gte=opp_min)
            | Q(user_color="b", white_rating__gte=opp_min)
        )
    if opp_max is not None:
        qs = qs.filter(
            Q(user_color="w", black_rating__lte=opp_max)
            | Q(user_color="b", white_rating__lte=opp_max)
        )

    eco = filters.get("eco")
    if eco:
        qs = qs.filter(eco__startswith=eco)
    if filters.get("opening_exact"):
        qs = qs.filter(opening_name=filters["opening_exact"])
    elif filters.get("opening"):
        qs = qs.filter(opening_name__icontains=filters["opening"])

    return qs


def _filters_signature(filters):
    """Firma ligera de filtros para usar como clave de caché del árbol."""
    keys = (
        "color",
        "platform",
        "time_class",
        "date_from",
        "date_to",
        "opp_rating_min",
        "opp_rating_max",
        "eco",
        "opening",
        "opening_exact",
    )
    return tuple(filters.get(key) for key in keys)


# ---------------------------------------------------------------------------
# Agregados
# ---------------------------------------------------------------------------

def _rating_exprs():
    """Expresiones para el rating del usuario y del rival según su color."""
    user_rating = Case(
        When(user_color="w", then=F("white_rating")),
        default=F("black_rating"),
        output_field=IntegerField(),
    )
    opp_rating = Case(
        When(user_color="w", then=F("black_rating")),
        default=F("white_rating"),
        output_field=IntegerField(),
    )
    return user_rating, opp_rating


def _aggregate_all(qs):
    user_rating, opp_rating = _rating_exprs()
    return qs.aggregate(
        games=Count("id"),
        wins=Count("id", filter=Q(result="win")),
        draws=Count("id", filter=Q(result="draw")),
        losses=Count("id", filter=Q(result="loss")),
        avg_user_rating=Avg(user_rating),
        avg_opp_rating=Avg(opp_rating),
    )


def _aggregate_grouped(qs, fields):
    user_rating, opp_rating = _rating_exprs()
    return (
        qs.values(*fields)
        .annotate(
            games=Count("id"),
            wins=Count("id", filter=Q(result="win")),
            draws=Count("id", filter=Q(result="draw")),
            losses=Count("id", filter=Q(result="loss")),
            avg_user_rating=Avg(user_rating),
            avg_opp_rating=Avg(opp_rating),
        )
        .order_by()
    )


def opening_rows(user, filters, thresholds=DEFAULT_EVIDENCE, min_games=0):
    """
    Agregados por apertura/variante nombrada ``(eco, opening_name)``.

    Cada fila incluye métricas derivadas (score, esperado, evidencia,
    confianza, veredicto) y el desglose por color en ``by_color``.
    """
    qs = filter_games(user, filters)
    all_rows = list(_aggregate_grouped(qs, ["eco", "opening_name"]))
    color_rows = list(
        _aggregate_grouped(qs, ["eco", "opening_name", "user_color"])
    )

    by_key = {}
    for raw in all_rows:
        row = dict(raw)
        row.update(aggregate_metrics(row, thresholds))
        row["by_color"] = {}
        by_key[(row["eco"], row["opening_name"])] = row

    for crow in color_rows:
        key = (crow["eco"], crow["opening_name"])
        row = by_key.get(key)
        if row is None or crow["user_color"] not in VALID_COLORS:
            continue
        row["by_color"][crow["user_color"]] = {
            "games": crow["games"],
            "wins": crow["wins"],
            "draws": crow["draws"],
            "losses": crow["losses"],
            "score": score(crow["wins"], crow["draws"], crow["games"]),
        }

    rows = list(by_key.values())
    if min_games:
        rows = [row for row in rows if row["games"] >= min_games]
    return rows


def _evolution(user, filters):
    """Evolución mensual histórica (sobrevive a la retención)."""
    color = filters.get("color") or "all"
    time_class = filters.get("time_class") or ""
    stats_qs = MonthlyOpeningStat.objects.filter(
        user=user,
        user_color=color,
        time_class=time_class,
    )
    if filters.get("eco"):
        stats_qs = stats_qs.filter(eco__startswith=filters["eco"])

    rows = (
        stats_qs.values("period")
        .annotate(
            games=Sum("games"),
            wins=Sum("wins"),
            draws=Sum("draws"),
            losses=Sum("losses"),
        )
        .order_by("period")
    )
    evolution = []
    for row in rows:
        games = row["games"] or 0
        evolution.append({
            "period": row["period"],
            "label": row["period"].strftime("%Y-%m"),
            "games": games,
            "wins": row["wins"] or 0,
            "draws": row["draws"] or 0,
            "losses": row["losses"] or 0,
            "score": score(row["wins"] or 0, row["draws"] or 0, games),
        })
    return evolution


# ---------------------------------------------------------------------------
# Caché en proceso del árbol de aperturas
# ---------------------------------------------------------------------------

_TREE_CACHE = {}
_TREE_CACHE_MAX = 16


def _tree_version(qs):
    agg = qs.aggregate(
        count=Count("id"),
        max_id=Max("id"),
        min_id=Min("id"),
        max_played=Max("played_at"),
    )
    return (
        agg["count"],
        agg["max_id"],
        agg["min_id"],
        agg["max_played"],
    )


def _get_tree(qs, cache_key):
    """
    Construye (o devuelve de caché) el árbol de la consulta filtrada.

    La clave incluye una firma de los datos (conteo, ids extremos y última
    fecha) para invalidarse automáticamente al importar o retener partidas.
    """
    version = _tree_version(qs)
    key = (cache_key, version)
    cached = _TREE_CACHE.get(key)
    if cached is not None:
        return cached

    rows = list(
        qs.values(
            "id",
            "moves",
            "result",
            "user_color",
            "white_rating",
            "black_rating",
        )
    )
    tree = build_tree(rows)
    if len(_TREE_CACHE) >= _TREE_CACHE_MAX:
        _TREE_CACHE.clear()
    _TREE_CACHE[key] = tree
    return tree


# ---------------------------------------------------------------------------
# Dashboard y diagnóstico
# ---------------------------------------------------------------------------

def _decorate_group(rows, score_key="score"):
    result = []
    for row in rows:
        item = dict(row)
        actual = score(
            item.get("wins", 0),
            item.get("draws", 0),
            item.get("games", 0),
        )
        item["score"] = actual
        item["performance"] = performance_rating(
            actual, item.get("avg_opp_rating")
        )
        result.append(item)
    return result


def dashboard_data(user, filters, thresholds=DEFAULT_EVIDENCE):
    """Datos completos del dashboard "Mi rendimiento en aperturas"."""
    qs = filter_games(user, filters)
    min_games = filters.get("min_games") or 0

    totals = _aggregate_all(qs)
    totals.update(aggregate_metrics(totals, thresholds))

    openings_count = (
        qs.exclude(eco="").values("eco").distinct().count()
    )
    variants_count = (
        qs.exclude(opening_name="")
        .values("eco", "opening_name")
        .distinct()
        .count()
    )

    by_color = _decorate_group(_aggregate_grouped(qs, ["user_color"]))
    by_platform = _decorate_group(
        _aggregate_grouped(qs, ["source_platform"])
    )
    by_time_class = _decorate_group(_aggregate_grouped(qs, ["time_class"]))

    rows = opening_rows(user, filters, thresholds, min_games)
    strong = sorted(
        [row for row in rows if row["verdict"] == VERDICT_STRONG],
        key=lambda row: row["score"] or 0,
        reverse=True,
    )[:5]
    problematic = sorted(
        [row for row in rows if row["verdict"] == VERDICT_PROBLEMATIC],
        key=lambda row: row["score"] or 0,
    )[:5]

    # Repertorio: aperturas más frecuentes, con ambos colores (ignora el
    # filtro de color para ser una vista estable del repertorio del usuario).
    repertoire_filters = dict(filters)
    repertoire_filters["color"] = ""
    repertoire_rows = opening_rows(user, repertoire_filters, thresholds, 0)
    repertoire = sorted(
        repertoire_rows, key=lambda row: row["games"], reverse=True
    )[:REPERTOIRE_LIMIT]

    sort_key = filters.get("sort") or "games_desc"
    if sort_key == "score_desc":
        sorted_rows = sorted(
            rows,
            key=lambda row: (row["score"] is not None, row["score"] or 0),
            reverse=True,
        )
    elif sort_key == "score_asc":
        sorted_rows = sorted(
            rows,
            key=lambda row: (row["score"] is None, row["score"] or 0),
        )
    elif sort_key == "losses_desc":
        sorted_rows = sorted(
            rows, key=lambda row: row["losses"], reverse=True
        )
    else:
        sorted_rows = sorted(rows, key=lambda row: row["games"], reverse=True)

    color_map = {row["user_color"]: row for row in by_color}
    color_stats = {"w": color_map.get("w"), "b": color_map.get("b")}

    return {
        "totals": totals,
        "openings_count": openings_count,
        "variants_count": variants_count,
        "by_color": by_color,
        "color_stats": color_stats,
        "by_platform": by_platform,
        "by_time_class": by_time_class,
        "openings": sorted_rows,
        "strong": strong,
        "problematic": problematic,
        "repertoire": repertoire,
        "evolution": _evolution(user, filters),
        "diagnosis": diagnostics(user, filters, thresholds),
    }


def _diagnosis_time_classes(filters):
    """
    Ritmos que el diagnóstico analiza por separado.

    Si hay un filtro de ritmo activo, solo ese; si no, la lista configurable
    ``CHESS_DIAGNOSIS_TIME_CLASSES`` (blitz/rapid/classical por defecto).
    """
    selected = filters.get("time_class")
    if selected in VALID_TIME_CLASSES:
        return [selected]
    configured = getattr(
        settings,
        "CHESS_DIAGNOSIS_TIME_CLASSES",
        ["blitz", "rapid", "classical"],
    )
    valid = [
        item for item in configured if item in VALID_TIME_CLASSES
    ]
    return valid or ["blitz", "rapid", "classical"]


def _opening_item(row, color, thresholds, time_class=None):
    metrics = aggregate_metrics(row, thresholds)
    expected = metrics["expected_pct"]
    expected_text = (
        f"{expected}%" if expected is not None else "sin datos de rating"
    )
    if row["verdict"] == VERDICT_STRONG:
        reason = (
            f"Puntuación {row['score']}% en {row['games']} partidas "
            f"(esperado {expected_text})."
        )
        action = "Mantenerla y usarla como referencia."
    else:
        reason = (
            f"Puntuación {row['score']}% en {row['games']} partidas "
            f"(esperado {expected_text})."
        )
        action = (
            "Revisar las partidas y estudiar continuaciones concretas; "
            "no abandonar la apertura por una racha."
        )
    return {
        "eco": row["eco"],
        "opening_name": row["opening_name"],
        "color": color,
        "time_class": time_class,
        "time_class_label": time_class_label(time_class),
        "games": row["games"],
        "wins": row["wins"],
        "draws": row["draws"],
        "losses": row["losses"],
        "score": row["score"],
        "expected_pct": expected,
        "evidence": metrics["evidence"],
        "confidence_label": metrics["confidence_label"],
        "verdict": row["verdict"],
        "reason": reason,
        "action": action,
    }


def _continuation_item(
    node, edge, color, thresholds, user_turn, verdict, time_class=None
):
    games = len(edge["games"])
    score_value = score(edge["wins"], edge["draws"], games)
    path = " ".join((node.get("path") or []) + [edge["san"]])
    level = evidence_level(games, thresholds)
    if verdict == VERDICT_STRONG:
        reason = (
            f"Buenos resultados ({score_value}%) en {games} partidas "
            f"tras {path}."
        )
        action = "Seguir profundizando esta continuación."
    else:
        reason = (
            f"Resultados bajos ({score_value}%) en {games} partidas "
            f"tras {path}."
        )
        action = (
            "Estudiar la posición y las respuestas del rival."
            if user_turn
            else f"Preparar una respuesta a «{edge['san']}»."
        )
    return {
        "path": path,
        "san": edge["san"],
        "color": color,
        "time_class": time_class,
        "time_class_label": time_class_label(time_class),
        "games": games,
        "wins": edge["wins"],
        "draws": edge["draws"],
        "losses": edge["losses"],
        "score": score_value,
        "evidence": level,
        "confidence_label": aggregate_metrics(
            {"games": games, "wins": edge["wins"], "draws": edge["draws"]},
            thresholds,
        )["confidence_label"],
        "verdict": verdict,
        "reason": reason,
        "action": action,
    }


def diagnostics(user, filters, thresholds=DEFAULT_EVIDENCE):
    """
    Genera recomendaciones de estudio a partir del rendimiento real.

    - Aperturas fuertes/problemáticas: a nivel de apertura nombrada.
    - Variantes problemáticas/prometedoras y respuestas difíciles: a nivel de
      continuación del árbol, separando por color para saber quién mueve.
    - Variantes poco exploradas: posiciones frecuentes con poca variedad.

    Cada diagnóstico se calcula y etiqueta por color y ritmo (modalidad), sin
    mezclar ritmos distintos.
    """
    min_games = filters.get("min_games") or 0
    colors = (
        [filters["color"]] if filters.get("color") in VALID_COLORS
        else ["w", "b"]
    )
    time_classes = _diagnosis_time_classes(filters)
    result = {
        "strong_openings": [],
        "problematic_openings": [],
        "problem_variants": [],
        "hard_responses": [],
        "promising_variants": [],
        "underexplored": [],
    }

    for color in colors:
        for time_class in time_classes:
            color_filters = dict(filters)
            color_filters["color"] = color
            color_filters["time_class"] = time_class

            rows = opening_rows(user, color_filters, thresholds, min_games)
            for row in rows:
                if row["verdict"] == VERDICT_STRONG:
                    result["strong_openings"].append(
                        _opening_item(row, color, thresholds, time_class)
                    )
                elif row["verdict"] == VERDICT_PROBLEMATIC:
                    result["problematic_openings"].append(
                        _opening_item(row, color, thresholds, time_class)
                    )

            qs = filter_games(user, color_filters)
            tree = _get_tree(
                qs, ("diag", user.id, _filters_signature(color_filters))
            )
            for node in tree.values():
                turn = node["fen"].split()[1]
                user_turn = turn == color
                node_games = len(node["games"])
                edges = list(node["edges"].values())

                if (
                    user_turn
                    and len(edges) <= 1
                    and node_games >= thresholds[1]
                    and node.get("path")
                ):
                    result["underexplored"].append({
                        "path": " ".join(node["path"]),
                        "color": color,
                        "time_class": time_class,
                        "time_class_label": time_class_label(time_class),
                        "games": node_games,
                        "continuations": len(edges),
                        "evidence": evidence_level(node_games, thresholds),
                        "confidence_label": aggregate_metrics(
                            {"games": node_games, "wins": 0, "draws": 0},
                            thresholds,
                        )["confidence_label"],
                        "reason": (
                            f"Posición alcanzada {node_games} veces con "
                            f"{len(edges)} continuación(es) distinta(s)."
                        ),
                        "action": (
                            "Explorar alternativas para ampliar la variedad."
                        ),
                    })

                for edge in edges:
                    games = len(edge["games"])
                    if games < max(min_games, thresholds[0]):
                        continue
                    score_value = score(edge["wins"], edge["draws"], games)
                    verdict = continuation_verdict(
                        games, score_value, thresholds
                    )
                    if verdict == VERDICT_INSUFFICIENT:
                        continue
                    item = _continuation_item(
                        node,
                        edge,
                        color,
                        thresholds,
                        user_turn,
                        verdict,
                        time_class,
                    )
                    if user_turn and verdict == VERDICT_STRONG:
                        result["promising_variants"].append(item)
                    elif user_turn and verdict == VERDICT_PROBLEMATIC:
                        result["problem_variants"].append(item)
                    elif not user_turn and verdict == VERDICT_PROBLEMATIC:
                        result["hard_responses"].append(item)

    result["strong_openings"].sort(
        key=lambda item: item["score"] or 0, reverse=True
    )
    result["problematic_openings"].sort(
        key=lambda item: item["score"] or 0
    )
    result["problem_variants"].sort(key=lambda item: item["score"] or 0)
    result["hard_responses"].sort(key=lambda item: item["score"] or 0)
    result["promising_variants"].sort(
        key=lambda item: item["score"] or 0, reverse=True
    )
    result["underexplored"].sort(
        key=lambda item: item["games"], reverse=True
    )
    for key in result:
        result[key] = result[key][:5]
    return result


# ---------------------------------------------------------------------------
# Explorador / variantes
# ---------------------------------------------------------------------------

def _serialize_continuation(cont, thresholds):
    item = dict(cont)
    games = item["games"]
    item["evidence"] = evidence_level(games, thresholds)
    item["confidence_label"] = aggregate_metrics(
        {
            "games": games,
            "wins": item["wins"],
            "draws": item["draws"],
            "avg_user_rating": None,
            "avg_opp_rating": item.get("avg_opp_rating"),
        },
        thresholds,
    )["confidence_label"]
    item["performance"] = performance_rating(
        item.get("score"), item.get("avg_opp_rating")
    )
    return item


def lichess_analysis_url(fen):
    """Enlace al análisis de Lichess de una posición (FEN con '_' en vez de espacios)."""
    if not fen:
        return "https://lichess.org/analysis"
    return "https://lichess.org/analysis/" + fen.replace(" ", "_")


def explorer_node_data(
    user,
    moves_uci,
    filters,
    thresholds=DEFAULT_EVIDENCE,
    page=1,
    page_size=20,
):
    """
    Datos de un nodo del explorador: posición actual, continuaciones con
    estadísticas y partidas asociadas paginadas.
    """
    qs = filter_games(user, filters)
    board, key, san_path = replay_position(moves_uci)
    tree = _get_tree(qs, ("explorer", user.id, _filters_signature(filters)))
    node = serialize_node(tree, key)

    min_games = filters.get("min_games") or 0
    continuations = []
    game_ids = []
    stats = {
        "games": 0,
        "wins": 0,
        "draws": 0,
        "losses": 0,
        "score": None,
        "avg_opp_rating": None,
        "evidence": "insufficient",
        "confidence_label": "Datos insuficientes",
    }

    if node is not None:
        stats = dict(node["stats"])
        stats["evidence"] = evidence_level(stats["games"], thresholds)
        stats["confidence_label"] = aggregate_metrics(
            {
                "games": stats["games"],
                "wins": stats["wins"],
                "draws": stats["draws"],
                "avg_opp_rating": stats.get("avg_opp_rating"),
            },
            thresholds,
        )["confidence_label"]
        stats["performance"] = performance_rating(
            stats.get("score"), stats.get("avg_opp_rating")
        )
        game_ids = node["game_ids"]
        continuations = [
            _serialize_continuation(cont, thresholds)
            for cont in node["continuations"]
            if cont["games"] >= min_games
        ]

    page = max(1, page or 1)
    games_qs = (
        ChessGame.objects.filter(user=user, id__in=game_ids)
        .order_by("-played_at")
        .only(
            "id",
            "white_player",
            "black_player",
            "result",
            "user_color",
            "played_at",
            "eco",
            "opening_name",
            "time_class",
            "source_platform",
        )
    )
    total_games = games_qs.count()
    start = (page - 1) * page_size
    page_games = list(games_qs[start:start + page_size])
    games_data = [
        {
            "id": game.id,
            "white_player": game.white_player,
            "black_player": game.black_player,
            "result": game.result,
            "result_label": game.get_result_display(),
            "user_color": game.user_color,
            "played_at": game.played_at.isoformat(),
            "eco": game.eco,
            "opening_name": game.opening_name,
            "time_class": game.time_class,
            "source_platform": game.source_platform,
        }
        for game in page_games
    ]

    turn = board.turn
    return {
        "fen": board.fen(),
        "lichess_url": lichess_analysis_url(board.fen()),
        "key": key,
        "turn": "w" if turn else "b",
        "moves": list(moves_uci or []),
        "san_path": san_path,
        "move_number": board.fullmove_number,
        "stats": stats,
        "continuations": continuations,
        "games": games_data,
        "games_total": total_games,
        "page": page,
        "has_next": start + page_size < total_games,
    }


def opening_options(user):
    """Lista de aperturas distintas del usuario para los selectores de filtro."""
    rows = (
        ChessGame.objects.filter(user=user)
        .exclude(eco="")
        .values("eco", "opening_name")
        .distinct()
        .order_by("eco", "opening_name")
    )
    return list(rows)


def get_thresholds():
    """Umbrales de evidencia configurados en ``settings``."""
    return (
        getattr(settings, "CHESS_OPENING_EVIDENCE_LOW", 10),
        getattr(settings, "CHESS_OPENING_EVIDENCE_MODERATE", 30),
        getattr(settings, "CHESS_OPENING_EVIDENCE_HIGH", 100),
    )


def opening_report_data(
    user,
    eco,
    opening_name,
    filters,
    thresholds,
    moves_uci=None,
    page=1,
):
    """
    Datos del reporte de una apertura concreta (o variante nombrada).

    Incluye totales, desglose por color, variantes nombradas, evolución y el
    nodo del árbol para navegar continuaciones por URL (server-side).
    """
    report_filters = dict(filters)
    report_filters["eco"] = (eco or "").upper()
    if opening_name:
        report_filters["opening_exact"] = opening_name

    min_games = report_filters.get("min_games") or 0
    qs = filter_games(user, report_filters)

    totals = _aggregate_all(qs)
    totals.update(aggregate_metrics(totals, thresholds))

    variants = opening_rows(user, report_filters, thresholds, min_games)
    by_color = _decorate_group(_aggregate_grouped(qs, ["user_color"]))
    by_time_class = _decorate_group(
        _aggregate_grouped(qs, ["time_class"])
    )

    moves_uci = list(moves_uci or [])
    move_error = ""
    try:
        node = explorer_node_data(
            user, moves_uci, report_filters, thresholds, page=page
        )
    except ValueError as exc:
        move_error = str(exc)
        moves_uci = []
        node = explorer_node_data(
            user, [], report_filters, thresholds, page=page
        )

    if opening_name:
        label = opening_name
    elif len(variants) == 1:
        label = variants[0]["opening_name"] or report_filters["eco"]
    else:
        label = report_filters["eco"]

    return {
        "eco": report_filters["eco"],
        "opening_name": opening_name,
        "label": label,
        "filters": report_filters,
        "totals": totals,
        "variants": variants,
        "by_color": by_color,
        "by_time_class": by_time_class,
        "evolution": _evolution(user, report_filters),
        "node": node,
        "moves_uci": moves_uci,
        "moves_param": ",".join(moves_uci),
        "move_error": move_error,
    }
