/**
 * Utilidades para contadores de tiempo que sobreviven a la recarga.
 *
 * El instante de inicio se guarda en `sessionStorage`, que se mantiene al
 * recargar la página pero se limpia al cerrar la pestaña. Así el tiempo
 * transcurrido durante la recarga se cuenta y un ejercicio abandonado no
 * arrastra un tiempo antiguo a una sesión posterior.
 */

const PREFIX = "cm:timer:";

/**
 * Devuelve el instante de inicio guardado o crea uno nuevo.
 *
 * @param {string} key - Identificador del ejercicio o jugada.
 * @returns {number} Marca de tiempo en milisegundos (epoch).
 */
export function resumeStartTime(key) {
    const stored = sessionStorage.getItem(PREFIX + key);
    const now = Date.now();
    if (stored) {
        return Number(stored);
    }
    sessionStorage.setItem(PREFIX + key, String(now));
    return now;
}

/**
 * Segundos enteros transcurridos desde un instante de inicio.
 *
 * @param {number} startTime - Marca de tiempo en milisegundos.
 * @returns {number} Segundos transcurridos.
 */
export function elapsedSeconds(startTime) {
    return Math.floor((Date.now() - startTime) / 1000);
}

/**
 * Elimina el instante guardado de un ejercicio o jugada.
 *
 * @param {string} key - Identificador del ejercicio o jugada.
 */
export function clearTimer(key) {
    sessionStorage.removeItem(PREFIX + key);
}
