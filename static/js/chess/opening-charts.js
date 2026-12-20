/**
 * Gráficos del módulo de aperturas con Chart.js.
 *
 * Chart.js se carga como script global en la plantilla (CDN). Este módulo solo
 * construye los gráficos a partir de los datos inyectados con ``json_script``.
 * La paleta se lee de los tokens ``--cm-*`` para no duplicar valores en el JS.
 */

function theme() {
    const css = getComputedStyle(document.documentElement);
    const token = (name, fallback) => {
        const value = css.getPropertyValue(name).trim();
        return value || fallback;
    };
    return {
        white: token("--cm-accent", "#3fb950"),
        whiteSoft: token("--cm-accent-soft", "rgba(63, 185, 80, 0.14)"),
        black: token("--cm-info", "#58a6ff"),
        blackSoft: token("--cm-info-soft", "rgba(88, 166, 255, 0.14)"),
        surface: token("--cm-surface", "#121820"),
        muted: token("--cm-text-muted", "#8b98a9"),
        grid: "rgba(255, 255, 255, 0.06)",
    };
}

export function buildEvolutionChart(canvas, data) {
    const t = theme();
    return new Chart(canvas, {
        type: "line",
        data: {
            labels: data.labels,
            datasets: [
                {
                    label: "Blancas",
                    data: data.white,
                    borderColor: t.white,
                    backgroundColor: t.whiteSoft,
                    fill: true,
                    tension: 0.3,
                    pointRadius: 2,
                    pointHoverRadius: 5,
                    pointBackgroundColor: t.white,
                    pointBorderColor: t.surface,
                    spanGaps: false,
                },
                {
                    label: "Negras",
                    data: data.black,
                    borderColor: t.black,
                    backgroundColor: t.blackSoft,
                    fill: false,
                    tension: 0.3,
                    pointRadius: 2,
                    pointHoverRadius: 5,
                    pointBackgroundColor: t.black,
                    pointBorderColor: t.surface,
                    spanGaps: false,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { intersect: false, mode: "index" },
            plugins: {
                legend: {
                    display: true,
                    position: "bottom",
                    labels: {
                        boxWidth: 12,
                        padding: 12,
                        font: { size: 11 },
                        color: t.muted,
                    },
                },
                tooltip: {
                    callbacks: {
                        label: (ctx) =>
                            `${ctx.dataset.label}: ${
                                ctx.parsed.y == null
                                    ? "—"
                                    : ctx.parsed.y.toFixed(1) + "%"
                            }`,
                    },
                },
            },
            scales: {
                x: {
                    display: true,
                    grid: { display: false },
                    ticks: { color: t.muted },
                },
                y: {
                    display: true,
                    beginAtZero: false,
                    suggestedMin: 0,
                    suggestedMax: 100,
                    grid: { color: t.grid },
                    ticks: { color: t.muted },
                },
            },
        },
    });
}

