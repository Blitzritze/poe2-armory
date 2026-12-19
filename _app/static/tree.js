'use strict';
// Passive tree: official tree from GGG (data and graphics from poe2-skilltree-export, only cached locally).
// Ist (current) = actually allocated, Ziel (target) = according to the guide. Editing as in the game: a click allocates the path,
// a click on an allocated node takes it back (and everything that is not connected any more).

const TREE = {
  K: null, pos: new Map(), visible: [], kanten: [], nb: new Map(), grid: new Map(),
  start: null, ascStart: null, asz: null, klasse: null, bgFrame: null,
  stand: null, info: null, img: {}, fr: {}, bereit: false, loading: false,
  view: { cx: 0, cy: 0, z: 0.12 }, mode: 'comparison', edit: null, art: 'haupt',
  suche: '', treffer: new Set(), hover: null, vorschau: [], marked: null,
  undo: [], saveTimer: null, saving: false, pasted: null, meldung: '', targetChoice: null,
};
const GRID = 400;
const SPRITE_NAMES = ['skills', 'skills-disabled', 'frame'];
const COLOUR = { haupt: '#e8c56b', set1: '#ef7560', set2: '#5fd18c', ziel: '#5aaaff', extra: '#ff9a3c' };
const KIND_NAME = { haupt: L('Hauptpunkt'), set1: L('Waffenset 1'), set2: L('Waffenset 2') };
const ATTR_NAME = { str: L('Stärke'), dex: L('Geschick'), int: L('Intelligenz') };

const cv = $('#tree-canvas');
const ctx = cv.getContext('2d');

// ---------- Loading ----------
async function loadTree() {
  if (TREE.loading) return;
  TREE.loading = true;
  try {
    let a = await api(treePath());
    TREE.stand = a.stand; TREE.info = a;
    if (!TREE.K) {
      $('#tree-loading').textContent = a.daten ? L('Lade Passivbaum …') : L('Lade die offiziellen Baumdaten von GGG (einmalig, ca. 7 MB) …');
      $('#tree-loading').hidden = false;
      const d = await loadJson('/api/baum/daten');
      if (!a.klasse) { a = await api(treePath()); TREE.stand = a.stand; TREE.info = a; }
      prepare(d, a);
      await Promise.all(SPRITE_NAMES.concat(['background-' + TREE.klasse.toLowerCase()]).map(loadSprite));
      $('#tree-loading').hidden = true;
      TREE.bereit = true;
      fitView();
    }
    renderTreePage();
    draw();
  } catch (e) {
    $('#tree-loading').hidden = false;
    $('#tree-loading').textContent = L('Passivbaum nicht verfügbar: ') + e.message;
  } finally { TREE.loading = false; }
}

async function loadSprite(n) {
  const [meta, image] = await Promise.all([
    loadJson('/api/baum/datei?name=' + n + '.json'),
    new Promise((ok, failed) => { const i = new Image(); i.onload = () => ok(i); i.onerror = failed; i.src = '/api/baum/datei?name=' + n + '.webp'; }),
  ]);
  TREE.img[n] = image;
  for (const [k, v] of Object.entries(meta.frames)) TREE.fr[k] = { ...v.frame, bild: n };
}

function prepare(d, info) {
  TREE.K = d.knoten;
  TREE.klasse = info.klasse || 'Druid';
  TREE.start = info.start;
  TREE.asz = info.aszendenz;
  TREE.ascStart = TREE.asz ? TREE.asz.start : null;
  const className = d.klassen.find(c => c.name === TREE.klasse);
  const ai = className && TREE.asz ? className.aszendenzen.findIndex(a => a.id === TREE.asz.id) : -1;
  TREE.bgFrame = `class${TREE.klasse}:Class${ai + 1}`;
  // Your own ascendancy goes to the centre (as in the class image of the game), the others are hidden
  let ox = 0, oy = 0;
  if (TREE.asz) {
    const xs = [], ys = [];
    for (const k in TREE.K) if (TREE.K[k].a === TREE.asz.id) { xs.push(TREE.K[k].x); ys.push(TREE.K[k].y); }
    ox = -(Math.min(...xs) + Math.max(...xs)) / 2; oy = -(Math.min(...ys) + Math.max(...ys)) / 2;
  }
  TREE.visible = [];
  for (const k in TREE.K) {
    const n = TREE.K[k];
    if (n.a && (!TREE.asz || n.a !== TREE.asz.id)) continue;
    const p = n.a ? [n.x + ox, n.y + oy] : [n.x, n.y];
    TREE.pos.set(k, p);
    TREE.visible.push(k);
    const g = Math.floor(p[0] / GRID) + ',' + Math.floor(p[1] / GRID);
    if (!TREE.grid.has(g)) TREE.grid.set(g, []);
    TREE.grid.get(g).push(k);
  }
  for (const e of d.kanten) {
    if (!TREE.pos.has(e[0]) || !TREE.pos.has(e[1])) continue;
    const n0 = TREE.K[e[0]], n1 = TREE.K[e[1]];
    const centre = e.length > 2 ? (n0.a ? [e[2] + ox, e[3] + oy] : [e[2], e[3]]) : null;
    TREE.kanten.push({ a: e[0], b: e[1], m: centre });
    if (n0.t === 'start' && e[0] !== TREE.start) continue;
    if (n1.t === 'start' && e[1] !== TREE.start) continue;
    if (!TREE.nb.has(e[0])) TREE.nb.set(e[0], []);
    if (!TREE.nb.has(e[1])) TREE.nb.set(e[1], []);
    TREE.nb.get(e[0]).push(e[1]); TREE.nb.get(e[1]).push(e[0]);
  }
}

