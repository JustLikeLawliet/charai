'use strict';

/* ---------- tiny helpers ---------- */
const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));

function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function nl2br(s) { return esc(s).replace(/\n/g, '<br>'); }
function fadeStatus(el, txt, ms) { el.textContent = txt; clearTimeout(el._t); el._t = setTimeout(() => el.textContent = '', ms || 3500); }

async function api(path, opts) {
  const o = opts || {};
  const res = await fetch(path, {
    method: o.method || 'GET',
    headers: o.body ? { 'Content-Type': 'application/json' } : {},
    body: o.body ? JSON.stringify(o.body) : undefined,
  });
  if (!res.ok) { let msg = res.status + ' ' + res.statusText; try { const j = await res.json(); if (j.error) msg = j.error; } catch (_) {} throw new Error(msg); }
  return res.json();
}

/* ---------- global state ---------- */
let state = { chats: [], chars: [], personas: [], settings: { language: 'en', nsfw: false }, tab: 'chats', currentChat: null, activeChar: null };

/* ---------- tabs ---------- */
$$('.tab').forEach(t => t.addEventListener('click', () => {
  $$('.tab').forEach(x => x.classList.remove('active'));
  t.classList.add('active');
  state.tab = t.dataset.panel;
  $('#panel-chats').classList.toggle('hidden', t.dataset.panel !== 'chats');
  $('#panel-chars').classList.toggle('hidden', t.dataset.panel !== 'chars');
  $('#panel-personas').classList.toggle('hidden', t.dataset.panel !== 'personas');
  $('#panel-settings').classList.toggle('hidden', t.dataset.panel !== 'settings');
  if (t.dataset.panel === 'chars') renderCharList();
  else if (t.dataset.panel === 'personas') renderPersonaList();
  else if (t.dataset.panel === 'settings') renderSettings();
  else renderChatList();
}));

/* ---------- rendering lists ---------- */
function renderChatList() {
  const box = $('#chat-list');
  box.innerHTML = '';
  if (!state.chats.length) { box.innerHTML = '<div class="muted">No chats yet.</div>'; return; }
  state.chats.forEach(c => {
    const d = document.createElement('div');
    d.className = 'item';
    const face = (c.characters || []).map(pid => state.chars.find(x => x.id === pid)).find(x => x && x.avatar);
    d.innerHTML = `${face ? `<img class="avatar avatar-sm" src="${esc(face.avatar)}" alt="" />` : ''}` +
      `<div><div class="t">${esc(c.name || 'Untitled')}</div>` +
      `<div class="s">${(c.characters || []).length} char${(c.characters || []).length === 1 ? '' : 's'} · ${(c.history || []).length} msgs</div></div>` +
      `<div class="x" title="delete">✕</div>`;
    d.querySelector('.x').addEventListener('click', e => { e.stopPropagation(); if (confirm('Delete this chat?')) deleteChat(c.id); });
    d.addEventListener('click', () => openChat(c.id));
    box.appendChild(d);
  });
}

function renderCharList() {
  const box = $('#char-list');
  box.innerHTML = '';
  if (!state.chars.length) { box.innerHTML = '<div class="muted">No characters yet.</div>'; return; }
  state.chars.forEach(c => {
    const d = document.createElement('div');
    d.className = 'item edit-item';
    d.innerHTML = `<span class="editbtn" title="edit">✎</span><div class="x">✕</div>${c.avatar ? `<img class="avatar avatar-sm" src="${esc(c.avatar)}" alt="" />` : ''}<div><div class="t">${esc(c.name)}${c.is_player ? ' <span class="muted">(you)</span>' : ''}</div>` +
      `<div class="s">${esc((c.profile || {}).short_desc || '')}</div></div>`;
    d.querySelector('.x').addEventListener('click', e => { e.stopPropagation(); if (confirm('Delete this character?')) deleteChar(c.id); });
    d.querySelector('.editbtn').addEventListener('click', e => { e.stopPropagation(); editChar(c.id); });
    box.appendChild(d);
  });
}

function renderPersonaList() {
  const box = $('#persona-list');
  box.innerHTML = '';
  if (!state.personas.length) { box.innerHTML = '<div class="muted">No personas yet — create one so the cast knows who you are.</div>'; return; }
  state.personas.forEach(p => {
    const d = document.createElement('div');
    d.className = 'item';
    d.innerHTML = `<div class="x" title="delete">✕</div>${p.avatar ? `<img class="avatar avatar-sm" src="${esc(p.avatar)}" alt="" />` : ''}` +
      `<div><div class="t">${esc(p.name || 'Unnamed')}</div>` +
      `<div class="s">${esc((p.text || '').slice(0, 120) || 'no description')}</div></div>`;
    d.querySelector('.x').addEventListener('click', e => { e.stopPropagation(); if (confirm('Delete this persona?')) deletePersona(p.id); });
    d.addEventListener('click', () => editPersona(p));
    box.appendChild(d);
  });
}

