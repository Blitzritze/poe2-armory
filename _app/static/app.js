'use strict';
// PoE 2 Armory – interface. All data comes from the local server (127.0.0.1).
// Principle: every piece of information is in exactly one place.
//   Character = values (character panel) + gear (inventory) + build overview (only what is missing there)
//   Stash = stash   Loot = new items   Advisor = AI, goals, quests   Archive = history and files

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = n => (Math.round(n * 10) / 10).toLocaleString(Language.locale);
const ELEM = { fire: L('Feuer'), cold: L('Kälte'), lightning: L('Blitz'), chaos: L('Chaos') };
const ATTR = { str: 'Str', dex: 'Dex', int: 'Int', level: L('Level') };
const PLACE_ACT = { 'clearfell encampment': 1, 'the ardura caravan': 2, 'ardura caravan': 2, 'ziggurat encampment': 3, 'kingsmarch': 4 };
const TWO_HANDED = ['Staves', 'Quarterstaves', 'Bows', 'Crossbows', 'Talismans', 'Two Hand Maces', 'Two Hand Swords', 'Two Hand Axes'];

let S = null, stateText = '', dropsHash = null, drops = [], kept = [], instanceStart = null;
let FIELDS = null, INVENTORY = null, LAYOUT = null;

async function api(path, data, retry = true) {
  const opt = data === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Token': window.TOKEN }, body: JSON.stringify(data),
  };
  const r = await fetch(path, opt);
  if (r.status === 403 && data !== undefined && retry) {
    // The app was restarted and has a new token: get it from our own page and repeat the request once
    const html = await fetch('/', { cache: 'no-store' }).then(x => x.text()).catch(() => '');
    const m = html.match(/window\.TOKEN = "([0-9a-f]+)"/);
    if (m && m[1] !== window.TOKEN) { window.TOKEN = m[1]; return api(path, data, false); }
  }
  const j = await r.json().catch(() => ({ fehler: L`Antwort ${r.status}` }));
  if (!r.ok || j.fehler) throw new Error(LS(j.fehler) || L`Fehler ${r.status}`);
  return j;
}
const loadJson = p => fetch(p).then(r => r.json());

