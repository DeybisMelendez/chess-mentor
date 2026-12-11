/**
 * Resaltado de casillas sobre el tablero.
 *
 * chessboard-element expone cada casilla como una parte del shadow DOM
 * (`part="square e4"`), de modo que el resaltado se aplica con `::part()`.
 *
 * Los colores salen de los tokens `--cm-*` del design system y se leen del
 * propio tablero con `getComputedStyle`, para no duplicar los valores en el
 * JS ni hardcodearlos.
 */

const STYLE_ID = "cm-board-highlight-style";

/** Cache de los tokens leidos del tablero. */
let tokens = null;

/**
 * Lee los tokens de color del design system desde un tablero.
 *
 * @param {HTMLElement} board
 * @returns {{player: string, opponent: string}}
 */
function readTokens(board) {
  const styles = getComputedStyle(board);
  return {
    player: styles.getPropertyValue("--cm-move-player").trim(),
    opponent: styles.getPropertyValue("--cm-move-opponent").trim(),
  };
}

/**
 * Devuelve (creando si hace falta) la etiqueta `<style>` donde se escribe
 * el resaltado.
 *
 * @returns {HTMLStyleElement}
 */
function getStyleElement() {
  let styleEl = document.getElementById(STYLE_ID);
  if (!styleEl) {
    styleEl = document.createElement("style");
    styleEl.id = STYLE_ID;
    document.head.appendChild(styleEl);
  }
  return styleEl;
}

/**
 * Resalta dos casillas (origen y destino de una jugada).
 *
 * @param {HTMLElement} board - Tablero sobre el que leer los tokens.
 * @param {string} from - Casilla de origen, p.ej. "e2".
 * @param {string} to - Casilla de destino, p.ej. "e4".
 * @param {"player"|"opponent"} kind - Quien hizo la jugada.
 */
export function highlightMove(board, from, to, kind) {
  if (!board || !from || !to) return;

  if (!tokens) {
    tokens = readTokens(board);
  }

  const color = kind === "opponent" ? tokens.opponent : tokens.player;

  getStyleElement().textContent = `
    chess-board::part(${from}),
    chess-board::part(${to}) {
      box-shadow: inset 0 0 0 4px ${color};
    }
  `;
}

/**
 * Limpia el resaltado.
 */
export function clearHighlight() {
  getStyleElement().textContent = "";
}

/**
 * Invalida la cache de tokens. Necesario si el tablero cambia de tema.
 */
export function resetTokens() {
  tokens = null;
}
