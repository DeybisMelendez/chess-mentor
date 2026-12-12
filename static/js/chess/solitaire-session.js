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

/**
 * Convierte un color hex (#rrggbb o #rgb) a rgba con el alfa indicado.
 *
 * @param {string} hex
 * @param {number} alpha
 * @returns {string}
 */
function hexToRgba(hex, alpha) {
  let value = String(hex || "").replace("#", "").trim();
  if (value.length === 3) {
    value = value
      .split("")
      .map((char) => char + char)
      .join("");
  }
  if (value.length !== 6) {
    return `rgba(255, 255, 255, ${alpha})`;
  }
  const r = parseInt(value.slice(0, 2), 16);
  const g = parseInt(value.slice(2, 4), 16);
  const b = parseInt(value.slice(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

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

  /**
   * Marca varias jugadas sobre el tablero.
   *
   * El bloque de estilos se escribe directamente (sin depender de otros
   * modulos) para que el marcado funcione aunque el navegador conserve en
   * cache versiones antiguas de `board.js` o `highlight.js`.
   *
   * @param {Array<{from: string, to: string, kind: string}>} markers
   */
  showMarkers(markers) {
    const styles = getComputedStyle(this.board.element);
    const colors = {
      player:
        styles.getPropertyValue("--cm-move-player").trim() || "#ffc107",
      opponent:
        styles.getPropertyValue("--cm-move-opponent").trim() || "#2196f3",
      historical:
        styles.getPropertyValue("--cm-move-historical").trim() || "#3fb950",
      best:
        styles.getPropertyValue("--cm-move-best").trim() || "#a855f7",
    };

    const rules = [];
    for (const marker of markers || []) {
      if (!marker || !marker.from || !marker.to) continue;
      const color = colors[marker.kind];
      if (!color) continue;
      const fill = hexToRgba(color, 0.35);
      rules.push(`
        chess-board::part(${marker.from}),
        chess-board::part(${marker.to}) {
          box-shadow: inset 0 0 0 4px ${color}, inset 0 0 0 999px ${fill};
        }
      `);
    }

    this._styleElement().textContent = rules.join("\n");
  }

  /** Limpia las marcas del tablero. */
  clearMarkers() {
    this._styleElement().textContent = "";
  }

  /** Devuelve (creando si hace falta) la etiqueta `<style>` de resaltado. */
  _styleElement() {
    const STYLE_ID = "cm-board-highlight-style";
    let styleEl = document.getElementById(STYLE_ID);
    if (!styleEl) {
      styleEl = document.createElement("style");
      styleEl.id = STYLE_ID;
      document.head.appendChild(styleEl);
    }
    return styleEl;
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
    const from = guess.from;
    const to = guess.to;

    this.engine.undo();
    setAction("snapback");

    this.locked = true;
    if (this.turnEl) {
      this.turnEl.textContent = "Revisa tu jugada y pulsa Continuar";
    }
    this._emit("guess", { uci, san, from, to });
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