// ---------- State ----------
// Target: per act (1–6), final tree or your own (“e-…”); without a choice the active target of your act
const treePath = () => '/api/baum' + (TREE.targetChoice ? '?ziel=' + TREE.targetChoice : '');
const targetKey = () => TREE.targetChoice || TREE.info?.ziel_key || 'ende';
function targetTree(k) {
  if (!TREE.stand) return { knoten: {}, attribute: {} };
  if (k === 'ende') return TREE.stand.ziel;
  TREE.stand.ziele = TREE.stand.ziele || {};
  return TREE.stand.ziele[k] || (TREE.stand.ziele[k] = { knoten: {}, attribute: {} });
}
const treeOf = kind => kind === 'ziel' ? targetTree(targetKey()) : (TREE.stand?.ist || { knoten: {}, attribute: {} });
function setTree(kind, b, k = targetKey()) {
  if (kind === 'ist') TREE.stand.ist = b; else if (k === 'ende') TREE.stand.ziel = b; else TREE.stand.ziele[k] = b;
}
const activeTree = () => TREE.mode === 'ziel' ? 'ziel' : 'ist';
const isAllocated = (kind, k) => k === TREE.start || k === TREE.ascStart || !!treeOf(kind).knoten[k];

function pathTo(kind, target) {
  // shortest path from the allocated tree (or the start) to the node, via nodes that are not allocated
  const kn = treeOf(kind).knoten;
  const isAsc = !!TREE.K[target].a;
  const sources = Object.keys(kn).filter(k => !!TREE.K[k].a === isAsc).concat(isAsc ? [TREE.ascStart] : [TREE.start]);
  const previous = new Map(sources.map(q => [q, null]));
  const queue = [...sources];
  while (queue.length) {
    const x = queue.shift();
    if (x === target) break;
    for (const y of TREE.nb.get(x) || []) {
      if (previous.has(y) || TREE.K[y].t === 'start' || TREE.K[y].t === 'asz-start') continue;
      previous.set(y, x); queue.push(y);
    }
  }
  if (!previous.has(target)) return [];
  const path = [];
  for (let x = target; x !== null && !(x in kn) && x !== TREE.start && x !== TREE.ascStart; x = previous.get(x)) path.push(x);
  return path.reverse();
}

function connected(kn) {
  const ok = new Set();
  for (const s of [TREE.start, TREE.ascStart]) {
    if (!s) continue;
    const q = [s];
    while (q.length) {
      const x = q.shift();
      for (const y of TREE.nb.get(x) || []) if (kn[y] && !ok.has(y)) { ok.add(y); q.push(y); }
    }
  }
  return ok;
}

function rememberUndo(kind) {
  const b = treeOf(kind);
  TREE.undo.push({ art: kind, ziel: targetKey(), knoten: { ...b.knoten }, attribute: { ...b.attribute } });
  if (TREE.undo.length > 50) TREE.undo.shift();
  $('#tree-undo').disabled = false;
}

function changeTree(kind, fn) {
  rememberUndo(kind);
  const b = treeOf(kind);
  fn(b);
  setTree(kind, b);
  saveSoon(kind, targetKey());
  renderTreePage(); draw();
}

function allocate(kind, k) {
  const path = pathTo(kind, k);
  if (!path.length) return;
  changeTree(kind, b => { for (const x of path) b.knoten[x] = TREE.K[x].a ? 'haupt' : TREE.art; });
}

function removeNode(kind, k) {
  changeTree(kind, b => {
    delete b.knoten[k];
    const ok = connected(b.knoten);
    for (const x of Object.keys(b.knoten)) if (!ok.has(x)) delete b.knoten[x];
    for (const x of Object.keys(b.attribute)) if (!b.knoten[x]) delete b.attribute[x];
  });
}

function saveSoon(kind, k) {
  clearTimeout(TREE.saveTimer);
  TREE.saveTimer = setTimeout(() => save(kind, k), 700);
}
async function save(kind, k) {
  TREE.saveTimer = null; TREE.saving = true;
  try {
    const b = kind === 'ziel' ? targetTree(k) : TREE.stand.ist;
    let a = await api('/api/baum', { art: kind, knoten: b.knoten, attribute: b.attribute, ziel: kind === 'ziel' ? k : undefined });
    if (TREE.targetChoice && a.ziel_key !== TREE.targetChoice) a = await api(treePath());
    if (!TREE.saveTimer) { TREE.stand = a.stand; TREE.info = a; renderTreePage(); draw(); }
  } catch (e) { TREE.meldung = L('Speichern fehlgeschlagen: ') + e.message; renderTreePage(); }
  finally { TREE.saving = false; }
}

