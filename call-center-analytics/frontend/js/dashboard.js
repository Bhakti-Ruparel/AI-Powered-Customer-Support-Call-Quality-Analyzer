/* dashboard.js — loads all charts and the calls table */

const CHART_DEFAULTS = {
  color:  '#6c63ff',
  good:   '#22c55e',
  partial:'#f59e0b',
  bad:    '#ef4444',
  grid:   'rgba(255,255,255,0.06)',
  text:   '#8892a4',
};

Chart.defaults.color          = CHART_DEFAULTS.text;
Chart.defaults.borderColor    = CHART_DEFAULTS.grid;
Chart.defaults.font.family    = "'Segoe UI', system-ui, sans-serif";

// ── Helpers ───────────────────────────────────────────────────────────────────

function makeChart(id, config) {
  const ctx = document.getElementById(id);
  if (!ctx) return null;
  return new Chart(ctx, config);
}

async function fetchJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url} → ${r.status}`);
  return r.json();
}

// ── KPI Cards ─────────────────────────────────────────────────────────────────

async function loadKPIs() {
  try {
    const d = await fetchJSON('/stats/overview');
    document.getElementById('kpi-total').textContent = d.total_calls.toLocaleString();
    document.getElementById('kpi-dur').textContent   = d.avg_duration_min;
    document.getElementById('kpi-score').textContent = d.avg_quality_score;
    document.getElementById('kpi-good').textContent  = d.good_calls_pct + '%';
    document.getElementById('kpi-hold').textContent  = d.calls_with_hold.toLocaleString();
  } catch(e) { console.warn('KPI load failed', e); }
}

// ── Quality Donut ─────────────────────────────────────────────────────────────

async function loadQualityChart() {
  try {
    const d = await fetchJSON('/stats/quality');
    makeChart('chart-quality', {
      type: 'doughnut',
      data: {
        labels: ['GOOD', 'PARTIAL', 'BAD'],
        datasets: [{
          data: [d.GOOD, d.PARTIAL, d.BAD],
          backgroundColor: [CHART_DEFAULTS.good, CHART_DEFAULTS.partial, CHART_DEFAULTS.bad],
          borderWidth: 0,
          hoverOffset: 8,
        }],
      },
      options: {
        cutout: '65%',
        plugins: {
          legend: { position: 'bottom', labels: { padding: 16, usePointStyle: true } },
          tooltip: {
            callbacks: {
              label: ctx => ` ${ctx.label}: ${ctx.raw} (${(ctx.raw/d.total*100).toFixed(1)}%)`
            }
          }
        },
      },
    });
  } catch(e) { console.warn('Quality chart failed', e); }
}

// ── Criteria Bar ──────────────────────────────────────────────────────────────

async function loadCriteriaChart() {
  try {
    const d = await fetchJSON('/stats/criteria');
    const labels = Object.keys(d);
    const values = Object.values(d);
    makeChart('chart-criteria', {
      type: 'bar',
      data: {
        labels,
        datasets: [{
          label: 'Pass Rate (%)',
          data: values,
          backgroundColor: [CHART_DEFAULTS.good, CHART_DEFAULTS.partial, CHART_DEFAULTS.bad],
          borderRadius: 6,
          borderSkipped: false,
        }],
      },
      options: {
        scales: {
          y: { min: 0, max: 100, grid: { color: CHART_DEFAULTS.grid },
               ticks: { callback: v => v + '%' } },
          x: { grid: { display: false } },
        },
        plugins: { legend: { display: false } },
      },
    });
  } catch(e) { console.warn('Criteria chart failed', e); }
}

// ── Skills Horizontal Bar ─────────────────────────────────────────────────────

async function loadSkillsChart() {
  try {
    const d      = await fetchJSON('/stats/skills');
    const labels = Object.keys(d);
    const values = Object.values(d);
    const avg    = values.reduce((a,b) => a+b, 0) / values.length;
    makeChart('chart-skills', {
      type: 'bar',
      data: {
        labels,
        datasets: [{
          label: 'Avg Quality Score',
          data: values,
          backgroundColor: values.map(v => v >= avg ? CHART_DEFAULTS.good : CHART_DEFAULTS.bad),
          borderRadius: 6,
          borderSkipped: false,
        }],
      },
      options: {
        indexAxis: 'y',
        scales: {
          x: { min: 0, max: 100, grid: { color: CHART_DEFAULTS.grid } },
          y: { grid: { display: false } },
        },
        plugins: {
          legend: { display: false },
          annotation: {
            annotations: {
              avgLine: { type: 'line', xMin: avg, xMax: avg,
                         borderColor: '#6c63ff', borderWidth: 2, borderDash: [4,4] }
            }
          }
        },
      },
    });
  } catch(e) { console.warn('Skills chart failed', e); }
}

// ── Daily Line Chart ──────────────────────────────────────────────────────────

async function loadDailyChart() {
  try {
    const d      = await fetchJSON('/stats/daily');
    const labels = Object.keys(d);
    const values = Object.values(d);
    makeChart('chart-daily', {
      type: 'line',
      data: {
        labels,
        datasets: [{
          label: 'Calls',
          data: values,
          borderColor: CHART_DEFAULTS.color,
          backgroundColor: 'rgba(108,99,255,0.1)',
          fill: true,
          tension: 0.4,
          pointRadius: 3,
          pointHoverRadius: 6,
        }],
      },
      options: {
        scales: {
          x: { grid: { display: false },
               ticks: { maxTicksLimit: 12, maxRotation: 30 } },
          y: { grid: { color: CHART_DEFAULTS.grid }, beginAtZero: true },
        },
        plugins: { legend: { display: false } },
      },
    });
  } catch(e) { console.warn('Daily chart failed', e); }
}

// ── Hourly Bar ────────────────────────────────────────────────────────────────

async function loadHourlyChart() {
  try {
    const d      = await fetchJSON('/stats/hourly');
    const labels = Array.from({length: 24}, (_, i) => `${i}:00`);
    const values = labels.map((_, i) => d[i] || 0);
    makeChart('chart-hourly', {
      type: 'bar',
      data: {
        labels,
        datasets: [{
          label: 'Calls',
          data: values,
          backgroundColor: 'rgba(0,212,170,0.7)',
          borderRadius: 4,
          borderSkipped: false,
        }],
      },
      options: {
        scales: {
          x: { grid: { display: false }, ticks: { maxRotation: 45 } },
          y: { grid: { color: CHART_DEFAULTS.grid }, beginAtZero: true },
        },
        plugins: { legend: { display: false } },
      },
    });
  } catch(e) { console.warn('Hourly chart failed', e); }
}

// ── Duration Pie ──────────────────────────────────────────────────────────────

async function loadDurationChart() {
  try {
    const d = await fetchJSON('/stats/duration');
    makeChart('chart-duration', {
      type: 'pie',
      data: {
        labels: Object.keys(d),
        datasets: [{
          data: Object.values(d),
          backgroundColor: ['#6c63ff','#00d4aa','#f59e0b','#ef4444'],
          borderWidth: 0,
          hoverOffset: 8,
        }],
      },
      options: {
        plugins: { legend: { position: 'bottom', labels: { padding: 14, usePointStyle: true } } },
      },
    });
  } catch(e) { console.warn('Duration chart failed', e); }
}

// ── Calls Table ───────────────────────────────────────────────────────────────

let currentPage = 1;

async function loadCallsTable(page = 1) {
  currentPage = page;
  try {
    const d    = await fetchJSON(`/calls?page=${page}&page_size=10`);
    const tbody = document.getElementById('calls-tbody');
    if (!tbody) return;

    tbody.innerHTML = d.data.map(row => {
      const label = (row.quality_label || '').toUpperCase();
      const cls   = label === 'GOOD' ? 'good' : label === 'BAD' ? 'bad' : 'partial';
      const dur   = row.totalDurationSeconds
                    ? (row.totalDurationSeconds / 60).toFixed(1) : '—';
      const date  = row.contactStart
                    ? row.contactStart.substring(0, 10) : '—';
      const skill = (row.skillName || '').split('.')[0] || '—';
      return `<tr>
        <td>${row.contactId || '—'}</td>
        <td><span class="badge badge-${cls}">${label || '—'}</span></td>
        <td>${row.quality_score ?? '—'}</td>
        <td>${skill}</td>
        <td>${dur}</td>
        <td>${date}</td>
      </tr>`;
    }).join('');

    // Pagination
    const totalPages = Math.ceil(d.total / 10);
    const pg = document.getElementById('pagination');
    if (!pg) return;
    pg.innerHTML = '';

    const addBtn = (label, p, active = false) => {
      const b = document.createElement('button');
      b.className = `page-btn${active ? ' active' : ''}`;
      b.textContent = label;
      b.onclick = () => loadCallsTable(p);
      pg.appendChild(b);
    };

    if (page > 1)         addBtn('‹ Prev', page - 1);
    for (let i = Math.max(1, page-2); i <= Math.min(totalPages, page+2); i++)
      addBtn(i, i, i === page);
    if (page < totalPages) addBtn('Next ›', page + 1);

  } catch(e) { console.warn('Calls table failed', e); }
}

// ── Init ──────────────────────────────────────────────────────────────────────

(async () => {
  await Promise.all([
    loadKPIs(),
    loadQualityChart(),
    loadCriteriaChart(),
    loadSkillsChart(),
    loadDailyChart(),
    loadHourlyChart(),
    loadDurationChart(),
    loadCallsTable(1),
  ]);
})();

// ── Live Feed ─────────────────────────────────────────────────────────────────

let _liveCount = 0;
let _sse       = null;

function startSSE() {
  if (_sse) return;
  _sse = new EventSource('/ingest/stream');
  document.getElementById('live-dot').classList.add('live-dot-active');
  document.getElementById('live-status').textContent = 'Connected';

  _sse.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    appendFeedRow(ev);
  };
  _sse.onerror = () => {
    document.getElementById('live-status').textContent = 'Reconnecting…';
  };
}

function appendFeedRow(ev) {
  const feed  = document.getElementById('live-feed');
  if (!feed) return;
  _liveCount++;
  const label = ev.predicted_label || ev.quality_label || '?';
  const color = label === 'GOOD' ? '#22c55e' : label === 'BAD' ? '#ef4444' : '#f59e0b';
  const ts    = new Date().toLocaleTimeString();
  const row   = document.createElement('div');
  row.style.cssText = 'padding:2px 0;border-bottom:1px solid rgba(255,255,255,0.04)';
  row.innerHTML = `<span style="color:var(--text-muted)">[${ts}]</span> `
    + `<span style="color:#6c63ff">${ev.contactId || '—'}</span> `
    + `<span style="color:${color};font-weight:700">${label}</span> `
    + `score:<span style="color:#00d4aa">${(ev.predicted_score||0).toFixed(1)}</span> `
    + `fw:<span style="color:#f59e0b">${(ev.framework_score||0).toFixed(1)}</span> `
    + `<span style="color:var(--text-muted)">${(ev.skillName||'').split('.')[0]}</span>`;
  feed.appendChild(row);
  feed.scrollTop = feed.scrollHeight;
  document.getElementById('live-total').textContent = _liveCount;
}

async function runSimulation() {
  const n   = parseInt(document.getElementById('sim-n').value) || 5;
  const btn = document.querySelector('[onclick="runSimulation()"]');
  btn.textContent = '⏳ Running…';
  btn.disabled    = true;
  document.getElementById('live-status').textContent = `Simulating ${n} calls…`;

  try {
    const res  = await fetch('/ingest/simulate', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ n }),
    });
    const data = await res.json();
    // Manually append results (SSE may lag)
    (data.results || []).forEach(appendFeedRow);

    // Refresh live stats
    const stats = await fetchJSON('/ingest/status');
    if (stats.avg_predicted_score !== undefined)
      document.getElementById('live-avg-score').textContent = stats.avg_predicted_score;
    if (stats.avg_framework_score !== undefined)
      document.getElementById('live-avg-fw').textContent = stats.avg_framework_score;

    document.getElementById('live-status').textContent = `Done — ${data.ingested} calls processed`;
  } catch(e) {
    document.getElementById('live-status').textContent = 'Error: ' + e.message;
  } finally {
    btn.textContent = '▶ Simulate';
    btn.disabled    = false;
  }
}

function clearFeed() {
  document.getElementById('live-feed').innerHTML = '';
  _liveCount = 0;
  document.getElementById('live-total').textContent = '0';
}

// Start SSE on page load — deferred so page renders first
setTimeout(startSSE, 500);

// ── Persona Switcher ──────────────────────────────────────────────────────────

let _personaData = null;

async function loadPersonaData() {
  if (_personaData) return _personaData;
  _personaData = await fetchJSON('/stats/personas');
  return _personaData;
}

const PERSONA_CONFIG = {
  manager: {
    title: "👔 Manager — Overall Performance",
    color: "#6c63ff",
    cards: d => [
      { icon: "📞", val: d.total_calls.toLocaleString(), label: "Total Calls" },
      { icon: "✅", val: d.good_pct + "%",               label: "Good Calls" },
      { icon: "❌", val: d.bad_pct + "%",                label: "Bad Calls" },
      { icon: "⭐", val: d.avg_quality_score,            label: "Avg Quality Score" },
      { icon: "⏱️", val: d.avg_duration_min + " min",   label: "Avg Duration" },
    ]
  },
  operations: {
    title: "⚙️ Operations — Efficiency & Staffing",
    color: "#00d4aa",
    cards: d => [
      { icon: "🕐", val: d.peak_hour,          label: "Peak Hour" },
      { icon: "⏱️", val: d.avg_handle_min + " min", label: "Avg Handle Time" },
      { icon: "📝", val: d.avg_acw_sec + "s",  label: "Avg ACW" },
      { icon: "🔢", val: d.avg_queue_sec + "s",label: "Avg Queue Wait" },
      { icon: "⏸️", val: d.calls_with_hold + "%", label: "Calls with Hold" },
    ]
  },
  cx: {
    title: "💬 CX Manager — Customer Experience",
    color: "#f59e0b",
    cards: d => [
      { icon: "👋", val: (d.greeting_pct ?? "—") + "%",  label: "Greeting Pass Rate" },
      { icon: "🔐", val: (d.auth_pct ?? "—") + "%",      label: "Auth Pass Rate" },
      { icon: "🤝", val: (d.offer_pct ?? "—") + "%",     label: "Offer Assist Rate" },
      { icon: "⚠️", val: (d.long_calls_pct ?? "—") + "%",label: "Long Calls (>P95)" },
    ]
  },
  agent: {
    title: "🎧 Agent — Workload & Performance",
    color: "#22c55e",
    cards: d => [
      { icon: "👤", val: d.unique_agents,        label: "Unique Agents" },
      { icon: "📞", val: d.calls_per_agent,      label: "Calls per Agent" },
      { icon: "⏸️", val: d.avg_hold_sec + "s",  label: "Avg Hold Time" },
      { icon: "💬", val: d.avg_agent_words,      label: "Avg Agent Words" },
    ]
  },
  product: {
    title: "📦 Product — Issue Hotspots",
    color: "#ef4444",
    cards: d => [
      { icon: "❌", val: d.bad_call_count?.toLocaleString() ?? "—", label: "Bad Calls Total" },
      ...(d.top_problem_queues || []).map((q, i) => ({
        icon: "🔴", val: q, label: `Problem Queue #${i+1}`
      })),
    ]
  },
  datascience: {
    title: "🔬 Data Science — Model Metrics",
    color: "#a78bfa",
    cards: d => [
      { icon: "🎯", val: d.model_accuracy + "%", label: "Test Accuracy" },
      { icon: "📐", val: d.f1_macro + "%",       label: "F1-Macro (CV)" },
      { icon: "🧠", val: d.features_used,        label: "Features Used" },
      { icon: "📚", val: d.training_samples.toLocaleString(), label: "Training Samples" },
      { icon: "🧪", val: d.test_samples.toLocaleString(),     label: "Test Samples" },
    ]
  },
};

