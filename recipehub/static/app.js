'use strict';
/* Recipe Hub front end: list, cooking view (scaling, checkboxes, timers, wake lock), generator. */

const $ = (s, el = document) => el.querySelector(s);
const app = $('#app');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
};

async function api(path, body) {
  const opt = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
  const r = await fetch(path, opt);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch { /* not json */ }
    throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
  }
  return r.json();
}

function setBar(title, back) {
  $('#bartitle').textContent = title;
  $('#back').hidden = !back;
  document.title = title;
}

/* ---------------------------------------------------------------- amounts */

function roundMetric(x) {
  if (x <= 0) return 0;
  if (x < 1) return Math.max(Math.round(x * 10) / 10, 0.1);
  if (x < 10) return Math.round(x * 2) / 2;
  if (x < 100) return Math.round(x);
  if (x < 1000) return Math.round(x / 5) * 5;
  return Math.round(x / 10) * 10;
}
function fmtCount(x) {
  const r = Math.max(Math.round(x * 4) / 4, 0.25);
  const w = Math.floor(r);
  const f = { 0: '', 0.25: '¼', 0.5: '½', 0.75: '¾' }[r - w];
  return (w ? String(w) : '') + f;
}
const fmtNum = x => String(Math.round(x * 100) / 100);

function amount(it, factor) {
  if (it.quantity == null) return '';
  const q = it.quantity * factor;
  if (it.unit === 'g' || it.unit === 'ml') return `${fmtNum(roundMetric(q))} ${it.unit}`;
  if (it.unit === 'pcs') return `${fmtCount(q)} ×`;
  if (it.unit === 'pinch') return `${fmtCount(q)} pinch`;
  return fmtNum(q);
}

/* ---------------------------------------------------------------- timers in step text */

const TIME_RE = /(\d+(?:[.,]\d+)?)(?:\s*(?:–|—|-|to|bis)\s*(\d+(?:[.,]\d+)?))?\s*(hours?|hrs?|h|stunden?|std|minutes?|minuten|mins?|seconds?|secs?|sekunden|sek)(?![a-zäöüß])/gi;
function unitSeconds(u) {
  u = u.toLowerCase();
  if (/^(h|hrs?|hours?|stunden?|std)$/.test(u)) return 3600;
  if (/^(secs?|seconds?|sek|sekunden)$/.test(u)) return 1;
  return 60;
}
function stepHtml(text, label) {
  const h = esc(text).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
  return h.replace(TIME_RE, (m, a, _b, u) => {
    const sec = Math.round(parseFloat(a.replace(',', '.')) * unitSeconds(u));
    return `<button type="button" class="tbtn" data-sec="${sec}" data-label="${esc(label)}">⏱ ${m}</button>`;
  });
}

