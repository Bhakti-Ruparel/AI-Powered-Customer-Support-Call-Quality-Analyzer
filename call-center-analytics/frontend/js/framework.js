/* framework.js — Quality Framework Manager UI */

let fw = null;  // current framework object

// ── Load & render ─────────────────────────────────────────────────────────────

async function loadFramework() {
  const res = await fetch('/framework');
  fw = await res.json();
  document.getElementById('fw-version').textContent = 'v' + (fw.version || '1.0');
  renderTree();
  // Load KPIs async after tree renders — scores 2500 calls so may take a moment
  setTimeout(loadScoreKPIs, 100);
}

async function loadScoreKPIs() {
  try {
    const res = await fetch('/framework/scores');
    const d   = await res.json();
    document.getElementById('fw-mean').textContent    = d.mean;
    document.getElementById('fw-good').textContent    = d.good_pct + '%';
    document.getElementById('fw-partial').textContent = d.partial_pct + '%';
    document.getElementById('fw-bad').textContent     = d.bad_pct + '%';
  } catch(e) { console.warn('KPI load failed', e); }
}

function renderTree() {
  const container = document.getElementById('fw-tree');
  container.innerHTML = '';
  fw.sections.forEach((sec, si) => {
    container.appendChild(buildSectionEl(sec, si));
  });
}

// ── Build DOM elements ────────────────────────────────────────────────────────

function buildSectionEl(sec, si) {
  const el = document.createElement('div');
  el.className = 'fw-section' + (sec.enabled ? '' : ' fw-disabled');
  el.innerHTML = `
    <div class="fw-section-header">
      <div class="fw-row-left">
        <span class="fw-toggle" onclick="toggleEnabled('sections',${si})">${sec.enabled ? '🟢' : '⚫'}</span>
        <input class="fw-name-input" value="${esc(sec.name)}" onchange="fw.sections[${si}].name=this.value"/>
        <span class="fw-badge">Section</span>
      </div>
      <div class="fw-row-right">
        <label class="fw-weight-label">Weight</label>
        <input class="fw-weight-input" type="number" min="0" max="100" value="${sec.weight}"
               onchange="fw.sections[${si}].weight=+this.value"/>
        <button class="fw-btn-icon" title="Add Sub-section" onclick="addSubsection(${si})">＋</button>
        <button class="fw-btn-icon fw-btn-danger" title="Delete" onclick="deleteSection(${si})">🗑</button>
      </div>
    </div>
    <div class="fw-subsections" id="sec-${si}-subs"></div>`;
  const subsContainer = el.querySelector(`#sec-${si}-subs`);
  (sec.subsections || []).forEach((sub, subi) => {
    subsContainer.appendChild(buildSubsectionEl(sub, si, subi));
  });
  return el;
}

function buildSubsectionEl(sub, si, subi) {
  const el = document.createElement('div');
  el.className = 'fw-subsection' + (sub.enabled ? '' : ' fw-disabled');
  el.innerHTML = `
    <div class="fw-subsection-header">
      <div class="fw-row-left">
        <span class="fw-toggle" onclick="toggleEnabled('subsections',${si},${subi})">${sub.enabled ? '🟢' : '⚫'}</span>
        <input class="fw-name-input" value="${esc(sub.name)}" onchange="fw.sections[${si}].subsections[${subi}].name=this.value"/>
        <span class="fw-badge fw-badge-sub">Sub-section</span>
      </div>
      <div class="fw-row-right">
        <label class="fw-weight-label">Weight</label>
        <input class="fw-weight-input" type="number" min="0" max="100" value="${sub.weight}"
               onchange="fw.sections[${si}].subsections[${subi}].weight=+this.value"/>
        <button class="fw-btn-icon" title="Add Criterion" onclick="addCriterion(${si},${subi})">＋</button>
        <button class="fw-btn-icon fw-btn-danger" title="Delete" onclick="deleteSubsection(${si},${subi})">🗑</button>
      </div>
    </div>
    <div class="fw-criteria" id="sec-${si}-sub-${subi}-crits"></div>`;
  const critsContainer = el.querySelector(`#sec-${si}-sub-${subi}-crits`);
  (sub.criteria || []).forEach((crit, ci) => {
    critsContainer.appendChild(buildCriterionEl(crit, si, subi, ci));
  });
  return el;
}

