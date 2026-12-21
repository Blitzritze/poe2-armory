'use strict';
// PoE 2 Armory – interface. All data comes from the local server (127.0.0.1).
// Principle: every piece of information is in exactly one place.
//   Character = values (character panel) + gear (inventory) + build overview (only what is missing there)
//   Stash = stash   Loot = new items   Advisor = AI, goals, quests   Archive = history and files

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = n => (Math.round(n * 10) / 10).toLocaleString(Language.locale);
const ELEM = { fire: L('Fire'), cold: L('Cold'), lightning: L('Lightning'), chaos: L('Chaos') };
const ATTR = { str: 'Str', dex: 'Dex', int: 'Int', level: L('Level') };
const PLACE_ACT = { 'clearfell encampment': 1, 'the ardura caravan': 2, 'ardura caravan': 2, 'ziggurat encampment': 3, 'kingsmarch': 4 };
const TWO_HANDED = ['Staves', 'Quarterstaves', 'Bows', 'Crossbows', 'Talismans', 'Two Hand Maces', 'Two Hand Swords', 'Two Hand Axes'];

let S = null, stateText = '', dropsHash = null, drops = [], kept = [], instanceStart = null;
let FIELDS = null, INVENTORY = null, LAYOUT = null;

async function api(path, data, retry = true) {
  if (path.startsWith('/api/ai/') && !await aiReady()) throw new Error(L('No AI is set up yet.'));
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
  const j = await r.json().catch(() => ({ error: L`Response ${r.status}` }));
  if (!r.ok || j.error) throw new Error(LS(j.error) || L`Error ${r.status}`);
  if (j.game_language && j.game_language !== gameTexts) {
    gameTexts = j.game_language; gameLanguage = gameTexts.split('+')[0]; IN_GAME = {}; NAMES = {}; NAMES_RX = null;
    if (gameLanguage !== 'en') api('/api/stash-names').catch(() => {}); // also what is not in the stash yet
    window.dispatchEvent(new Event('gamelanguage'));
  }
  if (j.in_game) Object.assign(IN_GAME, j.in_game);
  if (j.names && !Array.isArray(j.names)) { Object.assign(NAMES, j.names); NAMES_RX = null; }
  return j;
}
// The app works with the English texts of the items. If the game runs in another language, the server sends the texts as they are there:
// G('Evasion Rating') → “Ausweichwert”. Without an entry the English text stays.
let gameLanguage = 'en', gameTexts = 'en', IN_GAME = {}, NAMES = {}, NAMES_RX = null;
// Names in an answer of the AI, which only knows the English ones: “Entangle” → “Umschlingung”
function namesOfGame(t) {
  const all = Object.keys(NAMES);
  if (!all.length) return t;
  NAMES_RX ??= new RegExp(`(?<![\\w'’-])(?:${all.sort((a, b) => b.length - a.length).map(n => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/'/g, "['’]")).join('|')})(?![\\w-])`, 'g');
  return t.replace(NAMES_RX, n => NAMES[n.replace(/’/g, "'")] ?? n);
}
const G = text => (Object.hasOwn(IN_GAME, text) ? IN_GAME[text] : text);
// Words of the character panel are English like in an English game. If game and app have the same language, they are in that language
const panelWord = t => (!window.LANGUAGE.key.endsWith('+game') ? t : L(t) !== t ? L(t) : LS(t));
const gameWord = t => (G(t) === t ? panelWord(t) : G(t)); // any word that stands in the game as well: always as it is there
const loadJson = p => fetch(p).then(r => r.json());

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
  if (t === 'character' && window.loadPobCalc) window.loadPobCalc().catch(() => {});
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
const rarityClass = it => ({ Normal: 'rar-normal', Magic: 'rar-magic', Rare: 'rar-rare', Unique: 'rar-unique', Currency: 'rar-currency' }[it?.rarity] || 'rar-normal');
const withRange = t => esc(t).replace(/(\d)\((-?[\d.,]+)-(-?[\d.,]+)\)/g, '$1<span class="range">($2–$3)</span>');
const iconUrl = names => '/api/icon?' + (names || []).filter(Boolean).map(n => 'name=' + encodeURIComponent(n)).join('&');
// Wiki: the search jumps straight to the page if it exists
const wikiUrl = n => 'https://www.poe2wiki.net/index.php?title=Special%3ASearch&go=Go&search=' + encodeURIComponent(n);
const wikiName = it => it.rarity === 'Unique' || /Gem/.test(it.class || '') ? it.name : (it.base || (it.icon_names || []).slice(-1)[0] || it.name);
const wikiLink = n => L`<a class="wiki-link" href="${wikiUrl(n)}" target="_blank" rel="noopener" title="Open “${esc(n)}” in the poe2wiki">Wiki</a>`;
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
    el.classList.remove('missing'); el.classList.add('loading'); el.src = s + '&new=' + Date.now();
  });
}
const iconImg = (names, cls = '') => `<img class="image loading ${cls}" loading="lazy" src="${iconUrl(names)}" alt="" onload="imageThere(this)" onerror="imageMissing(this)">`;

let imagesLoading = false;
const range = t => String(t).replace(/(\d)-(\d)/g, '$1–$2');
// Classification of a mod: T1 is the best tier, the item level limits what is possible at all
function tierSentence(it, i) {
  if (i.best == null) return L`Tier ${i.tier} of ${i.of}`;
  return i.best === i.tier
    ? L`Highest tier for item level ${it.ilvl}` + (i.next_from ? L`, T${i.tier - 1} needs item level ${i.next_from}` : L(' and overall'))
    : L`Up to T${i.best} possible: ${range(G(i.best_text))}`;
}
function tiersHtml(it) {
  const mods = it.mods.filter(m => m.info && m.info.fits), p = it.open_affixes;
  if (!mods.length) return '';
  const best = mods.filter(m => m.info.best === m.info.tier).length;
  const open = p ? [p.prefix ? L`${p.prefix} prefix` : '', p.suffix ? L`${p.suffix} suffix` : ''].filter(Boolean).join(', ') : '';
  return L`<details class="more tiers"><summary>Mod tiers: ${best} of ${mods.length} at the maximum for item level ${it.ilvl}${open ? L` · open: ${open}` : ''}</summary>` +
    mods.map(m => L`<div class="delta"><span>${esc(G(m.lines[0]).replace(/\((-?[\d.,]+)-(-?[\d.,]+)\)/g, ''))}</span><span class="vn"><b class="${m.info.best === m.info.tier ? 'highest' : ''}">T${m.info.tier}/${m.info.of}</b> ${esc(tierSentence(it, m.info))}</span></div>`).join('') +
    L('<div class="quiet small">T1 is the best tier. Data: poe2db.tw, checked against the item text from the game.</div></details>');
}
function baseHtml(b) {
  if (!b) return '';
  const z = k => L`${esc(G(b[k]))} <span class="quiet">(from level ${b[k + '_level']}: ${esc([b[k + '_values'], ...b[k + '_implicit']].map(G).join(', '))})</span>`;
  return L`<div class="var-info">Base: ${z('own')}. For your level there is ${z('best')}.</div>`;
}
function craftingHtml(c) {
  if (!c) return '';
  const usable = c.essences.filter(e => e.usable), des = c.desecration, kn = des ? des.bones.filter(k => k.usable) : [];
  const title = [usable.length ? L`${usable.length} essence${usable.length > 1 ? 's' : ''}` : '', c.sockets.length ? L`runes/cores (${c.sockets.length})` : '',
    kn.length ? L`bones (${kn.length})` : ''].filter(Boolean).join(', ') || L('nothing suitable');
  return L`<details class="more crafting"><summary>From your stash: ${title}</summary>` +
    c.essences.map(e => `<div class="delta${e.usable ? '' : ' quiet'}"><span>${iconImg([e.name], 'mini-image')}${esc(G(e.name))} (${fmt(e.amount)})</span><span class="vn">${e.usable ? `${esc(LS(e.kind))}: ${esc(range(G(e.text)))}${e.unsure ? L(' · check in the game') : ''}` : esc(LS(e.reason))}</span></div>`).join('') +
    (c.sockets.length ? L`<div class="small quiet tiers-divider">For sockets (item has ${c.socket_count}):</div>` : '') +
    c.sockets.map(s => `<div class="delta"><span>${iconImg([s.name], 'mini-image')}${esc(G(s.name))} (${fmt(s.amount)})</span><span class="vn">${esc(G(s.text))}</span></div>`).join('') +
    (des ? L`<div class="small quiet tiers-divider">Desecration, 1 of 3 mods at the Well of Souls${kn.length ? ` (${esc(LS(des.affixes))})` : ''}:</div>` +
      des.bones.map(k => `<div class="delta${k.usable ? '' : ' quiet'}"><span>${iconImg([k.name], 'mini-image')}${esc(G(k.name))} (${fmt(k.amount)})</span><span class="vn">${esc(LS(k.reason) || [L('works'), LS(k.addition)].filter(Boolean).join(' · '))}</span></div>`).join('') +
      (des.special.length ? L`<details class="more special"><summary>Special mods this can add (${des.special.length})</summary>` +
        des.special.map(x => `<div class="delta"><span>${esc(LS(x.kind))}</span><span class="vn">${esc(range(G(x.text)))}</span></div>`).join('') + '</details>' : '') : '') + '</details>';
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
    return m.lines.map((z, i) => `<div class="tt-mod ${m.kind} ${m.flags.join(' ')}">${unknownLine(G(z), withRange)}${i === 0 && tag ? `<span class="tag${best ? ' highest' : ''}"${i ? ` title="${esc(tierSentence(it, i))}"` : ''}>${esc(tag)}</span>` : ''}</div>`).join('');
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
  if (document.activeElement !== $('#act')) $('#act').value = String(S.char.act);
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
  const bl = S.images || {}, progress = $('#images-progress');
  progress.hidden = !bl.running || !bl.total;
  if (!progress.hidden) progress.innerHTML = L`<span>${esc(LS(bl.text))}: ${bl.finished} of ${bl.total}</span><i style="width:${Math.round(100 * bl.finished / bl.total)}%"></i>`;
  if (imagesLoading && !bl.running) retryImages();
  imagesLoading = !!bl.running;
  aiState(S.ai);
  $('#loot-count').textContent = S.drops_count || '';
  instanceStart = instanceStart || S.instance;
  $('#banner').innerHTML = S.instance !== instanceStart ? L('The app was restarted. <a href="#" onclick="location.reload();return false">Reload the page</a> to get everything up to date.') : '';
}
$('#act').addEventListener('change', e => saveChar({ act: +e.target.value }));
$('#vendor-mode').addEventListener('change', async e => { await api('/api/vendor/mode', { on: e.target.checked }); poll(true); });
$('#keep-mode').addEventListener('change', async e => { await api('/api/keep/mode', { on: e.target.checked }); poll(true); });
$('#stash-mode').addEventListener('change', async e => { await api('/api/stash/mode', { on: e.target.checked }); poll(true); });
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
  const html = !st.gear_mode ? '' : infoBox([L`<b>Your gear is being overwritten.</b> Every item you copy in the game (Ctrl+Alt+C) replaces the one in its slot. The old one goes to the archive.` +
    `<div class="gear-sets">${L('Weapons go to:')} ${Array.from({ length: S.weapon_sets.possible }, (_, i) => i + 1).map(n =>
      `<button class="button mini${n === weaponSet ? ' gold' : ''}" data-gear-set="${n}" aria-pressed="${n === weaponSet}">${L`Weapon set ${n}`}</button>`).join(' ')}</div>`,
    ...(last ? [`<b>${esc(LS(last.label))}</b>: ${last.old ? `${esc(G(last.old))} → ` : ''}${esc(G(last.name))} <span class="gear-undo"><button class="button mini" data-gear="">${L('Undo')}</button>` +
      `${last.others.map(o => ` <button class="button mini" data-gear="${o.slot}" title="${esc(L`Replaces ${G(o.name)}`)}">${esc(L`${LS(o.label)} instead`)}</button>`).join('')}</span>`] : [])]);
  if (html !== gearNote) $('#gear-note').innerHTML = gearNote = html;  // not at every update, a click could get lost
}
$('#gem-mode').addEventListener('change', async e => { await api('/api/skills/mode', { on: e.target.checked }); poll(true); });
async function saveChar(d) { try { await api('/api/character', d); } catch (e) { showMessage(e.message); } poll(true); }