async function switchPersona(btn) {
  // Update active button
  document.querySelectorAll('.persona-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');

  const persona = btn.dataset.persona;
  const insightsEl = document.getElementById('persona-insights');
  const cardsEl    = document.getElementById('persona-cards');

  if (persona === 'all') {
    insightsEl.style.display = 'none';
    return;
  }

  insightsEl.style.display = 'block';
  cardsEl.innerHTML = '<div style="color:var(--text-muted);padding:1rem">Loading…</div>';

  const data   = await loadPersonaData();
  const config = PERSONA_CONFIG[persona];
  const pdata  = data[persona];

  if (!config || !pdata) return;

  const cards = config.cards(pdata);
  cardsEl.innerHTML = `
    <div class="persona-title" style="border-left:4px solid ${config.color}">${config.title}</div>
    <div class="persona-kpi-row">
      ${cards.map(c => `
        <div class="persona-kpi-card" style="border-top:3px solid ${config.color}">
          <div class="persona-icon">${c.icon}</div>
          <div class="persona-val">${c.val}</div>
          <div class="persona-label">${c.label}</div>
        </div>`).join('')}
    </div>`;
}

// ── Customer Insights ─────────────────────────────────────────────────────────

let _insightCharts = {};

function destroyInsightCharts() {
  Object.values(_insightCharts).forEach(c => c && c.destroy());
  _insightCharts = {};
}