function buildCriterionEl(crit, si, subi, ci) {
  const el = document.createElement('div');
  el.className = 'fw-criterion' + (crit.enabled ? '' : ' fw-disabled');
  el.innerHTML = `
    <div class="fw-criterion-row">
      <span class="fw-toggle" onclick="toggleEnabled('criteria',${si},${subi},${ci})">${crit.enabled ? '🟢' : '⚫'}</span>
      <input class="fw-name-input fw-crit-name" value="${esc(crit.name)}"
             onchange="fw.sections[${si}].subsections[${subi}].criteria[${ci}].name=this.value"/>
      <label class="fw-weight-label">Weight</label>
      <input class="fw-weight-input" type="number" min="0" max="100" value="${crit.weight}"
             onchange="fw.sections[${si}].subsections[${subi}].criteria[${ci}].weight=+this.value"/>
      <button class="fw-btn-icon fw-btn-danger" onclick="deleteCriterion(${si},${subi},${ci})">🗑</button>
    </div>`;
  return el;
}

// ── Mutations ─────────────────────────────────────────────────────────────────

function toggleEnabled(level, si, subi, ci) {
  if (level === 'sections')    fw.sections[si].enabled = !fw.sections[si].enabled;
  if (level === 'subsections') fw.sections[si].subsections[subi].enabled = !fw.sections[si].subsections[subi].enabled;
  if (level === 'criteria')    fw.sections[si].subsections[subi].criteria[ci].enabled = !fw.sections[si].subsections[subi].criteria[ci].enabled;
  renderTree();
}

function addSection() {
  fw.sections.push({ id: 'section_' + Date.now(), name: 'New Section', weight: 10, enabled: true, subsections: [] });
  renderTree();
}

function deleteSection(si) {
  if (!confirm('Delete this section?')) return;
  fw.sections.splice(si, 1);
  renderTree();
}

function addSubsection(si) {
  fw.sections[si].subsections.push({ id: 'sub_' + Date.now(), name: 'New Sub-section', weight: 10, enabled: true, criteria: [] });
  renderTree();
}

function deleteSubsection(si, subi) {
  if (!confirm('Delete this sub-section?')) return;
  fw.sections[si].subsections.splice(subi, 1);
  renderTree();
}

function addCriterion(si, subi) {
  fw.sections[si].subsections[subi].criteria.push({
    id: 'crit_' + Date.now(), name: 'New Criterion', weight: 10, enabled: true, dataset_col: null
  });
  renderTree();
}

function deleteCriterion(si, subi, ci) {
  fw.sections[si].subsections[subi].criteria.splice(ci, 1);
  renderTree();
}

// ── Save ──────────────────────────────────────────────────────────────────────

async function saveFramework() {
  const res = await fetch('/framework', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(fw),
  });
  if (res.ok) {
    showToast('Framework saved successfully.');
    loadScoreKPIs();
  } else {
    showToast('Save failed. Check the console.', true);
  }
}

// ── Score a call ──────────────────────────────────────────────────────────────

async function scoreCall() {
  const id  = document.getElementById('score-contact-id').value.trim();
  const out = document.getElementById('score-result');
  if (!id) { out.innerHTML = '<p style="color:var(--bad)">Enter a Contact ID.</p>'; return; }
  out.innerHTML = '<p style="color:var(--text-muted)">Scoring…</p>';
  try {
    const res  = await fetch(`/framework/score?contact_id=${id}`, { method: 'POST' });
    if (!res.ok) { const e = await res.json(); out.innerHTML = `<p style="color:var(--bad)">${e.detail}</p>`; return; }
    const data = await res.json();
    out.innerHTML = renderScoreResult(data);
  } catch(e) {
    out.innerHTML = `<p style="color:var(--bad)">Error: ${e.message}</p>`;
  }
}

function renderScoreResult(data) {
  const score = data.total_score;
  const color = score >= 80 ? 'var(--good)' : score >= 50 ? 'var(--partial)' : 'var(--bad)';
  let html = `
    <div class="score-result-card">
      <div class="score-big" style="color:${color}">${score}<span style="font-size:1rem">/100</span></div>
      <div class="score-label">Framework Score</div>`;
  for (const [, sec] of Object.entries(data.sections)) {
    html += `<div class="score-section">
      <div class="score-sec-header">
        <span>${sec.name}</span>
        <span style="color:${sec.score>=80?'var(--good)':sec.score>=50?'var(--partial)':'var(--bad)'}">${sec.score}</span>
      </div>`;
    for (const sub of sec.subsections) {
      html += `<div class="score-sub">${sub.name}: <strong>${sub.score}</strong>`;
      for (const c of sub.criteria) {
        html += `<div class="score-crit">${c.passed ? '✅' : '❌'} ${c.name}</div>`;
      }
      html += `</div>`;
    }
    html += `</div>`;
  }
  html += `</div>`;
  return html;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function esc(str) {
  return String(str).replace(/"/g, '&quot;').replace(/</g, '&lt;');
}

function showToast(msg, isError = false) {
  const t = document.createElement('div');
  t.className = 'fw-toast' + (isError ? ' fw-toast-error' : '');
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 3000);
}

// ── Init ──────────────────────────────────────────────────────────────────────
loadFramework();
