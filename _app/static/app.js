'use strict';
// PoE 2 Armory – interface. All data comes from the local server (127.0.0.1).
// Principle: every piece of information is in exactly one place.
//   Character = values (character panel) + gear (inventory) + build overview (only what is missing there)
//   Stash = stash   Loot = new items   Advisor = AI, goals, quests   Archive = history and files

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = n => (Math.round(n * 10) / 10 + 0).toLocaleString(Language.locale);  // + 0: never “-0”
// A change that one decimal would hide gets a second one: 0.2 → 0.18 charges per second
const exact = n => (Math.round(n * 100) / 100 + 0).toLocaleString(Language.locale);
const finer = (...changes) => (changes.some(c => c && Math.abs(c) < .1) ? exact : fmt);
const forUnit = (unit, change) => (unit === ' s' ? exact : finer(change));  // seconds as in the game: 0.65 of a crossbow is not 0.7
const ELEM = { fire: L('Fire'), cold: L('Cold'), lightning: L('Lightning'), chaos: L('Chaos') };
const ATTR = { str: 'Str', dex: 'Dex', int: 'Int', level: L('Level') };
const PLACE_ACT = { 'clearfell encampment': 1, 'the ardura caravan': 2, 'ardura caravan': 2, 'ziggurat encampment': 3, 'kingsmarch': 4,
  'the hideaway': 5, 'all that remains': 6, 'the ziggurat refuge': 7 };  // as in TOWN_ACT in campaign.py
const TWO_HANDED = ['Staves', 'Quarterstaves', 'Bows', 'Crossbows', 'Talismans', 'Traps', 'Two Hand Maces', 'Two Hand Swords', 'Two Hand Axes'];

let S = null, stateText = '', dropsHash = null, drops = [], kept = [], instanceStart = null;
let INVENTORY = null, LAYOUT = null;

// While the tour is there (intro.js), this page shows an example character. Every request says so, the rest of the app goes on with the real one
const TOUR = (() => { try { return JSON.parse(sessionStorage.getItem('armory-tour')); } catch { return null; } })();
const WHOSE = TOUR ? { 'X-Example': '1' } : {};

// What you change belongs to the character you see. The game, the overlay or another window can have chosen another one a moment ago, then the app refuses it
const sending = () => ({ 'Content-Type': 'application/json', 'X-Token': window.TOKEN, ...WHOSE, ...(!TOUR && SETUP.profileStart ? { 'X-Character': encodeURIComponent(SETUP.profileStart) } : {}) });

let running = 0;  // questions to the AI and everything else whose answer would be lost if the page was loaded again
// box: shows “thinking” while this question to the AI is answered. It says there that others come first
const asksAi = (path, d) => path.startsWith('/api/ai/') || path === '/api/guide/gear' || path === '/api/skills/guide' || path === '/api/setup' && d?.action === 'build';
const noConnection = () => Promise.reject(new Error(L('No connection to the app. Is “PoE 2 Armory” still running?')));  // the browser only says “Failed to fetch”
async function api(path, data, box = null, retry = true) {
  if (path.startsWith('/api/ai/') && !await aiReady()) throw new Error(L('No AI is set up yet.'));
  const opt = data === undefined ? { headers: WHOSE } : {
    method: 'POST', headers: { ...sending(), ...(asksAi(path, data) ? { 'X-In-Line': '1' } : {}) }, body: JSON.stringify(data),
  };
  if (data !== undefined) running++;
  const r = await fetch(path, opt).catch(noConnection).then(x => x.status === 202 ? inLine(x, box) : x).finally(() => { if (data !== undefined) { running--; poll.newest = poll.asked; } });  // what poll() has asked before is out of date
  if (r.status === 403 && data !== undefined && retry) {
    // The app was restarted and has a new token: get it from our own page and repeat the request once
    const html = await fetch('/', { cache: 'no-store' }).then(x => x.text()).catch(() => '');
    const m = html.match(/window\.TOKEN = "([0-9a-f]+)"/);
    if (m && m[1] !== window.TOKEN) { window.TOKEN = m[1]; return api(path, data, box, false); }
  }
  if (r.status === 409) poll(true);  // it loads the page of the other character
  const unread = { error: L`Response ${r.status}` }, j = await r.json().catch(() => unread);
  if (j.unsaved) { showUnsaved(LS(j.error), j.unsaved); throw Object.assign(new Error(LS(j.error)), { shown: true }); }  // the request is used up
  if (!r.ok || j === unread) throw new Error(LS(j.error) || L`Error ${r.status}`);  // the state of the update also has an “error”, that is an answer
  if (j.game_language && j.game_language !== gameTexts) {
    gameTexts = j.game_language; gameLanguage = gameTexts.split('+')[0]; IN_GAME = {}; NAMES = {}; NAMES_RX = null;
    if (gameLanguage !== 'en') api('/api/stash-names').catch(() => {}); // also what is not in the stash yet
    window.dispatchEvent(new Event('gamelanguage'));
  }
  for (const [k, v] of Object.entries(j.in_game || {})) IN_GAME[k] = typeof v === 'string' ? v.replace(/[<>]/g, '') : v;  // they come from poe2db.tw: texts, never HTML
  if (j.names && !Array.isArray(j.names)) { Object.assign(NAMES, j.names); NAMES_RX = null; }
  return j;
}
// The browser only has six connections to the app. So questions to the AI wait in the app, and the page asks once a second for all of them together
const LINE = { waiting: {}, failed: 0 };
async function inLine(r, box) {
  const id = (await r.json()).in_line;
  await new Promise((done, fail) => { LINE.waiting[id] = { done, fail, box }; if (Object.keys(LINE.waiting).length === 1) setTimeout(askLine, 1000); });
  return fetch(`/api/ai/answer?id=${id}`).catch(noConnection);
}
async function askLine() {
  try {
    const { ahead } = await fetch('/api/ai/line?' + Object.keys(LINE.waiting).map(id => `id=${id}`).join('&')).then(r => r.json());
    LINE.failed = 0;
    for (const [id, n] of Object.entries(ahead)) {
      const w = LINE.waiting[id];
      if (n === null) { delete LINE.waiting[id]; w.done(); } else showPlace(w, n);
    }
  } catch {
    if (++LINE.failed > 4) {
      for (const w of Object.values(LINE.waiting)) noConnection().catch(w.fail);
      LINE.waiting = {}; LINE.failed = 0;
    }
  }
  if (Object.keys(LINE.waiting).length) setTimeout(askLine, 1000);
}
function showPlace(w, n) {
  const box = w.box && (document.getElementById(w.box.id) || w.box), text = box?.matches('.thinking, button') ? box : box?.querySelector('.thinking');  // the list may have been drawn again
  if (!text || n === w.ahead || !n && !w.ahead) return;
  if (!w.ahead) w.text = text.innerHTML;
  text.innerHTML = !n ? w.text : text.matches('button') ? L`In line: ${n}` : L`Three questions are being answered already, this one is number ${n} in line`;
  w.ahead = n;
}
// Answers can overtake each other, and one that was on its way while something was saved knows nothing of it: what you have just archived, ticked or deleted would be back.
// use(answer) is only called if `load` has no newer one yet
async function newest(load, answer, use) {
  const n = load.asked = (load.asked || 0) + 1;
  let j;
  try { j = await answer; } catch (e) { if (n < load.has) return; throw e; }
  if (n < load.has) return;
  load.has = n;
  use(j);
}
// A tab that cannot be loaded says why and has a button to try again
const notLoaded = (e, tab) => `<div class="error">${esc(e.message)} <button class="button small" data-again="${tab}">${L('Try again')}</button></div>`;
document.addEventListener('click', async e => {
  const b = e.target.closest('[data-again]');
  if (!b) return;
  busy(b);
  await { advisor: loadAdvisor, archive: loadArchive, skills: window.loadSkills, campaign: window.loadCampaign, endgame: window.loadEndgame }[b.dataset.again]();
  busy(b, false);
  (b.isConnected ? b : $(`.tab.active [data-again="${b.dataset.again}"]`))?.focus();  // it failed again
});
// The answer to a click is newer than everything that was asked before it came. But if another click was answered meanwhile, nobody knows which of the two the app has saved last: then it asks again()
async function justSaved(load, answer, use, again = load) {
  const before = load.clicks || 0, j = await answer, alone = before === (load.clicks || 0);
  load.clicks = (load.clicks || 0) + 1;
  if (alone) { load.has = load.asked = (load.asked || 0) + 1; use(j); } else await again();
  return j;
}
// The app works with the English texts of the items. If the game runs in another language, the server sends the texts as they are there:
// G('Evasion Rating') → “Ausweichwert”. Without an entry the English text stays.
let gameLanguage = 'en', gameTexts = 'en', IN_GAME = {}, NAMES = {}, NAMES_RX = null;
// Names in an answer of the AI, which only knows the English ones: “Entangle” → “Umschlingung”
function namesOfGame(t) {
  const all = Object.keys(NAMES);
  if (!all.length) return t;
  NAMES_RX ??= new RegExp(`(?<![\\w-])(?:${all.sort((a, b) => b.length - a.length).map(n => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/'/g, "['’]")).join('|')})(?!\\w)`, 'g');  // also in “l’Exalted Orb” and “Exalted Orb-Wurf”
  return t.replace(NAMES_RX, n => NAMES[n.replace(/’/g, "'")] ?? n);
}
const G = text => (Object.hasOwn(IN_GAME, text) ? IN_GAME[text] : text);
// For lists of names: in the order of what is shown, with the rules of the language of the game. shown: what a row is called there
function byName(shown) {
  const { compare } = new Intl.Collator(Language.tag(gameLanguage || 'en'), { numeric: true });
  return (a, b) => compare(shown(a), shown(b));
}
// Words of the character panel are English like in an English game. If game and app have the same language, they are in that language
const panelWord = t => (!window.LANGUAGE.key.endsWith('+game') ? t : L(t) !== t ? L(t) : LS(t));
const gameWord = t => (G(t) === t ? panelWord(t) : G(t)); // any word that stands in the game as well: always as it is there
const loadJson = p => api(p);

