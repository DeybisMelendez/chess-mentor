"""
Pruebas de Chess Solitaire.

No requieren Stockfish: el comando de preparación se prueba con un motor
simulado. La base externa se crea en un directorio temporal.
"""

import io
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path
from unittest import mock

import chess
import chess.engine
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase, override_settings

from .models import SolitaireAttempt, SolitaireSession
from .solitaire_evaluation import (
    MATE_BASE,
    UNREGISTERED_CPL_MARGIN,
    classify,
    compute_cpl,
    estimate_unregistered_cpl,
    mate_note,
    score_to_cp,
)
from .solitaire_repository import DB_FILENAME, SolitaireDB, create_schema
from .solitaire_service import (
    SolitaireError,
    build_page_context,
    process_guess,
    select_color,
    session_stats,
    start_session,
)

User = get_user_model()

# Apertura Ruy López. 20 plies: el entrenamiento empieza en el ply 16.
OPENING_MOVES = [
    "e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "b5a4", "g8f6",
    "e1g1", "f8e7", "f1e1", "b7b5", "a4b3", "d7d6", "c2c3", "e8g8",
    "h2h3", "c6b8", "d2d4", "b8d7",
]


def fen_at(ply):
    board = chess.Board()
    for uci in OPENING_MOVES[:ply]:
        board.push(chess.Move.from_uci(uci))
    return board.fen()


def san_at(ply):
    board = chess.Board()
    for uci in OPENING_MOVES[:ply]:
        board.push(chess.Move.from_uci(uci))
    return board.san(chess.Move.from_uci(OPENING_MOVES[ply]))


def insert_game(conn, result="1-0", total_plies=20, fingerprint=None):
    cursor = conn.execute(
        "INSERT INTO games (white_player, black_player, event, date, year, "
        "round, result, opening, eco, source, pgn, total_plies, rnd, "
        "analysis_run_id, imported_at, fingerprint) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "White Player", "Black Player", "Test", "2024.01.01", 2024,
            "1", result, "", "C60", "", "1. e4", total_plies, 1, None,
            "2024-01-01T00:00:00", fingerprint or f"fp-{result}-{total_plies}",
        ),
    )
    return cursor.lastrowid


def insert_position(
    conn, game_id, ply, side, best_uci=None, historical_cpl=None,
):
    cursor = conn.execute(
        "INSERT INTO positions (game_id, ply, fen, side_to_move, "
        "historical_move_uci, historical_move_san, evaluation_before, "
        "historical_evaluation, historical_cpl, best_move_uci, "
        "best_evaluation, analysis_depth) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            game_id,
            ply,
            fen_at(ply),
            side,
            OPENING_MOVES[ply],
            san_at(ply),
            None if best_uci is None else 30,
            None if best_uci is None else 30,
            historical_cpl,
            best_uci,
            None if best_uci is None else 30,
            None if best_uci is None else 10,
        ),
    )
    return cursor.lastrowid


def build_white_win_db(path):
    """Base mínima con una partida ganada por blancas y cuatro posiciones."""
    conn = sqlite3.connect(path)
    create_schema(conn)
    game_id = insert_game(conn, result="1-0", total_plies=20)

    pos16 = insert_position(conn, game_id, 16, "w", "h2h3", 0)
    insert_position(conn, game_id, 17, "b")  # turno del rival
    pos18 = insert_position(conn, game_id, 18, "w", "d2d4", 0)
    insert_position(conn, game_id, 19, "b")

    conn.execute(
        "INSERT INTO acceptable_moves (position_id, move_uci, move_san, "
        "evaluation, cpl, pv) VALUES (?, ?, ?, ?, ?, ?)",
        (pos16, "h2h3", "h3", 30, 0, ""),
    )
    conn.execute(
        "INSERT INTO acceptable_moves (position_id, move_uci, move_san, "
        "evaluation, cpl, pv) VALUES (?, ?, ?, ?, ?, ?)",
        (pos16, "d2d4", "d4", 22, 8, ""),
    )
    conn.execute(
        "INSERT INTO acceptable_moves (position_id, move_uci, move_san, "
        "evaluation, cpl, pv) VALUES (?, ?, ?, ?, ?, ?)",
        (pos16, "a2a4", "a4", -30, 60, ""),
    )
    conn.execute(
        "INSERT INTO acceptable_moves (position_id, move_uci, move_san, "
        "evaluation, cpl, pv) VALUES (?, ?, ?, ?, ?, ?)",
        (pos18, "d2d4", "d4", 30, 0, ""),
    )
    conn.execute(
        "INSERT INTO acceptable_moves (position_id, move_uci, move_san, "
        "evaluation, cpl, pv) VALUES (?, ?, ?, ?, ?, ?)",
        (pos18, "a2a4", "a4", 25, 5, ""),
    )
    conn.commit()
    conn.close()


