'use strict';
// Paper Wall front end. All file- or model-derived text goes in through textContent/value, never markup.

const $ = (s, el = document) => el.querySelector(s);
const SVG = 'http://www.w3.org/2000/svg';
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const round = (v) => Math.round(v * 10000) / 10000;

const ICONS = {
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l4 4',
  plus: 'M12 5v14M5 12h14',
  folderPlus: 'M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM12 11v5M9.500 13.500h5',
  fit: 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5',
  arrange: 'M4 4h6v9H4zM14 4h6v5h-6zM4 17h6v3H4zM14 13h6v7h-6z',
  download: 'M12 4v11M7.500 11 12 15.500 16.500 11M5 20h14',
  upload: 'M12 16V5M7.500 9 12 4.500 16.500 9M5 20h14',
  check: 'M5 12.500 10 17l9-10',
  offline: 'M4 4l16 16M8 8a5 5 0 0 0-1 10h10M11 6.500A6 6 0 0 1 17.500 11a3.500 3.500 0 0 1 2.500 5',
  x: 'M6 6l12 12M18 6 6 18',
  trash: 'M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12',
  eye: 'M2.500 12S6 6 12 6s9.500 6 9.500 6-3.500 6-9.500 6-9.500-6-9.500-6zM12 9.500a2.500 2.500 0 1 0 0 5 2.500 2.500 0 0 0 0-5z',
  eyeOff: 'M4 4l16 16M9.500 6.400C10.300 6.100 11.100 6 12 6c6 0 9.500 6 9.500 6a17 17 0 0 1-2.600 3.200M6 8C3.700 9.700 2.500 12 2.500 12S6 18 12 18c1.300 0 2.500-.300 3.500-.700',
  pen: 'M4 20l1-4L16 5l3 3L8 19zM14 7l3 3',
  highlighter: 'M9 14l-3 3v2h4l2-2M9 14l7-9 4 4-8 8zM4 22h16',
  text: 'M5 7V5h14v2M12 5v14M9 19h6',
  eraser: 'M8 19l-4-4L14 5l6 6-8 8zM8 19h12M9 10l6 6',
  undo: 'M9 7 4 12l5 5M4 12h11a5 5 0 0 1 0 10',
  retry: 'M19 8a8 8 0 1 0 1 6M20 4v5h-5',
  sparkle: 'M12 4l1.800 5.200L19 11l-5.200 1.800L12 18l-1.800-5.200L5 11l5.200-1.800z',
  external: 'M14 4h6v6M20 4l-9 9M18 14v5H5V6h5',
  warn: 'M12 4 3 20h18zM12 10v4M12 17v.100',
  unsure: 'M9.500 9.500a2.500 2.500 0 1 1 3.500 2.300c-.700.300-1 .900-1 1.700M12 17v.100M12 2a10 10 0 0 1 4 .800M20 7a10 10 0 0 1 2 5M20 17a10 10 0 0 1-4 4M8 21a10 10 0 0 1-4-4M2 12a10 10 0 0 1 2-5M8 3a10 10 0 0 1 4-1',
  file: 'M6 3h8l4 4v14H6zM14 3v4h4',
  copy: 'M9 9h11v11H9zM5 15H4V4h11v1',
};
function icon(name) {
  const s = document.createElementNS(SVG, 'svg');
  s.setAttribute('viewBox', '0 0 24 24');
  s.setAttribute('class', 'i');
  s.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS(SVG, 'path');
  p.setAttribute('d', ICONS[name]);
  s.append(p);
  return s;
}
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  el.append(...kids.filter(Boolean));
  return el;
}
function iconBtn(name, label, onclick, cls = '') {
  return h('button', { type: 'button', class: 'icon ' + cls, 'aria-label': label, title: label, onclick }, icon(name));
}
const setText = (el, t) => { if (el.textContent !== t) el.textContent = t; };
// Never write into the field the person is in.
const setValue = (el, v) => { if (document.activeElement !== el && el.value !== v) { el.value = v; grow(el); } };
const nativeGrow = CSS.supports('field-sizing', 'content');
function grow(el) {
  if (nativeGrow || el.tagName !== 'TEXTAREA') return;
  requestAnimationFrame(() => { el.style.height = 'auto'; el.style.height = el.scrollHeight + 2 + 'px'; });
}
function store(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch { return null; } }

/* ---------- model ---------- */
let wall = { rev: null, sources: [], docs: [] };
let seq = 0;                    // bumps on every local change; stale wall responses are dropped
const deleted = new Set();      // point/clip ids removed here (awaiting undo window or server)
const findDoc = (id) => wall.docs.find((d) => d.id === id);
function findIn(kind, id) {
  for (const d of wall.docs) { const x = d[kind].find((p) => p.id === id); if (x) return [d, x]; }
  return [null, null];
}

/* ---------- save queue: debounced, merged per key, retried until the server takes it ---------- */
const ops = new Map();
let offline = false;
const MAX_WAIT = 1500;   // typing without a pause must still reach the server
function put(key, method, url, patch, delay = 600, onOk) {
  let op = ops.get(key);
  if (!op) ops.set(key, op = { key, method, url, body: null, inflight: null, tries: 0 });
  op.body = { ...op.body, ...patch };
  if (onOk) op.onOk = onOk;
  op.dead = false;
  seq++;
  if (!op.tries) { // a failing save already has its retry scheduled
    op.since ||= Date.now();
    clearTimeout(op.timer);
    op.timer = setTimeout(() => send(op), clamp(op.since + MAX_WAIT - Date.now(), 0, delay));
  }
  showSave();
}
async function api(method, url, body, extra = {}) {
  const init = { method, ...extra };
  if (method !== 'GET') {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(body || {});
    if (init.body.length < 16000) init.keepalive = true;
  }
  const res = await fetch(url, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || `Request failed (${res.status})`), { status: res.status });
  return data;
}
async function send(op) {
  clearTimeout(op.timer);
  if (op.dead || op.inflight || !op.body || ops.get(op.key) !== op) return;
  const body = op.inflight = op.body;
  op.body = null;
  op.since = 0;
  showSave();
  try {
    const data = await api(op.method, op.url, body);
    op.inflight = null; op.tries = 0; op.error = null;
    seq++;
    if (!op.body && ops.get(op.key) === op) ops.delete(op.key);
    op.onOk?.(data, body);
    dropRejected(op.key);
    if (op.body) send(op);
    persist();
  } catch (e) {
    op.inflight = null;
    if (ops.get(op.key) !== op) return;
    if (e.status >= 400 && e.status < 500 && e.status !== 408 && e.status !== 429) {
      // refused for good: never retry the same request, never throw away what was typed
      op.tries = 0;
      if (op.method === 'PATCH') {
        const newer = op.body;
        op.body = { ...body, ...newer };
        if (newer) send(op);
        else {
          op.dead = true; // stays in the field until it is edited again or discarded
          op.error = e.message;
          keepRejected(op.key, { method: op.method, url: op.url, body: op.body, error: e.message });
        }
      } else {
        ops.delete(op.key);
        if (body.text) keepRejected(op.key, { method: op.method, url: op.url, body, error: e.message });
        else if (e.status !== 404 || op.method !== 'DELETE') toast(e.message, null, true);
        op.onFail?.(e);
      }
    } else {
      op.body = { ...body, ...op.body };
      op.error = e.message;
      op.tries++;
      op.timer = setTimeout(() => send(op), Math.min(1000 * 2 ** (op.tries - 1), 10000));
    }
    persist();
  }
  showSave();
}
const unsaved = (key) => { const op = ops.get(key); return op && { ...op.inflight, ...op.body }; };
function persist(all = false) {
  const keep = [...ops.values()].filter((o) => !o.dead && (all || o.tries))
    .map((o) => ({ key: o.key, method: o.method, url: o.url, body: { ...o.inflight, ...o.body } }));
  store('pw.unsaved', JSON.stringify(keep));
}
function restore() {
  let list = [];
  try { list = JSON.parse(store('pw.unsaved') || '[]'); } catch { /* ignore a damaged backup */ }
  for (const o of list) {
    put(o.key, o.method, o.url, o.body, 0);
    if (o.method === 'DELETE') deleted.add(o.key.slice(4));
  }
  for (const [key, r] of Object.entries(rejectedList())) {
    if (r.method === 'PATCH') ops.set(key, { key, method: r.method, url: r.url, body: r.body, error: r.error, inflight: null, tries: 0, dead: true });
    keepRejected(key, r);
  }
}

