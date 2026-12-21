'use strict';
// Export codes of Path of Building 2: paste one, look at what is in it, take it over, undo. The same three steps as build-file.js.
//   await importPobCode()          true if something was taken over
//   await choosePobCode(true)      only step 1, for a character that does not exist yet
//   await takePobCode(code, r)     steps 2 and 3

// Step 1: the code, a link or a file. Returns {code, r} with the preview of the server, 'undo' or null
async function choosePobCode(fresh = false) {
  const { last, sites } = await loadJson('/api/pob-code');
  let found = null;
  const answer = await runDialog(L`<p>Read your character from Path of Building 2</p>
    <div class="quiet small ask-hint">Import your character there first: “Import/Export Build”, “Authorize with Path of Exile”, choose it, then click “Passive Tree and Jewels” and “Items and Skills”. After that “Generate” and “Copy”. No AI is needed.</div>
    <textarea class="pob-text" data-first rows="5" spellcheck="false" placeholder="Paste the export code here, or a link of ${sites.join(', ')}" aria-label="Export code"></textarea>
    <div class="small ask-name"></div>
    ${last && !fresh ? L`<div class="quiet small build-last">Last import: ${shortTime(last.time)} <button class="button mini" value="undo">Undo</button></div>` : ''}
    <div class="button-group"><button class="button gold" type="button" data-go>Continue</button>
    <button class="button" type="button" data-file title="The file of a build: Documents\\Path of Building (PoE2)\\Builds">Choose a file …</button><button class="button" value="">Cancel</button></div>
    <input type="file" accept=".xml,.txt" hidden>`, d => {
    d.classList.add('ask-pob');
    const text = d.querySelector('textarea'), file = d.querySelector('input[type="file"]'), go = d.querySelector('[data-go]'), message = d.querySelector('.ask-name');
    const check = () => { go.disabled = !text.value.trim(); };
    const read = async code => {
      go.disabled = true;
      message.innerHTML = L('<span class="thinking">Reading …</span>');
      try {
        const r = await api('/api/pob-code', { action: 'check', code });
        found = { code: r.code || code, r };  // for a link the server sends the code behind it
        if (d.open) d.close('code');
      } catch (e) { message.innerHTML = `<span class="error">${esc(e.message)}</span>`; check(); }
    };
    const take = async f => {
      if (!f) return;
      if (f.size > 16e6) { message.innerHTML = L('<span class="error">This build is too large.</span>'); return; }
      read(await f.text());
    };
    check();
    text.addEventListener('input', () => { message.textContent = ''; check(); });
    text.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); if (!go.disabled) go.click(); } });
    go.addEventListener('click', () => read(text.value));
    d.querySelector('[data-file]').addEventListener('click', () => file.click());
    file.addEventListener('change', () => { take(file.files[0]); file.value = ''; });
    d.addEventListener('dragover', e => e.preventDefault());
    d.addEventListener('drop', e => { if (e.dataTransfer.files.length) { e.preventDefault(); take(e.dataTransfer.files[0]); } });
  });
  return answer === 'undo' ? 'undo' : answer === 'code' ? found : null;
}

// Step 2: what is in it and what it replaces. Every part has its box
const pobState = (same, now) => same ? L('<span class="quiet">same as now</span>') : now ? L`<span class="warning">replaces ${esc(now)}${''}</span>` : L('<span class="good">new</span>');
const pobGem = s => `${esc(G(s.name))} <span class="quiet">${L`Level ${s.level}`}${s.supports.length ? `: ${s.supports.map(n => esc(G(n))).join(', ')}` : ''}</span>`;
function pobItem(x, chosen) {
  const box = `<input type="checkbox" data-slot="${x.slot}" ${chosen ? 'checked' : ''} ${x.problem || x.same ? 'disabled' : ''}>`;
  return `<div class="pob-row${x.problem || x.same ? ' off' : ''}"><label>${box} <span class="quiet small">${esc(LS(x.label))}</span> <b class="${rarityClass(x.item)}">${esc(G(x.title))}</b></label>
    <span class="small">${x.problem ? '' : pobState(x.same, x.now && G(x.now))}</span>
    ${x.item ? `<button class="button mini" type="button" data-show title="${L('Show content')}" aria-label="${L('Show content')}" aria-expanded="false">▾</button>` : ''}
    ${x.problem ? `<div class="error small">${esc(LS(x.problem))}</div>` : ''}
    ${x.unread.length ? `<div class="warning small">${L('The app cannot read these lines, the item would be without them:')} ${x.unread.map(z => `<span translate="no">${esc(z)}</span>`).join(' · ')}</div>` : ''}
    ${x.item ? `<div class="pob-item" hidden>${itemHtml(x.item)}</div>` : ''}</div>`;
}
function pobPart(part, chosen, title, content, more = '') {
  return `<div class="pob-row"><label><input type="checkbox" data-part="${part}" ${chosen ? 'checked' : ''} ${chosen === null ? 'disabled' : ''}> <b>${title}</b></label> <span class="small">${content}</span>${more}</div>`;
}
// What the player has to know or do. It must not get lost between the rest, so it has a symbol and the accent colour
const infoBox = list => (list.length ? `<div class="info-box">${list.map(x => `<span class="info-i" aria-hidden="true">i</span><div>${x}</div>`).join('')}</div>` : '');
const pobQuestHint = r => (r.open_quests.length ? [L`<b>These quests are not in the code.</b> Tick them off in the Campaign tab if you have done them: ${r.open_quests.map(n => esc(LS(G(n)))).join(' · ')}`] : []);
const pobTierHint = r => (r.items.some(x => !x.same && x.item?.rarity === 'Rare') ? [L('<b>The tiers of the modifiers on rare items are not in the code.</b> Copy an item in the game (Ctrl+Alt+C) if you need them.')] : []);