$('#tree-undo').addEventListener('click', () => {
  const u = TREE.undo.pop();
  if (!u) return;
  const old = u.art === 'ziel' ? targetTree(u.ziel) : TREE.stand.ist;
  setTree(u.art, { ...old, knoten: u.knoten, attribute: u.attribute }, u.ziel);
  saveSoon(u.art, u.ziel);
  $('#tree-undo').disabled = !TREE.undo.length;
  renderTreePage(); draw();
});

// ---------- View ----------
function size() {
  const r = cv.getBoundingClientRect(), dpr = devicePixelRatio || 1;
  const w = Math.max(1, Math.round(r.width * dpr)), h = Math.max(1, Math.round(r.height * dpr));
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  return { w: r.width, h: r.height, dpr };
}
const toView = (x, y, g) => [(x - TREE.view.cx) * TREE.view.z + g.w / 2, (y - TREE.view.cy) * TREE.view.z + g.h / 2];
const toTree = (sx, sy, g) => [(sx - g.w / 2) / TREE.view.z + TREE.view.cx, (sy - g.h / 2) / TREE.view.z + TREE.view.cy];

function fitView(ids) {
  const ids_ = ids || [...Object.keys(treeOf('ist').knoten), ...Object.keys(treeOf('ziel').knoten), TREE.start].filter(k => TREE.pos.has(k) && !TREE.K[k].a);
  if (!ids_.length) return;
  const xs = ids_.map(k => TREE.pos.get(k)[0]), ys = ids_.map(k => TREE.pos.get(k)[1]);
  const g = size();
  const x0 = Math.min(...xs, 0), x1 = Math.max(...xs, 0), y0 = Math.min(...ys, 0), y1 = Math.max(...ys, 0);
  TREE.view.cx = (x0 + x1) / 2; TREE.view.cy = (y0 + y1) / 2;
  TREE.view.z = Math.min(0.45, Math.max(0.02, Math.min(g.w / (x1 - x0 + 1600), g.h / (y1 - y0 + 1600))));
}
function centreOn(k) {
  const p = TREE.pos.get(k); if (!p) return;
  TREE.view.cx = p[0]; TREE.view.cy = p[1]; TREE.view.z = Math.max(TREE.view.z, 0.16); draw();
}

// ---------- Drawing ----------
const RADIUS = { normal: 51, attribut: 51, notable: 76, jewel: 76, keystone: 109, start: 70, 'asz-start': 45 };
function radius(k) { const n = TREE.K[k]; return n.a ? (n.t === 'notable' ? 103 : n.t === 'asz-start' ? 45 : 80) : RADIUS[n.t] || 51; }

function frame(k, on, available) {
  const n = TREE.K[k], s = on ? 'Allocated' : available ? 'CanAllocate' : 'Unallocated';
  if (n.t === 'asz-start') return 'frame:AscendancyStartNode';
  if (n.a) return `frame:AscendancyFrame${n.t === 'notable' ? 'Notable' : 'Normal'}${s}`;
  if (n.t === 'notable') return `frame:NotableFrame${s}`;
  if (n.t === 'keystone') return `frame:KeystoneFrame${s}`;
  if (n.t === 'jewel') return `frame:JewelFrame${s}`;
  return on ? 'frame:PSSkillFrameActive' : available ? 'frame:PSSkillFrameHighlighted' : 'frame:PSSkillFrame';
}
function symbol(k, on) {
  const n = TREE.K[k], kind = n.t === 'keystone' ? 'keystone' : n.t === 'notable' ? 'notable' : 'normal';
  const state = on ? 'Active' : 'Inactive';
  for (const a of [kind, 'notable', 'normal', 'keystone']) {
    const f = TREE.fr[`${a}${state}:${n.i}`];
    if (f) return f;
  }
  return null;
}
function sprite(f, x, y, d) {
  if (!f) return false;
  ctx.drawImage(TREE.img[f.bild], f.x, f.y, f.w, f.h, x - d / 2, y - d / 2, d, d);
  return true;
}
function edgePath(e, g) {
  const [ax, ay] = TREE.pos.get(e.a), [bx, by] = TREE.pos.get(e.b);
  const [sx, sy] = toView(ax, ay, g);
  if (!e.m) { const [tx, ty] = toView(bx, by, g); ctx.moveTo(sx, sy); ctx.lineTo(tx, ty); return; }
  const [cx, cy] = e.m, r = Math.hypot(ax - cx, ay - cy);
  const w1 = Math.atan2(ay - cy, ax - cx), w2 = Math.atan2(by - cy, bx - cx);
  let dw = w2 - w1; while (dw > Math.PI) dw -= 2 * Math.PI; while (dw < -Math.PI) dw += 2 * Math.PI;
  const [mx, my] = toView(cx, cy, g);
  ctx.moveTo(sx, sy); ctx.arc(mx, my, r * TREE.view.z, w1, w1 + dw, dw < 0);
}