// ---------- Markdown (small, enough for the answers of the AI) ----------
function inline(t) {
  return t.replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/~~([^~]+)~~/g, '<del>$1</del>').replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>');
}
function md(text) {
  const rows = esc(text || '').split('\n');
  let html = '', list = null, table = null, code = false;
  const close = () => { if (list) { html += `</${list}>`; list = null; } if (table) { html += '</table>'; table = null; } };
  for (const raw of rows) {
    const z = raw.trimEnd();
    if (z.startsWith('```')) { close(); html += code ? '</pre>' : '<pre>'; code = !code; continue; }
    if (code) { html += z + '\n'; continue; }
    if (/^\|.*\|$/.test(z.trim())) {
      const cells = z.trim().slice(1, -1).split('|').map(c => c.trim());
      if (cells.every(c => /^:?-{2,}:?$/.test(c))) continue;
      if (!table) { if (list) { html += `</${list}>`; list = null; } html += '<table>'; table = 'header'; }
      const tag = table === 'header' ? 'th' : 'td';
      html += '<tr>' + cells.map(c => `<${tag}>${inline(c)}</${tag}>`).join('') + '</tr>';
      table = 'body'; continue;
    }
    if (table) { html += '</table>'; table = null; }
    let m;
    if ((m = z.match(/^(#{1,4})\s+(.*)$/))) { close(); html += `<h${m[1].length}>${inline(m[2])}</h${m[1].length}>`; continue; }
    if ((m = z.match(/^\s*[-*]\s+(.*)$/))) { if (list !== 'ul') { close(); html += '<ul>'; list = 'ul'; } html += `<li>${inline(m[1])}</li>`; continue; }
    if ((m = z.match(/^\s*\d+\.\s+(.*)$/))) { if (list !== 'ol') { close(); html += '<ol>'; list = 'ol'; } html += `<li>${inline(m[1])}</li>`; continue; }
    if (/^---+$/.test(z)) { close(); html += '<hr>'; continue; }
    if (!z.trim()) { close(); continue; }
    close(); html += `<p>${inline(z)}</p>`;
  }
  close(); if (code) html += '</pre>';
  return html;
}

// ---------- Tabs ----------
const TABS = ['character', 'campaign', 'endgame', 'skills', 'tree', 'stash', 'loot', 'advisor', 'archive'];
// Addresses with the names until December 2026, e.g. bookmarks
const OLD_TABS = { charakter: 'character', kampagne: 'campaign', baum: 'tree', lager: 'stash', beute: 'loot', berater: 'advisor', archiv: 'archive', einrichtung: 'setup' };
function showTab(t) {
  if (!TABS.includes(t)) t = 'character';
  $$('#tabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === t));
  $$('.tab').forEach(s => s.classList.toggle('active', s.id === 'tab-' + t));
  tip.style.display = 'none';
  if (t === 'advisor') loadAdvisor();
  if (t === 'archive') loadArchive();
  if (t === 'tree' && window.showTree) window.showTree();
  if (t === 'skills' && window.loadSkills) window.loadSkills();
  if (t === 'campaign' && window.loadCampaign) window.loadCampaign();
  if (t === 'endgame' && window.loadEndgame) window.loadEndgame();
  history.replaceState(null, '', '#' + t + (t === 'stash' ? '/' + stashTab : ''));
}
$$('#tabs button').forEach(b => b.addEventListener('click', () => showTab(b.dataset.tab)));

// ---------- Tooltip and display of items (as in the game) ----------
const tip = $('#tooltip');
function showTip(e, html) { tip.innerHTML = html; tip.style.display = 'block'; tipPos(e); }
function tipPos(e) {
  const w = tip.offsetWidth, h = tip.offsetHeight;
  let x = e.clientX + 20, y = e.clientY + 14;
  if (x + w > innerWidth - 8) x = Math.max(8, e.clientX - w - 20);
  if (y + h > innerHeight - 8) y = Math.max(8, innerHeight - h - 8);
  tip.style.left = x + 'px'; tip.style.top = y + 'px';
}
function tooltipArea(el, find) {
  el.addEventListener('mouseover', e => { const html = find(e.target); if (html) showTip(e, html); else tip.style.display = 'none'; });
  el.addEventListener('mousemove', e => { if (tip.style.display === 'block') tipPos(e); });
  el.addEventListener('mouseleave', () => { tip.style.display = 'none'; });
}
const rarityClass = it => ({ Normal: 'rar-normal', Magic: 'rar-magic', Rare: 'rar-rare', Unique: 'rar-unique', Currency: 'rar-currency' }[it?.seltenheit] || 'rar-normal');
const withRange = t => esc(t).replace(/(\d)\((-?[\d.,]+)-(-?[\d.,]+)\)/g, '$1<span class="range">($2–$3)</span>');
const iconUrl = names => '/api/icon?' + (names || []).filter(Boolean).map(n => 'name=' + encodeURIComponent(n)).join('&');
// Wiki: the search jumps straight to the page if it exists
const wikiUrl = n => 'https://www.poe2wiki.net/index.php?title=Special%3ASearch&go=Go&search=' + encodeURIComponent(n);
const wikiName = it => it.seltenheit === 'Unique' || /Gem/.test(it.klasse || '') ? it.name : (it.basis || (it.icon_namen || []).slice(-1)[0] || it.name);
const wikiLink = n => L`<a class="wiki-link" href="${wikiUrl(n)}" target="_blank" rel="noopener" title="„${esc(n)}“ im poe2wiki öffnen">Wiki</a>`;
// Image with a quiet placeholder until it is there; if there is none, a neutral symbol stays
const IMAGE_MISSING = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" fill="none" stroke="#8a8172" stroke-width="2"><path d="M24 7l14 10-5 20H15L10 17z" opacity=".55"/><path d="M10 17h28M24 7v30" opacity=".3"/></svg>');
function imageThere(el) { if (!el.dataset.src) el.classList.remove('loading'); }
function imageMissing(el) {
  if (el.dataset.src) return;
  el.dataset.src = el.src; el.classList.remove('loading'); el.classList.add('missing'); el.src = IMAGE_MISSING;
}
function retryImages() {
  document.querySelectorAll('img.missing').forEach(el => {
    const s = el.dataset.src; delete el.dataset.src;
    el.classList.remove('missing'); el.classList.add('loading'); el.src = s + '&neu=' + Date.now();
  });
}
const iconImg = (names, cls = '') => `<img class="image loading ${cls}" loading="lazy" src="${iconUrl(names)}" alt="" onload="imageThere(this)" onerror="imageMissing(this)">`;

let imagesLoading = false;
const range = t => String(t).replace(/(\d)-(\d)/g, '$1–$2');
// Classification of a mod: T1 is the best tier, the item level limits what is possible at all
function tierSentence(it, i) {
  if (i.beste == null) return L`Stufe ${i.stufe} von ${i.von}`;
  return i.beste === i.stufe
    ? L`Höchste Stufe für Item-Level ${it.ilvl}` + (i.naechste_ab ? L`, T${i.stufe - 1} erst ab Item-Level ${i.naechste_ab}` : L(' und überhaupt'))
    : L`Bis T${i.beste} möglich: ${range(i.beste_text)}`;
}
function tiersHtml(it) {
  const mods = it.mods.filter(m => m.info && m.info.passt), p = it.plaetze;
  if (!mods.length) return '';
  const best = mods.filter(m => m.info.beste === m.info.stufe).length;
  const open = p ? [p.prefix ? L`${p.prefix} Präfix` : '', p.suffix ? L`${p.suffix} Suffix` : ''].filter(Boolean).join(', ') : '';
  return L`<details class="more tiers"><summary>Mod-Stufen: ${best} von ${mods.length} am Maximum für Item-Level ${it.ilvl}${open ? L` · frei: ${open}` : ''}</summary>` +
    mods.map(m => L`<div class="delta"><span>${esc(m.zeilen[0].replace(/\((-?[\d.,]+)-(-?[\d.,]+)\)/g, ''))}</span><span class="vn"><b class="${m.info.beste === m.info.stufe ? 'highest' : ''}">T${m.info.stufe}/${m.info.von}</b> ${esc(tierSentence(it, m.info))}</span></div>`).join('') +
    L('<div class="quiet small">T1 ist die beste Stufe. Daten: poe2db.tw, geprüft gegen den Item-Text aus dem Spiel.</div></details>');
}
function baseHtml(b) {
  if (!b) return '';
  const z = k => L`${esc(b[k])} <span class="quiet">(ab Level ${b[k + '_level']}: ${esc([b[k + '_werte'], ...b[k + '_implizit']].join(', '))})</span>`;
  return L`<div class="var-info">Basis: ${z('eigene')}. Für dein Level gibt es ${z('beste')}.</div>`;
}
function craftingHtml(c) {
  if (!c) return '';
  const usable = c.essenzen.filter(e => e.geht), des = c.desecration, kn = des ? des.knochen.filter(k => k.geht) : [];
  const title = [usable.length ? L`${usable.length} Essenz${usable.length > 1 ? 'en' : ''}` : '', c.sockel.length ? L`${c.sockel.length} Runen/Kerne` : '',
    kn.length ? L`${kn.length} Knochen` : ''].filter(Boolean).join(', ') || L('nichts Passendes');
  return L`<details class="more crafting"><summary>Aus deinem Lager: ${title}</summary>` +
    c.essenzen.map(e => `<div class="delta${e.geht ? '' : ' quiet'}"><span>${iconImg([e.name], 'mini-image')}${esc(e.name)} (${fmt(e.anzahl)})</span><span class="vn">${e.geht ? `${esc(LS(e.art))}: ${esc(range(e.text))}${e.unsicher ? L(' · im Spiel prüfen') : ''}` : esc(LS(e.grund))}</span></div>`).join('') +
    (c.sockel.length ? L`<div class="small quiet tiers-divider">Für Sockel (Item hat ${c.sockel_zahl}):</div>` : '') +
    c.sockel.map(s => `<div class="delta"><span>${iconImg([s.name], 'mini-image')}${esc(s.name)} (${fmt(s.anzahl)})</span><span class="vn">${esc(s.text)}</span></div>`).join('') +
    (des ? L`<div class="small quiet tiers-divider">Desecration, 1 aus 3 Mods am Well of Souls${kn.length ? ` (${esc(LS(des.platz))})` : ''}:</div>` +
      des.knochen.map(k => `<div class="delta${k.geht ? '' : ' quiet'}"><span>${iconImg([k.name], 'mini-image')}${esc(k.name)} (${fmt(k.anzahl)})</span><span class="vn">${esc(LS(k.grund) || [L('geht'), LS(k.zusatz)].filter(Boolean).join(' · '))}</span></div>`).join('') +
      (des.spezial.length ? L`<details class="more special"><summary>Besondere Mods, die dabei kommen können (${des.spezial.length})</summary>` +
        des.spezial.map(x => `<div class="delta"><span>${esc(LS(x.art))}</span><span class="vn">${esc(range(x.text))}</span></div>`).join('') + '</details>' : '') : '') + '</details>';
}
function itemHtml(it) {
  if (!it) return '';
  const blocks = [];
  const b1 = [`<div class="tt-grey">${esc(it.klasse)}</div>`];
  for (const [l, v] of it.eigenschaften) {
    const aug = /\(augmented\)/.test(v);
    b1.push(`<div><span class="tt-grey">${esc(l)}: </span><span class="${aug ? 'tt-aug' : 'tt-white'}">${esc(v.replace(/\s*\((augmented|unmet)\)/g, ''))}</span></div>`);
  }
  // Flasks and charms: the main values are free lines in the header (“Recovers 788 Life over 4 Seconds”, “Lasts 4 Seconds” …)
  if (/^(Life Flasks|Mana Flasks|Charms)$/.test(it.klasse)) {
    for (const z of it.sonstiges.filter(z => !/\.$/.test(z.trim()) && !/^Used when /.test(z))) {
      b1.push(`<div class="${/\(augmented\)/.test(z) ? 'tt-aug' : 'tt-white'}">${esc(z.replace(/\s*\(augmented\)/g, ''))}</div>`);
    }
  }
  if (it.qualitaet != null) b1.push(`<div><span class="tt-grey">Quality: </span><span class="tt-aug">+${it.qualitaet}%</span></div>`);
  if (it.stack) b1.push(`<div><span class="tt-grey">Stack Size: </span><span class="tt-white">${esc(it.stack)}</span></div>`);
  blocks.push(b1.join(''));
  const a = it.anforderungen || {};
  const req = [a.level ? L`Level <span class="tt-white">${a.level}</span>` : null,
    ...['str', 'dex', 'int'].filter(k => a[k]).map(k => `<span class="tt-white">${a[k]}</span> ${ATTR[k]}`)].filter(Boolean);
  if (req.length) blocks.push(`<div class="tt-grey">Requires: ${req.join(', ')}</div>`);
  const b3 = [];
  if (it.sockel) b3.push(`<div class="tt-grey">Sockets: <span class="tt-socket">${'◆'.repeat(it.sockel)}</span></div>`);
  if (it.ilvl != null) b3.push(`<div class="tt-grey">Item Level: <span class="tt-white">${it.ilvl}</span></div>`);
  if (b3.length) blocks.push(b3.join(''));
  if (it.runen.length) blocks.push(it.runen.map(r => `<div class="tt-rune">${esc(r)}</div>`).join(''));
  if (it.skills.length) blocks.push(it.skills.map(s => `<div class="tt-skill">Grants Skill: ${esc(s)}</div>`).join(''));
  const modHtml = m => {
    const kind = { prefix: 'P', suffix: 'S', implicit: 'Impl', unique: 'Unique' }[m.art] || '';
    const flags = m.flags.map(f => ({ fractured: 'fractured', desecrated: 'desecriert', crafted: L('Essenz') }[f]));
    const i = m.info && m.info.passt ? m.info : null;
    const tag = [kind + (m.tier ? ' T' + m.tier + (i ? '/' + i.von : '') : ''), ...flags].filter(Boolean).join(' · ');
    const best = i && i.beste === i.stufe;
    return m.zeilen.map((z, i) => `<div class="tt-mod ${m.art} ${m.flags.join(' ')}">${withRange(z)}${i === 0 && tag ? `<span class="tag${best ? ' highest' : ''}"${i ? ` title="${esc(tierSentence(it, i))}"` : ''}>${esc(tag)}</span>` : ''}</div>`).join('');
  };
  const impl = it.mods.filter(m => m.art === 'implicit'), expl = it.mods.filter(m => m.art !== 'implicit');
  if (impl.length) blocks.push(impl.map(modHtml).join(''));
  if (expl.length) blocks.push(expl.map(modHtml).join(''));
  if (!it.mods.length && it.sonstiges.length) blocks.push(it.sonstiges.map(s => `<div class="tt-grey">${esc(s)}</div>`).join(''));
  if (it.flags.length) blocks.push(`<div class="tt-fractured">${esc(it.flags.join(' · '))}</div>`);
  return `<div class="tt ${rarityClass(it)}"><div class="tt-header"><div class="tt-name">${esc(it.name)}</div>` +
    (it.basis && it.basis !== it.name ? `<div class="tt-name">${esc(it.basis)}</div>` : '') +
    `</div><div class="tt-body">${blocks.join('<div class="tt-divider"></div>')}</div></div>`;
}
function nameTip(name, rows) {
  return `<div class="tt rar-currency"><div class="tt-header"><div class="tt-name">${esc(name)}</div></div><div class="tt-body">${rows}</div></div>`;
}

// ---------- Header ----------
function renderHeader() {
  const st = S.status;
  if (document.activeElement !== $('#act')) $('#act').value = String(S.char.akt);
  const lg = $('#logger');
  lg.className = 'lamp' + (st.logger ? ' on' : '');
  lg.textContent = st.logger ? L('Logger') : L('Logger aus');
  lg.title = st.letztes ? L`Zuletzt kopiert: ${st.letztes.name} → ${LS(st.letztes.ziel)} (${st.letztes.zeit.slice(11, 16)})` : L('Im Spiel Strg+Alt+C drücken');
  $('#stash-mode').checked = !!st.lager_modus;
  $('#gem-mode').checked = !!st.gem_modus;
  const bl = S.bilder || {}, progress = $('#images-progress');
  progress.hidden = !bl.laeuft || !bl.gesamt;
  if (!progress.hidden) progress.innerHTML = L`<span>${esc(LS(bl.text))}: ${bl.fertig} von ${bl.gesamt}</span><i style="width:${Math.round(100 * bl.fertig / bl.gesamt)}%"></i>`;
  if (imagesLoading && !bl.laeuft) retryImages();
  imagesLoading = !!bl.laeuft;
  aiState(S.ki);
  const sp = S.spiel || {}, gameEl = $('#game');
  gameEl.hidden = !sp.log || !sp.haendler;
  gameEl.className = 'game-area' + (sp.haendler ? ' vendor' : '');
  gameEl.textContent = sp.haendler ? L`Händler: ${sp.haendler}` : (sp.ort || '');
  gameEl.title = sp.haendler ? L('Laut Spiel-Log ist gerade ein Handelsfenster offen: Kopierte Items gelten als Händlerware.')
    : L('Aktuelles Gebiet laut Spiel-Log. Öffnest du einen Händler, gelten kopierte Items als Händlerware.');
  $('#loot-count').textContent = S.drops_anzahl || '';
  instanceStart = instanceStart || S.instanz;
  $('#banner').innerHTML = st.alter_logger
    ? L('Der alte Item-Logger (PowerShell-Fenster) läuft noch. Bitte schließen, sonst landen Items doppelt in der Beute.')
    : S.instanz !== instanceStart ? L('Die App wurde neu gestartet. <a href="#" onclick="location.reload();return false">Seite neu laden</a>, damit alles auf dem neuesten Stand ist.') : '';
}
$('#act').addEventListener('change', e => saveChar({ akt: +e.target.value }));
$('#stash-mode').addEventListener('change', async e => { await api('/api/lager/mode', { an: e.target.checked }); poll(true); });
$('#gem-mode').addEventListener('change', async e => { await api('/api/skills/modus', { an: e.target.checked }); poll(true); });
async function saveChar(d) { try { await api('/api/character', d); } catch (e) { alert(e.message); } poll(true); }

// ---------- Character: character panel ----------
// Background: the panel of the game without numbers. Live values: attributes/resistances from the gear,
// Life/ES/Mana/Spirit carried on from the last sync. Differences from the sync are shown in blue like
// “augmented” values in the game (with an explanation in the tooltip).
let charDirty = false, charSource = null, charPlaceAct = null;
function charValues() {
  const c = S.char, b = S.berechnet, sy = c.abgleich || {};
  const r = e => b.resi[e].ungekappt;
  return {
    level: c.level, ort: sy.ort || '', str: b.attribute.str, dex: b.attribute.dex, int: b.attribute.int,
    leben: b.leben_geschaetzt ?? sy.leben ?? '', es: b.es_geschaetzt ?? b.summe.es ?? '',
    mana: b.mana_geschaetzt ?? sy.mana ?? '', spirit: b.spirit_geschaetzt ?? sy.spirit ?? '',
    armour: sy.armour_pct ?? '', evasion: sy.evasion_pct ?? '', block: sy.block_pct ?? '',
    fire: r('fire'), cold: r('cold'), lightning: r('lightning'), chaos: r('chaos'),
  };
}
function syncValue(k) {
  const sy = S.char.abgleich || {};
  if (k in ELEM) return sy.akt_ort === S.char.akt ? sy.resi_ungekappt?.[k] : undefined;
  return { level: sy.level, leben: sy.leben, es: sy.es, mana: sy.mana, spirit: sy.spirit, str: sy.str, dex: sy.dex, int: sy.int }[k];
}
const width = v => `width:${Math.max(1, String(v ?? '').length) + 0.1}ch`;
function renderCharacter(force) {
  if (!S) return;
  const c = S.char, sy = c.abgleich || {};
  $('#char-status').textContent = sy.zeit ? L`Abgeglichen am ${shortTime(sy.zeit)}` : L('Noch nicht abgeglichen');
  if (!FIELDS || (!force && (charDirty || $('#char-panel').contains(document.activeElement)))) return;
  const w = charValues();
  const pos = k => { const [x, y, bw, bh] = FIELDS[k]; return `left:${x}%;top:${y}%;height:${bh}%;min-width:${bw}%`; };
  const field = (k, type = 'number') => `<input data-field="${k}" type="${type}" value="${esc(w[k])}" style="${width(w[k])}">`;
  const carriedOn = k => {
    const ref = syncValue(k);
    return ref != null && w[k] !== '' && +ref !== +w[k] ? { kl: 'carried-on', titel: L`Seit dem Abgleich verändert: ${ref} → ${w[k]} (Ausrüstung, Level oder Quests)` } : { kl: '', titel: '' };
  };
  const box = (k, cls, content) => { const f = carriedOn(k); return `<div class="cf ${cls} ${f.kl}" style="${pos(k)}" title="${esc(f.titel)}">${content}</div>`; };
  const ascendancy = (c.klasse || '').match(/\/\s*([A-Za-zÄÖÜäöü]+)/)?.[1] || '';
  if (document.documentElement.dataset.theme === 'modern') {  // modern design: values as cards instead of the image of the game, the same fields
    const card = (k, title, content, cls = '') => { const f = carriedOn(k); return `<div class="cf mc-field ${cls} ${f.kl}" title="${esc(f.titel)}"><span class="mc-label">${title}</span><span class="mc-value">${content}</span></div>`; };
    const className = (c.klasse || '').replace(/\s*\(.*\)\s*$/, '');
    let m = `<div class="mc-header"><div class="mc-avatar">${esc((c.name || '?').slice(0, 1).toUpperCase())}${(S.portraet || []).length ? `<img src="${iconUrl(S.portraet)}" alt="" onerror="this.remove()">` : ''}</div><div>` +
      L`<div class="mc-name">${esc(c.name || L('Charakter'))}</div><div class="mc-sub"><span class="cf ${carriedOn('level').kl}" title="${esc(carriedOn('level').titel)}">Level ${field('level')}</span>` +
      L`<span>· ${esc(className)}</span><span class="cf cf-area">· <input data-field="ort" type="text" value="${esc(w.ort)}" placeholder="Ort"></span></div></div></div>`;
    const ATTR_LABEL = { str: L('Stärke'), dex: L('Geschick'), int: L('Intelligenz') };
    m += L`<div class="mc-group"><h5>Attribute</h5><div class="mc-grid" style="--n:3">${['str', 'dex', 'int'].map(k => card(k, `<i></i>${ATTR_LABEL[k]}`, field(k), 'mc-attr-' + k)).join('')}</div></div>`;
    m += L`<div class="mc-group"><h5>Leben und Ressourcen</h5><div class="mc-grid">${[['leben', L('Leben')], ['es', 'Energy Shield'], ['mana', 'Mana'], ['spirit', 'Spirit']].map(([k, t]) => card(k, t, field(k))).join('')}</div></div>`;
    m += L`<div class="mc-group"><h5>Verteidigung</h5><div class="mc-grid" style="--n:3">${[['armour', 'Armour'], ['evasion', 'Evasion'], ['block', 'Block']].map(([k, t]) => card(k, t, `${field(k)}%`, 'mc-pct')).join('')}</div></div>`;
    m += L`<div class="mc-group"><h5>Resistenzen</h5><div class="mc-grid">${Object.keys(ELEM).map(e => {
      const f = carriedOn(e);
      return `<div class="cf mc-field mc-resi e-${e} ${f.kl}" title="${esc(f.titel)}"><span class="mc-label">${ELEM[e]}</span>` +
        L`<span class="mc-value"><span data-cap="${e}">${Math.min(75, w[e])}%</span></span><span class="mc-unc">ungekappt ${field(e)}%</span></div>`;
    }).join('')}</div></div>`;
    $('#char-panel').innerHTML = m;
    $('#char-apply').disabled = true;
    charDirty = false;
    return;
  }
  // The background image only contains empty fields: name, portrait, labels and symbols come from here
  const txt = (t, x, y, cls = '') => `<div class="cf-txt ${cls}" style="left:${x}%;top:${y}%">${t}</div>`;
  const sym = (n, x, y, b = 5.4) => `<img class="cf-sym" src="/static/frames/stat-${n === 'leben' ? 'life' : n}.svg" alt="" style="left:${x}%;top:${y}%;width:${b}%">`;
  const mode = c.modus || {};
  let h = txt('Character', 50, 11.75, 'title') + txt(esc(c.name || ''), 50, 18.9, 'name') +
    `<div class="cf-portrait">${(S.portraet || []).length ? `<img src="${iconUrl(S.portraet)}" alt="" onerror="this.remove()">` : ''}</div>` +
    txt(`${mode.handel === false ? 'SSF' : L('Handel')} · ${mode.hardcore ? 'Hardcore' : 'Softcore'}`, 11.4, 31.8, 'left quiet') +
    ['Strength', 'Dexterity', 'Intelligence'].map((t, n) => txt(t, 62.8, 23.7 + n * 4.07, 'left attr')).join('') +
    [['leben', 'Life'], ['es', 'Energy Shield'], ['mana', 'Mana'], ['spirit', 'Spirit']].map(([k, t], n) => sym(k, 16.5 + n * 22.4, 41.9) + txt(t, 16.5 + n * 22.4, 46.9)).join('') +
    [['armour', 'Armour'], ['evasion', 'Evasion'], ['block', 'Block']].map(([k, t], n) => sym(k, 26.85 + n * 23.55, 60.6, 5) + txt(t, 26.85 + n * 23.55, 65)).join('') +
    txt('Resistances', 50, 75.25, 'quiet') +
    [['fire', 'Fire', 0, 0], ['cold', 'Cold', 1, 0], ['lightning', 'Lightning', 0, 1], ['chaos', L('Chaos'), 1, 1]].map(([k, t, x, y]) =>
      sym(k, 12.74 + x * 43, 82.8 + y * 9.8, 3.9) + txt(t, 17.6 + x * 43, 82.8 + y * 9.8, 'left')).join('');
  h += box('level', 'cf-level', L`Level ${field('level')} ${esc(ascendancy)}`);
  h += L`<div class="cf cf-area" style="${pos('ort')}"><input data-field="ort" type="text" value="${esc(w.ort)}" placeholder="Ort"></div>`;
  for (const k of ['str', 'dex', 'int', 'leben', 'es', 'mana', 'spirit']) h += box(k, '', field(k));
  for (const k of ['armour', 'evasion', 'block']) h += box(k, '', `${field(k)}%`);
  for (const e of Object.keys(ELEM)) h += box(e, 'cf-resi', `<span data-cap="${e}">${Math.min(75, w[e])}%</span><span class="cf-unc">(${field(e)}%)</span>`);
  $('#char-panel').innerHTML = h;
  $('#char-apply').disabled = true;
  charDirty = false;
}
$('#char-panel').addEventListener('input', e => {
  const inp = e.target.closest('input[data-field]');
  if (!inp) return;
  charDirty = true;
  $('#char-apply').disabled = false;
  const box = inp.closest('.cf'); box.classList.add('changed'); box.classList.remove('carried-on');
  if (inp.type === 'number') inp.style.width = `${Math.max(1, inp.value.length) + 0.1}ch`;
  const cap = $(`[data-cap="${inp.dataset.field}"]`);
  if (cap && inp.value !== '') cap.textContent = `${Math.min(75, +inp.value)}%`;
});
function charField(k) { const x = $(`#char-panel input[data-field="${k}"]`)?.value; return x === '' || x == null ? null : (k === 'ort' ? x : +x); }
$('#char-apply').addEventListener('click', async () => {
  const place = charField('ort') || '';
  const d = {
    level: charField('level'), ort: place, akt_ort: charPlaceAct || PLACE_ACT[place.trim().toLowerCase()] || S.char.akt,
    leben: charField('leben'), es: charField('es'), mana: charField('mana'), spirit: charField('spirit'),
    str: charField('str'), dex: charField('dex'), int: charField('int'),
    armour_pct: charField('armour'), evasion_pct: charField('evasion'), block_pct: charField('block'),
    resi_ungekappt: Object.fromEntries(Object.keys(ELEM).map(e => [e, charField(e)])),
    bild_uebernehmen: !!charSource, quelle: charSource,
  };
  if ([d.str, d.dex, d.int].some(x => x == null)) return alert(L('Str, Dex und Int werden gebraucht.'));
  try {
    const r = await api('/api/sync', d);
    charDirty = false; charSource = null; charPlaceAct = null;
    const others = Object.entries(r.char.sonstige_resi || {}).filter(([, v]) => v);
    $('#char-note').innerHTML = others.length
      ? L`<span class="note">Übernommen. Die App findet Resistenzen, die weder aus Ausrüstung noch aus Quests kommen: ${
          others.map(([e, v]) => `${ELEM[e]} ${v > 0 ? '+' : ''}${v} %`).join(', ')}. Kommt das aus dem Skilltree, ist alles gut;
          sonst ist vermutlich ein getauschtes Item noch nicht in der App eingetragen.</span>` : '';
    await poll(true);
    renderCharacter(true);
  } catch (e) { alert(e.message); }
});
$('#char-reset').addEventListener('click', () => { charSource = null; charPlaceAct = null; $('#char-note').innerHTML = ''; renderCharacter(true); });
$('#char-screenshot').addEventListener('click', async e => {
  const k = e.target;
  k.disabled = true; k.textContent = L('KI liest …');
  try {
    const r = await api('/api/ai/screenshot', {});
    const w = r.werte, ru = w.resi_ungekappt || w.resi || {};
    const setField = (f, v) => { const inp = $(`#char-panel input[data-field="${f}"]`); if (inp && v != null) { inp.value = v; inp.dispatchEvent(new Event('input', { bubbles: true })); } };
    if (w.ist_charakterfenster !== false) {
      for (const [f, v] of Object.entries({ level: w.level, ort: w.ort, str: w.str, dex: w.dex, int: w.int, leben: w.leben,
        es: w.es, mana: w.mana, spirit: w.spirit, armour: w.armour_pct, evasion: w.evasion_pct, block: w.block_pct, ...ru })) setField(f, v);
      charSource = r.quelle; charPlaceAct = w.akt || null;
    }
    $('#char-note').innerHTML = (w.ist_charakterfenster === false
      ? L('<span class="warning">Der neueste Screenshot ist laut KI kein Charakterfenster.</span>')
      : L('<span class="note">Eingelesen. Geänderte Werte leuchten golden. Bitte prüfen und „Übernehmen“.</span>')) +
      `<div class="quiet small">${esc(LS(r.quelle))}</div><img src="/api/image?name=${encodeURIComponent(r.bild)}&t=${Date.now()}" alt="">`;
  } catch (err) { alert(L('Einlesen fehlgeschlagen: ') + err.message); }
  k.disabled = false; k.textContent = L('Screenshot einlesen');
});

// ---------- Character: inventory (gear) ----------
function renderInventory() {
  if (!INVENTORY || !S) return;
  const weapon = S.equip.weapon, twoHanded = weapon && TWO_HANDED.includes(weapon.klasse);
  let h = '<div class="panel-title">Inventory</div>';
  for (const [slot, [x, y, w, hh]] of Object.entries(INVENTORY.slots)) {
    const it = S.equip[slot], pos = `left:${x}%;top:${y}%;width:${w}%;height:${hh}%`;
    if (it) h += `<div class="islot" style="${pos}" data-slot="${slot}">${iconImg(it.icon_namen)}</div>`;
    else if (slot === 'offhand' && twoHanded) h += `<div class="islot ghost" style="${pos}" data-slot="weapon">${iconImg(weapon.icon_namen)}</div>`;
    else h += `<div class="islot empty" style="${pos};--outline:url('/static/frames/slot-${slot.replace(/\d/, '')}.svg')" data-label="${esc(S.slot_label?.[slot] || slot)}"></div>`;
  }
  $('#inventory').innerHTML = h;
}
tooltipArea($('#inventory'), t => { const el = t.closest('[data-slot]'); return el ? itemHtml(S.equip[el.dataset.slot]) + L('<div class="tip-note">Klick: im Wiki öffnen</div>') : ''; });
$('#inventory').addEventListener('click', e => { const el = e.target.closest('[data-slot]'); const it = el && S.equip[el.dataset.slot]; if (it) window.open(wikiUrl(wikiName(it)), '_blank'); });

// ---------- Character: build overview (only what the panel does not show) ----------
function resiClass(v) { return v >= 75 ? 'cap' : v >= 40 ? 'good' : v >= 30 ? 'ok' : 'bad'; }
function renderBuild() {
  const c = S.char, b = S.berechnet, s = b.summe;
  const n = b.akt + 1, penalty = c.resi_malus?.[String(n)] ?? -10 * (n - 1);
  const confirmed = (c.resi_malus_bestaetigt || []).includes(n);
  const row = (l, v, cls = '') => `<div class="row"><span>${l}</span><span class="value ${cls}">${v}</span></div>`;
  const resi = Object.keys(ELEM).map(e => {
    const r = b.resi_naechster[e];
    return row(`<span class="e-${e}">${ELEM[e]}</span>`, `${r.wert}%` + (r.ungekappt > r.wert ? ` <span class="quiet">(${r.ungekappt}%)</span>` : ''), resiClass(r.wert));
  }).join('');
  const reqs = ['str', 'dex', 'int'].map(a => {
    const x = b.anforderungen.filter(q => q.attr === a).sort((p, q) => p.marge - q.marge)[0];
    if (!x) return row(ATTR[a], L('keine Anforderung'), '');
    const cls = x.marge < 0 ? 'very-tight' : x.marge <= 3 ? 'tight' : '';
    return row(L`${ATTR[a]} · ${esc(x.slot === 'gem' ? x.name : S.slot_label[x.slot])} braucht ${x.braucht}`, L`Spielraum ${x.marge}`, cls);
  }).join('');
  const out = [
    row(L('Leben'), L`+${s.life || 0} <span class="quiet">(+${2 * (s.str || 0)} über Str)</span>`),
    row('Energy Shield', s.es || 0), row(L('Movement Speed'), `${s.ms || 0}%`),
  ].concat(castsSpells() ? [
    row(L('+Level Physical / alle Spells'), `+${s.lvl_phys || 0} / +${s.lvl_all || 0}`),
    row(L('Spell Damage (increased / more)'), `${s.spell_inc || 0}% / ${s.spell_more || 0}%`),
    row(L('Extra Lightning / Cold'), `${s.extra_lightning || 0}% / ${s.extra_cold || 0}%`),
    row(L('Cast Speed'), `${s.cast_speed || 0}%`),
  ] : []).join('');
  $('#build').innerHTML = L`<div class="build-grid">
    <div><h4>Resistenzen in ${n >= 7 ? L('Endgame') : L('Akt ') + n} <span class="quiet small">(Malus ${penalty} %${confirmed ? '' : L(', angenommen')})</span></h4>${resi}</div>
    <div><h4>Knappste Anforderungen</h4>${reqs}</div>
    <div><h4>Aus der Ausrüstung</h4>${out}</div></div>`;
}

// Only show spell stats if the build casts spells (or has no focus from the setup yet)
function castsSpells() { const sp = S?.char?.build?.schwerpunkte || []; return !sp.length || sp.includes('zauber'); }

// ---------- Character: gear according to the guide (per act, via screenshot) ----------
function renderGuideGear() {
  const g = S.guide_gear;
  $('#guide-gear').innerHTML = g
    ? L`<div class="quiet small">Guide-Reiter Akt ${esc(g.akt)} · ${esc(LS(g.quelle || ''))}</div>` +
      `<div class="gear-grid">${g.slots.map(s => `<div class="gear-slot"><b>${esc(LS(s.slot))}</b> <span class="quiet">${esc(s.item || '')}</span>` +
        (s.werte.length ? `<div class="small">${s.werte.map(esc).join(' · ')}</div>` : '') + '</div>').join('')}</div>` +
      (g.hinweise ? L`<details class="notice"><summary>Notiz der KI zum Bild</summary><div class="quiet small">${esc(g.hinweise)}</div></details>` : '')
    : L('<div class="quiet small">Noch nicht eingelesen.</div>');
}
async function readGear(image, button) {
  $('#gear-message').innerHTML = L('<span class="thinking">Die KI liest die Ausrüstung aus dem Bild</span>');
  if (button) button.disabled = true;
  try {
    const r = await api('/api/guide/ausruestung', { akt: S.berechnet.akt, bild: image });
    $('#gear-message').innerHTML = L`<span class="good">${r.eingelesen.anzahl} Slots für ${esc(r.eingelesen.akt)} eingelesen.</span>`;
    poll(true);
  } catch (e) { $('#gear-message').innerHTML = `<span class="error">${esc(e.message)}</span>`; }
  if (button) button.disabled = false;
}
$('#gear-shot').addEventListener('click', e => readGear(null, e.target));
addEventListener('paste', e => {
  if (!$('#tab-character').classList.contains('active')) return;
  const file = [...(e.clipboardData?.files || [])].find(f => f.type.startsWith('image/'));
  if (!file) return;
  e.preventDefault();
  const r = new FileReader();
  r.onload = () => readGear(r.result, $('#gear-shot'));
  r.readAsDataURL(file);
});

// ---------- Loot ----------
async function loadDrops() { const j = await api('/api/drops'); drops = j.drops; kept = j.aufbewahrt || []; dropsHash = j.drops_hash; renderLoot(); renderKept(); }
const CATEGORY = { ausruestung: L('Ausrüstung'), waehrung: L('Währung'), flask: L('Flask'), charm: L('Charm'), sonstiges: L('Sonstiges') };
function deltaRow(label, before, after, unit = '', lowerIsBetter = false) {
  const d = Math.round((after - before) * 10) / 10, better = lowerIsBetter ? d < 0 : d > 0;
  const cls = d === 0 ? 'same' : better ? 'plus' : 'minus';
  return `<div class="delta"><span>${label}</span><span><span class="vn">${fmt(before)}${unit} → ${fmt(after)}${unit}</span> <span class="${cls}">${d > 0 ? '+' : ''}${fmt(d)}${unit}</span></span></div>`;
}
function waystoneCard(d) {
  const it = d.item, w = d.waystone;
  const verdict = { gefährlich: [L('Vorsicht'), 'u-weg ws-red'], vorsicht: [L('Aufpassen'), 'u-aufheben'], ok: [L('Für deinen Build ok'), 'u-anlegen'] }[w.urteil];
  const bonuses = Object.entries(w.boni).map(([k, v]) => `<span class="ws-bonus">${esc(k)}: <b>${esc(v)}</b></span>`).join('');
  const mods = w.mods.map(m => `<div class="ws-mod ${m.stufe || ''}">${esc(m.text)}${m.grund ? `<span class="quiet small"> · ${esc(LS(m.grund))}</span>` : ''}</div>`).join('');
  const r = L`<div class="cmp-header">${esc(d.zeit.slice(11, 16))} · Waystone${w.tier ? L(' Tier ') + w.tier : ''} · ` +
    (d.markt ? `${marketChip(d.markt)} · ` : '') +
    `<span class="verdict ${verdict[1]}">${verdict[0]}</span>` +
    (d.urteil ? L` · <span class="verdict u-${d.urteil.toLowerCase()}">KI: ${esc(LS(d.urteil))}</span>` : '') + `</div>` +
    (bonuses ? `<div class="ws-bonuses">${bonuses}</div>` : '') + (mods || L('<div class="quiet">Keine Mods erkannt.</div>')) +
    L`<div class="quiet small" style="margin-top:6px">Einschätzung der App: rot = gefährlich für deinen Build, gelb = aufpassen. Die KI bewertet genauer.</div>` +
    L`<div class="button-group" style="margin-top:10px"><button class="button gold small" data-action="ki" data-id="${d.id}">KI fragen</button>` +
    L`<button class="button small" data-action="archiv" data-id="${d.id}">Archivieren</button></div><div class="ai-answer md" id="ki-${d.id}"></div>`;
  return `<div class="loot-card"><div class="loot-left">${iconImg(it.icon_namen, 'loot-icon')}${itemHtml(it)}</div>` +
    L`<div class="window comparison"><h4>Waystone-Check</h4>${r}</div></div>`;
}
// Market offer: the price and whether the stash covers it (calculated by the app, the AI gets the same numbers)
function marketChip(m) {
  const status = m.hat == null ? L('Bestand unbekannt') : m.bezahlbar ? L`du hast ${fmt(m.hat)} · ${m.anteil} %` : L`du hast ${fmt(m.hat)}: reicht nicht`;
  return L`<span class="source-market ${m.bezahlbar === false ? 'too-dear' : ''}" title="Preisnotiz: ${esc(m.roh)}">Markt · ${esc(m.anzeige)}</span>` +
    ` <span class="quiet small">(${esc(status)})</span>`;
}
function lootCard(d) {
  const it = d.item, v = d.vergleich;
  if (!it) return `<div class="loot-card"><pre>${esc(d.text)}</pre></div>`;
  if (d.waystone) return waystoneCard(d);
  const market = d.markt, fromVendor = !market && d.haendler !== null && d.haendler !== undefined, forSale = fromVendor || !!market;
  let r = `<div class="cmp-header">${esc(d.zeit.slice(11, 16))} · ${CATEGORY[v.kategorie] || v.kategorie}` +
    (d.urteil ? L` · <span class="verdict u-${d.urteil.toLowerCase()}" title="Letztes Urteil der KI zu diesem Item">KI: ${esc(LS(d.urteil))}</span>` : '') +
    ` · ${wikiLink(wikiName(it))}` +
    (market ? ` · ${marketChip(market)}` : '') +
    (fromVendor ? L` · <span class="source-vendor">Händlerware${d.haendler ? L(' bei ') + esc(d.haendler) : ''}</span>` : '') +
    (market ? '' : L`<button class="button mini" data-action="quelle" data-id="${d.id}" data-vendor="${fromVendor ? '' : '1'}" title="Falls die App sich geirrt hat">${fromVendor ? L('Ist ein Drop') : L('Ist Händlerware')}</button>`) + '</div>';
  if (d.craft) r += L`<div class="note craft">⚒ Craft-Ergebnis: ${d.craft.art === 'archiv'
    ? L`vorher „${esc(d.craft.name)}“ (archiviert ${esc(d.craft.zeit.slice(11, 16))})` : L`dein getragenes „${esc(d.craft.name)}“`}. Die KI bekommt das Vorher und ihre Empfehlung mit.</div>`;
  r += v.hinweise.map(h => `<div class="note">${esc(LS(h))}</div>`).join('');
  for (const va of v.varianten) {
    const now = va.resi.filter(x => x.akt === S.berechnet.akt), next = va.resi.filter(x => x.akt === S.berechnet.akt + 1);
    r += L`<div class="variant"><div class="var-title">Statt ${esc(LS(va.slot_label))}${va.alt_name ? ' · ' + esc(va.alt_name) : L(' (leer)')}</div><div class="deltas">` +
      va.deltas.map(x => deltaRow(esc(LS(x.label)), x.vorher, x.nachher, x.einheit, x.niedriger_besser)).join('') +
      now.map(x => deltaRow(`<span class="e-${x.element}">${ELEM[x.element]}</span>`, x.vorher, x.nachher, '%')).join('') + '</div>' +
      (next.length ? L`<div class="quiet small">In Akt ${S.berechnet.akt + 1}: ${next.map(x => `${ELEM[x.element]} ${x.vorher} → ${x.nachher}`).join(' · ')}</div>` : '') +
      (va.infos || []).map(i => `<div class="var-info small">${esc(LS(i))}</div>`).join('') +
      ((va.weitere || []).length ? L`<details class="more"><summary>Weitere Werte (${va.weitere.length})</summary>` +
        va.weitere.map(x => `<div class="delta"><span>${esc(LS(x.label))}</span><span class="vn">${x.vorher.map(fmt).join('–')} → ${x.nachher.map(fmt).join('–')}</span></div>`).join('') +
        L('<div class="quiet small">Summe über alle getragenen Teile. Ob ein Wert zählt, hängt vom Build ab; die KI bekommt dieselbe Liste.</div></details>') : '') +
      (!va.deltas.length && !va.resi.length && !(va.infos || []).length ? L('<div class="quiet">Keine Änderung an den erfassten Werten.</div>') : '') +
      va.warnungen.map(w => `<div class="warning">⚠ ${esc(LS(w))}</div>`).join('') +
      `<div class="button-group" style="margin-top:6px"><button class="button small" data-action="anlegen" data-id="${d.id}" data-slot="${va.slot}">${forSale ? L('Gekauft: anlegen als') : L('Anlegen als')} ${esc(LS(va.slot_label))}</button></div></div>`;
  }
  r += baseHtml(d.basis) + tiersHtml(it) + craftingHtml(d.crafting);
  r += L`<div class="button-group" style="margin-top:10px"><button class="button gold small" data-action="ki" data-id="${d.id}">KI fragen</button>` +
    L`<button class="button small${d.urteil === 'Aufheben' ? ' gold' : ''}" data-action="aufbewahren" data-id="${d.id}" title="Du legst es ins Lager: Es kommt in die Liste „Aufbewahrt“, und die KI weiß bei jeder Frage, dass du es hast.">${forSale ? L('Gekauft: aufbewahren') : L('Aufbewahren')}</button>` +
    L`<button class="button small" data-action="archiv" data-id="${d.id}">Archivieren</button></div><div class="ai-answer md" id="ki-${d.id}"></div>`;
  return `<div class="loot-card"><div class="loot-left">${iconImg(it.icon_namen, 'loot-icon')}${itemHtml(it)}</div>` +
    L`<div class="window comparison"><h4>Vergleich</h4>${r}</div></div>`;
}
function renderLoot() {
  const list = $('#loot-list'), remaining = {};
  $$('.ai-answer[id^="ki-"]', list).forEach(el => { if (el.innerHTML) remaining[el.id] = el.innerHTML; });
  $('#loot-info').textContent = drops.length ? L`${drops.length} neue${drops.length === 1 ? 's' : ''} Item${drops.length === 1 ? '' : 's'}` : '';
  $('#all-check').hidden = $('#all-archive').hidden = !drops.length;
  list.innerHTML = drops.length ? drops.slice().reverse().map(lootCard).join('')
    : L`<div class="empty-note${kept.length ? ' small-empty' : ''}">Keine neue Beute. Im Spiel Strg+Alt+C auf ein Item drücken, es erscheint hier sofort.</div>`;
  for (const [id, html] of Object.entries(remaining)) { const el = document.getElementById(id); if (el) el.innerHTML = html; }
}
// Kept: is in the stash, the AI knows these items and its own reason from back then
function shortReason(g) {
  const z = String(g || '').split('\n').map(s => s.trim()).filter(s => s && !/^\(\d{4}-/.test(s) && !/^#/.test(s));
  const s = z.slice(0, 3).join(' ').replace(/\*\*/g, '').replace(/^- /, '').replace(/ - /g, ' · ');
  return s.length > 280 ? s.slice(0, s.lastIndexOf(' ', 270)) + ' …' : s;
}
function keptCard(a) {
  const it = a.item, v = a.vergleich;
  if (!it) return '';
  const variants = (v?.varianten || []).map(va => {
    const resi = va.resi.filter(x => x.akt === S.berechnet.akt + 1 && x.vorher !== x.nachher)
      .map(x => `<span class="e-${x.element}">${ELEM[x.element]}</span> ${x.vorher}→${x.nachher}`);
    const values = va.deltas.filter(x => x.vorher !== x.nachher).slice(0, 4)
      .map(x => `${esc(LS(x.label))} <span class="${(x.nachher > x.vorher) !== !!x.niedriger_besser ? 'plus' : 'minus'}">${x.nachher > x.vorher ? '+' : ''}${fmt(x.nachher - x.vorher)}</span>`);
    return L`<div class="kept-variant"><button class="button mini" data-kept="anlegen" data-id="${a.id}" data-slot="${va.slot}">Anlegen als ${esc(LS(va.slot_label))}</button>` +
      `<span class="small">${[...values, ...resi].join(' · ') || L('<span class="quiet">keine Änderung</span>')}` +
      `${resi.length ? L` <span class="quiet">(Akt ${S.berechnet.akt + 1})</span>` : ''}</span>` +
      va.warnungen.map(w => `<div class="warning small">⚠ ${esc(LS(w))}</div>`).join('') + '</div>';
  }).join('');
  return `<div class="kept-card window"><div class="kept-header">${iconImg(it.icon_namen, 'kept-icon')}` +
    `<div><div class="kept-name ${rarityClass(it)}" data-kept-tip="${a.id}">${esc(it.name)}</div>` +
    L`<div class="quiet small">${esc(it.basis && it.basis !== it.name ? it.basis + ' · ' : '')}aufbewahrt seit ${shortTime(a.zeit)}</div></div>` +
    L`<span class="button-group">${wikiLink(wikiName(it))}<button class="button mini kept-remove" data-kept="weg" data-id="${a.id}" title="Verkauft, zerlegt oder nicht mehr im Lager">Weg</button></span></div>` +
    (a.urteil ? L`<div><span class="verdict u-${a.urteil.toLowerCase()}" title="Neuestes Urteil der KI">KI jetzt: ${esc(LS(a.urteil))}</span></div>` : '') +
    ((a.grund_aktuell || a.grund) ? L`<div class="kept-reason small">KI: ${esc(shortReason(a.grund_aktuell || a.grund))}</div>` : '') + variants + baseHtml(a.basis) + tiersHtml(it) + craftingHtml(a.crafting) + '</div>';
}
function renderKept() {
  $('#kept').hidden = !kept.length;
  $('#kept-list').innerHTML = kept.slice().reverse().map(keptCard).join('');
}
$('#kept-check').addEventListener('click', e => askAi($('#ai-kept'), '/api/ai/aufbewahrt', {}, e.target));
$('#kept').addEventListener('click', async e => {
  const k = e.target.closest('[data-kept]');
  const a = k && kept.find(x => x.id === k.dataset.id);
  if (!a) return;
  if (k.dataset.kept === 'weg' && !confirm(L`„${a.item.name}“ aus der Liste nehmen (verkauft, zerlegt oder weg)?`)) return;
  if (k.dataset.kept === 'anlegen' && !confirm(L`„${a.item.name}“ als ${S.slot_label[k.dataset.slot]} anlegen? Das alte Item wandert ins Archiv.`)) return;
  try { await api('/api/aufbewahrt', { aktion: k.dataset.kept, id: a.id, slot: k.dataset.slot }); } catch (err) { return alert(err.message); }
  await loadDrops(); poll(true);
});
tooltipArea($('#kept'), el => { const k = el.closest('[data-kept-tip]'); const a = k && kept.find(x => x.id === k.dataset.keptTip); return a ? itemHtml(a.item) : null; });

async function askAi(el, path, data, button) {
  el.innerHTML = L('<div class="thinking">Die KI denkt nach, meist 10–60 Sekunden</div>');
  if (button) button.disabled = true;
  try {
    const r = await api(path, data);
    el.innerHTML = md(r.antwort) + `<div class="ai-meta">${esc(r.modell || L('KI'))}${r.experimentell ? L(' (experimentell)') : ''} · ${r.dauer_ms ? fmt(Math.round(r.dauer_ms / 1000)) + ' s' : ''}${(r.gekuerzt || []).length ? L` · aus Platzgründen ohne: ${esc(r.gekuerzt.map(x => LS(x)).join(', '))}` : ''}</div>`;
  } catch (e) { el.innerHTML = L`<div class="error">Fehler: ${esc(e.message)}</div>`; }
  if (button) button.disabled = false;
}
$('#loot-list').addEventListener('click', async e => {
  const k = e.target.closest('[data-action]');
  const d = k && drops.find(x => x.id === k.dataset.id);
  if (!d) return;
  if (k.dataset.action === 'ki') return askAi($('#ki-' + d.id), '/api/ai/check', { ids: [d.id] }, k);
  if (k.dataset.action === 'quelle') { await api('/api/drops/quelle', { id: d.id, haendler: !!k.dataset.vendor }); return loadDrops(); }
  if (k.dataset.action === 'archiv') { await api('/api/drops/archive', { ids: [d.id] }); await loadDrops(); return poll(true); }
  if (k.dataset.action === 'aufbewahren') { await api('/api/drops/aufbewahren', { id: d.id }); await loadDrops(); return poll(true); }
  if (k.dataset.action === 'anlegen') {
    const slot = k.dataset.slot;
    if (!confirm(L`„${d.item.name}“ als ${S.slot_label[slot]} anlegen? Das alte Item wandert ins Archiv.`)) return;
    try { await api('/api/drops/equip', { id: d.id, slot }); } catch (err) { return alert(err.message); }
    await loadDrops(); poll(true);
  }
});
$('#all-check').addEventListener('click', e => { if (drops.length) askAi($('#ai-all'), '/api/ai/check', { ids: [] }, e.target); });
$('#overall-loot').addEventListener('click', e => askAi($('#ai-all'), '/api/ai/gesamt', {}, e.target));
$('#overall-advisor').addEventListener('click', e => askAi($('#answer-new'), '/api/ai/gesamt', {}, e.target));
$('#all-archive').addEventListener('click', async () => {
  if (!drops.length || !confirm(L`Alle ${drops.length} Items ins Archiv verschieben?`)) return;
  await api('/api/drops/archive', {}); $('#ai-all').innerHTML = ''; await loadDrops(); poll(true);
});

// ---------- Stash ----------
let stashTab = 'currency', stashAsList = false, wombChoice = 'Lavish Wombgift';
const TAB_COLOUR = { currency: 'green', essence: 'blue', Augments: 'orange', fragments: 'yellow', delirium: 'grey', ritual: 'red', Breach: 'violet', expedition: 'turquoise', abyss: 'olive' };
const stashAmount = n => S.lager.items?.[n]?.anzahl || 0;
const ICON_ALT = { 'Sanguar Resin': 'Crimson Copper', 'Sanguar Thread': 'Crimson Leather', 'Sanguar Oil': 'Crimson Silver' };
const stashIcon = n => iconImg([n, ICON_ALT[n]]);
const GRID_MAX = 96; // one page of wombgifts: 12 × 8
function looseItems() {
  // Every item is in its tab. Only what has no fixed slot anywhere goes to the spare slots of the currency tab
  const fixed = new Set();
  LAYOUT.tabs.forEach(t => t.slots.forEach(s => s.item && fixed.add(s.item)));
  return Object.keys(S.lager.items || {}).filter(n => !fixed.has(n) && stashAmount(n) > 0).sort();
}
function stashHtml(t) {
  const loose = t.id === 'currency' ? looseItems() : [];
  const reserve = t.slots.filter(s => s.art === 'reserve').sort((a, b) => (a.y - b.y) || (a.x - b.x));
  const inGrid = Math.min(stashAmount(wombChoice), GRID_MAX);
  let cell = 0;
  // Empty slots show their item dimmed, existing ones in normal colours. Frames: plain, bronze, gold as in the game.
  const FRAMES = ['', ' bronze', ' gold'];
  const rank = n => t.id !== 'currency' ? '' : /^Greater /.test(n) ? '<span class="rank">II</span>' : /^Perfect /.test(n) ? '<span class="rank">III</span>' : '';
  const slots = t.slots.map(s => {
    const position = `style="left:${s.x}%;top:${s.y}%;width:${s.w}%;height:${s.h}%"`;
    if (s.art === 'mulde') return `<div class="sslot recess" ${position}></div>`;
    if (s.art === 'auswahl') {
      const n = stashAmount(s.item);
      return `<div class="sslot choice bronze ${n ? 'full' : 'empty'} ${s.item === wombChoice ? 'active' : ''}" ${position} data-name="${esc(s.item)}" data-choice="1">${stashIcon(s.item)}${n ? `<span class="amount">${n}</span>` : ''}</div>`;
    }
    if (s.art === 'zelle') return cell++ < inGrid ? `<div class="sslot full cell" ${position} data-name="${esc(wombChoice)}">${stashIcon(wombChoice)}</div>` : `<div class="sslot cell" ${position}></div>`;
    const name = s.art === 'reserve' ? (loose[reserve.indexOf(s)] || '') : s.item, n = name ? stashAmount(name) : 0;
    if (!name) return `<div class="sslot reserve" ${position}></div>`;
    return `<div class="sslot ${n ? 'full' : 'empty'}${FRAMES[s.stufe || 0]}" ${position} data-name="${esc(name)}">${stashIcon(name)}${rank(name)}${n ? `<span class="amount">${n}</span>` : ''}</div>` +
      (s.marke ? `<div class="omen-mark" style="left:${s.x}%;top:${s.y}%">${stashIcon(s.marke)}</div>` : '');
  }).join('');
  return `<div class="stash" style="aspect-ratio:${t.seitenverhaeltnis};background-image:url('/static/frames/stash-${t.id}.webp')">${slots}</div>` +
    (loose.length > reserve.length ? L`<div class="quiet small">Kein Reserveplatz mehr frei für: ${esc(loose.slice(reserve.length).join(', '))}</div>` : '');
}
const LIST_GROUPS = [
  [L('Orbs'), n => /\bOrb\b/.test(n) && !/Shard/.test(n)], [L('Shards'), n => /Shard/.test(n)], [L('Runen'), n => /Rune$/.test(n)],
  [L('Essenzen'), n => /Essence/.test(n)], [L('Desecration'), n => /(Jawbone|Rib|Collarbone|Cranium|Vertebrae)$/.test(n)],
  [L('Burg-Materialien'), n => /^(Crimson|Scarlet|Vermilion|Sanguar)|Bloodstone/.test(n)],
  [L('Qualität'), n => /(Etcher|Scrap|Whetstone|Bauble|Prism)/.test(n)],
  [L('Omen'), n => /^Omen of|Saga$/.test(n)], [L('Breach'), n => /Catalyst|Breach|Wombgift/.test(n)],
  [L('Delirium'), n => /Liquid|Simulacrum|Raven's Reflection/.test(n)],
  [L('Expedition'), n => /Alloy|Flux$|Verisium|Crest of|Logbook|Triskelion|Starlit/.test(n)],
  [L('Fragmente'), n => /Fragment|Fate$|^Origin|King$|Shadows|Kulemak|Tablet|Ultimatum|Reliquary/.test(n)], [L('Sonstiges'), () => true],
];
function listHtml() {
  const groups = LIST_GROUPS.map(([name]) => [name, []]);
  for (const [n, v] of Object.entries(S.lager.items || {}).sort()) if (v.anzahl) groups[LIST_GROUPS.findIndex(([, f]) => f(n))][1].push([n, v]);
  return '<div class="list">' + groups.filter(([, l]) => l.length).map(([name, l]) => `<h4>${name}</h4>` + l.map(([n, v]) =>
    `<div class="list-row">${stashIcon(n)}<span>${esc(n)}</span><input type="number" min="0" value="${esc(v.anzahl)}" data-stash="${esc(n)}"></div>`).join('')).join('') + '</div>';
}
function renderStash() {
  if (!LAYOUT || !S || $('#stash').contains(document.activeElement)) return;
  const active = LAYOUT.tabs.find(t => t.id === stashTab) || LAYOUT.tabs[0];
  const main = [];
  for (const t of LAYOUT.tabs) { const id = t.gruppe || t.id; if (!main.some(h => h.id === id)) main.push({ id, titel: t.gruppe || t.titel, first: t.id }); }
  const group = active.gruppe || active.id;
  $('#stash-tabs').innerHTML = main.map(h => `<button class="stab ${TAB_COLOUR[h.id] || 'grey'} ${!stashAsList && group === h.id ? 'active' : ''}" ` +
    `data-tab="${h.first}">${esc(LS(h.titel))}</button>`).join('');
  $('#stash-subtabs').innerHTML = !stashAsList && active.gruppe ? LAYOUT.tabs.filter(t => t.gruppe === active.gruppe)
    .map(t => `<button class="stab sub ${t.id === active.id ? 'active' : ''}" data-tab="${t.id}">${esc(LS(t.titel))}</button>`).join('') : '';
  $('#stash').innerHTML = stashAsList ? listHtml() : stashHtml(active);
  $('#stash-view').textContent = stashAsList ? L('Als Stash') : L('Als Liste');
  $('#stash-info').textContent = stashAsList ? L('Alle vorhandenen Items. Anzahl direkt ändern.')
    : L('Platz anklicken, um die Anzahl zu ändern. Items ohne festen Platz liegen in den Reserveplätzen der Währung.');
  $$('[data-stash]').forEach(inp => inp.addEventListener('change', async () => { await api('/api/lager/set', { name: inp.dataset.stash, anzahl: +inp.value }); poll(true); }));
}
const switchStash = e => { const b = e.target.closest('[data-tab]'); if (b) { stashTab = b.dataset.tab; stashAsList = false; renderStash(); history.replaceState(null, '', '#stash/' + stashTab); } };
$('#stash-tabs').addEventListener('click', switchStash);
$('#stash-subtabs').addEventListener('click', switchStash);
$('#stash-view').addEventListener('click', () => { stashAsList = !stashAsList; renderStash(); });
tooltipArea($('#stash'), t => {
  const el = t.closest('.sslot');
  if (!el || !el.dataset.name) return '';
  const n = el.dataset.name, v = S.lager.items?.[n], choose = el.dataset.choice && n !== wombChoice;
  return nameTip(n, (v?.anzahl ? L`<div>Im Lager: <span class="tt-white">${v.anzahl}</span></div>` +
    (v.aktualisiert ? L`<div class="tt-grey small">erfasst ${shortTime(v.aktualisiert)}</div>` : '')
    : L('<div class="tt-grey">nicht vorhanden</div>')) + `<div class="tt-grey small">${choose ? L('Klicken zum Anzeigen') : L('Klicken zum Ändern')}</div>`);
});
$('#stash').addEventListener('click', async e => {
  const el = e.target.closest('.sslot');
  if (!el || !el.dataset.name) return;
  const n = el.dataset.name;
  if (el.dataset.choice && n !== wombChoice) { wombChoice = n; renderStash(); return; }
  const fresh = prompt(L`Anzahl „${n}“:`, stashAmount(n));
  if (fresh === null || fresh.trim() === '' || isNaN(+fresh)) return;
  await api('/api/lager/set', { name: n, anzahl: Math.max(0, Math.round(+fresh)) });
  poll(true);
});

// ---------- Advisor: AI, goals, quests ----------
async function loadAdvisor() {
  const j = await api('/api/notes');
  $('#knowledge').innerHTML = md(j.wissen);
  $('#patch-md').innerHTML = md(j.patch_md);
  loadGameData();
  const header = /^## (\d{4})-(\d{2})-(\d{2}) (\d{2}:\d{2}):\d{2} · (.*)$/m;
  const entries = (j.ki || '').split(/^(?=## \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} · )/m).filter(x => header.test(x)).reverse();
  const entry = e => {
    const m = e.match(header), body = e.slice(e.indexOf('\n') + 1);
    return `<details class="ai-entry"><summary><span class="when">${shortTime(`${m[1]}-${m[2]}-${m[3]} ${m[4]}`)}</span> ${esc(LS(m[5]))}</summary>${md(body)}</details>`;
  };
  const VISIBLE = 10, older = entries.slice(VISIBLE);
  $('#ai-history').innerHTML = entries.length ? L('<h3>Frühere Antworten</h3>') + entries.slice(0, VISIBLE).map(entry).join('') +
    (older.length ? L`<details class="older"><summary>Ältere Antworten anzeigen (${older.length})</summary>${older.map(entry).join('')}</details>` : '') : '';
}
$('#question-send').addEventListener('click', async e => {
  const question = $('#question').value.trim();
  if (!question) return;
  await askAi($('#answer-new'), '/api/ai/frage', { frage: question }, e.target);
  loadAdvisor();
});
$('#question').addEventListener('keydown', e => { if (e.key === 'Enter' && e.ctrlKey) $('#question-send').click(); });
function renderGoals() {
  const box = $('#goals');
  if (box.contains(document.activeElement)) return;
  const goals = S.ziele || [];
  box.innerHTML = goals.length ? goals.map(z => `<div class="target"><label><input type="checkbox" data-goal="${esc(z.id)}" ${z.erledigt ? 'checked' : ''}>` +
    L`<span class="${z.erledigt ? 'done' : ''}">${esc(z.text)}</span></label><button class="goal-delete" data-goal-delete="${esc(z.id)}" title="Löschen">×</button></div>`).join('')
    : L('<div class="quiet">Keine Ziele.</div>');
}
async function goalAction(d) { try { S.ziele = (await api('/api/ziele', d)).ziele; renderGoals(); } catch (e) { alert(e.message); } }
$('#goals').addEventListener('change', e => { const cb = e.target.closest('[data-goal]'); if (cb) goalAction({ aktion: 'erledigt', id: cb.dataset.goal, erledigt: cb.checked }); });
$('#goals').addEventListener('click', e => { const b = e.target.closest('[data-goal-delete]'); if (b && confirm(L('Ziel löschen?'))) goalAction({ aktion: 'loeschen', id: b.dataset.goalDelete }); });
$('#goal-add').addEventListener('click', () => { const t = $('#goal-text').value.trim(); if (t) { $('#goal-text').value = ''; goalAction({ aktion: 'neu', text: t }); } });
$('#goal-text').addEventListener('keydown', e => { if (e.key === 'Enter') $('#goal-add').click(); });
function renderQuests() {
  const box = $('#quests');
  if (box.contains(document.activeElement)) return;
  const currentAct = S.berechnet.akt, area = S.status.gebiet || S.spiel?.ort;
  const byAct = new Map();
  for (const q of S.char.quests || []) { if (!byAct.has(q.akt)) byAct.set(q.akt, []); byAct.get(q.akt).push(q); }
  const row = q => {
    const here = area && q.gebiet === area;
    const image = (S.quest_bilder || {})[q.id];
    return `<label class="${here ? 'quest-here' : ''}"><input type="checkbox" data-quest="${esc(q.id)}" ${q.erledigt ? 'checked' : ''}>` +
      `<i class="quest-image">${image ? iconImg([image]) : ''}</i><span class="${q.erledigt ? 'done' : ''}">` +
      `${esc(LS(q.name.split(' (')[0]))} <span class="quiet">${esc(q.gebiet || '')}</span> · <b>${esc(LS(q.belohnung || ''))}</b></span></label>`;
  };
  let h = '';
  for (const [act, qs] of byAct) {
    const name = act >= 7 ? L('Endgame') : L('Akt ') + act;
    if (act < currentAct && qs.every(q => q.erledigt)) {  // finished acts: one line, can be opened
      h += L`<details class="act-done" data-act="${act}" ${renderQuests.offen.has(act) ? 'open' : ''}><summary>${name} <span class="quiet">· alle ${qs.length} erledigt</span></summary>${qs.map(row).join('')}</details>`;
    } else {
      h += `<div class="act-header${act === currentAct ? ' now' : ''}">${name}${act === currentAct ? L(' · du bist hier') : ''}</div>` + qs.map(row).join('');
    }
  }
  box.innerHTML = h;
}
renderQuests.offen = new Set();
$('#quests').addEventListener('toggle', e => {
  const d = e.target.closest('.act-done');
  if (d) d.open ? renderQuests.offen.add(+d.dataset.act) : renderQuests.offen.delete(+d.dataset.act);
}, true);
$('#quests').addEventListener('change', e => { const cb = e.target.closest('[data-quest]'); if (cb) saveChar({ quests: { [cb.dataset.quest]: cb.checked } }); });

// ---------- Advisor: patch status ----------
function renderPatch() {
  const p = S.patch || {}, fresh = p.neu || [];
  $('#patch-status').textContent = p.stand || L('unbekannt');
  $('#patch-new').innerHTML = fresh.length
    ? L`<span class="note">Neu: ${fresh.map(n => esc(LS(n.name)) + (n.nur_hotfix ? L(' (neuer Hotfix)') : '') + (n.quelle === 'datei' ? L(' (Datei)') : L(' (Wiki)'))).join(', ')}</span>`
    : `<span class="quiet">${p.fehler ? esc(LS(p.fehler)) : L('Aktuell') + (p.geprueft ? L` · im Wiki geprüft um ${p.geprueft.slice(11, 16)}` : '')}</span>`;
  $('#patch-evaluate').hidden = !fresh.length;
  const sd = S.spieldaten || {};
  $('#advisor-new').textContent = fresh.length || sd.warnungen ? '!' : '';
  $('#sd-status').textContent = sd.geprueft ? `${shortTime(sd.geprueft)}` : L('noch nicht geladen');
  $('#sd-info').innerHTML = sd.laeuft ? L`<span class="thinking">Prüft: ${esc(LS(sd.text || ''))}</span>`
    : sd.fehler ? `<span class="error">${esc(LS(sd.fehler))}</span>`
    : sd.warnungen ? L`<span class="note">${sd.warnungen} Hinweis${sd.warnungen > 1 ? 'e' : ''}, siehe unten</span>`
    : sd.geprueft ? L('<span class="quiet">Aktuell, keine Widersprüche zum Spiel</span>') : '';
  $('#sd-check').disabled = !!sd.laeuft;
  if (renderPatch.wasRunning && !sd.laeuft) { loadGameData(); loadDrops(); }
  renderPatch.wasRunning = !!sd.laeuft;
}
// What the last check found: conflicts, affected items, fixed lists, changed values
async function loadGameData() {
  try { showGameData(await api('/api/spieldaten')); }
  catch (e) { $('#sd-list').innerHTML = L`<div class="error">Bericht nicht lesbar: ${esc(e.message)}</div>`; }
}
function showGameData(j) {
  const parts = [], row = (a, b) => `<div class="sd-item"><b>${esc(a)}</b> ${b}</div>`;
  if ((j.abweichungen || []).length) parts.push(L('<h4>Widerspruch zum Spiel</h4>') + j.abweichungen.map(a => row(a.item, L`${esc(a.mod)}: im Spiel ${esc(range(a.spiel))}, in den Daten ${esc(range(a.daten))}`)).join(''));
  if ((j.betroffen || []).length) parts.push(L('<h4>Deine Items mit geänderten Mods</h4>') + j.betroffen.map(a => row(`${a.ort}: ${a.item}`, `${esc(a.mod)}: ${esc(range(a.alt))} → ${esc(range(a.neu || L('entfernt')))}`)).join(''));
  if ((j.fakten || []).length) parts.push(L('<h4>Feste Listen der App</h4>') + j.fakten.map(f => row(`${f.ok ? '✓' : f.ok === false ? '⚠' : '?'} ${LS(f.thema)}`,
    f.ok ? L`<span class="quiet">stimmt mit ${esc(LS(f.quelle))} überein</span>` : f.punkte.map(p => esc(range(LS(p)))).join('; '))).join(''));
  for (const b of j.berichte || []) {
    const header = `${shortTime(b.zeit)}`;
    const failed = Object.keys(b.fehler || {});
    parts.push(`<h4>${header} · ${b.erstmals ? L`${b.seiten} Item-Arten erstmals geladen` : L`${b.anzahl} Änderung${b.anzahl === 1 ? '' : 'en'}`}</h4>` +
      (failed.length ? L`<div class="note">Nicht lesbar, alter Stand bleibt: ${esc(failed.join(', '))}</div>` : '') +
      b.aenderungen.slice(0, 30).map(a => row(a.name, `${a.art === 'geändert' ? `${esc(range(a.alt))} → ${esc(range(a.neu))}` : `${LS(a.art)}: ${esc(range(a.neu || a.alt))}`} <span class="quiet">(${esc(a.seiten.slice(0, 3).join(', ').replace(/_/g, ' '))}${a.seiten.length > 3 ? ` +${a.seiten.length - 3}` : ''})</span>`)).join('') +
      (b.anzahl > 30 ? L`<div class="quiet">und ${b.anzahl - 30} weitere</div>` : ''));
  }
  if (j.probe) parts.push(L`<div class="quiet">Kontrolle mit deinen Items: ${j.probe[0]} von ${j.probe[1]} Mods stimmen mit dem Spiel überein.</div>`);
  $('#sd-list').innerHTML = parts.join('') || L('<div class="quiet">Noch nichts geprüft.</div>');
}
$('#sd-check').addEventListener('click', async e => {
  e.target.disabled = true;
  try { await api('/api/spieldaten/pruefen', {}); renderPatch.wasRunning = true; await poll(true); } catch (err) { alert(err.message); e.target.disabled = false; }
});
$('#patch-check').addEventListener('click', async e => {
  e.target.disabled = true;
  try { await api('/api/patch/pruefen', {}); await poll(true); } catch (err) { alert(err.message); }
  e.target.disabled = false;
});
$('#patch-evaluate').addEventListener('click', async e => {
  const k = e.target;
  k.disabled = true; $('#patch-message').innerHTML = L('<span class="thinking">Die KI wertet die Patch Notes aus, das kann ein paar Minuten dauern</span>');
  try {
    const r = await api('/api/ai/patch', {});
    $('#patch-message').innerHTML = L`<span class="note">Ausgewertet. Neuer Stand: ${esc(r.stand)}. Die Zusammenfassung ist aktualisiert.</span>`;
    await loadAdvisor(); await poll(true);
    $('#patch-md').closest('details').open = true;
  } catch (err) { $('#patch-message').innerHTML = L`<span class="error">Fehler: ${esc(err.message)}</span>`; }
  k.disabled = false;
});

// ---------- Archive: history and files ----------
let archiveChoice = 'verlauf';
async function loadArchive() {
  const j = await api('/api/archive');
  const button = n => `<button data-file="${esc(n)}" class="${archiveChoice === n ? 'active' : ''}">${esc(n.split('/').pop())}</button>`;
  const fresh = j.dateien.filter(n => !n.includes('/')), old = j.dateien.filter(n => n.includes('/'));
  $('#archive-list').innerHTML = L`<button data-file="verlauf" class="${archiveChoice === 'verlauf' ? 'active' : ''}">Verlauf</button>` +
    fresh.map(button).join('') +
    (old.length ? L`<details class="archive-old" ${old.includes(archiveChoice) ? 'open' : ''}><summary>Vor der App (${old.length})</summary>${old.map(button).join('')}</details>` : '');
  showArchive(archiveChoice);
}
async function showArchive(name) {
  archiveChoice = name;
  $$('#archive-list button').forEach(b => b.classList.toggle('active', b.dataset.file === name));
  $('#archive-title').textContent = name === 'verlauf' ? L('Verlauf') : name.split('/').pop().replace(/\.txt$/, '');
  if (name === 'verlauf') {
    const v = (await api('/api/notes')).verlauf || '';
    $('#archive-content').innerHTML = v.split('\n').filter(z => z.startsWith('- ')).map(z => {
      const m = z.match(/^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2})(?: \(App\))? (.*)$/);
      return m ? `<div class="history-row"><span class="when">${shortTime(m[1])}</span><span>${inline(esc(LS(m[2])))}</span></div>` : '';
    }).join('') || L('<div class="quiet">Noch kein Verlauf.</div>');
  } else {
    const j = await api('/api/archive/file?name=' + encodeURIComponent(name));
    $('#archive-content').innerHTML = `<pre>${esc((j.text || L('(leer)')).replace(/^(===== .*? · )(.+?)( =====)\r?$/gm, (_, a, b, c) => a + LS(b) + c))}</pre>`;
  }
}
$('#archive-list').addEventListener('click', e => { const b = e.target.closest('[data-file]'); if (b) showArchive(b.dataset.file); });

// ---------- Updating ----------
async function poll(force) {
  try {
    const j = await api('/api/state');
    if (j.sprache && j.sprache !== Language.code) { location.reload(); return; } // changed in another window
    if (window.setupState) window.setupState(j);
    const txt = JSON.stringify(j);
    if (force || txt !== stateText) {
      stateText = txt; S = j;
      for (const k in S.slot_label) S.slot_label[k] = LS(S.slot_label[k]);
      renderHeader(); renderCharacter(); renderInventory(); renderBuild(); renderGuideGear(); renderStash(); renderGoals(); renderQuests(); renderPatch();
    }
    if (j.drops_hash !== dropsHash) await loadDrops();
    if ($('#tab-campaign').classList.contains('active') && window.loadCampaign) {
      const kp = `${j.status.gebiet}|${j.status.hinweis?.id || ''}|${j.char.level}`;
      if (kp !== poll.campaign) { poll.campaign = kp; window.loadCampaign(); }
    }
    const sk = `${j.skills_stand}|${j.status.gem_modus}|${j.status.gem_ziel?.id || ''}`;
    if (sk !== poll.skills && $('#tab-skills').classList.contains('active') && window.loadSkills) { poll.skills = sk; window.loadSkills(); }
  } catch (e) {
    $('#banner').textContent = L('Keine Verbindung zur App. Läuft das Fenster „PoE 2 Armory“ noch?');
  }
}
Promise.all([loadJson('/static/layout/character.json'), loadJson('/static/layout/inventory.json'), loadJson('/static/layout/stash.json')])
  .then(([f, i, l]) => { FIELDS = f.felder; INVENTORY = i; LAYOUT = l; poll(true).then(() => renderCharacter(true)); });
setInterval(poll, 2000);
{
  const [first, sub] = location.hash.slice(1).split('/'), tab = OLD_TABS[first] || first;
  if (tab === 'setup') window.SETUP_START = +sub || 0;  // #setup/3 opens the setup at step 3
  if (sub) stashTab = sub;
  showTab(tab || 'character');
}

// Change of the design (theme.js): draw the parts again that are built differently in each design
window.addEventListener('designchange', () => { if (S) { renderCharacter(true); renderInventory(); } });
