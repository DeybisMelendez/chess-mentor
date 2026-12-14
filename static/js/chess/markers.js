/**
 * Marcadores de jugadas sobre el tablero.
 *
 * Dibuja casillas resaltadas por tipo de jugada (tu jugada, rival, histórica,
 * mejor) y, cuando varias comparten una casilla, anillos concéntricos sobre un
 * relleno mezclado para que ningún color tape a otro.
 *
 * Es un módulo compartido: lo usan `SolitaireSession` (durante la partida) y
 * el replayer de la página de resultados.
 */

const STYLE_ID = "cm-board-highlight-style";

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

/**
 * Promedia una lista de colores hex y devuelve otro hex.
 *
 * @param {string[]} colors
 * @returns {string}
 */
function mixColor(colors) {
  const parsed = colors
    .map((color) => String(color || "").replace("#", "").trim())
    .map((value) =>
      value.length === 3
        ? value
            .split("")
            .map((char) => char + char)
            .join("")
        : value,
    )
    .filter((value) => value.length === 6);

  if (parsed.length === 0) {
    return "#ffffff";
  }

  let r = 0;
  let g = 0;
  let b = 0;
  for (const value of parsed) {
    r += parseInt(value.slice(0, 2), 16);
    g += parseInt(value.slice(2, 4), 16);
    b += parseInt(value.slice(4, 6), 16);
  }

  const count = parsed.length;
  const toHex = (channel) =>
    Math.round(channel / count)
      .toString(16)
      .padStart(2, "0");
  return `#${toHex(r)}${toHex(g)}${toHex(b)}`;
}

/** Devuelve (creando si hace falta) la etiqueta `<style>` de resaltado. */
function styleElement() {
  let styleEl = document.getElementById(STYLE_ID);
  if (!styleEl) {
    styleEl = document.createElement("style");
    styleEl.id = STYLE_ID;
    document.head.appendChild(styleEl);
  }
  return styleEl;
}

/**
 * Regla CSS de una casilla.
 *
 * Con un solo color mantiene el resaltado clásico (anillo + relleno). Con
 * varios colores dibuja anillos concéntricos sobre un relleno mezclado.
 *
 * @param {string} square
 * @param {string[]} squareColors
 * @returns {string}
 */
function squareRule(square, squareColors) {
  if (squareColors.length === 1) {
    const color = squareColors[0];
    return `
        chess-board::part(${square}) {
          box-shadow: inset 0 0 0 4px ${color}, inset 0 0 0 999px ${hexToRgba(color, 0.2)};
        }
      `;
  }

  const rings = [];
  squareColors.forEach((color, index) => {
    rings.push(`inset 0 0 0 ${4 + index * 3}px ${color}`);
  });
  const fill = hexToRgba(mixColor(squareColors), 0.18);
  rings.push(`inset 0 0 0 999px ${fill}`);

  return `
      chess-board::part(${square}) {
        box-shadow: ${rings.join(", ")};
      }
    `;
}

/**
 * Marca varias jugadas sobre el tablero.
 *
 * @param {HTMLElement} boardElement - Elemento `<chess-board>`.
 * @param {Array<{from: string, to: string, kind: string}>} markers
 */
export function showMarkers(boardElement, markers) {
  const styles = getComputedStyle(boardElement);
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

  // Agrupa los colores por casilla para dibujar anillos concéntricos.
  const colorsBySquare = new Map();
  for (const marker of markers || []) {
    if (!marker || !marker.from || !marker.to) continue;
    const color = colors[marker.kind];
    if (!color) continue;
    for (const square of [marker.from, marker.to]) {
      if (!colorsBySquare.has(square)) {
        colorsBySquare.set(square, []);
      }
      const squareColors = colorsBySquare.get(square);
      if (!squareColors.includes(color)) {
        squareColors.push(color);
      }
    }
  }

  const rules = [];
  for (const [square, squareColors] of colorsBySquare) {
    rules.push(squareRule(square, squareColors));
  }

  styleElement().textContent = rules.join("\n");
}

/** Limpia las marcas del tablero. */
export function clearMarkers() {
  styleElement().textContent = "";
}
