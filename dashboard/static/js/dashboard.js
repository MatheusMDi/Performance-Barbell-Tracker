/**
 * dashboard.js — BarTrack Session Detail
 * Architecture: load -> validate -> transform -> render
 * All charts rendered defensively; height=0 fixed via minHeight + tab resize.
 */

'use strict';

// ── Global state ──────────────────────────────────────────────────────────────

const STATE = {
  raw      : null,
  reps     : [],
  allPoints: [],
  filters  : {
    reps  : [],
    zones : true,
  },
  charts   : {},
};

const PALETTE = [
  '#e8ff00', '#00c8ff', '#39ff14', '#ff2d2d',
  '#f5a623', '#a78bfa', '#fb7185', '#60a5fa',
];

const VBT_ZONES = [
  { y0: 1.00, y1: 2.50, color: '#e8ff00', label: 'Potência Máx' },
  { y0: 0.75, y1: 1.00, color: '#00c8ff', label: 'Potência'     },
  { y0: 0.50, y1: 0.75, color: '#f5a623', label: 'F-Velocidade' },
  { y0: 0.35, y1: 0.50, color: '#ff8c00', label: 'F.Máxima'     },
  { y0: 0.00, y1: 0.35, color: '#ff2d2d', label: 'F.Absoluta'   },
];


// ── Entry point ───────────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', () => {
  initTabs();

  if (typeof SESSION_ID === 'undefined' || !SESSION_ID) {
    showFatalError('SESSION_ID não definido no template.');
    return;
  }
  loadSession(SESSION_ID);
});


// ── Tab system ────────────────────────────────────────────────────────────────

function initTabs() {
  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const tab = btn.dataset.tab;

      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-content').forEach(t => t.classList.add('hidden'));

      btn.classList.add('active');
      const target = document.getElementById(`tab-${tab}`);
      if (target) target.classList.remove('hidden');

      // Trigger Plotly resize after display, fixing height=0 on hidden tabs
      setTimeout(() => {
        document.querySelectorAll(`#tab-${tab} .chart-container`).forEach(el => {
          if (el.querySelector('.js-plotly-plot')) {
            try { Plotly.Plots.resize(el); } catch (_) {}
          }
        });
      }, 60);
    });
  });
}


// ── Session loading ───────────────────────────────────────────────────────────

async function loadSession(id) {
  showSkeletons();

  let data;
  try {
    const res = await fetch(`/sessions/api/${id}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}: ${res.statusText}`);
    const ct = res.headers.get('content-type') || '';
    if (!ct.includes('application/json'))
      throw new Error(`Resposta não é JSON (content-type: ${ct})`);
    data = await res.json();
  } catch (err) {
    showFatalError(`Falha ao carregar sessão: ${err.message}`);
    return;
  }

  const valid = validateSession(data);
  if (!valid.ok) {
    showFatalError(`Dados inválidos: ${valid.reason}`);
    return;
  }

  STATE.raw       = data;
  STATE.reps      = normalizeReps(data.reps);
  STATE.allPoints = STATE.reps.flatMap(r =>
    (r.points || []).map(p => ({ ...p, rep: r.rep_number }))
  );
  STATE.filters.reps = STATE.reps.map(r => r.rep_number);

  console.log('[BarTrack] Sessão carregada:', {
    reps   : STATE.reps.length,
    points : STATE.allPoints.length,
    sample : STATE.allPoints[0],
  });

  enrichKpiCards();
  renderAllCharts();
  renderRepTable();
  renderVideoSection(id);
  setupFilterControls();
}


// ── Validation ────────────────────────────────────────────────────────────────

function validateSession(data) {
  if (!data)                     return { ok: false, reason: 'data is null' };
  if (!Array.isArray(data.reps)) return { ok: false, reason: 'reps não é array' };
  if (data.reps.length === 0)    return { ok: false, reason: 'zero reps' };
  const r0 = data.reps[0];
  if (!Array.isArray(r0.points)) return { ok: false, reason: 'points ausente na rep 0' };
  if (r0.points.length === 0)    return { ok: false, reason: 'rep 0 sem points' };
  if (r0.points[0].velocity === undefined)
                                 return { ok: false, reason: 'velocity ausente' };
  return { ok: true };
}


// ── Normalisation ─────────────────────────────────────────────────────────────