/* ---------- refresh ---------- */
async function refresh() {
  try {
    const [cs, chs, ps] = await Promise.all([api('/api/chars'), api('/api/chats'), api('/api/personas')]);
    state.chars = cs.chars || []; state.chats = chs.chats || []; state.personas = ps.personas || [];
  } catch (e) {}
  if (state.tab === 'chars') renderCharList();
  else if (state.tab === 'personas') renderPersonaList();
  else if (state.tab === 'settings') renderSettings();
  else renderChatList();
  const me = $('#model-name'); me.textContent = '';
}

/* ---------- settings ---------- */
async function loadSettings() {
  try {
    const s = await api('/api/settings');
    state.settings = { language: 'en', nsfw: false, ...s };
  } catch (e) { state.settings = { language: 'en', nsfw: false }; }
}
function renderSettings() {
  const card = $('#settings-card');
  const s = state.settings;
  card.innerHTML = `
    <h3>Settings</h3>
    <div class="form">
      <label>Language <span class="muted">(the chatbot replies in this language)</span></label>
      <select id="set-lang">
        <option value="en"${s.language === 'en' ? ' selected' : ''}>English</option>
        <option value="pt"${s.language === 'pt' ? ' selected' : ''}>Português</option>
      </select>
      <label class="switch-row"><input type="checkbox" id="set-nsfw"${s.nsfw ? ' checked' : ''} /><span></span> Allow NSFW content <span class="muted">(violence, gore, sex, drugs…)</span></label>
      <div class="row">
        <button class="primary" id="set-save">Save settings</button>
        <span class="muted spin" id="set-busy"></span>
      </div>
    </div>
  `;
  $('#set-save').addEventListener('click', async () => {
    const lang = $('#set-lang').value;
    const nsfw = $('#set-nsfw').checked;
    try {
      const saved = await api('/api/settings', { method: 'post', body: { language: lang, nsfw } });
      state.settings = saved;
      fadeStatus($('#set-busy'), 'saved ✓');
    } catch (e) { fadeStatus($('#set-busy'), 'failed: ' + e.message, 6000); }
  });
}
loadSettings();
$('.hart').classList.add('off');
fetch('/api/health').then(r => r.json()).then(h => {
  $('#model-name').textContent = h.model || '';
  $('.hart').classList.remove('off');
}).catch(() => {});

/* ---------- chat open ---------- */
async function openChat(id) {
  const chat = await api('/api/chats/' + id);
  state.currentChat = chat;
  showView('chatpage');
  renderChatHeader(chat);
  renderMessages(chat.history || [], chat.player_character_id);
  if (!(chat.history || []).length && (chat.characters || []).length) {
    generateOpening(chat);
  }
}

async function generateOpening(chat) {
  if (openingBusy) return; openingBusy = true;
  const box = $('#msgs');
  const aiEl = document.createElement('div');
  aiEl.className = 'msg';
  aiEl.innerHTML = `<span class="who">${whoHtmlForChat(chat)}</span><div class="bubble"></div>`;
  box.appendChild(aiEl);
  const bubble = aiEl.querySelector('.bubble');
  box.scrollTop = box.scrollHeight;
  let out = ''; let on = 0;
  try {
    const res = await fetch('/api/chats/open', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: chat.id }),
    });
    if (!res.ok || !res.body) throw new Error(res.statusText);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf('\n\n')) >= 0) {
        const evt = buf.slice(0, idx); buf = buf.slice(idx + 2);
        if (!evt.trim()) continue;
        for (const line of evt.split('\n')) {
          if (line.startsWith('data: ')) {
            try { const j = JSON.parse(line.slice(6)); if (j.d != null) out += j.d; } catch (_) {}
          }
        }
      }
      on += value.length;
      bubble.innerHTML = md(out) + '<span class="cursor">▍</span>';
      box.scrollTop = box.scrollHeight;
    }
  } catch (err) {
    out = '\n\n<em>[error: ' + esc(err.message) + ']</em>';
  }
  bubble.innerHTML = md(out);
  openingBusy = false;
  const fresh = await api('/api/chats/' + chat.id);
  state.currentChat = fresh;
  refresh();
  renderMessages(fresh.history || [], fresh.player_character_id);
  box.scrollTop = box.scrollHeight;
}
let openingBusy = false;

