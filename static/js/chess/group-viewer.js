/**
 * Visor de sala de entrenamiento en vivo.
 *
 * Muestra en una pantalla grande la posición del jugador más atrasado (la
 * "frontera segura"), navegable hacia atrás, junto con el leaderboard de
 * participantes. Se actualiza por polling cada pocos segundos.
 *
 * JavaScript vanilla + adaptador Board existente. Sin AlpineJS.
 */

import { Board } from "./board.js";

const POLL_INTERVAL_MS = 10000;

function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function formatPercent(value) {
    if (value === null || value === undefined) return "—";
    return `${value}%`;
}

function formatNumber(value) {
    if (value === null || value === undefined) return "—";
    return String(value);
}

function accuracyClass(value) {
    if (value === null || value === undefined) return "muted";
    if (value >= 70) return "text-green";
    if (value >= 50) return "text-warning";
    return "text-red";
}

function statusBadge(status, label) {
    const classes = {
        playing: "badge--info",
        finished: "badge--success",
        abandoned: "badge--muted",
        waiting: "badge--muted",
    };
    const className = classes[status] || "badge--muted";
    return `<span class="badge ${className}">${escapeHtml(label)}</span>`;
}

export function initGroupViewer() {
    const dataEl = document.getElementById("viewer-data");
    const stateUrl = document.body ? document.body.dataset.stateUrl : "";
    if (!dataEl || !stateUrl) return;

    let state = JSON.parse(dataEl.textContent || "{}");
    if (!state.game || !state.positions || !state.positions.length) return;

    const boardElement = document.getElementById("viewer-board");
    if (!boardElement) return;

    const board = new Board(boardElement);
    const leaderboardEl = document.getElementById("viewer-leaderboard");
    const navInfo = document.getElementById("viewer-nav-info");
    const navFirst = document.getElementById("viewer-first");
    const navPrev = document.getElementById("viewer-prev");
    const navNext = document.getElementById("viewer-next");
    const navLast = document.getElementById("viewer-last");
    const navLive = document.getElementById("viewer-live");

    let positions = state.positions || [];
    let index = positions.length - 1;

    /** Número de jugada completo a partir de un ply. */
    function moveNumber(ply) {
        return Math.floor(ply / 2) + 1;
    }

    /** Indica si el índice apunta a la posición en vivo (la frontera). */
    function isLive() {
        return index >= positions.length - 1;
    }

    function renderBoard() {
        if (!positions.length) return;
        index = Math.max(0, Math.min(positions.length - 1, index));
        const position = positions[index];
        // Si la librería del tablero no está disponible (p. ej. CDN caído),
        // se omite solo el dibujado: el leaderboard y el polling siguen.
        if (typeof boardElement.setPosition === "function") {
            board.setPosition(position.fen, false);
        }

        const live = isLive();
        const label = live
            ? `En vivo · Ply ${position.ply}`
            : `Ply ${position.ply} · ${position.san}`;
        if (navInfo) navInfo.textContent = label;

        if (navLive) navLive.classList.toggle("hidden", live);
        updateNavButtons();
    }

    function updateNavButtons() {
        if (navFirst) navFirst.disabled = index <= 0;
        if (navPrev) navPrev.disabled = index <= 0;
        if (navNext) navNext.disabled = index >= positions.length - 1;
        if (navLast) navLast.disabled = index >= positions.length - 1;
    }

    function renderLeaderboard() {
        if (!leaderboardEl) return;
        const participants = state.participants || [];
        if (!participants.length) {
            leaderboardEl.innerHTML =
                '<tr><td colspan="9" class="muted text-center">Aún no se ha unido ningún jugador.</td></tr>';
            return;
        }

        const rows = participants
            .map((participant, i) => {
                const ply = participant.current_ply;
                const jugada =
                    ply !== null && ply !== undefined
                        ? `Jugada ${moveNumber(ply)}`
                        : "—";
                return `
                    <tr>
                        <td>${i + 1}</td>
                        <td>${escapeHtml(participant.username)}</td>
                        <td>${statusBadge(participant.status, participant.status_label)}</td>
                        <td>${escapeHtml(jugada)}</td>
                        <td class="${accuracyClass(participant.accuracy)}">${escapeHtml(formatPercent(participant.accuracy))}</td>
                        <td>${escapeHtml(formatNumber(participant.avg_cpl))}</td>
                        <td>${escapeHtml(formatPercent(participant.acceptable_pct))}</td>
                        <td>${escapeHtml(formatPercent(participant.historical_pct))}</td>
                        <td>${participant.avg_time != null ? `${escapeHtml(participant.avg_time)}s` : "—"}</td>
                    </tr>
                `;
            })
            .join("");
        leaderboardEl.innerHTML = rows;
    }

    function renderAll() {
        // Primero el leaderboard: así los datos de jugadores se ven siempre,
        // incluso si el tablero fallara.
        renderLeaderboard();
        renderBoard();
    }

    function applyState(next) {
        const wasLive = isLive();
        state = next || {};
        const nextPositions = state.positions || [];
        positions = nextPositions.length ? nextPositions : positions;
        if (wasLive) {
            index = positions.length - 1;
        }
        renderAll();
    }

    function poll() {
        fetch(stateUrl, { headers: { Accept: "application/json" } })
            .then((response) => response.json())
            .then((data) => {
                if (data && data.status === "ok") {
                    applyState(data);
                }
            })
            .catch(() => {
                // Silencioso: se reintenta en el siguiente ciclo.
            });
    }

    if (navFirst) navFirst.addEventListener("click", () => { index = 0; renderBoard(); });
    if (navPrev) navPrev.addEventListener("click", () => { index -= 1; renderBoard(); });
    if (navNext) navNext.addEventListener("click", () => { index += 1; renderBoard(); });
    if (navLast) navLast.addEventListener("click", () => { index = positions.length - 1; renderBoard(); });
    if (navLive) navLive.addEventListener("click", () => { index = positions.length - 1; renderBoard(); });

    renderAll();
    setInterval(poll, POLL_INTERVAL_MS);
}