const Timers = (() => {
  const el = $('#timers');
  let list = store.get('rh:timers', []);
  let ctx = null;
  let lastBeep = 0;
  const persist = () => store.set('rh:timers', list);
  const left = t => (t.left != null ? t.left : t.end - Date.now());
  const fmt = ms => {
    const s = Math.max(0, Math.ceil(ms / 1000));
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
    return (h ? `${h}:${String(m).padStart(2, '0')}` : m) + ':' + String(x).padStart(2, '0');
  };
  function unlockAudio() {
    try {
      ctx ||= new (window.AudioContext || window.webkitAudioContext)();
      if (ctx.state === 'suspended') ctx.resume();
    } catch { /* no audio */ }
  }
  function beep() {
    if (!ctx) return;
    const t0 = ctx.currentTime;
    for (let k = 0; k < 3; k++) {
      const o = ctx.createOscillator(), g = ctx.createGain(), t = t0 + k * 0.35;
      o.frequency.value = 880;
      o.connect(g); g.connect(ctx.destination);
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(0.5, t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + 0.25);
      o.start(t); o.stop(t + 0.3);
    }
  }
  function render() {
    el.innerHTML = list.map(t => `
      <div class="timer ${t.ring ? 'ring' : ''}" data-id="${t.id}">
        <div><div class="t">${t.ring ? 'Done!' : fmt(left(t))}</div><div class="l">${esc(t.label)}</div></div>
        ${t.ring ? '<button data-act="x">OK</button>'
                 : `<button data-act="p" aria-label="Pause">${t.left != null ? '▶' : '❚❚'}</button><button data-act="m">+1</button><button data-act="x" aria-label="Cancel">✕</button>`}
      </div>`).join('');
  }
  function tick() {
    let changed = false;
    for (const t of list) {
      if (!t.ring && t.left == null && t.end <= Date.now()) { t.ring = true; changed = true; }
    }
    if (changed) { persist(); render(); }
    for (const t of list) {
      const n = el.querySelector(`[data-id="${t.id}"] .t`);
      if (n && !t.ring) n.textContent = fmt(left(t));
    }
    if (list.some(t => t.ring) && Date.now() - lastBeep > 1500) {
      lastBeep = Date.now();
      beep();
      if (navigator.vibrate) navigator.vibrate(300);
    }
  }
  el.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    unlockAudio();
    const t = list.find(x => String(x.id) === b.closest('.timer').dataset.id);
    if (!t) return;
    const act = b.dataset.act;
    if (act === 'x') list = list.filter(x => x !== t);
    else if (act === 'p') {
      if (t.left != null) { t.end = Date.now() + t.left; t.left = null; } else { t.left = t.end - Date.now(); }
    } else if (act === 'm') {
      if (t.left != null) t.left += 60000; else t.end += 60000;
    }
    persist(); render();
  });
  render();
  setInterval(tick, 250);
  return {
    start(sec, label) {
      unlockAudio();
      list.push({ id: Date.now() * 1000 + Math.floor(Math.random() * 1000), label, end: Date.now() + sec * 1000, left: null, ring: false });
      persist(); render();
    },
  };
})();

/* ---------------------------------------------------------------- keep screen on */

const Wake = (() => {
  const btn = $('#wake');
  const supported = 'wakeLock' in navigator;
  let lock = null, active = false;
  const ui = () => { btn.classList.toggle('on', !!lock); btn.textContent = lock ? 'Screen on' : 'Screen off'; };
  async function acquire() {
    if (!supported || lock) return;
    try {
      lock = await navigator.wakeLock.request('screen');
      lock.addEventListener('release', () => { lock = null; ui(); });
    } catch { lock = null; }
    ui();
  }
  async function release() { if (lock) { try { await lock.release(); } catch { /* ignore */ } } lock = null; ui(); }
  btn.addEventListener('click', async () => {
    const want = !lock;
    store.set('rh:wake', want);
    if (want) await acquire(); else await release();
  });
  document.addEventListener('visibilitychange', () => {
    if (active && document.visibilityState === 'visible' && store.get('rh:wake', true)) acquire();
  });
  return {
    on() { active = true; btn.hidden = !supported; if (store.get('rh:wake', true)) acquire(); else ui(); },
    off() { active = false; btn.hidden = true; release(); },
  };
})();

/* ---------------------------------------------------------------- recipe view */

const NUTRI = [
  ['kcal', 'Energy', 'kcal'], ['protein_g', 'Protein', 'g'], ['fat_g', 'Fat', 'g'], ['saturated_fat_g', '– saturated', 'g'],
  ['carbs_g', 'Carbohydrates', 'g'], ['sugar_g', '– sugars', 'g'], ['fiber_g', 'Fibre', 'g'], ['salt_g', 'Salt', 'g'],
];

