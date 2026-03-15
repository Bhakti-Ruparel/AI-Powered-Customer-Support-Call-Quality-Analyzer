/* main.js — shared across all pages (chatbot logic) */

const API = '';   // same origin — FastAPI serves both API and frontend

// ── Chatbot ───────────────────────────────────────────────────────────────────

function appendMsg(text, role) {
  const win    = document.getElementById('chat-window');
  if (!win) return;
  const div    = document.createElement('div');
  div.className = `msg ${role === 'user' ? 'user-msg' : 'bot-msg'}`;
  const safeText = role === 'bot'
    ? escapeHtml(text).replace(/\n/g, '<br>')
    : escapeHtml(text);
  div.innerHTML = `
    <span class="msg-avatar">${role === 'user' ? '🧑' : '🤖'}</span>
    <div class="msg-bubble">${safeText}</div>`;
  win.appendChild(div);
  win.scrollTop = win.scrollHeight;
  return div;
}

function appendTyping() {
  const win = document.getElementById('chat-window');
  if (!win) return null;
  const div = document.createElement('div');
  div.className = 'msg bot-msg typing-indicator';
  div.innerHTML = `<span class="msg-avatar">🤖</span><div class="msg-bubble"></div>`;
  win.appendChild(div);
  win.scrollTop = win.scrollHeight;
  return div;
}

async function sendMessage() {
  const input = document.getElementById('chat-input');
  if (!input) return;
  const question = input.value.trim();
  if (!question) return;

  input.value = '';
  appendMsg(question, 'user');

  const typing = appendTyping();

  try {
    const res  = await fetch(`${API}/chat`, {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ question }),
    });
    const data = await res.json();
    typing?.remove();
    appendMsg(data.answer || 'Sorry, I could not get an answer.', 'bot');
  } catch {
    typing?.remove();
    appendMsg('Connection error. Make sure the API server is running.', 'bot');
  }
}

function sendSuggestion(btn) {
  const input = document.getElementById('chat-input');
  if (input) input.value = btn.textContent;
  sendMessage();
}

function escapeHtml(str) {
  return str.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}
