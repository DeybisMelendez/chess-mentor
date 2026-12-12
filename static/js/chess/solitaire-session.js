/**
 * Máquina de estados del tablero de Chess Solitaire.
 *
 * A diferencia de `PuzzleSession`, aquí el usuario NO fija la línea: propone
 * una jugada ("guess"), el servidor la clasifica y luego se revelan la jugada
 * histórica del gran maestro y la respuesta del rival, que siempre siguen la
 * partida original.
 *
 * Este módulo solo se ocupa del tablero y la animación del revelado; la
 * validación y las evaluaciones vienen del servidor.
 */

import { Engine } from "./engine.js";
import { Board } from "./board.js";
import { getPromotionPiece } from "./promotion.js";
import { playSound, soundKindForMove, unlockAudio } from "./sound.js";

/** Retraso entre movimientos del revelado, en milisegundos. */
const REVEAL_DELAY = 650;

export class SolitaireSession {
  /**
   * @param {object} options
   * @param {HTMLElement|string} options.board - Elemento `<chess-board>`.
   * @param {string} options.fen - Posición actual.
   * @param {"w"|"b"} options.userTurn - Color del usuario.
   * @param {HTMLElement} [options.statusEl]
   * @param {HTMLElement} [options.turnEl]
   * @param {HTMLElement} [options.promotionSelect]
   * @param {number} [options.revealDelay]
   */
  constructor(options) {
    this.board = new Board(options.board);
    this.engine = new Engine(options.fen);
    this.userTurn = options.userTurn === "b" ? "b" : "w";
    this.statusEl = options.statusEl || null;
    this.turnEl = options.turnEl || null;
    this.promotionSelect = options.promotionSelect || null;
    this.revealDelay =
      options.revealDelay !== undefined
        ? options.revealDelay
        : REVEAL_DELAY;

    /** Bloquea el tablero mientras se revela o se espera al servidor. */
    this.locked = false;

    /** La partida terminó. */
    this.finished = false;

    /** Escuchadores de eventos. */
    this._listeners = {};
  }

  /* ------------------------------------------------------------------
   * Eventos
   * ------------------------------------------------------------------ */
  on(type, handler) {
    if (!this._listeners[type]) {
      this._listeners[type] = [];
    }
    this._listeners[type].push(handler);
    return this;
  }

  _emit(type, payload) {
    (this._listeners[type] || []).forEach((handler) => handler(payload));
  }

  /* ------------------------------------------------------------------
   * Interfaz
   * ------------------------------------------------------------------ */
  setStatus(text) {
    if (this.statusEl) {
      this.statusEl.textContent = text;
    }
  }

  _colorLabel() {
    return this.userTurn === "w" ? "Blancas" : "Negras";
  }

  updateTurn() {
    if (!this.turnEl) return;
    if (this.finished) {
      this.turnEl.textContent = "Partida terminada";
    } else if (this.locked) {
      this.turnEl.textContent = "El rival juega…";
    } else {
      this.turnEl.textContent = `Tu turno (${this._colorLabel()})`;
    }
  }

  /** Vuelve a habilitar el tablero tras un error del servidor. */
  unlock() {
    this.locked = false;
    this.updateTurn();
  }

  /* ------------------------------------------------------------------
   * Ciclo de vida
   * ------------------------------------------------------------------ */
  start() {
    this.setStatus("Encuentra la mejor continuación");
    this.updateTurn();

    this.board.on("drag-start", (event) => this._handleDragStart(event));
    this.board.on("drop", (event) => this._handleDrop(event));

    if (this.engine.isGameOver()) {
      this.finished = true;
      this.locked = true;
      this.updateTurn();
    }
  }

  /* ------------------------------------------------------------------
   * Eventos del tablero
   * ------------------------------------------------------------------ */
  _handleDragStart(event) {
    unlockAudio();

    if (this.locked || this.finished || this.engine.isGameOver()) {
      event.preventDefault();
      return;
    }

    const piece = event.detail.piece || "";
    const isOpponentPiece =
      (this.userTurn === "w" && piece.startsWith("b")) ||
      (this.userTurn === "b" && piece.startsWith("w"));

    if (isOpponentPiece) {
      event.preventDefault();
    }
  }

  _handleDrop(event) {
    const { source, target, setAction } = event.detail;

    if (
      this.locked ||
      this.finished ||
      this.engine.isGameOver() ||
      this.engine.turn() !== this.userTurn
    ) {
      setAction("snapback");
      return;
    }

    const promotion = getPromotionPiece(this.promotionSelect);

    // Se prueba la jugada para validarla y obtener su notación; como la
    // partida sigue la línea histórica, se deshace y se hace snapback.
    const guess = this.engine.move({ from: source, to: target, promotion });
    if (!guess) {
      setAction("snapback");
      this._emit("illegal", { source, target });
      return;
    }

    const uci = guess.from + guess.to + (guess.promotion || "");
    const san = guess.san;

    this.engine.undo();
    setAction("snapback");

    this.locked = true;
    this.updateTurn();
    this._emit("guess", { uci, san });
  }

  /* ------------------------------------------------------------------
   * Revelado
   * ------------------------------------------------------------------ */
  /**
   * Anima el revelado y deja el tablero listo para el siguiente turno.
   *
   * @param {Array<{uci: string, kind: string}>} reveal
   * @param {string|null} nextFen
   * @param {boolean} finished
   */
  async applyReveal(reveal, nextFen, finished) {
    this.locked = true;
    this.updateTurn();

    for (let i = 0; i < reveal.length; i += 1) {
      await this._delay(i === 0 ? 250 : this.revealDelay);

      const move = this.engine.moveFromNotation(reveal[i].uci);
      if (!move) continue;

      this.board.setPosition(this.engine.fen(), true);
      this.board.highlight(
        move.from,
        move.to,
        reveal[i].kind === "opponent" ? "opponent" : "player",
      );
      playSound(soundKindForMove(move, this.engine));
    }

    if (nextFen) {
      this.board.setPosition(nextFen, true);
      this.engine = new Engine(nextFen);
    }

    this.finished = Boolean(finished);
    this.locked = this.finished;

    if (this.finished) {
      this.setStatus("Partida terminada");
    } else {
      this.setStatus("Encuentra la mejor continuación");
    }
    this.updateTurn();

    this._emit("reveal-done", { finished: this.finished });
  }

  _delay(ms) {
    return new Promise((resolve) => {
      window.setTimeout(resolve, ms);
    });
  }
}
