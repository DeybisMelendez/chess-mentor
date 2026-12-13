"""
Importa partidas PGN y prepara la base de Chess Solitaire.

Uso::

    python manage.py prepare_solitaire_games \
        --pgn morphy.pgn \
        --stockfish /usr/bin/stockfish \
        --depth 20 --multipv 10

La preparación es offline: el servidor web nunca ejecuta Stockfish. El
comando valida el motor, analiza las posiciones con MultiPV, guarda las
jugadas aceptables según un umbral de CPL y registra cada proceso en
``analysis_runs``.

Es incremental: las partidas ya importadas se omiten salvo que se pase
``--force-reanalyze``.
"""

import hashlib
import os
import sqlite3
import time
from pathlib import Path

import chess
import chess.pgn
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from chess_mentor.solitaire_analysis import (
    StockfishAnalyzer,
    StockfishError,
    analyse_position,
)
from chess_mentor.solitaire_repository import (
    DB_FILENAME,
    create_schema,
)

VALID_RESULTS = {"1-0", "0-1", "1/2-1/2"}
# Ply a partir del cual empieza el entrenamiento (8 jugadas completas).
START_PLY = 16


def _extract_year(date_str):
    """Extrae el año de una fecha PGN (``1848.??.??``)."""
    if date_str and len(date_str) >= 4 and date_str[:4].isdigit():
        return int(date_str[:4])
    return None


def _winner_color(result):
    if result == "1-0":
        return "w"
    if result == "0-1":
        return "b"
    return None


def _side_to_move(ply):
    return "w" if ply % 2 == 0 else "b"


def _game_fingerprint(moves, headers):
    """Firma estable para detectar partidas duplicadas."""
    parts = [
        headers.get("White", ""),
        headers.get("Black", ""),
        headers.get("Date", ""),
        headers.get("Event", ""),
        headers.get("Round", ""),
        headers.get("Result", ""),
    ]
    parts.extend(move.uci() for move in moves)
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()


