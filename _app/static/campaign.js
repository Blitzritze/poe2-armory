'use strict';
// Campaign: where you are right now (game log), what is still to get here, the next passive point and search strings.

let CAMPAIGN = null, SEARCHES = [];

async function loadCampaign() {
  if (!ALL_QUESTS) loadAllQuests();
  try {
    await Promise.all([newest(loadCampaign, api('/api/campaign'), j => { CAMPAIGN = j; }), newest(keepSearches, api('/api/searches'), j => { SEARCHES = j.strings; })]);
    renderCampaign();
  } catch (e) { $('#camp-now').innerHTML = `<div class="error">${esc(e.message)}</div>`; }
}
window.loadCampaign = loadCampaign;
const keepSearches = answer => justSaved(keepSearches, answer, j => { SEARCHES = j.strings; }, loadCampaign);  // the list after a click

function renderCampaign() {
  if (!CAMPAIGN || !S) return;
  const area = CAMPAIGN.area || S.game?.place, act = S.calculated.act;
  const quests = S.char.quests || [];
  const here = quests.filter(q => area && q.area === area && !q.done);
  const p = CAMPAIGN.next_point, h = CAMPAIGN.note;
  const deaths = CAMPAIGN.deaths, fact = (label, value) => `<div><div class="quiet small">${label}</div><b>${value}</b></div>`;
  $('#camp-head').innerHTML = fact(L('You are here'), esc(G(area || '') || (CAMPAIGN.log ? L('still unknown') : L('Game log not found')))) + fact(L('Act'), act >= 7 ? L('Endgame') : act) + fact(esc(gameWord('Level')), esc(S.char.level)) +
    (here.length ? `<div class="camp-here">${fact(L('Still to get here'), here.map(q => `${esc(LS(G(q.name.split(' (')[0])))} <span class="quiet">${esc(S.quest_choices[q.id] && !q.guide ? L('choose one') : rewardText(q.reward))}</span>`).join('<br>'))}</div>` : '') +
    `<div class="camp-deaths small quiet">${deaths?.amount ? L`Deaths: ${deaths.amount}, last in ${esc(G(deaths.last.area || '?'))} (${shortTime(deaths.last.time)}, level ${esc(deaths.last.level)})` : ''}</div>`;
  $('#camp-now').innerHTML = stepsHtml(CAMPAIGN.steps || [], CAMPAIGN.later || 0, p) +
    (h ? L`<div class="camp-note quiet small">Last notification (${esc(h.time.slice(11, 16))}): <b>${esc(LS(h.title))}</b> · ${esc(LS(h.text))}</div>` : '');
  renderSearches();
  window.loadDeath?.();
}

// What to do next: found by fixed rules of the app (next_steps.py), no AI. The next passive point is the last step
function stepsHtml(steps, later, point) {
  const row = (title, why, buttons) => `<li><div><b>${title}</b><div class="quiet small">${why}</div></div><span class="button-group">${buttons}</span></li>`;
  const rows = steps.map(s => row(esc(namesOfGame(LS(s.title))) + (s.reward ? ': ' + esc(s.reward.split(' / ').map(rewardText).join(' / ')) : ''), esc(namesOfGame(LS(s.reason))),
    `${s.tab && s.tab !== 'campaign' ? `<button class="button mini" data-step-tab="${esc(s.tab)}">${L('Show')}</button>` : ''}` + L`<button class="button mini" data-step-later="${esc(s.id)}" title="Comes back after two level-ups or in the next act">Later</button>`));
  if (point) rows.push(row(L`Next passive point: ${esc(point.shown[0])}`, esc(point.shown[1]), L`<button class="button mini" id="camp-point" data-node="${esc(point.id)}" title="Allocated in the game? Then add it to the current tree here">✓ taken</button>`));
  return (steps.length ? '' : L('<div class="quiet small">Nothing urgent. Your gear fits your level.</div>')) + (rows.length ? `<ol class="steps">${rows.join('')}</ol>` : '') + (later ? L`<button class="button mini" data-step-all>Show ${later} again</button>` : '');
}
$('#camp-now').addEventListener('click', async e => {
  const b = e.target.closest('[data-step-tab], [data-step-later], [data-step-all]');
  if (!b) return;
  if (b.dataset.stepTab) return showTab(b.dataset.stepTab);
  b.disabled = true;
  try { await api('/api/steps', b.dataset.stepLater ? { later: b.dataset.stepLater } : { all: true }); } catch (err) { showMessage(err.message); }
  loadCampaign();
});
$('#camp-now').addEventListener('click', async e => {
  const b = e.target.closest('#camp-point');
  if (!b) return;
  b.disabled = true;
  try { await api('/api/tree/point', { nodes: b.dataset.node }); } catch (err) { showMessage(err.message); }
  loadCampaign();
});