function normalizeReps(reps) {
  return reps.map(r => ({
    rep_number    : r.rep_number     ?? 0,
    peak_velocity : r.peak_velocity  ?? 0,
    mean_velocity : r.mean_velocity  ?? 0,
    concentric_vel: r.concentric_vel ?? 0,
    eccentric_vel : r.eccentric_vel  ?? 0,
    range_of_motion: r.range_of_motion ?? 0,
    path_deviation: r.path_deviation ?? 0,
    duration_s    : r.duration_s     ?? 0,
    // server enriches as "peak_force", fallback to peak_force_n
    peak_force_n  : r.peak_force     ?? r.peak_force_n ?? 0,
    estimated_1rm : r.estimated_1rm  ?? 0,
    points: (r.points || []).map(p => ({
      frame   : p.frame    ?? 0,
      t       : p.t        ?? 0,
      x_m     : p.x_m      ?? 0,
      y_m     : p.y_m      ?? 0,
      x_px    : p.x_px     ?? 0,
      y_px    : p.y_px     ?? 0,
      velocity: p.velocity ?? 0,
    })),
  }));
}


// ── UI helpers ────────────────────────────────────────────────────────────────

function showSkeletons() {
  // Add shimmer via CSS class on the parent card — never touch the Plotly container
  document.querySelectorAll('.chart-box').forEach(box => box.classList.add('is-loading'));
}

function hideAllSkeletons() {
  document.querySelectorAll('.chart-box.is-loading').forEach(box => box.classList.remove('is-loading'));
}