function renderChatHeader(c) {
  const cast = (c.characters || []).map(pid => state.chars.find(x => x.id === pid)).filter(Boolean);
  const names = cast.length ? cast.map(x => x.name).join(', ') : 'nobody yet';
  const thumb = cast[0] && cast[0].avatar ? `<img class="avatar" src="${esc(cast[0].avatar)}" alt="" />` : '';
  $('#chat-header').innerHTML = thumb +
    `<div class="t">${esc(c.name || 'Chat')}</div>` +
    `<div class="s">Cast: ${esc(names)}</div>` +
    (c.scenario ? `<div class="s">ℹ ${esc(c.scenario)}</div>` : '');
}

function charNameForChat(chat) {
  if (!chat) return 'Narrator';
  const cast = (chat.characters || []).map(pid => state.chars.find(x => x.id === pid)).filter(Boolean);
  if (cast.length === 1) return cast[0].name;
  return chat.name || 'Narrator';
}

function whoHtmlForChat(chat) {
  const cast = (chat.characters || []).map(pid => state.chars.find(x => x.id === pid)).filter(Boolean);
  let who = 'Narrator';
  if (cast.length === 1) who = cast[0].name;
  else who = chat.name || 'Narrator';
  const face = cast.length === 1 && cast[0].avatar ? `<img class="avatar avatar-sm" src="${esc(cast[0].avatar)}" alt="" />` : '';
  return face + `<span>${esc(who)}</span>`;
}

function renderMessages(history, playerId) {
  const box = $('#msgs');
  box.innerHTML = '';
  let lastUserIdx = -1, lastAiIdx = -1;
  history.forEach((m, i) => { if (m.role === 'user') lastUserIdx = i; else lastAiIdx = i; });
  history.forEach((m, i) => {
    const isUser = m.role === 'user';
    const div = document.createElement('div');
    div.className = 'msg' + (isUser ? ' user' : '');
    let who = isUser ? 'You' : 'Narrator';
    if (!isUser && m.who) who = m.who;
    const chat = state.currentChat;
    const cast = (chat && chat.characters || []).map(pid => state.chars.find(x => x.id === pid)).filter(Boolean);
    const speaker = cast.find(x => x.name === who);
    const face = speaker && speaker.avatar ? `<img class="avatar avatar-sm" src="${esc(speaker.avatar)}" alt="" />` : '';
    const whoel = document.createElement('div');
    whoel.className = 'who';
    whoel.innerHTML = face + `<span>${esc(who)}</span>`;
    div.appendChild(whoel);
    const bubble = document.createElement('div');
    bubble.className = 'bubble';
    bubble.innerHTML = md(m.content);
    div.appendChild(bubble);
    const editable = isUser ? (i === lastUserIdx) : (i === lastAiIdx && i > lastUserIdx);
    if (editable) {
      const acts = document.createElement('div');
      acts.className = 'acts';
      if (!isUser) {
        const sw = document.createElement('button');
        sw.textContent = '↻ swipe';
        sw.addEventListener('click', () => swipeMsg(i));
        acts.appendChild(sw);
      }
      const ed = document.createElement('button');
      ed.textContent = '✎ edit';
      ed.addEventListener('click', () => beginEdit(div, m.content, isUser, i));
      acts.appendChild(ed);
      if (isUser) {
        const del = document.createElement('button');
        del.textContent = '🗑 delete';
        del.addEventListener('click', () => deleteMsg(i));
        acts.appendChild(del);
      }
      div.appendChild(acts);
    }
    box.appendChild(div);
  });
  box.scrollTop = box.scrollHeight;
}

async function deleteMsg(i) {
  const chat = state.currentChat;
  if (!chat) return;
  const hist = chat.history || [];
  if (i < 0 || i >= hist.length) return;
  if (!confirm('Delete your message and its reply?')) return;
  try {
    const fresh = await api('/api/chats/delete', { method: 'post', body: { id: chat.id, index: i } });
    state.currentChat = fresh;
    await refresh();
    renderMessages(fresh.history || [], fresh.player_character_id);
  } catch (e) { alert(e.message); }
}