class SolitaireEvaluationTests(TestCase):
    def test_compute_cpl(self):
        self.assertEqual(compute_cpl(100, 70), 30)
        self.assertEqual(compute_cpl(100, 100), 0)
        self.assertEqual(compute_cpl(100, 130), 0)

    def test_classify_thresholds(self):
        self.assertEqual(classify(0)[0], "excellent")
        self.assertEqual(classify(10)[0], "excellent")
        self.assertEqual(classify(11)[0], "very_good")
        self.assertEqual(classify(25)[0], "very_good")
        self.assertEqual(classify(26)[0], "good")
        self.assertEqual(classify(50)[0], "good")
        self.assertEqual(classify(51)[0], "inaccuracy")
        self.assertEqual(classify(100)[0], "inaccuracy")
        self.assertEqual(classify(101)[0], "mistake")
        self.assertEqual(classify(300)[0], "mistake")
        self.assertEqual(classify(301)[0], "blunder")
        self.assertEqual(classify(None)[0], "unregistered")

    def test_mate_note(self):
        # La mejor era mate y la jugada no da mate.
        self.assertEqual(
            mate_note(99997, 150), "Te pierde un mate forzado"
        )
        # La mejor evitaba el mate y la jugada lo permite.
        self.assertEqual(mate_note(150, -99997), "Permite mate")
        # Ambas son mate: no hay nota.
        self.assertIsNone(mate_note(99997, 99995))
        # Sin datos: no hay nota.
        self.assertIsNone(mate_note(None, 100))

    def test_estimate_unregistered_cpl(self):
        self.assertEqual(
            estimate_unregistered_cpl(100),
            100 + UNREGISTERED_CPL_MARGIN,
        )
        self.assertIsNone(estimate_unregistered_cpl(None))

    def test_score_to_cp_white_perspective(self):
        score = chess.engine.PovScore(chess.engine.Cp(50), chess.WHITE)
        self.assertEqual(score_to_cp(score.pov(chess.WHITE)), 50)

    def test_score_to_cp_black_perspective(self):
        # +50 para blancas equivale a -50 para negras.
        score = chess.engine.PovScore(chess.engine.Cp(50), chess.WHITE)
        self.assertEqual(score_to_cp(score.pov(chess.BLACK)), -50)

    def test_score_to_cp_mate(self):
        mate_for_white = chess.engine.PovScore(
            chess.engine.Mate(3), chess.WHITE
        )
        self.assertEqual(
            score_to_cp(mate_for_white.pov(chess.WHITE)),
            MATE_BASE - 3,
        )
        self.assertEqual(
            score_to_cp(mate_for_white.pov(chess.BLACK)),
            -(MATE_BASE - 3),
        )


class FakeLinesAnalyzer:
    """Analizador falso que devuelve tres líneas de MultiPV."""

    def analyse(self, board):
        moves = list(board.legal_moves)[:3]
        lines = [
            {
                "move": moves[0],
                "cp": 100,
                "cpl": 0,
                "pv": [moves[0]],
                "depth": 10,
            },
            {
                "move": moves[1],
                "cp": 60,
                "cpl": 40,
                "pv": [moves[1]],
                "depth": 10,
            },
            {
                "move": moves[2],
                "cp": -100,
                "cpl": 200,
                "pv": [moves[2]],
                "depth": 10,
            },
        ]
        return {"lines": lines, "best": lines[0], "depth": 10}

    def analyse_move(self, board, move):
        return {"move": move, "cp": 0, "pv": [move], "depth": 10}


class SolitaireAnalysisTests(TestCase):
    def test_analyse_position_stores_all_lines_and_historical(self):
        from .solitaire_analysis import analyse_position

        board = chess.Board()
        historical = list(board.legal_moves)[-1]
        result = analyse_position(FakeLinesAnalyzer(), board, historical)

        # 3 líneas de MultiPV + la histórica (que no estaba entre ellas).
        self.assertEqual(len(result["acceptable"]), 4)
        cpls = sorted(item["cpl"] for item in result["acceptable"])
        self.assertEqual(cpls, [0, 40, 100, 200])