function showFatalError(msg) {
  const body = document.getElementById('page-body');
  if (body) {
    body.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:center;
                  min-height:50vh;flex-direction:column;gap:16px;">
        <div style="font-size:32px;">⚠</div>
        <div style="font-family:'JetBrains Mono',monospace;font-size:13px;
                    color:#ff4d6d;max-width:500px;text-align:center;">${msg}</div>
      </div>`;
  }
}

function velocityColor(v) {
  if (v >= 1.00) return '#e8ff00';
  if (v >= 0.75) return '#00c8ff';
  if (v >= 0.50) return '#f5a623';
  if (v >= 0.35) return '#ff8c00';
  return '#ff2d2d';
}

function zoneLabel(v) {
  if (v > 1.00) return { text: 'Potência Máx', color: '#e8ff00' };
  if (v > 0.75) return { text: 'Potência',     color: '#00c8ff' };
  if (v > 0.50) return { text: 'Força-Vel',    color: '#f5a623' };
  if (v > 0.35) return { text: 'Força Máx',    color: '#ff8c00' };
  return               { text: 'Fadiga',        color: '#ff2d2d' };
}

function vbtShapes() {
  return VBT_ZONES.map(b => ({
    type: 'rect', xref: 'paper', yref: 'y',
    x0: 0, x1: 1, y0: b.y0, y1: b.y1,
    fillcolor: b.color, opacity: 0.06, line: { width: 0 },
  }));
}

function vbtAnnotations() {
  return VBT_ZONES.map(b => ({
    xref: 'paper', yref: 'y',
    x: 1.01, y: (b.y0 + b.y1) / 2,
    text: b.label, showarrow: false, xanchor: 'left',
    font: { size: 8, color: b.color },
  }));
}


// ── KPI enrichment ────────────────────────────────────────────────────────────

function enrichKpiCards() {
  const reps = STATE.reps;
  if (!reps.length) return;

  const peakVels = reps.map(r => r.peak_velocity);
  const sessionPeak = Math.max(...peakVels);
  const zone = zoneLabel(sessionPeak);

  const peakEl = document.getElementById('kpi-peak-val');
  if (peakEl) {
    peakEl.textContent = sessionPeak.toFixed(3);
    peakEl.style.color = zone.color;
  }
  const zonEl = document.getElementById('kpi-peak-zone');
  if (zonEl) { zonEl.textContent = zone.text; zonEl.style.color = zone.color; }

  const subEl = document.getElementById('kpi-peak-sub');
  if (subEl) subEl.textContent =
    `min ${Math.min(...peakVels).toFixed(3)}  max ${Math.max(...peakVels).toFixed(3)} m/s`;
}


// ── Defensive chart renderer ──────────────────────────────────────────────────

function renderChart(containerId, traces, layout, options = {}) {
  const el = document.getElementById(containerId);
  if (!el) { console.warn(`[chart] #${containerId} não encontrado`); return; }

  // Guarantee dimensions before Plotly renders
  el.style.minHeight = '280px';
  el.style.width     = '100%';

  const empty = !traces || traces.length === 0 ||
    traces.every(t => !(t.x?.length) && !(t.y?.length));

  if (empty) {
    el.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:center;
                  height:280px;flex-direction:column;gap:8px;color:#444;">
        <span style="font-size:28px;">📊</span>
        <span style="font-size:11px;font-family:'JetBrains Mono';">Sem dados para exibir</span>
      </div>`;
    return;
  }

  const baseLayout = {
    paper_bgcolor: 'transparent',
    plot_bgcolor : 'transparent',
    font: { color: '#c8c8d8', family: 'JetBrains Mono, monospace', size: 11 },
    xaxis: { gridcolor: '#1e1e2e', zerolinecolor: '#2a2a3a', color: '#888' },
    yaxis: { gridcolor: '#1e1e2e', zerolinecolor: '#2a2a3a', color: '#888' },
    margin: { l: 48, r: 16, t: 16, b: 48 },
    showlegend: options.legend ?? false,
    legend: { bgcolor: 'rgba(0,0,0,0)', font: { size: 10 } },
    ...layout,
  };

  const cfg = { displayModeBar: false, responsive: true };
  try {
    if (STATE.charts[containerId]) {
      Plotly.react(el, traces, baseLayout, cfg);
    } else {
      Plotly.newPlot(el, traces, baseLayout, cfg);
      STATE.charts[containerId] = true;
    }
  } catch (err) {
    console.error(`[chart] erro em #${containerId}:`, err);
    el.innerHTML = `<div style="color:#ff4d6d;padding:20px;font-size:11px;">
      Erro: ${err.message}</div>`;
  }
}


// ── Render all charts ─────────────────────────────────────────────────────────

function renderAllCharts() {
  renderOverviewVelocity();
  renderOverviewPath();
  renderVelocityTimeline();
  renderPeakVelocityBars();
  renderRomChart();
  renderDeviationChart();
  renderPathChart();
  renderPhasesChart();
  // Remove skeleton shimmer after Plotly has painted
  requestAnimationFrame(() => requestAnimationFrame(hideAllSkeletons));
}

function updateAllCharts() {
  renderOverviewVelocity();
  renderOverviewPath();
  renderVelocityTimeline();
  renderPeakVelocityBars();
  renderRomChart();
  renderDeviationChart();
  renderPathChart();
  renderPhasesChart();
}


// ── Overview tab charts ───────────────────────────────────────────────────────

function renderOverviewVelocity() {
  const reps = STATE.reps.filter(r => STATE.filters.reps.includes(r.rep_number));
  const x    = reps.map(r => `Rep ${r.rep_number}`);
  const y    = reps.map(r => r.peak_velocity);
  if (!y.length) { renderChart('chart-overview-velocity', [], {}); return; }

  const colors = y.map(v => velocityColor(v));
  const trace = {
    x, y, type: 'bar',
    marker: { color: colors, opacity: 0.85 },
    text: y.map(v => v.toFixed(3)),
    textposition: 'outside',
    textfont: { color: '#c8c8d8', size: 11 },
    hovertemplate: '%{x}<br>Pico: %{y:.3f} m/s<extra></extra>',
  };

  const layout = {
    xaxis: { title: 'Repetição' },
    yaxis: { title: 'm/s', range: [0, Math.max(...y) * 1.35] },
    bargap: 0.3,
    margin: { l: 48, r: 90, t: 16, b: 48 },
  };
  if (STATE.filters.zones) {
    layout.shapes      = vbtShapes();
    layout.annotations = vbtAnnotations();
  }

  renderChart('chart-overview-velocity', [trace], layout);
}

function renderOverviewPath() {
  renderPathChartInto('chart-overview-path');
}


// ── Metrics tab: Chart 1 — Velocity Timeline ──────────────────────────────────

function renderVelocityTimeline() {
  const filtered = STATE.reps.filter(r => STATE.filters.reps.includes(r.rep_number));
  const points   = filtered.flatMap(r => r.points);
  if (!points.length) { renderChart('chart-velocity-timeline', [], {}); return; }

  const mainTrace = {
    x: points.map(p => p.t),
    y: points.map(p => p.velocity),
    type: 'scatter', mode: 'lines',
    line: { color: '#e8ff00', width: 1.5, shape: 'spline' },
    fill: 'tozeroy',
    fillcolor: 'rgba(232,255,0,0.08)',
    name: 'Velocidade',
    hovertemplate: 'T: %{x:.2f}s<br>V: %{y:.3f} m/s<extra></extra>',
  };

  const repBgColors = [
    'rgba(232,255,0,0.04)', 'rgba(0,200,255,0.04)',
    'rgba(245,166,35,0.04)', 'rgba(160,100,255,0.04)',
  ];
  const shapes      = STATE.filters.zones ? [...vbtShapes()] : [];
  const annotations = STATE.filters.zones ? [...vbtAnnotations()] : [];

  filtered.forEach((r, i) => {
    if (!r.points.length) return;
    const t0 = r.points[0].t;
    const t1 = r.points[r.points.length - 1].t;
    shapes.push({
      type: 'rect', xref: 'x', yref: 'paper',
      x0: t0, x1: t1, y0: 0, y1: 1,
      fillcolor: repBgColors[i % repBgColors.length],
      line: { width: 0 },
    });
    annotations.push({
      x: (t0 + t1) / 2, y: 1.05, xref: 'x', yref: 'paper',
      text: `R${r.rep_number}`, showarrow: false,
      font: { color: '#888', size: 10 },
    });
  });

  renderChart('chart-velocity-timeline', [mainTrace], {
    xaxis: { title: 'Tempo (s)' },
    yaxis: { title: 'm/s', range: [0, 1.8] },
    shapes,
    annotations,
    margin: { l: 48, r: 90, t: 24, b: 48 },
  });
}


// ── Metrics tab: Chart 2 — Peak velocity bars ─────────────────────────────────

function renderPeakVelocityBars() {
  const reps = STATE.reps.filter(r => STATE.filters.reps.includes(r.rep_number));
  const x    = reps.map(r => `Rep ${r.rep_number}`);
  const y    = reps.map(r => r.peak_velocity);
  if (!y.length) { renderChart('chart-peak-velocity', [], {}); return; }

  const traces = [{
    x, y, type: 'bar',
    marker: { color: y.map(v => velocityColor(v)), opacity: 0.85 },
    text: y.map(v => v.toFixed(3)),
    textposition: 'outside',
    textfont: { color: '#c8c8d8', size: 11 },
    hovertemplate: '%{x}<br>Pico: %{y:.3f} m/s<extra></extra>',
    name: 'V.Pico',
  }];

  // Linear trend line
  if (y.length > 1) {
    const n  = y.length;
    const xs = y.map((_, i) => i);
    const mx = xs.reduce((a, b) => a + b, 0) / n;
    const my = y.reduce((a, b) => a + b, 0) / n;
    const denom = xs.reduce((s, xi) => s + (xi - mx) ** 2, 0);
    const slope = denom === 0 ? 0 :
      xs.reduce((s, xi, i) => s + (xi - mx) * (y[i] - my), 0) / denom;
    const intercept = my - slope * mx;
    traces.push({
      x, y: xs.map(xi => slope * xi + intercept),
      type: 'scatter', mode: 'lines',
      line: { color: '#ff4d6d', width: 2, dash: 'dash' },
      name: 'Tendência',
      hoverinfo: 'skip',
    });
  }

  const layout = {
    xaxis: { title: 'Repetição' },
    yaxis: { title: 'm/s', range: [0, Math.max(...y) * 1.35] },
    bargap: 0.3,
    margin: { l: 48, r: 90, t: 16, b: 48 },
  };
  if (STATE.filters.zones) {
    layout.shapes      = vbtShapes();
    layout.annotations = vbtAnnotations();
  }

  renderChart('chart-peak-velocity', traces, layout, { legend: true });
}


// ── Metrics tab: Chart 3 — ROM ────────────────────────────────────────────────

function renderRomChart() {
  const reps = STATE.reps.filter(r => STATE.filters.reps.includes(r.rep_number));
  const x    = reps.map(r => `Rep ${r.rep_number}`);
  const y    = reps.map(r => r.range_of_motion * 100);
  if (!y.length) { renderChart('chart-rom', [], {}); return; }

  const meanRom = y.reduce((a, b) => a + b, 0) / y.length;
  const colors  = y.map(v =>
    v >= meanRom       ? '#39ff14' :
    v >= meanRom * 0.8 ? '#e8ff00' : '#ff2d2d'
  );

  renderChart('chart-rom', [
    {
      x, y, type: 'bar',
      marker: { color: colors, opacity: 0.85 },
      text: y.map(v => v.toFixed(1)),
      textposition: 'outside',
      textfont: { color: '#c8c8d8', size: 11 },
      name: 'ROM (cm)',
    },
    {
      x: [x[0], x[x.length - 1]], y: [meanRom, meanRom],
      type: 'scatter', mode: 'lines',
      line: { color: '#ffffff', width: 1.5, dash: 'dash' },
      name: `Média ${meanRom.toFixed(1)} cm`,
      hoverinfo: 'skip',
    },
  ], {
    xaxis: { title: 'Repetição' },
    yaxis: { title: 'cm' },
    bargap: 0.3,
  }, { legend: true });
}


// ── Metrics tab: Chart 4 — Deviation ─────────────────────────────────────────

function renderDeviationChart() {
  const reps = STATE.reps.filter(r => STATE.filters.reps.includes(r.rep_number));
  const x    = reps.map(r => `Rep ${r.rep_number}`);
  const y    = reps.map(r => r.path_deviation);
  if (!y.length) { renderChart('chart-deviation', [], {}); return; }

  const colors = y.map(v => v < 15 ? '#39ff14' : v < 25 ? '#e8ff00' : '#ff2d2d');

  renderChart('chart-deviation', [{
    x, y, type: 'bar',
    marker: { color: colors, opacity: 0.85 },
    text: y.map(v => v.toFixed(1) + ' mm'),
    textposition: 'outside',
    textfont: { color: '#c8c8d8', size: 11 },
  }], {
    xaxis: { title: 'Repetição' },
    yaxis: { title: 'mm' },
    shapes: [
      { type: 'line', xref: 'paper', yref: 'y', x0: 0, x1: 1, y0: 15, y1: 15,
        line: { color: '#39ff14', dash: 'dot', width: 1.5 } },
      { type: 'line', xref: 'paper', yref: 'y', x0: 0, x1: 1, y0: 25, y1: 25,
        line: { color: '#ff2d2d', dash: 'dot', width: 1.5 } },
    ],
    annotations: [
      { xref: 'paper', yref: 'y', x: 1.02, y: 15, text: 'Otimo',
        showarrow: false, xanchor: 'left', font: { color: '#39ff14', size: 10 } },
      { xref: 'paper', yref: 'y', x: 1.02, y: 25, text: 'Alerta',
        showarrow: false, xanchor: 'left', font: { color: '#ff2d2d', size: 10 } },
    ],
    margin: { l: 48, r: 72, t: 16, b: 48 },
  });
}


// ── Metrics tab: Chart 5 — Path overlay ──────────────────────────────────────

function renderPathChart() {
  renderPathChartInto('chart-path');
}

function renderPathChartInto(containerId) {
  const colors = ['#e8ff00', '#00c8ff', '#ff4d6d', '#a78bfa',
                  '#34d399', '#fb7185', '#60a5fa', '#fbbf24'];
  const reps = STATE.reps.filter(r => STATE.filters.reps.includes(r.rep_number));

  // Check if metric coordinates are populated
  const hasMetric = reps.some(r =>
    r.points.some(p => p.x_m !== 0 || p.y_m !== 0)
  );

  let traces;
  if (hasMetric) {
    traces = reps
      .filter(r => r.points && r.points.length > 1)
      .map((r, i) => ({
        x: r.points.map(p => p.x_m * 100),
        y: r.points.map(p => -p.y_m * 100),
        type: 'scatter', mode: 'lines',
        name: `Rep ${r.rep_number}`,
        line: { color: colors[i % colors.length], width: 2 },
        hovertemplate: `Rep ${r.rep_number}<br>X: %{x:.1f}cm<br>Y: %{y:.1f}cm<extra></extra>`,
      }));
  } else {
    // Fallback: normalise pixel coordinates
    traces = reps
      .filter(r => r.points?.length > 1)
      .map((r, i) => {
        const xs   = r.points.map(p => p.x_px);
        const ys   = r.points.map(p => -p.y_px);
        const minX = Math.min(...xs);
        const minY = Math.min(...ys);
        return {
          x: xs.map(x => (x - minX) / 10),
          y: ys.map(y => (y - minY) / 10),
          type: 'scatter', mode: 'lines',
          name: `Rep ${r.rep_number}`,
          line: { color: colors[i % colors.length], width: 2 },
        };
      });
  }

  renderChart(containerId, traces, {
    xaxis: {
      title: hasMetric ? 'Horizontal (cm)' : 'X (relativo)',
      scaleanchor: 'y',
      zeroline: true, zerolinecolor: '#333', zerolinewidth: 2,
    },
    yaxis: { title: hasMetric ? 'Vertical (cm)' : 'Y (relativo)' },
    height: 320,
  }, { legend: true });
}


// ── Metrics tab: Chart 6 — Phases ────────────────────────────────────────────

function renderPhasesChart() {
  const reps     = STATE.reps.filter(r => STATE.filters.reps.includes(r.rep_number));
  const x        = reps.map(r => `Rep ${r.rep_number}`);
  const concVels = reps.map(r => r.concentric_vel);
  const eccVels  = reps.map(r => r.eccentric_vel);
  if (!x.length) { renderChart('chart-phases', [], {}); return; }

  const allEccZero = eccVels.every(v => v === 0);
  const traces = [{
    x, y: concVels, name: 'Concentrico',
    type: 'bar', marker: { color: '#e8ff00', opacity: 0.85 },
  }];

  if (!allEccZero) {
    traces.push({
      x, y: eccVels, name: 'Excentrico',
      type: 'bar', marker: { color: '#00c8ff', opacity: 0.75 },
    });
  }

  const layout = {
    barmode: 'group',
    xaxis: { title: 'Repetição' },
    yaxis: { title: 'm/s' },
    bargap: 0.3,
  };

  if (allEccZero) {
    layout.annotations = [{
      xref: 'paper', yref: 'paper', x: 0.5, y: 0.98,
      text: 'Fase excentrica nao detectada (movimento rapido)',
      showarrow: false, font: { color: '#666', size: 10 },
    }];
  }

  renderChart('chart-phases', traces, layout, { legend: !allEccZero });
}


// ── Rep chips + filter controls ───────────────────────────────────────────────

function setupFilterControls() {
  renderRepChips();

  const zonesToggle = document.getElementById('toggle-zones');
  if (zonesToggle) {
    zonesToggle.addEventListener('change', e => {
      STATE.filters.zones = e.target.checked;
      updateAllCharts();
    });
  }
}

function renderRepChips() {
  const container = document.getElementById('rep-filter');
  if (!container) return;

  const allBtn = `<button class="chip chip-all active"
                          onclick="toggleAllReps(this)">Todas</button>`;
  const chips = STATE.reps.map(r =>
    `<button class="chip active" data-rep="${r.rep_number}"
             onclick="toggleRep(${r.rep_number}, this)">${r.rep_number}</button>`
  ).join('');
  container.innerHTML = allBtn + chips;
}

function toggleRep(repNum, btn) {
  const idx = STATE.filters.reps.indexOf(repNum);
  if (idx >= 0) STATE.filters.reps.splice(idx, 1);
  else          STATE.filters.reps.push(repNum);
  btn.classList.toggle('active');

  const allChip = document.querySelector('.chip-all');
  if (allChip) {
    allChip.classList.toggle('active', STATE.filters.reps.length === STATE.reps.length);
  }
  updateAllCharts();
  renderRepTable();
}

function toggleAllReps(btn) {
  const allActive = STATE.filters.reps.length === STATE.reps.length;
  if (allActive) {
    STATE.filters.reps = [];
    document.querySelectorAll('.chip[data-rep]').forEach(c => c.classList.remove('active'));
    btn.classList.remove('active');
  } else {
    STATE.filters.reps = STATE.reps.map(r => r.rep_number);
    document.querySelectorAll('.chip[data-rep]').forEach(c => c.classList.add('active'));
    btn.classList.add('active');
  }
  updateAllCharts();
  renderRepTable();
}


// ── Rep table ─────────────────────────────────────────────────────────────────

function renderRepTable() {
  const tbody = document.getElementById('rep-tbody');
  if (!tbody) return;

  const visible = STATE.reps.filter(r => STATE.filters.reps.includes(r.rep_number));
  if (!visible.length) {
    tbody.innerHTML = `<tr><td colspan="11"
      style="text-align:center;color:#444;padding:20px;">
      Nenhuma rep selecionada</td></tr>`;
    return;
  }

  const maxPeak = Math.max(...STATE.reps.map(r => r.peak_velocity));
  tbody.innerHTML = visible.map(r => {
    const zone      = zoneLabel(r.peak_velocity);
    const isPeakRep = r.peak_velocity === maxPeak;
    const isFatigue = r.peak_velocity < 0.35;
    return `
      <tr class="${isPeakRep ? 'row-pr' : ''} ${isFatigue ? 'row-fatigue' : ''}">
        <td class="td-center"><strong>${r.rep_number}</strong></td>
        <td class="td-num" style="color:var(--accent);">${r.peak_velocity.toFixed(3)}</td>
        <td class="td-num">${r.mean_velocity.toFixed(3)}</td>
        <td class="td-num">${r.concentric_vel.toFixed(3)}</td>
        <td class="td-num">${r.eccentric_vel.toFixed(3)}</td>
        <td class="td-num">${(r.range_of_motion * 100).toFixed(1)}</td>
        <td class="td-num">${r.path_deviation.toFixed(1)}</td>
        <td class="td-num">${r.duration_s.toFixed(2)}</td>
        <td class="td-num">${r.peak_force_n > 0 ? r.peak_force_n.toFixed(0) : '—'}</td>
        <td class="td-num">${r.estimated_1rm > 0 ? r.estimated_1rm.toFixed(1) : '—'}</td>
        <td><span class="zone-badge"
              style="color:${zone.color};border-color:${zone.color}">
          ${zone.text}
        </span></td>
      </tr>`;
  }).join('');
}


// ── Video section ─────────────────────────────────────────────────────────────

function renderVideoSection(sessionId) {
  const wrap = document.getElementById('video-status');
  if (!wrap) return;

  const videoUrl = `/sessions/${sessionId}/video/analysis`;

  // Use a test <video> element with onerror/loadedmetadata — avoids HEAD and
  // handles codec issues that HEAD can't detect.
  const testVid = document.createElement('video');
  testVid.preload = 'metadata';
  testVid.muted   = true;

  let settled = false;
  const settle = (ok) => {
    if (settled) return;
    settled = true;
    clearTimeout(timeoutId);
    if (ok) {
      wrap.innerHTML = `
        <video id="analysis-video" controls playsinline
               style="width:100%;border-radius:8px;background:#000;min-height:200px;"
               preload="metadata" src="${videoUrl}"></video>`;
      const ctrl  = document.getElementById('video-controls');
      const dlBtn = document.getElementById('btn-download-video');
      if (ctrl)  ctrl.style.display = 'block';
      if (dlBtn) dlBtn.href = videoUrl;
      const vid    = document.getElementById('analysis-video');
      const loopCk = document.getElementById('video-loop');
      if (loopCk && vid) loopCk.addEventListener('change', e => { vid.loop = e.target.checked; });
    } else {
      wrap.innerHTML = _generateVideoPromptHTML(sessionId);
    }
  };

  const timeoutId = setTimeout(() => settle(false), 4000);
  testVid.addEventListener('loadedmetadata', () => settle(true));
  testVid.addEventListener('error',          () => settle(false));
  testVid.src = videoUrl;
  testVid.load();
}

function _generateVideoPromptHTML(sessionId) {
  return `
    <div class="video-generate-prompt">
      <p style="color:var(--text-dim);font-size:13px;margin-bottom:8px;">
        Vídeo de análise ainda não gerado para esta sessão.
      </p>
      <p style="color:#555;font-size:11px;font-family:var(--font-mono);margin-bottom:20px;">
        O processo leva ~1 minuto para vídeos de 2–3 minutos.
      </p>
      <button onclick="generateVideo('${sessionId}')"
              class="btn btn-primary" id="btn-gen-video">
        Gerar Vídeo com Tracking
      </button>
      <div id="video-gen-progress" class="hidden" style="margin-top:20px;">
        <div style="background:#1e1e2e;border-radius:4px;height:6px;margin-bottom:8px;">
          <div id="vgp-bar" style="height:100%;width:0%;background:var(--accent);
               border-radius:4px;transition:width .3s;"></div>
        </div>
        <span id="vgp-label" style="font-size:11px;color:var(--text-dim);">Iniciando...</span>
      </div>
    </div>`;
}

function setPlaybackSpeed(speed) {
  const vid = document.getElementById('analysis-video');
  if (vid) vid.playbackRate = speed;
  document.querySelectorAll('.speed-btns button').forEach(btn => {
    btn.classList.toggle('active', btn.textContent.trim() === `${speed}×`);
  });
}

async function generateVideo(sessionId) {
  const btn = document.getElementById('btn-gen-video');
  if (btn) btn.disabled = true;
  const progress = document.getElementById('video-gen-progress');
  if (progress) progress.classList.remove('hidden');

  try {
    const res = await fetch(`/sessions/${sessionId}/generate-video`, { method: 'POST' });
    if (!res.ok) {
      const lblEl = document.getElementById('vgp-label');
      if (lblEl) lblEl.textContent = 'Endpoint não disponível.';
      return;
    }
    const reader = res.body.getReader();
    const dec    = new TextDecoder();
    let   buf    = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const lines = buf.split('\n\n'); buf = lines.pop();
      for (const line of lines) {
        if (!line.startsWith('data:')) continue;
        try {
          const payload = JSON.parse(line.slice(5).trim());
          const bar = document.getElementById('vgp-bar');
          const lbl = document.getElementById('vgp-label');
          if (bar) bar.style.width = (payload.progress || 0) + '%';
          if (lbl) lbl.textContent = payload.msg || payload.progress + '%';
          if (payload.done) location.reload();
        } catch (_) {}
      }
    }
  } catch (err) {
    const lbl = document.getElementById('vgp-label');
    if (lbl) lbl.textContent = 'Erro: ' + err.message;
  }
}