// ---------- Quest rewards ----------
function renderQuestLog() {
  const q = S.char.quest_question, box = $('#quest-log');
  box.innerHTML = (q ? L`<div class="tree-question"><b>From which quest did you get ${q.points} passive points?</b><span class="button-group">${q.ids.map(id => S.char.quests.find(x => x.id === id)).filter(Boolean)
    .map(x => `<button class="button small" data-quest-answer="${esc(x.id)}">${esc(LS(G(x.name.split(' (')[0])))}</button>`).join('')}<button class="button small" data-quest-answer="">None of them</button></span></div>` : '') +
    '';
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
    // Also if you have only ticked it off and your guide does not name the reward. That question is not part of the tick, a click on it would take the tick away
    const open = !(q.done && q.pick) && S.quest_choices[q.id];
    return `<label class="${here ? 'quest-here' : ''}"><input type="checkbox" data-quest="${esc(q.id)}" ${q.done ? 'checked' : ''}>` +
      `<i class="quest-image">${image ? iconImg([image]) : ''}</i><span class="${q.done && !open ? 'done' : ''}">` +
      `${esc(LS(G(q.name.split(' (')[0])))} <span class="quiet">${esc(G(q.area || ''))}</span>${open && q.done ? '' : ` · ${open ? L('choose one:') : `<b>${esc(rewardText(q.reward))}</b>`}`}</span></label>` +
      (open ? `<div class="quest-options">${q.done ? `<span>${L('Which reward did you take?')}</span>` : ''}${open.map(o => `<button type="button" class="quest-option${o.key === q.guide ? ' guide' : ''}" data-pick="${esc(q.id)}" value="${esc(o.key)}" ` +
        `title="${o.key === q.guide ? L('Your guide takes this. Click it when you have taken it.') : L('Click it when you have taken it.')}">${o.key === q.guide ? '★ ' : ''}${esc(rewardText(o.reward))}</button>`).join('')}` +
        (q.guide || q.done ? '' : L`<span class="quiet small">Your guide does not say which one.</span> <button type="button" class="button mini" data-ai data-ask-reward="${esc(q.id)}">Ask AI</button>`) + '</div>' : '');
  };
  // Every quest of the act, also those without a permanent reward. Those that are listed above share their tick
  const everything = act => {
    const list = (ALL_QUESTS?.list || []).filter(q => q.act === act);
    if (!list.length) return '';
    const own = new Map((S.char.quests || []).map(q => [q.id, q.done])), done = q => (own.has(q.reward_id) ? own.get(q.reward_id) : ALL_QUESTS.done.includes(q.id));
    return `<details class="act-all" data-all="${act}" ${renderQuests.all.has(act) ? 'open' : ''}><summary>${L`All quests (${list.filter(done).length} of ${list.length})`}</summary>` +
      (ALL_QUESTS.failed ? `<div class="note small" title="${esc(L`The app tries again every six hours and at the start. Last attempt ${shortTime(ALL_QUESTS.failed.time)}: ${LS(ALL_QUESTS.failed.error)}`)}">${L`poe2db.tw could not be read. The app uses the last loaded data from ${shortTime(ALL_QUESTS.from)}.`}</div>` : '') +
      list.map(q => `<label><input type="checkbox" ${own.has(q.reward_id) ? `data-quest="${esc(q.reward_id)}"` : `data-side="${esc(q.id)}"`} ${done(q) ? 'checked' : ''}><span class="${done(q) ? 'done' : ''}">` +
        `<b>${esc(q.name)}</b> <span class="quest-kind">${q.kind === 'main' ? L('Main quest') : L('Side quest')}</span>` +
        (q.rewards.length ? ` ${q.rewards.map(g => g.map(x => (x.guide ? '★ ' : '') + esc(x.name)).join(' / ')).join(' · ')}` : '') +
        (q.text ? `<div class="quiet small">${esc(q.text)}</div>` : '') + '</span></label>').join('') + '</details>';
  };
  // One line for each act, only yours is open. What you open or close yourself stays that way until the next act
  box.innerHTML = [...byAct].map(([act, qs]) => {
    const n = qs.filter(q => q.done).length, mine = act === currentAct, key = `${currentAct}:${act}`, open = renderQuests.open.get(key) ?? mine;
    const count = n === qs.length ? `<span class="good">✓ ${L('all done')}</span>` : act > currentAct && !n ? L`${qs.length} rewards` : `<span class="${act < currentAct ? 'left-behind' : ''}">${L`${n} of ${qs.length} done`}</span>`;
    return `<details class="act-part${mine ? ' now' : ''}" data-act="${key}" ${open ? 'open' : ''}><summary><span class="fold-arrow" aria-hidden="true">▸</span><span>${actName(act)}${mine ? L(' · you are here') : ''}</span><span class="act-count small quiet">${count}</span></summary>` +
      `<div class="quests">${qs.map(row).join('')}${everything(act)}</div></details>`;
  }).join('');
}
renderQuests.open = new Map();
renderQuests.all = new Set(); // the acts whose whole list is open, also after a restart
try { renderQuests.all = new Set(JSON.parse(localStorage.getItem('armory-quests-open') || '[]')); } catch { /* closed */ }
// a quest can give several, and some have no text in the game
const rewardText = r => G(r || '').split(', ').map(LS).join(', ');
let ALL_QUESTS = null; // loaded with the tab
async function loadAllQuests(again) {
  if (loadAllQuests.waits && !again) return;  // the first time it comes from the internet, that can take a while
  const mine = loadAllQuests.waits = {}, all = await api('/api/quests').catch(() => null);
  if (loadAllQuests.waits !== mine) return;  // the game runs in another language, so it was asked for again meanwhile
  loadAllQuests.waits = null; ALL_QUESTS = all;
  if (S) renderQuests();
  if (all?.renewing) setTimeout(() => { if (ALL_QUESTS === all) loadAllQuests(); }, 5000);  // what is there is shown at once, the new list follows
}
window.addEventListener('gamelanguage', () => { if (ALL_QUESTS || loadAllQuests.waits) loadAllQuests(true); });
$('#quests').addEventListener('toggle', e => {
  const d = e.target.closest('.act-part');
  if (d && e.target === d) renderQuests.open.set(d.dataset.act, d.open);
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
    const id = cb.dataset.side, done = cb.checked, tick = on => { ALL_QUESTS.done = on ? [...ALL_QUESTS.done, id] : ALL_QUESTS.done.filter(x => x !== id); renderQuests(); };
    tick(done);
    if (!await saveChar({ side_quests: { [id]: done } })) tick(!done);  // a tick that could not be saved goes away again
    return;
  }
  const id = cb.dataset.quest, q = S.char.quests.find(x => x.id === id), save = async d => { if (!await saveChar(d)) renderQuests(); };  // the same here
  if (cb.checked && S.quest_choices[id] && !q.guide) {  // without a guide only you know what you took
    const key = await runDialog(L`<p>Which reward did you take?</p><div class="ask-options">${S.quest_choices[id].map(o => `<button class="button" value="${esc(o.key)}">${esc(rewardText(o.reward))}</button>`).join('')}</div>`, () => {});
    if (!key) { cb.checked = false; return; }
    return save({ picks: { [id]: key } });
  }
  save({ quests: { [id]: cb.checked } });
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

// ---------- Search strings ----------
const SEARCH_LIMIT = 250; // characters in the search field of the game, as in search_builder.py
// Only the names the app itself has given are translated. A search you have called “Life” stays “Life”
function searchName(s) {
  const shown = LS(s.name);
  return ['Vendor: gear for the build (from the guide)', 'Own search'].some(x => LS(x) === shown) ? shown : s.name;
}
function renderSearches() {
  $('#search-list').innerHTML = SEARCHES.map(s => `<details class="search-entry" ${stayOpen(`search-${s.id}`)}><summary><span class="search-what"><b>${esc(searchName(s))}</b>${s.explanation ? `<span class="quiet small">${esc(LS(s.explanation))}</span>` : ''}</span>` +
    `<button class="button gold small" data-search="copy" data-id="${s.id}">${L('Copy')}</button><span class="fold-arrow" aria-hidden="true">▸</span></summary>` +
    `<code class="search-string">${esc(s.string)}</code>${s.explanation ? `<div class="quiet small">${esc(LS(s.explanation))}</div>` : ''}` +
    L`<div class="button-group"><button class="button mini" data-search="change" data-id="${s.id}" title="Go on with it by clicking">Change</button>` +
    L`<button class="button mini" data-search="delete" data-id="${s.id}">Delete</button>` +
    L`<span class="quiet small">${s.string.length} characters</span> <span class="search-source">${esc(LS(s.source))}</span></div></details>` +
    (s.string.length > SEARCH_LIMIT ? L`<div class="note">${s.string.length} of ${SEARCH_LIMIT} characters${L('. That is too long for the search field. Leave something out or split it into two searches.')}</div>` : '') +
    ((s.game || 'en') === gameLanguage ? '' : L`<div class="note">Your game runs in another language now, there this search finds nothing. <button class="button mini" data-search="change" data-id="${s.id}">Adapt</button> <button class="button mini" data-ai data-search="adapt" data-id="${s.id}">Adapt with AI</button></div>`)).join('') || L('<div class="quiet small">No search strings yet.</div>');
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* fallback below */ }
  const t = Object.assign(document.createElement('textarea'), { value: text });
  document.body.append(t); t.select();
  const ok = document.execCommand('copy'); t.remove();
  return ok;
}
$('#search-list').addEventListener('click', async e => {
  const b = e.target.closest('[data-search]');
  const s = b && SEARCHES.find(x => x.id === b.dataset.id);
  if (!s) return;
  e.preventDefault();  // the button is inside of the line that opens the search
  if (b.dataset.search === 'copy') {
    const ok = await copyText(s.string);
    b.textContent = ok ? L('Copied ✓') : L('Error');
    setTimeout(() => { b.textContent = L('Copy'); }, 1800);
    return;
  }
  if (b.dataset.search === 'change') return readSearch(s.string, { game: 'en', ...s });
  if (b.dataset.search === 'adapt') {
    if (!await aiReady()) return;
    b.disabled = true; b.textContent = L('The AI is building the search string');
    try { await keepSearches(api('/api/ai/search', { adapt: s.id }, b)); } catch (err) { if (!err.shown) showMessage(err.message); }
    return renderSearches();
  }
  if (b.dataset.search === 'delete' && await askYesNo(L`Delete “${searchName(s)}”?`, L('Delete'))) {
    try { await keepSearches(api('/api/searches', { action: 'delete', id: s.id })); } catch (err) { showMessage(err.message); }
    renderSearches();
  }
});
$('#search-ai').addEventListener('click', async e => {
  const wish = $('#search-wish').value.trim();
  if (!wish) return $('#search-wish').focus();
  if (!await aiReady()) return;
  e.target.disabled = true;
  $('#search-message').innerHTML = L('<span class="thinking">The AI is building the search string</span>');
  try {
    const r = await keepSearches(api('/api/ai/search', { extras: wish }, $('#search-message')));
    $('#search-wish').value = '';
    $('#search-message').innerHTML = L`<span class="good">New: ${esc(r.new.name)}</span> <span class="quiet">(${r.length} characters). Test it in the game: do the right items light up?</span>`;
    renderSearches();
  } catch (err) { $('#search-message').innerHTML = `<span class="error">${esc(err.message)}</span>`; }
  e.target.disabled = false;
});
$('#search-wish').addEventListener('keydown', e => { if (e.key === 'Enter') $('#search-ai').click(); });
$('#search-add').addEventListener('click', async () => {
  const string = $('#search-string').value.trim();
  if (!string) return $('#search-string').focus();
  try { await keepSearches(api('/api/searches', { action: 'new', name: $('#search-name').value.trim(), string })); } catch (err) { return showMessage(err.message); }
  $('#search-name').value = ''; $('#search-string').value = ''; renderSearches();
});
$('#search-extra').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.isComposing && ['search-name', 'search-string'].includes(e.target.id)) $('#search-add').click();
});

if ($('#tab-campaign').classList.contains('active')) loadCampaign();