class SolitaireRepositoryTests(TestCase):
    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        self.db_path = self.tmpdir / DB_FILENAME
        build_white_win_db(self.db_path)
        SolitaireDB._conn = None

    def tearDown(self):
        SolitaireDB._conn = None
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_not_available_without_file(self):
        db = SolitaireDB(self.tmpdir / "missing.sqlite3")
        self.assertFalse(db.is_available())
        self.assertIsNone(db.get_random_game())

    def test_random_game_and_positions(self):
        db = SolitaireDB(self.db_path)
        self.assertTrue(db.is_available())
        self.assertEqual(db.count_games(), 1)

        game = db.get_random_game()
        self.assertEqual(game["result"], "1-0")

        position = db.get_position(game["id"], 16)
        self.assertEqual(position["side_to_move"], "w")
        self.assertEqual(position["historical_move_uci"], "h2h3")

        acceptable = db.get_acceptable_moves(position["id"])
        self.assertEqual(len(acceptable), 3)

    def test_played_positions_range(self):
        db = SolitaireDB(self.db_path)
        played = db.get_played_positions(1, 16, 17)
        self.assertEqual([row["ply"] for row in played], [16, 17])


class SolitaireServiceTests(TestCase):
    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        self.db_path = self.tmpdir / DB_FILENAME
        build_white_win_db(self.db_path)
        SolitaireDB._conn = None
        self.override = override_settings(BASE_DIR=self.tmpdir)
        self.override.enable()
        self.user = User.objects.create_user("tester", password="x")

    def tearDown(self):
        SolitaireDB._conn = None
        self.override.disable()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_select_color(self):
        self.assertEqual(select_color("1-0"), "w")
        self.assertEqual(select_color("0-1"), "b")

        class FakeRng:
            def choice(self, options):
                return "b"

        self.assertEqual(select_color("1/2-1/2", rng=FakeRng()), "b")

    def test_start_session_white(self):
        session = start_session(self.user)
        self.assertEqual(session.user_color, "w")
        self.assertEqual(session.current_ply, 16)
        self.assertTrue(session.is_active)

    def test_build_page_context(self):
        session = start_session(self.user)
        context = build_page_context(session)
        self.assertEqual(context["ply"], 16)
        self.assertEqual(context["user_color"], "w")
        self.assertEqual(context["orientation"], "white")
        self.assertEqual(context["game"]["white_player"], "White Player")

    def test_process_guess_acceptable(self):
        session = start_session(self.user)
        context = build_page_context(session)
        position_id = context["position"]["id"]

        result = process_guess(session, position_id, "d2d4")
        self.assertTrue(result["is_acceptable"])
        self.assertFalse(result["is_historical"])
        self.assertEqual(result["cpl"], 8)
        self.assertEqual(result["classification"], "excellent")
        self.assertEqual(session.current_ply, 18)
        self.assertFalse(result["finished"])
        self.assertEqual(SolitaireAttempt.objects.count(), 1)

    def test_process_guess_historical(self):
        session = start_session(self.user)
        position_id = build_page_context(session)["position"]["id"]
        result = process_guess(session, position_id, "h2h3")
        self.assertTrue(result["is_historical"])
        self.assertTrue(result["is_acceptable"])
        self.assertEqual(result["cpl"], 0)

    def test_process_guess_estimated(self):
        # a2a3 está fuera del catálogo: se estima a partir de la peor
        # jugada analizada (a2a4, CPL 60) + el margen (25) = 85.
        session = start_session(self.user)
        position_id = build_page_context(session)["position"]["id"]
        result = process_guess(session, position_id, "a2a3")
        self.assertFalse(result["is_acceptable"])
        self.assertFalse(result["is_historical"])
        self.assertTrue(result["is_estimated"])
        self.assertEqual(result["cpl"], 60 + UNREGISTERED_CPL_MARGIN)
        self.assertEqual(result["classification"], "inaccuracy")

    def test_catalog_move_above_threshold_not_acceptable(self):
        # a2a4 está en el catálogo (top-10) pero con CPL 60: recibe
        # clasificación real, pero no cuenta como "aceptable".
        session = start_session(self.user)
        position_id = build_page_context(session)["position"]["id"]
        result = process_guess(session, position_id, "a2a4")
        self.assertFalse(result["is_acceptable"])
        self.assertEqual(result["cpl"], 60)
        self.assertEqual(result["classification"], "inaccuracy")

    def test_process_guess_illegal(self):
        session = start_session(self.user)
        position_id = build_page_context(session)["position"]["id"]
        with self.assertRaises(SolitaireError):
            process_guess(session, position_id, "e2e5")

    def test_process_guess_out_of_turn(self):
        session = start_session(self.user)
        context = build_page_context(session)
        # Se intenta jugar sobre una posición que no corresponde al turno.
        future = SolitaireDB().get_position(session.game_id, 18)
        with self.assertRaises(SolitaireError):
            process_guess(session, future["id"], "d2d4")
        with self.assertRaises(SolitaireError):
            process_guess(session, context["position"]["id"], "not-a-move")

    def test_process_guess_finishes_game(self):
        session = start_session(self.user)
        position_id = build_page_context(session)["position"]["id"]
        process_guess(session, position_id, "d2d4")

        # Segundo (y último) turno del usuario en el ply 18.
        position_id = build_page_context(session)["position"]["id"]
        result = process_guess(session, position_id, "d2d4")
        self.assertTrue(result["finished"])
        self.assertEqual(session.status, SolitaireSession.STATUS_COMPLETED)
        self.assertIsNotNone(session.finished_at)

    def test_session_stats(self):
        session = start_session(self.user)
        position_id = build_page_context(session)["position"]["id"]
        process_guess(session, position_id, "d2d4")
        stats = session_stats(session)
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["acceptable"], 1)
        self.assertEqual(stats["counts"]["excellent"], 1)
        self.assertEqual(stats["avg_cpl"], 8)


