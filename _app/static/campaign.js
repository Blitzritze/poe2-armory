'use strict';
// Campaign: where you are right now (game log), what is still to get here, the next passive point and search strings.

let CAMPAIGN = null, SEARCHES = [];

async function loadCampaign() {
  if (!ALL_QUESTS) loadAllQuests();
  try {
    [CAMPAIGN, SEARCHES] = await Promise.all([api('/api/campaign'), api('/api/searches').then(j => j.strings)]);
    renderCampaign();
  } catch (e) { $('#camp-now').innerHTML = `<div class="error">${esc(e.message)}</div>`; }
}
window.loadCampaign = loadCampaign;

function renderCampaign() {
  if (!CAMPAIGN || !S) return;
  const area = CAMPAIGN.area || S.game?.place, act = S.calculated.act;
  const quests = S.char.quests || [];
  const here = quests.filter(q => area && q.area === area && !q.done);
  const inAct = quests.filter(q => q.act === act && !q.done && !here.includes(q));
  const p = CAMPAIGN.next_point, h = CAMPAIGN.note;
  const questRow = q => `<div class="camp-quest"><b>${esc(LS(G(q.name.split(' (')[0])))}</b> <span class="quiet">${esc(G(q.area || ''))}</span><div class="small">${S.quest_choices[q.id] && q.guide ? '★ ' : ''}${esc(S.quest_choices[q.id] && !q.guide ? S.quest_choices[q.id].map(o => rewardText(o.reward)).join(' / ') : rewardText(q.reward))}</div></div>`;
  $('#camp-now').innerHTML =
    L`<div class="camp-area"><div><div class="quiet small">Area</div><div class="camp-large">${esc(G(area || '') || (CAMPAIGN.log ? L('still unknown') : L('Game log not found')))}</div></div>` +
    L`<div><div class="quiet small">Act</div><div class="camp-large">${act >= 7 ? L('Endgame') : act}</div></div>` +
    L`<div><div class="quiet small">Level</div><div class="camp-large">${esc(S.char.level)}</div></div></div>` +
    stepsHtml(CAMPAIGN.steps || [], CAMPAIGN.later || 0) +
    (here.length ? L`<h4>Still to get here</h4>${here.map(questRow).join('')}` : '') +
    L`<h4>${here.length ? L('Also open') : L('Still open')} in Act ${act} (${inAct.length})</h4>` + (inAct.map(questRow).join('') || L('<div class="quiet small">Nothing else.</div>')) +
    L`<h4>Next passive point</h4>` + (p
      ? `<div class="camp-point"><span class="tree-point ${esc(p.type)}"></span><div><b>${esc(p.shown[0])}</b><div class="quiet small">${esc(p.shown[1])}</div></div>` +
        L`<button class="button mini" id="camp-point" data-node="${esc(p.id)}" title="Allocated in the game? Then add it to the current tree here">✓ taken</button></div>`
      : L('<div class="quiet small">No suggestion (target tree empty or reached).</div>')) +
    L`<h4>Deaths</h4><div class="small">${CAMPAIGN.deaths?.amount ? L`${CAMPAIGN.deaths.amount} in total, last in <b>${esc(G(CAMPAIGN.deaths.last.area || '?'))}</b> ` +
      L`(${shortTime(CAMPAIGN.deaths.last.time)}, level ${esc(CAMPAIGN.deaths.last.level)}). The AI sees where you die.` : L('None recorded yet.')}</div>` +
    (h ? L`<div class="camp-note quiet small">Last notification (${esc(h.time.slice(11, 16))}): <b>${esc(LS(h.title))}</b> · ${esc(LS(h.text))}</div>` : '');
  renderSearches();
}