function draw() {
  if (!TREE.bereit) return;
  cancelAnimationFrame(draw.f);
  draw.f = requestAnimationFrame(drawNow);
}
function drawNow() {
  const g = size(), z = TREE.view.z;
  ctx.setTransform(g.dpr, 0, 0, g.dpr, 0, 0);
  ctx.clearRect(0, 0, g.w, g.h);
  const [bx0, by0] = toTree(-150, -150, g), [bx1, by1] = toTree(g.w + 150, g.h + 150, g);
  const inView = k => { const p = TREE.pos.get(k); return p[0] > bx0 && p[0] < bx1 && p[1] > by0 && p[1] < by1; };

  // image of the class in the centre
  const bg = TREE.fr[TREE.bgFrame];
  if (bg) { const [mx, my] = toView(0, 0, g); ctx.globalAlpha = 0.85; sprite(bg, mx, my, 3000 * z); ctx.globalAlpha = 1; }

  const comparison = TREE.mode === 'comparison', main = activeTree();
  const mainNodes = treeOf(main).knoten, targetNodes = treeOf('ziel').knoten, currentNodes = treeOf('ist').knoten;
  const on = k => k === TREE.start || k === TREE.ascStart || !!mainNodes[k];
  const targetHas = k => k === TREE.start || k === TREE.ascStart || !!targetNodes[k];
  const targetEmpty = !Object.keys(targetNodes).length;

  // edges, grouped by style
  const groups = { basis: [], haupt: [], set1: [], set2: [], ziel: [], vorschau: [] };
  const preview = new Set(TREE.vorschau);
  for (const e of TREE.kanten) {
    if (!inView(e.a) && !inView(e.b)) continue;
    if (on(e.a) && on(e.b)) {
      const kind = mainNodes[e.a] && mainNodes[e.a] !== 'haupt' ? mainNodes[e.a] : mainNodes[e.b] && mainNodes[e.b] !== 'haupt' ? mainNodes[e.b] : 'haupt';
      groups[kind].push(e);
    } else if ((preview.has(e.a) || on(e.a)) && (preview.has(e.b) || on(e.b)) && (preview.has(e.a) || preview.has(e.b))) groups.vorschau.push(e);
    else if (comparison && targetHas(e.a) && targetHas(e.b)) groups.ziel.push(e);
    else groups.basis.push(e);
  }
  const stroke = (list, colour, width, dashed) => {
    if (!list.length) return;
    ctx.beginPath(); for (const e of list) edgePath(e, g);
    ctx.strokeStyle = colour; ctx.lineWidth = width; ctx.setLineDash(dashed || []); ctx.stroke();
  };
  ctx.lineCap = 'round';
  stroke(groups.basis, 'rgba(126,108,78,0.55)', Math.max(0.8, 11 * z));
  stroke(groups.ziel, COLOUR.ziel, Math.max(1.4, 16 * z), [Math.max(4, 60 * z), Math.max(3, 40 * z)]);
  stroke(groups.vorschau, 'rgba(255,255,255,0.75)', Math.max(1.6, 18 * z), [Math.max(3, 30 * z), Math.max(3, 30 * z)]);
  ctx.shadowColor = 'rgba(255,200,90,0.55)'; ctx.shadowBlur = 8;
  for (const kind of ['haupt', 'set1', 'set2']) stroke(groups[kind], main === 'ziel' && kind === 'haupt' ? COLOUR.haupt : COLOUR[kind], Math.max(2.2, 24 * z));
  ctx.shadowBlur = 0; ctx.setLineDash([]);

  // nodes
  const detail = z > 0.055;
  const available = new Set();
  if (TREE.edit) for (const k of Object.keys(treeOf(TREE.edit).knoten).concat([TREE.start, TREE.ascStart])) for (const y of TREE.nb.get(k) || []) available.add(y);
  for (const k of TREE.visible) {
    if (!inView(k)) continue;
    const n = TREE.K[k], [x, y] = toView(...TREE.pos.get(k), g), r = radius(k) * z, active = on(k);
    if (n.t === 'start') {
      ctx.beginPath(); ctx.arc(x, y, Math.max(2.5, 46 * z), 0, 7);
      ctx.fillStyle = k === TREE.start ? '#f3d27a' : '#3b3326'; ctx.fill();
      continue;
    }
    if (!detail) {
      ctx.beginPath(); ctx.arc(x, y, Math.max(1.2, r * 0.55), 0, 7);
      ctx.fillStyle = active ? (COLOUR[mainNodes[k]] || COLOUR.haupt) : n.t === 'notable' || n.t === 'keystone' ? '#8a7a5c' : '#4b4335';
      ctx.fill();
    } else {
      if (!sprite(symbol(k, active), x, y, (n.t === 'keystone' ? 136 : n.t === 'notable' || n.a ? 98 : 68) * z)) {
        ctx.beginPath(); ctx.arc(x, y, r * 0.62, 0, 7); ctx.fillStyle = active ? '#5a4a2a' : '#1d1912'; ctx.fill();
      }
      sprite(TREE.fr[frame(k, active, TREE.edit && available.has(k) && !active)], x, y, r * 2);
    }
    // markings
    const ring = (colour, f = 1.18, width = 2.4) => { ctx.beginPath(); ctx.arc(x, y, Math.max(4, r * f), 0, 7); ctx.strokeStyle = colour; ctx.lineWidth = width; ctx.stroke(); };
    if (comparison && !targetEmpty && targetNodes[k] && !currentNodes[k]) ring(COLOUR.ziel);
    if (comparison && !targetEmpty && currentNodes[k] && !targetNodes[k]) ring(COLOUR.extra);
    if (active && mainNodes[k] && mainNodes[k] !== 'haupt' && !detail) ring(COLOUR[mainNodes[k]], 1.1, 1.5);
    if (TREE.treffer.has(k)) { ctx.shadowColor = '#ffe066'; ctx.shadowBlur = 12; ring('#ffe066', 1.35, 3); ctx.shadowBlur = 0; }
    if (k === TREE.marked) ring('#7ff7ff', 1.45, 3);
    if (k === TREE.hover) ring('rgba(255,255,255,0.9)', 1.25, 2);
  }
}

