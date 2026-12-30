'use strict';
// Passive tree: official tree from GGG (data and graphics from poe2-skilltree-export, only cached locally).
// Current = actually allocated, target = according to the guide. Editing as in the game: a click allocates the path,
// a click on an allocated node takes it back (and everything that is not connected any more).

const TREE = {
  K: null, pos: new Map(), visible: [], edges: [], nb: new Map(), grid: new Map(),
  start: null, ascStart: null, given: new Set(), asc: null, class: null, bgFrame: null,
  status: null, info: null, img: {}, fr: {}, ready: false, loading: false,
  view: { cx: 0, cy: 0, z: 0.12 }, mode: 'comparison', edit: null, kind: 'main',
  search: '', hits: new Set(), hover: null, preview: [], marked: null,
  undo: [], saveTimer: null, unsaved: new Map(), queue: Promise.resolve(), pasted: null, message: '', targetChoice: null,
};
const GRID = 400;
const SPRITE_NAMES = ['skills', 'skills-disabled', 'frame'];
const COLOUR = { main: '#e8c56b', set1: '#ef7560', set2: '#5fd18c', target: '#5aaaff', extra: '#ff9a3c', way: '#7ff7ff' };
const KIND_NAME = { main: L('Main point'), set1: L('Weapon set 1'), set2: L('Weapon set 2') };
const ATTR_NAME = { str: L('Strength'), dex: L('Dexterity'), int: L('Intelligence') };

const cv = $('#tree-canvas');
const ctx = cv.getContext('2d');

// ---------- Loading ----------
// What is different between two states of a tree: { nodes: { 123: ['main'], 124: [] }, attributes: { … } }. An empty list: it is gone
function difference(from, to) {
  const part = (a, b) => Object.fromEntries(Object.keys({ ...a, ...b }).filter(k => a[k] !== b[k]).map(k => [k, k in b ? [b[k]] : []]));
  return { nodes: part(from.nodes || {}, to.nodes || {}), attributes: part(from.attributes || {}, to.attributes || {}) };
}
function put(b, changes) {
  for (const part in changes) {
    b[part] ||= {};
    for (const k in changes[part]) if (changes[part][k].length) b[part][k] = changes[part][k][0]; else delete b[part][k];
  }
}
const isDeleted = (id, a) => !/^(current|final|[1-6])$/.test(id) && !a.status.targets?.[id];  // a target of your own, in another window
// What the app has, and on top of it your clicks that are not saved yet. So nothing gets lost that comes in meanwhile, and it does not matter how old the answer is
function loaded(a) {
  TREE.status = a.status; TREE.info = a; TREE.points = a.points || TREE.points;
  if (TREE.targetChoice && isDeleted(TREE.targetChoice, a)) TREE.targetChoice = null;
  TREE.undo = TREE.undo.filter(u => !isDeleted(u.id, a)); showUndo();
  for (const [id, changes] of TREE.unsaved) put(treeCalled(id), changes);
}

// What the drawn tree belongs to: the class has the start, the ascendancy the middle, and some passives are different for both
const ownTree = a => [a.class, a.ascendancy?.id].join('/');
async function loadTree() {
  if (TREE.loading) return;
  TREE.loading = true;
  try {
    let a = await api(treePath());
    loaded(a);
    if (!TREE.K || TREE.version !== a.version || TREE.own !== ownTree(a)) {  // an update of the app can bring a newer tree, and you can change your class
      $('#tree-loading').textContent = a.data ? L('Loading passive tree …') : L('Loading the official tree data from GGG (once, about 7 MB) …');
      $('#tree-loading').hidden = false;
      const d = await loadJson('/api/tree/data');
      if (!a.class) { a = await api(treePath()); loaded(a); }
      TREE.version = d.version || a.version;
      prepare(d, a);
      await loadTreeTexts();
      await Promise.all([...SPRITE_NAMES.map(loadSprite), loadSprite('background-' + TREE.class.toLowerCase()).catch(() => {})]);  // without a network the picture of another class can be missing
      $('#tree-loading').hidden = true;
      TREE.ready = true;
      TREE.fits = false;
      showWhole();
    }
    renderTreePage();
    draw();
  } catch (e) {
    $('#tree-loading').hidden = false;
    $('#tree-loading').textContent = L('Passive tree not available: ') + e.message;
  } finally { TREE.loading = false; }
}

// Names and values of the nodes as they are in the game, if it does not run in English. Without them the tree is English
async function loadTreeTexts() {
  const { nodes = {}, classes = {} } = await api('/api/tree/texts').catch(() => ({}));
  TREE.classes = classes;
  for (const [k, n] of Object.entries(TREE.K)) { n.name = nodes[k]?.[0] || n.n; n.values = nodes[k]?.[1] || n.s; }
}
window.addEventListener('gamelanguage', () => { if (TREE.ready) loadTreeTexts().then(() => { renderTreePage(); draw(); }); });

// The browser keeps a picture under its address, so the state of the file is in it
const pictureUrl = name => '/api/tree/file?name=' + name + (TREE.info?.pictures?.[name] ? '&of=' + TREE.info.pictures[name] : '');
// Why the browser could not show a picture of the tree. It does not say so itself
async function brokenPicture(n, url) {
  const r = await fetch(url).catch(noConnection);
  throw new Error(r.ok ? L`The picture “${n}.webp” of the passive tree is damaged. Delete it in the folder _app/tree-data/assets, then the app loads it again.` : LS((await r.json().catch(() => ({}))).error) || L`Error ${r.status}`);
}
async function loadSprite(n) {
  const [meta, image] = await Promise.all([
    loadJson(pictureUrl(n + '.json')),
    new Promise((ok, failed) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => brokenPicture(n, i.src).catch(failed); i.src = pictureUrl(n + '.webp') + (TOUR ? '&example=1' : ''); }),
  ]);
  TREE.img[n] = image;
  for (const [k, v] of Object.entries(meta.frames)) TREE.fr[k] = { ...v.frame, image: n };
}

function prepare(d, info) {
  if (TREE.way) chooseWay(null);  // from the old start
  Object.assign(TREE, { own: ownTree(info), edges: [], hover: null, hoverWay: null, marked: null, back: null, preview: [] });
  for (const x of [TREE.pos, TREE.nb, TREE.grid]) x.clear();
  // Some passives have another name, other values and another picture for a class or an ascendancy
  for (const own of [info.class, info.ascendancy?.id]) for (const [k, n] of Object.entries(d.by_class?.[own] || {})) Object.assign(d.nodes[k], n);
  TREE.K = d.nodes;
  TREE.class = info.class || 'Druid';
  TREE.start = info.start;
  TREE.asc = info.ascendancy;
  TREE.ascStart = TREE.asc ? TREE.asc.start : null;
  TREE.given = new Set(info.given);
  const className = d.classes.find(c => c.name === TREE.class);
  const ai = className && TREE.asc ? className.ascendancies.findIndex(a => a.id === TREE.asc.id) : -1;
  TREE.bgFrame = `class${TREE.class}:Class${ai + 1}`;
  // Your own ascendancy goes to the centre (as in the class image of the game), the others are hidden
  let ox = 0, oy = 0;
  const own = TREE.asc && TREE.K[TREE.ascStart].a;  // the Abyssal Lich has the passives of the Lich
  if (TREE.asc) {
    const xs = [], ys = [];
    for (const k in TREE.K) if (TREE.K[k].a === own) { xs.push(TREE.K[k].x); ys.push(TREE.K[k].y); }
    ox = -(Math.min(...xs) + Math.max(...xs)) / 2; oy = -(Math.min(...ys) + Math.max(...ys)) / 2;
  }
  TREE.visible = [];
  for (const k in TREE.K) {
    const n = TREE.K[k];
    if (n.a && n.a !== own) continue;
    const p = n.a ? [n.x + ox, n.y + oy] : [n.x, n.y];
    TREE.pos.set(k, p);
    TREE.visible.push(k);
    const g = Math.floor(p[0] / GRID) + ',' + Math.floor(p[1] / GRID);
    if (!TREE.grid.has(g)) TREE.grid.set(g, []);
    TREE.grid.get(g).push(k);
  }
  for (const e of d.edges) {
    if (!TREE.pos.has(e[0]) || !TREE.pos.has(e[1])) continue;
    const n0 = TREE.K[e[0]], n1 = TREE.K[e[1]];
    const centre = e.length > 2 ? (n0.a ? [e[2] + ox, e[3] + oy] : [e[2], e[3]]) : null;
    TREE.edges.push({ a: e[0], b: e[1], m: centre });
    if (n0.t === 'start' && e[0] !== TREE.start) continue;
    if (n1.t === 'start' && e[1] !== TREE.start) continue;
    if (!TREE.nb.has(e[0])) TREE.nb.set(e[0], []);
    if (!TREE.nb.has(e[1])) TREE.nb.set(e[1], []);
    TREE.nb.get(e[0]).push(e[1]); TREE.nb.get(e[1]).push(e[0]);
  }
}