/* ---------- refused saves: the text stays on screen (and on reload) until discarded ---------- */
const rejects = new Map(); // key -> toast
function rejectedList() {
  try { return JSON.parse(store('pw.rejected') || '{}'); } catch { return {}; }
}
function keepRejected(key, r) {
  store('pw.rejected', JSON.stringify({ ...rejectedList(), [key]: r }));
  const b = r.body;
  const words = [b.title, b.text, b.note, b.caption, ...(b.texts || []).map((t) => t.text)].filter(Boolean).join('\n\n');
  const el = h('div', { class: 'toast err', role: 'alert' }, h('span', { text: r.error }));
  if (words) {
    const area = h('textarea', { readonly: '', rows: '2', 'aria-label': 'Unsaved text' });
    area.value = words;
    el.append(area, iconBtn('copy', 'Copy text', () => { area.select(); navigator.clipboard.writeText(words).catch(() => {}); }, 'small'));
  }
  el.append(iconBtn('x', 'Discard unsaved text', () => {
    if (ops.get(key)?.dead) ops.delete(key);
    dropRejected(key);
    wall.rev = -1; // fetch the server's version again
    showSave();
    poll();
  }, 'small'));
  rejects.get(key)?.remove();
  rejects.set(key, el);
  $('#toasts').append(el);
}
function dropRejected(key) {
  if (!rejects.has(key)) return;
  rejects.get(key).remove();
  rejects.delete(key);
  const list = rejectedList();
  delete list[key];
  store('pw.rejected', JSON.stringify(list));
}
function showSave() {
  const el = $('#save');
  const failed = [...ops.values()].find((o) => o.tries || o.dead);
  const state = failed || offline ? 'failed' : ops.size ? 'saving' : 'saved';
  if (el.dataset.state === state) return;
  el.dataset.state = state;
  el.className = state;
  if (state === 'failed') {
    const label = !failed ? 'Server unreachable. Retrying' : failed.dead ? `Not saved: ${failed.error}` : `Not saved: ${failed.error}. Retrying; click to retry now`;
    el.replaceChildren(iconBtn('offline', label, () => { ops.forEach((o) => send(o)); poll(); }));
    el.title = label;
  } else {
    el.replaceChildren(icon('check'));
    el.title = state === 'saved' ? 'Saved' : 'Saving';
  }
  el.setAttribute('aria-label', el.title);
}
addEventListener('pagehide', () => {
  if (document.activeElement.matches('.draft')) document.activeElement.blur(); // commit a half-typed new point
  for (const d of [...pendingDeletes]) d.commit();
  let budget = 60000;
  for (const op of ops.values()) {
    if (!op.body || op.dead) continue; // already on the wire with keepalive, or refused
    const s = JSON.stringify({ ...op.inflight, ...op.body });
    if (s.length > budget) continue;
    budget -= s.length;
    fetch(op.url, { method: op.method, headers: { 'Content-Type': 'application/json' }, body: s, keepalive: true }).catch(() => {});
    if (op.method === 'POST') ops.delete(op.key); // never replay a create
  }
  // whatever was too big for keepalive (or keeps failing) is replayed on next load
  persist(true);
});
document.addEventListener('visibilitychange', () => { if (document.hidden) ops.forEach((o) => send(o)); });

/* ---------- loading ---------- */
let loading = false;
async function load() {
  if (loading) return;
  loading = true;
  const at = seq;
  try {
    const data = await api('GET', '/api/wall');
    if (at !== seq || dragId) return;   // something changed while we waited: try again next tick
    keepHeld(data);
    for (const d of data.docs) {
      Object.assign(d, unsaved('doc:' + d.id));
      d.points = d.points.filter((p) => !deleted.has(p.id));
      d.clips = d.clips.filter((c) => !deleted.has(c.id));
      d.points.forEach((p) => Object.assign(p, unsaved('point:' + p.id)));
      d.clips.forEach((c) => Object.assign(c, unsaved('clip:' + c.id)));
    }
    wall = data;
    render();
  } finally { loading = false; }
}
// Regenerating (or another tab) can drop something the person is still in, or has unsaved typing for.
// Keep showing it: saving a replaced point brings it back on the server.
function held(kind, id) {
  if (ops.has((kind === 'points' ? 'point:' : 'clip:') + id)) return true;
  const a = document.activeElement;
  if (kind === 'clips' && ed?.id === id && (ed.textarea || a.id === 'edCaption')) return true;
  return !!a.closest(`[data-${kind === 'points' ? 'point' : 'clip'}="${id}"]`);
}
function keepHeld(data) {
  let kept = false;
  wall.docs.forEach((old, at) => {
    let d = data.docs.find((x) => x.id === old.id);
    if (!d) {
      if (!document.activeElement.matches('input, textarea') || !document.activeElement.closest(`.col[data-id="${old.id}"]`)) return;
      data.docs.splice(at, 0, d = old);
      kept = true;
    }
    for (const kind of ['points', 'clips']) {
      old[kind].forEach((x, i) => {
        if (deleted.has(x.id) || d[kind].some((y) => y.id === x.id) || !held(kind, x.id)) return;
        d[kind].splice(i, 0, x);
        kept = true;
      });
    }
  });
  if (kept) data.rev = -1; // ask again until it can go
}
async function poll() {
  try {
    const { rev } = await api('GET', '/api/rev');
    offline = false;
    if (rev !== wall.rev) await load();
  } catch { offline = true; }
  showSave();
}

/* ---------- wall ---------- */
let showHidden = false;
let dragId = null;
function sync(parent, items, make, update) {
  const map = parent._m || (parent._m = new Map());
  const ids = new Set(items.map((i) => i.id));
  for (const [id, el] of map) if (!ids.has(id)) { el.remove(); map.delete(id); }
  // moving an element blurs it, so the one in use stays put and the others move around it
  const pin = [...map.values()].find((el) => el.contains(document.activeElement));
  let ref = parent.firstChild;
  for (const item of items) {
    let el = map.get(item.id);
    if (!el) map.set(item.id, el = make(item));
    if (el === pin) {
      while (ref && ref !== pin) { const next = ref.nextSibling; parent.append(ref); ref = next; }
    }
    if (el === ref) ref = ref.nextSibling;
    else parent.insertBefore(el, ref);
    update(el, item);
  }
}
const visibleDocs = () => wall.docs.filter((d) => showHidden || !d.hidden);
function render() {
  const docs = visibleDocs();
  sync(world, docs, makeColumn, updateColumn);
  $('#empty').hidden = wall.docs.length > 0 || wall.rev === null;
  const anyHidden = wall.docs.some((d) => d.hidden);
  $('#showHidden').hidden = !anyHidden;
  if (!anyHidden) showHidden = false;
  renderSources();
  layout();
  updateReader();
  updateEditor();
}

function makeColumn(doc) {
  const id = doc.id;
  const col = h('article', { class: 'col', 'data-id': id });
  const paper = h('div', {
    class: 'paper', role: 'button', tabindex: '0',
    onclick: () => openReader(id),
    onkeydown: (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openReader(id); }
      if (e.altKey && e.key.startsWith('Arrow')) { e.preventDefault(); nudge(id, e.key, e.shiftKey); }
    },
  });
  const hide = iconBtn('eyeOff', 'Hide', () => {
    const d = findDoc(id);
    d.hidden = !d.hidden;
    put('doc:' + id, 'PATCH', '/api/doc/' + id, { hidden: d.hidden }, 0);
    render();
  }, 'small hide');
  const original = h('a', { class: 'icon small', href: `/api/doc/${id}/file`, target: '_blank', rel: 'noopener', 'aria-label': 'Open original', title: 'Open original' }, icon('external'));
  const flag = h('span', { class: 'flag', hidden: '' });
  const title = h('textarea', {
    class: 'title', rows: '1', 'aria-label': 'Title',
    oninput: () => {
      const v = title.value.replace(/\n/g, ' ');
      grow(title);
      if (!v.trim()) return;
      findDoc(id).title = v;
      put('doc:' + id, 'PATCH', '/api/doc/' + id, { title: v });
    },
    onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); title.blur(); } },
  });
  const summary = h('div', { class: 'summary' });
  const points = h('ul', { class: 'points' });
  const drafts = h('div', { class: 'drafts' });
  const add = iconBtn('plus', 'Add point', () => addDraft(id, drafts), 'small add');
  const clips = h('div', { class: 'clips' });
  const again = iconBtn('retry', 'Summarise again', () => summarise(id), 'small');
  const cover = h('div', { class: 'cover' }, paper, flag, h('div', { class: 'cover-actions' }, again, original, hide));
  const headPic = h('span', { class: 'pic' });
  const headName = h('span', { class: 'name' });
  const head = h('button', { class: 'headbar', type: 'button', onclick: () => openReader(id) }, headPic, headName);
  col.append(h('div', { class: 'head' }, head), cover,
    title, summary, points, drafts, h('div', { class: 'addrow' }, add), clips, h('div', { class: 'grip', title: 'Width' }));
  cardSizes.observe(col);
  col._ = { paper, cover, head, headPic, headName, again, hide, flag, title, summary, points, clips };
  return col;
}
function updateColumn(col, d) {
  const c = col._;
  col.classList.toggle('missing', !!d.missing);
  col.classList.toggle('is-hidden', !!d.hidden);
  c.paper.setAttribute('aria-label', 'Read ' + d.title);
  c.paper.title = d.path || d.filename;
  // cover: reload only when the document (re)becomes ready
  const name = d.title.split(/:\s| [–—-] /)[0];
  setText(c.headName, name);
  c.head.title = d.title;
  c.head.setAttribute('aria-label', 'Read ' + d.title);
  const key = d.status + d.cover;
  if (c.paper.dataset.key !== key) {
    c.paper.dataset.key = key;
    const gen = (c.paper._gen = (c.paper._gen || 0) + 1);
    const ph = h('div', { class: 'placeholder' });
    if (d.status === 'processing') ph.append(h('span', { class: 'dots', role: 'img', 'aria-label': 'Processing' }, h('i'), h('i'), h('i')));
    else ph.append(icon(d.status === 'error' ? 'warn' : 'file'), h('span', { text: (d.ext || '').replace('.', '') }));
    c.paper.replaceChildren(ph);
    c.headPic.replaceChildren(icon('file'));
    if (d.status === 'ready' && d.cover !== false) {
      const img = h('img', { alt: '', draggable: 'false' });
      img.onload = () => { ph.replaceWith(img); c.headPic.replaceChildren(h('img', { alt: '', src: img.src })); };
      img.src = `/api/doc/${d.id}/cover` + (gen > 1 ? '?v=' + gen : '');
    }
  }
  c.flag.hidden = !d.missing && d.status !== 'error';
  setText(c.flag, d.missing ? 'missing' : 'error');
  c.flag.title = d.error || '';
  const hl = d.hidden ? 'Unhide' : 'Hide';
  if (c.hide.title !== hl) { c.hide.title = hl; c.hide.setAttribute('aria-label', hl); c.hide.replaceChildren(icon(d.hidden ? 'eye' : 'eyeOff')); }
  setValue(c.title, d.title);
  updateSummary(c.summary, d);
  c.again.hidden = d.summary?.status !== 'ready' || d.status !== 'ready';
  sync(c.points, d.points, (p) => makePoint(p.id), updatePoint);
  sync(c.clips, d.clips, (k) => makeClip(k.id), updateClip);
}

