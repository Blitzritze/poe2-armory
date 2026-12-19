'use strict';
// Passive tree: official tree from GGG (data and graphics from poe2-skilltree-export, only cached locally).
// Ist (current) = actually allocated, Ziel (target) = according to the guide. Editing as in the game: a click allocates the path,
// a click on an allocated node takes it back (and everything that is not connected any more).

const B = {
  K: null, pos: new Map(), sicht: [], kanten: [], nb: new Map(), gitter: new Map(),
  start: null, aszStart: null, asz: null, klasse: null, bgFrame: null,
  stand: null, info: null, img: {}, fr: {}, bereit: false, laedt: false,
  view: { cx: 0, cy: 0, z: 0.12 }, ansicht: 'vergleich', edit: null, art: 'haupt',
  suche: '', treffer: new Set(), hover: null, vorschau: [], markiert: null,
  undo: [], speichernT: null, speichertGerade: false, eingefuegt: null, meldung: '', zielWahl: null,
};
const GITTER = 400;
const SPRITE_NAMEN = ['skills', 'skills-disabled', 'frame'];
const FARBE = { haupt: '#e8c56b', set1: '#ef7560', set2: '#5fd18c', ziel: '#5aaaff', extra: '#ff9a3c' };
const ART_NAME = { haupt: L('Hauptpunkt'), set1: L('Waffenset 1'), set2: L('Waffenset 2') };
const ATTR_NAME = { str: L('Stärke'), dex: L('Geschick'), int: L('Intelligenz') };

const cv = $('#baum-canvas');
const ctx = cv.getContext('2d');

// ---------- Loading ----------
async function baumLaden() {
  if (B.laedt) return;
  B.laedt = true;
  try {
    let a = await api(baumPfad());
    B.stand = a.stand; B.info = a;
    if (!B.K) {
      $('#baum-laden').textContent = a.daten ? L('Lade Passivbaum …') : L('Lade die offiziellen Baumdaten von GGG (einmalig, ca. 7 MB) …');
      $('#baum-laden').hidden = false;
      const d = await ladeJson('/api/baum/daten');
      if (!a.klasse) { a = await api(baumPfad()); B.stand = a.stand; B.info = a; }
      vorbereiten(d, a);
      await Promise.all(SPRITE_NAMEN.concat(['background-' + B.klasse.toLowerCase()]).map(spriteLaden));
      $('#baum-laden').hidden = true;
      B.bereit = true;
      ansichtEinpassen();
    }
    renderBaumSeite();
    zeichnen();
  } catch (e) {
    $('#baum-laden').hidden = false;
    $('#baum-laden').textContent = L('Passivbaum nicht verfügbar: ') + e.message;
  } finally { B.laedt = false; }
}

async function spriteLaden(n) {
  const [meta, bild] = await Promise.all([
    ladeJson('/api/baum/datei?name=' + n + '.json'),
    new Promise((ok, fehl) => { const i = new Image(); i.onload = () => ok(i); i.onerror = fehl; i.src = '/api/baum/datei?name=' + n + '.webp'; }),
  ]);
  B.img[n] = bild;
  for (const [k, v] of Object.entries(meta.frames)) B.fr[k] = { ...v.frame, bild: n };
}

function vorbereiten(d, info) {
  B.K = d.knoten;
  B.klasse = info.klasse || 'Druid';
  B.start = info.start;
  B.asz = info.aszendenz;
  B.aszStart = B.asz ? B.asz.start : null;
  const klasse = d.klassen.find(c => c.name === B.klasse);
  const ai = klasse && B.asz ? klasse.aszendenzen.findIndex(a => a.id === B.asz.id) : -1;
  B.bgFrame = `class${B.klasse}:Class${ai + 1}`;
  // Your own ascendancy goes to the centre (as in the class image of the game), the others are hidden
  let ox = 0, oy = 0;
  if (B.asz) {
    const xs = [], ys = [];
    for (const k in B.K) if (B.K[k].a === B.asz.id) { xs.push(B.K[k].x); ys.push(B.K[k].y); }
    ox = -(Math.min(...xs) + Math.max(...xs)) / 2; oy = -(Math.min(...ys) + Math.max(...ys)) / 2;
  }
  B.sicht = [];
  for (const k in B.K) {
    const n = B.K[k];
    if (n.a && (!B.asz || n.a !== B.asz.id)) continue;
    const p = n.a ? [n.x + ox, n.y + oy] : [n.x, n.y];
    B.pos.set(k, p);
    B.sicht.push(k);
    const g = Math.floor(p[0] / GITTER) + ',' + Math.floor(p[1] / GITTER);
    if (!B.gitter.has(g)) B.gitter.set(g, []);
    B.gitter.get(g).push(k);
  }
  for (const e of d.kanten) {
    if (!B.pos.has(e[0]) || !B.pos.has(e[1])) continue;
    const n0 = B.K[e[0]], n1 = B.K[e[1]];
    const mitte = e.length > 2 ? (n0.a ? [e[2] + ox, e[3] + oy] : [e[2], e[3]]) : null;
    B.kanten.push({ a: e[0], b: e[1], m: mitte });
    if (n0.t === 'start' && e[0] !== B.start) continue;
    if (n1.t === 'start' && e[1] !== B.start) continue;
    if (!B.nb.has(e[0])) B.nb.set(e[0], []);
    if (!B.nb.has(e[1])) B.nb.set(e[1], []);
    B.nb.get(e[0]).push(e[1]); B.nb.get(e[1]).push(e[0]);
  }
}