// ---------- Markdown (small, enough for the answers of the AI) ----------
function inline(t) {
  return t.replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/~~([^~]+)~~/g, '<del>$1</del>').replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>');
}
// The AI writes its verdicts in English in every language, the app shows them in yours: “**Craft:** …” → “**Craften:** …”
const aiText = t => namesOfGame(t || '').replace(/\*\*(Equip|Buy|Craft|Keep|Discard|Run|Reroll)(?=(?:\s*[:(=][^*\n]*)?\*\*(?![\w-]))/g, (m, verdict) => '**' + LS(verdict));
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
const TABS = ['character', 'campaign', 'endgame', 'skills', 'tree', 'stash', 'loot', 'advisor', 'archive', 'settings'];
// Addresses with the names until December 2026, e.g. bookmarks
const OLD_TABS = { charakter: 'character', kampagne: 'campaign', baum: 'tree', lager: 'stash', beute: 'loot', berater: 'advisor', archiv: 'archive', einrichtung: 'setup' };
function showTab(t) {
  if (!TABS.includes(t)) t = 'character';
  $$('#tabs button').forEach(b => { b.classList.toggle('active', b.dataset.tab === t); b.setAttribute('aria-current', b.dataset.tab === t ? 'page' : 'false'); });
  $$('.tab').forEach(s => s.classList.toggle('active', s.id === 'tab-' + t));
  tip.style.display = 'none';
  if (t === 'advisor') loadAdvisor();
  if (t === 'settings' && window.loadSettings) window.loadSettings();
  if (t === 'settings' && window.readOverlay) window.readOverlay();  // only in the overlay
  if (t === 'archive') loadArchive();
  if (t === 'tree' && window.showTree) window.showTree();
  if (t === 'skills' && window.loadSkills) window.loadSkills();
  if (t === 'campaign' && window.loadCampaign) window.loadCampaign();
  if (t === 'character' && window.loadPobCalc) window.loadPobCalc().catch(() => {});
  if (t === 'endgame' && window.loadEndgame) window.loadEndgame();
  if (window.pobGoOn) window.pobGoOn('tab-' + t);
  history.replaceState(null, '', '#' + t + (t === 'stash' ? '/' + stashTab : ''));
}
$$('#tabs button').forEach(b => b.addEventListener('click', e => { showTab(b.dataset.tab); if (e.detail) b.blur(); }));  // after a click with the mouse no frame for the keyboard, it came back every time the overlay was opened
document.addEventListener('click', e => { if (e.detail && e.target.matches('.switch input')) e.target.blur(); });  // the same for the switches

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
  // Slots you reach with the keyboard show it as well, see arrowKeys()
  el.addEventListener('focusin', e => {
    const html = e.target.matches('[data-place]:focus-visible') && find(e.target), r = e.target.getBoundingClientRect();
    if (html) showTip({ clientX: r.right - 14, clientY: r.bottom - 10 }, html);
  });
  el.addEventListener('focusout', e => { if (e.target.dataset.place) tip.style.display = 'none'; });
}
const rarityClass = it => ({ Normal: 'rar-normal', Magic: 'rar-magic', Rare: 'rar-rare', Unique: 'rar-unique', Currency: 'rar-currency' }[it?.rarity] || 'rar-normal');
const withRange = t => esc(t).replace(/(\d)\((-?[\d.,]+)-(-?[\d.,]+)\)/g, '$1<span class="range">($2–$3)</span>');
const iconUrl = names => '/api/icon?' + (names || []).filter(Boolean).map(n => 'name=' + encodeURIComponent(n)).join('&');
// Wiki: the search jumps straight to the page if it exists
const wikiUrl = n => 'https://www.poe2wiki.net/index.php?title=Special%3ASearch&go=Go&search=' + encodeURIComponent(n);
const wikiName = it => it.rarity === 'Unique' || /Gem/.test(it.class || '') ? it.name : (it.base || (it.icon_names || []).slice(-1)[0] || it.name);
const wikiLink = n => L`<a class="wiki-link" href="${wikiUrl(n)}" target="_blank" rel="noopener" title="Open “${esc(n)}” in the poe2wiki">Wiki</a>`;
// Image with a quiet placeholder until it is there; if there is none, a neutral symbol stays. A single point means: the app is still loading others, so ask again
const IMAGE_MISSING = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" fill="none" stroke="#8a8172" stroke-width="2"><path d="M24 7l14 10-5 20H15L10 17z" opacity=".55"/><path d="M10 17h28M24 7v30" opacity=".3"/></svg>');
function imageThere(el) {
  if (el.dataset.src) return;
  if (el.naturalWidth > 1) { el.classList.remove('loading'); return; }
  const n = el.dataset.asked = (+el.dataset.asked || 0) + 1;
  setTimeout(() => { if (el.isConnected) askAgain(el, el.src); }, Math.min(1000, 300 * n));
}
const askAgain = (el, src) => { el.src = src.replace(/&new=\d+$|$/, '&new=' + Date.now()); };
// instead: another symbol, or '' if something else is behind it
function imageMissing(el, instead = IMAGE_MISSING) {
  if (el.dataset.src) return;
  el.dataset.src = el.src; el.classList.remove('loading'); el.classList.add('missing');
  if (instead) el.src = instead; else el.hidden = true;
}
function retryImages() {
  document.querySelectorAll('img.missing').forEach(el => {
    const s = el.dataset.src; delete el.dataset.src;
    el.classList.remove('missing'); el.classList.add('loading'); el.hidden = false; askAgain(el, s);
  });
}
// After the first download, and when the source answers again. As long as nothing has changed, nobody asks for them
function missingImages(now) {
  const last = missingImages.last; missingImages.last = now;
  if (last && (last.running && !now.running || last.again !== now.again)) retryImages();
}
const iconImg = (names, cls = '') => `<img class="image loading ${cls}" loading="lazy" src="${iconUrl(names)}" alt="" onload="imageThere(this)" onerror="imageMissing(this)">`;

const range = t => String(t).replace(/(\d)--(\d)/g, '$1 – -$2').replace(/(\d)-(\d)/g, '$1–$2');  // (-25--15)
// Classification of a mod: T1 is the best tier, the item level limits what is possible at all
function tierSentence(it, i) {
  if (i.best == null) return L`Tier ${i.tier} of ${i.of}`;
  return i.best === i.tier
    ? L`Highest tier for item level ${it.ilvl}` + (i.next_from ? L`, T${i.tier - 1} needs item level ${i.next_from}` : L(' and overall'))
    : L`Up to T${i.best} possible: ${range(G(i.best_text))}`;
}
function tiersHtml(it, key) {
  const mods = it.mods.filter(m => m.info && m.info.fits), p = it.open_affixes;
  if (!mods.length) return '';
  const best = mods.filter(m => m.info.best === m.info.tier).length;
  const open = p ? [p.prefix ? L`${p.prefix} prefix` : '', p.suffix ? L`${p.suffix} suffix` : ''].filter(Boolean).join(', ') : '';
  return L`<details class="more tiers" ${stayOpen(key)}><summary>Mod tiers: ${best} of ${mods.length} at the maximum for item level ${it.ilvl}${open ? L` · open: ${open}` : ''}</summary>` +
    mods.map(m => L`<div class="delta"><span>${esc(G(m.lines[0]).replace(/\((-?[\d.,]+)-(-?[\d.,]+)\)/g, ''))}</span><span class="vn"><b class="${m.info.best === m.info.tier ? 'highest' : ''}">T${m.info.tier}/${m.info.of}</b> ${esc(tierSentence(it, m.info))}</span></div>`).join('') +
    L('<div class="quiet small">T1 is the best tier. Data: poe2db.tw, checked against the item text from the game.</div></details>');
}
function baseHtml(b) {
  if (!b) return '';
  const z = k => L`${esc(G(b[k]))} <span class="quiet">(from level ${b[k + '_level']}: ${esc([...b[k + '_values'].map(([name, value]) => `${G(name)} ${value}`), ...b[k + '_implicit'].map(G)].join(', '))})</span>`;
  return L`<div class="var-info">Base: ${z('own')}. For your level there is ${z('best')}.</div>`;
}
// A line of an item from a game in another language that is not in the dictionary: shown as it is, with a mark
function unknownLine(z, show = esc) {
  const known = z.replace(/ \(untranslated\)$/, '');
  return known === z ? show(z) : L`<span class="unknown-line" title="The app does not know this line yet. It is missing from the comparison.">${show(known)} ?</span>`;
}
function itemHtml(it) {
  if (!it) return '';
  const blocks = [];
  const b1 = [`<div class="tt-grey">${esc(G(it.class))}</div>`];
  for (const [l, v] of it.properties) {
    const aug = /\(augmented\)/.test(v);
    b1.push(`<div><span class="tt-grey">${esc(G(l))}: </span><span class="${aug ? 'tt-aug' : 'tt-white'}">${esc(v.replace(/\s*\((augmented|unmet)\)/g, ''))}</span></div>`);
  }
  // Flasks and charms: the main values are free lines in the header (“Recovers 788 Life over 4 Seconds”, “Lasts 4 Seconds” …)
  if (/^(Life Flasks|Mana Flasks|Charms)$/.test(it.class)) {
    for (const z of it.other.filter(z => !/\.$/.test(z.trim()) && !/^Used when /.test(z))) {
      b1.push(`<div class="${/\(augmented\)/.test(z) ? 'tt-aug' : 'tt-white'}">${esc(G(z).replace(/\s*\(augmented\)/g, ''))}</div>`);
    }
  }
  if (it.quality != null) b1.push(`<div><span class="tt-grey">${G('Quality')}: </span><span class="tt-aug">+${it.quality}%</span></div>`);
  if (it.stack) b1.push(`<div><span class="tt-grey">${G('Stack Size')}: </span><span class="tt-white">${esc(it.stack)}</span></div>`);
  blocks.push(b1.join(''));
  const a = it.requirements || {};
  const req = [a.level ? `${gameWord('Level')} <span class="tt-white">${a.level}</span>` : null,
    ...['str', 'dex', 'int'].filter(k => a[k]).map(k => `<span class="tt-white">${a[k]}</span> ${G(ATTR[k])}`)].filter(Boolean);
  if (req.length) blocks.push(`<div class="tt-grey">${G('Requires')}: ${req.join(', ')}</div>`);
  const b3 = [];
  if (it.sockets) b3.push(`<div class="tt-grey">${G('Sockets')}: <span class="tt-socket">${'◆'.repeat(it.sockets)}</span></div>`);
  if (it.ilvl != null) b3.push(`<div class="tt-grey">${G('Item Level')}: <span class="tt-white">${it.ilvl}</span></div>`);
  if (b3.length) blocks.push(b3.join(''));
  if (it.runes.length) blocks.push(it.runes.map(r => `<div class="tt-rune">${unknownLine(G(r))}</div>`).join(''));
  if (it.skills.length) blocks.push(it.skills.map(s => `<div class="tt-skill">${G('Grants Skill')}: ${esc(G(s))}</div>`).join(''));
  const modHtml = m => {
    const kind = { prefix: 'P', suffix: 'S', implicit: 'Impl', unique: gameWord('Unique') }[m.kind] || '';
    const flags = m.flags.map(f => ({ fractured: gameWord('fractured'), desecrated: L('desecrated'), crafted: L('Essence') }[f]));
    const i = m.info && m.info.fits ? m.info : null;
    const tag = [kind + (m.tier ? ' T' + m.tier + (i ? '/' + i.of : '') : ''), ...flags].filter(Boolean).join(' · ');
    const best = i && i.best === i.tier;
    return m.lines.map((z, n) => `<div class="tt-mod ${m.kind} ${m.flags.join(' ')}">${unknownLine(G(z), withRange)}${n === 0 && tag ? `<span class="tag${best ? ' highest' : ''}"${i ? ` title="${esc(tierSentence(it, i))}"` : ''}>${esc(tag)}</span>` : ''}</div>`).join('');
  };
  const impl = it.mods.filter(m => m.kind === 'implicit'), expl = it.mods.filter(m => m.kind !== 'implicit');
  if (impl.length) blocks.push(impl.map(modHtml).join(''));
  if (expl.length) blocks.push(expl.map(modHtml).join(''));
  if (!it.mods.length && it.other.length) blocks.push(it.other.map(s => `<div class="tt-grey">${unknownLine(G(s))}</div>`).join(''));
  if (it.flags.length) blocks.push(`<div class="tt-fractured">${esc(it.flags.map(G).join(' · '))}</div>`);
  return `<div class="tt ${rarityClass(it)}"><div class="tt-header"><div class="tt-name">${esc(G(it.name))}</div>` +
    (it.base && it.base !== it.name ? `<div class="tt-name">${esc(G(it.base))}</div>` : '') +
    `</div><div class="tt-body">${blocks.join('<div class="tt-divider"></div>')}</div></div>`;
}
function nameTip(name, rows) {
  return `<div class="tt rar-currency"><div class="tt-header"><div class="tt-name">${esc(G(name))}</div></div><div class="tt-body">${rows}</div></div>`;
}