/* inline in-bubble editor (replaces the native prompt()) */
function beginEdit(msgEl, original, isUser, i) {
  if (msgEl.querySelector('.editor')) return;
  const bubble = msgEl.querySelector('.bubble');
  const ta = document.createElement('textarea');
  ta.className = 'editor';
  ta.value = original || '';
  const row = document.createElement('div');
  row.className = 'edrow';
  const save = document.createElement('button');
  save.className = 'primary';
  save.textContent = 'Save';
  const cancel = document.createElement('button');
  cancel.textContent = 'Cancel';
  const canceler = () => {
    bubble.innerHTML = md(original);
    bubble.classList.remove('hidden');
    ta.remove(); row.remove();
  };
  save.addEventListener('click', async () => {
    const val = ta.value;
    if (!val.trim()) { save.textContent = 'can\'t be empty'; return; }
    save.disabled = true;
if (isUser) {
      streamChat('/api/chats/edit', { index: i, message: val });
    } else {
      const chat = state.currentChat;
      try {
        await api('/api/chats/patch', { method: 'post', body: { id: chat.id, index: i, message: val } });
        const fresh = await api('/api/chats/' + chat.id);
        state.currentChat = fresh;
        await refresh();
        renderMessages(fresh.history || [], fresh.player_character_id);
      } catch (e) { alert(e.message); }
    }
  });
  cancel.addEventListener('click', canceler);
  ta.addEventListener('keydown', e => {
    if (e.key === 'Escape') canceler();
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); save.click(); }
  });
  bubble.classList.add('hidden');
  msgEl.insertBefore(ta, bubble.nextSibling);
  ta.after(row);
  row.appendChild(save);
  row.appendChild(cancel);
  ta.focus();
}

/* minimal markdown: bold, italic, bullet lists, paragraphs — keep it safe & light */
function md(t) {
  if (!t) return '';
  let s = esc(t);
  s = s.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
  s = s.replace(/\*(.+?)\*/g, '<i>$1</i>');
  s = s.replace(/`(.+?)`/g, '<code>$1</code>');
  s = s.replace(/^[-*] (.+)$/gm, '• $1');
  s = s.replace(/\n/g, '<br>');
  return s;
}

/* ---------- chat send (SSE) ---------- */
$('#chat-form').addEventListener('submit', async e => {
  e.preventDefault();
  const inp = $('#chat-input');
  const text = inp.value.trim();
  if (!text || !state.currentChat) return;
  inp.value = ''; inp.style.height = 'auto'; sendMsg(text);
});
$('#chat-input').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('#chat-form').dispatchEvent(new Event('submit')); }
});

let sending = false;
async function streamChat(url, body) {
  if (sending) return null; sending = true;
  const box = $('#msgs');
  const chat = state.currentChat;
  const aiEl = document.createElement('div');
  aiEl.className = 'msg';
  aiEl.innerHTML = `<span class="who">${whoHtmlForChat(chat)}</span><div class="bubble"></div>`;
  box.appendChild(aiEl);
  const bubble = aiEl.querySelector('.bubble');
  box.scrollTop = box.scrollHeight;
  let out = ''; let on = 0;
  try {
    const res = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.assign({ id: chat.id }, body)),
    });
    if (!res.ok || !res.body) throw new Error(res.statusText);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf('\n\n')) >= 0) {
        const evt = buf.slice(0, idx); buf = buf.slice(idx + 2);
        if (!evt.trim()) continue;
        for (const line of evt.split('\n')) {
          if (line.startsWith('data: ')) {
            try { const j = JSON.parse(line.slice(6)); if (j.d != null) out += j.d; } catch (_) {}
          }
        }
      }
      on += value.length;
      bubble.innerHTML = md(out) + '<span class="cursor">▍</span>';
      box.scrollTop = box.scrollHeight;
    }
    // flush remaining buffer
    if (buf.trim()) {
      for (const line of buf.split('\n')) {
        if (line.startsWith('data: ')) { try { const j = JSON.parse(line.slice(6)); if (j.d != null) out += j.d; } catch (_) {} }
      }
    }
  } catch (err) {
    out = '\n\n<em>[error: ' + esc(err.message) + ']</em>';
  }
  bubble.innerHTML = md(out);
  sending = false;
  const fresh = await api('/api/chats/' + chat.id);
  state.currentChat = fresh;
  await refresh();
  renderMessages(fresh.history || [], fresh.player_character_id);
  box.scrollTop = box.scrollHeight;
  return fresh;
}

async function sendMsg(text) {
  if (sending) return;
  const box = $('#msgs');
  box.appendChild(mkgs(true, 'You', text));
  box.scrollTop = box.scrollHeight;
  streamChat('/api/chats/send', { message: text });
}
function mkgs(roll, who, text) {
  const d = document.createElement('div');
  d.className = 'msg' + (roll ? ' user' : '');
  d.innerHTML = `<span class="who">${esc(who)}</span><div class="bubble">${md(text)}</div>`;
  return d;
}

