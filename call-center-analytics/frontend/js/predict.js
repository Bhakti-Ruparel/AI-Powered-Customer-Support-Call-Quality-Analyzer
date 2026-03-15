/* predict.js — ML quality prediction form */

const TIPS = {
  GOOD:    '✅ This call meets all quality standards. Greeting, authentication, and closing steps are present with strong agent engagement.',
  PARTIAL: '⚠️ This call partially meets quality standards. Some criteria may be missing — review greeting, authentication, or closing steps.',
  BAD:     '❌ This call falls below quality standards. Key steps like greeting or authentication appear to be missing. Agent engagement is low.',
};

async function runPrediction() {
  const agentWc   = parseInt(document.getElementById('f-agent-wc').value)   || 0;
  const custWc    = parseInt(document.getElementById('f-cust-wc').value)    || 0;
  const duration  = parseFloat(document.getElementById('f-duration').value) || 0;
  const holdSec   = parseFloat(document.getElementById('f-hold').value)     || 0;
  const queueSec  = parseFloat(document.getElementById('f-queue').value)    || 0;
  const acwSec    = parseFloat(document.getElementById('f-acw').value)      || 0;
  const greeting  = parseInt(document.getElementById('f-greeting').value);
  const auth      = parseInt(document.getElementById('f-auth').value);
  const closing   = parseInt(document.getElementById('f-closing').value);
  const silence   = parseInt(document.getElementById('f-silence').value)    || 0;

  const agentSec  = duration * 0.93;
  const holdRatio = agentSec > 0 ? holdSec / agentSec : 0;
  const acwRatio  = duration > 0 ? acwSec  / duration : 0;
  const total     = agentWc + custWc;
  const talkRatio = total > 0 ? agentWc / total : 0;

  const payload = {
    contact_id:             Date.now(),
    agent_conversation:     '',
    customer_conversation:  '',
    total_duration_seconds: duration,
    agent_seconds:          agentSec,
    hold_seconds:           holdSec,
    acw_seconds:            acwSec,
    in_queue_seconds:       queueSec,
    // feature fields read by the model
    agent_word_count:       agentWc,
    customer_word_count:    custWc,
    talk_ratio:             talkRatio,
    has_greeting:           greeting,
    has_closing:            closing,
    has_authentication:     auth,
    silence_count:          silence,
    hold_ratio:             holdRatio,
    acw_ratio:              acwRatio,
    queue_total:            queueSec,
    hour_of_day:            new Date().getHours(),
    day_of_week:            new Date().getDay(),
    is_weekend:             [0,6].includes(new Date().getDay()) ? 1 : 0,
    totalDurationSeconds:   duration,
    holdSeconds:            holdSec,
    ACWSeconds:             acwSec,
    inQueueSeconds:         queueSec,
  };

  const btn = document.querySelector('.btn-full');
  btn.textContent = '⏳ Predicting…';
  btn.disabled = true;

  try {
    const res  = await fetch('/predict', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify(payload),
    });

    if (!res.ok) {
      const text = await res.text();
      console.error('[predict] server error:', res.status, text);
      document.getElementById('result-card').style.display = 'none';
      document.getElementById('error-card').style.display  = 'block';
      document.querySelector('#error-card p').textContent  =
        `Server returned ${res.status}. Check the console for details.`;
      return;
    }

    const data = await res.json();
    showResult(data);

  } catch (err) {
    console.error('[predict] fetch error:', err);
    document.getElementById('result-card').style.display = 'none';
    document.getElementById('error-card').style.display  = 'block';
    document.querySelector('#error-card p').textContent  =
      `Could not reach the API. Make sure the server is running at http://localhost:8001 and open this page via http://localhost:8001/predict-page`;
  } finally {
    btn.textContent = '🔮 Predict Quality';
    btn.disabled = false;
  }
}

function showResult(data) {
  document.getElementById('error-card').style.display  = 'none';
  document.getElementById('result-card').style.display = 'block';

  const label = (data.predicted_label || 'PARTIAL').toUpperCase();
  const score = parseFloat(data.predicted_score || 0);
  const conf  = parseFloat(data.confidence || 0);

  const badge = document.getElementById('result-badge');
  badge.textContent = label;
  badge.className   = `result-label-badge badge-result-${label.toLowerCase()}`;

  document.getElementById('result-score').textContent = score.toFixed(1) + ' / 100';
  document.getElementById('result-conf').textContent  = (conf * 100).toFixed(1) + '%';

  document.getElementById('score-bar').style.width    = score + '%';
  document.getElementById('score-bar-label').textContent = `${score.toFixed(1)} / 100`;

  document.getElementById('result-tip').textContent = TIPS[label] || '';
}
