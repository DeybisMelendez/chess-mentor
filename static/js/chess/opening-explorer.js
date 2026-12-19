/**
 * Opening Explorer.
 *
 * Navegación por el árbol de aperturas del usuario con JavaScript vanilla y
 * el adaptador Board existente. Sin AlpineJS.
 */

import { Board } from "./board.js";

function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function formatScore(value) {
    if (value === null || value === undefined) return "—";
    return `${Number(value).toFixed(1)}%`;
}

function scoreClass(value) {
    if (value === null || value === undefined) return "muted";
    return value >= 50 ? "text-green" : "text-red";
}

function resultClass(result) {
    if (result === "win") return "text-green";
    if (result === "loss") return "text-red";
    return "muted";
}

export function initOpeningExplorer(rootId = "opening-explorer") {
    const root = document.getElementById(rootId);
    if (!root) return;

    const nodeUrl = root.dataset.nodeUrl;
    const form = root.querySelector("#explorer-filters");
    const board = new Board(root.querySelector("#explorer-board"));

    const statusEl = root.querySelector("#explorer-status");
    const movesEl = root.querySelector("#explorer-moves");
    const statsEl = root.querySelector("#explorer-stats");
    const continuationsEl = root.querySelector("#explorer-continuations");
    const gamesEl = root.querySelector("#explorer-games");
    const paginationEl = root.querySelector("#explorer-pagination");
    const navInfo = root.querySelector("#explorer-nav-info");

    const firstBtn = root.querySelector("#explorer-first");
    const prevBtn = root.querySelector("#explorer-prev");
    const nextBtn = root.querySelector("#explorer-next");
    const flipBtn = root.querySelector("#explorer-flip");

    const fenInput = root.querySelector("#explorer-fen");
    const lichessLink = root.querySelector("#explorer-lichess");
    const copyBtn = root.querySelector("#explorer-copy");

    const state = {
        moves: [],
        future: [],
        page: 1,
    };

    function filterParams() {
        const params = new URLSearchParams();
        if (form) {
            new FormData(form).forEach((value, key) => {
                const text = String(value).trim();
                if (text !== "") params.set(key, text);
            });
        }
        return params;
    }

    function buildUrl() {
        const params = filterParams();
        params.set("moves", state.moves.join(","));
        params.set("page", String(state.page));
        return `${nodeUrl}?${params.toString()}`;
    }

    function setStatus(text) {
        if (statusEl) statusEl.textContent = text || "";
    }

    function fetchNode() {
        setStatus("Cargando…");
        fetch(buildUrl(), { headers: { Accept: "application/json" } })
            .then((response) => response.json())
            .then((data) => {
                if (data.status !== "ok") {
                    setStatus(data.message || "No se pudo cargar la posición.");
                    return;
                }
                render(data);
                setStatus("");
            })
            .catch(() => {
                setStatus("Error de red al cargar la posición.");
            });
    }

    function render(data) {
        board.setPosition(data.fen, false);

        if (fenInput) fenInput.value = data.fen || "";
        if (lichessLink) {
            lichessLink.href = data.lichess_url || "https://lichess.org/analysis";
        }

        if (movesEl) {
            if (data.san_path && data.san_path.length) {
                movesEl.textContent = data.san_path.join(" ");
            } else {
                movesEl.textContent = "Posición inicial";
            }
        }

        const turnLabel = data.turn === "w" ? "Blancas" : "Negras";
        if (navInfo) {
            navInfo.textContent =
                `Jugada ${data.move_number} · mueven ${turnLabel}`;
        }

        renderStats(data.stats);
        renderContinuations(data.continuations || []);
        renderGames(data);
        updateNavButtons();
    }

    function renderStats(stats) {
        if (!statsEl) return;
        statsEl.innerHTML = `
            <p class="mb-0">
                <strong>${escapeHtml(stats.games)}</strong> partida(s) alcanzan esta posición.
            </p>
            <p class="text-sm mb-0">
                Puntuación: <strong>${escapeHtml(formatScore(stats.score))}</strong>
                · ${escapeHtml(stats.wins)} V / ${escapeHtml(stats.draws)} T / ${escapeHtml(stats.losses)} D
            </p>
            <p class="text-sm mb-0">
                Performance: <strong>${stats.performance != null ? escapeHtml(stats.performance) : "—"}</strong>
                · Rival medio: ${stats.avg_opp_rating ? escapeHtml(stats.avg_opp_rating) : "—"}
            </p>
            <p class="text-sm mb-0 muted">
                Confianza: ${escapeHtml(stats.confidence_label || "Datos insuficientes")}
            </p>
        `;
    }

    function renderContinuations(continuations) {
        if (!continuationsEl) return;
        if (!continuations.length) {
            continuationsEl.innerHTML = `<p class="muted text-sm mb-0">No hay continuaciones registradas.</p>`;
            return;
        }
        const list = continuations
            .map((cont) => `
                <button type="button" class="continuation-item" data-uci="${escapeHtml(cont.uci)}">
                    <span class="continuation-item__move">${escapeHtml(cont.san)}</span>
                    <span class="continuation-item__meta text-sm">
                        ${escapeHtml(cont.games)} part.
                        · <strong class="${scoreClass(cont.score)}">${escapeHtml(formatScore(cont.score))}</strong>
                        · Perf. ${cont.performance != null ? escapeHtml(cont.performance) : "—"}
                        · ${escapeHtml(cont.wins)}/${escapeHtml(cont.draws)}/${escapeHtml(cont.losses)}
                        <span class="confidence-badge confidence-badge--${escapeHtml(cont.evidence)}">${escapeHtml(cont.confidence_label)}</span>
                    </span>
                </button>
            `)
            .join("");
        continuationsEl.innerHTML = list;
        continuationsEl
            .querySelectorAll(".continuation-item")
            .forEach((button) => {
                button.addEventListener("click", () => goTo(button.dataset.uci));
            });
    }

    function renderGames(data) {
        if (!gamesEl) return;
        if (!data.games || !data.games.length) {
            gamesEl.innerHTML = `<p class="muted text-sm mb-0">No hay partidas asociadas.</p>`;
        } else {
            const rows = data.games
                .map((game) => `
                    <tr>
                        <td>${escapeHtml((game.played_at || "").slice(0, 10))}</td>
                        <td>${escapeHtml(game.white_player)}</td>
                        <td>${escapeHtml(game.black_player)}</td>
                        <td class="${resultClass(game.result)}">
                            ${escapeHtml(game.result_label)}
                            <span class="muted text-sm">(${game.user_color === "w" ? "Blancas" : "Negras"})</span>
                        </td>
                    </tr>
                `)
                .join("");
            gamesEl.innerHTML = `
                <div class="table-wrap">
                    <table class="table">
                        <thead>
                            <tr>
                                <th>Fecha</th>
                                <th>Blancas</th>
                                <th>Negras</th>
                                <th>Resultado</th>
                            </tr>
                        </thead>
                        <tbody>${rows}</tbody>
                    </table>
                </div>
            `;
        }
        renderPagination(data);
    }

    function renderPagination(data) {
        if (!paginationEl) return;
        paginationEl.innerHTML = "";
        if (data.page <= 1 && !data.has_next) return;

        if (data.page > 1) {
            const prev = document.createElement("button");
            prev.type = "button";
            prev.className = "btn btn--ghost btn--sm";
            prev.textContent = "← Anteriores";
            prev.addEventListener("click", () => {
                state.page = data.page - 1;
                fetchNode();
            });
            paginationEl.appendChild(prev);
        }

        const info = document.createElement("span");
        info.className = "pager__info";
        info.textContent =
            `Página ${data.page} · ${data.games_total} partida(s)`;
        paginationEl.appendChild(info);

        if (data.has_next) {
            const next = document.createElement("button");
            next.type = "button";
            next.className = "btn btn--ghost btn--sm";
            next.textContent = "Siguientes →";
            next.addEventListener("click", () => {
                state.page = data.page + 1;
                fetchNode();
            });
            paginationEl.appendChild(next);
        }
    }

    function updateNavButtons() {
        if (firstBtn) firstBtn.disabled = state.moves.length === 0;
        if (prevBtn) prevBtn.disabled = state.moves.length === 0;
        if (nextBtn) nextBtn.disabled = state.future.length === 0;
    }

    function goTo(uci) {
        if (!uci) return;
        state.moves.push(uci);
        state.future = [];
        state.page = 1;
        fetchNode();
    }

    function goPrev() {
        if (!state.moves.length) return;
        state.future.unshift(state.moves.pop());
        state.page = 1;
        fetchNode();
    }

    function goNext() {
        if (!state.future.length) return;
        state.moves.push(state.future.shift());
        state.page = 1;
        fetchNode();
    }

    function goFirst() {
        if (!state.moves.length) return;
        while (state.moves.length) {
            state.future.unshift(state.moves.pop());
        }
        state.page = 1;
        fetchNode();
    }

    if (firstBtn) firstBtn.addEventListener("click", goFirst);
    if (prevBtn) prevBtn.addEventListener("click", goPrev);
    if (nextBtn) nextBtn.addEventListener("click", goNext);
    if (flipBtn) flipBtn.addEventListener("click", () => board.flip());

    if (copyBtn) {
        copyBtn.addEventListener("click", async () => {
            if (!fenInput) return;
            try {
                await navigator.clipboard.writeText(fenInput.value);
                const original = copyBtn.textContent;
                copyBtn.textContent = "¡Copiado!";
                setTimeout(() => { copyBtn.textContent = original; }, 1500);
            } catch (error) {
                fenInput.focus();
                fenInput.select();
            }
        });
    }

    if (form) {
        form.addEventListener("submit", (event) => {
            event.preventDefault();
            state.future = [];
            state.page = 1;
            fetchNode();
        });
    }

    fetchNode();
}