class FakeAnalyzer:
    name = "FakeFish"
    version = "1.0"
    author = "tests"

    def __init__(self, *args, **kwargs):
        pass

    def open(self):
        pass

    def close(self):
        pass


def fake_analyse_position(analyzer, board, historical_move):
    san = board.san(historical_move)
    return {
        "best_move": historical_move,
        "best_cp": 30,
        "depth": 10,
        "historical_move": historical_move,
        "historical_cp": 30,
        "historical_cpl": 0,
        "acceptable": [
            {
                "move": historical_move,
                "san": san,
                "cp": 30,
                "cpl": 0,
                "pv_san": san,
            }
        ],
        "best_san": san,
        "historical_san": san,
    }


VALID_PGN = """[Event "Test"]
[Site "?"]
[Date "2024.01.01"]
[Round "1"]
[White "A"]
[Black "B"]
[Result "1-0"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5
7. Bb3 d6 8. c3 O-O 9. h3 Nb8 10. d4 Nbd7 1-0
"""

SHORT_PGN = """[Event "Short"]
[Result "1-0"]

1. e4 e5 2. Nf3 Nc6 1-0
"""

INVALID_RESULT_PGN = """[Event "No result"]
[Result "*"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5
7. Bb3 d6 8. c3 O-O 9. h3 Nb8 10. d4 Nbd7 *
"""

ILLEGAL_PGN = """[Event "Illegal"]
[Result "1-0"]

1. e4 e5 2. Ke3 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0
"""


