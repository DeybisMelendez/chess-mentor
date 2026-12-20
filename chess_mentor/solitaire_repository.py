"""
Acceso a la base de datos independiente de Chess Solitaire.

La base ``solitaire_games.sqlite3`` contiene las partidas preparadas y los
análisis de Stockfish. Sigue el mismo patrón que ``LichessDB``:

- Conexión SQLite persistente de solo lectura.
- ``PRAGMA`` orientados a lectura rápida.
- Selección aleatoria eficiente mediante la columna ``rnd``.

El comando ``prepare_solitaire_games`` es el único que escribe en esta base.
"""

import logging
import random
import sqlite3
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

DB_FILENAME = "solitaire_games.sqlite3"

# Sentencias DDL para crear la base. Se ejecutan solo desde el comando de
# preparación (no en tiempo de ejecución web).
SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS games (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        white_player TEXT NOT NULL DEFAULT '',
        black_player TEXT NOT NULL DEFAULT '',
        event TEXT NOT NULL DEFAULT '',
        date TEXT NOT NULL DEFAULT '',
        year INTEGER,
        round TEXT NOT NULL DEFAULT '',
        result TEXT NOT NULL,
        opening TEXT NOT NULL DEFAULT '',
        eco TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT '',
        pgn TEXT NOT NULL DEFAULT '',
        total_plies INTEGER NOT NULL,
        rnd INTEGER NOT NULL DEFAULT 0,
        analysis_run_id INTEGER,
        imported_at TEXT NOT NULL DEFAULT '',
        fingerprint TEXT NOT NULL UNIQUE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        game_id INTEGER NOT NULL,
        ply INTEGER NOT NULL,
        fen TEXT NOT NULL,
        side_to_move TEXT NOT NULL,
        historical_move_uci TEXT NOT NULL,
        historical_move_san TEXT NOT NULL DEFAULT '',
        evaluation_before INTEGER,
        historical_evaluation INTEGER,
        historical_cpl INTEGER,
        best_move_uci TEXT,
        best_evaluation INTEGER,
        analysis_depth INTEGER,
        FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE,
        UNIQUE (game_id, ply)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS acceptable_moves (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        position_id INTEGER NOT NULL,
        move_uci TEXT NOT NULL,
        move_san TEXT NOT NULL DEFAULT '',
        evaluation INTEGER,
        cpl INTEGER,
        pv TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (position_id) REFERENCES positions(id) ON DELETE CASCADE,
        UNIQUE (position_id, move_uci)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS analysis_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        engine_name TEXT NOT NULL DEFAULT '',
        engine_version TEXT NOT NULL DEFAULT '',
        multipv INTEGER NOT NULL,
        depth INTEGER NOT NULL,
        time_limit REAL,
        cpl_threshold INTEGER NOT NULL,
        threads INTEGER,
        hash_size INTEGER,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_games_rnd ON games (rnd)",
    "CREATE INDEX IF NOT EXISTS idx_games_result ON games (result)",
    "CREATE INDEX IF NOT EXISTS idx_positions_game_side "
    "ON positions (game_id, side_to_move)",
)


def create_schema(conn):
    """Crea las tablas e índices si no existen."""
    cursor = conn.cursor()
    for statement in SCHEMA_STATEMENTS:
        cursor.execute(statement)
    conn.commit()


class SolitaireDB:
    """
    Lectura de la base de partidas de Chess Solitaire (solo lectura).
    """

    _conn = None

    def __init__(self, path=None):
        self.db_path = (
            Path(path) if path else Path(settings.BASE_DIR) / DB_FILENAME
        )

    # ------------------------------------------------------------------
    # Conexión
    # ------------------------------------------------------------------
    def connect(self):
        """
        Devuelve una conexión persistente de solo lectura, o ``None`` si la
        base no existe todavía.
        """
        if self.__class__._conn is None:
            if not self.db_path.exists():
                return None

            conn = sqlite3.connect(
                self.db_path,
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row

            cursor = conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA cache_size=-20000")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA temp_store=MEMORY")
            cursor.execute("PRAGMA mmap_size=134217728")
            cursor.execute("PRAGMA busy_timeout=3000")
            cursor.execute("PRAGMA foreign_keys=OFF")

            self.__class__._conn = conn

        return self.__class__._conn

    def is_available(self):
        """Indica si la base existe y tiene partidas."""
        if not self.db_path.exists():
            return False
        try:
            return self.count_games() > 0
        except sqlite3.Error:
            return False

    def _fetchone(self, sql, params=()):
        conn = self.connect()
        if conn is None:
            return None
        cursor = conn.cursor()
        cursor.execute(sql, params)
        return cursor.fetchone()

    def _fetchall(self, sql, params=()):
        conn = self.connect()
        if conn is None:
            return []
        cursor = conn.cursor()
        cursor.execute(sql, params)
        return cursor.fetchall()

    # ------------------------------------------------------------------
    # Partidas
    # ------------------------------------------------------------------
    def count_games(self):
        row = self._fetchone("SELECT COUNT(*) AS total FROM games")
        return row["total"] if row else 0

    def get_random_game(self):
        """
        Devuelve una partida aleatoria (o ``None`` si no hay partidas).

        Usa la columna ``rnd`` para evitar ``ORDER BY RANDOM()`` en tablas
        grandes y conservar el patrón de ``LichessDB``.
        """
        rnd = random.randint(0, 2**31 - 1)
        columns = (
            "id, white_player, black_player, event, date, year, round, "
            "result, eco, total_plies, fingerprint"
        )

        row = self._fetchone(
            f"SELECT {columns} FROM games WHERE rnd >= ? "
            "ORDER BY rnd LIMIT 1",
            (rnd,),
        )
        if row is None:
            row = self._fetchone(
                f"SELECT {columns} FROM games ORDER BY rnd DESC LIMIT 1"
            )
        return dict(row) if row else None

    def get_game(self, game_id):
        row = self._fetchone(
            "SELECT * FROM games WHERE id = ?",
            (game_id,),
        )
        return dict(row) if row else None

    def get_game_by_fingerprint(self, fingerprint):
        """
        Devuelve la partida con ese fingerprint (o ``None``).

        Es la búsqueda estable: el ``id`` puede cambiar al regenerar o
        re-analizar la base, pero el fingerprint de una partida no.
        """
        if not fingerprint:
            return None
        row = self._fetchone(
            "SELECT * FROM games WHERE fingerprint = ?",
            (fingerprint,),
        )
        return dict(row) if row else None

    def _games_filter(
        self,
        search=None,
        year=None,
        result=None,
        eco=None,
        min_moves=None,
        max_moves=None,
    ):
        """
        Construye la cláusula WHERE y los parámetros para filtrar partidas.

        Los nombres de columna son fijos (no vienen del usuario), así que la
        interpolación es segura; los valores viajan siempre parametrizados.

        ``min_moves``/``max_moves`` se expresan en jugadas completas y se
        convierten a ``total_plies`` (semi-jugadas): mínimo ``moves * 2`` y
        máximo ``moves * 2 + 1`` para incluir la última jugada del rival.
        """
        clauses = []
        params = []

        if search:
            like = f"%{search}%"
            clauses.append(
                "(white_player LIKE ? OR black_player LIKE ? OR event LIKE ?)"
            )
            params.extend([like, like, like])
        if year:
            clauses.append("year = ?")
            params.append(year)
        if result:
            clauses.append("result = ?")
            params.append(result)
        if eco:
            clauses.append("eco LIKE ?")
            params.append(f"{eco}%")
        if min_moves:
            clauses.append("total_plies >= ?")
            params.append(min_moves * 2)
        if max_moves:
            clauses.append("total_plies <= ?")
            params.append(max_moves * 2 + 1)

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return where_sql, params

    def list_games(
        self,
        search=None,
        year=None,
        result=None,
        eco=None,
        min_moves=None,
        max_moves=None,
        page=1,
        page_size=20,
    ):
        """
        Lista partidas con filtros y paginación.

        Devuelve ``(games, total)`` donde ``total`` es el número de partidas
        que coinciden con los filtros (sin paginar).
        """
        where_sql, params = self._games_filter(
            search, year, result, eco, min_moves, max_moves
        )

        count_row = self._fetchone(
            f"SELECT COUNT(*) AS total FROM games {where_sql}",
            tuple(params),
        )
        total = count_row["total"] if count_row else 0

        page = max(1, int(page))
        offset = (page - 1) * page_size
        columns = (
            "id, white_player, black_player, event, date, year, round, "
            "result, eco, opening, total_plies"
        )
        rows = self._fetchall(
            f"SELECT {columns} FROM games {where_sql} "
            "ORDER BY year DESC, id ASC LIMIT ? OFFSET ?",
            tuple(params) + (page_size, offset),
        )
        return [dict(row) for row in rows], total

    # ------------------------------------------------------------------
    # Posiciones y jugadas aceptables
    # ------------------------------------------------------------------
    def get_position(self, game_id, ply):
        row = self._fetchone(
            "SELECT * FROM positions WHERE game_id = ? AND ply = ?",
            (game_id, ply),
        )
        return dict(row) if row else None

    def get_position_by_id(self, position_id):
        row = self._fetchone(
            "SELECT * FROM positions WHERE id = ?",
            (position_id,),
        )
        return dict(row) if row else None

    def get_acceptable_moves(self, position_id):
        rows = self._fetchall(
            "SELECT move_uci, move_san, evaluation, cpl, pv "
            "FROM acceptable_moves WHERE position_id = ? "
            "ORDER BY cpl ASC",
            (position_id,),
        )
        return [dict(row) for row in rows]

    def get_played_positions(self, game_id, from_ply, to_ply):
        """
        Posiciones ya jugadas en ``[from_ply, to_ply]`` (ambos incluidos).

        Se usa para reconstruir el historial de movimientos sin revelar
        posiciones futuras.
        """
        rows = self._fetchall(
            "SELECT id, ply, fen, side_to_move, historical_move_uci, "
            "historical_move_san, evaluation_before, historical_evaluation, "
            "historical_cpl, best_move_uci, analysis_depth FROM positions "
            "WHERE game_id = ? AND ply BETWEEN ? AND ? "
            "ORDER BY ply ASC",
            (game_id, from_ply, to_ply),
        )
        return [dict(row) for row in rows]