// ---------- State ----------
// Target: per act (1–6), final tree or your own (“e-…”); without a choice the active target of your act
const treePath = () => '/api/tree' + (TREE.targetChoice ? '?target=' + TREE.targetChoice : '');
const targetKey = () => TREE.targetChoice || TREE.info?.target_key || 'final';
const targetName = (key, name) => key?.startsWith('e-') ? name : LS(name) || L('Final tree');  // you have named your own ones: that is not translated
function targetTree(k) {
  if (!TREE.status) return { nodes: {}, attributes: {} };
  if (k === 'final') return TREE.status.target;
  TREE.status.targets = TREE.status.targets || {};
  return TREE.status.targets[k] || (TREE.status.targets[k] = { nodes: {}, attributes: {} });
}
const treeCalled = id => id === 'current' ? TREE.status.current : targetTree(id);  // 'current' or the key of a target
const treeOf = kind => kind === 'target' ? targetTree(targetKey()) : (TREE.status?.current || { nodes: {}, attributes: {} });
// The target with the weapon sets of your level: a guide can have another one at the end
const targetNow = () => { const b = treeOf('target'); return { ...b, nodes: { ...b.nodes, ...TREE.info?.kinds } }; };
function setTree(kind, b, k = targetKey()) {
  if (kind === 'current') TREE.status.current = b; else if (k === 'final') TREE.status.target = b; else (TREE.status.targets ||= {})[k] = b;
}
const activeTree = () => TREE.mode === 'target' ? 'target' : 'current';
// Some passives are only there while others are allocated: the “Paths Not Taken” of an Oracle, and the last one of some groups. What of it is missing in a tree:
const needed = (k, nodes) => (TREE.K[k].u || []).filter(x => !nodes[x]);
// Is it there in the tree you are looking at? In the comparison one of the two is enough
const isThere = k => !TREE.K[k].u || k === TREE.marked || (TREE.mode === 'comparison' ? ['current', 'target'] : [TREE.mode]).some(kind => { const { nodes } = treeOf(kind); return nodes[k] || !needed(k, nodes).length; });

// What is there without a point: the start of your class, the one of your ascendancy and the passive you get together with it, “Sanguimancy” of a Blood Mage
const begins = k => k === TREE.start || k === TREE.ascStart || TREE.given.has(k);
const isAllocated = (k, nodes) => !!nodes[k] || TREE.given.has(k);

// Rules of the game for the points of one weapon set: a keystone and a jewel socket count for both, and behind a point of one set there are only points of the same set
const forBoth = k => ['keystone', 'jewel'].includes(TREE.K[k].t);
const holds = (before, after) => !before || before === 'main' || before === after;
// What a new point counts for. like: the tree that says it, otherwise it is what you have chosen for editing
const newKind = (k, like) => TREE.K[k].a ? 'main' : like ? !forBoth(k) && like.nodes[k] || 'main' : TREE.kind;

function pathTo(kind, target, as = null) {
  // shortest path from the allocated tree (or the start) to the node, via nodes that are not allocated. Not via one that is not there yet. If you say that you have such a one, more is missing in this tree
  // as: what a new point counts for, then it is a path the game allows
  const kn = treeOf(kind).nodes, any = needed(target, kn).length;
  const allowed = (x, y) => !as || holds(x in kn ? kn[x] : begins(x) ? 'main' : as(x), as(y)) && (as(y) === 'main' || !forBoth(y));
  const isAsc = !!TREE.K[target].a;
  const sources = Object.keys(kn).filter(k => !!TREE.K[k].a === isAsc).concat(isAsc ? [TREE.ascStart, ...TREE.given] : [TREE.start]);
  const previous = new Map(sources.map(q => [q, null]));
  const queue = [...sources];
  while (queue.length) {
    const x = queue.shift();
    if (x === target) break;
    for (const y of TREE.nb.get(x) || []) {
      if (previous.has(y) || TREE.K[y].t === 'start' || TREE.K[y].t === 'asc-start' || !any && needed(y, kn).length || !allowed(x, y)) continue;
      previous.set(y, x); queue.push(y);
    }
  }
  if (!previous.has(target)) return [];
  const path = [];
  for (let x = target; x !== null && !(x in kn) && !begins(x); x = previous.get(x)) path.push(x);
  return path.reverse();
}

function connected(kn, loose = false) {  // loose: no matter for which weapon set
  const ok = new Set();
  for (const s of [TREE.start, TREE.ascStart, ...TREE.given]) {
    if (!s) continue;
    const q = [s];
    while (q.length) {
      const x = q.shift();
      for (const y of TREE.nb.get(x) || []) if (kn[y] && !ok.has(y) && (loose || holds(kn[x], kn[y]))) { ok.add(y); q.push(y); }
    }
  }
  return ok;
}

// “Undo” only takes back this step, not what has come in after it: a point of the game log or of another window
function rememberUndo(id, before, after) {
  TREE.undo.push({ id, back: difference(after, before) });
  if (TREE.undo.length > 50) TREE.undo.shift();
  showUndo();
}
// The same for a picture or the game log. Clicks of yours that are not saved yet do not belong to it, they have an “Undo” of their own
function rememberImport(id, a) {
  const s = a.status, withClicks = b => { const c = { nodes: { ...b.nodes }, attributes: { ...b.attributes } }; put(c, TREE.unsaved.get(id)); return c; };
  rememberUndo(id, withClicks(a.import.before), withClicks(id === 'current' ? s.current : id === 'final' ? s.target : s.targets[id]));
}
function showUndo() {  // only while there is something to undo
  const b = $('#tree-undo'), here = document.activeElement === b;
  b.hidden = !TREE.undo.length;
  if (here && b.hidden) nextFocus(b)?.focus();
}
function undoLast() {
  const u = TREE.undo.pop();
  if (!u) return;
  put(treeCalled(u.id), u.back);
  saveSoon(u.id, u.back);
  showUndo();
  renderTreePage(); draw();
}
$('#tree-undo').addEventListener('click', undoLast);

function changeTree(kind, fn) {
  const b = treeOf(kind), before = { nodes: { ...b.nodes }, attributes: { ...b.attributes } }, id = kind === 'target' ? targetKey() : kind;
  fn(b);
  if (TREE.message === TREE.refused) TREE.message = '';
  setTree(kind, b);
  rememberUndo(id, before, b);
  saveSoon(id, difference(before, b));
  renderTreePage(); draw();
}