async function loadCustomerInsights() {
  destroyInsightCharts();

  const [issues, sentiment, emotions, signals] = await Promise.all([
    fetchJSON('/insights/issues').catch(() => ({})),
    fetchJSON('/insights/sentiment').catch(() => ({})),
    fetchJSON('/insights/emotions').catch(() => ({})),
    fetchJSON('/insights/signals').catch(() => ({})),
  ]);

  // Populate issue filter dropdown
  const sel = document.getElementById('issue-filter');
  if (sel) {
    sel.innerHTML = '<option value="">All Issues</option>';
    Object.keys(issues).forEach(issue => {
      const opt = document.createElement('option');
      opt.value = issue;
      opt.textContent = `${issue} (${issues[issue]})`;
      sel.appendChild(opt);
    });
  }

  // Sentiment donut
  const sentLabels = Object.keys(sentiment);
  const sentCounts = sentLabels.map(l => sentiment[l].cnt || 0);
  const sentColors = sentLabels.map(l =>
    l === 'Positive' ? '#22c55e' : l === 'Negative' ? '#ef4444' : '#6c63ff'
  );
  _insightCharts.sentiment = makeChart('chart-sentiment', {
    type: 'doughnut',
    data: {
      labels: sentLabels,
      datasets: [{ data: sentCounts, backgroundColor: sentColors, borderWidth: 0, hoverOffset: 8 }],
    },
    options: {
      cutout: '65%',
      plugins: { legend: { position: 'bottom', labels: { padding: 14, usePointStyle: true } } },
    },
  });

  // Emotions bar
  const emoLabels = Object.keys(emotions).map(e => e.charAt(0).toUpperCase() + e.slice(1));
  const emoCounts = Object.values(emotions).map(e => e.count || 0);
  const emoColors = {
    Angry:'#D32F2F', Upset:'#E64A19', Frustrated:'#F57C00',
    Confused:'#7B1FA2', Anxious:'#1565C0', Impatient:'#FF8F00', Satisfied:'#388E3C'
  };
  _insightCharts.emotions = makeChart('chart-emotions', {
    type: 'bar',
    data: {
      labels: emoLabels,
      datasets: [{
        label: 'Calls',
        data: emoCounts,
        backgroundColor: emoLabels.map(l => emoColors[l] || '#6c63ff'),
        borderRadius: 6,
        borderSkipped: false,
      }],
    },
    options: {
      scales: {
        x: { grid: { display: false } },
        y: { grid: { color: CHART_DEFAULTS.grid }, beginAtZero: true },
      },
      plugins: { legend: { display: false } },
    },
  });

  // Issues horizontal bar
  const issueLabels = Object.keys(issues);
  const issueCounts = Object.values(issues);
  _insightCharts.issues = makeChart('chart-issues', {
    type: 'bar',
    data: {
      labels: issueLabels,
      datasets: [{
        label: 'Calls',
        data: issueCounts,
        backgroundColor: 'rgba(108,99,255,0.75)',
        borderRadius: 6,
        borderSkipped: false,
      }],
    },
    options: {
      indexAxis: 'y',
      scales: {
        x: { grid: { color: CHART_DEFAULTS.grid }, beginAtZero: true },
        y: { grid: { display: false } },
      },
      plugins: { legend: { display: false } },
    },
  });

  // Signal KPI cards
  const sigMap = {
    escalation:     { id: 'sig-escalation', key: 'escalation' },
    repeat_contact: { id: 'sig-repeat',     key: 'repeat_contact' },
    resolution:     { id: 'sig-resolution', key: 'resolution' },
    urgency:        { id: 'sig-urgency',    key: 'urgency' },
  };
  Object.values(sigMap).forEach(({ id, key }) => {
    const el = document.getElementById(id);
    if (el && signals[key]) el.textContent = `${signals[key].count} (${signals[key].pct}%)`;
  });

  // Load transcript table
  await loadTranscriptTable(1);
}