function renderRecipe(r, { key = null, actions = '' } = {}) {
  setBar(r.title, true);
  const st = (key && store.get(key, null)) || {};
  st.servings ||= r.servings; st.ing ||= {}; st.steps ||= {};
  const save = () => { if (key) store.set(key, st); };

  const ingHtml = r.groups.map((g, gi) => (g.title ? `<h4>${esc(g.title)}</h4>` : '') + '<ul class="checks">' +
    g.items.map((it, ii) => {
      const id = `${gi}.${ii}`, on = !!st.ing[id];
      const per = it.quantity != null && it.unit !== 'pinch'
        ? `${amount(it, 1 / r.servings).replace(' ×', '')} per serving` : (it.unit === 'to taste' ? 'to taste' : '');
      return `<li><label class="check ${on ? 'done' : ''}"><input type="checkbox" data-ing="${id}" ${on ? 'checked' : ''}>
        <span class="txt"><span class="qty" data-gi="${gi}" data-ii="${ii}"></span> ${esc(it.name)}${per ? `<span class="per">${esc(per)}</span>` : ''}</span></label></li>`;
    }).join('') + '</ul>').join('');

  const stepsHtml = '<ul class="checks steps">' + r.steps.map((s, i) => {
    const on = !!st.steps[i];
    return `<li><label class="check ${on ? 'done' : ''}"><input type="checkbox" data-step="${i}" ${on ? 'checked' : ''}>
      <span class="txt"><span class="stepno">${i + 1}.</span>${stepHtml(s, `Step ${i + 1} · ${r.title}`)}</span></label></li>`;
  }).join('') + '</ul>';

  const hasNut = NUTRI.some(([k]) => r.nutrition && r.nutrition[k] != null);
  const nutHtml = hasNut ? `<section class="card"><h2>Nutrition <span class="muted small">estimated</span></h2>
    <table class="nut"><thead><tr><th></th><th>Per serving</th><th id="nut-total-h"></th></tr></thead><tbody>
    ${NUTRI.filter(([k]) => r.nutrition[k] != null).map(([k, label, u]) =>
      `<tr><td>${label}</td><td>${fmtNum(r.nutrition[k])} ${u}</td><td data-nut="${k}" data-u="${u}"></td></tr>`).join('')}
    </tbody></table></section>` : '';

  const total = (r.prep_min || 0) + (r.cook_min || 0);
  app.innerHTML = `
    ${actions}
    ${r.description ? `<p class="lede">${esc(r.description)}</p>` : ''}
    <div class="meta">
      ${r.prep_min ? `<span>Prep ${r.prep_min} min</span>` : ''}${r.cook_min ? `<span>Cook ${r.cook_min} min</span>` : ''}
      ${total ? `<span><b>Total ${total} min</b></span>` : ''}
      ${r.tags.filter(t => t !== 'recipe').map(t => `<span class="tag">#${esc(t)}</span>`).join('')}
    </div>
    <div class="grid">
      <div class="sticky">
        <section class="card">
          <h2>Ingredients
            <span class="stepper"><button type="button" data-sv="-1" aria-label="Fewer servings">−</button><input id="sv" type="number" inputmode="numeric" min="1" max="99" value="${st.servings}" aria-label="Servings"><button type="button" data-sv="1" aria-label="More servings">+</button></span>
          </h2>
          <p class="muted small" id="svnote"></p>
          ${ingHtml}
        </section>
        ${nutHtml ? `<div style="height:18px"></div>${nutHtml}` : ''}
      </div>
      <div>
        <section class="card"><h2>Steps ${key ? '<button class="chip reset" id="reset">Reset ticks</button>' : ''}</h2>${stepsHtml}</section>
        ${r.notes.length ? `<section class="card" style="margin-top:18px"><h2>Notes</h2><ul class="notes">${r.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul></section>` : ''}
        ${r.source && r.source !== 'generated' ? `<p class="muted small">Original: ${esc(r.source)}</p>` : ''}
      </div>
    </div>`;

  function updateAmounts() {
    const f = st.servings / r.servings;
    app.querySelectorAll('.qty').forEach(n => { n.textContent = amount(r.groups[n.dataset.gi].items[n.dataset.ii], f); });
    app.querySelectorAll('[data-nut]').forEach(n => { n.textContent = `${fmtNum(Math.round(r.nutrition[n.dataset.nut] * st.servings * 10) / 10)} ${n.dataset.u}`; });
    const th = $('#nut-total-h'); if (th) th.textContent = `${st.servings} serving${st.servings > 1 ? 's' : ''}`;
    $('#svnote').textContent = st.servings === r.servings ? `Original recipe: ${r.servings} servings` : `Scaled ×${fmtNum(f)} from ${r.servings} servings`;
    $('#sv').value = st.servings;
  }
  const setServings = n => { st.servings = Math.min(99, Math.max(1, n | 0)); save(); updateAmounts(); };
  updateAmounts();

  app.onclick = e => {
    const t = e.target.closest('.tbtn');
    if (t) { e.preventDefault(); e.stopPropagation(); Timers.start(+t.dataset.sec, t.dataset.label); return; }
    const sv = e.target.closest('[data-sv]');
    if (sv) { setServings(st.servings + Number(sv.dataset.sv)); return; }
    if (e.target.id === 'reset') { st.ing = {}; st.steps = {}; save(); renderRecipe(r, { key, actions }); }
  };
  app.onchange = e => {
    const i = e.target;
    if (i.id === 'sv') { setServings(parseInt(i.value, 10) || r.servings); return; }
    if (i.dataset.ing) st.ing[i.dataset.ing] = i.checked;
    else if (i.dataset.step) st.steps[i.dataset.step] = i.checked;
    else return;
    i.closest('.check').classList.toggle('done', i.checked);
    save();
  };
}

async function showRecipe(path) {
  setBar('…', true);
  app.onclick = app.onchange = null;
  app.innerHTML = '<p class="muted"><span class="spin"></span> Loading…</p>';
  try {
    const r = await api('/api/recipe?path=' + encodeURIComponent(path));
    renderRecipe(r, { key: 'rh:r:' + path });
    Wake.on();
    window.scrollTo(0, 0);
  } catch (e) {
    app.innerHTML = `<p class="err">${esc(e.message)}</p>`;
  }
}

/* ---------------------------------------------------------------- list */

async function showList() {
  setBar('Recipes', false);
  Wake.off();
  app.onclick = app.onchange = null;
  app.innerHTML = '<p class="muted"><span class="spin"></span> Loading…</p>';
  let data;
  try { data = await api('/api/recipes'); } catch (e) { app.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  app.innerHTML = `
    <div class="row" style="margin-bottom:12px">
      <a class="btn" href="#/new" style="display:inline-grid;place-items:center;text-decoration:none">＋ Cook from my list</a>
      <button class="btn ghost" id="scan">Convert new notes now</button>
    </div>
    <input class="search" id="q" type="search" placeholder="Search ${data.recipes.length} recipes, tags, ingredients…" autocomplete="off">
    <ul class="list" id="list"></ul>
    ${data.pending.length ? `<p class="muted small">${data.pending.length} note(s) not converted yet: ${esc(data.pending.slice(0, 6).join(', '))}${data.pending.length > 6 ? '…' : ''}</p>` : ''}
    <details style="margin-top:18px"><summary class="muted small">Background job</summary><ul class="status" id="log"></ul></details>`;
  const q = $('#q');
  q.value = sessionStorage.getItem('rh:q') || '';
  const draw = () => {
    sessionStorage.setItem('rh:q', q.value);
    const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    const hits = data.recipes.filter(r => words.every(w => r.search.includes(w)));
    $('#list').innerHTML = hits.map(r => `<li><a href="#/r/${encodeURIComponent(r.path)}"><div class="card">
      <h3>${esc(r.title)}</h3>
      <div class="muted small">${r.servings} servings${r.total_min ? ` · ${r.total_min} min` : ''}</div>
      <div>${r.tags.filter(t => t !== 'recipe').map(t => `<span class="tag">#${esc(t)}</span>`).join('')}</div>
    </div></a></li>`).join('') || '<li class="muted">No matches.</li>';
  };
  q.oninput = draw; draw();
  $('#scan').onclick = async () => { await api('/api/scan', {}); $('#scan').textContent = 'Checking…'; setTimeout(loadLog, 1500); };
  async function loadLog() {
    try {
      const s = await api('/api/status');
      $('#log').innerHTML = `<li>Model: ${esc(s.model)}</li>` + s.events.map(e => `<li>${esc(e.time)} — ${esc(e.msg)}</li>`).join('');
    } catch { /* ignore */ }
  }
  loadLog();
}

/* ---------------------------------------------------------------- generator */

const gen = { ideas: null, form: null };

async function showGenerator() {
  setBar('Cook from my list', true);
  Wake.off();
  app.onclick = app.onchange = null;
  let f = gen.form || store.get('rh:gen', null);
  if (!f) {
    let items = '';
    try { items = (await api('/api/pantry')).items.join('\n'); } catch { /* no pantry note */ }
    f = { items, servings: 2, max: '', wishes: '' };
  }
  app.innerHTML = `
    <div class="card">
      <label class="field"><span>What do you have? One item per line. Salt, pepper, oil and water are assumed.</span>
        <textarea id="items" placeholder="chickpeas&#10;spinach&#10;coconut milk&#10;rice">${esc(f.items)}</textarea></label>
      <div class="row">
        <label class="field" style="flex:1"><span>Servings</span><input id="gsv" type="number" inputmode="numeric" min="1" max="20" value="${esc(f.servings)}"></label>
        <label class="field" style="flex:1"><span>Max time, min</span><input id="gmt" type="number" inputmode="numeric" min="5" placeholder="any" value="${esc(f.max)}"></label>
      </div>
      <label class="field"><span>Wishes (optional)</span><input id="gwi" placeholder="vegetarian, spicy, one pan…" value="${esc(f.wishes)}"></label>
      <button class="btn" id="go">Suggest dishes</button>
    </div>
    <div id="out"></div>`;
  const read = () => {
    gen.form = { items: $('#items').value, servings: parseInt($('#gsv').value, 10) || 2, max: $('#gmt').value, wishes: $('#gwi').value.trim() };
    store.set('rh:gen', gen.form);
    return {
      items: gen.form.items.split('\n').map(s => s.trim()).filter(Boolean),
      servings: gen.form.servings, max_minutes: parseInt(gen.form.max, 10) || null, wishes: gen.form.wishes,
    };
  };
  const out = $('#out');
  const drawIdeas = () => {
    out.innerHTML = '<div class="ideas">' + gen.ideas.map((d, i) => `<button class="card idea" data-i="${i}">
      <h3>${esc(d.title)}</h3><div>${esc(d.summary)}</div>
      <p class="muted small">${d.minutes} min · uses ${esc(d.uses.join(', '))}${d.extra_needed.length ? `<br>also needs: ${esc(d.extra_needed.join(', '))}` : ''}</p>
      <span class="chip">Write this recipe</span></button>`).join('') + '</div>';
  };
  if (gen.ideas) drawIdeas();

  $('#go').onclick = async () => {
    const body = read();
    if (!body.items.length) { out.innerHTML = '<p class="err">Add a few ingredients first.</p>'; return; }
    $('#go').disabled = true;
    out.innerHTML = '<p class="muted"><span class="spin"></span> Thinking of dishes… (bigger models can take a minute)</p>';
    try { gen.ideas = (await api('/api/ideas', body)).ideas; drawIdeas(); }
    catch (e) { out.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
    $('#go').disabled = false;
  };
  out.onclick = async e => {
    const card = e.target.closest('.idea');
    if (!card) return;
    const idea = gen.ideas[+card.dataset.i];
    const body = { ...read(), idea };
    out.innerHTML = `<p class="muted"><span class="spin"></span> Writing “${esc(idea.title)}” and estimating nutrition…</p>`;
    try {
      const r = await api('/api/generate', body);
      showPreview(r);
    } catch (err) {
      out.innerHTML = `<p class="err">${esc(err.message)}</p>`;
      setTimeout(drawIdeas, 4000);
    }
  };
}

function showPreview(r) {
  const actions = `<div class="row" style="margin-bottom:14px">
    <button class="btn" id="save">Save to vault</button>
    <button class="btn ghost" id="back2">Back to ideas</button></div>`;
  renderRecipe(r, { actions });
  window.scrollTo(0, 0);
  $('#save').onclick = async () => {
    $('#save').disabled = true;
    try {
      const { path } = await api('/api/save', { recipe: r });
      location.hash = '#/r/' + encodeURIComponent(path);
    } catch (e) { $('#save').disabled = false; alert(e.message); }
  };
  $('#back2').onclick = () => showGenerator();
}

/* ---------------------------------------------------------------- router */

function route() {
  const h = location.hash || '#/';
  if (h.startsWith('#/r/')) showRecipe(decodeURIComponent(h.slice(4)));
  else if (h === '#/new') showGenerator();
  else showList();
}
window.addEventListener('hashchange', route);
route();
