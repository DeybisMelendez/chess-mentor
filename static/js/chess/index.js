/**
 * API publica de la libreria de tablero.
 *
 * Los templates importan desde aqui unicamente lo que necesitan:
 *
 *   import { PuzzleSession, configureSounds } from "/static/js/chess/index.js";
 */

export { Engine, turnFromFen, orientationFromFen } from "./engine.js";
export { Board } from "./board.js";
export { highlightMove, clearHighlight, resetTokens } from "./highlight.js";
export { showMarkers, clearMarkers } from "./markers.js";
export {
  configureSounds,
  playSound,
  unlockAudio,
  registerAudioUnlock,
  soundKindForMove,
} from "./sound.js";
export {
  getPromotionPiece,
  needsPromotion,
  PROMOTION_PIECES,
} from "./promotion.js";
export { PuzzleSession } from "./puzzle-session.js";
export { SolitaireSession } from "./solitaire-session.js";