async function summarise(id) {
  try { await api('POST', `/api/doc/${id}/summarize`, {}); seq++; await load(); }
  catch (e) { toast(e.message, null, true); }
}
function updateSummary(el, d) {
  const s = d.summary || { status: 'none' };
  const key = JSON.stringify([s.status, s.tldr, s.error, d.status, d.error, d.pages > 0]);
  if (el.dataset.key === key) return;
  el.dataset.key = key;
  el.replaceChildren();
  if (d.error) el.append(h('p', { class: 'error', text: d.error }));
  if (s.tldr) el.append(h('p', { class: 'tldr', text: s.tldr }));
  const run = () => summarise(d.id);
  const line = h('div', { class: 'sumline' });
  if (s.status === 'queued' || s.status === 'running') {
    const label = s.status === 'queued' ? 'Summary queued' : 'Summarising';
    line.append(h('span', { class: 'dots ' + s.status, role: 'img', 'aria-label': label, title: label }, h('i'), h('i'), h('i')));
  } else if (s.status === 'error') {
    line.append(h('span', { class: 'error', text: s.error || 'Summary failed' }), iconBtn('retry', 'Retry summary', run, 'small'));
  } else if (s.status !== 'ready' && d.status === 'ready' && d.pages > 0) {
    line.append(iconBtn('sparkle', 'Summarise', run, 'small'));
  }
  if (line.childNodes.length) el.append(line);
}

/* ---------- points ---------- */
const openPoints = new Set();
function makePoint(pid) {
  const li = h('li', { class: 'point', 'data-point': pid });
  const toggle = (open) => {
    open ? openPoints.add(pid) : openPoints.delete(pid);
    li.classList.toggle('open', open);
    mark.setAttribute('aria-expanded', open);
    more.hidden = !open;
    if (open) grow(note);
  };
  const mark = h('button', { class: 'mark', type: 'button', 'aria-label': 'Note', title: 'Note', onclick: () => { toggle(!openPoints.has(pid)); if (openPoints.has(pid)) note.focus(); } });
  const edit = (field, el) => () => {
    const [, p] = findIn('points', pid);
    if (!p) return;
    grow(el);
    if (field === 'text') {
      if (!el.value.trim()) return;
      p.edited = true;
    }
    p[field] = el.value;
    li.classList.toggle('noted', !!p.note?.trim());
    put('point:' + pid, 'PATCH', '/api/point/' + pid, { [field]: el.value });
  };
  const text = h('textarea', { class: 'ptext', rows: '1', 'aria-label': 'Point', onfocus: () => toggle(true) });
  text.addEventListener('input', edit('text', text));
  text.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); note.focus(); } });
  const note = h('textarea', { class: 'note', rows: '2', 'aria-label': 'My note', title: 'My note' });
  note.addEventListener('input', edit('note', note));
  const unsure = h('span', { class: 'unchecked', role: 'img', 'aria-label': 'unchecked', title: 'unchecked: quote not found in the document' }, icon('unsure'));
  const chip = h('button', { class: 'chip', type: 'button', onclick: () => { const [d, p] = findIn('points', pid); openReader(d.id, p.page); } });
  const quote = h('p', { class: 'quote' });
  const del = iconBtn('trash', 'Delete point', () => remove('points', pid, '/api/point/' + pid, 'Point deleted'), 'small del');
  const more = h('div', { class: 'more' }, note, quote, h('div', { class: 'row-end' }, del));
  more.hidden = true;
  li.append(mark, text, h('div', { class: 'side' }, unsure, chip), more);
  li.addEventListener('click', (e) => { if (!e.target.closest('button, textarea')) { toggle(true); text.focus(); } });
  li.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); document.activeElement.blur(); toggle(false); } });
  li._ = { text, note, unsure, chip, quote };
  toggle(openPoints.has(pid));
  return li;
}
function updatePoint(li, p) {
  const c = li._;
  setValue(c.text, p.text);
  setValue(c.note, p.note || '');
  li.classList.toggle('me', p.origin === 'me');
  li.classList.toggle('noted', !!p.note?.trim());
  c.unsure.hidden = p.origin !== 'ai' || p.verified !== false;
  c.chip.hidden = !p.page;
  setText(c.chip, 'p' + p.page);
  c.chip.title = 'Open page ' + p.page;
  c.chip.setAttribute('aria-label', 'Open page ' + p.page);
  c.quote.hidden = !p.quote;
  setText(c.quote, p.quote || '');
}
function addDraft(docId, box) {
  const existing = $('.draft:not([readonly])', box);
  if (existing) return existing.focus();
  const input = h('input', { class: 'draft', 'aria-label': 'New point' });
  const commit = () => {
    const text = input.value.trim();
    if (!text) return input.remove();
    if (input.readOnly) return;
    input.readOnly = true;
    const key = 'new:' + crypto.randomUUID();
    put(key, 'POST', `/api/doc/${docId}/points`, { text }, 0, (point) => {
      input.remove();
      const d = findDoc(docId);
      if (d && point.id && !d.points.some((p) => p.id === point.id)) d.points.push(point);
      render();
    });
    ops.get(key).onFail = () => { input.readOnly = false; };
  };
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); commit(); }
    if (e.key === 'Escape') { e.stopPropagation(); input.value = ''; input.blur(); } // blur removes an empty draft
  });
  input.addEventListener('blur', () => { if (input.isConnected) commit(); });
  box.append(input);
  input.focus();
}

/* ---------- delete with undo ---------- */
const pendingDeletes = new Set();
function toast(message, undo, isError) {
  const el = h('div', { class: 'toast' + (isError ? ' err' : ''), role: isError ? 'alert' : 'status' }, h('span', { text: message }));
  if (undo) el.append(iconBtn('undo', 'Undo', () => { undo(); el.remove(); }, 'small'));
  el.append(iconBtn('x', 'Dismiss', () => el.remove(), 'small'));
  $('#toasts').append(el);
  if (!undo) setTimeout(() => el.remove(), 6000);
  return el;
}
function remove(kind, id, url, message) {
  const [d, item] = findIn(kind, id);
  if (!item) return;
  const index = d[kind].indexOf(item);
  deleted.add(id);
  d[kind].splice(index, 1);
  seq++;
  const job = {};
  const end = () => { clearTimeout(timer); pendingDeletes.delete(job); el.remove(); };
  const el = toast(message, () => {
    end();
    deleted.delete(id);
    seq++;
    const doc = findDoc(d.id);
    if (doc && !doc[kind].some((x) => x.id === id)) doc[kind].splice(index, 0, item);
    render();
  });
  job.commit = () => {
    end();
    const patch = (kind === 'points' ? 'point:' : 'clip:') + id;
    clearTimeout(ops.get(patch)?.timer);
    ops.delete(patch);
    dropRejected(patch);
    put('del:' + id, 'DELETE', url, {}, 0);
    send(ops.get('del:' + id));
  };
  const timer = setTimeout(job.commit, 7000);
  el.querySelector('[aria-label="Dismiss"]').addEventListener('click', job.commit);
  pendingDeletes.add(job);
  render();
}

