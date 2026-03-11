/**
 * compare.js — BarTrack Comparativo de Sessões
 * Architecture: COMPARE_STATE + async fetch per session
 */

'use strict';

// ── State ─────────────────────────────────────────────────────────────────────

const SESSION_COLORS = [
  '#e8ff00', '#00c8ff', '#ff4d6d',
  '#a78bfa', '#34d399', '#fb923c',
];

const COMPARE_STATE = {
  sessions: [],  // { id, data, color, label }
  filters: {
    metric   : 'peak_velocity',
    normalize: false,
  },
};

const METRIC_META = {
  peak_velocity  : { label: 'Velocidade Pico',  unit: 'm/s', scale: 1,   higher: true  },
  mean_velocity  : { label: 'Velocidade Média', unit: 'm/s', scale: 1,   higher: true  },
  concentric_vel : { label: 'V. Concêntrica',   unit: 'm/s', scale: 1,   higher: true  },
  range_of_motion: { label: 'Amplitude',        unit: 'cm',  scale: 100, higher: true  },
  path_deviation : { label: 'Desvio Lateral',   unit: 'mm',  scale: 1,   higher: false },
  estimated_1rm  : { label: '1RM Estimado',     unit: 'kg',  scale: 1,   higher: true  },
};

const CHART_CFG = { displayModeBar: false, responsive: true };

const BASE_LAYOUT = {
  paper_bgcolor: 'transparent',
  plot_bgcolor : 'transparent',
  font: { color: '#c8c8d8', family: 'JetBrains Mono, monospace', size: 11 },
  xaxis: { gridcolor: '#1e1e2e', zerolinecolor: '#2a2a3a', color: '#888' },
  yaxis: { gridcolor: '#1e1e2e', zerolinecolor: '#2a2a3a', color: '#888' },
  margin: { l: 52, r: 16, t: 16, b: 48 },
  showlegend: true,
  legend: { bgcolor: 'rgba(0,0,0,0)', font: { size: 10 } },
};


// ── Init ──────────────────────────────────────────────────────────────────────

function initCompare() {
  initTabs();
}

function initTabs() {
  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const tab = btn.dataset.tab;
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-content').forEach(t => t.classList.add('hidden'));
      btn.classList.add('active');
      const el = document.getElementById(`tab-${tab}`);
      if (el) el.classList.remove('hidden');

      setTimeout(() => {
        document.querySelectorAll(`#tab-${tab} .chart-container`).forEach(c => {
          if (c.querySelector('.js-plotly-plot')) {
            try { Plotly.Plots.resize(c); } catch (_) {}
          }
        });
      }, 60);
    });
  });
}


// ── Picker ────────────────────────────────────────────────────────────────────

function togglePicker() {
  document.getElementById('session-picker').classList.toggle('hidden');
}

function filterPicker() {
  const q  = (document.getElementById('picker-search').value || '').toLowerCase();
  const mv = document.getElementById('picker-movement').value;
  document.querySelectorAll('.cmp-picker-row').forEach(row => {
    const label    = (row.dataset.label || '').toLowerCase();
    const movement = row.dataset.movement || '';
    row.style.display = ((!q || label.includes(q)) && (!mv || movement === mv)) ? '' : 'none';
  });
}

function addSession(sessionId, rowEl) {
  if (COMPARE_STATE.sessions.find(s => s.id === sessionId)) {
    togglePicker();
    return;
  }
  if (COMPARE_STATE.sessions.length >= 6) {
    alert('Máximo de 6 sessões simultâneas.');
    return;
  }

  const origHTML = rowEl.innerHTML;
  rowEl.classList.add('disabled');
  rowEl.innerHTML = `<span style="color:var(--text-dim);font-size:11px;">Carregando...</span>`;

  fetch(`/sessions/api/${sessionId}`)
    .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
    .then(data => {
      const color = SESSION_COLORS[COMPARE_STATE.sessions.length % SESSION_COLORS.length];
      const label = `${data.movement} ${data.weight_kg}kg` +
                    (data.athlete ? ` · ${data.athlete}` : '');
      COMPARE_STATE.sessions.push({ id: sessionId, data, color, label });
      rowEl.classList.add('selected');
      rowEl.innerHTML = origHTML;
      renderChips();
      updateVisibility();
      updateAllCharts();
      refreshRepSelector();
      togglePicker();
    })
    .catch(err => {
      rowEl.classList.remove('disabled');
      rowEl.innerHTML = origHTML;
      console.error('Erro ao carregar sessão:', err);
    });
}

