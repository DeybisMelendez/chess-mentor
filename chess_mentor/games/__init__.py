"""Repositorio central de partidas y análisis de aperturas.

Capas:

- ``normalizer``: normalización pura PGN/NDJSON -> dict (sin Django).
- ``importers``: clientes HTTP de Lichess y Chess.com.
- ``service``: sincronización, deduplicación, retención y stats mensuales.
- ``opening``: árbol de aperturas, transposiciones y variantes.
- ``stats``: métricas puras (score, esperado, suavizado, diagnóstico).
"""