/* ---------- clips and ink rendering ---------- */
const safeColor = (c) => (/^#[0-9a-f]{3,8}$/i.test(c) ? c : '#1d1d1f');
const isHighlight = (c) => c.length === 9;
const clipSize = (c) => [c.w_px || 1000, c.h_px || 700];
function pathData(points, W, H) {
  const p = points.map(([x, y]) => [+(x * W).toFixed(2), +(y * H).toFixed(2)]);
  if (p.length === 1) return `M${p[0]}l0.01 0`;
  let d = `M${p[0]}`;
  for (let i = 1; i < p.length - 1; i++) d += `Q${p[i]} ${(p[i][0] + p[i + 1][0]) / 2},${(p[i][1] + p[i + 1][1]) / 2}`;
  return d + `L${p[p.length - 1]}`;
}
function strokeEl(s, W, H) {
  const el = document.createElementNS(SVG, 'path');
  const color = safeColor(s.color);
  el.setAttribute('d', pathData(s.points, W, H));
  el.setAttribute('stroke', color);
  el.setAttribute('stroke-width', s.width * W);
  if (isHighlight(color)) el.setAttribute('class', 'hl');
  return el;
}
function textEl(t, W, H) {
  const el = document.createElementNS(SVG, 'text');
  const size = t.size * W;
  el.setAttribute('font-size', size);
  el.setAttribute('fill', safeColor(t.color));
  el.dataset.id = t.id;
  String(t.text).split('\n').forEach((line, i) => {
    const span = document.createElementNS(SVG, 'tspan');
    span.setAttribute('x', t.x * W);
    span.setAttribute('y', t.y * H + size * (1 + i * 1.3));
    span.textContent = line;
    el.append(span);
  });
  return el;
}
function makeSheet(clip) {
  const [W, H] = clipSize(clip);
  const img = h('img', { alt: `Clip from page ${clip.page}`, draggable: 'false', src: `/api/clip/${clip.id}/image` });
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('class', 'ink');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('preserveAspectRatio', 'none');
  const layer = document.createElementNS(SVG, 'g');
  svg.append(layer);
  const sheet = h('div', { class: 'sheet' }, img, svg);
  sheet.style.aspectRatio = `${W} / ${H}`;
  sheet._ = { svg, layer, W, H };
  return sheet;
}
function paint(sheet, clip, skipText) {
  const { layer, W, H } = sheet._;
  const key = JSON.stringify([clip.ink, clip.texts, skipText]);
  if (sheet._.key === key) return;
  sheet._.key = key;
  layer.replaceChildren(
    ...(clip.ink || []).map((s) => strokeEl(s, W, H)),
    ...(clip.texts || []).filter((t) => t.id !== skipText).map((t) => textEl(t, W, H)));
}
function saveCaption(id, value) {
  const [, c] = findIn('clips', id);
  if (!c) return;
  c.caption = value;
  put('clip:' + id, 'PATCH', '/api/clip/' + id, { caption: value });
}
function makeClip(cid) {
  const [, clip] = findIn('clips', cid);
  const sheet = makeSheet(clip);
  const open = h('div', {
    class: 'open-clip', role: 'button', tabindex: '0', 'aria-label': 'Write on clip', title: 'Write on clip',
    onclick: () => openEditor(cid),
    onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openEditor(cid); } },
  }, sheet);
  const del = iconBtn('trash', 'Delete clip', () => remove('clips', cid, '/api/clip/' + cid, 'Clip deleted'), 'small');
  const caption = h('input', { class: 'caption', 'aria-label': 'Caption', title: 'Caption', oninput: () => saveCaption(cid, caption.value) });
  const chip = h('button', { class: 'chip', type: 'button', text: 'p' + clip.page, title: 'Open page ' + clip.page, 'aria-label': 'Open page ' + clip.page,
    onclick: () => { const [d] = findIn('clips', cid); openReader(d.id, clip.page); } });
  const el = h('figure', { class: 'clip', 'data-id': cid, 'data-clip': cid }, open, h('div', { class: 'floating' }, del), h('div', { class: 'clipfoot' }, caption, chip));
  el.style.margin = '0';
  el._ = { sheet, caption };
  return el;
}
function updateClip(el, clip) {
  paint(el._.sheet, clip);
  setValue(el._.caption, clip.caption || '');
}

/* ---------- reader ---------- */
let reader = null;   // {id, key, pin}
let pageObserver = null;
function openReader(id, page) {
  const d = findDoc(id);
  if (!d) return;
  const panel = $('#reader');
  panel.hidden = false;
  if (!reader || reader.id !== id) buildReader(d);
  if (page) jump(page);
  else $('#pages').focus({ preventScroll: true });
  reveal(colOf(id)?._.cover); // the panel may have covered it
}
function closeReader() {
  if (!reader) return;
  const id = reader.id;
  reader = null;
  pageObserver?.disconnect();
  $('#reader').hidden = true;
  $('#pages').replaceChildren();
  $('#thumbs').replaceChildren();
  $(`.col[data-id="${CSS.escape(id)}"] .paper`)?.focus({ preventScroll: true });
}
function buildReader(d) {
  pageObserver?.disconnect();
  reader = { id: d.id, key: d.pages + d.status, pin: null };
  const pages = $('#pages');
  pages.replaceChildren();
  pages.style.removeProperty('--ratio');
  pages.scrollTop = 0;
  $('#thumbs').replaceChildren();
  $('#readerFile').href = `/api/doc/${d.id}/file`;
  setText($('#readerPage'), d.pages ? `1 / ${d.pages}` : '');
  if (!d.pages) {
    pages.append(h('div', { class: 'placeholder' }, icon(d.status === 'error' ? 'warn' : 'file'), h('span', { text: d.error || d.ext })));
    return;
  }
  pageObserver = new IntersectionObserver((entries) => {
    for (const e of entries) {
      const img = e.target.firstChild;
      if (e.isIntersecting && !img.getAttribute('src')) img.src = img.dataset.src;
    }
  }, { root: pages, rootMargin: '600px 0px' });
  for (let n = 1; n <= d.pages; n++) {
    const img = h('img', { alt: 'Page ' + n, draggable: 'false', 'data-src': `/api/doc/${d.id}/page/${n}` });
    const page = h('div', { class: 'page', 'data-page': n }, img);
    img.onload = () => {
      const ratio = `${img.naturalWidth} / ${img.naturalHeight}`;
      if (!pages.style.getPropertyValue('--ratio')) pages.style.setProperty('--ratio', ratio);
      page.style.aspectRatio = ratio;
      if (reader?.pin) scrollToPage(reader.pin);
    };
    img.onerror = () => page.append(h('div', { class: 'nope', text: 'Page could not be rendered' }));
    boxSelect(page, d.id, n);
    pages.append(page);
    pageObserver.observe(page);
    $('#thumbs').append(h('button', { type: 'button', 'aria-label': 'Page ' + n, title: 'Page ' + n, 'data-page': n, onclick: () => jump(n) },
      h('img', { alt: '', loading: 'lazy', src: `/api/doc/${d.id}/page/${n}/thumb` }), h('span', { text: n })));
  }
  markPage(1);
}
function scrollToPage(n) {
  const page = $(`#pages .page[data-page="${n}"]`);
  if (page) $('#pages').scrollTop = page.offsetTop - 12;
}
function jump(n) {
  if (!reader) return;
  reader.pin = n; // hold the target while pages above it take their real size
  scrollToPage(n);
  markPage(n);
}
function markPage(n) {
  const d = reader && findDoc(reader.id);
  if (!d) return;
  setText($('#readerPage'), `${n} / ${d.pages}`);
  for (const b of $('#thumbs').children) {
    const on = +b.dataset.page === n;
    if (on && !b.classList.contains('on')) b.scrollIntoView({ block: 'nearest' });
    b.classList.toggle('on', on);
  }
}
for (const type of ['wheel', 'pointerdown', 'keydown']) $('#pages').addEventListener(type, () => { if (reader) reader.pin = null; }, { passive: true });
$('#pages').addEventListener('scroll', () => {
  if (!reader || reader.pin) return;
  const mid = $('#pages').scrollTop + $('#pages').clientHeight / 3;
  const hit = [...$('#pages').children].find((p) => p.offsetTop + p.offsetHeight > mid);
  if (hit) markPage(+hit.dataset.page);
}, { passive: true });
function updateReader() {
  if (!reader) return;
  const d = findDoc(reader.id);
  if (!d) return closeReader();
  if (reader.key !== d.pages + d.status) buildReader(d);
  setText($('#readerTitle'), d.title);
  for (const page of $('#pages').children) {
    if (!page.dataset.page) continue;
    const mine = d.clips.filter((c) => c.page === +page.dataset.page);
    const key = JSON.stringify(mine.map((c) => c.rect));
    if (page.dataset.clips === key) continue;
    page.dataset.clips = key;
    page.querySelectorAll('.box.saved').forEach((b) => b.remove());
    for (const c of mine) page.append(boxEl(c.rect, 'saved'));
  }
}
function boxEl(r, cls = '') {
  const el = h('div', { class: 'box ' + cls });
  setBox(el, r);
  return el;
}
function setBox(el, r) {
  Object.assign(el.style, { left: r.x * 100 + '%', top: r.y * 100 + '%', width: r.w * 100 + '%', height: r.h * 100 + '%' });
}
function boxSelect(page, docId, n) {
  page.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || !page.firstChild.complete || !page.firstChild.naturalWidth) return;
    e.preventDefault();
    page.setPointerCapture(e.pointerId);
    const at = (ev) => {
      const b = page.getBoundingClientRect();
      return [clamp((ev.clientX - b.left) / b.width, 0, 1), clamp((ev.clientY - b.top) / b.height, 0, 1)];
    };
    const start = at(e);
    let rect = null;
    const box = boxEl({ x: start[0], y: start[1], w: 0, h: 0 });
    page.append(box);
    const onMove = (ev) => {
      const p = at(ev);
      rect = { x: Math.min(start[0], p[0]), y: Math.min(start[1], p[1]), w: Math.abs(p[0] - start[0]), h: Math.abs(p[1] - start[1]) };
      setBox(box, rect);
    };
    const done = (ev) => {
      page.removeEventListener('pointermove', onMove);
      page.removeEventListener('pointerup', done);
      page.removeEventListener('pointercancel', done);
      document.removeEventListener('keydown', esc, true);
      if (ev.type === 'pointerup') onMove(ev);
      const size = page.getBoundingClientRect();
      if (ev.type !== 'pointerup' || !rect || rect.w * size.width < 8 || rect.h * size.height < 8) return box.remove();
      for (const k of Object.keys(rect)) rect[k] = round(rect[k]);
      const key = 'new:' + crypto.randomUUID();
      put(key, 'POST', `/api/doc/${docId}/clips`, { page: n, rect }, 0, (clip) => {
        box.remove();
        const d = findDoc(docId);
        if (d && !d.clips.some((c) => c.id === clip.id)) d.clips.push({ ink: [], texts: [], caption: '', ...clip });
        render();
        layout();
        reveal($(`.clip[data-id="${CSS.escape(clip.id)}"]`));
      });
      ops.get(key).onFail = () => box.remove();
    };
    const esc = (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); done({ type: 'pointercancel' }); } };
    page.addEventListener('pointermove', onMove);
    page.addEventListener('pointerup', done);
    page.addEventListener('pointercancel', done);
    document.addEventListener('keydown', esc, true);
  });
}

