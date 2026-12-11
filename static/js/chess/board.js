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
}