// Why the game does not allow this point, although there is a way. Empty if it does
function whyNot(kind, k, like) {
  const way = pathTo(kind, k, x => newKind(x, like)).length ? [] : pathTo(kind, k);
  return !way.length ? '' : newKind(k, like) !== 'main' && way.some(forBoth) ? L('Keystones and jewel sockets always count for both weapon sets. Allocate them as main points.')
    : L('Behind a point of one weapon set the game only allows points of the same set.');
}
// like: the tree that says which weapon set and which attribute it is, otherwise it is the weapon set you have chosen for editing
function allocate(kind, k, like) {
  const path = pathTo(kind, k, x => newKind(x, like)), why = whyNot(kind, k, like);
  if (why) { TREE.message = TREE.refused = `<span class="warning">⚠ ${why}</span>`; renderTreePage(); }
  if (!path.length) return !why;
  changeTree(kind, b => {
    for (const x of path) {
      b.nodes[x] = newKind(x, like);
      if (like?.attributes[x]) b.attributes[x] = like.attributes[x];
    }
  });
  return true;
}

function removeNode(kind, k) {
  changeTree(kind, b => {
    const there = new Set(Object.keys(b.nodes).filter(x => !needed(x, b.nodes).length)), right = connected(b.nodes);
    for (let gone = [k]; gone.length;) {
      for (const x of gone) delete b.nodes[x];
      const ok = connected(b.nodes), beside = connected(b.nodes, true);
      gone = Object.keys(b.nodes).filter(x => !beside.has(x) || right.has(x) && !ok.has(x) || there.has(x) && needed(x, b.nodes).length);  // with a passive also go those that need it
    }
    for (const x of Object.keys(b.attributes)) if (!b.nodes[x]) delete b.attributes[x];
  });
}

function saveSoon(id, changes) {
  const before = TREE.unsaved.get(id);
  TREE.unsaved.set(id, { nodes: { ...before?.nodes, ...changes.nodes }, attributes: { ...before?.attributes, ...changes.attributes } });
  clearTimeout(TREE.saveTimer);
  TREE.saveTimer = setTimeout(saveNow, 700);
}
function saveNow() {
  clearTimeout(TREE.saveTimer); TREE.saveTimer = null;
  return TREE.queue = TREE.queue.catch(() => {}).then(saveAll);  // never two at the same time: the second one starts from what the first one has saved
}
const clicksOf = (id, clicks) => ({ ...(id === 'current' ? { kind: id } : { kind: 'target', target: id }), clicks });
async function saveAll() {
  if (!TREE.unsaved.size) return;
  const failed = L('Saving failed: '), before = TREE.status;
  let a = null, error = null;
  for (const [id, sent] of [...TREE.unsaved]) {
    try {
      a = await api('/api/tree', clicksOf(id, sent));  // the app puts them into the tree it has now
    } catch (e) { error = e; continue; }  // your clicks stay, pollTree() tries it again
    const mine = TREE.unsaved.get(id);
    for (const part in mine) for (const k in sent[part]) if (mine[part][k] === sent[part][k]) delete mine[part][k];  // else you have clicked it again in the meantime
    if (mine && !Object.keys({ ...mine.nodes, ...mine.attributes }).length) TREE.unsaved.delete(id);
  }
  if (error) TREE.message = failed + error.message; else if (TREE.message.startsWith(failed)) TREE.message = '';
  // Something else that came in meanwhile can be newer than this answer, for example a picture
  if (error || TREE.status !== before || a.target_key !== (TREE.targetChoice || a.target_active)) a = await api(treePath()).catch(() => null);
  if (a && error) for (const id of [...TREE.unsaved.keys()]) if (isDeleted(id, a)) TREE.unsaved.delete(id);
  if (a) loaded(a);
  renderTreePage(); draw();
}

// The page is closed or loaded again right after a click: the browser still sends this, nobody waits for the answer
function saveOnLeaving() {
  for (const [id, clicks] of TREE.unsaved) {
    fetch('/api/tree', { method: 'POST', keepalive: true, headers: sending(), body: JSON.stringify(clicksOf(id, clicks)) }).catch(() => {});
  }
}
window.addEventListener('pagehide', saveOnLeaving);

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
  const ids_ = ids || [...Object.keys(treeOf('current').nodes), ...Object.keys(treeOf('target').nodes), TREE.start].filter(k => TREE.pos.has(k) && !TREE.K[k].a);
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
const RADIUS = { normal: 51, attribute: 51, notable: 76, jewel: 76, keystone: 109, start: 70, 'asc-start': 45 };
function radius(k) { const n = TREE.K[k]; return n.a ? (n.t === 'notable' ? 103 : n.t === 'asc-start' ? 45 : 80) : RADIUS[n.t] || 51; }