/* ---------- clip editor ---------- */
const PENS = ['#1d1d1f', '#c62828', '#1558b0', '#2e7d32'];
const MARKERS = ['#ffd60a73', '#5ee06a66', '#ff6fa866', '#5ac8fa66'];
const NAMES = { '#1d1d1f': 'Black', '#c62828': 'Red', '#1558b0': 'Blue', '#2e7d32': 'Green', '#ffd60a73': 'Yellow', '#5ee06a66': 'Lime', '#ff6fa866': 'Pink', '#5ac8fa66': 'Sky' };
let tool = 'pen';
let penColor = PENS[1];
let markColor = MARKERS[0];
let ed = null;            // {id, sheet, textId, textarea}
const history = new Map(); // clip id -> [{ink, texts}]
const editorClip = () => ed && findIn('clips', ed.id)[1];

function setTool(t) {
  commitText();
  tool = t;
  $('#stage').dataset.tool = t;
  document.querySelectorAll('[data-tool].icon').forEach((b) => b.setAttribute('aria-pressed', b.dataset.tool === t));
  const colors = t === 'hi' ? MARKERS : t === 'erase' ? [] : PENS;
  $('#swatches').replaceChildren(...colors.map((c) => {
    const b = h('button', { type: 'button', class: 'swatch', 'aria-label': NAMES[c], title: NAMES[c], 'aria-pressed': c === (t === 'hi' ? markColor : penColor),
      onclick: () => { t === 'hi' ? markColor = c : penColor = c; setTool(t); } });
    b.style.background = c.slice(0, 7);
    return b;
  }));
}
function openEditor(id) {
  const [, clip] = findIn('clips', id);
  if (!clip) return;
  const sheet = makeSheet(clip);
  ed = { id, sheet };
  $('#stage').replaceChildren(sheet);
  setText($('#edPage'), 'p' + clip.page);
  $('#edCaption').value = clip.caption || '';
  if (!history.has(id)) history.set(id, []);
  $('#editor').showModal();
  setTool(tool);
  layoutStage();
  drawOn(sheet);
  updateEditor();
}
function layoutStage() {
  if (!ed) return;
  const area = $('#edArea');
  const ratio = ed.sheet._.W / ed.sheet._.H;
  const w = Math.min(area.clientWidth - 8, (area.clientHeight - 8) * ratio);
  Object.assign($('#stage').style, { width: w + 'px', height: w / ratio + 'px' });
  placeTextarea();
}
new ResizeObserver(layoutStage).observe($('#edArea'));
function updateEditor() {
  if (!ed) return;
  const clip = editorClip();
  if (!clip) return $('#editor').close();
  paint(ed.sheet, clip, ed.textId);
  setValue($('#edCaption'), clip.caption || '');
  $('#undo').disabled = !history.get(ed.id).length;
}
// every ink/text change goes through here
function change(ink, texts, undoable = true) {
  const clip = editorClip();
  if (!clip) return;
  if (undoable) history.get(ed.id).push({ ink: clip.ink || [], texts: clip.texts || [] });
  clip.ink = ink;
  clip.texts = texts;
  put('clip:' + clip.id, 'PATCH', '/api/clip/' + clip.id, { ink, texts }, 500);
  updateEditor();
  const card = $(`.clip[data-id="${CSS.escape(clip.id)}"]`);
  if (card) updateClip(card, clip);
}
function undo() {
  commitText();
  const prev = ed && history.get(ed.id).pop();
  if (prev) change(prev.ink, prev.texts, false);
}

function drawOn(sheet) {
  const { svg, W, H } = sheet._;
  svg.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 && e.button !== 5) return;
    e.preventDefault();
    if (ed.textarea) { commitText(); if (tool === 'text') return; }
    const box = svg.getBoundingClientRect();
    const at = (ev) => [round(clamp((ev.clientX - box.left) / box.width, 0, 1)), round(clamp((ev.clientY - box.top) / box.height, 0, 1))];
    const erasing = tool === 'erase' || e.button === 5; // stylus eraser end
    if (tool === 'text' && !erasing) return textDown(e, at, box);
    svg.setPointerCapture(e.pointerId);
    let live, points, before, pressure = 0, samples = 0, stroke;
    const hi = tool === 'hi';
    const eraseAt = (ev) => {
      const clip = editorClip();
      const x = ev.clientX - box.left, y = ev.clientY - box.top;
      const ink = (clip.ink || []).filter((s) => !hits(s, x, y, box));
      const gone = new Set([...svg.querySelectorAll('text')].filter((t) => {
        const r = t.getBoundingClientRect();
        return ev.clientX >= r.left && ev.clientX <= r.right && ev.clientY >= r.top && ev.clientY <= r.bottom;
      }).map((t) => t.dataset.id));
      const texts = (clip.texts || []).filter((t) => !gone.has(t.id));
      if (ink.length === (clip.ink || []).length && texts.length === (clip.texts || []).length) return;
      change(ink, texts, !before);
      before = true; // one drag of the eraser is one undo step
    };
    const add = (ev) => {
      if (erasing) return eraseAt(ev);
      const p = at(ev), last = points[points.length - 1];
      if (ev.pointerType === 'pen' && ev.pressure) { pressure += ev.pressure; samples++; }
      if (last && Math.hypot((p[0] - last[0]) * box.width, (p[1] - last[1]) * box.height) < 1) return;
      points.push(p);
    };
    const width = () => round((hi ? 16 : 2.6) * (!hi && samples ? 0.4 + 1.2 * pressure / samples : 1) / box.width);
    const redraw = () => {
      if (erasing) return;
      stroke = { color: hi ? markColor : penColor, width: width(), points };
      const next = strokeEl(stroke, W, H);
      live ? live.replaceWith(next) : svg.append(next);
      live = next;
    };
    points = [];
    add(e);
    redraw();
    const onMove = (ev) => {
      const list = ev.getCoalescedEvents?.();
      (list?.length ? list : [ev]).forEach(add);
      redraw();
    };
    const done = (ev) => {
      svg.removeEventListener('pointermove', onMove);
      svg.removeEventListener('pointerup', done);
      svg.removeEventListener('pointercancel', done);
      if (erasing) return;
      if (ev.type === 'pointerup') add(ev);
      redraw();
      live.remove();
      change([...(editorClip()?.ink || []), stroke], editorClip()?.texts || []);
    };
    svg.addEventListener('pointermove', onMove);
    svg.addEventListener('pointerup', done);
    svg.addEventListener('pointercancel', done);
  });
}
function hits(s, x, y, box) {
  const reach = Math.max(7, s.width * box.width / 2 + 3);
  const p = s.points.map(([a, b]) => [a * box.width, b * box.height]);
  return p.some((a, i) => {
    const b = p[i + 1] || a;
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const t = clamp(((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy || 1), 0, 1);
    return Math.hypot(x - a[0] - t * dx, y - a[1] - t * dy) <= reach;
  });
}
// text tool: click to type, drag an existing box to move it
function textDown(e, at, box) {
  const { svg, W, H } = ed.sheet._;
  const hit = e.target.closest('text');
  const clip = editorClip();
  const start = at(e);
  if (!hit) {
    const id = 't' + crypto.randomUUID().slice(0, 8);
    const size = round(clamp(19 / box.width, 0.01, 0.2));
    return editText({ id, x: start[0], y: round(clamp(start[1] - size * W / H * 0.7, 0, 1)), text: '', color: penColor, size }, true);
  }
  const t = clip.texts.find((x) => x.id === hit.dataset.id);
  let moved = null;
  svg.setPointerCapture(e.pointerId);
  const onMove = (ev) => {
    const p = at(ev);
    if (!moved && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) < 5) return;
    moved = { ...t, x: round(clamp(t.x + p[0] - start[0], 0, 1)), y: round(clamp(t.y + p[1] - start[1], 0, 1)) };
    svg.querySelector(`text[data-id="${CSS.escape(t.id)}"]`)?.replaceWith(textEl(moved, W, H));
  };
  const done = (ev) => {
    svg.removeEventListener('pointermove', onMove);
    svg.removeEventListener('pointerup', done);
    svg.removeEventListener('pointercancel', done);
    ed.sheet._.key = null;
    if (moved && ev.type === 'pointerup') change(clip.ink || [], editorClip().texts.map((x) => (x.id === t.id ? moved : x)));
    else if (ev.type === 'pointerup') editText(t, false);
    else updateEditor();
  };
  svg.addEventListener('pointermove', onMove);
  svg.addEventListener('pointerup', done);
  svg.addEventListener('pointercancel', done);
}
// the textarea saves as you type, so nothing is lost on reload mid-sentence
function editText(t, isNew) {
  const area = h('textarea', { class: 'textedit', rows: '1', 'aria-label': 'Text on clip', spellcheck: 'false' });
  area.value = t.text;
  ed.textId = t.id;
  ed.textarea = area;
  ed.box = t;
  let recorded = false;
  const write = () => {
    const clip = editorClip();
    if (!clip) return;
    const others = (clip.texts || []).filter((x) => x.id !== t.id);
    ed.box = { ...t, text: area.value };
    const texts = area.value.trim() ? (isNew ? [...others, ed.box] : (clip.texts || []).map((x) => (x.id === t.id ? ed.box : x))) : others;
    if (isNew && !area.value.trim() && !recorded) return;
    if (!isNew && !recorded && area.value === t.text) return;
    if (!isNew && !(clip.texts || []).some((x) => x.id === t.id) && area.value.trim()) texts.push(ed.box);
    change(clip.ink || [], texts, !recorded);
    recorded = true;
  };
  area.addEventListener('input', () => { write(); placeTextarea(); });
  area.addEventListener('blur', () => { if (ed?.textarea === area) commitText(); });
  area.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); commitText(); }
  });
  $('#stage').append(area);
  placeTextarea();
  updateEditor();
  area.focus();
}
function placeTextarea() {
  const area = ed?.textarea;
  if (!area) return;
  const w = $('#stage').clientWidth;
  const t = ed.box;
  Object.assign(area.style, { left: t.x * 100 + '%', top: t.y * 100 + '%', fontSize: t.size * w + 'px', color: safeColor(t.color) });
  const lines = area.value.split('\n');
  area.rows = lines.length;
  area.cols = Math.max(2, ...lines.map((l) => l.length + 1));
}
function commitText() {
  const area = ed?.textarea;
  if (!area) return;
  ed.textarea = ed.textId = ed.box = null;
  area.remove();
  updateEditor();
}
$('#editor').addEventListener('close', () => {
  if (!ed) return;
  commitText();
  const op = ops.get('clip:' + ed.id);
  if (op && !op.tries) send(op);
  ed = null;
  $('#stage').replaceChildren();
});
$('#edClose').onclick = () => $('#editor').close();
$('#undo').onclick = undo;
$('#edCaption').oninput = () => { saveCaption(ed.id, $('#edCaption').value); const [, c] = findIn('clips', ed.id); const card = $(`.clip[data-id="${CSS.escape(ed.id)}"]`); if (card && c) updateClip(card, c); };
$('#edPage').onclick = () => {
  const [d, c] = findIn('clips', ed.id);
  $('#editor').close();
  openReader(d.id, c.page);
};
document.querySelectorAll('[data-tool].icon').forEach((b) => { b.onclick = () => setTool(b.dataset.tool); });