// ---------- State ----------
// Target: per act (1–6), final tree or your own (“e-…”); without a choice the active target of your act
const baumPfad = () => '/api/baum' + (B.zielWahl ? '?ziel=' + B.zielWahl : '');
const zielKey = () => B.zielWahl || B.info?.ziel_key || 'ende';
function zielDict(k) {
  if (!B.stand) return { knoten: {}, attribute: {} };
  if (k === 'ende') return B.stand.ziel;
  B.stand.ziele = B.stand.ziele || {};
  return B.stand.ziele[k] || (B.stand.ziele[k] = { knoten: {}, attribute: {} });
}
const baumVon = art => art === 'ziel' ? zielDict(zielKey()) : (B.stand?.ist || { knoten: {}, attribute: {} });
function setzeBaum(art, b, k = zielKey()) {
  if (art === 'ist') B.stand.ist = b; else if (k === 'ende') B.stand.ziel = b; else B.stand.ziele[k] = b;
}
const aktivBaum = () => B.ansicht === 'ziel' ? 'ziel' : 'ist';
const istVerteilt = (art, k) => k === B.start || k === B.aszStart || !!baumVon(art).knoten[k];

function wegZu(art, ziel) {
  // shortest path from the allocated tree (or the start) to the node, via nodes that are not allocated
  const kn = baumVon(art).knoten;
  const istAsz = !!B.K[ziel].a;
  const quellen = Object.keys(kn).filter(k => !!B.K[k].a === istAsz).concat(istAsz ? [B.aszStart] : [B.start]);
  const vor = new Map(quellen.map(q => [q, null]));
  const schlange = [...quellen];
  while (schlange.length) {
    const x = schlange.shift();
    if (x === ziel) break;
    for (const y of B.nb.get(x) || []) {
      if (vor.has(y) || B.K[y].t === 'start' || B.K[y].t === 'asz-start') continue;
      vor.set(y, x); schlange.push(y);
    }
  }
  if (!vor.has(ziel)) return [];
  const weg = [];
  for (let x = ziel; x !== null && !(x in kn) && x !== B.start && x !== B.aszStart; x = vor.get(x)) weg.push(x);
  return weg.reverse();
}

function verbunden(kn) {
  const ok = new Set();
  for (const s of [B.start, B.aszStart]) {
    if (!s) continue;
    const q = [s];
    while (q.length) {
      const x = q.shift();
      for (const y of B.nb.get(x) || []) if (kn[y] && !ok.has(y)) { ok.add(y); q.push(y); }
    }
  }
  return ok;
}

function merkeUndo(art) {
  const b = baumVon(art);
  B.undo.push({ art, ziel: zielKey(), knoten: { ...b.knoten }, attribute: { ...b.attribute } });
  if (B.undo.length > 50) B.undo.shift();
  $('#baum-undo').disabled = false;
}

function aendern(art, fn) {
  merkeUndo(art);
  const b = baumVon(art);
  fn(b);
  setzeBaum(art, b);
  speichernBald(art, zielKey());
  renderBaumSeite(); zeichnen();
}

function verteilen(art, k) {
  const weg = wegZu(art, k);
  if (!weg.length) return;
  aendern(art, b => { for (const x of weg) b.knoten[x] = B.K[x].a ? 'haupt' : B.art; });
}

function entfernen(art, k) {
  aendern(art, b => {
    delete b.knoten[k];
    const ok = verbunden(b.knoten);
    for (const x of Object.keys(b.knoten)) if (!ok.has(x)) delete b.knoten[x];
    for (const x of Object.keys(b.attribute)) if (!b.knoten[x]) delete b.attribute[x];
  });
}

function speichernBald(art, k) {
  clearTimeout(B.speichernT);
  B.speichernT = setTimeout(() => speichern(art, k), 700);
}
async function speichern(art, k) {
  B.speichernT = null; B.speichertGerade = true;
  try {
    const b = art === 'ziel' ? zielDict(k) : B.stand.ist;
    let a = await api('/api/baum', { art, knoten: b.knoten, attribute: b.attribute, ziel: art === 'ziel' ? k : undefined });
    if (B.zielWahl && a.ziel_key !== B.zielWahl) a = await api(baumPfad());
    if (!B.speichernT) { B.stand = a.stand; B.info = a; renderBaumSeite(); zeichnen(); }
  } catch (e) { B.meldung = L('Speichern fehlgeschlagen: ') + e.message; renderBaumSeite(); }
  finally { B.speichertGerade = false; }
}