function removeSession(sessionId) {
  COMPARE_STATE.sessions = COMPARE_STATE.sessions.filter(s => s.id !== sessionId);
  COMPARE_STATE.sessions.forEach((s, i) => { s.color = SESSION_COLORS[i]; });

  const row = document.querySelector(`.cmp-picker-row[data-id="${sessionId}"]`);
  if (row) row.classList.remove('disabled', 'selected');

  renderChips();
  updateVisibility();
  updateAllCharts();
  refreshRepSelector();
}

function renderChips() {
  const wrap = document.getElementById('selected-chips');
  if (!wrap) return;

  if (!COMPARE_STATE.sessions.length) {
    wrap.innerHTML = `<span class="no-sessions-hint">
      Nenhuma sessão selecionada — clique em "+ Adicionar sessão"
    </span>`;
    return;
  }

  wrap.innerHTML = COMPARE_STATE.sessions.map(s => `
    <div class="session-chip" style="border-color:${s.color};">
      <span class="chip-dot" style="background:${s.color};"></span>
      <span class="chip-label">${s.label}</span>
      <span class="chip-date">${(s.data.recorded_at || '').slice(0, 10)}</span>
      <button class="chip-remove" onclick="removeSession('${s.id}')">✕</button>
    </div>
  `).join('');
}

function updateVisibility() {
  const ok = COMPARE_STATE.sessions.length >= 2;
  document.getElementById('cmp-empty').style.display = ok ? 'none' : '';
  document.getElementById('cmp-body').classList.toggle('hidden', !ok);
}

function refreshRepSelector() {
  const sel = document.getElementById('cmp-rep-select');
  if (!sel) return;
  const maxReps = Math.max(
    0, ...COMPARE_STATE.sessions.map(s => (s.data.reps || []).length)
  );
  sel.innerHTML = '<option value="0">Todas (sobrepostas)</option>' +
    Array.from({ length: maxReps }, (_, i) =>
      `<option value="${i + 1}">Rep ${i + 1}</option>`
    ).join('');
}


// ── Defensive chart renderer ──────────────────────────────────────────────────

function cmpChart(containerId, traces, layout, options = {}) {
  const el = document.getElementById(containerId);
  if (!el) return;
  el.style.minHeight = el.style.minHeight || '280px';
  el.style.width = '100%';

  const empty = !traces?.length ||
    traces.every(t => !t.x?.length && !t.y?.length && !t.r?.length);
  if (empty) {
    el.innerHTML = `<div style="display:flex;align-items:center;justify-content:center;
      height:280px;flex-direction:column;gap:8px;color:#444;">
      <span style="font-size:24px;">📊</span>
      <span style="font-size:11px;font-family:monospace;">Sem dados suficientes</span>
    </div>`;
    return;
  }

  const finalLayout = {
    ...BASE_LAYOUT,
    showlegend: options.legend ?? true,
    ...layout,
  };
  try {
    Plotly.react(el, traces, finalLayout, CHART_CFG);
  } catch (_) {
    try { Plotly.newPlot(el, traces, finalLayout, CHART_CFG); } catch (err) {
      el.innerHTML = `<div style="color:#ff4d6d;padding:16px;font-size:11px;">Erro: ${err.message}</div>`;
    }
  }
}


// ── Overview tab ──────────────────────────────────────────────────────────────