// ---------- Mouse ----------
function nodeAt(sx, sy) {
  const g = size(), [x, y] = toTree(sx, sy, g);
  const gx = Math.floor(x / GRID), gy = Math.floor(y / GRID);
  let best = null, bd = Infinity;
  for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) {
    for (const k of TREE.grid.get((gx + i) + ',' + (gy + j)) || []) {
      const p = TREE.pos.get(k), d = Math.hypot(p[0] - x, p[1] - y);
      if (d < radius(k) * 1.1 + 6 / TREE.view.z && d < bd && TREE.K[k].t !== 'start') { best = k; bd = d; }
    }
  }
  return best;
}

function nodeTip(k) {
  const n = TREE.K[k], currentNodes = treeOf('ist'), targetNodes = treeOf('ziel');
  const type = { notable: 'Notable', keystone: 'Keystone', jewel: L('Juwel-Sockel'), attribut: L('Attribut'), 'asz-start': L('Aszendenz') }[n.t] || '';
  const rows = n.s.map(s => `<div class="tt-mod">${esc(s).replace(/\n/g, '<br>')}</div>`).join('');
  const st = [];
  st.push(currentNodes.knoten[k] ? L`Ist: verteilt${currentNodes.knoten[k] !== 'haupt' ? ' (' + KIND_NAME[currentNodes.knoten[k]] + ')' : ''}` : L('Ist: nicht verteilt'));
  if (Object.keys(targetNodes.knoten).length) st.push(targetNodes.knoten[k] ? L('Ziel: ja') : L('Ziel: nein'));
  const choice = (TREE.edit ? treeOf(TREE.edit) : currentNodes).attribute[k];
  if (n.t === 'attribut' && choice) st.push(L('Gewählt: ') + ATTR_NAME[choice]);
  if (TREE.edit) st.push(n.t === 'attribut' ? L('Klick: verteilen/entfernen · Rechtsklick: Attribut wählen') : L('Klick: verteilen/entfernen'));
  else st.push(L('Rechtsklick: im Wiki öffnen'));
  return `<div class="tt tree-tt ${n.t}${n.a ? ' asc' : ''}"><div class="tt-header"><div class="tt-name">${esc(n.n)}</div>` +
    (type ? `<div class="tree-type">${type}</div>` : '') + `</div><div class="tt-body">${rows}` +
    `<div class="tt-divider"></div><div class="tt-grey small">${st.map(esc).join('<br>')}</div></div></div>`;
}