class PrepareSolitaireCommandTests(TestCase):
    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        self.db_path = self.tmpdir / DB_FILENAME
        self.pgn_path = self.tmpdir / "games.pgn"
        self.pgn_path.write_text(VALID_PGN, encoding="utf-8")
        self.stockfish = self.tmpdir / "stockfish"
        self.stockfish.write_text("#!/bin/sh\n", encoding="utf-8")
        self.stockfish.chmod(0o755)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _run(self, **kwargs):
        module = "chess_mentor.management.commands.prepare_solitaire_games"
        with mock.patch(f"{module}.StockfishAnalyzer", FakeAnalyzer), \
                mock.patch(f"{module}.analyse_position",
                           fake_analyse_position):
            out = io.StringIO()
            call_command(
                "prepare_solitaire_games",
                pgn=str(self.pgn_path),
                stockfish=str(self.stockfish),
                db=str(self.db_path),
                depth=8,
                multipv=4,
                stdout=out,
            )
        return out.getvalue()

    def _query(self, sql, params=()):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, params).fetchall()
        conn.close()
        return rows

    def test_import_valid_game(self):
        output = self._run()
        self.assertIn("Partidas importadas: 1", output)

        games = self._query("SELECT * FROM games")
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0]["result"], "1-0")
        self.assertEqual(games[0]["opening"], "")

        positions = self._query(
            "SELECT * FROM positions ORDER BY ply"
        )
        # Se almacenan todas las posiciones desde el ply 16.
        self.assertEqual(positions[0]["ply"], 16)
        self.assertEqual(len(positions), 4)

        analyzed = self._query(
            "SELECT * FROM positions WHERE evaluation_before IS NOT NULL"
        )
        # Gana blancas: solo se analizan los turnos de blancas (plies 16 y 18).
        self.assertEqual({row["ply"] for row in analyzed}, {16, 18})

        acceptable = self._query("SELECT * FROM acceptable_moves")
        self.assertEqual(len(acceptable), 2)

    def test_incremental_skips_duplicates(self):
        self._run()
        output = self._run()
        self.assertIn("duplicadas: 1", output)
        self.assertEqual(len(self._query("SELECT * FROM games")), 1)

    def test_force_reanalyze(self):
        self._run()
        module = "chess_mentor.management.commands.prepare_solitaire_games"
        with mock.patch(f"{module}.StockfishAnalyzer", FakeAnalyzer), \
                mock.patch(f"{module}.analyse_position",
                           fake_analyse_position):
            call_command(
                "prepare_solitaire_games",
                pgn=str(self.pgn_path),
                stockfish=str(self.stockfish),
                db=str(self.db_path),
                force_reanalyze=True,
                stdout=io.StringIO(),
            )
        self.assertEqual(len(self._query("SELECT * FROM games")), 1)
        self.assertEqual(len(self._query("SELECT * FROM analysis_runs")), 2)

    def test_skips_invalid_and_short_games(self):
        self.pgn_path.write_text(
            "\n\n".join(
                [VALID_PGN, SHORT_PGN, INVALID_RESULT_PGN, ILLEGAL_PGN]
            ),
            encoding="utf-8",
        )
        output = self._run()
        self.assertIn("Partidas encontradas: 4", output)
        self.assertIn("Partidas importadas: 1", output)
        self.assertIn("demasiado cortas: 1", output)
        self.assertIn("resultado inválido: 1", output)
        self.assertIn("PGN inválido: 1", output)
        self.assertEqual(len(self._query("SELECT * FROM games")), 1)

    def test_historical_move_preserved_even_if_not_acceptable(self):
        module = "chess_mentor.management.commands.prepare_solitaire_games"

        def analyse_without_acceptable(analyzer, board, move):
            san = board.san(move)
            return {
                "best_move": move,
                "best_cp": 100,
                "depth": 10,
                "historical_move": move,
                "historical_cp": 0,
                "historical_cpl": 100,
                "acceptable": [],
                "best_san": san,
                "historical_san": san,
            }

        with mock.patch(f"{module}.StockfishAnalyzer", FakeAnalyzer), \
                mock.patch(f"{module}.analyse_position",
                           analyse_without_acceptable):
            call_command(
                "prepare_solitaire_games",
                pgn=str(self.pgn_path),
                stockfish=str(self.stockfish),
                db=str(self.db_path),
                stdout=io.StringIO(),
            )

        positions = self._query(
            "SELECT * FROM positions WHERE evaluation_before IS NOT NULL"
        )
        self.assertTrue(positions)
        for row in positions:
            self.assertEqual(row["historical_cpl"], 100)
            self.assertTrue(row["historical_move_uci"])
        self.assertEqual(
            len(self._query("SELECT * FROM acceptable_moves")), 0
        )


class SolitaireViewTests(TestCase):
    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        self.db_path = self.tmpdir / DB_FILENAME
        build_white_win_db(self.db_path)
        SolitaireDB._conn = None
        self.override = override_settings(BASE_DIR=self.tmpdir)
        self.override.enable()
        self.user = User.objects.create_user("viewer", password="x")
        self.client = Client()
        self.client.force_login(self.user)

    def tearDown(self):
        SolitaireDB._conn = None
        self.override.disable()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_start_requires_login(self):
        anonymous = Client()
        response = anonymous.get("/solitaire/")
        self.assertEqual(response.status_code, 302)

    def test_start_renders(self):
        response = self.client.get("/solitaire/")
        self.assertEqual(response.status_code, 200)

    def test_submit_requires_active_session(self):
        response = self.client.post(
            "/solitaire/submit/",
            data=json.dumps({"position_id": 1, "move_uci": "d2d4"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_new_session_and_board(self):
        response = self.client.post("/solitaire/new/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SolitaireSession.objects.count(), 1)

        board = self.client.get("/solitaire/puzzle/")
        self.assertEqual(board.status_code, 200)

        session = SolitaireSession.objects.get()
        position_id = build_page_context(session)["position"]["id"]
        submit = self.client.post(
            "/solitaire/submit/",
            data=json.dumps(
                {"position_id": position_id, "move_uci": "d2d4"}
            ),
            content_type="application/json",
        )
        self.assertEqual(submit.status_code, 200)
        payload = submit.json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["result"]["classification"], "excellent")
        self.assertEqual(payload["result"]["historical_move_uci"], "h2h3")
        self.assertEqual(payload["result"]["best_move_uci"], "h2h3")
        self.assertTrue(payload["result"]["next_position_id"])

    def test_results_page_renders(self):
        self.client.post("/solitaire/new/")
        session = SolitaireSession.objects.get()
        response = self.client.get(f"/solitaire/results/{session.id}/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Clasificación")