$('#baum-undo').addEventListener('click', () => {
  const u = B.undo.pop();
  if (!u) return;
  const alt = u.art === 'ziel' ? zielDict(u.ziel) : B.stand.ist;
  setzeBaum(u.art, { ...alt, knoten: u.knoten, attribute: u.attribute }, u.ziel);
  speichernBald(u.art, u.ziel);
  $('#baum-undo').disabled = !B.undo.length;
  renderBaumSeite(); zeichnen();
});

// ---------- View ----------
function groesse() {
  const r = cv.getBoundingClientRect(), dpr = devicePixelRatio || 1;
  const w = Math.max(1, Math.round(r.width * dpr)), h = Math.max(1, Math.round(r.height * dpr));
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  return { w: r.width, h: r.height, dpr };
}
const zuBild = (x, y, g) => [(x - B.view.cx) * B.view.z + g.w / 2, (y - B.view.cy) * B.view.z + g.h / 2];
const zuBaum = (sx, sy, g) => [(sx - g.w / 2) / B.view.z + B.view.cx, (sy - g.h / 2) / B.view.z + B.view.cy];

function ansichtEinpassen(ids) {
  const menge = ids || [...Object.keys(baumVon('ist').knoten), ...Object.keys(baumVon('ziel').knoten), B.start].filter(k => B.pos.has(k) && !B.K[k].a);
  if (!menge.length) return;
  const xs = menge.map(k => B.pos.get(k)[0]), ys = menge.map(k => B.pos.get(k)[1]);
  const g = groesse();
  const x0 = Math.min(...xs, 0), x1 = Math.max(...xs, 0), y0 = Math.min(...ys, 0), y1 = Math.max(...ys, 0);
  B.view.cx = (x0 + x1) / 2; B.view.cy = (y0 + y1) / 2;
  B.view.z = Math.min(0.45, Math.max(0.02, Math.min(g.w / (x1 - x0 + 1600), g.h / (y1 - y0 + 1600))));
}
function zentriere(k) {
  const p = B.pos.get(k); if (!p) return;
  B.view.cx = p[0]; B.view.cy = p[1]; B.view.z = Math.max(B.view.z, 0.16); zeichnen();
}

// ---------- Drawing ----------
const RADIUS = { normal: 51, attribut: 51, notable: 76, jewel: 76, keystone: 109, start: 70, 'asz-start': 45 };
function radius(k) { const n = B.K[k]; return n.a ? (n.t === 'notable' ? 103 : n.t === 'asz-start' ? 45 : 80) : RADIUS[n.t] || 51; }

function rahmen(k, an, kann) {
  const n = B.K[k], s = an ? 'Allocated' : kann ? 'CanAllocate' : 'Unallocated';
  if (n.t === 'asz-start') return 'frame:AscendancyStartNode';
  if (n.a) return `frame:AscendancyFrame${n.t === 'notable' ? 'Notable' : 'Normal'}${s}`;
  if (n.t === 'notable') return `frame:NotableFrame${s}`;
  if (n.t === 'keystone') return `frame:KeystoneFrame${s}`;
  if (n.t === 'jewel') return `frame:JewelFrame${s}`;
  return an ? 'frame:PSSkillFrameActive' : kann ? 'frame:PSSkillFrameHighlighted' : 'frame:PSSkillFrame';
}
function symbol(k, an) {
  const n = B.K[k], art = n.t === 'keystone' ? 'keystone' : n.t === 'notable' ? 'notable' : 'normal';
  const zustand = an ? 'Active' : 'Inactive';
  for (const a of [art, 'notable', 'normal', 'keystone']) {
    const f = B.fr[`${a}${zustand}:${n.i}`];
    if (f) return f;
  }
  return null;
}
function sprite(f, x, y, d) {
  if (!f) return false;
  ctx.drawImage(B.img[f.bild], f.x, f.y, f.w, f.h, x - d / 2, y - d / 2, d, d);
  return true;
}
function kantePfad(e, g) {
  const [ax, ay] = B.pos.get(e.a), [bx, by] = B.pos.get(e.b);
  const [sx, sy] = zuBild(ax, ay, g);
  if (!e.m) { const [tx, ty] = zuBild(bx, by, g); ctx.moveTo(sx, sy); ctx.lineTo(tx, ty); return; }
  const [cx, cy] = e.m, r = Math.hypot(ax - cx, ay - cy);
  const w1 = Math.atan2(ay - cy, ax - cx), w2 = Math.atan2(by - cy, bx - cx);
  let dw = w2 - w1; while (dw > Math.PI) dw -= 2 * Math.PI; while (dw < -Math.PI) dw += 2 * Math.PI;
  const [mx, my] = zuBild(cx, cy, g);
  ctx.moveTo(sx, sy); ctx.arc(mx, my, r * B.view.z, w1, w1 + dw, dw < 0);
}