let drag = null;
cv.addEventListener('mousedown', e => { if (e.button === 0) drag = { x: e.clientX, y: e.clientY, cx: TREE.view.cx, cy: TREE.view.cy, moved: false }; });
addEventListener('mousemove', e => {
  if (!drag) return;
  const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
  if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
  if (drag.moved) { TREE.view.cx = drag.cx - dx / TREE.view.z; TREE.view.cy = drag.cy - dy / TREE.view.z; tip.style.display = 'none'; draw(); }
});
addEventListener('mouseup', e => {
  if (!drag) return;
  const was = drag; drag = null;
  if (was.moved || e.target !== cv || !TREE.edit) return;
  const r = cv.getBoundingClientRect(), k = nodeAt(e.clientX - r.left, e.clientY - r.top);
  if (!k || TREE.K[k].t === 'start' || TREE.K[k].t === 'asz-start') return;
  if (treeOf(TREE.edit).knoten[k]) removeNode(TREE.edit, k); else allocate(TREE.edit, k);
  TREE.vorschau = []; tip.style.display = 'none';
});
cv.addEventListener('mousemove', e => {
  if (drag?.moved || !TREE.bereit) return;
  const r = cv.getBoundingClientRect(), k = nodeAt(e.clientX - r.left, e.clientY - r.top);
  if (k !== TREE.hover) {
    TREE.hover = k;
    TREE.vorschau = TREE.edit && k && !treeOf(TREE.edit).knoten[k] ? pathTo(TREE.edit, k) : [];
    draw();
  }
  if (k) showTip(e, nodeTip(k)); else tip.style.display = 'none';
});
cv.addEventListener('mouseleave', () => { TREE.hover = null; TREE.vorschau = []; tip.style.display = 'none'; draw(); });
cv.addEventListener('wheel', e => {
  e.preventDefault();
  const g = size(), r = cv.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
  const [x, y] = toTree(sx, sy, g);
  TREE.view.z = Math.min(0.6, Math.max(0.015, TREE.view.z * Math.exp(-e.deltaY * 0.0015)));
  TREE.view.cx = x - (sx - g.w / 2) / TREE.view.z; TREE.view.cy = y - (sy - g.h / 2) / TREE.view.z;
  draw();
}, { passive: false });
cv.addEventListener('contextmenu', e => {
  e.preventDefault();
  const r = cv.getBoundingClientRect(), k = nodeAt(e.clientX - r.left, e.clientY - r.top);
  if (!TREE.edit) { if (k && TREE.K[k].n) window.open(wikiUrl(TREE.K[k].n), '_blank'); return; }
  if (!k || TREE.K[k].t !== 'attribut' || !treeOf(TREE.edit).knoten[k]) return;
  const order = [undefined, 'str', 'dex', 'int'];
  changeTree(TREE.edit, b => {
    const n = order[(order.indexOf(b.attribute[k]) + 1) % order.length];
    if (n) b.attribute[k] = n; else delete b.attribute[k];
  });
  showTip(e, nodeTip(k));
});
new ResizeObserver(() => draw()).observe(cv);

// ---------- Toolbars ----------
function segment(sel, attr, value) { $$(sel + ' button').forEach(b => b.classList.toggle('active', b.dataset[attr] === value)); }
$('#tree-view').addEventListener('click', e => {
  const b = e.target.closest('[data-view]'); if (!b) return;
  TREE.mode = b.dataset.view; segment('#tree-view', 'view', TREE.mode); draw();
});
$('#tree-edit').addEventListener('click', e => {
  const b = e.target.closest('[data-edit]'); if (!b) return;
  TREE.edit = TREE.edit === b.dataset.edit ? null : b.dataset.edit;
  if (TREE.edit) { TREE.mode = TREE.edit === 'ziel' ? 'ziel' : 'comparison'; segment('#tree-view', 'view', TREE.mode); }
  segment('#tree-edit', 'edit', TREE.edit);
  $('#tree-kind').hidden = !TREE.edit;
  cv.classList.toggle('editing', !!TREE.edit);
  draw();
});
$('#tree-kind').addEventListener('click', e => {
  const b = e.target.closest('[data-kind]'); if (!b) return;
  TREE.art = b.dataset.kind; segment('#tree-kind', 'kind', TREE.art);
});
$('#tree-search').addEventListener('input', e => {
  TREE.suche = e.target.value.trim().toLowerCase();
  TREE.treffer = new Set();
  if (TREE.suche.length >= 2 && TREE.K) for (const k of TREE.visible) {
    const n = TREE.K[k];
    if (n.t !== 'start' && (n.n.toLowerCase().includes(TREE.suche) || n.s.some(s => s.toLowerCase().includes(TREE.suche)))) TREE.treffer.add(k);
  }
  $('#tree-hits').textContent = TREE.suche.length >= 2 ? L`${TREE.treffer.size} Treffer` : '';
  draw();
});
$('#tree-fit').addEventListener('click', () => { fitView(); draw(); });
function renderTargetChoice() {
  const info = TREE.info || {}, list = info.ziele_liste || [];
  const name = k => LS((list.find(z => z.key === k) || {}).name) || L('Endbaum');
  const opt = z => L`<option value="${z.key}" ${TREE.targetChoice === z.key ? 'selected' : ''}>Ziel: ${esc(LS(z.name))}` +
    `${z.key === info.endziel ? L(' (Endziel)') : ''}${z.gefuellt ? ' ✓' : L(' (leer)')}</option>`;
  $('#tree-target').innerHTML = L`<option value="auto">Ziel: automatisch (${esc(name(info.ziel_aktiv))})</option>` +
    L`<optgroup label="Akte">${list.filter(z => /^[1-6]$/.test(z.key)).map(opt).join('')}</optgroup>` +
    L`<optgroup label="Endgame">${list.filter(z => !/^[1-6]$/.test(z.key)).map(opt).join('')}</optgroup>` +
    L('<option value="neu">＋ Eigenes Ziel anlegen …</option>');
  if (!TREE.targetChoice) $('#tree-target').value = 'auto';
}
async function manageTargets(data) {
  try {
    const a = await api('/api/baum/ziele', data);
    TREE.targetChoice = data.aktion === 'loeschen' ? null : (a.ziel_key || TREE.targetChoice);
    TREE.stand = a.stand; TREE.info = data.aktion === 'loeschen' ? await api(treePath()) : a;
    renderTreePage(); draw();
  } catch (err) { alert(err.message); renderTargetChoice(); }
}
$('#tree-target').addEventListener('change', async e => {
  if (e.target.value === 'neu') {
    const name = prompt(L('Name des eigenen Ziels, z. B. „Endgame günstig“ oder „Endgame teuer“:'));
    if (!name || !name.trim()) return renderTargetChoice();
    const template = targetKey();
    const copy = confirm(L`Mit dem Baum von „${LS(TREE.info?.ziel_name) || L('Endbaum')}“ als Startpunkt anlegen?\n(Abbrechen = leer anlegen)`);
    return manageTargets({ aktion: 'neu', name: name.trim(), kopie_von: copy ? template : null });
  }
  TREE.targetChoice = e.target.value === 'auto' ? null : e.target.value;
  const a = await api(treePath()); TREE.stand = a.stand; TREE.info = a; renderTreePage(); draw();
});
$('#tree-status').addEventListener('click', e => {
  const b = e.target.closest('[data-target-action]');
  if (!b) return;
  const key = targetKey(), a = b.dataset.targetAction;
  if (a === 'umbenennen') { const n = prompt(L('Neuer Name:'), TREE.info?.ziel_name || ''); if (n && n.trim()) manageTargets({ aktion: a, key, name: n.trim() }); }
  else if (a === 'loeschen') { if (confirm(L`Eigenes Ziel „${TREE.info?.ziel_name}“ löschen?`)) manageTargets({ aktion: a, key }); }
  else manageTargets({ aktion: 'endziel', key });
});