// ── Metrics dictionary ────────────────────────────────────────────────────────

const METRICS_DICT = [
  {
    col : 'Rep', icon: '🔢',
    what: 'Número sequencial da repetição na sessão.',
    how : 'Use para rastrear em qual rep a técnica ou velocidade mudou. Compare rep 1 (descansado) com a última (fatigado).',
    ref : null,
  },
  {
    col : 'V. Pico (m/s)', icon: '⚡',
    what: 'Velocidade máxima registrada pela barra em qualquer ponto da rep.',
    how : 'Principal indicador de intensidade no VBT. Queda >15% entre rep 1 e a última indica fadiga significativa. Use para definir zonas de treino e estimar %1RM.',
    ref : 'Excelente: >1.0 | Bom: 0.6–1.0 | Atenção: <0.4',
  },
  {
    col : 'V. Média (m/s)', icon: '📊',
    what: 'Média de todas as velocidades registradas durante a repetição.',
    how : 'Mais estável que o pico, ideal para comparar sessões. Queda progressiva entre reps é sinal claro de fadiga acumulada.',
    ref : 'Referência Back Squat 70% 1RM: ~0.55–0.65 m/s',
  },
  {
    col : 'V. Conc. (m/s)', icon: '💪',
    what: 'Velocidade média durante a fase concêntrica (encurtamento muscular).',
    how : 'Esta fase determina o desenvolvimento de força e potência. Intenção máxima de velocidade melhora o recrutamento de fibras rápidas.',
    ref : 'Quanto maior melhor — busque manter consistente entre reps.',
  },
  {
    col : 'V. Exc. (m/s)', icon: '🔽',
    what: 'Velocidade média durante a fase excêntrica (alongamento sob carga).',
    how : 'Controle excêntrico (0.3–0.6 m/s) aumenta estímulo de hipertrofia e reduz risco de lesão. Muito rápido = menos controle.',
    ref : 'Ideal: 0.3–0.6 m/s para hipertrofia | Mais rápido para potência',
  },
  {
    col : 'Amplitude (cm)', icon: '📏',
    what: 'Distância vertical total percorrida pela barra durante a rep.',
    how : 'Amplitude consistente entre reps indica técnica estável. Queda progressiva pode indicar fadiga postural ou mobilidade limitada.',
    ref : 'Back Squat profundo: >80cm | Parcial: 50–80cm',
  },
  {
    col : 'Desvio (mm)', icon: '↔',
    what: 'Desvio padrão da posição horizontal da barra durante a rep.',
    how : 'Mede a verticalidade do movimento. Desvio crescente ao longo das reps indica fadiga assimétrica.',
    ref : 'Excelente: <15mm | Bom: 15–25mm | Revisar técnica: >25mm',
  },
  {
    col : 'Duração (s)', icon: '⏱',
    what: 'Tempo total da repetição do início ao fim.',
    how : 'Reps progressivamente mais longas indicam fadiga. Reps muito curtas (<1.5s) podem indicar movimento incompleto.',
    ref : 'Squat típico: 2–3s | Com TUT: 4–6s',
  },
  {
    col : 'F. Pico (N)', icon: '🏋',
    what: 'Estimativa da força máxima produzida: F = m × a + m × g.',
    how : 'Calculada a partir do peso da barra e aceleração derivada da velocidade. Valor estimado — para precisão use célula de carga.',
    ref : 'Quanto maior, maior o pico de produção de força.',
  },
  {
    col : '1RM Est. (kg)', icon: '🏆',
    what: 'Estimativa da carga máxima para 1 repetição, via equação de velocidade.',
    how : 'Calculada por Brzycki adaptado para o movimento. Valores crescentes ao longo das sessões indicam ganho de força.',
    ref : 'Compare entre sessões do mesmo movimento para ver progressão.',
  },
  {
    col : 'Zona', icon: '🎯',
    what: 'Zona de treinamento baseada na velocidade pico da rep.',
    how : 'Indica a característica predominante do esforço. Use para confirmar se o treino está no estímulo correto.',
    ref : '>1.0 Potência Máx | 0.75 Potência | 0.5 Força-Vel | 0.35 Força Máx | <0.35 Fadiga',
  },
];

