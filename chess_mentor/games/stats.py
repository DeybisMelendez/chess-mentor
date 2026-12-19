"""
Métricas estadísticas puras para el análisis de aperturas.

Sin Django: reciben números y devuelven números/etiquetas. Los umbrales se
pasan como parámetros (las vistas los leen de ``settings``).
"""

import math

# Umbrales por defecto de evidencia (partidas): baja, media, alta.
DEFAULT_EVIDENCE = (10, 30, 100)

# Diferencia (puntos porcentuales) frente al esperado para considerar una
# apertura fuerte o problemática con evidencia suficiente.
DEFAULT_STRONG_DELTA = 8.0
DEFAULT_WEAK_DELTA = -8.0

VERDICT_STRONG = "strong"
VERDICT_PROBLEMATIC = "problematic"
VERDICT_NEUTRAL = "neutral"
VERDICT_INSUFFICIENT = "insufficient"


def score(wins, draws, games):
    """Puntuación tipo torneo: ``(wins + 0.5 * draws) / games * 100``."""
    if not games:
        return None
    return round((wins + 0.5 * draws) / games * 100, 1)


def expected_score(user_rating, opponent_rating):
    """Puntuación esperada Elo (0..1) del usuario frente al rival."""
    if not user_rating or not opponent_rating:
        return None
    return 1 / (1 + 10 ** ((opponent_rating - user_rating) / 400))


def wilson_lower(wins, games, z=1.96):
    """
    Cota inferior del intervalo de Wilson para la proporción de victorias.

    Penaliza automáticamente las muestras pequeñas, por lo que sirve como
    medida conservadora de confianza.
    """
    if not games:
        return 0.0
    p = wins / games
    denom = 1 + z * z / games
    centre = p + z * z / (2 * games)
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * games)) / games)
    return max(0.0, (centre - margin) / denom)


def smoothed_score(wins, draws, games, prior_score=0.5, prior_games=10):
    """
    Puntuación suavizada con un prior bayesiano sencillo (pseudo-partidas).

    Empuja las muestras pequeñas hacia ``prior_score`` sin alterar demasiado
    las muestras grandes. Devuelve un porcentaje 0..100.
    """
    numerator = (wins + 0.5 * draws) + prior_games * prior_score
    denominator = games + prior_games
    if denominator <= 0:
        return 0.0
    return numerator / denominator * 100


def evidence_level(games, thresholds=DEFAULT_EVIDENCE):
    low, moderate, high = thresholds
    if games < low:
        return "insufficient"
    if games < moderate:
        return "low"
    if games < high:
        return "moderate"
    return "high"


def confidence_label(level):
    return {
        "insufficient": "Datos insuficientes",
        "low": "Baja",
        "moderate": "Media",
        "high": "Alta",
    }.get(level, "Datos insuficientes")


def performance_verdict(
    games,
    score_value,
    expected_pct,
    thresholds=DEFAULT_EVIDENCE,
    strong_delta=DEFAULT_STRONG_DELTA,
    weak_delta=DEFAULT_WEAK_DELTA,
):
    """
    Clasifica el rendimiento de una apertura/variante.

    Solo emite ``strong``/``problematic`` con evidencia al menos moderada;
    con muestras pequeñas devuelve ``insufficient`` para no sacar conclusiones
    de porcentajes aislados.
    """
    level = evidence_level(games, thresholds)
    if level in ("insufficient", "low"):
        return VERDICT_INSUFFICIENT
    expected = 50.0 if expected_pct is None else expected_pct
    actual = 50.0 if score_value is None else score_value
    delta = actual - expected
    if delta >= strong_delta:
        return VERDICT_STRONG
    if delta <= weak_delta:
        return VERDICT_PROBLEMATIC
    return VERDICT_NEUTRAL


def continuation_verdict(
    games,
    score_value,
    thresholds=DEFAULT_EVIDENCE,
    strong_delta=DEFAULT_STRONG_DELTA,
    weak_delta=DEFAULT_WEAK_DELTA,
):
    """
    Veredicto para una continuación concreta del árbol.

    Las continuaciones tienen menos partidas que una apertura completa, así
    que se exige solo evidencia ``low`` (``thresholds[0]``) para emitir
    veredicto; por debajo se devuelve ``insufficient``. La etiqueta de
    confianza refleja el nivel real (baja, media o alta).
    """
    level = evidence_level(games, thresholds)
    if level == "insufficient":
        return VERDICT_INSUFFICIENT
    expected = 50.0
    actual = 50.0 if score_value is None else score_value
    delta = actual - expected
    if delta >= strong_delta:
        return VERDICT_STRONG
    if delta <= weak_delta:
        return VERDICT_PROBLEMATIC
    return VERDICT_NEUTRAL


def aggregate_metrics(row, thresholds=DEFAULT_EVIDENCE):
    """Calcula las métricas derivadas de una fila agregada de apertura."""
    games = row.get("games", 0) or 0
    wins = row.get("wins", 0) or 0
    draws = row.get("draws", 0) or 0
    losses = row.get("losses", 0) or 0

    actual = score(wins, draws, games)
    expected = expected_score(
        row.get("avg_user_rating"), row.get("avg_opp_rating")
    )
    expected_pct = round(expected * 100, 1) if expected is not None else None
    level = evidence_level(games, thresholds)

    return {
        "score": actual,
        "expected_pct": expected_pct,
        "smoothed": round(smoothed_score(wins, draws, games), 1),
        "wilson_lower": round(wilson_lower(wins, games) * 100, 1),
        "evidence": level,
        "confidence_label": confidence_label(level),
        "verdict": performance_verdict(
            games, actual, expected_pct, thresholds
        ),
    }
