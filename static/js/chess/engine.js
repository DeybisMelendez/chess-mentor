/**
 * Envoltorio sobre chess.js.
 *
 * chess.js v1.x se distribuye como modulo ES, asi que se importa
 * directamente desde el CDN. Este modulo concentra todas las particularidades
 * de la version en un solo sitio, de modo que el resto de la libreria no
 * dependa de ella.
 *
 * Particularidad de chess.js v1.x: `move()` lanza una excepcion cuando la
 * jugada es ilegal, en lugar de devolver null como hacia la v0.10.x. Aqui se
 * normaliza a `null` para mantener una API estable.
 */

import { Chess } from "https://cdn.jsdelivr.net/npm/chess.js@1.4.0/dist/esm/chess.js";

/**
 * Motor de ajedrez de una posicion.
 */
export class Engine {
  /**
   * @param {string} fen - Posicion inicial en notacion FEN.
   */
  constructor(fen) {
    this._chess = new Chess(fen);
  }

  /** @returns {string} Turno: "w" o "b". */
  turn() {
    return this._chess.turn();
  }

  /** @returns {string} Posicion actual en FEN. */
  fen() {
    return this._chess.fen();
  }

  /**
   * Ejecuta una jugada.
   *
   * @param {{from: string, to: string, promotion?: string}} move
   * @returns {object|null} La jugada aplicada, o null si era ilegal.
   */
  move(move) {
    try {
      return this._chess.move(move);
    } catch (error) {
      // chess.js v1.x lanza ante jugadas ilegales; se normaliza a null.
      return null;
    }
  }

  /**
   * Ejecuta una jugada a partir de su notacion corta (e2e4).
   *
   * @param {string} moveStr
   * @returns {object|null} La jugada aplicada, o null si era ilegal.
   */
  moveFromNotation(moveStr) {
    try {
      return this._chess.move(moveStr);
    } catch (error) {
      return null;
    }
  }

  /** @returns {object|null} La ultima jugada deshecha. */
  undo() {
    try {
      return this._chess.undo();
    } catch (error) {
      return null;
    }
  }

  /** @returns {boolean} Si el jugador en turno esta en jaque. */
  inCheck() {
    if (typeof this._chess.inCheck === "function") {
      return this._chess.inCheck();
    }
    return this._chess.in_check();
  }

  /** @returns {boolean} Si la posicion es jaque mate. */
  inCheckmate() {
    if (typeof this._chess.isCheckmate === "function") {
      return this._chess.isCheckmate();
    }
    return this._chess.in_checkmate();
  }

  /** @returns {boolean} Si la partida ha terminado. */
  isGameOver() {
    return this._chess.isGameOver();
  }

  /** @returns {boolean} Si la posicion es valida segun las reglas. */
  isValid() {
    return this._chess.isValid ? this._chess.isValid() : true;
  }
}

/**
 * Extrae el turno de un FEN sin necesidad del motor.
 *
 * @param {string} fen
 * @returns {"w"|"b"} El turno, o "w" si el FEN no es interpretable.
 */
export function turnFromFen(fen) {
  const parts = String(fen || "")
    .trim()
    .split(/\s+/);
  return parts[1] === "b" ? "b" : "w";
}

/**
 * Extrae la orientacion del tablero a partir del turno de un FEN.
 *
 * Ojo: esta funcion devuelve la perspectiva del jugador EN TURNO, que en
 * los puzzles de lichess es el RIVAL, no el usuario. Por eso la orientacion
 * que usa la plataforma la calcula el backend (repository.py) y se recibe
 * ya resuelta en el contexto del template. Esta funcion queda solo para
 * consultas puntuales.
 *
 * @param {string} fen
 * @returns {"white"|"black"}
 */
export function orientationFromFen(fen) {
  return turnFromFen(fen) === "b" ? "black" : "white";
}