// ---------- Sidebar ----------
function nodeRow(k, withButton) {
  const n = TREE.K[k], s = n.s[0] || '';
  return `<div class="tree-row" data-node="${k}"><span class="tree-point ${n.t}${n.a ? ' asc' : ''}"></span>` +
    `<span class="tree-name"><b>${esc(n.n)}</b>${s ? `<span class="quiet small">${esc(s.split('\n')[0])}</span>` : ''}</span>` +
    (withButton ? L`<button class="button mini" data-take="${k}" title="Als verteilt in den Ist-Baum übernehmen">✓</button>` : '') + '</div>';
}
function counterText(z) {
  if (!z) return '';
  return [L`${z.haupt} Haupt`, z.set1 ? L`${z.set1} Set 1` : '', z.set2 ? L`${z.set2} Set 2` : '', L`${z.aszendenz} Aszendenz`].filter(Boolean).join(' · ');
}
const date = s => s ? shortTime(s) : '';
function renderTreePage() {
  if (!TREE.stand || !TREE.info) return;
  renderTargetChoice();
  const info = TREE.info, current = treeOf('ist'), target = treeOf('ziel');
  const targetEmpty = !Object.keys(target.knoten).length;
  $('#tree-next').innerHTML = targetEmpty ? L('<div class="quiet small">Noch kein Ziel-Baum. Lies einen Screenshot vom Guide ein oder bearbeite das Ziel.</div>')
    : (info.naechste || []).length ? info.naechste.map(k => nodeRow(k, true)).join('') + L`<div class="quiet small">${info.offen} Ziel-Punkte fehlen noch.</div>`
      : L('<div class="good">Ziel erreicht.</div>');
  $('#tree-status').innerHTML = ['ist', 'ziel'].map(kind => {
    const b = treeOf(kind);
    return `<div class="tree-status-block"><div class="row"><span class="tree-title">${kind === 'ist' ? L('Ist') : L('Ziel · ') + esc(LS(info.ziel_name) || L('Endbaum'))}</span>` +
      `<span class="value">${counterText(info.zaehler?.[kind])}</span></div>` +
      `<div class="quiet small">${b.geaendert ? L`Stand ${date(b.geaendert)}` : L('noch leer')}${b.quelle ? L(' · Grundlage: ') + esc(LS(b.quelle)) : ''}` +
      `${b.bearbeitet ? L(' · in der App angepasst am ') + date(b.bearbeitet) : ''}</div>` +
      L`<span class="button-group"><button class="button small" data-screenshot="${kind}">Screenshot → ${kind === 'ist' ? L('Ist') : L('Ziel')}</button>` +
      (kind === 'ziel' && !/^[1-6]$/.test(targetKey()) ? (info.endziel === targetKey()
        ? L('<span class="quiet small">Endziel: gilt, wenn es für deinen Akt kein eigenes Ziel gibt</span>')
        : L('<button class="button small" data-target-action="endziel" title="Dieses Ziel gilt, wenn es für deinen Akt kein eigenes gibt (Endgame)">Als Endziel nutzen</button>')) +
        (targetKey().startsWith('e-') ? L('<button class="button small" data-target-action="umbenennen">Umbenennen</button><button class="button small" data-target-action="loeschen">Löschen</button>') : '') : '') +
      '</span></div>';
  }).join('') + (TREE.pasted ? L`<div class="tree-paste">Eingefügtes Bild übernehmen als <button class="button gold small" data-paste="ist">Ist</button>` +
    L`<button class="button gold small" data-paste="ziel">Ziel</button><button class="button small" data-paste="">Verwerfen</button></div>` : '') +
    `<div id="tree-message" class="small">${TREE.meldung}</div>`;
  $('#tree-diff').innerHTML = targetEmpty ? L('<div class="quiet small">Ohne Ziel-Baum gibt es keinen Vergleich.</div>') :
    L`<h4>Fehlt noch (${(info.fehlend || []).length})</h4>${(info.fehlend || []).map(k => nodeRow(k)).join('') || L('<div class="quiet small">nichts</div>')}` +
    L`<h4>Nicht im Ziel (${(info.extra || []).length})</h4>${(info.extra || []).map(k => nodeRow(k)).join('') || L('<div class="quiet small">nichts</div>')}`;
  $('#tree-asc').textContent = info.aszendenz ? `${info.klasse} · ${info.aszendenz.name}` : (info.klasse || '');
}
const page = $('.tree-sidebar');
page.addEventListener('mouseover', e => { const z = e.target.closest('[data-node]'); const k = z ? z.dataset.node : null; if (k !== TREE.marked) { TREE.marked = k; draw(); } });
page.addEventListener('mouseleave', () => { TREE.marked = null; draw(); });
page.addEventListener('click', async e => {
  const take = e.target.closest('[data-take]');
  if (take) { allocate('ist', take.dataset.take); return; }
  const shot = e.target.closest('[data-screenshot]');
  if (shot) return readScreenshot(shot.dataset.screenshot, null, shot);
  const paste = e.target.closest('[data-paste]');
  if (paste) { const image = TREE.pasted; TREE.pasted = null; if (paste.dataset.paste) return readScreenshot(paste.dataset.paste, image, paste); renderTreePage(); return; }
  const z = e.target.closest('[data-node]');
  if (z) centreOn(z.dataset.node);
});

