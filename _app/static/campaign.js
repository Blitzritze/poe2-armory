'use strict';
// Campaign: where you are right now (game log), what is still to get here, the next passive point and search strings.

let CAMPAIGN = null, SEARCHES = [];

async function loadCampaign() {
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
  const questRow = q => `<div class="camp-quest"><b>${esc(LS(q.name.split(' (')[0]))}</b> <span class="quiet">${esc(q.area || '')}</span><div class="small">${esc(LS(q.reward || ''))}</div></div>`;
  $('#camp-now').innerHTML =
    L`<div class="camp-area"><div><div class="quiet small">Gebiet</div><div class="camp-large">${esc(area || (CAMPAIGN.log ? L('noch unbekannt') : L('Spiel-Log nicht gefunden')))}</div></div>` +
    L`<div><div class="quiet small">Akt</div><div class="camp-large">${act >= 7 ? L('Endgame') : act}</div></div>` +
    L`<div><div class="quiet small">Level</div><div class="camp-large">${esc(S.char.level)}</div></div></div>` +
    (here.length ? L`<h4>Hier noch zu holen</h4>${here.map(questRow).join('')}` : '') +
    L`<h4>${here.length ? L('Sonst noch offen') : L('Noch offen')} in Akt ${act} (${inAct.length})</h4>` + (inAct.map(questRow).join('') || L('<div class="quiet small">Nichts weiter.</div>')) +
    L`<h4>Nächster Passivpunkt</h4>` + (p
      ? `<div class="camp-point"><span class="tree-point ${esc(p.type)}"></span><div><b>${esc(p.name)}</b><div class="quiet small">${esc(p.value || '')}</div></div>` +
        L`<button class="button mini" id="camp-point" data-node="${esc(p.id)}" title="Im Spiel verteilt? Dann hier in den Ist-Baum eintragen">✓ genommen</button></div>`
      : L('<div class="quiet small">Kein Vorschlag (Ziel-Baum leer oder erreicht).</div>')) +
    L`<h4>Tode</h4><div class="small">${CAMPAIGN.deaths?.amount ? L`${CAMPAIGN.deaths.amount} insgesamt, zuletzt in <b>${esc(CAMPAIGN.deaths.last.area || '?')}</b> ` +
      L`(${shortTime(CAMPAIGN.deaths.last.time)}, Level ${esc(CAMPAIGN.deaths.last.level)}). Die KI sieht, wo du stirbst.` : L('Noch keine erfasst.')}</div>` +
    (h ? L`<div class="camp-note quiet small">Letzte Meldung (${esc(h.time.slice(11, 16))}): <b>${esc(LS(h.title))}</b> · ${esc(LS(h.text))}</div>` : '');
  renderSearches();
}

$('#camp-now').addEventListener('click', async e => {
  const b = e.target.closest('#camp-point');
  if (!b) return;
  b.disabled = true;
  try { await api('/api/tree/point', { nodes: b.dataset.node }); } catch (err) { alert(err.message); }
  loadCampaign();
});

// ---------- Search strings ----------
function renderSearches() {
  $('#search-list').innerHTML = SEARCHES.map(s => `<div class="search-entry"><div class="search-header"><b>${esc(LS(s.name))}</b>` +
    `<span class="search-source">${esc(LS(s.source))}</span></div>` +
    `<code class="search-string" title="${esc(s.string)}">${esc(s.string)}</code>` +
    (s.explanation ? `<div class="quiet small">${esc(LS(s.explanation))}</div>` : '') +
    L`<div class="button-group"><button class="button gold mini" data-search="copy" data-id="${s.id}">Kopieren</button>` +
    L`<button class="button mini" data-search="delete" data-id="${s.id}">Löschen</button>` +
    L`<span class="quiet small">${s.string.length} Zeichen</span></div></div>`).join('') || L('<div class="quiet small">Noch keine Such-Strings.</div>');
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
    b.textContent = ok ? L('Kopiert ✓') : L('Fehler');
    setTimeout(() => { b.textContent = L('Kopieren'); }, 1800);
    return;
  }
  if (b.dataset.search === 'delete' && confirm(L`„${s.name}“ löschen?`)) {
    SEARCHES = (await api('/api/searches', { action: 'delete', id: s.id })).strings; renderSearches();
  }
});
$('#search-ai').addEventListener('click', async e => {
  const wish = $('#search-wish').value.trim();
  if (!wish) return $('#search-wish').focus();
  e.target.disabled = true;
  $('#search-message').innerHTML = L('<span class="thinking">Die KI baut den Suchtext</span>');
  try {
    const r = await api('/api/ai/search', { extras: wish });
    SEARCHES = r.strings; $('#search-wish').value = '';
    $('#search-message').innerHTML = L`<span class="good">Neu: ${esc(r.new.name)}</span> <span class="quiet">(${r.length} Zeichen). Im Spiel testen: Leuchten die richtigen Items auf?</span>`;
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
