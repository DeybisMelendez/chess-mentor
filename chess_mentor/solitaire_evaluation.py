"""
Evaluación de jugadas para Chess Solitaire.

Este módulo contiene funciones puras (sin Django ni Stockfish) para:

- Normalizar una evaluación a la perspectiva del bando que mueve.
- Calcular la pérdida de centipeones (CPL) de una jugada.
- Clasificar una jugada según su CPL.

Se separa de ``solitaire_analysis.py`` (que sí habla con Stockfish) porque
estas funciones se usan tanto en la preparación offline como en el
entrenamiento, y así se pueden probar sin motor.
"""

# Base para codificar los mates como enteros comparables. Un mate en N para
# el bando que mueve vale ``MATE_BASE - N``; si el bando recibe mate, el signo
# es negativo. No se mezcla con centipeones normales: el valor es mucho mayor.
MATE_BASE = 100000

# Por encima de este valor se considera una evaluación de mate.
MATE_DISPLAY_THRESHOLD = 90000

# Umbrales de clasificación por CPL (en centipeones).
# Se centralizan aquí para poder ajustarlos sin tocar la lógica.
# Cada tupla es (cota_superior_inclusive, código, etiqueta).
CLASSIFICATION_THRESHOLDS = (
    (10, "excellent", "Excelente"),
    (25, "very_good", "Muy buena"),
    (50, "good", "Buena"),
    (100, "inaccuracy", "Imprecisión"),
    (200, "mistake", "Error"),
)

# Clasificación por defecto cuando no hay CPL disponibles (jugada no
# registrada en el catálogo de jugadas aceptables).
UNREGISTERED_CODE = "unregistered"
UNREGISTERED_LABEL = "No recomendada por el motor"

# Clasificación para CPL muy alto.
BLUNDER_CODE = "blunder"
BLUNDER_LABEL = "Error grave"


def score_to_cp(score):
    """
    Convierte una ``Score`` (ya en la perspectiva del bando que mueve) a un
    entero comparable.

    - Centipeones: devuelve el valor en centipeones.
    - Mate: devuelve ``±(MATE_BASE - distancia)``. Positivo si el bando que
      mueve da mate, negativo si lo recibe.

    No se convierte un mate a un valor normal de centipeones: se usa esta
    codificación explícita y documentada.

    :param score: ``chess.engine.Score`` en la perspectiva del bando.
    :return: ``int`` comparable.
    """
    if score.is_mate():
        mate = score.mate()
        if mate is None:
            return 0
        sign = 1 if mate > 0 else -1
        return sign * (MATE_BASE - abs(mate))

    cp = score.score()
    return cp if cp is not None else 0


def compute_cpl(best_cp, move_cp):
    """
    Pérdida de centipeones de una jugada respecto a la mejor.

    Ambas entradas deben estar en la misma perspectiva (la del bando que
    mueve). El CPL nunca es negativo.

    :param best_cp: Valor de referencia (mejor jugada).
    :param move_cp: Valor de la jugada evaluada.
    :return: ``int`` >= 0.
    """
    return max(0, int(best_cp) - int(move_cp))


def classify(cpl):
    """
    Clasifica una jugada según su CPL.

    :param cpl: ``int`` o ``None``. ``None`` significa jugada no registrada.
    :return: ``(code, label)``.
    """
    if cpl is None:
        return UNREGISTERED_CODE, UNREGISTERED_LABEL

    for limit, code, label in CLASSIFICATION_THRESHOLDS:
        if cpl <= limit:
            return code, label

    return BLUNDER_CODE, BLUNDER_LABEL


def classification_label(code):
    """
    Devuelve la etiqueta legible de un código de clasificación.

    :param code: Código almacenado en ``SolitaireAttempt.classification``.
    :return: ``str``.
    """
    if code == UNREGISTERED_CODE:
        return UNREGISTERED_LABEL
    if code == BLUNDER_CODE:
        return BLUNDER_LABEL
    for _limit, threshold_code, label in CLASSIFICATION_THRESHOLDS:
        if threshold_code == code:
            return label
    return code


def format_evaluation(cp):
    """
    Formatea una evaluación en centipeones para mostrarla.

    - ``None`` → "—".
    - Mates codificados → "M3" / "-M2".
    - Centipeones → "+1.25" / "-0.40" / "0.00".

    :param cp: ``int`` o ``None``.
    :return: ``str``.
    """
    if cp is None:
        return "—"

    if abs(cp) >= MATE_DISPLAY_THRESHOLD:
        distance = MATE_BASE - abs(cp)
        sign = "-" if cp < 0 else ""
        return f"{sign}M{distance}"

    value = cp / 100
    if value == 0:
        return "0.00"
    return f"{value:+.2f}"
