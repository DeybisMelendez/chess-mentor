"""
Filtros de presentación para Chess Solitaire.

Centralizan el emoji y la clase CSS de cada clasificación de jugada, para que
el historial del tablero y la página de resultados se vean igual.
"""

from django import template

register = template.Library()

# Mapeo único: código de clasificación -> (emoji, modificador CSS).
# Los colores salen de los tokens semánticos del design system (ver
# `static/style.css`), de modo que no se hardcodean aquí.
CLASSIFICATION_BADGES = {
    "excellent": ("⭐", "classification-badge--gold"),
    "very_good": ("✨", "classification-badge--success"),
    "good": ("✅", "classification-badge--success"),
    "inaccuracy": ("⚠️", "classification-badge--warning"),
    "mistake": ("❗", "classification-badge--danger"),
    "blunder": ("❌", "classification-badge--danger"),
    "unregistered": ("❓", "classification-badge--muted"),
}


@register.filter
def classification_emoji(code):
    """Devuelve el emoji de una clasificación (vacío si no se conoce)."""
    return CLASSIFICATION_BADGES.get(code, ("", ""))[0]


@register.filter
def classification_class(code):
    """Devuelve el modificador CSS de una clasificación."""
    return CLASSIFICATION_BADGES.get(
        code, ("", "classification-badge--muted")
    )[1]