function zeichnen() {
  if (!B.bereit) return;
  cancelAnimationFrame(zeichnen.f);
  zeichnen.f = requestAnimationFrame(zeichnenJetzt);
}
function zeichnenJetzt() {
  const g = groesse(), z = B.view.z;
  ctx.setTransform(g.dpr, 0, 0, g.dpr, 0, 0);
  ctx.clearRect(0, 0, g.w, g.h);
  const [bx0, by0] = zuBaum(-150, -150, g), [bx1, by1] = zuBaum(g.w + 150, g.h + 150, g);
  const imBild = k => { const p = B.pos.get(k); return p[0] > bx0 && p[0] < bx1 && p[1] > by0 && p[1] < by1; };

  // image of the class in the centre
  const bg = B.fr[B.bgFrame];
  if (bg) { const [mx, my] = zuBild(0, 0, g); ctx.globalAlpha = 0.85; sprite(bg, mx, my, 3000 * z); ctx.globalAlpha = 1; }

  const vergleich = B.ansicht === 'vergleich', haupt = aktivBaum();
  const hk = baumVon(haupt).knoten, zk = baumVon('ziel').knoten, ik = baumVon('ist').knoten;
  const an = k => k === B.start || k === B.aszStart || !!hk[k];
  const zielHat = k => k === B.start || k === B.aszStart || !!zk[k];
  const zielLeer = !Object.keys(zk).length;

  // edges, grouped by style
  const gruppen = { basis: [], haupt: [], set1: [], set2: [], ziel: [], vorschau: [] };
  const vorschau = new Set(B.vorschau);
  for (const e of B.kanten) {
    if (!imBild(e.a) && !imBild(e.b)) continue;
    if (an(e.a) && an(e.b)) {
      const art = hk[e.a] && hk[e.a] !== 'haupt' ? hk[e.a] : hk[e.b] && hk[e.b] !== 'haupt' ? hk[e.b] : 'haupt';
      gruppen[art].push(e);
    } else if ((vorschau.has(e.a) || an(e.a)) && (vorschau.has(e.b) || an(e.b)) && (vorschau.has(e.a) || vorschau.has(e.b))) gruppen.vorschau.push(e);
    else if (vergleich && zielHat(e.a) && zielHat(e.b)) gruppen.ziel.push(e);
    else gruppen.basis.push(e);
  }
  const strich = (liste, farbe, breite, gestrichelt) => {
    if (!liste.length) return;
    ctx.beginPath(); for (const e of liste) kantePfad(e, g);
    ctx.strokeStyle = farbe; ctx.lineWidth = breite; ctx.setLineDash(gestrichelt || []); ctx.stroke();
  };
  ctx.lineCap = 'round';
  strich(gruppen.basis, 'rgba(126,108,78,0.55)', Math.max(0.8, 11 * z));
  strich(gruppen.ziel, FARBE.ziel, Math.max(1.4, 16 * z), [Math.max(4, 60 * z), Math.max(3, 40 * z)]);
  strich(gruppen.vorschau, 'rgba(255,255,255,0.75)', Math.max(1.6, 18 * z), [Math.max(3, 30 * z), Math.max(3, 30 * z)]);
  ctx.shadowColor = 'rgba(255,200,90,0.55)'; ctx.shadowBlur = 8;
  for (const art of ['haupt', 'set1', 'set2']) strich(gruppen[art], haupt === 'ziel' && art === 'haupt' ? FARBE.haupt : FARBE[art], Math.max(2.2, 24 * z));
  ctx.shadowBlur = 0; ctx.setLineDash([]);

  // nodes
  const detail = z > 0.055;
  const kann = new Set();
  if (B.edit) for (const k of Object.keys(baumVon(B.edit).knoten).concat([B.start, B.aszStart])) for (const y of B.nb.get(k) || []) kann.add(y);
  for (const k of B.sicht) {
    if (!imBild(k)) continue;
    const n = B.K[k], [x, y] = zuBild(...B.pos.get(k), g), r = radius(k) * z, aktiv = an(k);
    if (n.t === 'start') {
      ctx.beginPath(); ctx.arc(x, y, Math.max(2.5, 46 * z), 0, 7);
      ctx.fillStyle = k === B.start ? '#f3d27a' : '#3b3326'; ctx.fill();
      continue;
    }
    if (!detail) {
      ctx.beginPath(); ctx.arc(x, y, Math.max(1.2, r * 0.55), 0, 7);
      ctx.fillStyle = aktiv ? (FARBE[hk[k]] || FARBE.haupt) : n.t === 'notable' || n.t === 'keystone' ? '#8a7a5c' : '#4b4335';
      ctx.fill();
    } else {
      if (!sprite(symbol(k, aktiv), x, y, (n.t === 'keystone' ? 136 : n.t === 'notable' || n.a ? 98 : 68) * z)) {
        ctx.beginPath(); ctx.arc(x, y, r * 0.62, 0, 7); ctx.fillStyle = aktiv ? '#5a4a2a' : '#1d1912'; ctx.fill();
      }
      sprite(B.fr[rahmen(k, aktiv, B.edit && kann.has(k) && !aktiv)], x, y, r * 2);
    }
    // markings
    const ring = (farbe, f = 1.18, breite = 2.4) => { ctx.beginPath(); ctx.arc(x, y, Math.max(4, r * f), 0, 7); ctx.strokeStyle = farbe; ctx.lineWidth = breite; ctx.stroke(); };
    if (vergleich && !zielLeer && zk[k] && !ik[k]) ring(FARBE.ziel);
    if (vergleich && !zielLeer && ik[k] && !zk[k]) ring(FARBE.extra);
    if (aktiv && hk[k] && hk[k] !== 'haupt' && !detail) ring(FARBE[hk[k]], 1.1, 1.5);
    if (B.treffer.has(k)) { ctx.shadowColor = '#ffe066'; ctx.shadowBlur = 12; ring('#ffe066', 1.35, 3); ctx.shadowBlur = 0; }
    if (k === B.markiert) ring('#7ff7ff', 1.45, 3);
    if (k === B.hover) ring('rgba(255,255,255,0.9)', 1.25, 2);
  }
}