function frame(k, on, available) {
  const n = TREE.K[k], s = on ? 'Allocated' : available ? 'CanAllocate' : 'Unallocated';
  if (n.t === 'asc-start') return 'frame:AscendancyStartNode';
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
  ctx.drawImage(TREE.img[f.image], f.x, f.y, f.w, f.h, x - d / 2, y - d / 2, d, d);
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
  if (!TREE.ready) return;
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
  const mainNodes = main === 'target' ? targetNow().nodes : treeOf(main).nodes, targetNodes = treeOf('target').nodes, currentNodes = treeOf('current').nodes;
  const on = k => begins(k) || !!mainNodes[k];
  const targetHas = k => begins(k) || !!targetNodes[k];
  const targetEmpty = !Object.keys(targetNodes).length, over = new Set(TREE.info?.over), later = new Set(TREE.info?.later?.nodes);  // level ranges of the guide

  // edges, grouped by style
  const groups = { base: [], main: [], set1: [], set2: [], target: [], preview: [] };
  const preview = new Set(TREE.preview);
  for (const e of TREE.edges) {
    if (!inView(e.a) && !inView(e.b) || !isThere(e.a) || !isThere(e.b)) continue;
    if (on(e.a) && on(e.b)) {
      const kind = mainNodes[e.a] && mainNodes[e.a] !== 'main' ? mainNodes[e.a] : mainNodes[e.b] && mainNodes[e.b] !== 'main' ? mainNodes[e.b] : 'main';
      groups[kind].push(e);
    } else if ((preview.has(e.a) || on(e.a)) && (preview.has(e.b) || on(e.b)) && (preview.has(e.a) || preview.has(e.b))) groups.preview.push(e);
    else if (comparison && targetHas(e.a) && targetHas(e.b)) groups.target.push(e);
    else groups.base.push(e);
  }
  const stroke = (list, colour, width, dashed) => {
    if (!list.length) return;
    ctx.beginPath(); for (const e of list) edgePath(e, g);
    ctx.strokeStyle = colour; ctx.lineWidth = width; ctx.setLineDash(dashed || []); ctx.stroke();
  };
  ctx.lineCap = 'round';
  stroke(groups.base, 'rgba(126,108,78,0.55)', Math.max(0.8, 11 * z));
  stroke(groups.target, COLOUR.target, Math.max(1.4, 16 * z), [Math.max(4, 60 * z), Math.max(3, 40 * z)]);
  stroke(groups.preview, 'rgba(255,255,255,0.75)', Math.max(1.6, 18 * z), [Math.max(3, 30 * z), Math.max(3, 30 * z)]);
  ctx.shadowColor = 'rgba(255,200,90,0.55)'; ctx.shadowBlur = 8;
  for (const kind of ['main', 'set1', 'set2']) stroke(groups[kind], main === 'target' && kind === 'main' ? COLOUR.main : COLOUR[kind], Math.max(2.2, 24 * z));
  // The way to the passive under the mouse, otherwise to the one chosen in the list
  const had = k => begins(k) || !!currentNodes[k];
  const way = TREE.hoverWay?.length ? TREE.hoverWay : TREE.way || [], steps = new Set(way.map((k, i) => [k, i ? way[i - 1] : (TREE.nb.get(k) || []).find(had)].sort().join()));
  ctx.shadowColor = COLOUR.way; ctx.shadowBlur = 6;
  stroke(way.length ? TREE.edges.filter(e => steps.has([e.a, e.b].sort().join())) : [], COLOUR.way, Math.max(2, 20 * z));
  ctx.shadowBlur = 0; ctx.setLineDash([]);

  const back = new Set(TREE.back);  // points that could be taken back, under the mouse in the list

  // nodes
  const detail = z > 0.055;
  const available = new Set();
  if (TREE.edit) for (const k of Object.keys(treeOf(TREE.edit).nodes).concat([TREE.start, TREE.ascStart, ...TREE.given])) for (const y of TREE.nb.get(k) || []) if (!needed(y, treeOf(TREE.edit).nodes).length) available.add(y);
  for (const k of TREE.visible) {
    if (!inView(k) || !isThere(k)) continue;
    const n = TREE.K[k], [x, y] = toView(...TREE.pos.get(k), g), r = radius(k) * z, active = on(k);
    if (n.t === 'start') {
      ctx.beginPath(); ctx.arc(x, y, Math.max(2.5, 46 * z), 0, 7);
      ctx.fillStyle = k === TREE.start ? '#f3d27a' : '#3b3326'; ctx.fill();
      continue;
    }
    if (!detail) {
      ctx.beginPath(); ctx.arc(x, y, Math.max(1.2, r * 0.55), 0, 7);
      ctx.fillStyle = active ? (COLOUR[mainNodes[k]] || COLOUR.main) : n.t === 'notable' || n.t === 'keystone' ? '#8a7a5c' : '#4b4335';
      ctx.fill();
    } else {
      if (!sprite(symbol(k, active), x, y, (n.t === 'keystone' ? 136 : n.t === 'notable' || n.a ? 98 : 68) * z)) {
        ctx.beginPath(); ctx.arc(x, y, r * 0.62, 0, 7); ctx.fillStyle = active ? '#5a4a2a' : '#1d1912'; ctx.fill();
      }
      sprite(TREE.fr[frame(k, active, TREE.edit && available.has(k) && !active)], x, y, r * 2);
    }
    // markings
    const ring = (colour, f = 1.18, width = 2.4) => { ctx.beginPath(); ctx.arc(x, y, Math.max(4, r * f), 0, 7); ctx.strokeStyle = colour; ctx.lineWidth = width; ctx.stroke(); };
    if (comparison && !targetEmpty && targetNodes[k] && !over.has(k) && !isAllocated(k, currentNodes)) ring(COLOUR.target, 1.18, later.has(k) ? 1 : 2.4);
    if (comparison && !targetEmpty && currentNodes[k] && !TREE.given.has(k) && (!targetNodes[k] || over.has(k))) ring(COLOUR.extra);
    if (active && mainNodes[k] && mainNodes[k] !== 'main' && !detail) ring(COLOUR[mainNodes[k]], 1.1, 1.5);
    if (TREE.hits.has(k)) { ctx.shadowColor = '#ffe066'; ctx.shadowBlur = 12; ring('#ffe066', 1.35, 3); ctx.shadowBlur = 0; }
    if (way.includes(k)) ring(COLOUR.way, k === way.at(-1) ? 1.45 : 1.25, 3);
    if (back.has(k)) ring(COLOUR.extra, 1.3, 3);
    if (k === TREE.marked) ring(COLOUR.way, 1.45, 3);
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
      if (d < radius(k) * 1.1 + 6 / TREE.view.z && d < bd && TREE.K[k].t !== 'start' && isThere(k)) { best = k; bd = d; }
    }
  }
  return best;
}

function nodeTip(k) {
  const n = TREE.K[k], currentNodes = treeOf('current'), targetNodes = treeOf('target');
  const type = { notable: gameWord('Notable'), keystone: gameWord('Keystone'), jewel: L('Jewel socket'), attribute: L('Attribute'), 'asc-start': L('Ascendancy') }[n.t] || '';
  const rows = n.values.map(s => `<div class="tt-mod">${esc(s).replace(/\n/g, '<br>')}</div>`).join('');
  const st = [];
  if (TREE.given.has(k)) st.push(L('You get it together with your ascendancy, without a point'));
  else st.push(currentNodes.nodes[k] ? L`Current: allocated${currentNodes.nodes[k] !== 'main' ? ' (' + KIND_NAME[currentNodes.nodes[k]] + ')' : ''}` : L('Current: not allocated'));
  if (Object.keys(targetNodes.nodes).length && !TREE.given.has(k)) st.push(targetNodes.nodes[k] ? L('Target: yes') : L('Target: no'));
  const { attributes: { [k]: choice }, nodes } = TREE.edit ? treeOf(TREE.edit) : currentNodes, missing = needed(k, nodes);
  if (missing.length) st.push(L`Only appears with ${missing.map(x => TREE.K[x].name).join(', ')}`);
  if (n.t === 'attribute' && choice) st.push(L('Chosen: ') + ATTR_NAME[choice]);
  const no = TREE.edit && !nodes[k] ? whyNot(TREE.edit, k) : '';
  if (no) st.push('⚠ ' + no);
  else if (TREE.edit && TREE.given.has(k)) st.push(L('Nobody can take it back'));
  else if (TREE.edit) st.push(n.t === 'attribute' ? L('Click: allocate/remove · Right-click: choose attribute') : L('Click: allocate/remove'));
  else st.push(...(isAllocated(k, currentNodes.nodes) || missing.length ? [] : [L('Click: what the way there costs')]), L('Right-click: open in wiki'));
  return `<div class="tt tree-tt ${n.t}${n.a ? ' asc' : ''}"><div class="tt-header"><div class="tt-name">${esc(n.name)}</div>` +
    (type ? `<div class="tree-type">${type}</div>` : '') + `</div><div class="tt-body">${rows}` +
    (window.pobTree ? pobNodeTip(k) : '') + `<div class="tt-divider"></div><div class="tt-grey small">${st.map(esc).join('<br>')}</div></div></div>`;
}

// The way to a passive that is not allocated: the best one as soon as it is calculated (pob-more.js), the shortest one until then. While you edit, a click takes the shortest one
const wayTo = k => window.pobTree && pobBestWay(k)?.way || (needed(k, treeOf('current').nodes).length ? null : pathTo('current', k));
function hoverWay(k, known = null) {
  TREE.hoverWay = !k || TREE.edit || isAllocated(k, treeOf('current').nodes) || /start/.test(TREE.K[k].t) ? null : known || wayTo(k);
  draw();
}