function swipeMsg(i) {
  streamChat('/api/chats/swipe', { index: i });
}

/* ---------- chat builder ---------- */
$('#btn-new-chat').addEventListener('click', () => {
  state.currentChat = null;
  showView('chat-builder');
  buildChatForm();
});
function buildChatForm() {
  const castBox = $('#cb-cast');
  castBox.innerHTML = '';
  if (!state.chars.length) castBox.innerHTML = '<div class="muted">No characters yet — create some first.</div>';
  state.chars.forEach(c => {
    const l = document.createElement('label');
    l.innerHTML = `<input type="checkbox" value="${esc(c.id)}" /> ${esc(c.name)}`;
    castBox.appendChild(l);
  });
  const sel = $('#cb-persona');
  sel.innerHTML = '<option value="">Just yourself</option>';
  state.personas.forEach(p => {
    const o = document.createElement('option');
    o.value = p.id; o.textContent = p.name || 'Unnamed';
    sel.appendChild(o);
  });
}
let pickBusy = false;
$('#cb-pick-scenario').addEventListener('click', async () => {
  if (pickBusy) return; pickBusy = true; $('#cb-busy').textContent = 'thinking…';
  try {
    const cast = $('#cb-cast').querySelectorAll('input:checked');
    const chars = [...cast].map(x => x.value);
    if (!chars.length) { $('#cb-busy').textContent = 'pick a cast first'; return; }
    const names = state.chars.filter(c => chars.includes(c.id)).map(c => c.name);
    const r = await api('/api/chats/suggest', { method: 'post', body: { characters: chars, names } });
    $('#cb-scenario').value = r.scenario || '';
    $('#cb-style').value = r.style || '';
  } catch (err) { $('#cb-busy').textContent = 'failed: ' + err.message; }
  finally { pickBusy = false; setTimeout(() => $('#cb-busy').textContent = '', 4000); }
});
$('#cb-create').addEventListener('click', async () => {
  const cast = [...$('#cb-cast').querySelectorAll('input:checked')].map(x => x.value);
  if (!cast.length) { alert('Pick at least one character for the cast.'); return; }
  const body = {
    name: $('#cb-name').value.trim() || 'New chat',
    characters: cast,
    persona_id: $('#cb-persona').value || null,
    scenario: $('#cb-scenario').value.trim(),
    chat_style: $('#cb-style').value.trim(),
  };
  const chat = await api('/api/chats', { method: 'post', body });
  state.chats.unshift(chat);
  await refresh();
  openChat(chat.id);
});

/* ---------- character builder ---------- */
$('#btn-new-char').addEventListener('click', () => { showView('char-builder'); resetCharBuilder(); });
function editChar(id) {
  const c = state.chars.find(x => x.id === id);
  if (!c) return;
  showView('char-builder');
  $('#k-name').value = c.name || '';
  $('#k-preview').classList.add('hidden');
  loadCharIntoBuilder(c);
}
function resetCharBuilder() {
  $('#k-name').value = ''; $('#k-wiki').value = ''; $('#k-text').value = ''; $('#k-desc').value = '';
  $('#k-results').innerHTML = ''; $('#k-preview').classList.add('hidden');
  $('#k-prof-desc').value = ''; $('#k-prof-personality').value = ''; $('#k-prof-backstory').value = '';
  $('#k-prof-speech').value = ''; $('#k-prof-likes').value = ''; $('#k-prof-dislikes').value = '';
  window._editingCharId = null;
  resetAvatarPicker();
  setSrc('wiki');
}
let srcMode = 'wiki';
function setSrc(m) {
  srcMode = m;
  $$('.seg-btn').forEach(b => b.classList.toggle('active', b.dataset.src === m));
  $('#src-wiki').classList.toggle('hidden', m !== 'wiki');
  $('#src-orig').classList.toggle('hidden', m !== 'original');
  $('#k-avatar-search-row').classList.toggle('hidden', m !== 'wiki');
  $('#k-avatar-results').innerHTML = '';
  resetAvatarPicker();
  $('#k-preview').classList.add('hidden');
}
$$('.seg-btn').forEach(b => b.addEventListener('click', () => setSrc(b.dataset.src)));