function renderCmpMainChart() {
  const traces = COMPARE_STATE.sessions.map(s => {
    const reps = s.data.reps || [];
    return {
      x: reps.map(r => r.rep_number),
      y: reps.map(r => r.peak_velocity ?? 0),
      type: 'scatter', mode: 'lines+markers',
      name: s.label,
      line: { color: s.color, width: 2.5 },
      marker: { size: 7, color: s.color },
      hovertemplate: `${s.label}<br>Rep %{x}<br>%{y:.3f} m/s<extra></extra>`,
    };
  });

  cmpChart('cmp-chart-main', traces, {
    xaxis: { title: 'Repetição', dtick: 1 },
    yaxis: { title: 'm/s' },
  });
}

function renderCmpKpiTable() {
  const el = document.getElementById('cmp-kpi-table');
  if (!el) return;

  const KPI_ROWS = [
    { key: 'peak_velocity',   label: 'V. Pico',   unit: 'm/s', higher: true,  scale: 1,   fmt: 3 },
    { key: 'mean_velocity',   label: 'V. Média',  unit: 'm/s', higher: true,  scale: 1,   fmt: 3 },
    { key: 'concentric_vel',  label: 'V. Conc.',  unit: 'm/s', higher: true,  scale: 1,   fmt: 3 },
    { key: 'range_of_motion', label: 'Amplitude', unit: 'cm',  higher: true,  scale: 100, fmt: 1 },
    { key: 'path_deviation',  label: 'Desvio',    unit: 'mm',  higher: false, scale: 1,   fmt: 1 },
    { key: 'estimated_1rm',   label: '1RM Est.',  unit: 'kg',  higher: true,  scale: 1,   fmt: 1 },
  ];

  const sessions = COMPARE_STATE.sessions;
  const thead = `<tr>
    <th>Métrica</th>
    ${sessions.map(s =>
      `<th style="color:${s.color};border-bottom:2px solid ${s.color};">${s.label}</th>`
    ).join('')}
  </tr>`;

  const rows = KPI_ROWS.map(m => {
    const vals = sessions.map(s => {
      const reps = s.data.reps || [];
      const raw  = reps.map(r => (r[m.key] ?? 0) * m.scale);
      return raw.length ? Math.max(...raw) : 0;
    });
    const best  = m.higher ? Math.max(...vals) : Math.min(...vals);
    const worst = m.higher ? Math.min(...vals) : Math.max(...vals);
    const cells = vals.map(v => {
      const isBest  = v === best;
      const isWorst = v === worst && sessions.length > 1 && v !== best;
      const bg = isBest  ? 'rgba(57,255,20,0.10)'
               : isWorst ? 'rgba(255,45,45,0.10)'
               : 'transparent';
      return `<td style="background:${bg};text-align:right;">
        ${v.toFixed(m.fmt)} <span style="color:var(--text-dim);font-size:9px;">${m.unit}</span>
        ${isBest ? '<span style="color:#39ff14;margin-left:4px;">↑</span>' : ''}
      </td>`;
    }).join('');
    return `<tr><td>${m.label}</td>${cells}</tr>`;
  }).join('');

  el.innerHTML = `
    <table class="rep-table compare-kpi-table">
      <thead>${thead}</thead>
      <tbody>${rows}</tbody>
    </table>`;
}

function renderCmpRadarChart() {
  const AXES = [
    { key: 'peak_velocity',   label: 'V. Pico',   max: 1.5, invert: false },
    { key: 'mean_velocity',   label: 'V. Média',  max: 1.2, invert: false },
    { key: 'concentric_vel',  label: 'V. Conc.',  max: 1.2, invert: false },
    { key: 'range_of_motion', label: 'Amplitude', max: 1.2, invert: false },
    { key: 'eccentric_vel',   label: 'Controle',  max: 0.8, invert: false },
    { key: 'path_deviation',  label: 'Precisão',  max: 30,  invert: true  },
  ];

  const traces = COMPARE_STATE.sessions.map(s => {
    const reps = s.data.reps || [];
    const vals = AXES.map(a => {
      const avg = reps.reduce((sum, r) => sum + (r[a.key] ?? 0), 0) / (reps.length || 1);
      const pct = Math.min(1, avg / a.max);
      return (a.invert ? 1 - pct : pct) * 100;
    });
    return {
      type: 'scatterpolar',
      r    : [...vals, vals[0]],
      theta: [...AXES.map(a => a.label), AXES[0].label],
      fill : 'toself',
      fillcolor: s.color + '28',
      line : { color: s.color, width: 2 },
      name : s.label,
    };
  });

  cmpChart('cmp-chart-radar', traces, {
    polar: {
      radialaxis  : { visible: true, range: [0, 100],
                      gridcolor: '#2a2a3a', color: '#555',
                      tickfont: { size: 9 } },
      angularaxis : { gridcolor: '#2a2a3a', color: '#777' },
      bgcolor     : 'transparent',
    },
    margin: { l: 40, r: 40, t: 40, b: 40 },
  });
}


