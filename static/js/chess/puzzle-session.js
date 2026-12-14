/**
 * Maquina de estados compartida por los modos de entrenamiento con puzzle.
 *
 * Los tres modos (ciclo semanal, entrenamiento libre y blitz tactics) siguen
 * exactamente el mismo flujo:
 *
 *   1. El rival juega la primera jugada de la solucion.
 *   2. El usuario arrastra una pieza.
 *   3. Se valida la jugada contra el motor y contra la solucion.
 *   4. Si es correcta, juega el rival. Si no, se revierte con snapback.
 *
 * Este modulo implementa ese flujo y notifica los eventos. Cada modo solo
 * aporta su propia logica: como se envia el resultado, que se muestra y que
 * botones existen.
 */

import { Engine } from "./engine.js";
import { Board } from "./board.js";
import { getPromotionPiece } from "./promotion.js";
import { playSound, soundKindForMove, unlockAudio } from "./sound.js";

/** Retraso antes de que juegue el rival, en milisegundos. */
const OPPONENT_DELAY = 600;

export class PuzzleSession {
  /**
   * @param {object} options
   * @param {HTMLElement|string} options.board - Elemento `<chess-board>`.
   * @param {string} options.fen - Posicion inicial en FEN.
   * @param {string[]} options.solution - Jugadas de la solucion en notacion
   *   corta (e2e4, e7e5, ...).
   * @param {HTMLElement} [options.statusEl] - Donde mostrar el estado.
   * @param {HTMLElement} [options.turnEl] - Donde mostrar de quien es el turno.
   * @param {HTMLElement} [options.promotionSelect] - Selector de promocion.
   * @param {number} [options.opponentDelay] - Retraso de la jugada del rival.
   */
  constructor(options) {
    this.board = new Board(options.board);
    this.engine = new Engine(options.fen);
    this.solution = options.solution || [];
    this.statusEl = options.statusEl || null;
    this.turnEl = options.turnEl || null;
    this.promotionSelect = options.promotionSelect || null;
    this.opponentDelay =
      options.opponentDelay !== undefined
        ? options.opponentDelay
        : OPPONENT_DELAY;

    /** Indice de la jugada que toca jugar. */
    this.moveIndex = 0;

    /** La sesion esta bloqueada (jugada del rival en curso o ya resuelta). */
    this.locked = false;

    /** El usuario ya fallo en este puzzle. */
    this.failed = false;

    /** Ya se envio el resultado al servidor. */
    this.submitted = false;

    /** Gestor del temporizador de la jugada del rival. */
    this._opponentTimer = null;

    /** Escuchadores de eventos, indexados por nombre. */
    this._listeners = {};
  }

  /* ------------------------------------------------------------------
   * Eventos
   * ------------------------------------------------------------------ */

  /**
   * Registra un escuchador de eventos de la sesion.
   *
   * Eventos disponibles:
   *   - "solved"        : el puzzle se completo correctamente.
   *   - "failed"        : el usuario ejecuto una jugada incorrecta.
   *   - "illegal"       : la jugada no era legal (no se penaliza).
   *   - "opponent-move" : el rival completo su jugada.
   *   - "submitted"     : se envio el resultado al servidor.
   *
   * @param {string} type
   * @param {Function} handler
   */
  on(type, handler) {
    if (!this._listeners[type]) {
      this._listeners[type] = [];
    }
    this._listeners[type].push(handler);
    return this;
  }

  /**
   * Emite un evento.
   *
   * @param {string} type
   * @param {*} payload
   */
  _emit(type, payload) {
    const handlers = this._listeners[type] || [];
    handlers.forEach((handler) => handler(payload));
  }

  /* ------------------------------------------------------------------
   * Utilidades de interfaz
   * ------------------------------------------------------------------ */

  /**
   * Muestra un mensaje de estado.
   *
   * @param {string} text
   */
  setStatus(text) {
    if (this.statusEl) {
      this.statusEl.textContent = text;
    }
  }

  /** Actualiza el indicador de turno. */
  updateTurn() {
    if (!this.turnEl) return;

    this.turnEl.textContent =
      this.engine.turn() === "w" ? "Juegan blancas" : "Juegan negras";
  }

  /* ------------------------------------------------------------------
   * Ciclo de vida
   * ------------------------------------------------------------------ */

  /**
   * Inicia la sesion: engancha los eventos del tablero, muestra el estado
   * inicial y programa la primera jugada del rival.
   */
  start() {
    this.setStatus("Resuelve el puzzle");
    this.updateTurn();

    this.board.on("drag-start", (e) => this._handleDragStart(e));
    this.board.on("drop", (e) => this._handleDrop(e));
    this.board.enableTapToMove();
    this.board.focus();

    // El rival empieza con la primera jugada de la solucion.
    this._scheduleOpponentMove();
  }