// ---------- Header ----------
function renderHeader() {
  const st = S.status;
  const act = $('#act'), now = String(S.char.act);  // it keeps the focus after a choice, but has to follow when the game log says that you are in the next act
  if (!act.saving && (document.activeElement !== act || act.dataset.saved !== now)) act.value = act.dataset.saved = now;
  const lg = $('#logger');
  lg.className = 'lamp' + (st.logger ? ' on' : '');
  lg.textContent = st.logger ? L('Logger') : L('Logger off');
  lg.title = st.last ? L`Last copied: ${st.last.name} → ${LS(st.last.target)} (${st.last.time.slice(11, 16)})` : L('Press Ctrl+Alt+C in the game');
  $('#vendor-mode').checked = !!st.vendor_mode;
  $('#keep-mode').checked = !!st.keep_mode;
  $('#stash-mode').checked = !!st.stash_mode;
  $('#gem-mode').checked = !!st.gem_mode;
  $('#gear-mode').checked = !!st.gear_mode;
  $('#gear-switch').hidden = !st.gear_mode || !!st._gear_setup;  // only there while it is on: a forgotten one would overwrite your gear with loot
  renderGearMode(st);
  if (S.images) missingImages(S.images);
  aiState(S.ai);
  $('#loot-count').textContent = S.drops_count || '';
  instanceStart = instanceStart || S.instance;
  $('#banner').innerHTML = st.waiting_for ? L`The AI is still answering for ${esc(S.char.name || S.profile)}. After that the app changes to ${esc(st.waiting_for)}. What you copy in the game until then belongs to ${esc(st.waiting_for)}.` : S.instance !== instanceStart ? L('The app was restarted. <a href="#" onclick="location.reload();return false">Reload the page</a> to get everything up to date.') : '';
}
$('#act').addEventListener('change', async e => {
  const act = e.target;
  act.saving = (act.saving || 0) + 1;  // with the arrow keys the next choice can be faster than the answer to this one
  const saved = await saveChar({ act: +act.value });
  act.saving--;
  if (!saved) act.value = String(S.char.act);
});
const copyMode = (what, box) => api(`/api/${what}/mode`, { on: box.checked }).catch(e => { showMessage(e.message); }).then(() => poll(true));  // then the switch shows what is on
$('#vendor-mode').addEventListener('change', e => copyMode('vendor', e.target));
$('#keep-mode').addEventListener('change', e => copyMode('keep', e.target));
$('#stash-mode').addEventListener('change', e => copyMode('stash', e.target));
async function gearMode(on) { try { await api('/api/gear/mode', { on, set: weaponSet }); } catch (e) { showMessage(e.message); } poll(true); }
// The set the inventory shows is the one that is overwritten, so there is only one switch
async function chooseWeaponSet(n) {
  try { if (S.status.gear_mode) S.status.gear_set = (await api('/api/gear/mode', { on: true, set: n })).gear_set; } catch (e) { showMessage(e.message); }
  weaponSet = n;
  renderGearMode(S.status); renderInventory();
}
$('#gear-mode').addEventListener('change', e => gearMode(e.target.checked));
$('#gear-button').addEventListener('click', () => gearMode(!S.status.gear_mode));
$('#gear-note').addEventListener('click', async e => {
  if (e.target.closest('[data-gear-stop]')) return gearMode(false);
  const b = e.target.closest('[data-gear]'), set = e.target.closest('[data-gear-set]');
  if (set) return chooseWeaponSet(+set.dataset.gearSet);
  if (!b) return;
  try { await api('/api/gear/undo', { slot: b.dataset.gear || null }); } catch (err) { showMessage(err.message); }
  poll(true);
});
let gearNote = '';
function renderGearMode(st) {
  const button = $('#gear-button'), last = st.gear_mode && st.gear_last;
  if (st.gear_mode && st.gear_set) weaponSet = st.gear_set;
  button.classList.toggle('gold', !!st.gear_mode);
  button.setAttribute('aria-pressed', !!st.gear_mode);
  button.textContent = st.gear_mode ? L('Stop overwriting') : L('Overwrite gear');
  const html = !st.gear_mode ? '' : infoBox([L`<b>Your gear is being overwritten.</b> Every item you copy in the game (Ctrl+Alt+C) replaces the one in its slot. The old one goes to the archive.` + ` <button class="button mini" data-gear-stop>${L('Stop overwriting')}</button>` +
    `<div class="gear-sets">${L('Weapons go to:')} ${Array.from({ length: S.weapon_sets.possible }, (_, i) => i + 1).map(n =>
      `<button class="button mini${n === weaponSet ? ' gold' : ''}" data-gear-set="${n}" aria-pressed="${n === weaponSet}">${L`Weapon set ${n}`}</button>`).join(' ')}</div>`,
    ...(last ? [`<b>${esc(LS(last.label))}</b>: ${last.old ? `${esc(G(last.old))} → ` : ''}${esc(G(last.name))} <span class="gear-undo"><button class="button mini" data-gear="">${L('Undo')}</button>` +
      `${last.others.map(o => ` <button class="button mini" data-gear="${o.slot}" title="${esc(L`Replaces ${G(o.name)}`)}">${esc(L`${LS(o.label)} instead`)}</button>`).join('')}</span>`] : [])]);
  if (html !== gearNote) $('#gear-note').innerHTML = gearNote = html;  // not at every update, a click could get lost
}
$('#gem-mode').addEventListener('change', e => copyMode('skills', e.target));
async function saveChar(d) {  // false: not saved, the player knows it
  try { await api('/api/character', d); return true; } catch (e) { showMessage(e.message); return false; } finally { poll(true); }
}

// ---------- Character: inventory (gear) ----------
let weaponSet = 1; // which weapon set the inventory shows
function renderInventory() {
  if (!INVENTORY || !S) return;
  if (weaponSet > S.weapon_sets.possible) weaponSet = 1;
  const inSet = slot => (weaponSet > 1 && ['weapon', 'offhand'].includes(slot) ? slot + weaponSet : slot);
  const weapon = S.equip[inSet('weapon')], twoHanded = weapon && TWO_HANDED.includes(weapon.class);
  let h = `<div class="panel-title">${esc(panelWord('Inventory'))}</div>` +
    `<div class="weapon-sets" role="group" aria-label="${esc(L('Weapon set'))}">${Array.from({ length: S.weapon_sets.possible }, (_, i) => i + 1).map(n => `<button type="button" data-set="${n}" ` +
      `class="${n === weaponSet ? 'active' : ''}${S.weapon_sets.used.includes(n) ? '' : ' unused'}" aria-pressed="${n === weaponSet}" title="${esc(L`Weapon set ${n}`)}">${'I'.repeat(n)}</button>`).join('')}</div>`;
  for (const [place, [x, y, w, hh]] of Object.entries(INVENTORY.slots)) {
    if (place === 'ring3' && S.ring_slots < 3) continue;  // only one notable gives it
    const slot = inSet(place);
    const locked = slot.startsWith('charm') && +slot.slice(5) > S.charm_slots.count, it = S.equip[slot], pos = `left:${x}%;top:${y}%;width:${w}%;height:${hh}%`;
    const named = (role, name) => `data-place="${place}" tabindex="-1" role="${role}" aria-label="${esc(`${LS(S.slot_label?.[slot] || slot)}: ${name}`)}"`;
    if (it) h += `<div class="islot" ${named('button', G(it.name))} style="${pos}" data-slot="${slot}">${iconImg(it.icon_names)}</div>`;
    else if (place === 'offhand' && twoHanded && !S.equip[slot]) h += `<div class="islot ghost" ${named('button', G(weapon.name))} style="${pos}" data-slot="${inSet('weapon')}">${iconImg(weapon.icon_names)}</div>`;
    else h += `<div class="islot empty${locked ? ' locked' : ''}" ${named('img', L('none'))} ${locked ? `title="${esc(L('This charm slot is not unlocked yet.'))}"` : ''} style="${pos};--outline:url('/static/frames/slot-${place.replace(/\d/, '')}.svg')" data-label="${esc(S.slot_label?.[slot] || slot)}"></div>`;
  }
  drawAgain($('#inventory'), `<div class="inv-area">${h}</div>`);
  renderWeaponSet();
  renderCharmSlots();
}
// What is different while another weapon set is active, and how a weapon gets into it
function renderWeaponSet() {
  const x = (S.calculated.sets || []).find(y => y.set === weaponSet), r = S.calculated.resi;
  $('#weapon-set').innerHTML = weaponSet === 1 ? (S.calculated.sets || []).filter(y => y.missing.length).map(y => L`<div class="warning small">⚠ Weapon set ${y.set}: ${missingText(y)}</div>`).join('')
    : !x ? L`<div class="quiet small">Weapon set ${weaponSet} is empty. Copy the weapon in the game, then choose the set at the item in the loot tab. Do you use the same weapon in both sets?
        <button class="button mini" data-same="weapon${weaponSet}">Use the weapon of set 1</button></div>`
      : L`<div class="small">While set ${weaponSet} is active: ${Object.keys(ELEM).map(e => `<span class="e-${e}">${ELEM[e]}</span> <span class="${x.resi[e].value < r[e].value ? 'minus' : ''}">${x.resi[e].value}%</span>`).join(' · ')}` +
        `${x.spirit == null ? '' : ` · ${G('Spirit')} ${x.spirit}`}</div>` + (x.missing.length ? `<div class="warning small">⚠ ${missingText(x)}</div>` : '');
}
const needName = n => (n === 'Skill gems' ? L('Skill gems') : G(n));  // an export code does not say which gem it is
const missingText = x => x.missing.map(m => m.attr === 'level' ? L`${esc(S.slot_label[m.slot])} requires level ${m.needs}` : L`${esc(m.slot === 'gem' ? needName(m.name) : S.slot_label[m.slot])} needs ${m.needs} ${G(ATTR[m.attr])}, you would only have ${m.has}`).join(' · ');
$('#weapon-set').addEventListener('click', async e => {
  const b = e.target.closest('[data-same]');
  if (!b) return;
  try { await api('/api/setup', { action: 'same_slot', slot: b.dataset.same }); await poll(true); } catch (err) { showMessage(err.message); }
});
// How many charm slots there are: counted by the app, or chosen. A new charm is only compared with that many
function renderCharmSlots() {
  const c = S.charm_slots, box = $('#charm-slots');
  if (box.contains(document.activeElement)) return;
  const name = x => (x.kind === 'gear' ? LS(x.name) : x.kind === 'other' ? L('Other') : LS(G(x.name)));
  box.innerHTML = L`<label title="A new charm is only compared with this many. The app counts belt, quest, passive tree, runes and idols by itself.">Charm slots
    <select><option value="">${L`Automatic: ${c.found}`}</option>${Array.from({ length: c.max }, (_, i) => `<option ${c.chosen === i + 1 ? 'selected' : ''}>${i + 1}</option>`).join('')}</select></label>` +
    ` <span class="quiet small">${c.sources.map(x => `${esc(name(x))} +${x.n}`).join(' · ')}</span>` +
    (c.worn > c.count ? L`<div class="warning small">You are wearing ${c.worn} charms. Please choose the right number.</div>` : '');
}
$('#charm-slots').addEventListener('change', async e => { e.target.blur(); if (!await saveChar({ charm_slots: +e.target.value || null })) renderCharmSlots(); });
arrowKeys($('#inventory'));
tooltipArea($('#inventory'), t => { const el = t.closest('[data-slot]'); return el ? itemHtml(S.equip[el.dataset.slot]) + L('<div class="tip-note">Click: open in wiki</div>') : ''; });
$('#inventory').addEventListener('click', e => { const b = e.target.closest('[data-set]'); if (b) { chooseWeaponSet(+b.dataset.set); return; } const el = e.target.closest('[data-slot]'); const it = el && S.equip[el.dataset.slot]; if (it) window.open(wikiUrl(wikiName(it)), '_blank', 'noopener'); });