// ── Metrics tab ───────────────────────────────────────────────────────────────

function renderCmpMetricChart() {
  const metric = COMPARE_STATE.filters.metric;
  const norm   = COMPARE_STATE.filters.normalize;
  const meta   = METRIC_META[metric] || { scale: 1, unit: '', label: metric };

  const traces = COMPARE_STATE.sessions.map(s => {
    const reps = s.data.reps || [];
    const raw  = reps.map(r => (r[metric] ?? 0) * meta.scale);
    const base = norm && raw[0] > 0 ? raw[0] : 1;
    const y    = raw.map(v => norm ? (v / base * 100) : v);
    return {
      x: reps.map(r => r.rep_number), y,
      type: 'scatter', mode: 'lines+markers',
      name: s.label,
      line: { color: s.color, width: 2.5 },
      marker: { size: 7, color: s.color },
      hovertemplate: `${s.label}<br>Rep %{x}<br>%{y:.${norm ? 1 : 3}f}${norm ? '%' : ''}<extra></extra>`,
    };
  });

  cmpChart('cmp-chart-metric', traces, {
    xaxis: { title: 'Repetição', dtick: 1 },
    yaxis: { title: norm ? '% relativo à Rep 1' : `${meta.label} (${meta.unit})` },
  });
}

function renderCmpProgressionChart() {
  const metric = COMPARE_STATE.filters.metric;
  const meta   = METRIC_META[metric] || { scale: 1, unit: '' };

  const traces = COMPARE_STATE.sessions.map(s => {
    const reps = s.data.reps || [];
    const peak = reps.length ? Math.max(...reps.map(r => (r[metric] ?? 0) * meta.scale)) : 0;
    return {
      x: [(s.data.recorded_at || '').slice(0, 10)],
      y: [peak],
      type: 'scatter', mode: 'markers+text',
      name: s.label,
      text: [peak.toFixed(2)],
      textposition: 'top center',
      marker: { size: 14, color: s.color },
    };
  });

  cmpChart('cmp-chart-progression', traces, {
    xaxis: { title: 'Data', type: 'date' },
    yaxis: { title: `${meta.label || ''} (${meta.unit || ''})` },
  });
}

function renderCmpPhasesChart() {
  const sessions = COMPARE_STATE.sessions;
  const x = sessions.map(s => s.label);

  const concY = sessions.map(s => {
    const reps = s.data.reps || [];
    return reps.reduce((a, r) => a + (r.concentric_vel ?? 0), 0) / (reps.length || 1);
  });
  const eccY = sessions.map(s => {
    const reps = s.data.reps || [];
    return reps.reduce((a, r) => a + (r.eccentric_vel ?? 0), 0) / (reps.length || 1);
  });

  cmpChart('cmp-chart-phases', [
    { x, y: concY, type: 'bar', name: 'Concentrico',
      marker: { color: sessions.map(s => s.color), opacity: 0.85 } },
    { x, y: eccY,  type: 'bar', name: 'Excentrico',
      marker: { color: sessions.map(s => s.color), opacity: 0.4 } },
  ], {
    barmode: 'group',
    xaxis: { title: '' },
    yaxis: { title: 'm/s' },
  });
}


// ── Path tab ──────────────────────────────────────────────────────────────────

