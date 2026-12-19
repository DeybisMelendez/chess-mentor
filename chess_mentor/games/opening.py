"""
Árbol/grafo de aperturas a partir de las partidas del usuario.

Las posiciones se identifican con el hash Zobrist de ``python-chess``, que
tiene en cuenta la colocación de piezas, el turno, los derechos de enroque y
la captura al paso efectiva; ignora los contadores de medio movimiento y de
jugada. Así, dos secuencias distintas que transponen a la misma posición
comparten nodo y una partida no se cuenta dos veces en ese nodo.
"""

import chess
import chess.polyglot
from django.conf import settings

from .stats import score

DEFAULT_MAX_PLY = 30


def position_key(board):
    """Clave Zobrist de la posición (sin contadores de jugada)."""
    return hex(chess.polyglot.zobrist_hash(board))


def initial_key():
    return position_key(chess.Board())


def _new_node(key, fen, path=None):
    return {
        "key": key,
        "fen": fen,
        "path": list(path or []),
        "games": set(),
        "wins": 0,
        "draws": 0,
        "losses": 0,
        "opp_sum": 0,
        "opp_count": 0,
        "edges": {},
    }


def _opponent_rating(game):
    if game["user_color"] == "w":
        return game.get("black_rating")
    return game.get("white_rating")


def _add_result(target, game):
    result = game.get("result")
    if result == "win":
        target["wins"] += 1
    elif result == "draw":
        target["draws"] += 1
    elif result == "loss":
        target["losses"] += 1
    opponent = _opponent_rating(game)
    if opponent:
        target["opp_sum"] += int(opponent)
        target["opp_count"] += 1


def build_tree(games, max_ply=None):
    """
    Construye el grafo de posiciones a partir de una lista de partidas.

    ``games`` es un iterable de diccionarios con ``id``, ``moves`` (UCI),
    ``result``, ``user_color``, ``white_rating`` y ``black_rating``.

    Devuelve ``{clave_zobrist: nodo}``. Cada nodo incluye sus partidas únicas,
    resultados y aristas (continuaciones) con sus propios agregados.
    """
    if max_ply is None:
        max_ply = getattr(settings, "CHESS_OPENING_MAX_PLY", DEFAULT_MAX_PLY)

    nodes = {}
    root_key = initial_key()
    root_fen = chess.Board().fen()

    for game in games:
        game_id = game["id"]
        board = chess.Board()
        path_san = []

        # La posición inicial cuenta para todas las partidas.
        root = nodes.get(root_key)
        if root is None:
            root = _new_node(root_key, root_fen, [])
            nodes[root_key] = root
        if game_id not in root["games"]:
            root["games"].add(game_id)
            _add_result(root, game)

        for uci in (game.get("moves") or [])[:max_ply]:
            try:
                move = chess.Move.from_uci(uci)
            except (ValueError, AttributeError, TypeError):
                break
            if move not in board.legal_moves:
                break

            parent_fen = board.fen()
            parent_key = position_key(board)
            try:
                san = board.san(move)
            except (ValueError, AssertionError):
                san = uci
            board.push(move)
            child_key = position_key(board)
            child_fen = board.fen()

            parent = nodes.get(parent_key)
            if parent is None:
                parent = _new_node(parent_key, parent_fen, path_san)
                nodes[parent_key] = parent
            child = nodes.get(child_key)
            if child is None:
                child = _new_node(
                    child_key, child_fen, path_san + [san]
                )
                nodes[child_key] = child

            if game_id not in child["games"]:
                child["games"].add(game_id)
                _add_result(child, game)

            edge = parent["edges"].get(uci)
            if edge is None:
                edge = {
                    "uci": uci,
                    "san": san,
                    "key": child_key,
                    "games": set(),
                    "wins": 0,
                    "draws": 0,
                    "losses": 0,
                    "opp_sum": 0,
                    "opp_count": 0,
                }
                parent["edges"][uci] = edge
            if game_id not in edge["games"]:
                edge["games"].add(game_id)
                _add_result(edge, game)

            path_san.append(san)

    return nodes


def _stats_dict(source):
    games = len(source["games"])
    avg_opp = (
        round(source["opp_sum"] / source["opp_count"], 1)
        if source["opp_count"]
        else None
    )
    return {
        "games": games,
        "wins": source["wins"],
        "draws": source["draws"],
        "losses": source["losses"],
        "score": score(source["wins"], source["draws"], games),
        "avg_opp_rating": avg_opp,
    }


def serialize_node(nodes, key):
    """Convierte un nodo del árbol en un diccionario serializable (estadísticas y continuaciones)."""
    node = nodes.get(key)
    if node is None:
        return None

    continuations = []
    for edge in node["edges"].values():
        data = {
            "uci": edge["uci"],
            "san": edge["san"],
            "key": edge["key"],
            "game_ids": sorted(edge["games"]),
        }
        data.update(_stats_dict(edge))
        continuations.append(data)
    continuations.sort(key=lambda item: (-item["games"], item["san"]))

    return {
        "key": key,
        "fen": node["fen"],
        "game_ids": sorted(node["games"]),
        "stats": _stats_dict(node),
        "continuations": continuations,
    }


def replay_position(moves_uci):
    """
    Reproduce una secuencia de jugadas UCI desde la posición inicial.

    Devuelve ``(board, key, sans)`` donde ``sans`` es la secuencia en notación
    algebraica. Lanza ``ValueError`` si alguna jugada es inválida o ilegal.
    """
    board = chess.Board()
    sans = []
    for uci in moves_uci or []:
        try:
            move = chess.Move.from_uci(uci)
        except (ValueError, AttributeError, TypeError):
            raise ValueError("Jugada inválida.")
        if move not in board.legal_moves:
            raise ValueError("Jugada ilegal.")
        try:
            san = board.san(move)
        except (ValueError, AssertionError):
            san = uci
        board.push(move)
        sans.append(san)
    return board, position_key(board), sans