// ---------- Mouse ----------
function knotenBei(sx, sy) {
  const g = groesse(), [x, y] = zuBaum(sx, sy, g);
  const gx = Math.floor(x / GITTER), gy = Math.floor(y / GITTER);
  let best = null, bd = Infinity;
  for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) {
    for (const k of B.gitter.get((gx + i) + ',' + (gy + j)) || []) {
      const p = B.pos.get(k), d = Math.hypot(p[0] - x, p[1] - y);
      if (d < radius(k) * 1.1 + 6 / B.view.z && d < bd && B.K[k].t !== 'start') { best = k; bd = d; }
    }
  }
  return best;
}

function knotenTip(k) {
  const n = B.K[k], ik = baumVon('ist'), zk = baumVon('ziel');
  const typ = { notable: 'Notable', keystone: 'Keystone', jewel: L('Juwel-Sockel'), attribut: L('Attribut'), 'asz-start': L('Aszendenz') }[n.t] || '';
  const zeilen = n.s.map(s => `<div class="tt-mod">${esc(s).replace(/\n/g, '<br>')}</div>`).join('');
  const st = [];
  st.push(ik.knoten[k] ? L`Ist: verteilt${ik.knoten[k] !== 'haupt' ? ' (' + ART_NAME[ik.knoten[k]] + ')' : ''}` : L('Ist: nicht verteilt'));
  if (Object.keys(zk.knoten).length) st.push(zk.knoten[k] ? L('Ziel: ja') : L('Ziel: nein'));
  const wahl = (B.edit ? baumVon(B.edit) : ik).attribute[k];
  if (n.t === 'attribut' && wahl) st.push(L('Gewählt: ') + ATTR_NAME[wahl]);
  if (B.edit) st.push(n.t === 'attribut' ? L('Klick: verteilen/entfernen · Rechtsklick: Attribut wählen') : L('Klick: verteilen/entfernen'));
  else st.push(L('Rechtsklick: im Wiki öffnen'));
  return `<div class="tt baum-tt ${n.t}${n.a ? ' asz' : ''}"><div class="tt-kopf"><div class="tt-name">${esc(n.n)}</div>` +
    (typ ? `<div class="baum-typ">${typ}</div>` : '') + `</div><div class="tt-rumpf">${zeilen}` +
    `<div class="tt-trenner"></div><div class="tt-grau klein">${st.map(esc).join('<br>')}</div></div></div>`;
}

let ziehen = null;
cv.addEventListener('mousedown', e => { if (e.button === 0) ziehen = { x: e.clientX, y: e.clientY, cx: B.view.cx, cy: B.view.cy, bewegt: false }; });
addEventListener('mousemove', e => {
  if (!ziehen) return;
  const dx = e.clientX - ziehen.x, dy = e.clientY - ziehen.y;
  if (Math.abs(dx) + Math.abs(dy) > 4) ziehen.bewegt = true;
  if (ziehen.bewegt) { B.view.cx = ziehen.cx - dx / B.view.z; B.view.cy = ziehen.cy - dy / B.view.z; tip.style.display = 'none'; zeichnen(); }
});
addEventListener('mouseup', e => {
  if (!ziehen) return;
  const war = ziehen; ziehen = null;
  if (war.bewegt || e.target !== cv || !B.edit) return;
  const r = cv.getBoundingClientRect(), k = knotenBei(e.clientX - r.left, e.clientY - r.top);
  if (!k || B.K[k].t === 'start' || B.K[k].t === 'asz-start') return;
  if (baumVon(B.edit).knoten[k]) entfernen(B.edit, k); else verteilen(B.edit, k);
  B.vorschau = []; tip.style.display = 'none';
});
cv.addEventListener('mousemove', e => {
  if (ziehen?.bewegt || !B.bereit) return;
  const r = cv.getBoundingClientRect(), k = knotenBei(e.clientX - r.left, e.clientY - r.top);
  if (k !== B.hover) {
    B.hover = k;
    B.vorschau = B.edit && k && !baumVon(B.edit).knoten[k] ? wegZu(B.edit, k) : [];
    zeichnen();
  }
  if (k) zeigeTip(e, knotenTip(k)); else tip.style.display = 'none';
});
cv.addEventListener('mouseleave', () => { B.hover = null; B.vorschau = []; tip.style.display = 'none'; zeichnen(); });
cv.addEventListener('wheel', e => {
  e.preventDefault();
  const g = groesse(), r = cv.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
  const [x, y] = zuBaum(sx, sy, g);
  B.view.z = Math.min(0.6, Math.max(0.015, B.view.z * Math.exp(-e.deltaY * 0.0015)));
  B.view.cx = x - (sx - g.w / 2) / B.view.z; B.view.cy = y - (sy - g.h / 2) / B.view.z;
  zeichnen();
}, { passive: false });
cv.addEventListener('contextmenu', e => {
  e.preventDefault();
  const r = cv.getBoundingClientRect(), k = knotenBei(e.clientX - r.left, e.clientY - r.top);
  if (!B.edit) { if (k && B.K[k].n) window.open(wikiUrl(B.K[k].n), '_blank'); return; }
  if (!k || B.K[k].t !== 'attribut' || !baumVon(B.edit).knoten[k]) return;
  const reihe = [undefined, 'str', 'dex', 'int'];
  aendern(B.edit, b => {
    const n = reihe[(reihe.indexOf(b.attribute[k]) + 1) % reihe.length];
    if (n) b.attribute[k] = n; else delete b.attribute[k];
  });
  zeigeTip(e, knotenTip(k));
});
new ResizeObserver(() => zeichnen()).observe(cv);

