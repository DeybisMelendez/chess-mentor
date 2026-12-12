"""
Análisis con Stockfish para Chess Solitaire (solo preparación offline).

Este módulo NO se usa durante el entrenamiento: el servidor web únicamente
consulta la base de datos ya preparada. Aquí vive todo lo que necesita el
comando ``prepare_solitaire_games``:

- Abrir y configurar un motor UCI.
- Analizar una posición con MultiPV.
- Calcular el CPL de las jugadas y del movimiento histórico.
- Construir el catálogo de jugadas aceptables según un umbral de CPL.
"""

import chess
import chess.engine

from .solitaire_evaluation import compute_cpl, score_to_cp


class StockfishError(Exception):
    """Error al iniciar o comunicarse con el motor Stockfish."""


def _split_engine_name(full_name):
    """
    Separa un nombre de motor como ``Stockfish 16`` en nombre y versión.

    Si no se reconoce una versión numérica, la versión queda vacía.
    """
    full_name = (full_name or "").strip()
    if not full_name:
        return "", ""

    parts = full_name.rsplit(" ", 1)
    if len(parts) == 2 and parts[1].isdigit():
        return parts[0], parts[1]
    return full_name, ""


class StockfishAnalyzer:
    """
    Envoltorio de ``chess.engine.SimpleEngine`` configurado para MultiPV.

    Se usa como context manager::

        with StockfishAnalyzer(path, multipv=10, depth=20) as analyzer:
            result = analyzer.analyse(board)
    """

    def __init__(
        self,
        path,
        multipv=10,
        depth=20,
        time_limit=None,
        threads=1,
        hash_size=256,
    ):
        self.path = path
        self.multipv = max(1, int(multipv))
        self.depth = int(depth)
        self.time_limit = time_limit
        self.threads = threads
        self.hash_size = hash_size

        self.engine = None
        self.name = ""
        self.version = ""
        self.author = ""

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------
    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc_info):
        self.close()

    def open(self):
        """Inicia el motor y aplica la configuración de hilos y hash."""
        try:
            self.engine = chess.engine.SimpleEngine.popen_uci(self.path)
        except (OSError, chess.engine.EngineError) as exc:
            raise StockfishError(
                f"No se pudo iniciar Stockfish en '{self.path}': {exc}"
            ) from exc

        options = {}
        if self.threads:
            options["Threads"] = int(self.threads)
        if self.hash_size:
            options["Hash"] = int(self.hash_size)
        if options:
            try:
                self.engine.configure(options)
            except chess.engine.EngineError as exc:
                raise StockfishError(
                    f"Stockfish no aceptó la configuración: {exc}"
                ) from exc

        self.name = self.engine.id.get("name", "")
        self.author = self.engine.id.get("author", "")
        self.name, self.version = _split_engine_name(self.name)

    def close(self):
        if self.engine is not None:
            try:
                self.engine.quit()
            except chess.engine.EngineTerminatedError:
                pass
            self.engine = None

    # ------------------------------------------------------------------
    # Análisis
    # ------------------------------------------------------------------
    def _limit(self):
        """Construye el límite de búsqueda (profundidad y, opcional, tiempo)."""
        if self.time_limit:
            return chess.engine.Limit(
                depth=self.depth,
                time=float(self.time_limit),
            )
        return chess.engine.Limit(depth=self.depth)

    def analyse(self, board):
        """
        Analiza una posición con MultiPV.

        Devuelve las líneas normalizadas a la perspectiva del bando que mueve,
        con su CPL calculado.
        """
        infos = self.engine.analyse(
            board, self._limit(), multipv=self.multipv
        )

        side = board.turn
        lines = []
        for info in infos:
            pv = info.get("pv") or []
            if not pv:
                continue

            score = info["score"].pov(side)
            lines.append(
                {
                    "move": pv[0],
                    "cp": score_to_cp(score),
                    "pv": pv,
                    "depth": info.get("depth"),
                }
            )

        if not lines:
            raise StockfishError(
                "Stockfish no devolvió ninguna línea para la posición."
            )

        # Orden defensivo: la mejor primera.
        lines.sort(key=lambda line: line["cp"], reverse=True)
        best_cp = lines[0]["cp"]
        for line in lines:
            line["cpl"] = compute_cpl(best_cp, line["cp"])

        return {
            "lines": lines,
            "best": lines[0],
            "depth": lines[0].get("depth"),
        }

    def analyse_move(self, board, move):
        """
        Analiza un único movimiento legal (raíz restringida).

        Se usa para conocer la evaluación del movimiento histórico cuando no
        aparece entre las líneas de MultiPV.
        """
        infos = self.engine.analyse(
            board,
            self._limit(),
            multipv=1,
            root_moves=[move],
        )
        info = infos[0]
        score = info["score"].pov(board.turn)
        pv = info.get("pv") or [move]
        return {
            "move": move,
            "cp": score_to_cp(score),
            "pv": pv,
            "depth": info.get("depth"),
        }


def analyse_position(analyzer, board, historical_move, cpl_threshold):
    """
    Analiza la posición anterior al movimiento histórico.

    Devuelve un diccionario con la mejor jugada, la evaluación del movimiento
    histórico y el catálogo de jugadas aceptables (CPL <= umbral).

    El movimiento histórico se conserva SIEMPRE, aunque su CPL supere el
    umbral; simplemente no formará parte del catálogo de aceptables.
    """
    result = analyzer.analyse(board)
    lines = result["lines"]
    best = result["best"]
    best_cp = best["cp"]

    # --- Movimiento histórico ---
    historical_line = next(
        (line for line in lines if line["move"] == historical_move),
        None,
    )
    if historical_line is None:
        extra = analyzer.analyse_move(board, historical_move)
        historical_line = {
            "move": historical_move,
            "cp": extra["cp"],
            "pv": extra["pv"],
            "depth": extra["depth"],
        }

    historical_cpl = compute_cpl(best_cp, historical_line["cp"])

    # --- Catálogo de jugadas aceptables ---
    acceptable = []
    seen_moves = set()
    for line in lines:
        if line["cpl"] <= cpl_threshold:
            acceptable.append(line)
            seen_moves.add(line["move"])

    # El histórico puede ser aceptable sin estar en MultiPV.
    if (
        historical_move not in seen_moves
        and historical_cpl <= cpl_threshold
    ):
        acceptable.append(
            {
                "move": historical_move,
                "cp": historical_line["cp"],
                "cpl": historical_cpl,
                "pv": historical_line["pv"],
                "depth": historical_line["depth"],
            }
        )

    def _move_san(move):
        try:
            return board.san(move)
        except ValueError:
            return move.uci()

    def _pv_san(pv):
        try:
            return board.variation_san(pv)
        except ValueError:
            return " ".join(move.uci() for move in pv)

    return {
        "best_move": best["move"],
        "best_cp": best_cp,
        "depth": result["depth"],
        "historical_move": historical_move,
        "historical_cp": historical_line["cp"],
        "historical_cpl": historical_cpl,
        "acceptable": [
            {
                "move": item["move"],
                "san": _move_san(item["move"]),
                "cp": item["cp"],
                "cpl": item["cpl"],
                "pv_san": _pv_san(item["pv"]),
            }
            for item in acceptable
        ],
        "best_san": _move_san(best["move"]),
        "historical_san": _move_san(historical_move),
    }