class Command(BaseCommand):
    help = (
        "Importa partidas PGN y prepara solitaire_games.sqlite3 con los "
        "análisis de Stockfish."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--pgn",
            help=(
                "Archivo PGN de entrada. Por defecto morphy.pgn en la raíz "
                "del proyecto."
            ),
        )
        parser.add_argument(
            "--stockfish",
            help=(
                "Ruta del ejecutable de Stockfish. Si no se indica, se usa "
                "la variable de entorno STOCKFISH_PATH."
            ),
        )
        parser.add_argument(
            "--db",
            help="Ruta de salida de la base SQLite.",
        )
        parser.add_argument(
            "--depth",
            type=int,
            default=20,
            help="Profundidad de análisis (por defecto 20).",
        )
        parser.add_argument(
            "--multipv",
            type=int,
            default=10,
            help="Número de variantes MultiPV (por defecto 10).",
        )
        parser.add_argument(
            "--time-limit",
            type=float,
            default=None,
            help="Tiempo máximo de análisis por posición en segundos.",
        )
        parser.add_argument(
            "--cpl-threshold",
            type=int,
            default=30,
            help=(
                "CPL de referencia que se guarda en analysis_runs. Ya no "
                "filtra el almacenamiento: se guardan todas las variantes "
                "de MultiPV."
            ),
        )
        parser.add_argument(
            "--threads",
            type=int,
            default=1,
            help="Número de hilos de Stockfish (por defecto 1).",
        )
        parser.add_argument(
            "--hash",
            type=int,
            default=256,
            help="Memoria hash de Stockfish en MB (por defecto 256).",
        )
        parser.add_argument(
            "--force-reanalyze",
            action="store_true",
            help=(
                "Vuelve a analizar las partidas ya importadas (borra y "
                "reinserta su análisis)."
            ),
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=0,
            help="Procesa solo las primeras N partidas (0 = todas).",
        )

    # ------------------------------------------------------------------
    # Resolución de rutas
    # ------------------------------------------------------------------
    def _resolve_pgn(self, options):
        pgn = options.get("pgn")
        if pgn:
            path = Path(pgn).expanduser()
        else:
            path = Path(settings.BASE_DIR) / "morphy.pgn"
        if not path.is_file():
            raise CommandError(
                f"No se encontró el archivo PGN en '{path}'. Indica su "
                "ubicación con --pgn RUTA."
            )
        return path

    def _resolve_stockfish(self, options):
        path = options.get("stockfish") or os.environ.get("STOCKFISH_PATH")
        if not path:
            raise CommandError(
                "No se indicó la ruta de Stockfish. Usa --stockfish RUTA o "
                "define la variable de entorno STOCKFISH_PATH."
            )
        path = Path(path).expanduser()
        if not path.is_file():
            raise CommandError(
                f"El ejecutable de Stockfish no existe en '{path}'."
            )
        if not os.access(path, os.X_OK):
            raise CommandError(
                f"El archivo '{path}' no tiene permisos de ejecución."
            )
        return str(path)

    def _resolve_db(self, options):
        db = options.get("db")
        if db:
            return Path(db).expanduser()
        return Path(settings.BASE_DIR) / DB_FILENAME

    # ------------------------------------------------------------------
    # Handle
    # ------------------------------------------------------------------
    def handle(self, *args, **options):
        pgn_path = self._resolve_pgn(options)
        stockfish_path = self._resolve_stockfish(options)
        db_path = self._resolve_db(options)

        multipv = options["multipv"]
        depth = options["depth"]
        time_limit = options["time_limit"]
        cpl_threshold = options["cpl_threshold"]
        threads = options["threads"]
        hash_size = options["hash"]
        force = options["force_reanalyze"]
        limit = options["limit"]

        started = time.time()

        analyzer = StockfishAnalyzer(
            stockfish_path,
            multipv=multipv,
            depth=depth,
            time_limit=time_limit,
            threads=threads,
            hash_size=hash_size,
        )
        try:
            analyzer.open()
        except StockfishError as exc:
            raise CommandError(str(exc))

        self.stdout.write(
            self.style.SUCCESS(
                f"Stockfish iniciado: {analyzer.name or 'desconocido'}"
            )
        )

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        # WAL permite lecturas concurrentes mientras se prepara la base.
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        create_schema(conn)

        run_id = self._create_analysis_run(
            conn, analyzer, multipv, depth, time_limit, cpl_threshold,
            threads, hash_size,
        )

        stats = {
            "found": 0,
            "imported": 0,
            "skipped_duplicate": 0,
            "skipped_invalid_result": 0,
            "skipped_invalid_pgn": 0,
            "skipped_too_short": 0,
            "skipped_no_positions": 0,
            "positions": 0,
            "acceptable": 0,
        }

        try:
            with open(pgn_path, encoding="utf-8", errors="replace") as handle:
                while True:
                    game = chess.pgn.read_game(handle)
                    if game is None:
                        break

                    stats["found"] += 1
                    if limit and stats["found"] > limit:
                        stats["found"] -= 1
                        break

                    reason = self._process_game(
                        conn,
                        analyzer,
                        game,
                        run_id,
                        force,
                        stats,
                    )
                    if reason == "duplicate":
                        stats["skipped_duplicate"] += 1
                    elif reason == "invalid_result":
                        stats["skipped_invalid_result"] += 1
                    elif reason == "invalid_pgn":
                        stats["skipped_invalid_pgn"] += 1
                    elif reason == "too_short":
                        stats["skipped_too_short"] += 1
                    elif reason == "no_positions":
                        stats["skipped_no_positions"] += 1
        except StockfishError as exc:
            analyzer.close()
            conn.close()
            raise CommandError(
                f"Falló el motor durante la preparación: {exc}. "
                "La base conserva solo las partidas ya confirmadas; revisa "
                "analysis_runs para ver el proceso parcial."
            )

        analyzer.close()
        conn.close()

        elapsed = time.time() - started
        self._print_summary(stats, elapsed, db_path)

    # ------------------------------------------------------------------
    # Procesamiento de una partida
    # ------------------------------------------------------------------
    def _process_game(
        self, conn, analyzer, game, run_id, force, stats
    ):
        headers = game.headers
        result = headers.get("Result", "").strip()
        if game.errors:
            return "invalid_pgn"
        if result not in VALID_RESULTS:
            return "invalid_result"

        moves = list(game.mainline_moves())
        total_plies = len(moves)

        if total_plies <= START_PLY:
            return "too_short"

        # Reproducción legal para validar la partida y detectar corrupción.
        board = game.board()
        try:
            for move in moves:
                board.push(move)
        except ValueError:
            return "invalid_pgn"

        winner = _winner_color(result)
        plies_to_analyze = [
            ply
            for ply in range(START_PLY, total_plies)
            if winner is None or _side_to_move(ply) == winner
        ]
        if not plies_to_analyze:
            return "no_positions"

        fingerprint = _game_fingerprint(moves, headers)

        existing = conn.execute(
            "SELECT id FROM games WHERE fingerprint = ?",
            (fingerprint,),
        ).fetchone()

        if existing is not None and not force:
            return "duplicate"

        pgn_text = game.accept(
            chess.pgn.StringExporter(headers=True, variations=True,
                                     comments=True)
        )

        conn.execute("BEGIN")
        try:
            if existing is not None:
                # --force-reanalyze: borra el análisis previo de esta partida.
                conn.execute("DELETE FROM games WHERE id = ?", (existing["id"],))

            game_id = self._insert_game(
                conn, headers, result, total_plies, pgn_text,
                fingerprint, run_id,
            )

            board = game.board()
            for _ply in range(START_PLY):
                board.push(moves[_ply])

            analyzed_set = set(plies_to_analyze)
            for ply in range(START_PLY, total_plies):
                move = moves[ply]
                fen = board.fen()
                san = board.san(move)

                if ply in analyzed_set:
                    analysis = analyse_position(analyzer, board, move)
                    position_id = self._insert_position(
                        conn,
                        game_id,
                        ply,
                        fen,
                        move,
                        san,
                        analysis,
                    )
                    for item in analysis["acceptable"]:
                        self._insert_acceptable_move(
                            conn, position_id, item
                        )
                    stats["positions"] += 1
                    stats["acceptable"] += len(analysis["acceptable"])
                else:
                    self._insert_position(
                        conn, game_id, ply, fen, move, san, None
                    )

                board.push(move)

            conn.commit()
        except Exception:
            conn.rollback()
            raise

        stats["imported"] += 1
        if stats["imported"] % 10 == 0:
            self.stdout.write(
                f"  ... {stats['imported']} partidas importadas "
                f"({stats['positions']} posiciones)"
            )
        return "ok"

    # ------------------------------------------------------------------
    # Inserciones
    # ------------------------------------------------------------------
    def _create_analysis_run(
        self, conn, analyzer, multipv, depth, time_limit, cpl_threshold,
        threads, hash_size,
    ):
        name = getattr(analyzer, "name", "") or ""
        version = getattr(analyzer, "version", "") or ""
        cursor = conn.execute(
            "INSERT INTO analysis_runs (engine_name, engine_version, multipv, "
            "depth, time_limit, cpl_threshold, threads, hash_size, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                version,
                multipv,
                depth,
                time_limit,
                cpl_threshold,
                threads,
                hash_size,
                timezone.now().isoformat(),
            ),
        )
        conn.commit()
        return cursor.lastrowid

    def _insert_game(
        self, conn, headers, result, total_plies, pgn_text, fingerprint,
        run_id,
    ):
        date = headers.get("Date", "")
        cursor = conn.execute(
            "INSERT INTO games (white_player, black_player, event, date, "
            "year, round, result, opening, eco, source, pgn, total_plies, "
            "rnd, analysis_run_id, imported_at, fingerprint) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                headers.get("White", ""),
                headers.get("Black", ""),
                headers.get("Event", ""),
                date,
                _extract_year(date),
                headers.get("Round", ""),
                result,
                "",  # opening: vacío, el PGN base no lo trae
                headers.get("ECO", ""),
                headers.get("Source", ""),
                pgn_text,
                total_plies,
                int.from_bytes(os.urandom(4), "big") & 0x7FFFFFFF,
                run_id,
                timezone.now().isoformat(),
                fingerprint,
            ),
        )
        return cursor.lastrowid

    def _insert_position(
        self, conn, game_id, ply, fen, move, san, analysis
    ):
        side = _side_to_move(ply)
        if analysis is None:
            cursor = conn.execute(
                "INSERT INTO positions (game_id, ply, fen, side_to_move, "
                "historical_move_uci, historical_move_san) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (game_id, ply, fen, side, move.uci(), san),
            )
            return cursor.lastrowid

        cursor = conn.execute(
            "INSERT INTO positions (game_id, ply, fen, side_to_move, "
            "historical_move_uci, historical_move_san, evaluation_before, "
            "historical_evaluation, historical_cpl, best_move_uci, "
            "best_evaluation, analysis_depth) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                game_id,
                ply,
                fen,
                side,
                move.uci(),
                san,
                analysis["best_cp"],
                analysis["historical_cp"],
                analysis["historical_cpl"],
                analysis["best_move"].uci(),
                analysis["best_cp"],
                analysis["depth"],
            ),
        )
        return cursor.lastrowid

    def _insert_acceptable_move(self, conn, position_id, item):
        conn.execute(
            "INSERT OR IGNORE INTO acceptable_moves (position_id, move_uci, "
            "move_san, evaluation, cpl, pv) VALUES (?, ?, ?, ?, ?, ?)",
            (
                position_id,
                item["move"].uci(),
                item["san"],
                item["cp"],
                item["cpl"],
                item["pv_san"],
            ),
        )

    # ------------------------------------------------------------------
    # Resumen
    # ------------------------------------------------------------------
    def _print_summary(self, stats, elapsed, db_path):
        skipped = (
            stats["skipped_duplicate"]
            + stats["skipped_invalid_result"]
            + stats["skipped_invalid_pgn"]
            + stats["skipped_too_short"]
            + stats["skipped_no_positions"]
        )
        minutes, seconds = divmod(int(elapsed), 60)

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Preparación completada"))
        self.stdout.write(f"  Base: {db_path}")
        self.stdout.write(f"  Partidas encontradas: {stats['found']}")
        self.stdout.write(f"  Partidas importadas: {stats['imported']}")
        self.stdout.write(f"  Partidas descartadas: {skipped}")
        if stats["skipped_duplicate"]:
            self.stdout.write(
                f"    - duplicadas: {stats['skipped_duplicate']}"
            )
        if stats["skipped_invalid_result"]:
            self.stdout.write(
                f"    - resultado inválido: {stats['skipped_invalid_result']}"
            )
        if stats["skipped_invalid_pgn"]:
            self.stdout.write(
                f"    - PGN inválido: {stats['skipped_invalid_pgn']}"
            )
        if stats["skipped_too_short"]:
            self.stdout.write(
                f"    - demasiado cortas: {stats['skipped_too_short']}"
            )
        if stats["skipped_no_positions"]:
            self.stdout.write(
                f"    - sin posiciones analizables: "
                f"{stats['skipped_no_positions']}"
            )
        self.stdout.write(f"  Posiciones analizadas: {stats['positions']}")
        self.stdout.write(
            f"  Jugadas aceptables almacenadas: {stats['acceptable']}"
        )
        self.stdout.write(f"  Tiempo total: {minutes}m {seconds}s")