  /**
   * Cancela los temporizadores pendientes.
   */
  destroy() {
    if (this._opponentTimer) {
      clearTimeout(this._opponentTimer);
      this._opponentTimer = null;
    }
  }

  /**
   * Marca la sesion como enviada al servidor y bloquea el tablero.
   *
   * @param {boolean} solved - Resultado del puzzle.
   */
  markSubmitted(solved) {
    if (this.submitted) return;
    this.submitted = true;
    this.locked = true;
    this._emit("submitted", solved);
  }

  /* ------------------------------------------------------------------
   * Eventos del tablero
   * ------------------------------------------------------------------ */

  /**
   * Controla el inicio del arrastre.
   *
   * Se cancela si la sesion esta bloqueada, ya fallo, o el usuario arrastra
   * una pieza que no le corresponde.
   *
   * @param {CustomEvent} e
   */
  _handleDragStart(e) {
    unlockAudio();

    if (
      this.locked ||
      this.failed ||
      this.submitted ||
      this.engine.isGameOver()
    ) {
      e.preventDefault();
      return;
    }

    const piece = e.detail.piece;
    const turn = this.engine.turn();

    const isOpponentPiece =
      (turn === "w" && piece.startsWith("b")) ||
      (turn === "b" && piece.startsWith("w"));

    if (isOpponentPiece) {
      e.preventDefault();
    }
  }

  /**
   * Controla la soltada de una pieza.
   *
   * @param {CustomEvent} e
   */
  _handleDrop(e) {
    const { source, target, setAction } = e.detail;

    // Un toque sobre la misma casilla (tap) no es una jugada.
    if (source === target) {
      setAction("snapback");
      return;
    }

    if (this.locked || this.failed || this.submitted) {
      setAction("snapback");
      return;
    }

    const promotion = getPromotionPiece(this.promotionSelect);

    // chess.js normaliza a null las jugadas ilegales.
    const move = this.engine.move({ from: source, to: target, promotion });

    if (!move) {
      setAction("snapback");
      this._emit("illegal", { source, target });
      return;
    }

    const played = move.from + move.to + (move.promotion ? move.promotion : "");

    const expected = this.solution[this.moveIndex];

    if (played !== expected) {
      // Un jaque mate con otra jugada tambien se acepta como resolucion.
      if (this.engine.inCheckmate()) {
        this.setStatus("✅ ¡Jaque mate! Solución alternativa");
        this._emit("solved", { alternative: true });
        return;
      }

      this.failed = true;
      playSound(soundKindForMove(move, this.engine));
      this.engine.undo();
      setAction("snapback");
      this.setStatus("❌ Movimiento incorrecto");
      this._emit("failed", { move });
      return;
    }

    // Jugada correcta.
    this.board.setPosition(this.engine.fen());
    this.board.highlight(move.from, move.to, "player");
    this.updateTurn();
    this.moveIndex += 1;
    playSound(soundKindForMove(move, this.engine));

    if (!this.solution[this.moveIndex]) {
      this.setStatus("✅ Puzzle resuelto");
      this._emit("solved", { alternative: false });
      return;
    }

    // El rival responde.
    this.locked = true;
    this._scheduleOpponentMove();
  }

  /* ------------------------------------------------------------------
   * Jugada del rival
   * ------------------------------------------------------------------ */

  /**
   * Programa la jugada del rival.
   */
  _scheduleOpponentMove() {
    this._opponentTimer = setTimeout(() => {
      this._opponentTimer = null;
      this._playOpponentMove();
    }, this.opponentDelay);
  }

  /**
   * Ejecuta la jugada del rival y comprueba si el puzzle quedo resuelto.
   */
  _playOpponentMove() {
    if (this.submitted) return;

    const moveStr = this.solution[this.moveIndex];
    if (!moveStr) return;

    const move = this.engine.moveFromNotation(moveStr);

    if (!move) {
      // La solucion no es aplicable: se bloquea el tablero para no dejar
      // al usuario en un estado inconsistente.
      this.locked = true;
      return;
    }

    this.board.setPosition(this.engine.fen());
    this.board.highlight(move.from, move.to, "opponent");
    this.updateTurn();
    this.moveIndex += 1;
    this.locked = false;

    playSound(soundKindForMove(move, this.engine));

    this._emit("opponent-move", { move });

    if (!this.solution[this.moveIndex]) {
      this.setStatus("✅ Puzzle resuelto");
      this._emit("solved", { alternative: false });
    }
  }
}