// ---------- Character: character panel ----------
// Background: the panel of the game without numbers. Live values: attributes/resistances from the gear,
// Life/ES/Mana/Spirit carried on from the last sync. Differences from the sync are shown in blue like
// “augmented” values in the game (with an explanation in the tooltip).
let charDirty = false, charSource = null, charPlaceAct = null;
function charValues() {
  const c = S.char, b = S.calculated, sy = c.sync || {};
  const r = e => b.resi[e].uncapped;
  return {
    level: c.level, place: sy.place || '', str: b.attributes.str, dex: b.attributes.dex, int: b.attributes.int,
    life: b.life_estimated ?? sy.life ?? '', es: b.es_estimated ?? b.total.es ?? '',
    mana: b.mana_estimated ?? sy.mana ?? '', spirit: b.spirit_estimated ?? sy.spirit ?? '',
    armour: b.armour_pct ?? sy.armour_pct ?? '', evasion: b.evasion_pct ?? sy.evasion_pct ?? '', block: sy.block_pct ?? '',
    fire: r('fire'), cold: r('cold'), lightning: r('lightning'), chaos: r('chaos'),
  };
}
function syncValue(k) {
  const sy = S.char.sync || {};
  if (k in ELEM) return sy.place_act === S.char.act ? sy.resi_uncapped?.[k] : undefined;
  return { level: sy.level, life: sy.life, es: sy.es, mana: sy.mana, spirit: sy.spirit, str: sy.str, dex: sy.dex, int: sy.int }[k];
}
const width = v => `width:${Math.max(1, String(v ?? '').length) + 0.1}ch`;
function renderCharacter(force) {
  if (!S) return;
  const c = S.char, sy = c.sync || {};
  $('#char-status').textContent = sy.time ? L`Synced on ${shortTime(sy.time)}` + (sy.source ? ` · ${sy.source}` : '') : L('Not synced yet');
  if (!FIELDS || (!force && (charDirty || $('#char-panel').contains(document.activeElement)))) return;
  const w = charValues();
  const pos = k => { const [x, y, bw, bh] = FIELDS[k]; return `left:${x}%;top:${y}%;height:${bh}%;min-width:${bw}%`; };
  // An export code only has the ratings. Without the values of the monsters the percentages cannot be calculated from them
  const percent = k => (sy[k] != null && w[k] === '' ? `<span title="${esc(L('Rating, from Path of Building 2. The game shows a percentage for your level.'))}">${esc(sy[k])}</span>` : `${field(k)}%`);
  const field = (k, type = 'number') => `<input data-field="${k}" type="${type}" value="${esc(w[k])}" style="${width(w[k])}">`;
  const carriedOn = k => {
    const ref = syncValue(k);
    return ref != null && w[k] !== '' && +ref !== +w[k] ? { cls: 'carried-on', title: L`Changed since the sync: ${ref} → ${w[k]} (gear, level or quests)` } : { cls: '', title: '' };
  };
  const box = (k, cls, content) => { const f = carriedOn(k); return `<div class="cf ${cls} ${f.cls}" style="${pos(k)}" title="${esc(f.title)}">${content}</div>`; };
  const ascendancy = (c.class || '').match(/\/\s*([A-Za-zÄÖÜäöü]+)/)?.[1] || '';
  if (document.documentElement.dataset.theme === 'modern') {  // modern design: values as cards instead of the image of the game, the same fields
    const card = (k, title, content, cls = '') => { const f = carriedOn(k); return `<div class="cf mc-field ${cls} ${f.cls}" title="${esc(f.title)}"><span class="mc-label">${title}</span><span class="mc-value">${content}</span></div>`; };
    const className = (c.class || '').replace(/\s*\(.*\)\s*$/, '');
    let m = `<div class="mc-header"><div class="mc-avatar">${esc((c.name || '?').slice(0, 1).toUpperCase())}${(S.portrait || []).length ? `<img src="${iconUrl(S.portrait)}" alt="" onerror="this.remove()">` : ''}</div><div>` +
      L`<div class="mc-name">${esc(c.name || L('Character'))}</div><div class="mc-sub"><span class="cf ${carriedOn('level').cls}" title="${esc(carriedOn('level').title)}">Level ${field('level')}</span>` +
      L`<span>· ${esc(className.split(' / ').map(G).join(' / '))}</span><span class="cf cf-area">· <input data-field="place" type="text" value="${esc(G(w.place))}" data-english="${esc(w.place)}" placeholder="Location"></span></div></div></div>`;
    const ATTR_LABEL = { str: L('Strength'), dex: L('Dexterity'), int: L('Intelligence') };
    m += L`<div class="mc-group"><h5>Attributes</h5><div class="mc-grid" style="--n:3">${['str', 'dex', 'int'].map(k => card(k, `<i></i>${ATTR_LABEL[k]}`, field(k), 'mc-attr-' + k)).join('')}</div></div>`;
    m += L`<div class="mc-group"><h5>Life and resources</h5><div class="mc-grid">${[['life', L('Life')], ['es', 'Energy Shield'], ['mana', 'Mana'], ['spirit', 'Spirit']].map(([k, t]) => card(k, panelWord(t), field(k))).join('')}</div></div>`;
    m += L`<div class="mc-group"><h5>Defences</h5><div class="mc-grid" style="--n:3">${[['armour', 'Armour'], ['evasion', 'Evasion'], ['block', 'Block']].map(([k, t]) => card(k, panelWord(t), percent(k), 'mc-pct')).join('')}</div></div>`;
    m += L`<div class="mc-group"><h5>Resistances</h5><div class="mc-grid">${Object.keys(ELEM).map(e => {
      const f = carriedOn(e);
      return `<div class="cf mc-field mc-resi e-${e} ${f.cls}" title="${esc(f.title)}"><span class="mc-label">${ELEM[e]}</span>` +
        L`<span class="mc-value"><span data-cap="${e}">${Math.min(75, w[e])}%</span></span><span class="mc-unc">uncapped ${field(e)}%</span></div>`;
    }).join('')}</div></div>`;
    $('#char-panel').innerHTML = m;
    $('#char-apply').disabled = true;
    charDirty = false;
    return;
  }
  // The background image only contains empty fields: name, portrait, labels and symbols come from here
  const txt = (t, x, y, cls = '') => `<div class="cf-txt ${cls}" style="left:${x}%;top:${y}%">${t}</div>`;
  const sym = (n, x, y, b = 5.4) => `<img class="cf-sym" src="/static/frames/stat-${n === 'life' ? 'life' : n}.svg" alt="" style="left:${x}%;top:${y}%;width:${b}%">`;
  const mode = c.mode || {};
  let h = txt(panelWord('Character'), 50, 11.75, 'title') + txt(esc(c.name || ''), 50, 18.9, 'name') +
    `<div class="cf-portrait">${(S.portrait || []).length ? `<img src="${iconUrl(S.portrait)}" alt="" onerror="this.remove()">` : ''}</div>` +
    txt(`${mode.trade === false ? 'SSF' : L('Trade')} · ${mode.hardcore ? 'Hardcore' : 'Softcore'}`, 11.4, 31.8, 'left quiet') +
    ['Strength', 'Dexterity', 'Intelligence'].map((t, n) => txt(panelWord(t), 62.8, 23.7 + n * 4.07, 'left attr')).join('') +
    [['life', 'Life'], ['es', 'Energy Shield'], ['mana', 'Mana'], ['spirit', 'Spirit']].map(([k, t], n) => sym(k, 16.5 + n * 22.4, 41.9) + txt(panelWord(t), 16.5 + n * 22.4, 46.9)).join('') +
    [['armour', 'Armour'], ['evasion', 'Evasion'], ['block', 'Block']].map(([k, t], n) => sym(k, 26.85 + n * 23.55, 60.6, 5) + txt(panelWord(t), 26.85 + n * 23.55, 65)).join('') +
    txt(panelWord('Resistances'), 50, 75.25, 'quiet') +
    [['fire', 'Fire', 0, 0], ['cold', 'Cold', 1, 0], ['lightning', 'Lightning', 0, 1], ['chaos', 'Chaos', 1, 1]].map(([k, t, x, y]) =>
      sym(k, 12.74 + x * 43, 82.8 + y * 9.8, 3.9) + txt(panelWord(t), 17.6 + x * 43, 82.8 + y * 9.8, 'left')).join('');
  h += box('level', 'cf-level', L`Level ${field('level')} ${esc(G(ascendancy))}`);
  h += L`<div class="cf cf-area" style="${pos('place')}"><input data-field="place" type="text" value="${esc(G(w.place))}" data-english="${esc(w.place)}" placeholder="Location"></div>`;
  for (const k of ['str', 'dex', 'int', 'life', 'es', 'mana', 'spirit']) h += box(k, '', field(k));
  for (const k of ['armour', 'evasion', 'block']) h += box(k, '', percent(k));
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
function charField(k) {
  const el = $(`#char-panel input[data-field="${k}"]`), x = el?.dataset.english && el.value === G(el.dataset.english) ? el.dataset.english : el?.value;  // the place is stored in English
  return x === '' || x == null ? null : (k === 'place' ? x : +x);
}
$('#char-apply').addEventListener('click', async () => {
  const place = charField('place') || '';
  const d = {
    level: charField('level'), place: place, place_act: charPlaceAct || PLACE_ACT[place.trim().toLowerCase()] || S.char.act,
    life: charField('life'), es: charField('es'), mana: charField('mana'), spirit: charField('spirit'),
    str: charField('str'), dex: charField('dex'), int: charField('int'),
    armour_pct: charField('armour'), evasion_pct: charField('evasion'), block_pct: charField('block'),
    resi_uncapped: Object.fromEntries(Object.keys(ELEM).map(e => [e, charField(e)])),
    use_image: !!charSource,
  };
  if ([d.str, d.dex, d.int].some(x => x == null)) return showMessage(L('Str, Dex and Int are required.'));
  try {
    const r = await api('/api/sync', d);
    charDirty = false; charSource = null; charPlaceAct = null;
    const others = Object.entries(r.char.other_resi || {}).filter(([, v]) => v);
    $('#char-note').innerHTML = others.length
      ? L`<span class="note">Applied. The app found resistances that come neither from gear nor from quests: ${others.map(([e, v]) => `${ELEM[e]} ${v > 0 ? '+' : ''}${v} %`).join(', ')}. If they
      come from the passive tree, all is well; otherwise you probably swapped an item that is not recorded in the app yet.</span>` : '';
    await poll(true);
    renderCharacter(true);
  } catch (e) { showMessage(e.message); }
});
$('#char-reset').addEventListener('click', () => { charSource = null; charPlaceAct = null; $('#char-note').innerHTML = ''; renderCharacter(true); });
$('#char-screenshot').addEventListener('click', async e => {
  if (!await aiReady()) return;
  const k = e.target, picture = await chooseScreenshot(L('It should show the whole character panel of the game.'));
  if (!picture) return;
  k.disabled = true; k.textContent = L('AI is reading …');
  try {
    const r = await api('/api/ai/screenshot', picture);
    const w = r.values, ru = w.resi_uncapped || w.resi || {};
    const setField = (f, v) => { const inp = $(`#char-panel input[data-field="${f}"]`); if (inp && v != null) { inp.value = v; inp.dispatchEvent(new Event('input', { bubbles: true })); } };
    if (w.is_character_panel !== false) {
      for (const [f, v] of Object.entries({ level: w.level, place: w.place, str: w.str, dex: w.dex, int: w.int, life: w.life,
        es: w.es, mana: w.mana, spirit: w.spirit, armour: w.armour_pct, evasion: w.evasion_pct, block: w.block_pct, ...ru })) setField(f, v);
      charSource = r.source; charPlaceAct = w.act || null;
    }
    $('#char-note').innerHTML = (w.is_character_panel === false
      ? L('<span class="warning">According to the AI, this picture does not show the character panel.</span>')
      : L('<span class="note">Read in. Changed values glow gold. Please check them and click “Apply”.</span>')) +
      `<div class="quiet small">${esc(LS(r.source))}</div><img src="/api/image?name=${encodeURIComponent(r.image)}&t=${Date.now()}" alt="">`;
  } catch (err) { showMessage(L('Reading failed: ') + err.message); }
  k.disabled = false; k.textContent = L('Read screenshot');
});

// ---------- Character: inventory (gear) ----------
let weaponSet = 1; // which weapon set the inventory shows
function renderInventory() {
  if (!INVENTORY || !S) return;
  if (weaponSet > S.weapon_sets.possible) weaponSet = 1;
  const inSet = slot => (weaponSet > 1 && ['weapon', 'offhand'].includes(slot) ? slot + weaponSet : slot);
  const weapon = S.equip[inSet('weapon')], twoHanded = weapon && TWO_HANDED.includes(weapon.class);
  let h = `<div class="panel-title">${esc(panelWord('Inventory'))}</div>` +
    `<div class="weapon-sets" role="group" aria-label="${esc(L('Weapon set'))}">${Array.from({ length: S.weapon_sets.possible }, (_, i) => i + 1).map(n => `<button type="button" data-set="${n}" ` +
      `class="${n === weaponSet ? 'active' : ''}${S.weapon_sets.used.includes(n) ? '' : ' unused'}" title="${esc(L`Weapon set ${n}`)}">${'I'.repeat(n)}</button>`).join('')}</div>`;
  for (const [place, [x, y, w, hh]] of Object.entries(INVENTORY.slots)) {
    const slot = inSet(place);
    const locked = slot.startsWith('charm') && +slot.slice(5) > S.charm_slots.count, it = S.equip[slot], pos = `left:${x}%;top:${y}%;width:${w}%;height:${hh}%`;
    if (it) h += `<div class="islot" style="${pos}" data-slot="${slot}">${iconImg(it.icon_names)}</div>`;
    else if (place === 'offhand' && twoHanded && !S.equip[slot]) h += `<div class="islot ghost" style="${pos}" data-slot="${inSet('weapon')}">${iconImg(weapon.icon_names)}</div>`;
    else h += `<div class="islot empty${locked ? ' locked' : ''}" ${locked ? `title="${esc(L('This charm slot is not unlocked yet.'))}"` : ''} style="${pos};--outline:url('/static/frames/slot-${place.replace(/\d/, '')}.svg')" data-label="${esc(S.slot_label?.[slot] || slot)}"></div>`;
  }
  $('#inventory').innerHTML = `<div class="inv-area">${h}</div>`;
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
$('#charm-slots').addEventListener('change', async e => {
  e.target.blur();
  try { await api('/api/character', { charm_slots: +e.target.value || null }); await poll(true); } catch (err) { showMessage(err.message); }
});
tooltipArea($('#inventory'), t => { const el = t.closest('[data-slot]'); return el ? itemHtml(S.equip[el.dataset.slot]) + L('<div class="tip-note">Click: open in wiki</div>') : ''; });
$('#inventory').addEventListener('click', e => { const b = e.target.closest('[data-set]'); if (b) { chooseWeaponSet(+b.dataset.set); return; } const el = e.target.closest('[data-slot]'); const it = el && S.equip[el.dataset.slot]; if (it) window.open(wikiUrl(wikiName(it)), '_blank'); });

// ---------- Character: build overview (only what the panel does not show) ----------
function resiClass(v) { return v >= 75 ? 'cap' : v >= 40 ? 'good' : v >= 30 ? 'ok' : 'bad'; }
function renderBuild() {
  const c = S.char, b = S.calculated, s = b.total;
  const n = b.act + 1, penalty = c.resi_penalty?.[String(n)] ?? -10 * (n - 1);
  const confirmed = (c.resi_penalty_confirmed || []).includes(n);
  const row = (l, v, cls = '') => `<div class="row"><span>${l}</span><span class="value ${cls}">${v}</span></div>`;
  const resi = Object.keys(ELEM).map(e => {
    const r = b.resi_next[e];
    return row(`<span class="e-${e}">${ELEM[e]}</span>`, `${r.value}%` + (r.uncapped > r.value ? ` <span class="quiet">(${r.uncapped}%)</span>` : ''), resiClass(r.value));
  }).join('');
  const reqs = ['str', 'dex', 'int'].map(a => {
    const x = b.requirements.filter(q => q.attr === a).sort((p, q) => p.margin - q.margin)[0];
    if (!x) return row(G(ATTR[a]), L('no requirement'), '');
    const cls = x.margin < 0 ? 'very-tight' : x.margin <= 3 ? 'tight' : '';
    return row(L`${G(ATTR[a])} · ${esc(x.slot === 'gem' ? needName(x.name) : S.slot_label[x.slot])} needs ${x.needs}`, L`Margin ${x.margin}`, cls);
  }).join('');
  const out = [
    row(L('Life'), L`+${s.life || 0} <span class="quiet">(+${2 * (s.str || 0)} from Str)</span>`),
    row(LS('Energy Shield'), s.es || 0), row(L('Movement Speed'), `${s.ms || 0}%`),
  ].concat(castsSpells() ? [
    row(L('+Level Physical / all Spells'), `+${s.lvl_phys || 0} / +${s.lvl_all || 0}`),
    row(L('Spell Damage (increased / more)'), `${s.spell_inc || 0}% / ${s.spell_more || 0}%`),
    row(L('Extra Lightning / Cold'), `${s.extra_lightning || 0}% / ${s.extra_cold || 0}%`),
    row(L('Cast Speed'), `${s.cast_speed || 0}%`),
  ] : []).join('');
  $('#build').innerHTML = L`<div class="build-grid">
    <div><h4>Resistances in ${n >= 7 ? L('Endgame') : L('Act ') + n} <span class="quiet small">(penalty ${penalty}%${confirmed ? '' : L(', assumed')})</span></h4>${resi}</div>
    <div><h4>Tightest requirements</h4>${reqs}</div>
    <div><h4>From gear</h4>${out}</div></div>`;
}

// Only show spell stats if the build casts spells (or has no focus from the setup yet)
function castsSpells() { const sp = S?.char?.build?.focus || []; return !sp.length || sp.includes('spells'); }

// ---------- Character: gear according to the guide (per act, via screenshot) ----------
const guideAct = g => g.name ? esc(g.name) : g.act === 'final' ? L('Endgame') : L('Act ') + esc(g.act);
function renderGuideGear() {
  const g = S.guide_gear;
  $('#guide-gear').innerHTML = g
    ? L`<div class="quiet small">Guide: ${guideAct(g)} · ${esc(LS(g.source || ''))}</div>` +
      `<div class="gear-grid">${g.slots.map(s => `<div class="gear-slot"><b>${esc(LS(s.slot))}</b> <span class="quiet">${esc(G(s.item || ''))}</span>${levelNote(s.levels)}` +
        (s.values.length ? `<div class="small">${s.values.map(z => esc(G(z))).join(' · ')}</div>` : '') + buildOptional(s.optional) + buildNote(s.note) + '</div>').join('')}</div>` +
      (g.notes ? L`<details class="notice"><summary>AI note on the image</summary><div class="quiet small">${esc(g.notes)}</div></details>` : '')
    : L('<div class="quiet small">Not read in yet.</div>');
}
async function readGear(picture, button) {
  $('#gear-message').innerHTML = L('<span class="thinking">The AI is reading the gear from the image</span>');
  if (button) button.disabled = true;
  try {
    const r = await api('/api/guide/gear', { act: S.calculated.act, ...picture });
    $('#gear-message').innerHTML = L`<span class="good">${r.read_in.amount} slots for ${esc(LS(r.read_in.act))} read in.</span>`;
    poll(true);
  } catch (e) { $('#gear-message').innerHTML = `<span class="error">${esc(e.message)}</span>`; }
  if (button) button.disabled = false;
}
$('#gear-shot').addEventListener('click', async e => {
  const picture = await chooseScreenshot(L('It should show the section “Equipment” of your guide.'));
  if (picture) readGear(picture, e.target);
});
addEventListener('paste', e => {
  if (!$('#tab-character').classList.contains('active')) return;
  const file = pastedPicture(e);
  if (!file) return;
  e.preventDefault();
  pictureData(file).then(image => readGear({ image }, $('#gear-shot')));
});

// ---------- Loot ----------
async function loadDrops() { const j = await api('/api/drops'); drops = j.drops; kept = j.kept || []; dropsHash = j.drops_hash; pobInfo = j.pob; renderLoot(); renderKept(); }
const CATEGORY = { gear: L('Gear'), currency: L('Currency'), flask: L('Flask'), charm: L('Charm'), other: L('Other') };
function deltaRow(label, before, after, unit = '', lowerIsBetter = false) {
  const d = Math.round((after - before) * 10) / 10, better = lowerIsBetter ? d < 0 : d > 0;
  const cls = d === 0 ? 'same' : better ? 'plus' : 'minus';
  return `<div class="delta"><span>${label}</span><span><span class="vn">${fmt(before)}${unit} → ${fmt(after)}${unit}</span> <span class="${cls}">${d > 0 ? '+' : ''}${fmt(d)}${unit}</span></span></div>`;
}
function waystoneCard(d) {
  const it = d.item, w = d.waystone;
  const verdict = { dangerous: [L('Danger'), 'u-discard ws-red'], caution: [L('Be careful'), 'u-keep'], ok: [L('Fine for your build'), 'u-equip'] }[w.verdict];
  const bonuses = Object.entries(w.bonuses).map(([k, v]) => `<span class="ws-bonus">${esc(k)}: <b>${esc(v)}</b></span>`).join('');
  const mods = w.mods.map(m => `<div class="ws-mod ${m.level || ''}">${esc(m.text)}${m.reason ? `<span class="quiet small"> · ${esc(LS(m.reason))}</span>` : ''}</div>`).join('');
  const r = L`<div class="cmp-header">${esc(d.time.slice(11, 16))} · Waystone${w.tier ? L(' Tier ') + w.tier : ''} · ` +
    (d.market ? `${marketChip(d.market)} · ` : '') +
    `<span class="verdict ${verdict[1]}">${verdict[0]}</span>` +
    (d.verdict ? L` · <span class="verdict u-${d.verdict.toLowerCase()}">AI: ${esc(LS(d.verdict))}</span>` : '') + `</div>` +
    (bonuses ? `<div class="ws-bonuses">${bonuses}</div>` : '') + (mods || L('<div class="quiet">No mods recognised.</div>')) +
    L`<div class="quiet small" style="margin-top:6px">Rating by the app: red = dangerous for your build, yellow = be careful. The AI rates it in more detail.</div>` +
    L`<div class="button-group" style="margin-top:10px"><button class="button gold small" data-action="ai" data-id="${d.id}">Ask AI</button>` +
    L`<button class="button small" data-action="archive" data-id="${d.id}">${L('Archive', 'button')}</button></div><div class="ai-answer md" id="answer-${d.id}"></div>`;
  return `<div class="loot-card"><div class="loot-left">${iconImg(it.icon_names, 'loot-icon')}${itemHtml(it)}</div>` +
    L`<div class="window comparison"><h4>Waystone check</h4>${r}</div></div>`;
}
// Market offer: the price and whether the stash covers it (calculated by the app, the AI gets the same numbers)
function marketChip(m) {
  const status = m.has == null ? L('stock unknown') : m.affordable ? L`you have ${fmt(m.has)} · ${m.share}%` : L`you have ${fmt(m.has)}: not enough`;
  return L`<span class="source-market ${m.affordable === false ? 'too-dear' : ''}" title="Price note: ${esc(m.raw)}">Market · ${esc(m.display)}</span>` +
    ` <span class="quiet small">(${esc(status)})</span>`;
}
function lootCard(d) {
  const it = d.item, v = d.comparison;
  if (!it) return `<div class="loot-card"><pre>${esc(d.text)}</pre></div>`;
  if (d.waystone) return waystoneCard(d);
  const market = d.market, fromVendor = !market && d.vendor, forSale = fromVendor || !!market;
  let r = `<div class="cmp-header">${esc(d.time.slice(11, 16))} · ${CATEGORY[v.category] || v.category}` +
    (d.verdict ? L` · <span class="verdict u-${d.verdict.toLowerCase()}" title="Last AI verdict on this item">AI: ${esc(LS(d.verdict))}</span>` : '') +
    ` · ${wikiLink(wikiName(it))}` +
    (market ? ` · ${marketChip(market)}` : '') +
    (fromVendor ? L(' · <span class="source-vendor">Vendor item</span>') : '') +
    (market ? '' : L`<button class="button mini" data-action="source" data-id="${d.id}" data-vendor="${fromVendor ? '' : '1'}" title="In case the app got it wrong">${fromVendor ? L('Is a drop') : L('Is a vendor item')}</button>`) + '</div>';
  if (d.craft) r += L`<div class="note craft">⚒ Crafting result: ${d.craft.kind === 'archive'
    ? L`previously “${esc(G(d.craft.name))}” (archived ${esc(d.craft.time.slice(11, 16))})` : L`your equipped “${esc(G(d.craft.name))}”`}. The AI also gets the item before the craft and its own recommendation.</div>`;
  r += v.notes.map(h => `<div class="note">${esc(namesOfGame(LS(h)))}</div>`).join('');
  for (const va of v.variants) {
    const now = va.resi.filter(x => x.act === S.calculated.act), next = va.resi.filter(x => x.act === S.calculated.act + 1);
    const title = L`Instead of ${esc(LS(va.slot_label))}${va.old_name ? ' · ' + esc(G(va.old_name)) : L(' (empty)')}`;
    // Another kind of weapon or offhand, or the one of another set: folded up, because it is usually not what you want to replace
    r += (va.also ? `<details class="variant also"><summary class="var-title">${title}</summary>` : `<div class="variant"><div class="var-title">${title}</div>`) + '<div class="deltas">' +
      va.deltas.map(x => deltaRow(esc(LS(x.label)), x.before, x.after, x.unit, x.lower_is_better)).join('') +
      now.map(x => deltaRow(`<span class="e-${x.element}">${ELEM[x.element]}</span>`, x.before, x.after, '%')).join('') + '</div>' +
      (next.length ? L`<div class="quiet small">In Act ${S.calculated.act + 1}: ${next.map(x => `${ELEM[x.element]} ${x.before} → ${x.after}`).join(' · ')}</div>` : '') +
      (va.infos || []).map(i => `<div class="var-info small">${esc(LS(i))}</div>`).join('') +
      ((va.more || []).length ? L`<details class="more"><summary>More stats (${va.more.length})</summary>` +
        va.more.map(x => `<div class="delta"><span>${esc(LS(x.label))}</span><span class="vn">${x.before.map(fmt).join('–')} → ${x.after.map(fmt).join('–')}</span></div>`).join('') +
        L('<div class="quiet small">Total across all equipped items. Whether a stat matters depends on the build; the AI gets the same list.</div></details>') : '') +
      (!va.deltas.length && !va.resi.length && !(va.infos || []).length ? L('<div class="quiet">No change to the tracked stats.</div>') : '') +
      va.warnings.map(w => `<div class="warning">⚠ ${esc(namesOfGame(LS(w)))}</div>`).join('') + pobHtml(va.pob) +
      `<div class="button-group" style="margin-top:6px"><button class="button small" data-action="equip" data-id="${d.id}" data-slot="${va.slot}">${forSale ? L('Bought: equip as') : L('Equip as')} ${esc(LS(va.slot_label))}</button></div>${va.also ? '</details>' : '</div>'}`;
  }
  if ((v.other_slots || []).length) r += `<div class="button-group other-slots">${v.other_slots.map(s => `<button class="button mini" data-action="equip" data-id="${d.id}" data-slot="${s}">${forSale ? L('Bought: equip as') : L('Equip as')} ` +
    `${esc(LS(S.slot_label[s]))}</button>`).join('')}</div>`;
  r += pobSource(v.variants) + baseHtml(d.base) + tiersHtml(it) + craftingHtml(d.crafting);
  r += L`<div class="button-group" style="margin-top:10px"><button class="button gold small" data-action="ai" data-id="${d.id}">Ask AI</button>` +
    L`<button class="button small${d.verdict === 'Keep' ? ' gold' : ''}" data-action="keep" data-id="${d.id}" title="You put it in your stash: it goes on the “Kept” list, and the AI knows with every question that you have it.">${forSale ? L('Bought: keep') : L('Keep')}</button>` +
    L`<button class="button small" data-action="archive" data-id="${d.id}">${L('Archive', 'button')}</button></div><div class="ai-answer md" id="answer-${d.id}"></div>`;
  return `<div class="loot-card"><div class="loot-left">${iconImg(it.icon_names, 'loot-icon')}${itemHtml(it)}</div>` +
    L`<div class="window comparison"><h4>Comparison</h4>${r}</div></div>`;
}
// Items from a game in another language need a moment, when their type is copied for the first time
function lootInfo() {
  const n = S?.status.translating;
  $('#loot-info').innerHTML = [drops.length ? L`${drops.length} new item${drops.length === 1 ? '' : 's'}` : '',
    n ? L`<span class="thinking">Being translated: ${n}</span>` : ''].filter(Boolean).join(' · ');
}
function renderLoot() {
  const list = $('#loot-list'), remaining = {};
  $$('.ai-answer[id^="answer-"]', list).forEach(el => { if (el.innerHTML) remaining[el.id] = el.innerHTML; });
  lootInfo();
  $('#all-check').hidden = $('#all-archive').hidden = !drops.length;
  list.innerHTML = drops.length ? pobProblem() + drops.slice().reverse().map(lootCard).join('')
    : L`<div class="empty-note${kept.length ? ' small-empty' : ''}">No new loot. Press Ctrl+Alt+C on an item in the game and it shows up here right away.</div>`;
  // None of the items it is about is left: kept, equipped or archived
  if (checked.length && !$('#ai-all .thinking') && !drops.some(d => checked.includes(d.id))) { checked = []; $('#ai-all').innerHTML = ''; }
  for (const [id, html] of Object.entries(remaining)) { const el = document.getElementById(id); if (el) el.innerHTML = html; }
}
// Kept: is in the stash, the AI knows these items and its own reason from back then
function shortReason(g) {
  const z = String(g || '').split('\n').map(s => s.trim()).filter(s => s && !/^\(\d{4}-/.test(s) && !/^#/.test(s));
  const s = z.slice(0, 3).join(' ').replace(/\*\*/g, '').replace(/^- /, '').replace(/ - /g, ' · ');
  return s.length > 280 ? s.slice(0, s.lastIndexOf(' ', 270)) + ' …' : s;
}
function keptCard(a) {
  const it = a.item, v = a.comparison;
  if (!it) return '';
  const variants = (v?.variants || []).map(va => {
    const resi = va.resi.filter(x => x.act === S.calculated.act + 1 && x.before !== x.after)
      .map(x => `<span class="e-${x.element}">${ELEM[x.element]}</span> ${x.before}→${x.after}`);
    const values = va.deltas.filter(x => x.before !== x.after).slice(0, 4)
      .map(x => `${esc(LS(x.label))} <span class="${(x.after > x.before) !== !!x.lower_is_better ? 'plus' : 'minus'}">${x.after > x.before ? '+' : ''}${fmt(x.after - x.before)}</span>`);
    return L`<div class="kept-variant"><button class="button mini" data-kept="equip" data-id="${a.id}" data-slot="${va.slot}">Equip as ${esc(LS(va.slot_label))}</button>` +
      `<span class="small">${[...values, ...resi].join(' · ') || L('<span class="quiet">no change</span>')}` +
      `${resi.length ? L` <span class="quiet">(Act ${S.calculated.act + 1})</span>` : ''}</span>` + pobShort(va.pob) +
      va.warnings.map(w => `<div class="warning small">⚠ ${esc(namesOfGame(LS(w)))}</div>`).join('') + '</div>';
  }).join('');
  const others = (v?.other_slots || []).map(s => L`<button class="button mini" data-kept="equip" data-id="${a.id}" data-slot="${s}">Equip as ${esc(LS(S.slot_label[s]))}</button>`).join('');
  return `<div class="kept-card window"><div class="kept-header">${iconImg(it.icon_names, 'kept-icon')}` +
    `<div><div class="kept-name ${rarityClass(it)}" data-kept-tip="${a.id}">${esc(G(it.name))}</div>` +
    L`<div class="quiet small">${esc(it.base && it.base !== it.name ? G(it.base) + ' · ' : '')}kept since ${shortTime(a.time)}</div></div>` +
    L`<span class="button-group">${wikiLink(wikiName(it))}<button class="button mini kept-remove" data-kept="remove" data-id="${a.id}" title="Sold, salvaged or no longer in your stash">${L('Remove', 'kept item')}</button></span></div>` +
    (a.verdict ? L`<div><span class="verdict u-${a.verdict.toLowerCase()}" title="Latest AI verdict">AI now: ${esc(LS(a.verdict))}</span></div>` : '') +
    ((a.reason_now || a.reason) ? L`<div class="kept-reason small">AI: ${esc(shortReason(aiText(a.reason_now || a.reason)))}</div>` : '') + variants + (others ? `<div class="button-group other-slots">${others}</div>` : '') + baseHtml(a.base) + tiersHtml(it) + craftingHtml(a.crafting) + '</div>';
}
function renderKept() {
  $('#kept').hidden = !kept.length;
  $('#kept-list').innerHTML = kept.slice().reverse().map(keptCard).join('');
}
$('#kept-check').addEventListener('click', e => askAi($('#ai-kept'), '/api/ai/kept', {}, e.target, L('Kept items')));
$('#kept').addEventListener('click', async e => {
  const k = e.target.closest('[data-kept]');
  const a = k && kept.find(x => x.id === k.dataset.id);
  if (!a) return;
  if (k.dataset.kept === 'remove' && !await askYesNo(L`Remove “${a.item.name}” from the list (sold, salvaged or gone)?`, L('Remove'))) return;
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

// Without an AI, every button that needs one explains what is missing and leads to the choice (setup.js)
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
  if (button) button.disabled = true;
  try {
    const r = await api(path, data);
    show(md(aiText(r.answer)) + `<div class="ai-meta">${esc(r.model || L('AI'))}${r.experimental ? L(' (experimental)') : ''} · ${r.duration_ms ? fmt(Math.round(r.duration_ms / 1000)) + ' s' : ''}${(r.shortened || []).length ? L` · left out to save space: ${esc(r.shortened.map(x => LS(x)).join(', '))}` : ''}</div>`);
  } catch (e) { show(L`<div class="error">Error: ${esc(e.message)}</div>`); }
  if (button) button.disabled = false;
}
$('#loot-list').addEventListener('click', async e => {
  const k = e.target.closest('[data-action]');
  const d = k && drops.find(x => x.id === k.dataset.id);
  if (!d) return;
  if (k.dataset.action === 'ai') return askAi($('#answer-' + d.id), '/api/ai/check', { ids: [d.id] }, k, G(d.item?.name || ''));
  if (k.dataset.action === 'source') { await api('/api/drops/source', { id: d.id, vendor: !!k.dataset.vendor }); return loadDrops(); }
  if (k.dataset.action === 'archive') { await api('/api/drops/archive', { ids: [d.id] }); await loadDrops(); return poll(true); }
  if (k.dataset.action === 'keep') { await api('/api/drops/keep', { id: d.id }); await loadDrops(); return poll(true); }
  if (k.dataset.action === 'equip') {
    const slot = k.dataset.slot;
    const choice = await askEquip(d, slot);
    if (!choice) return;
    try { await api('/api/drops/equip', { id: d.id, slot, ...choice }); } catch (err) { return showMessage(err.message); }
    await loadDrops(); poll(true);
  }
});
let checked = [];  // the items the answer above the loot is about
$('#all-check').addEventListener('click', e => {
  if (!drops.length) return;
  checked = drops.map(d => d.id);
  askAi($('#ai-all'), '/api/ai/check', { ids: [] }, e.target, drops.length === 1 ? G(drops[0].item?.name || '') : L`Check of ${drops.length} items`);
});
$('#overall-loot').addEventListener('click', e => { checked = []; askAi($('#ai-all'), '/api/ai/overall', {}, e.target, L('Everything checked again')); });
$('#overall-advisor').addEventListener('click', e => askAi($('#answer-new'), '/api/ai/overall', {}, e.target, L('Everything checked again')));
$('#all-archive').addEventListener('click', async () => {
  const ids = drops.map(d => d.id);  // items copied while the question is open stay
  if (!ids.length || !await askYesNo(L`Move all ${ids.length} items to the archive?`, L('Archive', 'button'))) return;
  await api('/api/drops/archive', { ids }); $('#ai-all').innerHTML = ''; await loadDrops(); poll(true);
});

// ---------- Stash ----------
let stashTab = 'currency', stashAsList = false, wombChoice = 'Lavish Wombgift';
const TAB_COLOUR = { currency: 'green', essence: 'blue', Augments: 'orange', fragments: 'yellow', delirium: 'grey', ritual: 'red', Breach: 'violet', expedition: 'turquoise', abyss: 'olive' };
const stashAmount = n => S.stash.items?.[n]?.amount || 0;
const ICON_ALT = { 'Sanguar Resin': 'Crimson Copper', 'Sanguar Thread': 'Crimson Leather', 'Sanguar Oil': 'Crimson Silver' };
const stashIcon = n => iconImg([n, ICON_ALT[n]]);
const GRID_MAX = 96; // one page of wombgifts: 12 × 8
function looseItems() {
  // Every item is in its tab. Only what has no fixed slot anywhere goes to the spare slots of the currency tab
  const fixed = new Set();
  LAYOUT.tabs.forEach(t => t.slots.forEach(s => s.item && fixed.add(s.item)));
  return Object.keys(S.stash.items || {}).filter(n => !fixed.has(n) && stashAmount(n) > 0).sort();
}
function stashHtml(t) {
  const loose = t.id === 'currency' ? looseItems() : [];
  const reserve = t.slots.filter(s => s.kind === 'reserve').sort((a, b) => (a.y - b.y) || (a.x - b.x));
  const inGrid = Math.min(stashAmount(wombChoice), GRID_MAX);
  let cell = 0;
  // Empty slots show their item dimmed, existing ones in normal colours. Frames: plain, bronze, gold as in the game.
  const FRAMES = ['', ' bronze', ' gold'];
  const rank = n => t.id !== 'currency' ? '' : /^Greater /.test(n) ? '<span class="rank">II</span>' : /^Perfect /.test(n) ? '<span class="rank">III</span>' : '';
  const slots = t.slots.map(s => {
    const position = `style="left:${s.x}%;top:${s.y}%;width:${s.w}%;height:${s.h}%"`;
    if (s.kind === 'recess') return `<div class="sslot recess" ${position}></div>`;
    if (s.kind === 'choice') {
      const n = stashAmount(s.item);
      return `<div class="sslot choice bronze ${n ? 'full' : 'empty'} ${s.item === wombChoice ? 'active' : ''}" ${position} data-name="${esc(s.item)}" data-choice="1">${stashIcon(s.item)}${n ? `<span class="amount">${n}</span>` : ''}</div>`;
    }
    if (s.kind === 'cell') return cell++ < inGrid ? `<div class="sslot full cell" ${position} data-name="${esc(wombChoice)}">${stashIcon(wombChoice)}</div>` : `<div class="sslot cell" ${position}></div>`;
    const name = s.kind === 'reserve' ? (loose[reserve.indexOf(s)] || '') : s.item, n = name ? stashAmount(name) : 0;
    if (!name) return `<div class="sslot reserve" ${position}></div>`;
    return `<div class="sslot ${n ? 'full' : 'empty'}${FRAMES[s.tier || 0]}" ${position} data-name="${esc(name)}">${stashIcon(name)}${rank(name)}${n ? `<span class="amount">${n}</span>` : ''}</div>` +
      (s.mark ? `<div class="omen-mark" style="left:${s.x}%;top:${s.y}%">${stashIcon(s.mark)}</div>` : '');
  }).join('');
  return `<div class="stash" style="aspect-ratio:${t.aspect_ratio};background-image:url('/static/frames/stash-${t.id}.webp')">${slots}</div>` +
    (loose.length > reserve.length ? L`<div class="quiet small">No spare slot left for: ${esc(loose.slice(reserve.length).map(G).join(', '))}</div>` : '');
}
const LIST_GROUPS = [
  [L('Orbs'), n => /\bOrb\b/.test(n) && !/Shard/.test(n)], [L('Shards'), n => /Shard/.test(n)], [L('Runes'), n => /Rune$/.test(n)],
  [L('Essences'), n => /Essence/.test(n)], [L('Desecration'), n => /(Jawbone|Rib|Collarbone|Cranium|Vertebrae)$/.test(n)],
  [L('Castle materials'), n => /^(Crimson|Scarlet|Vermilion|Sanguar)|Bloodstone/.test(n)],
  [L('Quality'), n => /(Etcher|Scrap|Whetstone|Bauble|Prism)/.test(n)],
  [L('Omens'), n => /^Omen of|Saga$/.test(n)], [L('Breach'), n => /Catalyst|Breach|Wombgift/.test(n)],
  [L('Delirium'), n => /Liquid|Simulacrum|Raven's Reflection/.test(n)],
  [L('Expedition'), n => /Alloy|Flux$|Verisium|Crest of|Logbook|Triskelion|Starlit/.test(n)],
  [L('Fragments'), n => /Fragment|Fate$|^Origin|King$|Shadows|Kulemak|Tablet|Ultimatum|Reliquary/.test(n)], [L('Other'), () => true],
];
function listHtml() {
  const groups = LIST_GROUPS.map(([name]) => [name, []]);
  for (const [n, v] of Object.entries(S.stash.items || {}).sort()) if (v.amount) groups[LIST_GROUPS.findIndex(([, f]) => f(n))][1].push([n, v]);
  return '<div class="list">' + groups.filter(([, l]) => l.length).map(([name, l]) => `<h4>${name}</h4>` + l.map(([n, v]) =>
    `<div class="list-row">${stashIcon(n)}<span>${esc(G(n))}</span><input type="number" min="0" value="${esc(v.amount)}" data-stash="${esc(n)}"></div>`).join('')).join('') + '</div>';
}
function renderStash() {
  if (!LAYOUT || !S || $('#stash').contains(document.activeElement)) return;
  $('#stash-title').textContent = panelWord('Stash');
  const active = LAYOUT.tabs.find(t => t.id === stashTab) || LAYOUT.tabs[0];
  const main = [];
  for (const t of LAYOUT.tabs) { const id = t.group || t.id; if (!main.some(h => h.id === id)) main.push({ id, title: t.group || t.title, first: t.id }); }
  const group = active.group || active.id;
  $('#stash-tabs').innerHTML = main.map(h => `<button class="stab ${TAB_COLOUR[h.id] || 'grey'} ${!stashAsList && group === h.id ? 'active' : ''}" ` +
    `data-tab="${h.first}">${esc(LS(h.title))}</button>`).join('');
  $('#stash-subtabs').innerHTML = !stashAsList && active.group ? LAYOUT.tabs.filter(t => t.group === active.group)
    .map(t => `<button class="stab sub ${t.id === active.id ? 'active' : ''}" data-tab="${t.id}">${esc(LS(t.title))}</button>`).join('') : '';
  $('#stash').innerHTML = stashAsList ? listHtml() : stashHtml(active);
  $('#stash-view').textContent = stashAsList ? L('As stash') : L('As list');
  $('#stash-info').textContent = stashAsList ? L('All items you have. Change the amount directly.')
    : L('Click a slot to change the amount. Items without a fixed slot are in the spare slots of the currency tab.');
  $$('[data-stash]').forEach(inp => inp.addEventListener('change', async () => { await api('/api/stash/set', { name: inp.dataset.stash, amount: +inp.value }); poll(true); }));
}
const switchStash = e => { const b = e.target.closest('[data-tab]'); if (b) { stashTab = b.dataset.tab; stashAsList = false; renderStash(); history.replaceState(null, '', '#stash/' + stashTab); } };
$('#stash-tabs').addEventListener('click', switchStash);
$('#stash-subtabs').addEventListener('click', switchStash);
$('#stash-view').addEventListener('click', () => { stashAsList = !stashAsList; renderStash(); });
tooltipArea($('#stash'), t => {
  const el = t.closest('.sslot');
  if (!el || !el.dataset.name) return '';
  const n = el.dataset.name, v = S.stash.items?.[n], choose = el.dataset.choice && n !== wombChoice;
  return nameTip(n, (v?.amount ? L`<div>In stash: <span class="tt-white">${v.amount}</span></div>` +
    (v.updated ? L`<div class="tt-grey small">recorded ${shortTime(v.updated)}</div>` : '')
    : L('<div class="tt-grey">none</div>')) + `<div class="tt-grey small">${choose ? L('Click to show') : L('Click to change')}</div>`);
});
$('#stash').addEventListener('click', async e => {
  const el = e.target.closest('.sslot');
  if (!el || !el.dataset.name) return;
  const n = el.dataset.name;
  if (el.dataset.choice && n !== wombChoice) { wombChoice = n; renderStash(); return; }
  const fresh = await askText(L`Amount of “${n}”:`, stashAmount(n));
  if (fresh === null || fresh.trim() === '' || isNaN(+fresh)) return;
  await api('/api/stash/set', { name: n, amount: Math.max(0, Math.round(+fresh)) });
  poll(true);
});

// ---------- Advisor: AI, goals, quests ----------
async function loadAdvisor() {
  const j = await api('/api/notes');
  $('#knowledge').innerHTML = md(j.knowledge);
  $('#patch-md').innerHTML = md(j.patch_md);
  loadGameData();
  const header = /^## (\d{4})-(\d{2})-(\d{2}) (\d{2}:\d{2}):\d{2} · (.*)$/m;
  const entries = (j.ai || '').split(/^(?=## \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} · )/m).filter(x => header.test(x)).reverse();
  const entry = e => {
    const m = e.match(header), body = e.slice(e.indexOf('\n') + 1);
    return `<details class="ai-entry"><summary><span class="when">${shortTime(`${m[1]}-${m[2]}-${m[3]} ${m[4]}`)}</span> <span class="ai-title">${esc(LS(m[5]))}</span>${answerTools(false)}</summary><div class="ai-text">${md(aiText(body))}</div></details>`;
  };
  const VISIBLE = 10, older = entries.slice(VISIBLE);
  $('#ai-history').innerHTML = entries.length ? L('<h3>Earlier answers</h3>') + entries.slice(0, VISIBLE).map(entry).join('') +
    (older.length ? L`<details class="older"><summary>Show older answers (${older.length})</summary>${older.map(entry).join('')}</details>` : '') : '';
}
$('#question-send').addEventListener('click', async e => {
  const question = $('#question').value.trim();
  if (!question) return;
  await askAi($('#answer-new'), '/api/ai/question', { question: question }, e.target, question);
  loadAdvisor();
});
$('#question').addEventListener('keydown', e => { if (e.key === 'Enter' && e.ctrlKey) $('#question-send').click(); });
function renderGoals(force) {
  const box = $('#goals');
  if (!force && box.contains(document.activeElement)) return;
  const goals = S.goals || [];
  box.innerHTML = goals.length ? goals.map(z => `<div class="target"><label><input type="checkbox" data-goal="${esc(z.id)}" ${z.done ? 'checked' : ''}>` +
    L`<span class="${z.done ? 'done' : ''}">${esc(z.text)}</span></label><button class="goal-delete" data-goal-delete="${esc(z.id)}" title="Delete">×</button></div>`).join('')
    : L('<div class="quiet">No goals.</div>');
}
async function goalAction(d) { try { S.goals = (await api('/api/goals', d)).goals; renderGoals(true); } catch (e) { showMessage(e.message); } }
$('#goals').addEventListener('change', e => { const cb = e.target.closest('[data-goal]'); if (cb) goalAction({ action: 'done', id: cb.dataset.goal, done: cb.checked }); });
$('#goals').addEventListener('click', async e => { const b = e.target.closest('[data-goal-delete]'); if (b && await askYesNo(L('Delete goal?'), L('Delete'))) goalAction({ action: 'delete', id: b.dataset.goalDelete }); });
$('#goal-add').addEventListener('click', () => { const t = $('#goal-text').value.trim(); if (t) { $('#goal-text').value = ''; goalAction({ action: 'new', text: t }); } });
$('#goal-text').addEventListener('keydown', e => { if (e.key === 'Enter') $('#goal-add').click(); });
// Quests that gave passive points are ticked off from the game log. If several are possible, the app asks
function renderQuestLog() {
  const q = S.char.quest_question, box = $('#quest-log');
  box.innerHTML = (q ? L`<div class="tree-question"><b>From which quest did you get ${q.points} passive points?</b><span class="button-group">${q.ids.map(id => S.char.quests.find(x => x.id === id)).filter(Boolean)
    .map(x => `<button class="button small" data-quest-answer="${esc(x.id)}">${esc(LS(G(x.name.split(' (')[0])))}</button>`).join('')}<button class="button small" data-quest-answer="">None of them</button></span></div>` : '') +
    (S.game?.log ? L`<label class="tree-follow"><input type="checkbox" id="quest-follow" ${S.log_quests ? 'checked' : ''}> <span>Tick off quests with passive points by itself</span></label><div class="quiet small">The game writes into its log when a quest gives you passive points. The other rewards are not in the log.</div>` : '');
}
async function answerQuestLog(data) {
  try { await api('/api/quests/log', data); } catch (e) { showMessage(e.message); }
  poll(true);
}
$('#quest-log').addEventListener('click', e => {
  const b = e.target.closest('[data-quest-answer]');
  if (!b) return;
  b.dataset.questAnswer ? saveChar({ quests: { [b.dataset.questAnswer]: true } }) : answerQuestLog({ none: true });
});
$('#quest-log').addEventListener('change', e => { if (e.target.id === 'quest-follow') answerQuestLog({ on: e.target.checked }); });
function renderQuests() {
  renderQuestLog();
  const box = $('#quests');
  if (box.contains(document.activeElement)) return;
  const currentAct = S.calculated.act, area = S.status.area || S.game?.place;
  const byAct = new Map();
  for (const q of S.char.quests || []) { if (!byAct.has(q.act)) byAct.set(q.act, []); byAct.get(q.act).push(q); }
  const row = q => {
    const here = area && q.area === area;
    const image = (S.quest_images || {})[q.id];
    const open = !q.done && S.quest_choices[q.id];
    return `<label class="${here ? 'quest-here' : ''}"><input type="checkbox" data-quest="${esc(q.id)}" ${q.done ? 'checked' : ''}>` +
      `<i class="quest-image">${image ? iconImg([image]) : ''}</i><span class="${q.done ? 'done' : ''}">` +
      `${esc(LS(G(q.name.split(' (')[0])))} <span class="quiet">${esc(G(q.area || ''))}</span> · ${open ? L('choose one:') : `<b>${esc(rewardText(q.reward))}</b>`}</span></label>` +
      (open ? `<div class="quest-options">${open.map(o => `<button type="button" class="quest-option${o.key === q.guide ? ' guide' : ''}" data-pick="${esc(q.id)}" value="${esc(o.key)}" ` +
        `title="${o.key === q.guide ? L('Your guide takes this. Click it when you have taken it.') : L('Click it when you have taken it.')}">${o.key === q.guide ? '★ ' : ''}${esc(rewardText(o.reward))}</button>`).join('')}` +
        (q.guide ? '' : L`<span class="quiet small">Your guide does not say which one.</span> <button type="button" class="button mini" data-ask-reward="${esc(q.id)}">Ask AI</button>`) + '</div>' : '');
  };
  // Every quest of the act, also those without a permanent reward. Those that are listed above share their tick
  const everything = act => {
    const list = (ALL_QUESTS?.list || []).filter(q => q.act === act);
    if (!list.length) return '';
    const own = new Map((S.char.quests || []).map(q => [q.id, q.done])), done = q => (own.has(q.reward_id) ? own.get(q.reward_id) : ALL_QUESTS.done.includes(q.id));
    return `<details class="act-all" data-all="${act}" ${renderQuests.all.has(act) ? 'open' : ''}><summary>${L`All quests (${list.filter(done).length} of ${list.length})`}</summary>` +
      list.map(q => `<label><input type="checkbox" ${own.has(q.reward_id) ? `data-quest="${esc(q.reward_id)}"` : `data-side="${esc(q.id)}"`} ${done(q) ? 'checked' : ''}><span class="${done(q) ? 'done' : ''}">` +
        `<b>${esc(q.name)}</b> <span class="quest-kind">${q.kind === 'main' ? L('Main quest') : L('Side quest')}</span>` +
        (q.rewards.length ? ` ${q.rewards.map(g => g.map(x => (x.guide ? '★ ' : '') + esc(x.name)).join(' / ')).join(' · ')}` : '') +
        (q.text ? `<div class="quiet small">${esc(q.text)}</div>` : '') + '</span></label>').join('') + '</details>';
  };
  let h = '';
  for (const [act, qs] of byAct) {
    const name = act >= 7 ? L('Endgame') : L('Act ') + act;
    if (act < currentAct && qs.every(q => q.done)) {  // finished acts: one line, can be opened
      h += L`<details class="act-done" data-act="${act}" ${renderQuests.open.has(act) ? 'open' : ''}><summary>${name} <span class="quiet">· all ${qs.length} done</span></summary>${qs.map(row).join('')}${everything(act)}</details>`;
    } else {
      h += `<div class="act-header${act === currentAct ? ' now' : ''}">${name}${act === currentAct ? L(' · you are here') : ''}</div>` + qs.map(row).join('') + everything(act);
    }
  }
  box.innerHTML = h;
}
renderQuests.open = new Set();
renderQuests.all = new Set(); // the acts whose whole list is open, also after a restart
try { renderQuests.all = new Set(JSON.parse(localStorage.getItem('armory-quests-open') || '[]')); } catch { /* closed */ }
const rewardText = r => LS(G(r || ''));
let ALL_QUESTS = null; // loaded with the tab
async function loadAllQuests() {
  try { ALL_QUESTS = await api('/api/quests'); } catch { ALL_QUESTS = null; }
  if (S) renderQuests();
}
window.addEventListener('gamelanguage', () => { if (ALL_QUESTS) loadAllQuests(); });
$('#quests').addEventListener('toggle', e => {
  const d = e.target.closest('.act-done');
  if (d && e.target === d) d.open ? renderQuests.open.add(+d.dataset.act) : renderQuests.open.delete(+d.dataset.act);
  const all = e.target.closest('.act-all');
  if (all && all.open !== renderQuests.all.has(+all.dataset.all)) {
    all.open ? renderQuests.all.add(+all.dataset.all) : renderQuests.all.delete(+all.dataset.all);
    try { localStorage.setItem('armory-quests-open', JSON.stringify([...renderQuests.all])); } catch { /* only until the page is closed */ }
  }
}, true);
$('#quests').addEventListener('change', async e => {
  const cb = e.target;
  cb.blur();  // the list is not drawn again while something in it has the focus
  if (cb.dataset.side) {
    ALL_QUESTS.done = cb.checked ? [...ALL_QUESTS.done, cb.dataset.side] : ALL_QUESTS.done.filter(x => x !== cb.dataset.side);
    renderQuests();
    return saveChar({ side_quests: { [cb.dataset.side]: cb.checked } });
  }
  const id = cb.dataset.quest, q = S.char.quests.find(x => x.id === id);
  if (cb.checked && S.quest_choices[id] && !q.guide) {  // without a guide only you know what you took
    const key = await runDialog(L`<p>Which reward did you take?</p><div class="ask-options">${S.quest_choices[id].map(o => `<button class="button" value="${esc(o.key)}">${esc(rewardText(o.reward))}</button>`).join('')}</div>`, () => {});
    if (!key) { cb.checked = false; return; }
    return saveChar({ picks: { [id]: key } });
  }
  saveChar({ quests: { [id]: cb.checked } });
});
$('#quests').addEventListener('click', e => {
  const b = e.target.closest('[data-pick], [data-ask-reward]');
  if (!b) return;
  b.blur();
  if (b.dataset.pick) return saveChar({ picks: { [b.dataset.pick]: b.value } });
  const q = S.char.quests.find(x => x.id === b.dataset.askReward);
  showTab('advisor');
  $('#question').value = L`Which reward should I take for “${rewardText(q.name.split(' (')[0])}”: ${S.quest_choices[q.id].map(o => rewardText(o.reward)).join(' / ')}?`;
  $('#question').focus();
});

// ---------- Advisor: patch status ----------
function renderPatch() {
  const p = S.patch || {}, fresh = p.new || [];
  $('#patch-status').textContent = p.status || L('unknown');
  $('#patch-latest').textContent = p.latest || L('unknown');
  $('#patch-new').innerHTML = fresh.length
    ? L`<span class="note">New: ${fresh.map(n => esc(LS(n.name)) + (n.source === 'file' ? L(' (file)') : '')).join(', ')}</span>`
    : `<span class="quiet">${p.error ? esc(LS(p.error)) : L('Up to date') + (p.checked ? L` · checked at ${p.checked.slice(11, 16)}` : '')}</span>`;
  $('#patch-evaluate').hidden = !fresh.length;
  const sd = S.game_data || {};
  $('#advisor-new').textContent = fresh.length || sd.warnings ? '!' : '';
  $('#sd-status').textContent = sd.checked ? `${shortTime(sd.checked)}` : L('not loaded yet');
  $('#sd-info').innerHTML = sd.running ? L`<span class="thinking">Checking: ${esc(LS(sd.text || ''))}</span>`
    : sd.error ? `<span class="error">${esc(LS(sd.error))}</span>`
    : sd.warnings ? L`<span class="note">${sd.warnings} note${sd.warnings > 1 ? 's' : ''}, see below</span>`
    : sd.checked ? L('<span class="quiet">Up to date, no conflicts with the game</span>') : '';
  $('#sd-check').disabled = !!sd.running;
  if (renderPatch.wasRunning && !sd.running) { loadGameData(); loadDrops(); }
  renderPatch.wasRunning = !!sd.running;
}
// What the last check found: conflicts, affected items, fixed lists, changed values
async function loadGameData() {
  try { showGameData(await api('/api/game-data')); }
  catch (e) { $('#sd-list').innerHTML = L`<div class="error">Report not readable: ${esc(e.message)}</div>`; }
}
function showGameData(j) {
  const mods = s => range(String(s || '').split('; ').map(LS).join('; ')); // “…% increased Life (from item level 60)”
  const parts = [], row = (a, b) => `<div class="sd-item"><b>${esc(a)}</b> ${b}</div>`;
  if ((j.conflicts || []).length) parts.push(L('<h4>Conflict with the game</h4>') + j.conflicts.map(a => row(a.item, L`${esc(a.mod)}: in the game ${esc(range(a.game))}, in the data ${esc(range(LS(a.data)))}`)).join(''));
  if ((j.affected || []).length) parts.push(L('<h4>Your items with changed mods</h4>') + j.affected.map(a => row(`${LS(a.place)}: ${a.item}`, `${esc(a.mod)}: ${esc(mods(a.old))} → ${esc(a.new ? mods(a.new) : L('removed'))}`)).join(''));
  if ((j.facts || []).length) parts.push(L('<h4>Fixed lists of the app</h4>') + j.facts.map(f => row(`${f.ok ? '✓' : f.ok === false ? '⚠' : '?'} ${LS(f.topic)}`,
    f.ok ? L`<span class="quiet">matches ${esc(LS(f.source))}</span>` : f.points.map(p => esc(range(LS(p)))).join('; '))).join(''));
  for (const b of j.reports || []) {
    const header = `${shortTime(b.time)}`;
    const failed = Object.keys(b.error || {});
    parts.push(`<h4>${header} · ${b.first_time ? L`${b.pages} item types loaded for the first time` : L`${b.amount} change${b.amount === 1 ? '' : 's'}`}</h4>` +
      (failed.length ? L`<div class="note">Not readable, old data stays: ${esc(failed.join(', '))}</div>` : '') +
      b.changes.slice(0, 30).map(a => row(a.name, `${a.kind === 'changed' ? `${esc(mods(a.old))} → ${esc(mods(a.new))}` : `${LS(a.kind)}: ${esc(mods(a.new || a.old))}`} <span class="quiet">(${esc(a.pages.slice(0, 3).join(', ').replace(/_/g, ' '))}${a.pages.length > 3 ? ` +${a.pages.length - 3}` : ''})</span>`)).join('') +
      (b.amount > 30 ? L`<div class="quiet">and ${b.amount - 30} more</div>` : ''));
  }
  if (j.sample) parts.push(L`<div class="quiet">Check with your items: ${j.sample[0]} of ${j.sample[1]} mods match the game.</div>`);
  $('#sd-list').innerHTML = parts.join('') || L('<div class="quiet">Nothing checked yet.</div>');
}
$('#sd-check').addEventListener('click', async e => {
  e.target.disabled = true;
  try { await api('/api/game-data/check', {}); renderPatch.wasRunning = true; await poll(true); } catch (err) { showMessage(err.message); e.target.disabled = false; }
});
$('#patch-check').addEventListener('click', async e => {
  e.target.disabled = true;
  try { await api('/api/patch/check', {}); await poll(true); } catch (err) { showMessage(err.message); }
  e.target.disabled = false;
});
$('#patch-evaluate').addEventListener('click', async e => {
  const k = e.target;
  k.disabled = true; $('#patch-message').innerHTML = L('<span class="thinking">The AI is evaluating the patch notes, this can take a few minutes</span>');
  try {
    const r = await api('/api/ai/patch', {});
    $('#patch-message').innerHTML = L`<span class="note">Evaluated. New status: ${esc(r.status)}. The summary has been updated.</span>`;
    await loadAdvisor(); await poll(true);
    $('#patch-md').closest('details').open = true;
  } catch (err) { $('#patch-message').innerHTML = L`<span class="error">Error: ${esc(err.message)}</span>`; }
  k.disabled = false;
});

// ---------- Archive: history and files ----------
let archiveChoice = 'history';
async function loadArchive() {
  const j = await api('/api/archive');
  const button = n => `<button data-file="${esc(n)}" class="${archiveChoice === n ? 'active' : ''}">${esc(n.split('/').pop())}</button>`;
  const fresh = j.files.filter(n => !n.includes('/')), old = j.files.filter(n => n.includes('/'));
  $('#archive-list').innerHTML = L`<button data-file="history" class="${archiveChoice === 'history' ? 'active' : ''}">History</button>` +
    fresh.map(button).join('') +
    (old.length ? L`<details class="archive-old" ${old.includes(archiveChoice) ? 'open' : ''}><summary>Before the app (${old.length})</summary>${old.map(button).join('')}</details>` : '');
  showArchive(archiveChoice);
}
async function showArchive(name) {
  archiveChoice = name;
  $$('#archive-list button').forEach(b => b.classList.toggle('active', b.dataset.file === name));
  $('#archive-title').textContent = name === 'history' ? L('History') : name.split('/').pop().replace(/\.txt$/, '');
  if (name === 'history') {
    const v = (await api('/api/notes')).history || '';
    $('#archive-content').innerHTML = v.split('\n').filter(z => z.startsWith('- ')).map(z => {
      const m = z.match(/^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2})(?: \(App\))? (.*)$/);
      return m ? `<div class="history-row"><span class="when">${shortTime(m[1])}</span><span>${inline(esc(LS(m[2])))}</span></div>` : '';
    }).join('') || L('<div class="quiet">No history yet.</div>');
  } else {
    const j = await api('/api/archive/file?name=' + encodeURIComponent(name));
    $('#archive-content').innerHTML = `<pre>${esc((j.text || L('(empty)')).replace(/^(===== .*? · )(.+?)( =====)\r?$/gm, (_, a, b, c) => a + LS(b) + c))}</pre>`;
  }
}
$('#archive-list').addEventListener('click', e => { const b = e.target.closest('[data-file]'); if (b) showArchive(b.dataset.file); });

// ---------- Updating ----------
// Reloading the page would lose something: a dialog or the setup is open, the AI is answering or you are typing
const isBusy = () => !!document.querySelector('dialog[open], body.setup-open, .thinking') ||
  (/^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName) && !!document.activeElement.value);
async function poll(force) {
  try {
    const j = await api('/api/state');
    if (j.language && j.language !== window.LANGUAGE.key && !isBusy()) { location.reload(); return; } // changed in another window or in the game
    if (j.update?.version !== window.LANGUAGE.version && !document.querySelector('dialog[open]')) { location.reload(); return; } // another version of the app is running
    if (window.setupState) window.setupState(j);
    const txt = JSON.stringify(j);
    if (force || txt !== stateText) {
      stateText = txt; S = j;
      for (const k in S.slot_label) S.slot_label[k] = LS(S.slot_label[k]);
      renderHeader(); renderCharacter(); renderInventory(); renderBuild(); renderGuideGear(); renderStash(); renderGoals(); renderQuests(); renderPatch(); lootInfo(); renderUpdate(S.update);
    }
    if (j.drops_hash !== dropsHash) await loadDrops();
    if ($('#tab-campaign').classList.contains('active') && window.loadCampaign) {
      const kp = `${j.status.area}|${j.status.note?.id || ''}|${j.char.level}|${j.drops_hash}`;  // the next steps depend on gear, stash and kept items
      if (kp !== poll.campaign) { poll.campaign = kp; window.loadCampaign(); }
    }
    if (j.drops_hash !== poll.pob && $('#tab-character').classList.contains('active') && window.loadPobCalc) { poll.pob = j.drops_hash; window.loadPobCalc().catch(() => {}); }  // gear, level and passives count
    const sk = `${gameTexts}|${j.skills_status}|${j.status.gem_mode}|${j.status.gem_target?.id || ''}`;
    if (sk !== poll.skills && $('#tab-skills').classList.contains('active') && window.loadSkills) { poll.skills = sk; window.loadSkills(); }
  } catch (e) {
    $('#banner').textContent = L('No connection to the app. Is “PoE 2 Armory” still running?');
  }
}
Promise.all([loadJson('/static/layout/character.json'), loadJson('/static/layout/inventory.json'), loadJson('/static/layout/stash.json')])
  .then(([f, i, l]) => { FIELDS = f.fields; INVENTORY = i; LAYOUT = l; poll(true).then(() => renderCharacter(true)); });
setInterval(poll, 2000);
{
  const [first, sub] = location.hash.slice(1).split('/'), tab = OLD_TABS[first] || first;
  if (tab === 'setup') window.SETUP_START = +sub || 0;  // #setup/3 opens the setup at step 3
  if (sub) stashTab = sub;
  showTab(tab || 'character');
}

// Change of the design (theme.js): draw the parts again that are built differently in each design
window.addEventListener('designchange', () => { if (S) { renderCharacter(true); renderInventory(); } });