// ---------- Loot ----------
async function loadDrops() {
  await newest(loadDrops, api('/api/drops'), j => {
    drops = j.drops; kept = j.kept || []; dropsHash = j.drops_hash; pobInfo = j.pob; renderLoot(); renderKept();
  });
}
const CATEGORY = { gear: L('Gear'), currency: L('Currency'), flask: L('Flask'), charm: L('Charm'), other: L('Other') };
function deltaRow(label, before, after, unit = '', lowerIsBetter = false) {
  const d = after - before, better = lowerIsBetter ? d < 0 : d > 0, show = forUnit(unit, d);
  const cls = d === 0 ? 'same' : better ? 'plus' : 'minus';
  return `<div class="delta"><span>${label}</span><span><span class="vn">${show(before)}${unit} → ${show(after)}${unit}</span> <span class="${cls}">${d > 0 ? '+' : ''}${show(d)}${unit}</span></span></div>`;
}
function waystoneCard(d) {
  const it = d.item, w = d.waystone;
  const verdict = { dangerous: [L('Danger'), 'u-discard ws-red'], caution: [L('Be careful'), 'u-keep'], ok: [L('Fine for your build'), 'u-equip'] }[w.verdict];
  const bonuses = Object.entries(w.bonuses).map(([k, v]) => `<span class="ws-bonus">${esc(G(k))}: <b>${esc(v)}</b></span>`).join('');
  const mods = w.mods.map(m => `<div class="ws-mod ${m.level || ''}">${esc(G(m.text))}${m.reason || m.unknown ? `<span class="quiet small"> · ${m.reason ? esc(LS(m.reason)) : L('no rating')}</span>` : ''}</div>`).join('');
  const r = L`<div class="cmp-header">${esc(d.time.slice(11, 16))} · Waystone${w.tier ? L(' Tier ') + w.tier : ''} · ` +
    (d.market ? `${marketChip(d.market)} · ` : '') +
    `<span class="verdict ${verdict[1]}">${verdict[0]}</span>` +
    (d.verdict ? L` · <span class="verdict u-${d.verdict.toLowerCase()}">AI: ${esc(LS(d.verdict))}</span>` : '') + `</div>` +
    (bonuses ? `<div class="ws-bonuses">${bonuses}</div>` : '') + (mods || L('<div class="quiet">No mods recognised.</div>')) +
    L`<div class="quiet small" style="margin-top:6px">Rating by the app: red = dangerous for your build, yellow = be careful.<span data-ai> The AI rates it in more detail.</span></div>` +
    L`<div class="button-group" style="margin-top:10px"><button class="button gold small" data-ai data-action="ai" data-id="${d.id}">Ask AI</button>` +
    L`<button class="button small" data-action="archive" data-id="${d.id}">${L('Archive', 'button')}</button></div><div class="ai-answer md" id="answer-${d.id}"></div>`;
  return `<div class="loot-card"><div class="loot-left">${iconImg(it.icon_names, 'loot-icon')}${itemHtml(it)}</div>` +
    L`<div class="window comparison"><h4>Waystone check</h4>${r}</div></div>`;
}
// Market offer: the price and whether the stash covers it (calculated by the app, the AI gets the same numbers)
function marketChip(m) {
  const status = m.has == null ? L('stock unknown') : m.affordable ? L`you have ${fmt(m.has)} · ${m.share}%` : L`you have ${fmt(m.has)}: not enough`;
  const why = m.name ? L('Copy this currency in Stash mode, then the app knows how much you have.') : L`The app does not know which currency “${m.short}” is, so it cannot compare it with your stash.`;
  return L`<span class="source-market ${m.affordable === false ? 'too-dear' : ''}" title="Price note: ${esc(m.raw)}">Market · ${esc(m.name ? m.display.replace(m.name, G(m.name)) : m.display)}</span>` +
    ` <span class="quiet small"${m.has == null ? ` title="${esc(why)}"` : ''}>(${esc(status)})</span>`;
}
// A remark about the weapon starts with its class: “Bows: not a weapon for your build …”
const remark = (t, cl) => namesOfGame(LS(t.startsWith(`${cl}:`) ? G(cl) + t.slice(cl.length) : t));
function lootCard(d) {
  const it = d.item, v = d.comparison;
  if (!it) return `<div class="loot-card"><pre>${esc(d.text)}</pre></div>`;
  if (d.waystone) return waystoneCard(d);
  const market = d.market, fromVendor = !market && d.vendor, forSale = fromVendor || !!market, extra = `extra-${d.id}`;
  const state = [d.verdict ? L`<span class="verdict u-${d.verdict.toLowerCase()}" title="Last AI verdict on this item">AI: ${esc(LS(d.verdict))}</span>` : '',
    market ? marketChip(market) : '', fromVendor ? L('<span class="source-vendor">Vendor item</span>') : ''].filter(Boolean).join(' · ');
  let r = state ? `<div class="cmp-header">${state}</div>` : '';
  if (d.craft) r += L`<div class="note craft">⚒ Crafting result: ${d.craft.kind === 'archive'
    ? L`previously “${esc(G(d.craft.name))}” (archived ${esc(d.craft.time.slice(11, 16))})` : L`your equipped “${esc(G(d.craft.name))}”`}.<span data-ai> The AI also gets the item before the craft and its own recommendation.</span></div>`;
  r += v.notes.map(h => `<div class="note">${esc(remark(h, it.class))}</div>`).join('');
  const equip = (slot, cls = 'small', text = '') => `<button class="button ${cls}" data-action="equip" data-id="${d.id}" data-slot="${slot}" title="${esc(`${forSale ? L('Bought: equip as') : L('Equip as')} ${LS(S.slot_label[slot])}`)}">` +
    `${text || (forSale ? L('Bought: equip') : L('Equip', 'button'))}</button>`;
  for (const va of v.variants) {
    const title = L`Instead of ${esc(LS(va.slot_label))}${va.old_name ? ' · ' + esc(G(va.old_name)) : L(' (empty)')}`;
    const inside = `<div class="variant-line"><div>${va.also ? '' : `<div class="var-title">${title}</div>`}<div class="var-say">${summaryLine(va)}</div></div>${va.impossible ? '' : equip(va.slot)}</div>` +
      otherWarnings(va) + pointChips(va) + allNumbers(va, `${d.id}:${va.slot}`);
    // Another kind of weapon or offhand, or the one of another set: folded up, because it is usually not what you want to replace
    r += va.also ? `<details class="variant also" ${stayOpen(`${d.id}:${va.slot}:also`)}><summary class="var-title">${title}</summary>${inside}</details>` : `<div class="variant">${inside}</div>`;
  }
  if ((v.other_slots || []).length) r += `<div class="button-group other-slots">${v.other_slots.map(s => equip(s, 'mini', `${forSale ? L('Bought: equip as') : L('Equip as')} ${esc(LS(S.slot_label[s]))}`)).join('')}</div>`;
  r += L`<div class="loot-foot"><button class="button gold small" data-ai data-action="ai" data-id="${d.id}">Ask AI</button>` +
    L`<button class="button small${d.verdict === 'Keep' ? ' gold' : ''}" data-action="keep" data-id="${d.id}" title="You put it in your stash: it goes on the “Kept” list.">${forSale ? L('Bought: keep') : L('Keep')}</button>` +
    L`<button class="button small" data-action="archive" data-id="${d.id}">${L('Archive', 'button')}</button>` + moreButton(extra) + '</div>' +
    `<div class="loot-extra" id="${extra}" ${openParts.has(extra) ? '' : 'hidden'}><div class="cmp-header">${esc(d.time.slice(11, 16))} · ${CATEGORY[v.category] || v.category} · ${wikiLink(wikiName(it))}` +
    (market ? '' : L`<button class="button mini" data-action="source" data-id="${d.id}" data-vendor="${fromVendor ? '' : '1'}" title="In case the app got it wrong">${fromVendor ? L('Is a drop') : L('Is a vendor item')}</button>`) + '</div>' +
    baseHtml(d.base) + tiersHtml(it, `${d.id}:tiers`) + craftBox('loot', d.id, d.crafting) + pobSource(v.variants) + `</div><div class="ai-answer md" id="answer-${d.id}"></div>`;
  return `<div class="loot-card"><div class="loot-left">${iconImg(it.icon_names, 'loot-icon')}${itemHtml(it)}</div><div class="window comparison">${r}</div></div>`;
}
// Items from a game in another language need a moment, when their type is copied for the first time
function lootInfo() {
  const n = S?.status.translating;
  $('#loot-info').innerHTML = [drops.length ? L`${drops.length} new item${drops.length === 1 ? '' : 's'}` : '',
    n ? L`<span class="thinking">Being translated: ${n}</span>` : ''].filter(Boolean).join(' · ');
}
function renderLoot() {
  lootInfo();
  $('#all-check').hidden = $('#all-archive').hidden = !drops.length;
  $('[data-more="loot-extra"]').toggleAttribute('data-ai', !drops.length);  // without loot only the AI has something to do there
  redraw($('#loot-list'), drops.length ? pobProblem() + drops.slice().reverse().map(lootCard).join('')
    : L`<div class="empty-note${kept.length ? ' small-empty' : ''}">No new loot. Press Ctrl+Alt+C on an item in the game and it shows up here right away.</div>`);
  // None of the items it is about is left: kept, equipped or archived
  if (checked.length && !$('#ai-all .thinking') && !drops.some(d => checked.includes(d.id))) { checked = []; $('#ai-all').innerHTML = ''; }
}
// Kept: is in the stash, the AI knows these items and its own reason from back then
function shortReason(g, lines = 3, most = 280) {
  const z = String(g || '').split('\n').map(s => s.trim()).filter(s => s && !/^\(\d{4}-/.test(s) && !/^#/.test(s));
  const s = z.slice(0, lines).join(' ').replace(/\*\*/g, '').replace(/^- /, '').replace(/ - /g, ' · ');
  if (s.length <= most) return s;
  let end = Math.max(s.lastIndexOf(' ', most - 10), most - 40);  // there are no blanks between the words of Japanese, Chinese and Thai
  while (/[\p{M}\udc00-\udfff]/u.test(s[end])) end--;  // a Thai letter keeps its vowel
  return s.slice(0, end) + ' …';
}
// One line for each item, a click opens the reason of the AI and the numbers
function keptRow(a) {
  const it = a.item, v = a.comparison;
  if (!it) return '';
  const variants = v?.variants || [], best = variants.find(va => va.slot === v.best), reason = aiText(a.reason_now || a.reason || '');
  const equip = (slot, cls, text) => `<button class="button mini ${cls}" data-kept="equip" data-id="${a.id}" data-slot="${slot}" title="${esc(`${L('Equip as')} ${LS(S.slot_label[slot])}`)}">${text}</button>`;
  const inside = variants.map(va => `<div class="variant"><div class="variant-line"><div><div class="var-title">${L`Instead of ${esc(LS(va.slot_label))}${va.old_name ? ' · ' + esc(G(va.old_name)) : L(' (empty)')}`}</div>` +
    `${variants.length > 1 ? `<div>${summaryLine(va)}</div>` : ''}</div>${variants.length > 1 && !va.impossible ? equip(va.slot, '', L('Equip', 'button')) : ''}</div>${otherWarnings(va)}${pointChips(va)}${allNumbers(va, `${a.id}:${va.slot}`)}</div>`).join('');
  const others = (v?.other_slots || []).map(s => equip(s, '', L`Equip as ${esc(LS(S.slot_label[s]))}`)).join('');
  return `<details class="kept-row" ${stayOpen(a.id)}><summary>${iconImg(it.icon_names, 'kept-icon')}` +
    `<span class="kept-what"><span class="kept-name ${rarityClass(it)}" data-kept-tip="${a.id}">${esc(G(it.name))}</span><span class="quiet small">${esc(it.base && it.base !== it.name ? G(it.base) : '')}</span></span>` +
    `<span class="kept-verdict">${a.verdict ? L`<span class="verdict u-${a.verdict.toLowerCase()}" title="Latest AI verdict">AI: ${esc(LS(a.verdict))}</span>` : ''}</span>` +
    `<span class="kept-say">${best ? summaryLine(best) : reason ? `<span class="quiet">${L('AI')}: ${esc(shortReason(reason))}</span>` : ''}</span>` +
    `${best && !best.impossible ? equip(best.slot, 'kept-equip', L('Equip', 'button')) : '<span></span>'}<span class="fold-arrow" aria-hidden="true">▸</span></summary>` +
    `<div class="kept-open">${reason ? L`<div class="kept-reason small">AI: ${esc(shortReason(reason, 99, 1200))}</div>` : ''}${inside}${others ? `<div class="button-group other-slots">${others}</div>` : ''}` +
    `${baseHtml(a.base)}${tiersHtml(it, `${a.id}:tiers`)}${craftBox('kept', a.id, a.crafting)}` +
    L`<div class="loot-foot"><span class="quiet small">kept since ${shortTime(a.time)}</span>${wikiLink(wikiName(it))}<button class="button mini kept-remove" data-kept="remove" data-id="${a.id}" title="Sold, salvaged or no longer in your stash">${L('Remove', 'kept item')}</button></div></div></details>`;
}
function renderKept() {
  $('#kept').hidden = !kept.length;
  redraw($('#kept-list'), kept.slice().reverse().map(keptRow).join(''));
}
$('#kept-check').addEventListener('click', e => askAi($('#ai-kept'), '/api/ai/kept', {}, e.target, L('Kept items')));
$('#kept').addEventListener('click', async e => {
  const k = e.target.closest('[data-kept]');
  const a = k && kept.find(x => x.id === k.dataset.id);
  if (!a) return;
  e.preventDefault();  // the button is inside of the line that opens the item
  if (k.dataset.kept === 'remove' && !await askYesNo(L`Remove “${G(a.item.name)}” from the list (sold, salvaged or gone)?`, L('Remove'))) return;
  const choice = k.dataset.kept === 'equip' ? await askEquip(a, k.dataset.slot) : {};
  if (!choice) return;
  try { await api('/api/kept', { action: k.dataset.kept, id: a.id, slot: k.dataset.slot, ...choice }); } catch (err) { return showMessage(err.message); }
  await loadDrops(); poll(true);
});
tooltipArea($('#kept'), el => { const k = el.closest('[data-kept-tip]'); const a = k && kept.find(x => x.id === k.dataset.keptTip); return a ? itemHtml(a.item) : null; });

// Asks before equipping. What is taken off goes to the archive or, if you want, to the kept items. If the AI wants to keep it, that is ticked
async function askEquip(d, slot) {
  const va = (d.comparison?.variants || []).find(v => v.slot === slot), old = S.weapon_sets.same.includes(slot) ? null : va ? va.old_name : S.equip[slot]?.name, reason = shortReason(aiText(va?.keep_old || '')).replace(/^[^:]*:\s*/, '');
  let box = null;
  const answer = await runDialog(L`<p>Equip “${esc(G(d.item.name))}” as ${esc(LS(S.slot_label[slot]))}?</p>
    ${old ? L`<label class="ask-check"><input type="checkbox" ${va?.keep_old ? 'checked' : ''}> <span>Keep “${esc(G(old))}” in the stash</span></label>
    <div class="quiet small ask-hint-check">${va?.keep_old ? `${L('AI')}: ${esc(reason)}` : L('Otherwise it moves to the archive.')}</div>` : ''}
    <div class="button-group"><button class="button gold" value="yes">Equip</button><button class="button" value="">Cancel</button></div>`, x => { box = x.querySelector('input'); });
  return answer === 'yes' ? { keep_old: !!box?.checked } : null;
}

// Without an AI, nothing that needs one is on the page (data-ai, data-no-ai). If one is set up and not ready at the moment, every button explains
// what is missing and leads to the choice (setup.js)
async function aiReady() {
  if (!S?.ai?.missing) return true;
  if (await askYesNo(L`This needs an AI, and none is ready yet. ${LS(S.ai.missing)}`, L('Set up an AI'))) showAiStep();
  return false;
}
// Answers of the AI can be closed, and opened in a window of their own that stays next to the game. That window shows what is in the
// localStorage, so it also changes when the answer of the same place changes: you can open it while the AI is still thinking.
let popped = '';  // id of the element whose answer is in that window
const answerTools = close => `<div class="answer-tools"><button type="button" data-answer="pop" title="${esc(L('In a window of its own, next to the game'))}" aria-label="${esc(L('In a window of its own, next to the game'))}">⧉</button>` +
  (close ? `<button type="button" data-answer="close" title="${esc(L('Close'))}" aria-label="${esc(L('Close'))}">×</button>` : '') + '</div>';
const storeAnswer = (title, html) => localStorage.setItem('armory-answer', JSON.stringify({ title, html }));
function popAnswer(title, html, id = '') {
  popped = id;
  storeAnswer(title, html);
  if (window.overlay?.answer) window.overlay.answer(); else window.open('/static/answer.html', 'armory-answer', 'popup,width=480,height=620');
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-answer]');
  if (!b) return;
  e.preventDefault();  // in the list of old answers the button is inside of the line that opens them
  const el = b.closest('.ai-answer'), entry = b.closest('.ai-entry');
  if (b.dataset.answer === 'close') { el.innerHTML = ''; return; }
  const copy = (el || entry.querySelector('.ai-text')).cloneNode(true);
  copy.querySelector('.answer-tools')?.remove();
  popAnswer(el ? el.dataset.title || L('AI') : entry.querySelector('.ai-title').innerText, copy.innerHTML, el?.id || '');
});
async function askAi(el, path, data, button, title = '') {
  if (!await aiReady()) return;
  const show = (html, close = true) => {
    const there = document.getElementById(el.id) || el;  // the list may have been drawn again in the meantime
    there.dataset.title = title;
    there.innerHTML = answerTools(close) + html;
    if (popped === el.id) storeAnswer(title, html);
  };
  show(L('<div class="thinking">The AI is thinking, usually 10–60 seconds</div>'), false);
  busy(button);
  try {
    const r = await api(path, data, el);
    show((r.not_saved ? `<div class="note small">${esc(LS(r.not_saved))}</div>` : '') + md(aiText(r.answer)) + `<div class="ai-meta">${esc(r.model || L('AI'))}${r.experimental ? L(' (experimental)') : ''} · ${r.duration_ms ? fmt(Math.round(r.duration_ms / 1000)) + ' s' : ''}${(r.shortened || []).length ? L` · left out to save space: ${esc(r.shortened.map(x => LS(x)).join(', '))}` : ''}</div>`);
  } catch (e) { show(L`<div class="error">Error: ${esc(e.message)}</div>`); }
  busy(button, false);
}
$('#loot-list').addEventListener('click', async e => {
  const k = e.target.closest('[data-action]');
  const d = k && drops.find(x => x.id === k.dataset.id);
  if (!d) return;
  if (k.dataset.action === 'ai') return askAi($('#answer-' + d.id), '/api/ai/check', { ids: [d.id] }, k, G(d.item?.name || ''));
  const slot = k.dataset.slot, choice = k.dataset.action === 'equip' ? await askEquip(d, slot) : {};
  if (!choice) return;
  const data = { source: { id: d.id, vendor: !!k.dataset.vendor }, archive: { ids: [d.id] }, keep: { id: d.id }, equip: { id: d.id, slot, ...choice } }[k.dataset.action];
  try { await api('/api/drops/' + k.dataset.action, data); } catch (err) { return showMessage(err.message); }
  await loadDrops(); poll(true);
});
let checked = [];  // the items the answer above the loot is about
$('#all-check').addEventListener('click', e => {
  if (!drops.length) return;
  checked = drops.map(d => d.id);
  askAi($('#ai-all'), '/api/ai/check', { ids: [] }, e.target, drops.length === 1 ? G(drops[0].item?.name || '') : L`Check of ${drops.length} items`);
});
$('#overall-loot').addEventListener('click', e => { checked = []; askAi($('#ai-all'), '/api/ai/overall', {}, e.target, L('Everything checked again')); });
$('#overall-advisor').addEventListener('click', async e => {
  await askAi($('#answer-new'), '/api/ai/overall', {}, e.target, L('Everything checked again'));
  loadAdvisor();
});
$('#all-archive').addEventListener('click', async () => {
  const ids = drops.map(d => d.id);  // items copied while the question is open stay
  if (!ids.length || !await askYesNo(L`Move ${ids.length} item${ids.length === 1 ? '' : 's'} to the archive?`, L('Archive', 'button'))) return;
  try { await api('/api/drops/archive', { ids }); } catch (e) { return showMessage(e.message); }
  $('#ai-all').innerHTML = ''; await loadDrops(); poll(true);
});