// ---------- Toolbars ----------
function segment(sel, attr, wert) { $$(sel + ' button').forEach(b => b.classList.toggle('aktiv', b.dataset[attr] === wert)); }
$('#baum-ansicht').addEventListener('click', e => {
  const b = e.target.closest('[data-ansicht]'); if (!b) return;
  B.ansicht = b.dataset.ansicht; segment('#baum-ansicht', 'ansicht', B.ansicht); zeichnen();
});
$('#baum-edit').addEventListener('click', e => {
  const b = e.target.closest('[data-edit]'); if (!b) return;
  B.edit = B.edit === b.dataset.edit ? null : b.dataset.edit;
  if (B.edit) { B.ansicht = B.edit === 'ziel' ? 'ziel' : 'vergleich'; segment('#baum-ansicht', 'ansicht', B.ansicht); }
  segment('#baum-edit', 'edit', B.edit);
  $('#baum-art').hidden = !B.edit;
  cv.classList.toggle('bearbeiten', !!B.edit);
  zeichnen();
});
$('#baum-art').addEventListener('click', e => {
  const b = e.target.closest('[data-art]'); if (!b) return;
  B.art = b.dataset.art; segment('#baum-art', 'art', B.art);
});
$('#baum-suche').addEventListener('input', e => {
  B.suche = e.target.value.trim().toLowerCase();
  B.treffer = new Set();
  if (B.suche.length >= 2 && B.K) for (const k of B.sicht) {
    const n = B.K[k];
    if (n.t !== 'start' && (n.n.toLowerCase().includes(B.suche) || n.s.some(s => s.toLowerCase().includes(B.suche)))) B.treffer.add(k);
  }
  $('#baum-treffer').textContent = B.suche.length >= 2 ? L`${B.treffer.size} Treffer` : '';
  zeichnen();
});
$('#baum-einpassen').addEventListener('click', () => { ansichtEinpassen(); zeichnen(); });
function renderZielWahl() {
  const info = B.info || {}, liste = info.ziele_liste || [];
  const name = k => LS((liste.find(z => z.key === k) || {}).name) || L('Endbaum');
  const opt = z => L`<option value="${z.key}" ${B.zielWahl === z.key ? 'selected' : ''}>Ziel: ${esc(LS(z.name))}` +
    `${z.key === info.endziel ? L(' (Endziel)') : ''}${z.gefuellt ? ' ✓' : L(' (leer)')}</option>`;
  $('#baum-ziel').innerHTML = L`<option value="auto">Ziel: automatisch (${esc(name(info.ziel_aktiv))})</option>` +
    L`<optgroup label="Akte">${liste.filter(z => /^[1-6]$/.test(z.key)).map(opt).join('')}</optgroup>` +
    L`<optgroup label="Endgame">${liste.filter(z => !/^[1-6]$/.test(z.key)).map(opt).join('')}</optgroup>` +
    L('<option value="neu">＋ Eigenes Ziel anlegen …</option>');
  if (!B.zielWahl) $('#baum-ziel').value = 'auto';
}
async function zielVerwalten(daten) {
  try {
    const a = await api('/api/baum/ziele', daten);
    B.zielWahl = daten.aktion === 'loeschen' ? null : (a.ziel_key || B.zielWahl);
    B.stand = a.stand; B.info = daten.aktion === 'loeschen' ? await api(baumPfad()) : a;
    renderBaumSeite(); zeichnen();
  } catch (err) { alert(err.message); renderZielWahl(); }
}
$('#baum-ziel').addEventListener('change', async e => {
  if (e.target.value === 'neu') {
    const name = prompt(L('Name des eigenen Ziels, z. B. „Endgame günstig“ oder „Endgame teuer“:'));
    if (!name || !name.trim()) return renderZielWahl();
    const vorlage = zielKey();
    const kopie = confirm(L`Mit dem Baum von „${LS(B.info?.ziel_name) || L('Endbaum')}“ als Startpunkt anlegen?\n(Abbrechen = leer anlegen)`);
    return zielVerwalten({ aktion: 'neu', name: name.trim(), kopie_von: kopie ? vorlage : null });
  }
  B.zielWahl = e.target.value === 'auto' ? null : e.target.value;
  const a = await api(baumPfad()); B.stand = a.stand; B.info = a; renderBaumSeite(); zeichnen();
});
$('#baum-stand').addEventListener('click', e => {
  const b = e.target.closest('[data-ziel-aktion]');
  if (!b) return;
  const key = zielKey(), a = b.dataset.zielAktion;
  if (a === 'umbenennen') { const n = prompt(L('Neuer Name:'), B.info?.ziel_name || ''); if (n && n.trim()) zielVerwalten({ aktion: a, key, name: n.trim() }); }
  else if (a === 'loeschen') { if (confirm(L`Eigenes Ziel „${B.info?.ziel_name}“ löschen?`)) zielVerwalten({ aktion: a, key }); }
  else zielVerwalten({ aktion: 'endziel', key });
});