// The tooltip next to the mouse, on the side where it hides the least of the way
function treeTipPos(e) {
  tipPos(e);
  const w = tip.offsetWidth, h = tip.offsetHeight, g = size(), r = cv.getBoundingClientRect();
  const way = (TREE.hoverWay || []).map(k => { const p = toView(...TREE.pos.get(k), g); return [p[0] + r.left, p[1] + r.top]; });
  const hidden = ([x, y]) => way.filter(p => p[0] > x - 14 && p[0] < x + w + 14 && p[1] > y - 14 && p[1] < y + h + 14).length;
  const places = [[tip.offsetLeft, tip.offsetTop], ...[e.clientX + 24, e.clientX - w - 24].flatMap(x => [e.clientY + 14, e.clientY - h - 14].map(y => [x, y]))]
    .filter(([x, y], i) => !i || x >= 8 && x + w <= innerWidth - 8 && y >= 8 && y + h <= innerHeight - 8);
  const [x, y] = places.reduce((a, b) => hidden(b) < hidden(a) ? b : a);
  tip.style.left = x + 'px'; tip.style.top = y + 'px';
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
  if (was.moved || e.target !== cv) return;
  const r = cv.getBoundingClientRect(), k = nodeAt(e.clientX - r.left, e.clientY - r.top);
  if (!k || TREE.K[k].t === 'start' || TREE.K[k].t === 'asc-start') return;
  if (!TREE.edit) {  // the way there stays, with the points it costs
    if (!isAllocated(k, treeOf('current').nodes)) chooseWay(TREE.way?.at(-1) === k ? null : wayTo(k));
    return;
  }
  if (TREE.given.has(k)) return;
  if (treeOf(TREE.edit).nodes[k]) removeNode(TREE.edit, k); else if (!allocate(TREE.edit, k)) return;  // the tooltip says why and stays
  TREE.preview = []; tip.style.display = 'none';
});
cv.addEventListener('mousemove', e => {
  if (drag?.moved || !TREE.ready) return;
  const r = cv.getBoundingClientRect(), k = nodeAt(e.clientX - r.left, e.clientY - r.top);
  if (k !== TREE.hover) {
    TREE.hover = k;
    TREE.preview = TREE.edit && k && !treeOf(TREE.edit).nodes[k] ? pathTo(TREE.edit, k, x => newKind(x)) : [];
    hoverWay(k);
  }
  TREE.mouse = e;
  if (k) { showTip(e, nodeTip(k)); treeTipPos(e); } else tip.style.display = 'none';
});
cv.addEventListener('mouseleave', () => { TREE.hover = null; TREE.preview = []; TREE.hoverWay = null; tip.style.display = 'none'; draw(); });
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
  if (!TREE.edit) { if (k && TREE.K[k].n) window.open(wikiUrl(TREE.K[k].n), '_blank', 'noopener'); return; }
  if (!k || TREE.K[k].t !== 'attribute' || !treeOf(TREE.edit).nodes[k]) return;
  const order = [undefined, 'str', 'dex', 'int'];
  changeTree(TREE.edit, b => {
    const n = order[(order.indexOf(b.attributes[k]) + 1) % order.length];
    if (n) b.attributes[k] = n; else delete b.attributes[k];
  });
  showTip(e, nodeTip(k));
});
new ResizeObserver(() => draw()).observe(cv);

// ---------- Toolbars ----------
function segment(sel, attr, value) { $$(sel + ' button').forEach(b => { b.classList.toggle('active', b.dataset[attr] === value); b.setAttribute('aria-pressed', b.dataset[attr] === value); }); }
$('#tree-view').addEventListener('click', e => {
  const b = e.target.closest('[data-view]'); if (!b) return;
  TREE.mode = b.dataset.view; segment('#tree-view', 'view', TREE.mode); searchTree(); draw();
});
$('#tree-edit').addEventListener('click', e => {
  const b = e.target.closest('[data-edit]'); if (b) editTree(b.dataset.edit);
});
$('#tree-edit-open').addEventListener('click', () => editTree(TREE.edit ? null : TREE.mode === 'target' ? 'target' : 'current'));
function editTree(kind) {  // null: only look at it again
  TREE.edit = kind;
  $('#tree-edit-bar').hidden = !kind;
  $('#tree-edit-open').setAttribute('aria-expanded', String(!!kind));
  if (TREE.edit) { TREE.mode = TREE.edit === 'target' ? 'target' : 'comparison'; segment('#tree-view', 'view', TREE.mode); searchTree(); }
  segment('#tree-edit', 'edit', TREE.edit);
  cv.classList.toggle('editing', !!TREE.edit);
  draw();
}
$('#tree-kind').addEventListener('click', e => {
  const b = e.target.closest('[data-kind]'); if (!b) return;
  TREE.kind = b.dataset.kind; segment('#tree-kind', 'kind', TREE.kind);
});
function searchTree() {
  TREE.hits = new Set();
  if (TREE.search.length >= 2 && TREE.ready) for (const k of TREE.visible) {
    const n = TREE.K[k];
    if (n.t !== 'start' && [n.n, n.name, ...n.s, ...n.values].some(s => s.toLowerCase().includes(TREE.search)) && isThere(k)) TREE.hits.add(k);
  }
  $('#tree-hits').textContent = TREE.search.length >= 2 ? TREE.hits.size : '';
  $('#tree-hits').title = L`${TREE.hits.size} hit${TREE.hits.size === 1 ? '' : 's'}`;
}
// The hint in the search field. How much room it has depends on the window, the language and “Undo” next to it: where the whole one does not fit, it is shorter
function searchHint() {
  const x = $('#tree-search'), c = getComputedStyle(x), text = document.createElement('canvas').getContext('2d');
  text.font = c.font;
  x.placeholder = text.measureText(L('Search nodes …')).width <= x.clientWidth - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight) ? L('Search nodes …') : L('Search …');
}
new ResizeObserver(searchHint).observe($('#tree-search'));
document.fonts.ready.then(searchHint);
$('#tree-search').addEventListener('input', e => { TREE.search = e.target.value.trim().toLowerCase(); searchTree(); draw(); });
$('#tree-fit').addEventListener('click', () => { fitView(); draw(); });
const narrow = matchMedia('(max-width: 480px)');  // there is no room for “Target: ” in front of every name
narrow.addEventListener('change', () => { if (TREE.info) renderTargetChoice(); });
function renderTargetChoice() {
  const info = TREE.info || {}, list = info.target_list || [];
  const name = k => targetName(k, list.find(z => z.key === k)?.name);
  const opt = z => L`<option value="${z.key}" ${TREE.targetChoice === z.key ? 'selected' : ''}>${narrow.matches ? esc(targetName(z.key, z.name)) : L`Target: ${esc(targetName(z.key, z.name))}`}` +
    `${z.key === info.final_target ? L(' (final target)') : ''}${z.filled ? ' ✓' : L(' (empty)')}</option>`;
  $('#tree-target').innerHTML = L`<option value="auto">Target: automatic (${esc(name(info.target_active))})</option>` +
    L`<optgroup label="Acts">${list.filter(z => /^[1-6]$/.test(z.key)).map(opt).join('')}</optgroup>` +
    L`<optgroup label="Endgame">${list.filter(z => !/^[1-6]$/.test(z.key)).map(opt).join('')}</optgroup>` +
    L('<option value="new">＋ Create your own target …</option>');
  if (!TREE.targetChoice) $('#tree-target').value = 'auto';
}
async function manageTargets(data) {
  try {
    await saveNow();
    const a = await api('/api/tree/targets', data);
    if (data.action === 'delete') TREE.unsaved.delete(data.key);
    TREE.targetChoice = data.action === 'delete' ? null : (a.target_key || TREE.targetChoice);
    loaded(a); TREE.info = data.action === 'delete' ? await api(treePath()) : a;
    renderTreePage(); draw();
  } catch (err) { showMessage(err.message); renderTargetChoice(); }
}
$('#tree-target').addEventListener('change', async e => {
  if (e.target.value === 'new') {
    const name = await askText(L('Name of your own target, e.g. “Endgame budget” or “Endgame expensive”:'));
    if (!name || !name.trim()) return renderTargetChoice();
    const template = targetKey();
    const copy = await askYesNo(L`Start from the tree of “${targetName(template, TREE.info?.target_name)}”?`, L('Copy this tree'), L('Start empty'));
    if (copy === null) return renderTargetChoice();
    return manageTargets({ action: 'new', name: name.trim(), copy_of: copy ? template : null });
  }
  TREE.targetChoice = e.target.value === 'auto' ? null : e.target.value;
  loaded(await api(treePath())); renderTreePage(); draw();
});
$('#tree-status').addEventListener('click', async e => {
  const b = e.target.closest('[data-target-action]');
  if (!b) return;
  const key = targetKey(), a = b.dataset.targetAction;
  if (a === 'rename') { const n = await askText(L('New name:'), TREE.info?.target_name || ''); if (n && n.trim()) manageTargets({ action: a, key, name: n.trim() }); }
  else if (a === 'delete') { if (await askYesNo(L`Delete your own target “${TREE.info?.target_name}”?`, L('Delete'))) manageTargets({ action: a, key }); }
  else manageTargets({ action: 'final_target', key });
});