$('#k-search').addEventListener('click', async () => {
  const name = $('#k-name').value.trim();
  if (!name) { fadeStatus($('#k-busy'), 'enter a name first'); return; }
  const wiki = $('#k-wiki').value.trim() || 'wikipedia';
  $('#k-busy').textContent = 'searching…';
  try {
    const r = await api('/api/wiki/search', { method: 'post', body: { wiki, query: name } });
    const box = $('#k-results');
    box.innerHTML = '';
    if (!r.results || !r.results.length) { box.innerHTML = '<div class="muted">No results.</div>'; return; }
    r.results.forEach(item => {
      const d = document.createElement('div');
      d.className = 'res-item';
      d.innerHTML = `<b>${esc(item.title)}</b><span class="st">${esc(item.snippet || '')}</span>`;
      d.addEventListener('click', async () => {
        $('#k-busy').textContent = 'reading…';
        try {
          const f = await api('/api/wiki/fetch', { method: 'post', body: { wiki, title: item.title } });
          $('#k-name').value = item.title;
          $('#k-wiki').value = wiki;
          $('#k-text').value = f.text || '';
          $('#k-busy').textContent = 'article ready (' + (f.text || '').length + ' chars)';
        } catch (err) { $('#k-busy').textContent = err.message; }
      });
      box.appendChild(d);
    });
  } catch (err) { $('#k-busy').textContent = err.message; }
  finally { setTimeout(() => $('#k-busy').textContent = '', 6000); }
});

let building = false;
$('#k-build').addEventListener('click', async () => {
  if (building) return; building = true;
  $('#k-build').disabled = true;
  const name = $('#k-name').value.trim();
  if (!name) { fadeStatus($('#k-busy'), 'enter a name first'); building = false; $('#k-build').disabled = false; return; }

  const prog = $('#k-progress'); prog.classList.remove('hidden');
  const fill = $('#k-prog-fill'); const label = $('#k-prog-label');
  fill.style.width = '0%';

  const body = { name };
  if (srcMode === 'original') {
    const desc = $('#k-desc').value.trim();
    if (!desc) { fadeStatus($('#k-busy'), 'describe the character'); building = false; $('#k-build').disabled = false; return; }
    body.mode = 'original'; body.description = desc;
  } else {
    body.mode = 'wiki';
    body.wiki = $('#k-wiki').value.trim() || 'wikipedia';
    const txt = $('#k-text').value.trim();
    if (txt) { body.mode = 'original'; body.description = txt; }
    else body.title = name;
  }

  let profile = null;
  try {
    const res = await fetch('/api/chars/build-profile/stream', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    if (!res.ok || !res.body) throw new Error(res.statusText);
    const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf('\n\n')) >= 0) {
        const evt = buf.slice(0, idx); buf = buf.slice(idx + 2);
        const line = evt.split('\n').find(l => l.startsWith('data: '));
        if (!line) continue;
        let j; try { j = JSON.parse(line.slice(6)); } catch (_) { continue; }
        if (j.error) throw new Error(j.error);
        if (j.p != null) fill.style.width = j.p + '%';
        if (j.stage === 'reading') label.textContent = 'fetching the article…';
        else if (j.stage === 'drafting') label.textContent = 'drafting the persona — ' + Math.round(j.p || 0) + '%';
        else if (j.stage === 'done' && j.profile) profile = j.profile;
      }
    }
  } catch (err) {
    label.textContent = 'build failed: ' + err.message;
    building = false; $('#k-build').disabled = false;
    return;
  }
  if (!profile) { label.textContent = 'no profile returned'; building = false; $('#k-build').disabled = false; return; }
  fill.style.width = '100%'; label.textContent = 'done ✓';
  setTimeout(() => prog.classList.add('hidden'), 500);
  showCharPreview(name, profile);
  building = false; $('#k-build').disabled = false;
});