async function readScreenshot(kind, image, button) {
  TREE.meldung = L('<span class="thinking">Lese den Passivbaum aus dem Bild (ca. 10 Sekunden)</span>');
  renderTreePage();
  if (button) button.disabled = true;
  try {
    const a = await api('/api/baum/screenshot', { art: kind, bild: image, ziel: kind === 'ziel' ? targetKey() : undefined });
    const before = a.import.vorher;
    TREE.undo.push({ art: kind, ziel: targetKey(), knoten: Object.fromEntries(before.map(k => [k, treeOf(kind).knoten[k] || 'haupt'])), attribute: { ...treeOf(kind).attribute } });
    $('#tree-undo').disabled = false;
    TREE.stand = a.stand; TREE.info = a;
    const name = k => TREE.K[k]?.n || k;
    const important = l => l.filter(k => ['notable', 'keystone'].includes(TREE.K[k]?.t)).map(name);
    const added = a.import.dazu, path = a.import.weg;
    TREE.meldung = L`<span class="good">${a.import.erkannt} verteilte Knoten erkannt (${esc(LS(a.import.quelle))}).</span> ` +
      (added.length ? L`+${added.length} neu${important(added).length ? ': ' + esc(important(added).join(', ')) : ''}. ` : L('Keine neuen Knoten. ')) +
      (path.length ? L`−${path.length} entfernt${important(path).length ? ': ' + esc(important(path).join(', ')) : ''}. ` : '') +
      (kind === 'ziel' && !a.import.ganz ? L('Der Screenshot zeigt nur einen Teil des Ziels: ersetzt wurde nur dieser Bereich. ') : '') +
      L('Aszendenz bitte von Hand pflegen (im Screenshot anders angeordnet).');
    fitView(); draw();
  } catch (e) {
    TREE.meldung = `<span class="error">${esc(e.message)}</span>`;
  }
  renderTreePage();
}

// Image from the clipboard (Win+Shift+S, then Ctrl+V in the tree tab)
addEventListener('paste', e => {
  if (!$('#tab-tree').classList.contains('active')) return;
  const file = [...(e.clipboardData?.files || [])].find(f => f.type.startsWith('image/'));
  if (!file) return;
  e.preventDefault();
  const r = new FileReader();
  r.onload = () => { TREE.pasted = r.result; TREE.meldung = ''; renderTreePage(); };
  r.readAsDataURL(file);
});

// ---------- Connection to app.js ----------
window.showTree = () => { loadTree(); setTimeout(draw, 0); };
setInterval(async () => {
  if (!TREE.bereit || !$('#tab-tree').classList.contains('active') || TREE.saveTimer || TREE.saving || document.hidden) return;
  try {
    const a = await api(treePath());
    if (JSON.stringify(a.stand) !== JSON.stringify(TREE.stand) || a.ziel_key !== TREE.info?.ziel_key) { TREE.stand = a.stand; TREE.info = a; renderTreePage(); draw(); }
  } catch { /* app not reachable: the header shows that already */ }
}, 3000);
if ($('#tab-tree').classList.contains('active')) window.showTree();