// ---------- Sidebar ----------
const treeNote = k => { const t = treeOf('target').notes?.[k]; return t ? `<span class="small">${esc(t)}</span>` : ''; };  // note in the build file
// Notables and keystones first, by their names
function byNode(list) {
  const small = k => !['notable', 'keystone'].includes(TREE.K[k].t), order = byName(k => TREE.K[k].name);
  return (list || []).slice().sort((a, b) => small(a) - small(b) || order(a, b));
}
// All values of a passive. Most have one to three lines, and only from more on the rest is in the tooltip
function rowValues(values) {
  const lines = values.flatMap(v => v.split('\n')).filter(Boolean), more = lines.length > 3;
  return (more ? [lines[0], lines[1] + ' …'] : lines).map(z => `<span class="quiet small tree-value"${more ? ` title="${esc(lines.join('\n'))}"` : ''}>${esc(z)}</span>`).join('');
}
function nodeRow(k, withButton) {
  const n = TREE.K[k];
  return `<div class="tree-row" data-node="${k}"><span class="tree-point ${n.t}${n.a ? ' asc' : ''}"></span>` +
    `<span class="tree-name" data-place="${k}" tabindex="-1" role="button"><b>${esc(n.name)}</b>${rowValues(n.values)}${treeNote(k)}${withButton ? `<span class="pob-node" data-pob-node="${k}"></span>` : ''}</span>` +
    (withButton ? L`<button class="button mini" data-take="${k}" data-place="take-${k}" title="Mark as allocated in the current tree" aria-label="Mark as allocated in the current tree">✓</button>` : '') + '</div>';
}
function counterText(z) {
  if (!z) return '';
  return [L`${z.main} main`, z.set1 ? L`${z.set1} set 1` : '', z.set2 ? L`${z.set2} set 2` : '', L`${z.ascendancy} ascendancy`].filter(Boolean).join(' · ');
}
const pointsUsed = z => z.main + Math.max(z.set1, z.set2);
const pointsFor = way => way.filter(k => !TREE.K[k].f).length;  // some passives of an ascendancy are free
// More points than anybody can have: 123 passive points at level 100, a few more with some ascendancies, and 8 ascendancy points
function pointLimit(z) {
  const p = TREE.points;
  if (!z || !p) return '';
  const used = pointsUsed(z), over = [used > z.most ? L`${used} of at most ${z.most} points` : '', z.ascendancy > p.ascendancy.most ? L`${z.ascendancy} of at most ${p.ascendancy.most} ascendancy points` : ''].filter(Boolean);
  return over.length ? L`<div class="warning small">⚠ More than possible: ${over.join(', ')}</div>` : '';
}
const date = s => s ? shortTime(s) : '';
// The sidebar is never longer than the tree: how far you are, what needs an answer, and one of three parts
function showTreeTab(name) {
  segment('#tree-tabs', 'treeTab', name);
  $$('.tree-panel').forEach(p => { p.hidden = p.dataset.panel !== name; });
  if (TREE.message) { TREE.message = ''; renderTreePage(); }  // you have read it
}
function renderTreePage() {
  if (!TREE.status || !TREE.info) return;
  renderTargetChoice();
  const info = TREE.info, target = treeOf('target'), z = info.counts?.current, most = TREE.points;
  const targetEmpty = !Object.keys(target.nodes).length;
  $('#tree-sum').innerHTML = !z ? '' : (most ? L`<div class="tree-count"><b>${pointsUsed(z)} of ${most.passive.most} points</b><span class="quiet small">Ascendancy ${z.ascendancy} of ${most.ascendancy.most}</span></div>` +
    `<div class="tree-progress"><i style="width:${Math.min(100, pointsUsed(z) / most.passive.most * 100)}%"></i></div>` : '') +
    (info.in_name ? L`<div class="small">No ascendancy is chosen yet, but the name of your build has ${esc(gameWord(info.in_name))} in it. <button class="button small" data-own-character>Edit character</button></div>`
      : z.ascendancy && !info.ascendancy ? L('<div class="small">The app does not know your ascendancy yet. <button class="button small" data-own-character>Enter it</button></div>') : '') + (!most || z.set1 || z.set2 ? `<div class="quiet small">${counterText(z)}</div>` : '') + pointLimit(z);
  $('#tree-open').innerHTML = targetEmpty || !info.open ? '' : info.open === 1 ? L('1 point missing') : L`${info.open} points missing`;
  let next = targetEmpty ? L('<div class="quiet small">No target tree yet. Read in a build file or a screenshot of the guide, or edit the target.</div>') + `<button class="button small" data-tree-tab="update">${L('Update tree')}</button>` +
      (info.guide_text ? L`<div class="small" style="margin-top:8px">The build file of your guide has no tree. This is what it says:</div>${buildNote(info.guide_text)}` : '')
    : (info.next || []).length ? info.next.map(k => nodeRow(k, true)).join('') : L('<div class="good">Target reached.</div>');
  if (info.later) next += info.later.amount === 1 ? L`<div class="quiet small">According to the guide, one more point follows, from level ${info.later.level}.</div>`
    : info.later.amount === 1 ? L`<div class="quiet small">According to the guide, 1 more point follows, from level ${info.later.level}.</div>`
    : L`<div class="quiet small">According to the guide, ${info.later.amount} more points follow, the first from level ${info.later.level}.</div>`;
  drawAgain($('#tree-next'), next);
  const ask = treeAsk(info.log);
  $('#tree-ask').hidden = !ask;
  drawAgain($('#tree-ask'), ask);
  drawAgain($('#tree-status'), ['current', 'target'].map(kind => {
    const b = treeOf(kind), log = kind === 'current' && info.log?.there ? info.log : null;
    return `<div class="tree-status-block"><div class="row"><span class="tree-title">${kind === 'current' ? L('Your tree') : L('Target · ') + esc(targetName(info.target_key, info.target_name))}</span>` +
      `<span class="value quiet small">${counterText(info.counts?.[kind])}</span></div>${kind === 'target' ? pointLimit(info.counts?.target) : ''}` +
      `<div class="quiet small">${b.changed ? L`As of ${date(b.changed)}` : L('still empty')}${b.source ? L(' · based on: ') + esc(LS(b.source)) : ''}` +
      `${b.edited ? L(' · edited in the app on ') + date(b.edited) : ''}${b.from_log && !LS(b.source || '').includes(LS('the game log')) ? L(' · points from the game until ') + date(b.from_log) : ''}</div>` +
      (log ? treeLog(log) : '') + '<span class="button-group">' +
      (log ? L('<button class="button small" data-log="rebuild" title="Builds the current tree from all points the log has for this character">Read from the game log</button>') : '') +
      (kind === 'target' ? L('<button class="button small" data-build-file title="A file for the build planner of the game (*.build). Many guides offer one">Build file</button>') : '') +
      `<button class="button small" data-screenshot="${kind}">${L('Screenshot')}</button>` +
      (kind === 'target' && !/^[1-6]$/.test(targetKey()) ? (info.final_target === targetKey()
        ? L('<span class="quiet small">Final target: used if your act has no target of its own</span>')
        : L('<button class="button small" data-target-action="final_target" title="This target is used if your act has none of its own (endgame)">Use as final target</button>')) +
        (targetKey().startsWith('e-') ? L('<button class="button small" data-target-action="rename">Rename</button><button class="button small" data-target-action="delete">Delete</button>') : '') : '') +
      `</span>${log ? treeLogLimits() : ''}</div>`;
  }).join('') + L`<details class="small tree-limits" ${stayOpen('tree-screenshot')}><summary>How a screenshot works</summary><div class="quiet">Open the tree in the game (P), then Win+Shift+S. Or paste an image here with Ctrl+V. The app recognises the paths that glow gold.</div></details>`);
  drawAgain($('#tree-diff'), targetEmpty ? L('<div class="quiet small">There is no comparison without a target tree.</div>') :
    L`<h4>Still missing (${(info.missing || []).length})</h4>${byNode(info.missing).map(k => nodeRow(k)).join('') || L('<div class="quiet small">nothing</div>')}` +
    L`<h4>Not in target (${(info.extra || []).length})</h4>${byNode(info.extra).map(k => nodeRow(k)).join('') || L('<div class="quiet small">nothing</div>')}`);
  if (window.pobTree) window.pobTree();
  searchTree();
  $('#tree-asc').textContent = [info.class, info.ascendancy?.name].filter(Boolean).map(n => TREE.classes?.[n] || n).join(' · ');
  drawTreeVersion();
}
// Is this the passive tree of the game as it is now? After a patch nobody should have to wonder. In the tree and in the settings
function treeVersion(t) {
  if (!t.version) return { text: '', old: false };
  if (t.version !== t.wanted) return { text: L`Version ${t.wanted} is not there yet. The app loads it at the start and tries again every six hours.`, old: true };
  if (t.ok === false) return { text: `${t.points.map(LS).join('; ')}. ${L('It comes with an update of the app.')}`, old: true };
  if (t.failed) return { text: uncheckedText([{ topic: 'Passive Tree' }]), old: false };
  return { text: t.ok ? L`The newest one from Grinding Gear Games · checked ${shortTime(t.time)}` : L('Not compared with the newest one from Grinding Gear Games yet'), old: false };
}
window.drawTreeVersion = () => {
  const t = S?.game_data?.tree || {}, { text, old } = treeVersion(t);
  $('#tree-from').textContent = t.version || L('not loaded yet');
  $('#tree-from-info').textContent = text;
  $('#tree-from-info').className = `${old ? 'note' : 'quiet'} small`;
  $('#tree-version').textContent = t.version ? L`Tree ${t.version}` : '';
  $('#tree-version').title = text;
  $('#tree-version').className = old ? 'note' : '';
};
const nodeCount = ids => { const n = new Map(); for (const k of ids) { const x = TREE.K[k]?.name || k; n.set(x, (n.get(x) || 0) + 1); } return [...n].map(([x, a]) => esc(x) + (a > 1 ? ` ×${a}` : '')).join(', '); };
const changedNodes = q => [[q.gone, '−', 'minus'], [q.new, '+', 'plus']].map(([ids, sign, cls]) => ids.length ? `<div class="small"><b class="${cls}">${sign}${ids.length}</b> ${nodeCount(ids)}</div>` : '').join('');
// Above the three parts, so that nobody misses it: open questions, what does not fit, a pasted image and the result of reading
function treeAsk(log) {
  const empty = !Object.keys(treeOf('current').nodes).length, q = log?.there ? log.question : null, choice = log?.there ? log.open_choice.slice(0, 4) : [];
  return (TREE.pasted ? L`<div class="tree-paste">Use the pasted image as <button class="button gold small" data-paste="current">Current</button>` +
      L`<button class="button gold small" data-paste="target">Target</button><button class="button small" data-paste="">Discard</button></div>` : '') +
    (TREE.message ? `<div id="tree-message" class="small">${TREE.message}</div>` : '') +
    (q?.ask ? L`<div class="tree-question"><b>Did you confirm this in the game?</b><div class="quiet small">Passive points changed on ${date(q.time)}</div>` + changedNodes(q) +
      L('<span class="button-group"><button class="button gold small" data-log="yes">Yes, confirmed</button><button class="button small" data-log="no">No, cancelled</button></span></div>') : '') +
    (log?.there && log.unsure.length ? `<div class="note small">${L`<b>Your tree needs a look.</b> You decided several times without closing the tree, and the game log does not say what you confirmed. Not certain: ${nodeCount(log.unsure)}. Compare them with the game, then correct your tree or read a screenshot.`}<br><span class="button-group"><button class="button gold small" data-screenshot="current">${L('Screenshot')}</button><button class="button small" data-log="right">${L('The tree is right')}</button></span></div>` : '') +
    (log?.there && log.lost.length ? L`<div class="note small">You set points in the game that have no connection to this tree: ${nodeCount(log.lost)}. Something is missing here. Read the tree from the game log or from a screenshot.</div>` : '') +
    (log?.there && !q?.ask && log.spent > log.possible && (log.on || treeOf('current').from_log) ? L`<div class="note small">This tree has ${log.spent} points, but your level and the quests you have ticked off give ${log.possible}. Is a quest not ticked off, or is the tree not right?</div>` : '') +
    (choice.length ? L('<div class="small"><b>Which attribute did you choose?</b></div>') + choice.map(k => `<div class="row small" data-node="${k}"><span data-place="${k}" tabindex="-1" role="button">${esc(TREE.K[k].name)}</span><span class="button-group">` +
      ['str', 'dex', 'int'].map(a => `<button class="button mini" data-attribute="${a}" value="${k}">${esc(ATTR_NAME[a])}</button>`).join('') + '</span></div>').join('') +
      (log.open_choice.length > 4 ? L`<div class="quiet small">${log.open_choice.length - 4} more after that.</div>` : '') : '') +
    (!empty || TREE.pasted || TREE.message ? '' : log?.there ? L('<div class="small">The game log may know your whole tree, then you need no screenshot.</div>') +
      L('<button class="button gold small" data-log="rebuild" title="Builds the current tree from all points the log has for this character">Read from the game log</button>')
      : `<div class="small">${L('Your tree is still empty.')}</div><button class="button gold small" data-tree-tab="update">${L('Update tree')}</button>`);
}
// Points without a proof in the log, except for those of the last change, which stand above it
function treeDoubts(log) {
  const named = log.doubtful.filter(k => ![...log.question?.new || [], ...log.question?.gone || []].includes(k));
  return !named.length ? '' : L`<div class="tree-last"><div class="quiet small">The log does not prove whether you have confirmed these points: ${nodeCount(named)}</div><button class="button small" data-log="right" title="You have compared your tree with the game">The tree is right</button></div>`;
}
// What the app knows from the game log, and the switch for it
const treeLog = log => (log.question && !log.question.ask ? L`<div class="tree-last"><div class="quiet small">Last change in the game, ${date(log.question.time)}</div>` + changedNodes(log.question) +
    L('<button class="button small" data-log="no" title="The app assumes that you have confirmed it, because the log does not say so.">I cancelled that</button></div>') : '') + treeDoubts(log) +
  (log.spent && log.spent <= log.possible ? L`<div class="quiet small">${log.spent} of ${log.possible} points set.</div>` : '') +
  L`<label class="small tree-follow" title="Points you set in the game appear here by themselves. The app reads them in the game log."><input type="checkbox" id="tree-follow" ${log.on ? 'checked' : ''}> <span>Take over points from the game</span></label>`;