function fillProfileFields(p) {
  p = p || {};
  $('#k-prof-desc').value = p.short_desc || '';
  $('#k-prof-personality').value = (p.personality || []).join(', ');
  $('#k-prof-backstory').value = p.backstory || '';
  $('#k-prof-speech').value = p.speech_style || '';
  $('#k-prof-likes').value = (p.likes || []).join(', ');
  $('#k-prof-dislikes').value = (p.dislikes || []).join(', ');
}
function profileFromForm() {
  const split = s => s.split(',').map(x => x.trim()).filter(Boolean);
  return {
    short_desc: $('#k-prof-desc').value.trim(),
    personality: split($('#k-prof-personality').value),
    backstory: $('#k-prof-backstory').value.trim(),
    speech_style: $('#k-prof-speech').value.trim(),
    likes: split($('#k-prof-likes').value),
    dislikes: split($('#k-prof-dislikes').value),
  };
}
function showCharPreview(name, profile) {
  window._lastProfile = profile;
  window._editingCharId = null;
  $('#k-name').value = name;
  fillProfileFields(profile);
  resetAvatarPicker();
  const box = $('#k-preview');
  box.classList.remove('hidden');
  $('#k-p-name').textContent = name;
  $('#k-p-body').classList.add('hidden');
  $('#k-is-player').checked = false;
}
function loadCharIntoBuilder(c) {
  window._editingCharId = c.id;
  window._lastProfile = c.profile || {};
  $('#k-name').value = c.name || '';
  fillProfileFields(window._lastProfile);
  setSrc(c.source === 'original' ? 'original' : 'wiki');
  resetAvatarPicker();
  if (c.avatar) showCharAvatar(c.avatar);
  const box = $('#k-preview');
  box.classList.remove('hidden');
  $('#k-p-name').textContent = c.name || '';
  $('#k-p-body').classList.add('hidden');
  $('#k-is-player').checked = !!c.is_player;
}
$('#k-save').addEventListener('click', async () => {
  const name = $('#k-name').value.trim();
  if (!name) { return; }
  const body = {
    name,
    is_player: $('#k-is-player').checked,
    profile: profileFromForm(),
    source: srcMode === 'orig' ? 'original' : 'wiki',
  };
  if (window._editingCharId) body.id = window._editingCharId;
  else body.source = srcMode === 'original' ? 'original' : 'wiki';
  if (window._pendingAvatar) body.avatar = window._pendingAvatar;
  const saved = await api('/api/chars', { method: 'post', body });
  $('#k-busy').textContent = 'saved ✓';
  $('#k-preview').classList.add('hidden');
  window._lastProfile = null;
  window._pendingAvatar = null;
  window._editingCharId = null;
  await refresh();
  state.tab = 'chars';
  $$('.tab').forEach(x => x.classList.remove('active'));
  $$('.tab').forEach(x => x.classList.toggle('active', x.dataset.panel === 'chars'));
  $('#panel-chats').classList.add('hidden');
  $('#panel-chars').classList.remove('hidden');
  renderCharList();
});

/* ---------- avatar picker (char builder) ---------- */
function showCharAvatar(src) {
  const img = $('#k-avatar-prev');
  img.src = src;
  img.classList.remove('hidden');
  window._pendingAvatar = src;
}
$('#k-avatar-file').addEventListener('change', () => {
  const f = $('#k-avatar-file').files[0];
  if (!f) return;
  const rd = new FileReader();
  rd.onload = () => {
    const data = rd.result.split(',')[1];
    const ext = f.name.slice(f.name.lastIndexOf('.')).toLowerCase();
    const body = { data, ext };
    if (window._editingCharId) body.name = window._editingCharId;
    $('#k-avatar-busy').textContent = 'uploading…';
    api('/api/avatar/upload', { method: 'post', body })
      .then(r => { showCharAvatar(r.avatar); $('#k-avatar-busy').textContent = 'avatar set ✓'; })
      .catch(e => { $('#k-avatar-busy').textContent = 'failed: ' + e.message; });
  };
  rd.readAsDataURL(f);
});
$('#k-avatar-search').addEventListener('click', async () => {
  const q = $('#k-avatar-query').value.trim();
  if (!q) { return; }
  $('#k-avatar-busy').textContent = 'searching…';
  const box = $('#k-avatar-results');
  box.innerHTML = '';
  try {
    const site = $('#k-wiki').value.trim() || 'wikipedia';
    const siteName = site.split('.')[0].replace(/[^a-z]/gi, '');
    const r = await api('/api/avatar/search', { method: 'post', body: { site, query: q } });
    if (!r.results || !r.results.length) { box.innerHTML = '<div class="muted">No images found.</div>'; return; }
    r.results.forEach(item => {
      if (!item.thumb) return;
      const d = document.createElement('div');
      d.className = 'res-thumb';
      const img = document.createElement('img');
      img.src = item.thumb;
      img.title = item.title || '';
      const ext = (item.thumb.split('?')[0].match(/\.[a-z]+$/i) || ['.png'])[0];
      img.onclick = async () => {
        $('#k-avatar-busy').textContent = 'fetching…';
        try {
          const body = { url: item.thumb, ext };
          if (window._editingCharId) body.name = window._editingCharId;
          const r2 = await api('/api/avatar/upload', { method: 'post', body });
          showCharAvatar(r2.avatar);
          $('#k-avatar-busy').textContent = 'ok ✓';
        } catch (e) { $('#k-avatar-busy').textContent = 'failed: ' + e.message; }
      };
      d.appendChild(img);
      box.appendChild(d);
    });
  } catch (e) { $('#k-avatar-busy').textContent = 'failed: ' + e.message; }
});
function resetAvatarPicker() {
  window._pendingAvatar = null;
  $('#k-avatar-prev').classList.add('hidden'); $('#k-avatar-prev').src = '';
  $('#k-avatar-results').innerHTML = '';
  $('#k-avatar-file').value = '';
  $('#k-avatar-query').value = '';
  $('#k-avatar-busy').textContent = '';
}