// ---------- Stash ----------
let stashTab = 'currency', stashAsList = false, wombChoice = 'Lavish Wombgift';
const TAB_COLOUR = { currency: 'green', essence: 'blue', Augments: 'orange', fragments: 'yellow', delirium: 'grey', ritual: 'red', Breach: 'violet', expedition: 'turquoise', abyss: 'olive' };
const stashAmount = n => S.stash.items?.[n]?.amount || 0;
// In a small slot a long number would cover the next one: “12345” → “12k”, never more than you have. The tooltip has the exact one
const amountHtml = n => (n < 1000 ? n : `<span class="${n < 1e4 ? 'four' : n < 1e5 ? 'five' : 'six'}">${n}</span><span class="short">${n < 1e6 ? Math.floor(n / 1000) + 'k' : Math.floor(n / 1e6) + 'M'}</span>`);
const GRID_MAX = 96; // one page of wombgifts: 12 × 8
function looseItems() {
  // Whatever is not in the layout, also things that are newer than the app. They stand below the tabs, because nobody can say which slot of the game they are in
  const fixed = new Set();
  LAYOUT.tabs.forEach(t => t.slots.forEach(s => s.item && fixed.add(s.item)));
  return Object.keys(S.stash.items || {}).filter(n => !fixed.has(n) && stashAmount(n) > 0).sort(byName(G));
}
function stashHtml(t) {
  const inGrid = Math.min(stashAmount(wombChoice), GRID_MAX);
  let cell = 0;
  // Empty slots show their item dimmed, existing ones in normal colours. Frames: plain, bronze, gold as in the game.
  const FRAMES = ['', ' bronze', ' gold'];
  const rank = n => t.id !== 'currency' ? '' : /^Greater /.test(n) ? '<span class="rank">II</span>' : /^Perfect /.test(n) ? '<span class="rank">III</span>' : '';
  const slots = t.slots.map((s, i) => {
    const position = `style="left:${s.x}%;top:${s.y}%;width:${s.w}%;height:${s.h}%"`;
    const named = name => `data-name="${esc(name)}" data-place="${i}" tabindex="-1" role="button" aria-label="${esc(`${G(name)}: ${stashAmount(name)}`)}"`;
    if (s.kind === 'recess') return `<div class="sslot recess" ${position}></div>`;
    if (s.kind === 'choice') {
      const n = stashAmount(s.item);
      return `<div class="sslot choice bronze ${n ? 'full' : 'empty'} ${s.item === wombChoice ? 'active' : ''}" ${position} ${named(s.item)} data-choice="1" aria-pressed="${s.item === wombChoice}">${iconImg([s.item])}${n ? `<span class="amount">${amountHtml(n)}</span>` : ''}</div>`;
    }
    if (s.kind === 'cell') return cell++ < inGrid ? `<div class="sslot full cell" ${position} ${named(wombChoice)}>${iconImg([wombChoice])}</div>` : `<div class="sslot cell" ${position}></div>`;
    if (s.kind === 'reserve') return `<div class="sslot reserve" ${position}></div>`;
    const name = s.item, n = stashAmount(name);
    return `<div class="sslot ${n ? 'full' : 'empty'}${FRAMES[s.tier || 0]}" ${position} ${named(name)}>${iconImg([name])}${rank(name)}${n ? `<span class="amount">${amountHtml(n)}</span>` : ''}</div>` +
      (s.mark ? `<div class="omen-mark" style="left:${s.x}%;top:${s.y}%">${iconImg([s.mark])}</div>` : '');
  }).join('');
  return `<div class="stash" style="aspect-ratio:${t.aspect_ratio};background-image:url('/static/frames/stash-${t.id}.webp')">${slots}</div>`;
}
function looseHtml() {
  const loose = looseItems();
  return loose.length ? `<h4 class="loose-title">${L('Without a slot in these tabs')}</h4><div class="loose-items">${loose.map(n =>
    `<button class="loose-item" data-name="${esc(n)}">${iconImg([n])}<span>${esc(G(n))}</span><b>${stashAmount(n)}</b></button>`).join('')}</div>` : '';
}
const inTab = (n, id) => LAYOUT.tabs.find(t => t.id === id).slots.some(s => s.item === n);  // “Thrud's Might” is a rune, and only its place says so
const LIST_GROUPS = [
  [L('Orbs'), n => /\bOrb\b/.test(n) && !/Shard/.test(n)], [L('Shards'), n => /Shard/.test(n) && !inTab(n, 'ancient-augments')],
  [L('Runes'), n => /\bRune\b|^Legacy of /.test(n) || inTab(n, 'kalguuran-runes')],
  [LS('Soul Cores'), n => /\bSoul Core\b/.test(n)], [LS('Idols'), n => /\bIdol\b/.test(n)], [LS('Ancient Augments'), n => /'s (Thesis|Gaze)$|^(Emergent|Carved) /.test(n) || inTab(n, 'ancient-augments')],
  [L('Essences'), n => /Essence/.test(n)], [L('Desecration'), n => /(Jawbone|Rib|Collarbone|Cranium|Vertebrae)$/.test(n)],
  [L('Castle materials'), n => /^(Crimson|Sanguar) |^(Sanguine|Sovereign) Iron|^(Scarlet|Incurable|Undying) Hide|^(Vermilion|Auric|Eternal) Gold|Bloodstone|Bloodvial/.test(n)],
  [L('Quality'), n => /(Etcher|Scrap|Whetstone|Bauble|Prism)$/.test(n)],
  [L('Omens'), n => /^Omen of|Saga$/.test(n)], [L('Breach'), n => /Catalyst|Breach|Wombgift/.test(n)],
  [L('Delirium'), n => /Liquid (?!Verisium)|Simulacrum|Raven's Reflection/.test(n)],
  [L('Expedition'), n => /Alloy|\bFlux\b|Verisium|Crest of|Logbook|Triskelion|Starlit/.test(n)],
  [L('Fragments'), n => /Fragment|Fate$|^Origin|King$|Shadows|Kulemak|Tablet|Ultimatum|Reliquary/.test(n)], [L('Other'), () => true],
];
function listHtml() {
  const groups = LIST_GROUPS.map(([name]) => [name, []]);
  for (const [n, v] of Object.entries(S.stash.items || {}).sort(byName(([n]) => G(n)))) if (v.amount) groups[LIST_GROUPS.findIndex(([, f]) => f(n))][1].push([n, v]);
  return '<div class="list">' + groups.filter(([, l]) => l.length).map(([name, l]) => `<h4>${name}</h4>` + l.map(([n, v]) =>
    `<div class="list-row">${iconImg([n])}<span>${esc(G(n))}</span><input type="text" inputmode="numeric" value="${esc(v.amount)}" data-stash="${esc(n)}" aria-label="${esc(G(n))}"></div>`).join('')).join('') + '</div>';
}
async function setStash(name, typed) {
  const amount = wholeAmount(typed);
  if (amount === null) return typed.trim() ? showMessage(L`“${typed.trim()}” is not a whole number. The amount stays as it is.`) : undefined;
  try { await api('/api/stash/set', { name, amount }); } catch (e) { await showMessage(e.message); }
  await poll(true);
}
function renderStash() {
  // A number you are typing stays. As soon as it is saved the list goes on, even with the cursor still in it: you can be back in the game, copying
  const field = document.activeElement?.closest('#stash [data-stash]');
  if (!LAYOUT || !S || field && field.value !== field.defaultValue) return;
  $('#stash-title').textContent = panelWord('Stash');
  const active = LAYOUT.tabs.find(t => t.id === stashTab) || LAYOUT.tabs[0];
  const main = [];
  for (const t of LAYOUT.tabs) { const id = t.group || t.id; if (!main.some(h => h.id === id)) main.push({ id, title: t.group || t.title, first: t.id }); }
  const group = active.group || active.id;
  redraw($('#stash-tabs'), main.map(h => `<button class="stab ${TAB_COLOUR[h.id] || 'grey'} ${!stashAsList && group === h.id ? 'active' : ''}" ` +
    `data-tab="${h.first}" aria-pressed="${!stashAsList && group === h.id}">${esc(LS(h.title))}</button>`).join(''));
  redraw($('#stash-subtabs'), !stashAsList && active.group ? LAYOUT.tabs.filter(t => t.group === active.group)
    .map(t => `<button class="stab sub ${t.id === active.id ? 'active' : ''}" data-tab="${t.id}" aria-pressed="${t.id === active.id}">${esc(LS(t.title))}</button>`).join('') : '');
  if (stashAsList) $('#stash').innerHTML = listHtml(); else drawAgain($('#stash'), stashHtml(active) + looseHtml());
  $('#stash-view').textContent = stashAsList ? L('As stash') : L('As list');
  $('#stash-info').textContent = stashAsList ? L('All items you have. Change the amount directly.')
    : L('Click a slot to change the amount. Whatever has no slot in these tabs is listed below them.');
  $$('[data-stash]').forEach(inp => inp.addEventListener('change', async () => {
    const typed = inp.value;
    await setStash(inp.dataset.stash, typed);
    if (inp.value !== typed) return;  // the arrow keys are faster
    inp.value = inp.defaultValue = stashAmount(inp.dataset.stash);
    renderStash();
  }));
  const again = field && $$('[data-stash]').find(inp => inp.dataset.stash === field.dataset.stash);
  if (again) { field.value = field.defaultValue = again.value; again.replaceWith(field); field.focus({ preventScroll: true }); }  // the same field: the cursor stays where it is
}
const switchStash = e => { const b = e.target.closest('[data-tab]'); if (b) { stashTab = b.dataset.tab; stashAsList = false; renderStash(); history.replaceState(null, '', '#stash/' + stashTab); } };
$('#stash-tabs').addEventListener('click', switchStash);
$('#stash-subtabs').addEventListener('click', switchStash);
$('#stash-view').addEventListener('click', () => { stashAsList = !stashAsList; renderStash(); });
arrowKeys($('#stash'));
tooltipArea($('#stash'), t => {
  const el = t.closest('.sslot, .loose-item');
  if (!el || !el.dataset.name) return '';
  const n = el.dataset.name, v = S.stash.items?.[n], choose = el.dataset.choice && n !== wombChoice;
  return nameTip(n, (v?.amount ? L`<div>In stash: <span class="tt-white">${v.amount}</span></div>` +
    (v.updated ? L`<div class="tt-grey small">recorded ${shortTime(v.updated)}</div>` : '')
    : L('<div class="tt-grey">none</div>')) + `<div class="tt-grey small">${choose ? L('Click to show') : L('Click to change')}</div>`);
});
$('#stash').addEventListener('click', async e => {
  const el = e.target.closest('.sslot, .loose-item');
  if (!el || !el.dataset.name) return;
  const n = el.dataset.name;
  if (el.dataset.choice && n !== wombChoice) { wombChoice = n; renderStash(); return; }
  const fresh = await askText(L`Amount of “${G(n)}”:`, stashAmount(n));
  if (fresh != null) setStash(n, fresh);
});

// ---------- Advisor: AI, goals, quests ----------
// The app needs the names of all items in the title of a check, here the first four are enough
const shortTitle = t => t.replace(/ · Check kept items: .*$/, '').replace(/^(Check(?: kept items)?: (?:[^,·]+, ){3}[^,·]+?), ([^·]+?)(?= ·|$)/, (_, first, rest) => `${first} (+${rest.split(', ').length})`);
async function loadAdvisor() {
  let failed = '';
  try { await newest(loadAdvisor, api('/api/notes'), showAdvisor); } catch (e) { failed = notLoaded(e, 'advisor'); }
  redraw($('#advisor-message'), failed);
  if (!failed) return;
  $('#conversation').removeAttribute('data-ai');  // earlier answers could be there also without an AI
  for (const box of [$('#knowledge'), $('#patch-md')]) if (!box.firstChild || box.querySelector('[data-again]')) box.innerHTML = failed;  // what is there stays
}
function showAdvisor(j) {
  $('#knowledge').innerHTML = md(namesOfGame(j.knowledge));
  $('#patch-md').innerHTML = md(namesOfGame(j.patch_md));
  loadGameData();
  const header = /^## (\d{4})-(\d{2})-(\d{2}) (\d{2}:\d{2}):\d{2} · (.*)$/m;
  const entries = (j.ai || '').split(/^(?=## \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} · )/m).filter(x => header.test(x)).reverse();
  const entry = e => {
    const m = e.match(header), body = e.slice(e.indexOf('\n') + 1);
    return `<details class="ai-entry"><summary><span class="when">${shortTime(`${m[1]}-${m[2]}-${m[3]} ${m[4]}`)}</span> <span class="ai-title">${esc(LS(shortTitle(m[5])))}</span>${answerTools(false)}</summary><div class="ai-text">${md(aiText(body))}</div></details>`;
  };
  const VISIBLE = 10, older = entries.slice(VISIBLE);
  $('#ai-history').innerHTML = entries.length ? L('<h3>Earlier answers</h3>') + entries.slice(0, VISIBLE).map(entry).join('') +
    (older.length ? L`<details class="older"><summary>Show older answers (${older.length})</summary>${older.map(entry).join('')}</details>` : '') : '';
  $('#conversation').toggleAttribute('data-ai', !entries.length);  // earlier answers stay
}
$('#question-send').addEventListener('click', async e => {
  const question = $('#question').value.trim();
  if (!question) return;
  await askAi($('#answer-new'), '/api/ai/question', { question: question }, e.target, question);
  loadAdvisor();
});
$('#question').addEventListener('keydown', e => { if (e.key === 'Enter' && e.ctrlKey) $('#question-send').click(); });
function renderGoals() {
  const goals = S.goals || [];
  drawAgain($('#goals'), goals.length ? goals.map(z => `<div class="target"><label><input type="checkbox" data-goal="${esc(z.id)}" ${z.done ? 'checked' : ''}>` +
    L`<span class="${z.done ? 'done' : ''}">${esc(z.text)}</span></label><button class="goal-delete" data-goal-delete="${esc(z.id)}" title="Delete" aria-label="${esc(L('Delete'))}: ${esc(z.text)}">×</button></div>`).join('')
    : L('<div class="quiet">No goals.</div>'));
}
async function goalAction(d) {
  try { S.goals = (await api('/api/goals', d)).goals; }
  catch (e) { showMessage(e.message); if (d.action === 'new') $('#goal-text').value ||= d.text; }
  renderGoals();  // also without the tick that could not be saved
}
$('#goals').addEventListener('change', e => { const cb = e.target.closest('[data-goal]'); if (cb) goalAction({ action: 'done', id: cb.dataset.goal, done: cb.checked }); });
$('#goals').addEventListener('click', async e => { const b = e.target.closest('[data-goal-delete]'); if (b && await askYesNo(L('Delete goal?'), L('Delete'))) goalAction({ action: 'delete', id: b.dataset.goalDelete }); });
$('#goal-add').addEventListener('click', () => { const t = $('#goal-text').value.trim(); if (t) { $('#goal-text').value = ''; goalAction({ action: 'new', text: t }); } });
$('#goal-text').addEventListener('keydown', e => { if (e.key === 'Enter') $('#goal-add').click(); });
// Quests that gave passive points are ticked off from the game log. If several are possible, the app asks

// ---------- Advisor: patch status ----------
const uncheckedText = topics => L`Could not be checked: ${topics.map(f => LS(f.topic)).join(', ')}. The app tries again every six hours and at the start.`;
function renderPatch() {
  const p = S.patch || {}, fresh = p.new || [];
  $('#patch-status').textContent = p.status || L('unknown');
  $('#patch-latest').textContent = p.latest || L('unknown');
  $('#patch-new').innerHTML = fresh.length
    ? L`<span class="note">New: ${fresh.map(n => esc(LS(n.name)) + (n.source === 'file' ? L(' (file)') : '')).join(', ')}</span>`
    : p.error ? `<span class="error">${esc(LS(p.error))}</span>` : `<span class="quiet">${p.checked ? L('Up to date') + L` · checked at ${p.checked.slice(11, 16)}` : L('Nothing checked yet.')}</span>`;
  if (p.coming) $('#patch-new').innerHTML += `<div class="quiet" title="${esc(L('Its patch notes are out already. The app uses them and loads the new game data when the game has the patch.'))}">${L`${esc(p.coming.name)} comes on ${shortTime(p.coming.time)}`}</div>`;
  $('#patch-evaluate').hidden = !fresh.length;
  const sd = S.game_data || {};
  const pages = [sd.old_pages || [], sd.missing_pages || []], hint = (text, why) => `<div class="note" title="${esc(why)}">${text}</div>`;
  // Old data stays in use if poe2db cannot be read. The player has to see that, also after a restart
  const old = [
    sd.checked && sd.failed ? hint(L`poe2db.tw could not be read. The app uses the last loaded data from ${shortTime(sd.checked)}.`,
      L`The app tries again every six hours and at the start. Last attempt ${shortTime(sd.failed.time)}: ${LS(sd.failed.error)}`)
      : sd.checked && sd.error ? hint(L('Not everything could be loaded. The app uses the last loaded data there.'), LS(sd.error)) : '',
    pages[0].length ? hint(L`Pages of poe2db.tw that could not be read: ${pages[0].length}. The app uses the last loaded data there.`, pages[0].join(', ').replace(/_/g, ' ')) : '',
    pages[1].length ? hint(L`Pages of poe2db.tw that could not be read: ${pages[1].length}. Their data is missing for now.`, pages[1].join(', ').replace(/_/g, ' ')) : '',
    sd.unchecked?.length ? hint(uncheckedText(sd.unchecked), sd.unchecked.map(f => `${LS(f.topic)} (${LS(f.why)})`).join('; ')) : ''].join('');
  $('#settings-new').textContent = (fresh.length && p.status) || sd.warnings || old || S.pob_update && !S.pob_update.seen ? '!' : '';  // for a new player nothing has happened yet
  $('#sd-status').textContent = sd.checked ? `${shortTime(sd.checked)}` : L('not loaded yet');
  const note = sd.warnings ? L`<button class="as-text note" data-sd-show>${sd.warnings} note${sd.warnings > 1 ? 's' : ''}, see below</button>`
    : sd.marks ? L`<button class="as-text quiet" data-sd-show>${sd.marks} note${sd.marks > 1 ? 's' : ''}, already read</button>` : '';
  const info = sd.running ? L`<span class="thinking">Checking: ${esc(LS(sd.text || ''))}</span>`
    : sd.error && !sd.checked ? `<span class="error">${esc(LS(`Not downloaded: ${sd.error}`))}</span>`
    : old || note ? old + note
    : sd.checked ? L('<span class="quiet">Up to date, no conflicts with the game</span>') : '';
  if (renderPatch.info !== info) $('#sd-info').innerHTML = renderPatch.info = info;
  busy($('#sd-check'), !!sd.running);
  if (renderPatch.wasRunning && !sd.running) { loadGameData(); loadDrops(); }
  else if (sd.warnings > renderPatch.warnings) loadGameData();
  renderPatch.warnings = sd.warnings || 0;
  renderPatch.wasRunning = !!sd.running;
}
// What the last check found: conflicts, affected items, fixed lists, changed values
async function loadGameData() {
  try { await newest(loadGameData, api('/api/game-data'), j => { showGameData(j); gameDataSeen.marks = j.marks; gameDataSeen(); }); }
  catch (e) { $('#sd-list').innerHTML = L`<div class="error">Report not readable: ${esc(e.message)}</div>`; }
}
function showGameData(j) {
  const mods = s => range(String(s || '').split('; ').map(LS).join('; ')); // “…% increased Life (from item level 60)”
  const parts = [], row = (a, b) => `<div class="sd-item">${a ? `<b>${esc(a)}</b> ` : ''}${b}</div>`;  // without a name: what a modifier is called in your game is not always known
  if ((j.conflicts || []).length) parts.push(L('<h4>Conflict with the game</h4>') + j.conflicts.map(a => row(a.item, L`${esc(a.mod)}: in the game ${esc(range(a.game))}, in the data ${esc(range(LS(a.data)))}`)).join(''));
  if ((j.affected || []).length) parts.push(L('<h4>Your items with changed mods</h4>') + j.affected.map(a => row(`${LS(a.place)}: ${a.item}`, `${esc(a.mod)}: ${esc(mods(a.old))} → ${esc(a.new ? mods(a.new) : L('removed'))}`)).join(''));
  if ((j.facts || []).length) parts.push(L('<h4>Fixed lists of the app</h4>') + j.facts.map(f => row(`${f.ok ? '✓' : f.ok === false ? '⚠' : '?'} ${LS(f.topic)}`,
    (f.ok ? L`<span class="quiet">matches ${esc(LS(f.source))}</span>` : f.points.map(p => esc(range(LS(p)))).join('; ')) +
    (f.topic === 'Quest rewards' && f.ok !== null ? `<br><span class="quiet">${L('Only rewards with a value are compared, for example +10%. Points and what a quest unlocks are not in that list.')}</span>` : ''))).join(''));
  for (const b of j.reports || []) {
    const header = `${shortTime(b.time)}`;
    const failed = Object.keys(b.errors || {});
    parts.push(`<h4>${header} · ${b.first_time ? L`${b.pages} item type${b.pages === 1 ? '' : 's'} loaded for the first time` : L`${b.amount} change${b.amount === 1 ? '' : 's'}`}</h4>` +
      (failed.length ? L`<div class="note">Not readable, old data stays: ${esc(failed.join(', '))}</div>` : '') +
      b.changes.slice(0, 30).map(a => row(a.name, `${a.kind === 'changed' ? `${esc(mods(a.old))} → ${esc(mods(a.new))}` : `${LS(a.kind)}: ${esc(mods(a.new || a.old))}`} <span class="quiet">(${esc(a.pages.slice(0, 3).join(', ').replace(/_/g, ' '))}${a.pages.length > 3 ? ` +${a.pages.length - 3}` : ''})</span>`)).join('') +
      (b.amount > 30 ? L`<div class="quiet">and ${b.amount - 30} more</div>` : ''));
  }
  if (j.sample) parts.push(L`<div class="quiet">Check with your items: ${j.sample[0]} of ${j.sample[1]} mods match the game.</div>`);
  $('#sd-list').innerHTML = parts.join('') || L('<div class="quiet">Nothing checked yet.</div>');
}
// Whoever has the list on the screen has seen what is in it. The note becomes quiet and the mark on the tab goes, until something new comes
async function gameDataSeen() {
  if (TOUR || !gameDataSeen.visible || document.hidden || !(S?.game_data || {}).warnings || !gameDataSeen.marks?.length) return;
  try { await api('/api/game-data/seen', { marks: gameDataSeen.marks }); await poll(true); } catch { /* with the next look */ }
}
new IntersectionObserver(all => { gameDataSeen.visible = all.at(-1).isIntersecting; gameDataSeen(); }).observe($('#sd-list'));
$('#sd-info').addEventListener('click', e => {
  if (!e.target.closest('[data-sd-show]')) return;
  $('#sd-details').open = true;
  $('#sd-details').scrollIntoView({ behavior: 'smooth', block: 'start' });
});
$('#sd-check').addEventListener('click', async e => {
  busy(e.target);
  try { await api('/api/game-data/check', {}); renderPatch.wasRunning = true; await poll(true); } catch (err) { showMessage(err.message); busy(e.target, false); }
});
$('#patch-check').addEventListener('click', async e => {
  busy(e.target);
  try {
    const p = await api('/api/patch/check', {});
    await poll(true);
    if (p.error) showMessage(LS(p.error));  // with a new patch the tab only names that one
  } catch (err) { showMessage(err.message); }
  busy(e.target, false);
});
$('#patch-evaluate').addEventListener('click', async e => {
  if (!await aiReady()) return;
  const k = e.target;
  busy(k); $('#patch-message').innerHTML = L('<span class="thinking">The AI is evaluating the patch notes, this can take a few minutes</span>');
  try {
    const r = await api('/api/ai/patch', {}, $('#patch-message'));
    $('#patch-message').innerHTML = L`<span class="note">Evaluated. New status: ${esc(r.status)}. The summary has been updated.</span>`;
    await loadAdvisor(); await poll(true);
    $('#patch-md').closest('details').open = true;
  } catch (err) { $('#patch-message').innerHTML = L`<span class="error">Error: ${esc(err.message)}</span>`; }
  busy(k, false);
});

// ---------- Archive: history and files ----------
let archiveChoice = 'history';
// 2026-12-21_app.txt → Monday, 21 December
function archiveName(file) {
  const name = file.split('/').pop().replace(/\.txt$/, ''), m = name.match(/^(\d{4})-(\d{2})-(\d{2})_app$/);
  if (!m) return name;
  const d = new Date(+m[1], +m[2] - 1, +m[3]);
  return d.toLocaleDateString(Language.tag(window.LANGUAGE.code), { weekday: 'long', day: 'numeric', month: 'long', ...(d.getFullYear() === new Date().getFullYear() ? {} : { year: 'numeric' }) });
}
async function loadArchive() {
  let j;
  try { j = await api('/api/archive'); } catch (e) { return showEntries($('#archive-content'), '', notLoaded(e, 'archive')); }
  if (archiveChoice !== 'history' && !j.files.includes(archiveChoice)) archiveChoice = 'history';  // another character does not have this file
  const button = n => `<button id="file-${esc(n)}" data-file="${esc(n)}" class="${archiveChoice === n ? 'active' : ''}" aria-pressed="${archiveChoice === n}">${esc(archiveName(n))}</button>`;
  const fresh = j.files.filter(n => !n.includes('/')), old = j.files.filter(n => n.includes('/'));
  redraw($('#archive-list'), L`<button id="file-history" data-file="history" class="${archiveChoice === 'history' ? 'active' : ''}" aria-pressed="${archiveChoice === 'history'}">History</button>` +
    (fresh.length ? `<div class="archive-day">${L('Items you have archived')}</div>` : '') + fresh.map(button).join('') +
    (old.length ? L`<details class="archive-old" ${stayOpen('archive-old')}><summary>Before the app (${old.length})</summary>${old.map(button).join('')}</details>` : ''));
  await showArchive(archiveChoice);
}
// A new entry comes in at the top of the history and at the end of a file. The rest stays: the place, the focus and what you have marked
function showEntries(box, name, html) {
  const { name: other, html: before } = showEntries.now || {}, top = other === name ? box.scrollTop : 0, height = box.scrollHeight;
  showEntries.now = { name, html };
  if (other === name && before === html) return;
  if (other === name && before && html.endsWith(before)) {
    box.insertAdjacentHTML('afterbegin', html.slice(0, -before.length));
    if (top) box.scrollTop = top + box.scrollHeight - height;
  } else if (other === name && before && html.startsWith(before)) box.insertAdjacentHTML('beforeend', html.slice(before.length));
  else { box.innerHTML = html; box.scrollTop = top; }
}
async function showArchive(name) {
  archiveChoice = name;
  $$('#archive-list button').forEach(b => { b.classList.toggle('active', b.dataset.file === name); b.setAttribute('aria-pressed', b.dataset.file === name); });
  $('#archive-title').textContent = name === 'history' ? L('History') : archiveName(name);
  let j, failed;
  try { j = await api(name === 'history' ? '/api/notes?history=1' : '/api/archive/file?name=' + encodeURIComponent(name)); } catch (e) { failed = e; }
  if (archiveChoice !== name) return;  // another one was clicked meanwhile
  if (failed) return showEntries($('#archive-content'), '', notLoaded(failed, 'archive'));
  if (name === 'history') {
    showEntries($('#archive-content'), name, (j.history || '').split('\n').filter(z => z.startsWith('- ')).map(z => {
      const m = z.match(/^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2})(?: \(App\))? (.*)$/);
      return m ? `<div class="history-row"><span class="when">${shortTime(m[1])}</span><span>${inline(esc(LS(m[2])))}</span></div>` : '';
    }).join('') || L('<div class="quiet">No history yet.</div>'));
  } else {
    const text = (j.text || L('(empty)')).replace(/^(===== .*? · )(.+?)( =====)\r?$/gm, (_, a, b, c) => a + LS(b) + c);
    showEntries($('#archive-content'), name, text.split(/^(?====== )/m).map(x => `<pre>${esc(x)}</pre>`).join(''));
  }
}
$('#archive-list').addEventListener('click', e => { const b = e.target.closest('[data-file]'); if (b) showArchive(b.dataset.file); });

// ---------- Updating ----------
// Reloading the page would lose something: a dialog or the setup is open, the AI is answering or you are typing
function isBusy() {
  const typing = document.activeElement;
  return running > 0 || !!document.querySelector('dialog[open], body.setup-open') || (/^(INPUT|TEXTAREA)$/.test(typing?.tagName) && !/^(checkbox|radio|range)$/.test(typing.type) && !!typing.value);
}
function poll(force) {
  return poll.last = askState(force);
}
async function askState(force) {
  let drawing = false;
  poll.force ||= force;  // somebody wants it drawn also if nothing has changed: whichever answer comes next
  try {
    const n = poll.asked = (poll.asked || 0) + 1, j = await api('/api/state');
    // It was on its way while something was saved, or a newer one was faster: what is new would be gone again. After many quick clicks only the last question asks again, the others wait for it
    if (n <= poll.newest) return poll.force && (n === poll.asked ? poll(true) : poll.last);
    poll.newest = n; force = poll.force; poll.force = false;
    if (j.language && j.language !== window.LANGUAGE.key && !isBusy()) { location.reload(); return; } // changed in another window or in the game
    if (j.update?.version !== window.LANGUAGE.version && !document.querySelector('dialog[open]')) { location.reload(); return; } // another version of the app is running
    if (window.setupState) window.setupState(j);
    window.watchLoading(j.loading);
    const txt = JSON.stringify(j);
    if (force || txt !== stateText) {
      drawing = true; stateText = txt; S = j;
      for (const k in S.slot_label) S.slot_label[k] = LS(S.slot_label[k]);
      tellRepaired(S.repaired); renderHeader(); renderCharacter(); renderInventory(); window.loadCraft(); renderBuild(); renderGuideGear(); renderStash(); renderGoals(); renderQuests(); renderPatch(); window.drawTreeVersion?.(); window.pobNews?.(); renderSettings(); lootInfo(); renderUpdate(S.update);
      drawing = false;
    }
    if (j.drops_hash !== dropsHash) await loadDrops();
    window.introState?.(j.introduction);
    if ($('#tab-campaign').classList.contains('active') && window.loadCampaign) {
      const kp = `${j.status.area}|${j.status.note?.id || ''}|${j.char.level}|${j.drops_hash}`;  // the next steps depend on gear, stash and kept items
      if (kp !== poll.campaign) { poll.campaign = kp; window.loadCampaign(); }
    }
    if (j.drops_hash !== poll.pob && $('#tab-character').classList.contains('active') && window.loadPobCalc) { poll.pob = j.drops_hash; window.loadPobCalc().catch(() => {}); }  // gear, level and passives count
    if (j.skills_status !== poll.tree && $('#tab-tree').classList.contains('active') && TREE.ready) { poll.tree = j.skills_status; window.pobTree(); }  // the same for the numbers in the tree, but not with every result of Path of Building 2: they would begin again each time
    const sk = `${gameTexts}|${j.skills_status}|${j.status.gem_mode}|${j.status.gem_target?.id || ''}`;
    if (sk !== poll.skills && $('#tab-skills').classList.contains('active') && window.loadSkills) { poll.skills = sk; window.loadSkills(); }
    if (j.archive_status !== poll.archive && $('#tab-archive').classList.contains('active')) { poll.archive = j.archive_status; loadArchive(); }
    if (poll.lost) { poll.lost = false; renderHeader(); }  // the app answers again: the message below has to go, also if nothing else has changed
  } catch (e) {
    poll.lost = !drawing;
    $('#banner').textContent = L('No connection to the app. Is “PoE 2 Armory” still running?');
  }
}
const allScripts = new Promise(done => { if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', done); else done(); });  // the other files draw most of the tabs
Promise.all([loadJson('/static/layout/inventory.json'), loadJson('/static/layout/stash.json'), allScripts])
  .then(([i, l]) => { INVENTORY = i; LAYOUT = l; setInterval(poll, 2000); poll(true).then(() => { if (!S) return; renderCharacter(true); window.preloadTabs().then(() => window.introReady?.()); }); });
{
  const [first, sub] = location.hash.slice(1).split('/'), tab = OLD_TABS[first] || first;
  if (tab === 'setup') window.SETUP_START = +sub || 0;  // #setup/3 opens the setup at step 3
  if (sub) stashTab = sub;
  showTab(tab || 'character');
}

// Change of the design (theme.js): draw the parts again that are built differently in each design
window.addEventListener('designchange', () => { if (S) { renderCharacter(true); renderInventory(); } });
