/**
 * Resolucion de la promocion de un peon.
 *
 * chessboard-element no pide la pieza de promocion: la jugada llega ya
 * resuelta al evento `drop`. Este modulo decide que pieza se corona usando
 * el selector de la interfaz, si existe.
 */

/** Piezas por las que se puede coronar un peon, por orden de prioridad. */
export const PROMOTION_PIECES = ["q", "r", "b", "n"];

/** Valor por defecto cuando no hay selector en la pagina. */
const DEFAULT_PROMOTION = "q";

/**
 * Devuelve la pieza de promocion elegida por el usuario.
 *
 * @param {HTMLElement|null} select - El elemento `<select>` de promocion.
 * @returns {string} Una de "q", "r", "b" o "n".
 */
export function getPromotionPiece(select) {
  if (!select) return DEFAULT_PROMOTION;

  const value = select.value;
  return PROMOTION_PIECES.includes(value) ? value : DEFAULT_PROMOTION;
}

/**
 * Indica si una jugada necesita promocion.
 *
 * Se detecta por el peon que llega a la ultima fila.
 *
 * @param {string} fen - Posicion antes de la jugada.
 * @param {string} from - Casilla de origen.
 * @param {string} to - Casilla de destino.
 * @returns {boolean}
 */
export function needsPromotion(fen, from, to) {
  if (!from || !to) return false;

  const pieces = String(fen).split(" ")[0];
  const rows = pieces.split("/");
  if (rows.length !== 8) return false;

  const file = from.charCodeAt(0) - 97;
  const rank = Number(from[1]);
  if (!Number.isInteger(file) || !Number.isInteger(rank)) return false;

  const row = rows[8 - rank];
  if (!row) return false;

  // Se recorre la fila contando casillas hasta llegar a la del peon.
  let column = 0;
  for (const char of row) {
    if (char >= "1" && char <= "8") {
      column += Number(char);
    } else {
      if (column === file) {
        const isPawn = char === "P" || char === "p";
        const toRank = Number(to[1]);
        const lastRank = char === "P" ? "8" : "1";
        return isPawn && toRank === Number(lastRank);
      }
      column += 1;
    }
  }

  return false;
}