/* ---------- canvas: camera ---------- */
// The wall is a free canvas. World coordinates are unscaled px; cam maps them to #wall: screen = cam + world * k.
const GAP = 20, CARD_W = 326, MIN_W = 200, MAX_W = 900, PAD = 13; // PAD: .col padding + border
const KMIN = 0.08, KMAX = 2.5;
const RM = matchMedia('(prefers-reduced-motion: reduce)');
const wallEl = $('#wall'), world = $('#world'), ghost = $('#ghost');
let cam = null, camRaf = 0, camTimer;
try {
  const c = JSON.parse(store('pw.cam'));
  if (c && [c.x, c.y, c.k].every(Number.isFinite)) cam = { x: c.x, y: c.y, k: clamp(c.k, KMIN, KMAX) };
} catch { /* first visit */ }
function applyCam() {
  world.style.transform = `translate(${cam.x}px, ${cam.y}px) scale(${cam.k})`;
  setText($('#pct'), Math.round(cam.k * 100) + '%');
  markStuck();
  clearTimeout(camTimer);
  camTimer = setTimeout(() => store('pw.cam', JSON.stringify(cam)), 300);
}
function stopCam() { cancelAnimationFrame(camRaf); camRaf = 0; }
function flyTo(to) {
  stopCam();
  if (RM.matches) { cam = to; return applyCam(); }
  let last = performance.now();
  const step = (t) => {
    const f = 1 - Math.exp(-Math.max(0, t - last) / 70);
    last = t;
    cam = { x: cam.x + (to.x - cam.x) * f, y: cam.y + (to.y - cam.y) * f, k: cam.k + (to.k - cam.k) * f };
    const done = Math.abs(to.x - cam.x) < 0.4 && Math.abs(to.y - cam.y) < 0.4 && Math.abs(to.k - cam.k) < 0.0008;
    if (done) cam = to;
    applyCam();
    camRaf = done ? 0 : requestAnimationFrame(step);
  };
  camRaf = requestAnimationFrame(step);
}
function zoomed(sx, sy, k) {
  k = clamp(k, KMIN, KMAX);
  return { x: sx - (sx - cam.x) * (k / cam.k), y: sy - (sy - cam.y) * (k / cam.k), k };
}
const zoomCentre = (k) => cam && flyTo(zoomed(wallEl.clientWidth / 2, wallEl.clientHeight / 2, k));
function fitCam() {
  const rects = [...spots.values()];
  const W = wallEl.clientWidth, H = wallEl.clientHeight;
  if (!rects.length || !W) return cam;
  const x0 = Math.min(...rects.map((r) => r.x)), x1 = Math.max(...rects.map((r) => r.x + r.w));
  const y0 = Math.min(...rects.map((r) => r.y)), y1 = Math.max(...rects.map((r) => r.y + r.h));
  const k = clamp(Math.min((W - 48) / (x1 - x0), (H - 48) / (y1 - y0), 1), KMIN, KMAX);
  return { x: (W - (x1 - x0) * k) / 2 - x0 * k, y: (H - (y1 - y0) * k) / 2 - y0 * k, k };
}
// pan just enough to bring an element into view (its top left wins if it is larger than the view)
function reveal(el) {
  if (!el || !cam || !world.contains(el)) return;
  const r = el.getBoundingClientRect(), v = wallEl.getBoundingClientRect();
  revealRect(r, v);
}
function revealRect(r, v = wallEl.getBoundingClientRect()) {
  const m = 24;
  const shift = (a, b, va, vb) => (a < va + m || b - a > vb - va - 2 * m ? va + m - a : b > vb - m ? vb - m - b : 0);
  const dx = shift(r.left, r.right, v.left, v.right), dy = shift(r.top, r.bottom, v.top, v.bottom);
  if (dx || dy) flyTo({ x: cam.x + dx, y: cam.y + dy, k: cam.k });
}
const colOf = (id) => world._m?.get(id);