// The character panel only fits together with the gear it was calculated for
function pobValues(v, other) {
  const label = Object.fromEntries(SETUP_FIELDS), shown = x => (x == null || x === '' ? '–' : x) + '', pct = k => (k in ELEM ? '%' : '');
  const rows = v.rows.map(x => `<span class="pob-value">${label[x.key]} <b class="${x.now !== undefined && x.now !== null && x.now !== x.value ? 'warning' : ''}">${x.now != null && x.now !== x.value ? `${shown(x.now)} → ` : ''}${shown(x.value)}${pct(x.key)}</b></span>`);
  for (const [k, t] of [['armour', 'Armour'], ['evasion', 'Evasion']]) if (v[k] != null) rows.push(`<span class="pob-value">${panelWord(t)} <b>${v[k]}</b></span>`);
  const known = v.rows.some(x => x.now != null);
  return pobPart('values', v.problem ? null : !v.same && !other, L('Character panel'), v.problem ? '' : v.same ? L('<span class="quiet">same as now</span>') : known ? L('<span class="warning">changed</span>') : L('<span class="good">new</span>'),
    `<div class="small pob-values">${rows.join('')}</div>` + (v.problem ? `<div class="warning small">${esc(LS(v.problem))}</div>` : '') + '<div class="quiet small" data-needs></div>');
}
function pobQuests(list, other) {
  const fresh = list.filter(q => !q.same);
  return pobPart('quests', fresh.length > 0 && !other, L('Quest rewards'), fresh.length ? L`<span class="good">${fresh.length} new</span>` : L('<span class="quiet">same as now</span>'),
    fresh.length ? `<div class="small pob-gems">${fresh.map(q => `<div>${esc(LS(G(q.name.split(' (')[0])))} <span class="quiet">${esc(rewardText(q.reward))}</span></div>`).join('')}</div>` : '');
}
async function previewPobCode(code, r) {
  let parts = {}, wanted = null;  // wanted: whether the player wants the character panel, also while it is not possible
  const answer = await runDialog(L`<p>What do you want to take over?</p><div class="pob-sets small"></div><div class="pob-content"></div><div class="pob-hints"></div><div class="small ask-name"></div>
    <div class="button-group"><button class="button gold" data-first value="import">Take over</button><button class="button" value="">Cancel</button></div>`, d => {
    d.classList.add('ask-build', 'ask-pob');
    const content = d.querySelector('.pob-content'), sets = d.querySelector('.pob-sets'), go = d.querySelector('[value="import"]'), message = d.querySelector('.ask-name');
    const boxes = s => [...content.querySelectorAll(s)];
    const update = () => {
      const slots = boxes('[data-slot]:not(:disabled)'), all = content.querySelector('[data-all]'), values = content.querySelector('[data-part="values"]');
      if (values && !r.values.problem) {
        const open = r.items.filter(x => !x.same && !(x.problem ? x.now === x.title : slots.some(b => b.checked && b.dataset.slot === x.slot)));
        wanted ??= values.checked;
        values.disabled = open.length > 0; values.checked = wanted && !open.length;
        content.querySelector('[data-needs]').innerHTML = open.length ? L`Only possible together with the gear of the code: ${open.map(x => esc(LS(x.label))).join(', ')}` : '';
      }
      if (all) { all.checked = slots.some(b => b.checked); all.indeterminate = all.checked && slots.some(b => !b.checked); all.disabled = !slots.length; }
      parts = { slots: slots.filter(b => b.checked).map(b => b.dataset.slot), ...Object.fromEntries(boxes('[data-part]').map(b => [b.dataset.part, b.checked])) };
      go.disabled = !parts.slots.length && !boxes('[data-part]').some(b => b.checked);
    };
    const draw = () => {
      const set = (key, title) => r.sets[key].length < 2 ? '' : `<label>${title} <select data-set="${key}">${r.sets[key].map((x, i) =>
        `<option value="${esc(x.id)}" ${x.id === r.chosen[key] ? 'selected' : ''}>${esc(x.title) || i + 1}${x.active ? ` (${L('active')})` : ''}</option>`).join('')}</select></label>`;
      sets.innerHTML = set('item_set', L('Gear')) + set('skill_set', L('Skills')) + set('tree', L('Passive Tree'));
      const p = r.passives, w = r.who, gems = r.skills, changed = gems.some(s => !s.same) || r.weapon_supports.length > 0;
      const named = x => [x.class, x.ascendancy].filter(Boolean).map(n => esc(G(n))).join(' / ') + (x.level ? ` · ${L`Level ${x.level}`}` : '');
      const other = w && w.now.class && w.class && w.class !== w.now.class, newer = w && !other && (w.level > w.now.level || w.ascendancy && w.ascendancy !== w.now.ascendancy);
      wanted = null;
      d.querySelector('.pob-hints').innerHTML = infoBox([...pobQuestHint(r), ...pobTierHint(r)]);
      content.innerHTML = infoBox(r.infos.map(x => esc(LS(x)))) + (r.items.length ? `<div class="pob-row"><label><input type="checkbox" data-all> <b>${L('Gear')}</b></label></div>
          <div class="pob-items">${r.items.map(x => pobItem(x, !x.problem && !x.same && !x.unread.length)).join('')}</div>` : '') +
        (r.items.length && r.missing.length ? L`<div class="quiet small pob-note">Not in the code, stays as it is: ${r.missing.map(x => `${esc(LS(x.label))} (${esc(G(x.now))})`).join(', ')}</div>` : '') +
        (r.values ? pobValues(r.values, other) : '') + (r.quests.length ? pobQuests(r.quests, other) : '') +
        (gems.length || r.weapon_supports.length ? pobPart('skills', changed, L('Skills'), changed ? '' : L('<span class="quiet">same as now</span>'),
          `<div class="small pob-gems">${gems.map(s => `<div>${pobGem(s)} ${s.same ? L('<span class="quiet">same as now</span>') : s.now ? L('<span class="warning">changed</span>') : L('<span class="good">new</span>')}</div>`).join('')}` +
          (r.weapon_supports.length ? `<div>${esc(LS('Weapon'))}<span class="quiet">: ${r.weapon_supports.map(n => esc(G(n))).join(', ')}</span></div>` : '') + '</div>' +
          (r.missing_skills.length ? L`<div class="quiet small pob-note">Not in the code, stays as it is: ${r.missing_skills.map(n => esc(G(n))).join(', ')}</div>` : '')) : '') +
        (p ? pobPart('passives', !p.same && !other, L('Passive Tree'), `${L`${p.amount} points`} · ${pobState(p.same, p.now ? L`${p.now} points` : '')}`) : '') +
        (w ? pobPart('who', newer, L('Level and class'), `${named(w)} · ${named(w) === named(w.now) ? L('<span class="quiet">same as now</span>') : L`now ${named(w.now)}`}`) : '');
      update();
    };
    draw();
    content.addEventListener('change', e => {
      if (e.target.dataset.part === 'values') wanted = e.target.checked;
      if ('all' in e.target.dataset) boxes('[data-slot]:not(:disabled)').forEach(b => { b.checked = e.target.checked; });
      update();
    });
    content.addEventListener('click', e => {
      const b = e.target.closest('[data-show]'), item = b?.closest('.pob-row').querySelector('.pob-item');
      if (item) { item.hidden = !item.hidden; b.setAttribute('aria-expanded', !item.hidden); b.textContent = item.hidden ? '▾' : '▴'; }
    });
    sets.addEventListener('change', async e => {
      const wanted = { ...r.chosen, [e.target.dataset.set]: e.target.value };
      go.disabled = true; message.textContent = '';
      sets.querySelectorAll('select').forEach(s => { s.disabled = true; });
      try { r = await api('/api/pob-code', { action: 'check', code, ...wanted }); } catch (err) { message.innerHTML = `<span class="error">${esc(err.message)}</span>`; }
      draw();  // after an error the set from before is shown and chosen again
    });
  });
  return answer === 'import' ? { ...r.chosen, parts, hints: pobQuestHint(r) } : null;  // exactly what was shown
}

async function undoPobCode() {
  const r = await api('/api/pob-code', { action: 'undo' });
  refreshGuide();
  await showMessage(L('The last import is undone.') + (r.kept.length ? ' ' + L`Kept, because you have changed it since then: ${r.kept.map(x => G(LS(x))).join(', ')}` : ''));
}
async function importPobCode() {
  try {
    const found = await choosePobCode();
    if (found === 'undo') { await undoPobCode(); return true; }
    return !!found && await takePobCode(found.code, found.r);
  } catch (e) { showMessage(e.message); return false; }
}
async function takePobCode(code, r) {
  const { hints, ...chosen } = await previewPobCode(code, r) || {};
  if (!chosen.parts) return false;
  await api('/api/pob-code', { action: 'import', code, ...chosen });
  refreshGuide();
  const answer = await runDialog(L`<p>Taken over from Path of Building 2. The replaced items are in the archive.</p>${infoBox(hints)}
    <div class="button-group"><button class="button gold" data-first value="ok">OK</button><button class="button" value="undo">Undo</button></div>`);
  if (answer === 'undo') await undoPobCode();
  return true;
}
document.addEventListener('click', e => { if (e.target.closest('[data-pob-code]')) importPobCode(); });
