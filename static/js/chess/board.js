/**
 * Adaptador sobre el elemento `<chess-board>` de chessboard-element.
 *
 * Aísla la librería del DOM: el resto de la plataforma trabaja con esta
 * clase y no con el elemento nativo. Permite tener varias instancias
 * independientes en una misma pagina.
 */

import { highlightMove, clearHighlight } from "./highlight.js";

export class Board {
  /**
   * @param {HTMLElement|string} target - El elemento `<chess-board>` o su selector.
   */
  constructor(target) {
    this.element =
      typeof target === "string" ? document.querySelector(target) : target;

    if (!this.element) {
      throw new Error("No se encontro el elemento <chess-board>");
    }

    /** Tap-to-move: casilla seleccionada y seguimiento del puntero. */
    this._tapEnabled = false;
    this._selected = null;
    this._pointer = null;
  }

  /** @returns {string} Posicion actual del tablero en FEN. */
  fen() {
    return this.element.fen();
  }

  /**
   * Coloca una posicion en el tablero.
   *
   * @param {string} fen
   * @param {boolean} animate - Si se animan los cambios.
   */
  setPosition(fen, animate = true) {
    this.element.setPosition(fen, animate);
  }

  /** @returns {"white"|"black"} Orientacion actual del tablero. */
  get orientation() {
    return this.element.orientation;
  }

  /** @param {"white"|"black"} value */
  set orientation(value) {
    this.element.orientation = value;
  }

  /** Gira el tablero 180 grados. */
  flip() {
    this.element.flip();
  }

  /**
   * Resalta la jugada ejecutada.
   *
   * @param {string} from - Casilla de origen.
   * @param {string} to - Casilla de destino.
   * @param {"player"|"opponent"} kind - Quien ejecuto la jugada.
   */
  highlight(from, to, kind) {
    highlightMove(this.element, from, to, kind);
  }

  /** Limpia el resaltado de la jugada. */
  clearHighlight() {
    clearHighlight();
  }

  /**
   * Enfoca el tablero (autofocus / accesibilidad).
   *
   * Por defecto evita desplazar la página al elemento enfocado.
   *
   * @param {FocusOptions} [options]
   */
  focus(options = { preventScroll: true }) {
    this.element.focus(options);
  }

  /**
   * Registra un escuchador para un evento del tablero.
   *
   * @param {string} type - "drag-start", "drop", "change", etc.
   * @param {Function} handler
   */
  on(type, handler) {
    this.element.addEventListener(type, handler);
  }

  /**
   * Elimina un escuchador previamente registrado.
   *
   * @param {string} type
   * @param {Function} handler
   */
  off(type, handler) {
    this.element.removeEventListener(type, handler);
  }

  /* ------------------------------------------------------------------
   * Tap-to-move (alternativa al arrastre)
   *
   * La libreria solo emite eventos de arrastre. Aqui se detecta un toque
   * (sin desplazamiento) y se traduce a los mismos eventos `drag-start` y
   * `drop` que ya escuchan las sesiones, de modo que todos los modos de
   * entrenamiento lo obtienen sin cambios propios.
   * ------------------------------------------------------------------ */
  enableTapToMove() {
    if (this._tapEnabled) return;
    this._tapEnabled = true;

    this._onPointerDown = (event) => this._handlePointerDown(event);
    this._onPointerUp = (event) => this._handlePointerUp(event);

    this.element.addEventListener("mousedown", this._onPointerDown, true);
    this.element.addEventListener("touchstart", this._onPointerDown, {
      capture: true,
      passive: false,
    });
    window.addEventListener("mouseup", this._onPointerUp);
    window.addEventListener("touchend", this._onPointerUp);
  }

  _handlePointerDown(event) {
    const point = this._eventPoint(event);
    const square = this._squareFromEvent(event);
    this._pointer = { x: point.x, y: point.y, square };

    // Con una pieza seleccionada, el siguiente toque es el destino: se
    // intercepta para que la libreria no inicie un arrastre en esa casilla.
    if (this._selected && square) {
      event.stopPropagation();
      event.preventDefault();
    }
  }

  _handlePointerUp(event) {
    const pointer = this._pointer;
    if (!pointer) return;
    this._pointer = null;

    const point = this._eventPoint(event);
    const moved = Math.hypot(
      point.x - pointer.x,
      point.y - pointer.y,
    );
    if (moved > 8) return; // fue un arrastre, no un toque

    const square = this._squareFromEvent(event) || pointer.square;
    if (square) this._handleTap(square);
  }

  _handleTap(square) {
    if (this._selected === square) {
      this._clearSelection();
      return;
    }

    if (this._selected) {
      const source = this._selected;
      this._clearSelection();
      this._synthesizeDrop(source, square);
      return;
    }

    const piece = this._pieceAt(square);
    if (!piece) return;

    if (this._synthesizeDragStart(square, piece)) {
      this._selected = square;
      this._showSelection(square);
    }
  }

  _synthesizeDragStart(square, piece) {
    const event = new CustomEvent("drag-start", {
      bubbles: true,
      cancelable: true,
      detail: {
        source: square,
        piece,
        position: this.element.position,
        orientation: this.element.orientation,
      },
    });
    this.element.dispatchEvent(event);
    return !event.defaultPrevented;
  }

  _synthesizeDrop(source, target) {
    const beforeFen = this.fen();
    const event = new CustomEvent("drop", {
      bubbles: true,
      cancelable: true,
      detail: {
        source,
        target,
        setAction: (action) => {
          if (action === "snapback") {
            this.setPosition(beforeFen, true);
          }
        },
      },
    });
    this.element.dispatchEvent(event);
  }

  /** Pieza de una casilla ("wP", "bN", ...) a partir del FEN actual. */
  _pieceAt(square) {
    const placement = this.fen().split(" ")[0];
    const ranks = placement.split("/");
    const file = square.charCodeAt(0) - 97;
    const rank = parseInt(square[1], 10);
    if (Number.isNaN(rank) || rank < 1 || rank > 8) return null;

    const row = ranks[8 - rank] || "";
    let fileIndex = 0;
    for (const char of row) {
      if (char >= "1" && char <= "8") {
        fileIndex += parseInt(char, 10);
      } else {
        if (fileIndex === file) {
          const color = char === char.toUpperCase() ? "w" : "b";
          return color + char.toUpperCase();
        }
        fileIndex += 1;
      }
    }
    return null;
  }

  _showSelection(square) {
    let styleEl = document.getElementById("cm-tap-selection");
    if (!styleEl) {
      styleEl = document.createElement("style");
      styleEl.id = "cm-tap-selection";
      document.head.appendChild(styleEl);
    }
    styleEl.textContent =
      `chess-board::part(${square}) { ` +
      `box-shadow: inset 0 0 0 4px var(--cm-accent); }`;
  }

  _clearSelection() {
    this._selected = null;
    const styleEl = document.getElementById("cm-tap-selection");
    if (styleEl) styleEl.textContent = "";
  }

  _eventPoint(event) {
    const point = event.changedTouches
      ? event.changedTouches[0]
      : event;
    return { x: point.clientX, y: point.clientY };
  }

  _squareFromEvent(event) {
    const path =
      typeof event.composedPath === "function"
        ? event.composedPath()
        : [];
    for (const node of path) {
      if (node && node.dataset && node.dataset.square) {
        return node.dataset.square;
      }
    }
    return null;
  }
}