/* ---------- canvas: layout ---------- */
// doc.pos = {x, y, w} once a card was moved or resized, else null and the card takes its default place.
// Placed cards go top first; one that would touch a card above it slides down, and comes back when there is room.
const spots = new Map(); // id -> rect on screen now
let frozen = false;      // a card is in the hand: only the gesture moves things
const hits2 = (a, b) => a.x < b.x + b.w + GAP && b.x < a.x + a.w + GAP && a.y < b.y + b.h + GAP && b.y < a.y + a.h + GAP;
function slideDown(r, placed) {
  for (let hit; (hit = placed.find((p) => hits2(r, p)));) r.y = hit.y + hit.h + GAP;
  return r;
}
function setWidth(col, w) {
  if (col._w === w) return;
  col._w = w;
  col.style.width = w + 'px';
  col.style.setProperty('--col', w - 2 * PAD + 'px');
  col.style.setProperty('--fs', clamp(9 + w / 66, 11, 16) + 'px');
  col.querySelectorAll('textarea').forEach(grow);
}
function layout() {
  if (frozen) return;
  const cards = visibleDocs().map((d) => ({ d, col: colOf(d.id) })).filter((c) => c.col);
  cards.forEach(({ d, col }) => setWidth(col, d.pos?.w || CARD_W));
  const rect = ({ d, col }, x, y) => ({ id: d.id, x, y, w: col._w, h: col.offsetHeight });
  const placed = [];
  cards.filter((c) => c.d.pos).sort((a, b) => a.d.pos.y - b.d.pos.y || a.d.pos.x - b.d.pos.x)
    .forEach((c) => placed.push(slideDown(rect(c, c.d.pos.x, c.d.pos.y), placed)));
  // the rest: rows, to the right of whatever has been placed by hand
  const rest = cards.filter((c) => !c.d.pos);
  const x0 = placed.length ? Math.max(...placed.map((r) => r.x + r.w)) + GAP : 0;
  const perRow = Math.max(6, Math.ceil(Math.sqrt(rest.length * 4.5)));
  let x = x0, y = placed.length ? Math.min(...placed.map((r) => r.y)) : 0, low = y;
  rest.forEach((c, i) => {
    if (i && i % perRow === 0) { x = x0; y = low + GAP; }
    const r = rect(c, x, y);
    placed.push(r);
    x += r.w + GAP;
    low = Math.max(low, r.y + r.h);
  });
  spots.clear();
  placed.forEach((r) => { spots.set(r.id, r); putAt(colOf(r.id), r.x, r.y); });
  if (!placed.length) return;
  if (!cam) { cam = fitCam(); }
  applyCam();
  if (!world.classList.contains('live')) requestAnimationFrame(() => world.classList.add('live')); // no fly-in on load
}
function putAt(col, x, y) { col.style.transform = `translate(${x}px, ${y}px)`; }
// nearest free spot: the best one always lines up with where it was dropped or with an edge of another card
function nearestFree(r, others) {
  if (!others.some((o) => hits2(r, o))) return r;
  const xs = [r.x], ys = [r.y];
  for (const o of others) {
    xs.push(o.x - r.w - GAP, o.x + o.w + GAP);
    ys.push(o.y - r.h - GAP, o.y + o.h + GAP);
  }
  const all = [];
  for (const x of xs) for (const y of ys) all.push({ ...r, x, y, far: Math.hypot(x - r.x, y - r.y) });
  all.sort((a, b) => a.far - b.far);
  return all.find((c) => !others.some((o) => hits2(c, o)));
}
function setPos(id, pos) {
  const d = findDoc(id);
  if (!d || JSON.stringify(d.pos || null) === JSON.stringify(pos)) return;
  d.pos = pos;
  put('doc:' + id, 'PATCH', '/api/doc/' + id, { pos }, 0);
}
const posOf = (r) => ({ x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.w) });
// the first move by hand keeps every other card where it is
function pinAll() { for (const d of visibleDocs()) if (!d.pos && spots.has(d.id)) setPos(d.id, posOf(spots.get(d.id))); }
const othersOf = (id) => [...spots.values()].filter((r) => r.id !== id);
function place(id, r) {
  const spot = nearestFree(r, othersOf(id));
  pinAll();
  setPos(id, posOf(spot));
  layout();
}
// a card made wider pushes the ones on its right along, and they push theirs
function widened(id, w, from) {
  const me = { ...from.get(id), w }, moved = [me];
  me.h = colOf(id).offsetHeight;
  const start = from.get(id);
  const right = [...from.values()].filter((r) => r.x >= start.x + start.w).sort((a, b) => a.x - b.x);
  for (const o of right) {
    const r = { ...o };
    let hit;
    while ((hit = moved.find((p) => r.y < p.y + p.h0 + GAP && p.y < r.y + r.h + GAP && r.x < p.x + p.w + GAP && p.x < r.x + r.w + GAP))) r.x = hit.x + hit.w + GAP;
    if (r.x !== o.x) moved.push({ ...r, h0: r.h });
  }
  return moved;
}
function resizeTo(id, w, from, before) {
  w = Math.round(clamp(w, MIN_W, MAX_W));
  setWidth(colOf(id), w);
  const start = new Map([...from].map(([k, r]) => [k, { ...r, h0: r.h }]));
  const moved = new Map(widened(id, w, start).map((r) => [r.id, r]));
  for (const d of visibleDocs()) if (from.has(d.id)) d.pos = moved.has(d.id) ? posOf(moved.get(d.id)) : before.get(d.id) || posOf(from.get(d.id));
  layout();
}
function commitAll(before) {
  for (const d of visibleDocs()) {
    const pos = d.pos;
    d.pos = before.get(d.id) || null;
    setPos(d.id, pos);
  }
}
const snapshot = () => new Map([...spots].map(([k, r]) => [k, { ...r }]));
const positions = () => new Map(visibleDocs().map((d) => [d.id, d.pos || null]));
function arrange() {
  const before = positions();
  if (![...before.values()].some(Boolean)) return flyTo(fitCam());
  before.forEach((_, id) => setPos(id, null));
  layout();
  flyTo(fitCam());
  const el = toast('Layout reset', () => { before.forEach((pos, id) => setPos(id, pos)); layout(); flyTo(fitCam()); });
  setTimeout(() => el.remove(), 7000);
}
// once a cover is above the view, a small header at the top of the card says which one it is
function markStuck() {
  const top = -cam.y / cam.k;
  for (const [id, r] of spots) {
    const col = colOf(id);
    if (!col) continue;
    const at = top - r.y, stuck = at > col._.cover.offsetHeight - 40 && at < r.h - 60;
    col.classList.toggle('stuck', stuck);
    if (stuck) col._.head.style.transform = `translateY(${at}px)`;
  }
}

/* ---------- canvas: gestures ---------- */
let gesture = null;
let lastPointer = 0;
function startGesture(e, g) {
  gesture = { ...g, pid: e.pointerId, sx: e.clientX, sy: e.clientY, moved: false };
  stopCam();
}
wallEl.addEventListener('pointerdown', (e) => {
  lastPointer = performance.now();
  if (gesture || !cam) return;
  const col = e.target.closest('.col');
  if (e.button === 1 || (e.button === 0 && !col)) {
    if (e.button === 1) e.preventDefault();
    startGesture(e, { type: 'pan', x: cam.x, y: cam.y, trail: [[e.timeStamp, e.clientX, e.clientY]] });
    return;
  }
  if (e.button !== 0) return;
  const id = col.dataset.id, r = spots.get(id);
  if (!r) return;
  if (e.target.closest('.grip')) { e.preventDefault(); startGesture(e, { type: 'size', id, col, from: snapshot(), before: positions(), w: r.w }); }
  // the cover, the small header and the card's own margins are the handle; text stays selectable
  else if (e.target.closest('.paper, .headbar') || e.target.matches('.col, .cover, .addrow, .clips, .drafts')) startGesture(e, { type: 'move', id, col, r: { ...r } });
});
addEventListener('pointermove', (e) => {
  const g = gesture;
  if (!g || e.pointerId !== g.pid) return;
  const dx = e.clientX - g.sx, dy = e.clientY - g.sy;
  if (!g.moved) {
    if (Math.hypot(dx, dy) < 4) return;
    g.moved = true;
    dragId = g.id || 'pan';
    try { wallEl.setPointerCapture(g.pid); } catch { /* already released */ }
    wallEl.classList.add(g.type === 'size' ? 'sizing' : 'grabbing');
    g.col?.classList.add(g.type === 'size' ? 'sized' : 'dragging');
    if (g.type === 'move') frozen = true;
  }
  if (g.type === 'pan') {
    cam = { x: g.x + dx, y: g.y + dy, k: cam.k };
    g.trail.push([e.timeStamp, e.clientX, e.clientY]);
    if (g.trail.length > 8) g.trail.shift();
    applyCam();
  } else if (g.type === 'size') resizeTo(g.id, g.w + dx / cam.k, g.from, g.before);
  else {
    g.at = { ...g.r, x: g.r.x + dx / cam.k, y: g.r.y + dy / cam.k };
    putAt(g.col, g.at.x, g.at.y);
    const spot = nearestFree(g.at, othersOf(g.id));
    ghost.hidden = spot === g.at;
    Object.assign(ghost.style, { transform: `translate(${spot.x}px, ${spot.y}px)`, width: spot.w + 'px', height: spot.h + 'px' });
  }
});
function endGesture(e) {
  const g = gesture;
  if (!g || (e && e.pointerId !== g.pid)) return;
  gesture = null;
  if (!g.moved) return;
  dragId = null;
  frozen = false;
  ghost.hidden = true;
  wallEl.classList.remove('grabbing', 'sizing');
  g.col?.classList.remove('dragging', 'sized');
  // the click that ends a drag must not open the reader
  const eat = (ev) => { ev.stopPropagation(); ev.preventDefault(); };
  addEventListener('click', eat, { capture: true, once: true });
  setTimeout(() => removeEventListener('click', eat, { capture: true }), 0);
  const ok = e?.type === 'pointerup';
  if (g.type === 'move') { if (ok) place(g.id, g.at); else layout(); }
  if (g.type === 'size') {
    if (ok) commitAll(g.before);
    else for (const d of visibleDocs()) if (g.before.has(d.id)) d.pos = g.before.get(d.id);
    layout();
  }
  if (g.type === 'pan' && ok && !RM.matches) {
    const last = g.trail.at(-1), first = g.trail.find((p) => last[0] - p[0] <= 90), dt = last[0] - first[0];
    if (dt > 8 && e.timeStamp - last[0] < 60) flyTo({ x: cam.x + ((last[1] - first[1]) / dt) * 110, y: cam.y + ((last[2] - first[2]) / dt) * 110, k: cam.k });
  }
}
addEventListener('pointerup', endGesture);
addEventListener('pointercancel', endGesture);
wallEl.addEventListener('wheel', (e) => {
  e.preventDefault();
  if (!cam) return;
  stopCam();
  const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? innerHeight : 1;
  cam = e.ctrlKey || e.metaKey
    ? zoomed(e.clientX - wallEl.getBoundingClientRect().left, e.clientY - wallEl.getBoundingClientRect().top, cam.k * Math.exp(-clamp(e.deltaY * unit, -60, 60) * 0.0085))
    : { x: cam.x - e.deltaX * unit, y: cam.y - e.deltaY * unit, k: cam.k };
  applyCam();
}, { passive: false });
let pinchK = 1; // Safari
wallEl.addEventListener('gesturestart', (e) => { e.preventDefault(); pinchK = cam?.k || 1; });
wallEl.addEventListener('gesturechange', (e) => {
  e.preventDefault();
  const v = wallEl.getBoundingClientRect();
  if (cam) { cam = zoomed(e.clientX - v.left, e.clientY - v.top, pinchK * e.scale); applyCam(); }
});
// keyboard focus and typing stay in view; a mouse press must not move what is under it
world.addEventListener('focusin', (e) => { if (performance.now() - lastPointer > 500) reveal(e.target); });
world.addEventListener('input', (e) => requestAnimationFrame(() => {
  const v = wallEl.getBoundingClientRect(), r = e.target.getBoundingClientRect();
  if (r.bottom > v.bottom - 8 && r.height < v.height) reveal(e.target);
}));
function nudge(id, key, wide) {
  const r = spots.get(id);
  if (!r) return;
  if (wide) {
    if (key !== 'ArrowLeft' && key !== 'ArrowRight') return;
    const before = positions();
    resizeTo(id, r.w + (key === 'ArrowRight' ? 40 : -40), snapshot(), before);
    commitAll(before);
  } else {
    const [dx, dy] = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[key];
    const others = othersOf(id), at = { ...r };
    do { at.x += dx * GAP; at.y += dy * GAP; } while (others.some((o) => hits2(at, o))); // step over a neighbour
    place(id, at);
  }
  const v = wallEl.getBoundingClientRect(), n = spots.get(id); // the card may still be gliding: use where it will be
  const left = v.left + cam.x + n.x * cam.k, top = v.top + cam.y + n.y * cam.k;
  revealRect({ left, top, right: left + n.w * cam.k, bottom: top + colOf(id)._.cover.offsetHeight * cam.k }, v);
}
const cardSizes = new ResizeObserver(() => layout()); // notes, points and clips change a card's height
$('#pct').onclick = () => zoomCentre(1);
$('#fit').onclick = () => { if (spots.size) flyTo(fitCam()); };
$('#arrange').onclick = arrange;