// ---------- Sidebar ----------
function knotenZeile(k, mitKnopf) {
  const n = B.K[k], s = n.s[0] || '';
  return `<div class="baum-zeile" data-knoten="${k}"><span class="baum-punkt ${n.t}${n.a ? ' asz' : ''}"></span>` +
    `<span class="baum-name"><b>${esc(n.n)}</b>${s ? `<span class="leise klein">${esc(s.split('\n')[0])}</span>` : ''}</span>` +
    (mitKnopf ? L`<button class="knopf mini" data-nehmen="${k}" title="Als verteilt in den Ist-Baum übernehmen">✓</button>` : '') + '</div>';
}
function zaehlerText(z) {
  if (!z) return '';
  return [L`${z.haupt} Haupt`, z.set1 ? L`${z.set1} Set 1` : '', z.set2 ? L`${z.set2} Set 2` : '', L`${z.aszendenz} Aszendenz`].filter(Boolean).join(' · ');
}
const datum = s => s ? zeitKurz(s) : '';
function renderBaumSeite() {
  if (!B.stand || !B.info) return;
  renderZielWahl();
  const info = B.info, ist = baumVon('ist'), ziel = baumVon('ziel');
  const zielLeer = !Object.keys(ziel.knoten).length;
  $('#baum-naechste').innerHTML = zielLeer ? L('<div class="leise klein">Noch kein Ziel-Baum. Lies einen Screenshot vom Guide ein oder bearbeite das Ziel.</div>')
    : (info.naechste || []).length ? info.naechste.map(k => knotenZeile(k, true)).join('') + L`<div class="leise klein">${info.offen} Ziel-Punkte fehlen noch.</div>`
      : L('<div class="gut">Ziel erreicht.</div>');
  $('#baum-stand').innerHTML = ['ist', 'ziel'].map(art => {
    const b = baumVon(art);
    return `<div class="baum-standblock"><div class="zeile"><span class="baum-titel">${art === 'ist' ? L('Ist') : L('Ziel · ') + esc(LS(info.ziel_name) || L('Endbaum'))}</span>` +
      `<span class="wert">${zaehlerText(info.zaehler?.[art])}</span></div>` +
      `<div class="leise klein">${b.geaendert ? L`Stand ${datum(b.geaendert)}` : L('noch leer')}${b.quelle ? L(' · Grundlage: ') + esc(LS(b.quelle)) : ''}` +
      `${b.bearbeitet ? L(' · in der App angepasst am ') + datum(b.bearbeitet) : ''}</div>` +
      L`<span class="knopfgruppe"><button class="knopf klein" data-screenshot="${art}">Screenshot → ${art === 'ist' ? L('Ist') : L('Ziel')}</button>` +
      (art === 'ziel' && !/^[1-6]$/.test(zielKey()) ? (info.endziel === zielKey()
        ? L('<span class="leise klein">Endziel: gilt, wenn es für deinen Akt kein eigenes Ziel gibt</span>')
        : L('<button class="knopf klein" data-ziel-aktion="endziel" title="Dieses Ziel gilt, wenn es für deinen Akt kein eigenes gibt (Endgame)">Als Endziel nutzen</button>')) +
        (zielKey().startsWith('e-') ? L('<button class="knopf klein" data-ziel-aktion="umbenennen">Umbenennen</button><button class="knopf klein" data-ziel-aktion="loeschen">Löschen</button>') : '') : '') +
      '</span></div>';
  }).join('') + (B.eingefuegt ? L`<div class="baum-einfuegen">Eingefügtes Bild übernehmen als <button class="knopf gold klein" data-einfuegen="ist">Ist</button>` +
    L`<button class="knopf gold klein" data-einfuegen="ziel">Ziel</button><button class="knopf klein" data-einfuegen="">Verwerfen</button></div>` : '') +
    `<div id="baum-meldung" class="klein">${B.meldung}</div>`;
  $('#baum-diff').innerHTML = zielLeer ? L('<div class="leise klein">Ohne Ziel-Baum gibt es keinen Vergleich.</div>') :
    L`<h4>Fehlt noch (${(info.fehlend || []).length})</h4>${(info.fehlend || []).map(k => knotenZeile(k)).join('') || L('<div class="leise klein">nichts</div>')}` +
    L`<h4>Nicht im Ziel (${(info.extra || []).length})</h4>${(info.extra || []).map(k => knotenZeile(k)).join('') || L('<div class="leise klein">nichts</div>')}`;
  $('#baum-asz').textContent = info.aszendenz ? `${info.klasse} · ${info.aszendenz.name}` : (info.klasse || '');
}
const seite = $('.baum-seite');
seite.addEventListener('mouseover', e => { const z = e.target.closest('[data-knoten]'); const k = z ? z.dataset.knoten : null; if (k !== B.markiert) { B.markiert = k; zeichnen(); } });
seite.addEventListener('mouseleave', () => { B.markiert = null; zeichnen(); });
seite.addEventListener('click', async e => {
  const nehmen = e.target.closest('[data-nehmen]');
  if (nehmen) { verteilen('ist', nehmen.dataset.nehmen); return; }
  const shot = e.target.closest('[data-screenshot]');
  if (shot) return screenshotEinlesen(shot.dataset.screenshot, null, shot);
  const ein = e.target.closest('[data-einfuegen]');
  if (ein) { const bild = B.eingefuegt; B.eingefuegt = null; if (ein.dataset.einfuegen) return screenshotEinlesen(ein.dataset.einfuegen, bild, ein); renderBaumSeite(); return; }
  const z = e.target.closest('[data-knoten]');
  if (z) zentriere(z.dataset.knoten);
});