function renderComparePathChart() {
  const repNum = parseInt(document.getElementById('cmp-rep-select')?.value || '0');

  const traces = COMPARE_STATE.sessions.flatMap(s => {
    let points;
    if (repNum > 0) {
      const rep = (s.data.reps || []).find(r => r.rep_number === repNum);
      points    = rep?.points || [];
    } else {
      points = (s.data.reps || []).flatMap(r => r.points || []);
    }
    if (!points.length) return [];

    const hasMetric = points.some(p => p.x_m !== 0 || p.y_m !== 0);
    return [{
      x: points.map(p => hasMetric ? p.x_m * 100 : p.x_px / 10),
      y: points.map(p => hasMetric ? -p.y_m * 100 : -p.y_px / 10),
      type: 'scatter', mode: 'lines',
      name: s.label,
      line: { color: s.color, width: 2 },
      hovertemplate: `${s.label}<br>X: %{x:.1f}<br>Y: %{y:.1f}<extra></extra>`,
    }];
  });

  cmpChart('cmp-chart-path', traces, {
    xaxis: { title: 'Horizontal (cm)', scaleanchor: 'y',
             zeroline: true, zerolinecolor: '#444', zerolinewidth: 1 },
    yaxis: { title: 'Vertical (cm)' },
  });
}


// ── Table tab ─────────────────────────────────────────────────────────────────

function renderCompareRepTable() {
  const thead = document.getElementById('cmp-rep-thead');
  const tbody = document.getElementById('cmp-rep-tbody');
  if (!thead || !tbody) return;

  const sessions = COMPARE_STATE.sessions;
  const maxReps  = Math.max(0, ...sessions.map(s => (s.data.reps || []).length));

  thead.innerHTML = `
    <tr>
      <th rowspan="2">Rep</th>
      ${sessions.map(s =>
        `<th colspan="3" style="color:${s.color};border-bottom:2px solid ${s.color};">${s.label}</th>`
      ).join('')}
    </tr>
    <tr>${sessions.map(() =>
      `<th>V.Pico</th><th>V.Média</th><th>Desvio</th>`
    ).join('')}</tr>`;

  tbody.innerHTML = Array.from({ length: maxReps }, (_, i) => {
    const repNum = i + 1;
    const cells  = sessions.map(s => {
      const rep = (s.data.reps || []).find(r => r.rep_number === repNum);
      if (!rep) return `<td colspan="3" style="color:var(--text-dim);text-align:center;">—</td>`;
      return `<td class="td-num">${rep.peak_velocity.toFixed(3)}</td>
              <td class="td-num">${rep.mean_velocity.toFixed(3)}</td>
              <td class="td-num">${rep.path_deviation.toFixed(1)}</td>`;
    }).join('');
    return `<tr><td class="td-center">${repNum}</td>${cells}</tr>`;
  }).join('');
}


// ── Master update ─────────────────────────────────────────────────────────────

function updateAllCharts() {
  if (COMPARE_STATE.sessions.length < 2) return;
  COMPARE_STATE.filters.metric    = document.getElementById('cmp-metric-select')?.value || 'peak_velocity';
  COMPARE_STATE.filters.normalize = document.getElementById('cmp-normalize')?.checked ?? false;
  renderCmpMainChart();
  renderCmpKpiTable();
  renderCmpRadarChart();
  renderCmpMetricChart();
  renderCmpProgressionChart();
  renderCmpPhasesChart();
  renderComparePathChart();
  renderCompareRepTable();
}

function updateCompareCharts() { updateAllCharts(); }
function onMetricChange() {
  const sel = document.getElementById('cmp-metric-select');
  const titleEl = document.getElementById('cmp-metrics-chart-title');
  if (titleEl && sel) titleEl.textContent = (METRIC_META[sel.value]?.label || 'Métrica') + ' por Repetição';
  updateAllCharts();
}


// ── Expose globals ────────────────────────────────────────────────────────────

window.initCompare            = initCompare;
window.addSession             = addSession;
window.removeSession          = removeSession;
window.togglePicker           = togglePicker;
window.filterPicker           = filterPicker;
window.updateCompareCharts    = updateCompareCharts;
window.onMetricChange         = onMetricChange;
window.renderComparePathChart = renderComparePathChart;