const treeLogLimits = () => L`<details class="small tree-limits" ${stayOpen('tree-limits')}><summary>Known limits</summary><ul><li><b>Confirmed or cancelled:</b> the log has every click, but not whether you saved it. New points appear at once, and you can undo
      the last change. The app asks about points you take back. If you decide several times without closing the tree, it says which points are not certain.</li><li><b>Set and taken back:</b> if you do both without closing the tree, it looks like a wrong click, and the app leaves the point out.</li>
      <li><b>Attribute and weapon set:</b> they are not in the log. The app takes them from your target, otherwise it asks for the attribute.</li></ul></details>`;
async function askTreeLog(data) {
  try {
    await saveNow();  // your last clicks first
    const a = await api('/api/tree/log', { ...data, target: TREE.targetChoice || undefined });
    if (a.import) {
      rememberImport('current', a);
      TREE.message = L`<span class="good">${a.import.recognised} point${a.import.recognised === 1 ? '' : 's'} read from the game log.</span> ` + (a.import.added.length || a.import.removed.length
        ? L`+${a.import.added.length} new, −${a.import.removed.length} removed.` : L('Your tree was right already.'));
    }
    loaded(a);
    if (a.import) fitView();
  } catch (e) { TREE.message = `<span class="error">${esc(e.message)}</span>`; }
  renderTreePage(); draw();
}
const page = $('.tree-sidebar');
page.addEventListener('click', e => {
  const b = e.target.closest('[data-log], [data-attribute], [data-tree-tab]');
  if (!b) return;
  if (b.dataset.treeTab) return showTreeTab(b.dataset.treeTab);
  if (b.dataset.attribute) { changeTree('current', t => { t.attributes[b.value] = b.dataset.attribute; }); TREE.info.log.open_choice = TREE.info.log.open_choice.filter(k => k !== b.value); renderTreePage(); return; }
  busy(b);
  askTreeLog(b.dataset.log === 'rebuild' ? { rebuild: true } : b.dataset.log === 'right' ? { right: true } : { confirmed: b.dataset.log === 'yes' });
});
page.addEventListener('change', e => { if (e.target.id === 'tree-follow') askTreeLog({ on: e.target.checked }); });