/* ---------- sources ---------- */
function popover(open) {
  $('#sources').hidden = !open;
  $('#addBtn').setAttribute('aria-expanded', open);
  if (open) $('#path').focus();
}
function renderSources() {
  const list = $('#sourceList');
  const key = JSON.stringify(wall.sources);
  if (list.dataset.key === key) return;
  list.dataset.key = key;
  list.replaceChildren(...wall.sources.map((s) => h('li', {},
    icon(!s.ok ? 'warn' : s.kind === 'folder' ? 'folderPlus' : 'file'),
    h('span', { class: 'p' + (s.ok ? '' : ' bad'), text: s.path }),
    iconBtn('x', 'Stop watching (notes are kept)', () => sourceRequest('DELETE', s.path), 'small'))));
}
async function sourceRequest(method, path) {
  const err = $('#addError');
  err.hidden = true;
  try {
    await api(method, '/api/sources', { path });
    seq++;
    if (method === 'POST') $('#path').value = '';
    await load();
  } catch (e) {
    err.textContent = e.message;
    err.hidden = false;
  }
}
$('#addForm').onsubmit = (e) => { e.preventDefault(); const p = $('#path').value.trim(); if (p) sourceRequest('POST', p); };
$('#addBtn').onclick = () => popover($('#sources').hidden);
$('#empty').onclick = () => popover(true);
$('#showHidden').onclick = () => { showHidden = !showHidden; $('#showHidden').setAttribute('aria-pressed', showHidden); render(); };
$('#readerClose').onclick = closeReader;

/* ---------- the workspace as one file ---------- */
async function busyWith(btn, work) {
  if (btn.disabled) return;
  btn.disabled = true;
  btn.classList.add('busy');
  try { await work(); } catch (e) { toast(e.message, null, true); }
  btn.disabled = false;
  btn.classList.remove('busy');
}
async function settleSaves() { // what is still being typed belongs in the file, and must not be saved over a restore
  document.activeElement.blur();
  for (const d of [...pendingDeletes]) d.commit();
  for (let i = 0; i < 100 && [...ops.values()].some((o) => !o.dead); i++) {
    ops.forEach((o) => send(o));
    await new Promise((r) => setTimeout(r, 100));
  }
  if ([...ops.values()].some((o) => !o.dead)) throw new Error('Your last changes are not saved yet. Try again in a moment.');
}
$('#download').onclick = () => busyWith($('#download'), async () => {
  await settleSaves();
  const { url } = await api('POST', '/api/export', {});
  h('a', { href: url, download: '' }).click();
});
const restoreFrom = (file) => busyWith($('#upload'), async () => {
  await settleSaves();
  const fresh = !wall.docs.length;
  const r = await fetch('/api/import', { method: 'POST', headers: { 'Content-Type': 'application/zip' }, body: file })
    .catch(() => { throw new Error('The workspace could not be sent. Is Paper Wall still running?'); });
  const n = await r.json();
  if (!r.ok) throw new Error(n.error);
  seq++;
  await load();
  if (spots.size && (fresh || n.added)) flyTo(fitCam());
  toast(`Workspace restored: ${n.files} ${n.files === 1 ? 'file' : 'files'}`);
});
$('#upload').onclick = () => $('#zip').click();
$('#zip').onchange = () => { const f = $('#zip').files[0]; $('#zip').value = ''; if (f) restoreFrom(f); };
addEventListener('dragover', (e) => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); });
addEventListener('drop', (e) => {
  if (!e.dataTransfer.types.includes('Files')) return;
  e.preventDefault(); // never let the browser leave the wall for a dropped file
  const f = e.dataTransfer.files[0];
  if (f && /\.zip$/i.test(f.name)) restoreFrom(f);
  else toast('Drop a downloaded workspace here. Add other files by their folder.');
});

/* ---------- search ---------- */
let searchTimer, searchSeq = 0, selected = 0;
const results = $('#results');
function choose(i) {
  const items = results.querySelectorAll('button');
  if (!items.length) return;
  selected = (i + items.length) % items.length;
  items.forEach((b, k) => b.classList.toggle('on', k === selected));
  items[selected].scrollIntoView({ block: 'nearest' });
}
async function search() {
  const q = $('#q').value.trim();
  const mine = ++searchSeq;
  if (!q) { results.hidden = true; return; }
  let found, error;
  try { found = await api('GET', '/api/search?q=' + encodeURIComponent(q)); } catch (e) { error = e.message; }
  if (mine !== searchSeq) return;
  results.replaceChildren();
  results.hidden = false;
  if (error || !found.length) {
    results.append(h('li', { class: 'none', text: error || 'No matches' }));
    return;
  }
  for (const r of found) {
    const d = findDoc(r.doc);
    results.append(h('li', {}, h('button', { type: 'button', onclick: () => { results.hidden = true; openReader(r.doc, r.page); } },
      h('small', {}, h('span', { class: 'chip', text: 'p' + r.page }), h('span', { text: d ? d.title : r.doc })),
      h('span', { text: r.snippet }))));
  }
  choose(0);
}
$('#q').addEventListener('input', () => { clearTimeout(searchTimer); searchSeq++; results.replaceChildren(); searchTimer = setTimeout(search, 200); });
$('#q').addEventListener('focus', () => { if ($('#q').value.trim()) results.hidden = !results.childElementCount; });
$('#q').addEventListener('keydown', (e) => {
  if (e.key === 'ArrowDown') { e.preventDefault(); choose(selected + 1); }
  if (e.key === 'ArrowUp') { e.preventDefault(); choose(selected - 1); }
  if (e.key === 'Enter') { e.preventDefault(); results.querySelectorAll('button')[selected]?.click(); }
});
document.addEventListener('pointerdown', (e) => {
  if (!e.target.closest('#search')) results.hidden = true;
  if (!e.target.closest('#sources, #addBtn, #empty')) popover(false);
});

/* ---------- keys ---------- */
document.addEventListener('keydown', (e) => {
  const typing = e.target.matches('input:not([type=range]), textarea');
  if ($('#editor').open) {
    if (typing) return;
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z' && !e.shiftKey) { e.preventDefault(); undo(); }
    else if (!e.metaKey && !e.ctrlKey) {
      const t = { p: 'pen', h: 'hi', t: 'text', e: 'erase' }[e.key.toLowerCase()];
      if (t) { e.preventDefault(); setTool(t); }
    }
    return;
  }
  if (e.key === 'Escape') {
    if (gesture?.moved) endGesture({ pointerId: gesture.pid, type: 'pointercancel' });
    else if (!results.hidden) { results.hidden = true; e.preventDefault(); }
    else if (!$('#sources').hidden) popover(false);
    else if (reader) closeReader();
    else if (typing) e.target.blur();
  } else if (e.key === '/' && !typing) { e.preventDefault(); $('#q').focus(); }
  else if (!typing && !e.metaKey && !e.ctrlKey && !e.altKey && cam) {
    if (e.key === '+' || e.key === '=') zoomCentre(cam.k * 1.25);
    else if (e.key === '-') zoomCentre(cam.k / 1.25);
    else if (e.key === '0') zoomCentre(1);
    else if (e.key === '!') flyTo(fitCam());
  }
});
document.addEventListener('focusout', () => setTimeout(render, 0)); // let a skipped server update through

/* ---------- start ---------- */
document.querySelectorAll('[data-icon]').forEach((el) => el.prepend(icon(el.dataset.icon)));
restore();
showSave();
(async function tick() {
  await poll();
  setTimeout(tick, 2000);
})();