/* ---------- persona builder ---------- */
let activePersona = null;
function resetPersonaBuilder() {
  showView('persona-builder');
  $('#p-name').value = ''; $('#p-text').value = ''; $('#p-busy').textContent = '';
  $('#p-delete').classList.add('hidden');
  $('#p-avatar-prev').classList.add('hidden'); $('#p-avatar-prev').src = '';
  $('#p-avatar-file').value = ''; $('#p-avatar-busy').textContent = '';
  window._pendingPersonaAvatar = null;
  activePersona = null;
}
$('#btn-new-persona').addEventListener('click', resetPersonaBuilder);
function editPersona(p) {
  activePersona = p;
  showView('persona-builder');
  $('#p-name').value = p.name || '';
  $('#p-text').value = p.text || '';
  $('#p-busy').textContent = '';
  $('#p-delete').classList.remove('hidden');
  $('#p-avatar-prev').classList.add('hidden');
  if (p.avatar) {
    $('#p-avatar-prev').src = p.avatar;
    $('#p-avatar-prev').classList.remove('hidden');
  }
  window._pendingPersonaAvatar = p.avatar || null;
}
$('#p-avatar-file').addEventListener('change', () => {
  const f = $('#p-avatar-file').files[0];
  if (!f) return;
  const rd = new FileReader();
  rd.onload = () => {
    const data = rd.result.split(',')[1];
    const ext = f.name.slice(f.name.lastIndexOf('.')).toLowerCase();
    const body = { data, ext };
    if (activePersona) body.name = 'persona-' + activePersona.id;
    $('#p-avatar-busy').textContent = 'uploading…';
    api('/api/avatar/upload', { method: 'post', body })
      .then(r => {
        window._pendingPersonaAvatar = r.avatar;
        $('#p-avatar-prev').src = r.avatar;
        $('#p-avatar-prev').classList.remove('hidden');
        $('#p-avatar-busy').textContent = 'ok ✓';
      })
      .catch(e => { $('#p-avatar-busy').textContent = 'failed: ' + e.message; });
  };
  rd.readAsDataURL(f);
});
$('#p-save').addEventListener('click', async () => {
  const name = $('#p-name').value.trim();
  if (!name) { fadeStatus($('#p-busy'), 'give it a name first'); return; }
  try {
    const body = { id: activePersona && activePersona.id, name, text: $('#p-text').value.trim() };
    if (window._pendingPersonaAvatar) body.avatar = window._pendingPersonaAvatar;
    const saved = await api('/api/personas', { method: 'post', body });
    fadeStatus($('#p-busy'), 'saved ✓');
    activePersona = null;
    await refresh();
  } catch (e) { fadeStatus($('#p-busy'), 'failed: ' + e.message, 6000); }
});
$('#p-delete').addEventListener('click', async () => {
  if (!activePersona) return;
  if (!confirm('Delete this persona?')) return;
  try { await api('/api/personas/' + activePersona.id, { method: 'delete' }); }
  catch (e) { fadeStatus($('#p-busy'), 'failed: ' + e.message, 6000); }
  activePersona = null;
  resetPersonaBuilder();
  await refresh();
});
async function deletePersona(id) {
  try { await api('/api/personas/' + id, { method: 'delete' }); await refresh(); }
  catch (e) { alert(e.message); }
}

/* ---------- fetch helpers ---------- */
function renderErrors(e) { console.error(e); }

async function deleteChat(id) {
  try { await api('/api/chats/' + id, { method: 'delete' }); await refresh(); }
  catch (e) { alert(e.message); }
}
async function deleteChar(id) {
  try { await api('/api/chars/' + id, { method: 'delete' }); await refresh(); }
  catch (e) { alert(e.message); }
}

/* ---------- view switching ---------- */
function showView(id) { $$('.view').forEach(v => v.classList.add('hidden')); $('#' + 'view-' + id).classList.remove('hidden'); }

refresh();