// The row you point at or have reached with the keyboard is marked in the tree
const markRow = z => { const k = z ? z.dataset.node : null; if (k !== TREE.marked) { TREE.back = z?.dataset.back?.split(',') || null; TREE.marked = TREE.back ? null : k; hoverWay(TREE.back ? null : k, z?.dataset.way?.split(',')); } };
page.addEventListener('mouseover', e => markRow(e.target.closest('[data-node]')));
let markedByKeys = false;
page.addEventListener('focusin', e => { markedByKeys = e.target.matches('[data-place]:focus-visible'); if (markedByKeys) markRow(e.target.closest('[data-node]')); });
page.addEventListener('focusout', () => { if (markedByKeys) { markedByKeys = false; markRow(null); } });
for (const box of ['#tree-ask', '#tree-way', '#tree-next', '#tree-near', '#tree-diff']) arrowKeys($(box));
page.addEventListener('mouseleave', () => { TREE.marked = TREE.back = null; hoverWay(null); });
page.addEventListener('click', async e => {
  const take = e.target.closest('[data-take]');
  if (take) { allocate('current', take.dataset.take, targetNow()); return; }
  const shot = e.target.closest('[data-screenshot]');
  if (shot) {
    const kind = shot.dataset.screenshot, picture = await chooseScreenshot(kind === 'current'
      ? L('It should show your passive tree (P), zoomed out, with the starting point in the picture.')
      : L('It should show the passive tree of your guide.'));
    if (picture) readScreenshot(kind, picture, shot);
    return;
  }
  const paste = e.target.closest('[data-paste]');
  if (paste) { const image = TREE.pasted; TREE.pasted = null; if (paste.dataset.paste) return readScreenshot(paste.dataset.paste, { image }, paste); renderTreePage(); return; }
  const z = e.target.closest('[data-node]');
  if (z) centreOn(z.dataset.node);
});

async function readScreenshot(kind, picture, button) {
  const target = targetKey(), id = kind === 'target' ? target : kind;  // you can choose another target while it is reading
  TREE.message = L('<span class="thinking">Reading the passive tree from the image (about 10 seconds)</span>');
  renderTreePage();
  busy(button);
  try {
    await saveNow();  // your last clicks first
    const a = await api('/api/tree/screenshot', { ...picture, kind, target: kind === 'target' ? target : undefined });
    rememberImport(id, a);
    loaded(a);
    const name = k => TREE.K[k]?.name || k;
    const important = l => l.filter(k => ['notable', 'keystone'].includes(TREE.K[k]?.t)).map(name);
    const added = a.import.added, path = a.import.removed;
    TREE.message = L`<span class="good">${a.import.recognised} allocated node${a.import.recognised === 1 ? '' : 's'} recognised (${esc(LS(a.import.source))}).</span> ` +
      (added.length ? L`+${added.length} new${important(added).length ? ': ' + esc(important(added).join(', ')) : ''}. ` : L('No new nodes. ')) +
      (path.length ? L`−${path.length} removed${important(path).length ? ': ' + esc(important(path).join(', ')) : ''}. ` : '') +
      (kind === 'target' && !a.import.whole ? L('The screenshot shows only part of the target: only that area was replaced. ') : '') +
      L('Please maintain the ascendancy by hand (it is arranged differently in the screenshot).') +
      (a.import.guessed?.length ? L`<div class="warning small">⚠ Something covers the tree in the picture. The app can only guess these passives, please check them: ${esc(a.import.guessed.map(name).join(', '))}</div>` : '') +
      (a.import.apart ? L`<div class="warning small">⚠ Passives without a visible way to your start: ${a.import.apart}. They were left out. Take a picture that nothing covers.</div>` : '') +
      (a.import.jpeg ? L('<div class="warning small">⚠ This picture is a JPEG. It can lose thin lines, and with them passives. A screenshot with Win+Shift+S is better.</div>') : '') +
      (path.length >= 10 && path.length > .2 * Object.keys(a.import.before.nodes).length ? L('<div class="warning small">⚠ The picture has taken away a large part of your tree. If that is wrong, click “Undo”.</div>') : '');
    fitView(); draw();
  } catch (e) {
    TREE.message = `<span class="error">${esc(e.message)}</span>`;
  }
  renderTreePage();
}

// Image from the clipboard (Win+Shift+S, then Ctrl+V in the tree tab)
addEventListener('paste', e => {
  if (!$('#tab-tree').classList.contains('active')) return;
  const file = pastedPicture(e);
  if (!file) return;
  e.preventDefault();
  pictureData(file).then(image => { TREE.pasted = image; TREE.message = ''; renderTreePage(); }, sayWhy);
});

// ---------- Connection to app.js ----------
// The app loads the tree before the tab is opened, and only then the size of the view is known
function showWhole() { if (TREE.ready && !TREE.fits && size().w) { TREE.fits = true; fitView(); } }
window.showTree = () => { showWhole(); loadTree(); setTimeout(draw, 0); };
async function pollTree() {
  if (TREE.unsaved.size && !TREE.saveTimer) return saveNow();  // the last time it has failed
  if (!TREE.ready || !$('#tab-tree').classList.contains('active') || TREE.unsaved.size || document.hidden) return;
  const before = TREE.status;
  try {
    const a = await api(treePath());
    if (TREE.status !== before || TREE.unsaved.size) return;  // a click in the meantime is newer than this answer
    if (TREE.own !== ownTree(a)) return loadTree();
    if (JSON.stringify(a.status) !== JSON.stringify(TREE.status) || a.target_key !== TREE.info?.target_key || JSON.stringify(a.log) !== JSON.stringify(TREE.info?.log)) { loaded(a); renderTreePage(); draw(); }
  } catch { /* app not reachable: the header shows that already */ }
}
setInterval(pollTree, 3000);
if ($('#tab-tree').classList.contains('active')) window.showTree();
