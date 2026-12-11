/**
 * Sonidos de las jugadas.
 *
 * Los archivos se cargan una sola vez y se reutilizan. Los navegadores
 * bloquean el audio hasta que el usuario interactua con la pagina, asi que
 * `unlock()` se invoca en la primera interaccion.
 */

/** Rutas de los archivos de sonido, resueltas por el template. */
let soundUrls = {};

/** Instancias de Audio ya creadas, indexadas por nombre. */
const players = new Map();

/** Indica si el audio ya fue desbloqueado por el usuario. */
let unlocked = false;

/**
 * Configura las rutas de los sonidos.
 *
 * @param {{move: string, capture: string, castle: string, check: string, promote: string}} urls
 */
export function configureSounds(urls) {
  soundUrls = { ...urls };
  // Las rutas pueden cambiar entre paginas: se regeneran los players.
  players.clear();
}

/**
 * Crea (o reutiliza) el objeto Audio de un sonido.
 *
 * @param {string} name
 * @returns {HTMLAudioElement|null}
 */
function getPlayer(name) {
  if (players.has(name)) return players.get(name);

  const url = soundUrls[name];
  if (!url) return null;

  const audio = new Audio(url);
  players.set(name, audio);
  return audio;
}

/**
 * Reproduce un sonido.
 *
 * @param {string} name - "move", "capture", "castle", "check" o "promote".
 */
export function playSound(name) {
  const audio = getPlayer(name);
  if (!audio) return;

  audio.currentTime = 0;
  const promise = audio.play();
  // El navegador puede rechazar la reproduccion (politicas de autoplay).
  if (promise && typeof promise.catch === "function") {
    promise.catch(() => {});
  }
}

/**
 * Libera el audio de la pagina. Se invoca en la primera interaccion del
 * usuario, que es cuando los navegadores lo permiten.
 */
export function unlockAudio() {
  if (unlocked) return;
  unlocked = true;

  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (AudioContextClass) {
    const ctx = new AudioContextClass();
    if (ctx.state === "suspended") {
      ctx.resume().catch(() => {});
    }
  }

  Object.keys(soundUrls).forEach((name) => {
    const audio = getPlayer(name);
    if (!audio) return;
    audio.load();
    const promise = audio.play();
    if (promise && typeof promise.then === "function") {
      promise
        .then(() => {
          audio.pause();
          audio.currentTime = 0;
        })
        .catch(() => {});
    }
  });
}

/**
 * Registra los escuchadores que desbloquean el audio en la primera
 * interaccion del usuario con la pagina.
 */
export function registerAudioUnlock() {
  ["click", "touchstart", "keydown"].forEach((evt) => {
    document.addEventListener(evt, unlockAudio, { once: true });
  });
}

/**
 * Determina que sonido corresponde a una jugada.
 *
 * El orden de precedencia importa: una coronacion es tambien una captura
 * posible, y un enroque puede dar jaque. Se evalua de mas especifico a mas
 * general.
 *
 * @param {object} move - La jugada devuelta por chess.js.
 * @param {import("./engine.js").Engine} engine - Motor para consultar el jaque.
 * @returns {"promote"|"castle"|"check"|"capture"|"move"}
 */
export function soundKindForMove(move, engine) {
  if (!move) return "move";

  if (move.promotion) return "promote";

  // Los flags de enroque en chess.js son "k" (corto) y "q" (largo).
  if (move.flags && (move.flags.includes("k") || move.flags.includes("q"))) {
    return "castle";
  }

  // El jaque se consulta despues de la jugada, asi que se evalua aqui para
  // que una jugada que da jaque suene como jaque y no como jugada normal.
  if (engine && (engine.inCheck() || engine.inCheckmate())) {
    return "check";
  }

  if (move.captured) return "capture";

  return "move";
}