function openMetricsDictionary() {
  const modal = document.getElementById('metrics-dict-modal');
  const body  = document.getElementById('metrics-dict-body');
  if (!modal || !body) return;

  body.innerHTML = METRICS_DICT.map((m, i) => `
    ${i > 0 ? '<hr class="dict-divider">' : ''}
    <div class="dict-entry">
      <div class="dict-header">
        <span class="dict-icon">${m.icon}</span>
        <span class="dict-col">${m.col}</span>
      </div>
      <div class="dict-what">${m.what}</div>
      <div class="dict-how"><strong>Como analisar:</strong> ${m.how}</div>
      ${m.ref ? `<div class="dict-ref">📌 ${m.ref}</div>` : ''}
    </div>
  `).join('');

  modal.classList.remove('hidden');
}


// ── Modal helpers ─────────────────────────────────────────────────────────────

function closeModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add('hidden');
}

document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    document.querySelectorAll('.modal-overlay:not(.hidden)')
      .forEach(m => m.classList.add('hidden'));
  }
});


// ── Expose globals ────────────────────────────────────────────────────────────

window.toggleRep             = toggleRep;
window.toggleAllReps         = toggleAllReps;
window.openMetricsDictionary = openMetricsDictionary;
window.closeModal            = closeModal;
window.setPlaybackSpeed      = setPlaybackSpeed;
window.generateVideo         = generateVideo;