async function loadTranscriptTable(page = 1) {
  const issue     = document.getElementById('issue-filter')?.value || '';
  const sentiment = document.getElementById('sentiment-filter')?.value || '';

  let url = `/insights/calls?page=${page}&page_size=10`;
  if (issue)     url += `&issue=${encodeURIComponent(issue)}`;
  if (sentiment) url += `&sentiment=${encodeURIComponent(sentiment)}`;

  try {
    const d     = await fetchJSON(url);
    const tbody = document.getElementById('transcript-tbody');
    if (!tbody) return;

    const EMOTION_ICONS = {
      emotion_angry:'😡', emotion_upset:'😞', emotion_frustrated:'😤',
      emotion_confused:'😕', emotion_anxious:'😰', emotion_impatient:'⏰', emotion_satisfied:'😊'
    };

    tbody.innerHTML = d.data.map(row => {
      const label   = (row.quality_label || '').toUpperCase();
      const cls     = label === 'GOOD' ? 'good' : label === 'BAD' ? 'bad' : 'partial';
      const date    = (row.contactStart || '').substring(0, 10) || '—';
      const skill   = (row.skillName || '').split('.')[0] || '—';
      const sentCls = row.sentiment === 'Positive' ? 'good' : row.sentiment === 'Negative' ? 'bad' : 'partial';

      const emotions = Object.entries(EMOTION_ICONS)
        .filter(([k]) => row[k] === 1 || row[k] === true)
        .map(([, icon]) => icon).join(' ') || '—';

      const flags = [
        row.escalation_request ? '🚨 Escalation' : '',
        row.repeat_contact     ? '🔁 Repeat'     : '',
        row.urgency_signal     ? '⚡ Urgent'      : '',
        row.resolution_signal  ? '✅ Resolved'    : '',
      ].filter(Boolean).join(' ') || '—';

      return `<tr style="cursor:pointer" onclick="openTranscript(${row.contactId})">
        <td style="color:#6c63ff;font-weight:600">${row.contactId || '—'}</td>
        <td>${row.primary_issue || '—'}</td>
        <td><span class="badge badge-${sentCls}">${row.sentiment || '—'}</span></td>
        <td style="font-size:1.1rem">${emotions}</td>
        <td style="font-size:.78rem">${flags}</td>
        <td><span class="badge badge-${cls}">${label || '—'}</span></td>
        <td>${skill}</td>
        <td>${date}</td>
      </tr>`;
    }).join('');

    // Pagination
    const totalPages = Math.ceil(d.total / 10);
    const pg = document.getElementById('transcript-pagination');
    if (!pg) return;
    pg.innerHTML = '';
    const addBtn = (label, p, active = false) => {
      const b = document.createElement('button');
      b.className = `page-btn${active ? ' active' : ''}`;
      b.textContent = label;
      b.onclick = () => loadTranscriptTable(p);
      pg.appendChild(b);
    };
    if (page > 1)          addBtn('‹ Prev', page - 1);
    for (let i = Math.max(1, page-2); i <= Math.min(totalPages, page+2); i++)
      addBtn(i, i, i === page);
    if (page < totalPages) addBtn('Next ›', page + 1);

  } catch(e) { console.warn('Transcript table failed', e); }
}

function openTranscript(contactId) {
  // Opens the predict page pre-filled with the contact ID for transcript review
  window.open(`/predict-page?contact_id=${contactId}`, '_blank');
}

// ── Patch switchPersona to handle customer tab ────────────────────────────────

const _origSwitchPersona = switchPersona;
switchPersona = async function(btn) {
  const persona = btn.dataset.persona;
  const panel   = document.getElementById('customer-insights-panel');

  if (persona === 'customer') {
    document.querySelectorAll('.persona-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('persona-insights').style.display = 'none';
    if (panel) panel.style.display = 'block';
    await loadCustomerInsights();
  } else {
    if (panel) panel.style.display = 'none';
    await _origSwitchPersona(btn);
  }
};