async function screenshotEinlesen(art, bild, knopf) {
  B.meldung = L('<span class="denkt">Lese den Passivbaum aus dem Bild (ca. 10 Sekunden)</span>');
  renderBaumSeite();
  if (knopf) knopf.disabled = true;
  try {
    const a = await api('/api/baum/screenshot', { art, bild, ziel: art === 'ziel' ? zielKey() : undefined });
    const vorher = a.import.vorher;
    B.undo.push({ art, ziel: zielKey(), knoten: Object.fromEntries(vorher.map(k => [k, baumVon(art).knoten[k] || 'haupt'])), attribute: { ...baumVon(art).attribute } });
    $('#baum-undo').disabled = false;
    B.stand = a.stand; B.info = a;
    const name = k => B.K[k]?.n || k;
    const wichtig = l => l.filter(k => ['notable', 'keystone'].includes(B.K[k]?.t)).map(name);
    const dazu = a.import.dazu, weg = a.import.weg;
    B.meldung = L`<span class="gut">${a.import.erkannt} verteilte Knoten erkannt (${esc(LS(a.import.quelle))}).</span> ` +
      (dazu.length ? L`+${dazu.length} neu${wichtig(dazu).length ? ': ' + esc(wichtig(dazu).join(', ')) : ''}. ` : L('Keine neuen Knoten. ')) +
      (weg.length ? L`−${weg.length} entfernt${wichtig(weg).length ? ': ' + esc(wichtig(weg).join(', ')) : ''}. ` : '') +
      (art === 'ziel' && !a.import.ganz ? L('Der Screenshot zeigt nur einen Teil des Ziels: ersetzt wurde nur dieser Bereich. ') : '') +
      L('Aszendenz bitte von Hand pflegen (im Screenshot anders angeordnet).');
    ansichtEinpassen(); zeichnen();
  } catch (e) {
    B.meldung = `<span class="fehler">${esc(e.message)}</span>`;
  }
  renderBaumSeite();
}

// Image from the clipboard (Win+Shift+S, then Ctrl+V in the tree tab)
addEventListener('paste', e => {
  if (!$('#tab-baum').classList.contains('aktiv')) return;
  const datei = [...(e.clipboardData?.files || [])].find(f => f.type.startsWith('image/'));
  if (!datei) return;
  e.preventDefault();
  const r = new FileReader();
  r.onload = () => { B.eingefuegt = r.result; B.meldung = ''; renderBaumSeite(); };
  r.readAsDataURL(datei);
});

// ---------- Connection to app.js ----------
window.baumZeigen = () => { baumLaden(); setTimeout(zeichnen, 0); };
setInterval(async () => {
  if (!B.bereit || !$('#tab-baum').classList.contains('aktiv') || B.speichernT || B.speichertGerade || document.hidden) return;
  try {
    const a = await api(baumPfad());
    if (JSON.stringify(a.stand) !== JSON.stringify(B.stand) || a.ziel_key !== B.info?.ziel_key) { B.stand = a.stand; B.info = a; renderBaumSeite(); zeichnen(); }
  } catch { /* app not reachable: the header shows that already */ }
}, 3000);
if ($('#tab-baum').classList.contains('aktiv')) window.baumZeigen();