// What to do next: found by fixed rules of the app (next_steps.py), no AI
function stepsHtml(steps, later) {
  const again = later ? L`<button class="button mini" data-step-all>Show ${later} again</button>` : '';
  return L`<h4>What to do next</h4>${steps.length ? `<ol class="steps">${steps.map(s => `<li><div><b>${esc(namesOfGame(LS(s.title)))}${s.reward ? ': ' + esc(s.reward.split(' / ').map(rewardText).join(' / ')) : ''}</b><div class="quiet small">${esc(namesOfGame(LS(s.reason)))}</div></div>` +
    `<span class="button-group">${s.tab && s.tab !== 'campaign' ? `<button class="button mini" data-step-tab="${esc(s.tab)}">${L('Show')}</button>` : ''}` +
    L`<button class="button mini" data-step-later="${esc(s.id)}" title="Comes back after two level-ups or in the next act">Later</button></span></li>`).join('')}</ol>${again}`
    : L('<div class="quiet small">Nothing urgent. Your gear fits your level.</div>') + again}`;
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

// ---------- Search strings ----------
function renderSearches() {
  $('#search-list').innerHTML = SEARCHES.map(s => `<div class="search-entry"><div class="search-header"><b>${esc(LS(s.name))}</b>` +
    `<span class="search-source">${esc(LS(s.source))}</span></div>` +
    `<code class="search-string" title="${esc(s.string)}">${esc(s.string)}</code>` +
    (s.explanation ? `<div class="quiet small">${esc(LS(s.explanation))}</div>` : '') +
    ((s.game || 'en') === gameLanguage ? '' : L`<div class="note">Your game runs in another language now, there this search finds nothing. <button class="button mini" data-search="change" data-id="${s.id}">Adapt</button> <button class="button mini" data-search="adapt" data-id="${s.id}">Adapt with AI</button></div>`) +
    L`<div class="button-group"><button class="button gold mini" data-search="copy" data-id="${s.id}">Copy</button>` +
    L`<button class="button mini" data-search="change" data-id="${s.id}" title="Go on with it by clicking">Change</button>` +
    L`<button class="button mini" data-search="delete" data-id="${s.id}">Delete</button>` +
    L`<span class="quiet small">${s.string.length} characters</span></div></div>`).join('') || L('<div class="quiet small">No search strings yet.</div>');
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
  if (b.dataset.search === 'copy') {
    const ok = await copyText(s.string);
    b.textContent = ok ? L('Copied ✓') : L('Error');
    setTimeout(() => { b.textContent = L('Copy'); }, 1800);
    return;
  }
  if (b.dataset.search === 'change') return readSearch(s.string, { game: 'en', ...s });
  if (b.dataset.search === 'adapt') {
    b.disabled = true; b.textContent = L('The AI is building the search string');
    try { SEARCHES = (await api('/api/ai/search', { adapt: s.id })).strings; } catch (err) { showMessage(err.message); }
    return renderSearches();
  }
  if (b.dataset.search === 'delete' && await askYesNo(L`Delete “${s.name}”?`, L('Delete'))) {
    SEARCHES = (await api('/api/searches', { action: 'delete', id: s.id })).strings; renderSearches();
  }
});
$('#search-ai').addEventListener('click', async e => {
  const wish = $('#search-wish').value.trim();
  if (!wish) return $('#search-wish').focus();
  e.target.disabled = true;
  $('#search-message').innerHTML = L('<span class="thinking">The AI is building the search string</span>');
  try {
    const r = await api('/api/ai/search', { extras: wish });
    SEARCHES = r.strings; $('#search-wish').value = '';
    $('#search-message').innerHTML = L`<span class="good">New: ${esc(r.new.name)}</span> <span class="quiet">(${r.length} characters). Test it in the game: do the right items light up?</span>`;
    renderSearches();
  } catch (err) { $('#search-message').innerHTML = `<span class="error">${esc(err.message)}</span>`; }
  e.target.disabled = false;
});
$('#search-wish').addEventListener('keydown', e => { if (e.key === 'Enter') $('#search-ai').click(); });
$('#search-add').addEventListener('click', async () => {
  const string = $('#search-string').value.trim();
  if (!string) return;
  SEARCHES = (await api('/api/searches', { action: 'new', name: $('#search-name').value.trim(), string })).strings;
  $('#search-name').value = ''; $('#search-string').value = ''; renderSearches();
});

if ($('#tab-campaign').classList.contains('active')) loadCampaign();
