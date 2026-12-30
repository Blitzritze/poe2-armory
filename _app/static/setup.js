'use strict';
// Setup (first start or new character) and choice of the character in the header.
// Only the character is required. Everything else makes the comparison and the answers of the AI better: quests, tree, maps and search strings work without it.
// Without an AI, the other steps do not mention what needs one (noAi). An export code of Path of Building 2 fills in most of them. Quests come before the character panel: the app takes their rewards off its values.

const SETUP = { st: null, classes: [], step: 0, new: false, pob: null, profileStart: null, profileList: '', found: [], autoShown: false, running: false, deleting: false, ai: '' };
const SETUP_STEPS = ['welcome', 'pob', 'character', 'ai', 'build', 'gear', 'quests', 'character_panel', 'tree', 'skills', 'stash', 'finished'];
const SETUP_TITLES = { welcome: L('Overview'), pob: 'Path of Building 2', character: L('Character'), ai: L('AI'), build: L('Build'), gear: L('Gear'), character_panel: L('Character panel'),
  quests: L('Quest rewards'), tree: L('Passive Tree'), skills: L('Skills'), stash: L('Stash'), finished: L('Done', 'last step') };
const SETUP_DURATION = { character: L('1 minute'), ai: L('2 minutes'), build: L('2 minutes, plus about 1 minute for the AI'), gear: L('2 minutes'), character_panel: L('1 minute') };
const SETUP_ADVICE = { pob: L('Strongly recommended'), ai: L('Recommended') }; // the rest is optional
const noAi = () => !!S?.ai?.off;
const SET_SLOTS = ['weapon2', 'offhand2', 'weapon3', 'offhand3']; // the other weapon sets
const SETUP_SLOTS = ['weapon', 'offhand', 'helmet', 'body', 'gloves', 'boots', 'belt', 'amulet', 'ring1', 'ring2', 'flask1', 'flask2'];
const SETUP_FIELDS = [['level', L('Level')], ['str', L('Strength')], ['dex', L('Dexterity')], ['int', L('Intelligence')], ['life', L('Life')], ['es', panelWord('Energy Shield')],
  ['mana', panelWord('Mana')], ['spirit', panelWord('Spirit')], ['fire', L('Fire res')], ['cold', L('Cold res')], ['lightning', L('Lightning res')], ['chaos', L('Chaos res')]];

const SETUP_SHOWN = 5;  // of what the AI is not sure about, the rest opens with a click
const setupUnsure = texts => `<ul class="setup-unsure">${texts.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
const SETUP_FOCUS = { spells: L('Spells'), attacks: L('Attacks'), minions: L('Minions'), totems: L('Totems'), crit: L('Crits'), physical: L('Physical'), fire: L('Fire'),
  cold: L('Cold'), lightning: L('Lightning'), chaos: L('Chaos'), ailments: L('Ailments'), dot: L('Damage over time'), curses: L('Curses') };
const setupAdvice = id => SETUP_ADVICE[id] ? ` <span class="setup-advice${id === 'pob' ? ' strong' : ''}">${SETUP_ADVICE[id]}</span>` : '';
const setupStep = id => SETUP.st?.steps.find(s => s.id === id);
const setupNext = () => SETUP_STEPS.findIndex(id => { const s = setupStep(id); return s && !s.done && !s.skipped; });  // the first one that is still open, or -1
const setupDone = id => !SETUP.new && !!setupStep(id)?.done;
const setupMark = id => {
  const s = setupStep(id);
  if (id === 'pob' && SETUP.st?.pob && !SETUP.new) return '<span class="setup-m ok">✓</span>';
  if (!s || SETUP.new) return '<span class="setup-m">○</span>';
  return s.done ? '<span class="setup-m ok">✓</span>' : s.required ? '<span class="setup-m required">●</span>' : '<span class="setup-m">○</span>';
};

// ---------- Header: choice of the character, setup button, recognising a change of the profile ----------
window.setupState = j => {
  if (SETUP.profileStart && j.profile !== SETUP.profileStart) { // another profile (here, in the overlay or via the game log)
    TREE.unsaved.clear(); // clicks in the tree of the character before, they must not go into this one
    if (!SETUP.deleting) location.reload(); // after deleting only when the message has been read
    return;
  }
  SETUP.profileStart = SETUP.profileStart || j.profile;
  const ai = JSON.stringify([j.ai.missing, j.ai.name, j.ai.declined]); // installed, signed in or chosen while its step is open
  if (SETUP.ai && SETUP.ai !== ai && !$('#setup').hidden && SETUP_STEPS[SETUP.step] === 'ai') loadSetup().then(renderSetup).catch(() => {});
  SETUP.ai = ai;
  const list = JSON.stringify(j.profiles);
  if (list !== SETUP.profileList || JSON.stringify(j.found) !== JSON.stringify(SETUP.found)) {
    SETUP.profileList = list; SETUP.found = j.found;
    $('#profile').innerHTML = j.profiles.map(p => `<option value="${esc(p.folder)}" ${p.active ? 'selected' : ''}>${esc(p.name)}` +
      `${p.level ? L(' · Level ') + esc(p.level) : ''}</option>`).join('') + L('<option value="__new">＋ New character …</option>') +
      (j.found.length ? L`<option value="__found">Found in the app folder (${j.found.length}) …</option>` : '') +
      (j.profiles.length > 1 ? L('<option value="__delete">Delete a character …</option>') : '');
  }
  const e = j.setup || {};
  const k = $('#setup-button');
  k.hidden = !(e.total && e.done < e.total);
  k.textContent = L`Setup ${e.done}/${e.total}`;
  k.classList.toggle('gold', !!e.open);
  if (TOUR) k.hidden = true;  // the setup goes on after the tour
  else if (!SETUP.autoShown) {
    SETUP.autoShown = true;
    const remembered = sessionStorage.getItem('setup-step') ?? window.SETUP_START ?? null;
    if (remembered !== null) {
      const code = sessionStorage.getItem('setup-pob');  // the character of this code has just been created
      sessionStorage.removeItem('setup-step'); sessionStorage.removeItem('setup-pob');
      openSetup(+remembered).then(() => code && setupFromCode(code)).then(setupOffer);
    }
    else if (e.open && !e.later) openSetup(0);
  }
};

$('#profile').addEventListener('change', async e => {
  const v = e.target.value;
  if (v === '__new') { e.target.value = SETUP.profileStart; openSetup(0, true); return; }
  if (v === '__found') { e.target.value = SETUP.profileStart; addFound(); return; }
  if (v === '__delete') { e.target.value = SETUP.profileStart; deleteCharacter(); return; }
  try {
    await saveNow();  // the last clicks in the tree of this character
    await api('/api/profiles', { action: 'switch', folder: v });
    TREE.unsaved.clear();  // what could not be saved must not go into the tree of the other one
    location.reload();
  }
  catch (err) { showMessage(err.message); e.target.value = SETUP.profileStart; }
});
// Folders somebody has copied into the folder of the app. Nothing happens to them without a click
async function addFound() {
  const folder = await runDialog(L`<p>These character folders are in the folder of the app, but not in your list.</p>
    <div class="quiet small ask-hint">Leave out copies that you only made to be safe: if the same character is in the list twice, items can go to the wrong one.</div>
    <div class="build-files">${SETUP.found.map(p => `<div class="found"><span><b>${esc(p.name)}</b> <span class="quiet small">${esc([p.class, p.level && `${L('Level')} ${p.level}`, p.folder !== p.name && p.folder].filter(Boolean).join(' · '))}</span>${
      p.twice ? L('<div class="note small">A character with this name is in your list already.</div>') : ''}</span><button class="button small" value="${esc(p.folder)}" aria-label="${esc(L('Add to the list'))}: ${esc(p.name)}">${L('Add to the list')}</button></div>`).join('')}</div>
    <div class="button-group"><button class="button" value="" data-first>Close</button></div>`, () => {});
  if (!folder) return;
  try { await api('/api/profiles', { action: 'add', folder }); } catch (e) { return showMessage(e.message); }
  await poll(true);
  showMessage(L`“${JSON.parse(SETUP.profileList).find(p => p.folder === folder)?.name || folder}” is in your list now.`);
}
async function deleteCharacter() {
  const list = JSON.parse(SETUP.profileList);
  let chosen = null;
  const answer = await runDialog(L`<p>Which character do you want to delete?</p>
    <div class="quiet small ask-hint">The folder with gear, passive tree, stash and history goes to the recycle bin. If you put it back from there, the character is in this list again.</div>
    <div class="build-files">${list.map(p => `<label><input type="radio" name="character" value="${esc(p.folder)}"> <span>${esc(p.name)}</span> <span class="quiet small">${esc(p.class || '')}${p.level ? L(' · Level ') + esc(p.level) : ''}</span></label>`).join('')}</div>
    <div class="button-group"><button class="button gold" value="delete" disabled>Delete …</button><button class="button" value="">Cancel</button></div>`, d => {
    d.addEventListener('change', e => { chosen = list.find(p => p.folder === e.target.value); d.querySelector('[value="delete"]').disabled = !chosen; });
  });
  if (answer !== 'delete' || !chosen) return;
  if (!await askWithName(L`Really delete “${chosen.name}”?`, chosen.name, L('Delete'))) return;
  SETUP.deleting = true;
  await showWork(L`“${chosen.name}” goes to the recycle bin`, async () => {
    await api('/api/profiles', { action: 'delete', folder: chosen.folder });
    return L`“${chosen.name}” is now in the recycle bin.`;
  });
  SETUP.deleting = false;
  poll(true); // loads the page again if the active character was deleted
}
$('#setup-button').addEventListener('click', async () => {
  await loadSetup();
  openSetup(Math.max(0, setupNext()));
});

// ---------- Opening, closing, navigation ----------
async function loadSetup() {
  const j = await api('/api/setup');
  SETUP.st = j;
  if (j.classes?.length) SETUP.classes = j.classes;
}
// While it is open, nothing behind it can be reached. The windows it opens itself are not behind it, and neither is the tooltip
const setupBehind = closed => { for (const x of document.querySelectorAll('body > header, body > main, #banner, #loading')) x.inert = closed; };
async function openSetup(step = 0, fresh = false) {
  if ($('#setup').hidden) SETUP.from = document.activeElement;
  SETUP.new = fresh; SETUP.pob = null; SETUP.only = false;
  document.body.classList.add('setup-open');  // at once, so that no introduction of a feature opens in the meantime
  try { await loadSetup(); } catch (e) { document.body.classList.remove('setup-open'); showMessage(e.message); return; }
  if (SETUP.st.new) SETUP.new = false; // empty profile (first use): fill in this one
  $('#setup').hidden = false;
  setupBehind(true);
  return setupGo(step);
}
// Everything about the character itself, also long after the setup: you only get the ascendancy in act 2. Saving closes it again
document.addEventListener('click', e => { if (e.target.closest('[data-open-setup]')) $('#setup-button').click(); });
document.addEventListener('click', e => { if (e.target.closest('[data-own-character]')) openSetup(SETUP_STEPS.indexOf('character')).then(() => { SETUP.only = !$('#setup').hidden; }); });
async function closeSetup(later) {
  if (SETUP.st?.mode) await api('/api/setup', { action: 'mode', on: false }).catch(() => {});
  if (later && !SETUP.new) await api('/api/setup', { action: 'later', value: true }).catch(() => {});
  aiSettingsTo(null);
  $('#setup').hidden = true;
  setupBehind(false);
  document.body.classList.remove('setup-open');
  SETUP.new = false;
  setupFocusBack();
  poll(true);
}
// Where the focus was before. That button can be gone by now, or it is one of the setup
function setupFocusBack() {
  const x = SETUP.from;
  (x?.isConnected && x !== document.body && (x.id !== 'setup-button' || setupNext() >= 0) && x.getClientRects().length ? x : $('#tabs button.active'))?.focus({ preventScroll: true });
}
async function setupGo(i) {
  const before = SETUP_STEPS[SETUP.step];
  Object.assign(SETUP, { step: Math.max(0, Math.min(SETUP_STEPS.length - 1, i)), source: null, place: null, placeAct: null });  // the values of a screenshot are gone with their fields
  const id = SETUP_STEPS[SETUP.step];
  // Gear mode only on its own step: copied items then go straight to the gear
  const wanted = id === 'gear' && !SETUP.new;
  if (wanted !== !!SETUP.st?.mode && (wanted || before === 'gear')) {
    try { SETUP.st = { ...SETUP.st, ...(await api('/api/setup', { action: 'mode', on: wanted })) }; } catch (e) { /* go on */ }
  }
  renderSetup(true);
  $('#setup-content').scrollTop = 0;
}

// The step “AI” borrows the settings from the advisor instead of having its own ones
function aiSettingsTo(place) {
  const box = $('#ai-choice'), details = $('#ai-settings');
  if (place) { place.append(box); details.open = true; } else if (!$('#ai-window').contains(box)) { $('#ai-test').before(box); details.open = false; }
}
const showAiStep = () => { const i = SETUP_STEPS.indexOf('ai'); $('#setup').hidden ? openSetup(i) : setupGo(i); };

// moved: to another step. Then the focus goes to its title, so that a screen reader says where you are and Tab leads through the step. Otherwise it stays where it was
function renderSetup(moved) {
  const id = SETUP_STEPS[SETUP.step], active = document.activeElement, part = !moved && active?.closest('#setup-nav, #setup-content, #setup-footer'), place = part && placeIn(part, active);
  aiSettingsTo(null); // before the page is drawn again, otherwise they would be gone
  $('#setup-nav').innerHTML = `<div class="setup-nav-header" id="setup-title">${SETUP.new ? L('New character') : L('Setup')}</div>` +
    SETUP_STEPS.map((s, i) => {
      const locked = SETUP.new && i > SETUP_STEPS.indexOf('character');
      const pf = setupStep(s)?.required;
      return `<button class="setup-nav-p ${i === SETUP.step ? 'active' : ''}" data-setup="go" data-i="${i}" title="${SETUP_TITLES[s]}" ${i === SETUP.step ? 'aria-current="step"' : ''} ${locked ? 'disabled' : ''}>` +
        `${s === 'welcome' || s === 'finished' ? '<span class="setup-m">◆</span>' : setupMark(s)}<span class="setup-nav-name">${SETUP_TITLES[s]}${setupAdvice(s)}</span>` +
        `${pf ? L('<span class="setup-required">Required</span>') : ''}</button>`;
    }).join('') + L`<div class="setup-nav-legend quiet small">● required · ✓ done · ○ optional</div>` + `<div class="legal" translate="no">${esc($('#legal').textContent)}</div>`;
  $('#setup-content').innerHTML = SETUP_PAGES[id]();
  const last = SETUP.step === SETUP_STEPS.length - 1;
  $('#setup-footer').innerHTML = `<button class="button small" data-setup="later">${SETUP.new ? L('Cancel') : L('Continue later')}</button><span class="setup-gap"></span>` +
    (SETUP.step > 0 ? L('<button class="button" data-setup="back">Back</button>') : '') +
    (last ? L('<button class="button gold" data-setup="end">Let’s go</button>')
      : `<button class="button ${id === 'welcome' ? 'gold' : ''}" data-setup="next" ${SETUP.new && SETUP.step >= SETUP_STEPS.indexOf('character') ? `disabled title="${L('Create the character first')}"` : ''}>` +
        `${id === 'welcome' ? L('Let’s go') : id === 'pob' ? L('Skip') : setupStep(id) && !setupStep(id).done ? L('Skip') : L('Next')}</button>`);
  if (id === 'character') setupClassChoice();
  if (id === 'ai') aiSettingsTo($('#setup-ai'));
  if (place) atPlace(part, place)?.focus({ preventScroll: true });
  if ($('#setup').contains(document.activeElement)) return;
  const title = $('#setup-content').querySelector('h1, h2');
  title.tabIndex = -1;
  title.focus({ preventScroll: true });
}

// ---------- Pages ----------
const setupCard = (title, text) => `<div class="setup-card"><b>${title}</b><span>${text}</span></div>`;
const SETUP_PAGES = {
  welcome() {
    const s = SETUP.st.steps;
    const required = s.filter(x => x.required), later = s.filter(x => !x.required), duration = id => id === 'build' && noAi() ? L('2 minutes') : SETUP_DURATION[id];
    const row = x => `<li>${setupMark(x.id)}<div><b>${esc(LS(x.title))}</b>${duration(x.id) ? ` <span class="quiet small">· ${duration(x.id)}</span>` : ''}${setupAdvice(x.id)}` +
      `<div class="quiet small">${esc(LS(x.why))}</div></div></li>`;
    return L`${SETUP.new ? '' : `<div class="setup-language">${languageChoiceHtml()}</div>`}<div class="setup-hero"><h1>${SETUP.new ? L('Set up a new character') : L('Welcome to PoE 2 Armory')}</h1>
      <p>Your companion for Path of Exile 2: the app compares every drop with your gear, calculates resistances and requirements
      and shows you what to do next. Only your character is required, that takes a minute. The more the app knows, the better it gets,
      and you can add everything else at any time.</p></div>
      <div class="setup-mode setup-build-file"><div><b>${SETUP_TITLES.pob}</b>${setupAdvice('pob')}<div>One export code fills in most of it, without typing anything by hand.</div><div>With the free program the app can also calculate what an item does to your damage.</div></div>
        <button class="button gold" data-setup="go" data-i="${SETUP_STEPS.indexOf('pob')}">Show me</button></div>
      <div class="setup-two">
        <div><h3>What the app does</h3><div class="setup-cards">
          ${setupCard(L('Rate loot'), L('Copy an item in the game with <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd>: you see right away what gets better and what gets worse.'))}
          ${setupCard(L('Overlay on top of the game'), L('<kbd>F2</kbd> opens everything right in the game. Notifications for level-ups, new acts, deaths and waystones.'))}
          ${setupCard(L('Campaign'), L('Quest rewards per act, quest tracker on top of the game, search strings for vendors, goals.'))}
          ${setupCard(L('Passive Tree'), L('Current and target tree via screenshot, next point according to the guide, targets per act.'))}
          ${setupCard(L('Skills'), L('Gems and supports like in the skill panel, effective gem levels, attribute requirements.'))}
          ${setupCard(L('Endgame'), L('Checklist before maps, map tracker from the game log, waystone check for your build.'))}
        </div></div>
        <div><h3>What I need from you</h3><ul class="setup-list">${required.map(row).join('')}</ul>
          <h3>Can also be done later</h3><ul class="setup-list">${later.map(row).join('')}</ul></div>
      </div>
      <h3>What the app looks at</h3><ul class="setup-list setup-list-tight setup-reads">
        <li><b>Clipboard</b><span>Only while the game is in front, right after you copy something there. Anything that is not an item is dropped.</span></li>
        <li><b>Game log</b><span>Area, level, deaths and maps. The chat is never stored or sent.</span></li>
        <li><b>Screenshots</b><span>Only the ones you choose.</span></li>
      </ul><p class="quiet small">${noAi() ? L('Everything stays on your PC.') : L('Everything stays on your PC. Only the AI you choose gets item texts and your character data, and only when you ask it.')}</p>`;
  },

  pob() {
    return L`<h2>${SETUP_TITLES.pob}${setupAdvice('pob')}</h2><p class="setup-text">The quickest way and the one with the fewest mistakes: one export code fills in your class and level, the gear with all
      weapon sets, the character panel, the quest rewards, the skills and the passive tree. No AI is needed, and you see everything before it is taken over.</p>
      <p class="setup-text">With the free program the app can also calculate what an item does to your damage.</p>
      <ol class="setup-guide"><li>Create a build in <a href="https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases" target="_blank" rel="noopener">Path of Building 2</a>
        and open “Import/Export Build”.</li>
        <li>Click “Authorize with Path of Exile”, sign in in your browser and choose your character.</li>
        <li>Click <b>both</b> “Passive Tree and Jewels” and “Items and Skills”.</li>
        <li>Click “Generate”, then “Copy”.</li></ol>
      <button class="button gold" data-setup="pob-start">Read export code</button> <span id="setup-message" class="small"></span>
      <p class="quiet small">Later you can update your character in the same way, with “Path of Building 2” in the Character tab. You do not use the program? Skip this step, everything can be
      entered by hand as well.</p>`;
  },

  character() {
    const w = (SETUP.new || SETUP.st.new) && SETUP.pob?.r.who;
    const c = { ...(SETUP.new ? { name: '', class: '', ascendancy: '', level: 1, act: 1, trade: true, hardcore: false } : SETUP.st.character), ...(w ? { class: w.class, ascendancy: w.ascendancy, level: w.level || 1, act: w.act } : {}) };
    return L`<h2>Character</h2><p class="setup-text">Create the character in the game and enter it here. The name must match exactly
      (including upper and lower case): the app uses it to recognise level-ups and deaths in the game log and to switch to
      the right profile automatically.</p>
      ${w ? L('<div class="setup-ok">✓ Class, level and act are from your code. Only the name is missing, it is not in there. Please check the act: Path of Building 2 only estimates it.</div>') : ''}
      <div id="setup-portrait" class="setup-portrait"></div>
      <div class="setup-form">
        <label>Name in the game<input id="setup-name" value="${esc(c.name)}" maxlength="40" autocomplete="off" spellcheck="false"></label>
        <label>Class<select id="setup-class">${SETUP.classes.map(k => `<option value="${esc(k.name)}" ${k.name === c.class ? 'selected' : ''}>${esc(G(k.name))}</option>`).join('')}</select></label>
        <label>Ascendancy<select id="setup-asc" data-value="${esc(c.ascendancy)}"></select></label>
        <label>Level<input id="setup-level" type="number" min="1" max="100" value="${c.level}"></label>
        <label>Act<select id="setup-act">${[1, 2, 3, 4, 5, 6, 7].map(a => `<option value="${a}" ${a === c.act ? 'selected' : ''}>${actName(a)}</option>`).join('')}</select></label>
        <div class="setup-modes"><span>Game mode</span>
          <label><input type="radio" name="setup-trade" value="1" ${c.trade ? 'checked' : ''}> Trade</label>
          <label><input type="radio" name="setup-trade" value="0" ${c.trade ? '' : 'checked'}> SSF</label>
          <label><input type="checkbox" id="setup-hc" ${c.hardcore ? 'checked' : ''}> Hardcore</label></div>
      </div>
      <p class="quiet small">${noAi() ? '' : L('Game mode: with SSF the AI does not suggest trading, with Hardcore defence comes first.')} ${SETUP.new ? L('The new profile takes over general knowledge (crafting rules, mechanics, patch status) from the current one.') : ''}</p>
      <button class="button gold" data-setup="character">${SETUP.new ? L('Create character') : L('Save')}</button> <span id="setup-message" class="small"></span>`;
  },

  ai() {
    const k = S?.ai || {};
    return L`<h2>${SETUP_TITLES.ai}${setupAdvice('ai')}</h2><p class="setup-text">The AI explains what an item means for your build, reads guides and screenshots, and answers questions. You use an
      account you may already have, for example Claude, or a free model on your own PC. The comparison with your gear, the crafting help, the passive tree
      and the campaign work without it.</p>
      <p class="setup-text">As long as none is set up, the app does not show what needs one. The AI only gets item texts and your character data, and only when you ask it.</p>
      ${k.missing ? k.declined ? L('<div class="setup-ok empty">You are using the app without an AI. You can change that here at any time.</div>') : ''
        : `<div class="setup-ok">✓ <b>${esc(k.name)}</b> <span class="quiet small">${esc(LS(k.provider))}</span></div>`}
      <div id="setup-ai" class="setup-ai"></div>
      ${k.missing && !k.declined ? L('<button class="button" data-setup="no-ai">Continue without an AI</button>') : ''}`;
  },

  build() {
    const b = SETUP.st.build, ready = !S?.ai?.missing;
    const finished = b ? L`<div class="setup-ok"><b>Set up: ${esc(b.name)}</b> ${(b.focus || []).map(x => `<span class="setup-chip">${esc(SETUP_FOCUS[x] || x)}</span>`).join('')} ${(b.weapons || []).length ? L`<div class="quiet small">Weapons: ${b.weapons.map(esc).join(', ')}</div>` : ''} ${b.unsure?.length ? L`<div class="quiet small" style="margin-top:6px">The AI could not tell this for sure from your input:</div>
          ${setupUnsure(b.unsure.slice(0, SETUP_SHOWN))}${b.unsure.length > SETUP_SHOWN ? `<details class="setup-details" ${stayOpen('setup-unsure')}><summary>${L`and ${b.unsure.length - SETUP_SHOWN} more`}</summary>${setupUnsure(b.unsure.slice(SETUP_SHOWN))}</details>` : ''}` : ''}</div>
        ${SETUP.st.build_text && !b.by_hand ? L`<details class="setup-details"><summary>What the AI remembers about the build</summary><div class="md">${md(SETUP.st.build_text)}</div></details>` : ''}` : '';
    return L`<h2>Build</h2><div class="setup-mode setup-build-file"><span><b>Does your guide offer a build file?</b>
      Many guides have one for the build planner of the game (*.build), often one for each act. The app reads the target tree,
      the gems and the gear from it, without an AI.</span><button class="button gold" data-setup="build-file">Read build file</button></div>` + (ready ? L`
      <p class="setup-text">You can skip this step: without a build the AI goes by your skills, your weapon and your passive tree. With one it knows exactly what matters to you. Paste the text of your guide, for example from
      mobalytics or maxroll: on the page press <kbd>Ctrl</kbd>+<kbd>A</kbd>, then <kbd>Ctrl</kbd>+<kbd>C</kbd>. Without a guide, the
      build file or a few sentences about what you play are enough. The AI summarises which mods matter, which weapons fit and what is
      useless.</p>${finished}
      <details class="setup-details" ${b ? '' : 'open'}><summary>${b ? L('Evaluate again (e.g. another guide)') : L('Enter guide')}</summary>
        <label class="setup-block">Guide text<textarea id="setup-guide-text" rows="9" placeholder="Paste the copied guide here …"></textarea></label>
        <label class="setup-block">Or describe it briefly<textarea id="setup-description" rows="3" placeholder="e.g. Lightning Arrow Deadeye, bow, crits, life + evasion"></textarea></label>
        <label class="setup-block">Link to the guide (optional, just as a note)<input id="setup-link" placeholder="https://…"></label>
        <button class="button gold" data-setup="build" ${SETUP.running ? 'disabled' : ''}>Evaluate with AI</button> <span id="setup-message" class="small"></span>
      </details>
      <details class="setup-details"><summary>Enter it yourself instead</summary>${setupBuildForm(b)}</details>
      <p class="quiet small">Without a build file, the gear, the gems and the tree of the guide can be read in later from screenshots in the
      Character, Skills and Passive Tree tabs.</p>${b ? '' : setupNoBuild()}` : L`
      <p class="setup-text">You can skip this step: the comparison with your gear works without a build. With one the app also points out weapons that do not fit. Enter the most important things yourself.</p>
      ${noAi() ? '' : L('<p class="setup-text">With an AI, the app reads them from your guide. <button class="button mini" data-setup="to-ai">Set up an AI</button></p>')}${finished}
      ${setupBuildForm(b)} <span id="setup-message" class="small"></span>${b ? '' : setupNoBuild()}`);
  },

  gear() {
    const a = SETUP.st.gear, lbl = S?.slot_label || {};
    const logger = S?.status?.logger, c = S?.charm_slots;
    const charms = Array.from({ length: Math.max(c?.count || 0, c?.worn || 0, 1) }, (_, i) => `charm${i + 1}`);
    const sets = SET_SLOTS.filter(s => +s.slice(-1) <= (S?.weapon_sets?.possible || 2));
    return L`<h2>Gear</h2>
      <div class="setup-mode setup-build-file"><span><b>Do you use Path of Building 2?</b> One export code contains your whole gear, the gems and the passive tree.</span>
        <button class="button gold" data-setup="pob-code">Read export code</button></div>
      <ol class="setup-guide"><li>Open the inventory in the game (<kbd>I</kbd>).</li>
        <li>Hover over every equipped item and press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd>, including flasks and
      charms.</li>
        <li>Every item goes to the right slot automatically, a high beep confirms it.</li>
        <li>You use a second weapon set? Change to it in the game (<kbd>X</kbd>) and copy its weapon too.</li></ol>
      <div class="setup-mode ${SETUP.st.mode ? 'on' : ''}"><span class="setup-dot"></span>Gear mode ${SETUP.st.mode ? L('on: copied items go straight to your gear') : L('off')}
        <button class="button mini" data-setup="mode">${SETUP.st.mode ? L('off', 'button') : L('on')}</button></div>
      ${logger === false ? L('<div class="warning small">The item logger is not running, Ctrl+Alt+C is not being picked up right now.</div>') : ''}
      <div class="setup-slots">${[...SETUP_SLOTS, ...(S?.ring_slots > 2 ? ['ring3'] : []), ...charms, ...sets].map(s => `<div class="setup-slot ${a[s] ? 'full' : ''}"><span class="quiet small">${esc(LS(lbl[s] || s))}</span>` +
        `<b>${a[s] ? esc(a[s]) : '–'}</b>${a[s] ? L`<button class="button mini" data-setup="clear" data-slot="${s}" title="Clear slot" aria-label="Clear slot">×</button>` : SET_SLOTS.includes(s) && a[s.slice(0, -1)] ? L`<button class="button mini" data-setup="same" data-slot="${s}" title="You use the same one in both sets">as in set 1</button>` : ''}</div>`).join('')}</div>
      <p class="quiet small">New characters only have the starting weapon at first, empty slots are fine. Rings go to Ring 1
      first, then Ring 2, a second one-handed weapon goes to the offhand. Later you equip drops via the loot tab.</p>
      <button class="button gold" data-setup="confirm" data-id="gear" ${Object.keys(a).length ? '' : 'disabled'}>Everything recorded</button>`;
  },

  character_panel() {
    const a = SETUP.st.sync || {}, ru = a.resi_uncapped || {}, ready = !S?.ai?.missing;
    const value = f => f === 'level' ? SETUP.st.character.level : ru[f] ?? a[f] ?? '';
    return (ready ? L`<h2>Character panel</h2><p class="setup-text">Open the character panel in the game (<kbd>C</kbd>) and enter the values.
      Faster: take a screenshot (<kbd>PrtSc</kbd> or <kbd>Win</kbd>+<kbd>Shift</kbd>+<kbd>S</kbd>) and let the AI read it.
      The app calculates your base attributes and resistances from the difference to your recorded gear, so record the gear
      first, then this.</p>` : L`<h2>Character panel</h2><p class="setup-text">Open the character panel in the game (<kbd>C</kbd>) and enter the values. The app calculates your base
      attributes and resistances from the difference to your recorded gear, so record the gear first, then this.</p>`) + L`
      ${setupDone('gear') ? '' : L('<div class="warning small">Your gear is not fully recorded yet. The sync uses what is there now.</div>')}
      ${setupDone('quests') ? '' : L('<div class="warning small">Tick off your quest rewards first. Otherwise they count twice when you do it later.</div>')}
      ${ready ? L('<button class="button small" data-setup="screenshot">Read screenshot</button>') : ''}
      <span id="setup-shot" class="small"></span>
      <div class="setup-form setup-values">${SETUP_FIELDS.map(([f, t]) => `<label>${t}<input type="number" data-value="${f}" value="${esc(value(f))}"></label>`).join('')}</div>
      <p class="quiet small">Enter uncapped resistances: if the game shows a second value in brackets, use that one.</p>
      <button class="button gold" data-setup="sync">Apply</button> <span id="setup-message" class="small"></span>`;
  },

  quests() {
    const act = SETUP.st.character.act;
    const byAct = {};
    for (const q of SETUP.st.quests) (byAct[q.act] = byAct[q.act] || []).push(q);
    return L`<h2>Quest rewards</h2><p class="setup-text">Rewards with resistances, life, spirit or charm slots are part of the
      calculation. Tick off what you already have. With a new character there is nothing to do here.</p>
      ${act > 1 ? `<button class="button small" data-setup="quests-until" data-act="${act}">${act > 6 ? L('Tick off everything before the endgame') : L`Tick off everything before Act ${act}`}</button>` : ''}
      <div class="setup-quests">${Object.entries(byAct).map(([a, qs]) => `<div><h4>${actName(a)}</h4>${qs.map(q => {
        const auto = q.id.startsWith('trial');
        return `<label class="setup-quest" ${auto ? `title="${L('Derived from the ascendancy points in the passive tree')}"` : ''}>` +
          `<input type="checkbox" data-quest="${esc(q.id)}" ${q.done ? 'checked' : ''} ${auto ? 'disabled' : ''}>` +
          `<span>${esc(LS(G(q.name.split(' (')[0])))}<span class="quiet small"> · ${esc(S?.quest_choices?.[q.id] && !q.settled ? S.quest_choices[q.id].map(o => rewardText(o.reward)).join(' / ') : rewardText(q.reward))}</span></span></label>`;
      }).join('')}</div>`).join('')}</div>
      <button class="button gold" data-setup="confirm" data-id="quests">Looks good</button>`;
  },

  tree: () => setupInfo('tree', L('Passive Tree'), L`<ol class="setup-guide">
      <li><b>Current tree:</b> in the Passive Tree tab click “Read from the game log”. The game has written down every point you set. If the log does not go
      back far enough, take a screenshot of your tree (<kbd>P</kbd>) and click “Screenshot → Current”.</li>
      <li><b>Target tree:</b> read in the build file of your guide, or its tree as a screenshot, per act if you like (Acts 1–6, final tree, your own
      variants).</li></ol>
      <p class="quiet small">On every level-up the app shows the next point towards the target. If you like, switch on “Take over points from the
      game” there, then new points appear by themselves. A screenshot does not contain the ascendancy: set it by clicking.</p>`, 'tree'),
  skills: () => setupInfo('skills', L('Skills'), L`<ol class="setup-guide">
      <li>Turn on <b>Gem mode</b> in the Skills tab or at the top right.</li>
      <li>Open the skill panel in the game (<kbd>G</kbd>), copy a skill gem with <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd>,
      then its supports (put them in your inventory for this). The next skill gem starts a new group.</li></ol>
      <p class="quiet small">${noAi() ? L('This way gem requirements count towards your attributes.') : L('This way gem requirements count towards your attributes, and the AI rates +level mods for your actual skills.')}</p>`, 'skills'),
  stash: () => setupInfo('stash', L('Stash'), L`<ol class="setup-guide">
      <li>Turn on <b>Stash mode</b> at the top right.</li>
      <li>In your stash, copy every stack of currency, runes, essences etc. with <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd>:
      the amount goes to the Stash tab.</li></ol>
      <p class="quiet small">${noAi() ? '' : L('The AI then only suggests crafts with currency you actually have.')} ${L('You can also change amounts there by clicking.')}</p>`, 'stash'),

  finished() {
    const s = SETUP.st.steps, missing = s.filter(x => x.required && !x.done), compare = s.filter(x => ['gear', 'character_panel'].includes(x.id) && !x.done);
    return L`<div class="setup-hero"><h1>${missing.length ? L('Almost done') : L('All set')}</h1>
      <p>${missing.length ? L`Still missing: <b>${missing.map(x => esc(LS(x.title))).join(', ')}</b>. Ratings are inaccurate without it. You can come back any time via “Setup” at the top left.`
        : L('The app is ready. Have fun!')}</p></div>
      ${!missing.length && compare.length ? infoBox([L`<b>The comparison of items still needs this:</b> ${compare.map(x => esc(LS(x.title))).join(', ')}. Everything else works without it. You can add it at any time: the Settings tab opens the setup again.`]) : ''}
      <ul class="setup-list setup-list-tight">${s.map(x => `<li>${setupMark(x.id)}<div><b>${esc(LS(x.title))}</b> <span class="quiet small">${esc(LS(x.info || ''))}</span></div></li>`).join('')}</ul>
      <h3>In the game</h3><div class="setup-cards">
        ${setupCard(L('<kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd>'), L('Copy an item: goes to the loot tab (or to the stash or skills if that mode is on).'))}
        ${setupCard(L('<kbd>F2</kbd>'), L('Open and close the overlay while the game is in the foreground.'))}
        ${setupCard(L('Switch character'), L('At the top left. If another character you set up levels or dies, the app switches by itself.'))}
      </div>`;
  },
};

const setupNoBuild = () => L('<button class="button" data-setup="confirm" data-id="build">Continue without a build</button>');
// The build without an AI: what the comparison and the waystone check need
function setupBuildForm(b) {
  const c = SETUP.st.character, has = (list, x) => (list || []).includes(x) ? 'checked' : '';
  const choice = (name, list, chosen, text) => `<div class="setup-choice">${list.map(x => `<label><input type="checkbox" name="${name}" value="${esc(x)}" ${has(chosen, x)}> ${esc(text(x))}</label>`).join('')}</div>`;
  return L`<label class="setup-block">Name of the build<input id="setup-build-name" maxlength="80" value="${esc(b?.name || [c.ascendancy || c.class].filter(Boolean).join(''))}" spellcheck="false"></label>
    <div class="setup-block"><div>Which weapons do you use?</div>${choice('setup-weapon', SETUP.st.weapon_classes, b?.weapons, G)}</div>
    <div class="setup-block"><div>What is your damage based on?</div>${choice('setup-focus', Object.keys(SETUP_FOCUS), b?.focus, x => SETUP_FOCUS[x])}</div>
    <button class="button gold" data-setup="build-by-hand">Save build</button>`;
}

function setupInfo(id, title, content, tab) {
  const s = setupStep(id);
  return L`<h2>${title}</h2><p class="setup-text">${esc(LS(s?.why || ''))}</p>${content}
    <div class="setup-ok ${s?.done ? '' : 'empty'}">${s?.done ? '✓ ' : ''}${esc(LS(s?.info || ''))}</div>
    <button class="button gold" data-setup="to-tab" data-tab="${tab}">Do it now in the ${title} tab</button>
    ${s?.done ? '' : L`<button class="button" data-setup="confirm" data-id="${id}">Later</button>`}`;
}

function setupClassChoice() {
  const k = SETUP.classes.find(x => x.name === $('#setup-class')?.value);
  const sel = $('#setup-asc');
  if (!sel) return;
  const value = sel.value || sel.dataset.value || '';
  sel.innerHTML = L('<option value="">none yet</option>') + (k?.ascendancies || []).map(a => `<option value="${esc(a)}" ${a === value ? 'selected' : ''}>${esc(G(a))}</option>`).join('');
  setupPortrait();
}
// The character is there: the first time, the app asks whether somebody would like to see it now. After the tour the setup goes on where it was
const setupOffer = () => (setupStep('character')?.done ? window.introOffer(() => sessionStorage.setItem('setup-step', SETUP.step)) : null);
function setupPortrait() {
  const box = $('#setup-portrait');
  if (box) box.innerHTML = [$('#setup-class')?.value, $('#setup-asc')?.value].filter(Boolean)
    .map(n => `<figure>${iconImg([n + '|portrait'])}<figcaption>${esc(G(n))}</figcaption></figure>`).join('');
}

// ---------- Export code of Path of Building 2 ----------
async function setupFromCode(code) {
  SETUP.pob = null;
  try { await takePobCode(code, await api('/api/pob-code', { action: 'check', code })); } catch (e) { await showMessage(e.message); }
  await setupContinue();
}
// To the first step that is still open. Gear from a code is complete, also with fewer than eight pieces
async function setupContinue() {
  await loadSetup();
  if (SETUP.st.pob && Object.keys(SETUP.st.gear).length) SETUP.st = { ...SETUP.st, ...(await api('/api/setup', { action: 'confirm', id: 'gear' })) };
  const next = setupNext();
  await setupGo(next < 0 ? SETUP_STEPS.length - 1 : next);
}

// ---------- Actions ----------
// “Skip”, and “Let’s go” at the end: what is still open is left out on purpose, the button in the header does not wait for it any more
async function setupSkip(ids) {
  const open = SETUP.new ? [] : ids.filter(id => { const s = setupStep(id); return s && !s.done && !s.skipped && !s.required; });
  if (open.length) SETUP.st = { ...SETUP.st, ...(await api('/api/setup', { action: 'skip', ids: open }).catch(() => ({}))) };
}
const setupMessage = (t, kind = 'error') => { const m = $('#setup-message'); if (m) m.innerHTML = t ? `<span class="${kind}">${t}</span>` : ''; };

$('#setup').addEventListener('change', async e => {
  if (e.target.id === 'setup-class') setupClassChoice();
  if (e.target.id === 'setup-asc') setupPortrait();
  const q = e.target.closest('[data-quest]');
  if (q) {
    try { await api('/api/character', { quests: { [q.dataset.quest]: q.checked }, earlier: true }); } catch (err) { q.checked = !q.checked; showMessage(err.message); return; }
    await loadSetup();
  }
});

/** The values of the character panel as you have entered them. They belong to the place of the screenshot, if there is one: every act takes 10% of the resistances. */
function setupPanel(w) {
  const { act } = SETUP.st.character;
  return { level: w('level'), act, place: SETUP.place, place_act: SETUP.placeAct || act, str: w('str'), dex: w('dex'), int: w('int'),
    life: w('life'), es: w('es'), mana: w('mana'), spirit: w('spirit'),
    resi_uncapped: Object.fromEntries(['fire', 'cold', 'lightning', 'chaos'].map(f => [f, w(f)])),
    use_image: !!SETUP.source };
}

$('#setup').addEventListener('click', async e => {
  const b = e.target.closest('[data-setup]');
  if (!b || b.disabled) return;
  const a = b.dataset.setup;
  const setField = async d => { SETUP.st = { ...SETUP.st, ...(await api('/api/setup', d, $('#setup-message'))) }; };
  try {
    if (a === 'go') return setupGo(+b.dataset.i);
    if (a === 'next') { await setupSkip([SETUP_STEPS[SETUP.step]]); return setupGo(SETUP.step + 1); }
    if (a === 'back') return setupGo(SETUP.step - 1);
    if (a === 'later') return closeSetup(true);
    if (a === 'end') await setupSkip(SETUP_STEPS);
    if (a === 'end') return closeSetup(SETUP.st.steps.some(x => x.required && !x.done));
    if (a === 'to-tab') { await closeSetup(false); showTab(b.dataset.tab); $('#tabs button.active').focus({ preventScroll: true }); return; }
    if (a === 'character') {
      const d = { action: 'character', new: SETUP.new, name: $('#setup-name').value.trim(), class: $('#setup-class').value,
        ascendancy: $('#setup-asc').value, level: +$('#setup-level').value || 1, act: +$('#setup-act').value || 1,
        trade: $('input[name="setup-trade"]:checked')?.value !== '0', hardcore: $('#setup-hc').checked };
      if (!d.name) return setupMessage(L('Please enter the name.'));
      busy(b);
      await setField(d);
      const code = SETUP.pob?.code;
      if (SETUP.new) { // the new profile is active now
        TREE.unsaved.clear();
        if (code) try { sessionStorage.setItem('setup-pob', code); } catch { /* too large: the code has to be pasted once more */ }
        sessionStorage.setItem('setup-step', SETUP_STEPS.indexOf(S.ai.missing && !S.ai.declined ? 'ai' : 'build')); location.reload(); return;
      }
      if (SETUP.only) return closeSetup(false);
      await (code ? setupFromCode(code) : setupGo(SETUP.step + 1));
      return setupOffer();
    }
    if (a === 'pob-start') {
      if (SETUP.new || SETUP.st.new) {  // first the character, then what is in the code
        const found = await choosePobCode(true);
        if (!found) return;
        SETUP.pob = found;
        await setupGo(SETUP_STEPS.indexOf('character'));
        return $('#setup-name').focus();
      }
      if (await importPobCode()) await setupContinue();
      return;
    }
    if (a === 'build-file') {
      const r = await importBuildFiles();
      if (!r) return;
      await loadSetup(); renderSetup();
      if (!$('#setup-guide-text')) return setupMessage(L('The target tree, the gems and the gear are read in. Now enter the rest here.'), 'good');
      $('.setup-details:has(#setup-guide-text)').open = true;
      $('#setup-guide-text').value = SETUP.buildFile = r.text;
      if (r.link) $('#setup-link').value = r.link;
      return setupMessage(L('The content of the build file is in the text field. Paste the text of the guide instead if you have it, it says more.'), 'good');
    }
    if (a === 'pob-code') { if (await importPobCode()) { await loadSetup(); renderSetup(); } return; }
    if (a === 'build') {
      const d = { action: 'build', guide: $('#setup-guide-text').value, description: $('#setup-description').value, link: $('#setup-link').value,
        from_file: $('#setup-guide-text').value === SETUP.buildFile };
      if (d.guide.trim().length < 200 && d.description.trim().length < 15) return setupMessage(L('Please paste the guide or describe the build briefly.'));
      SETUP.running = true; busy(b);
      setupMessage(L('The AI is reading the guide, usually 30 to 90 seconds'), 'thinking');
      try { await setField(d); } finally { SETUP.running = false; }
      return renderSetup();
    }
    if (a === 'to-ai') return showAiStep();
    if (a === 'no-ai') { await api('/api/ai', { action: 'decline' }); await poll(true); await loadSetup(); return setupGo(SETUP.step + 1); }
    if (a === 'build-by-hand') {
      const chosen = name => [...document.querySelectorAll(`#setup input[name="${name}"]:checked`)].map(x => x.value);
      await setField({ action: 'build_by_hand', name: $('#setup-build-name').value, weapons: chosen('setup-weapon'), focus: chosen('setup-focus') });
      return setupGo(SETUP.step + 1);
    }
    if (a === 'mode') { await setField({ action: 'mode', on: !SETUP.st.mode }); return renderSetup(); }
    if (a === 'same') { await setField({ action: 'same_slot', slot: b.dataset.slot }); return renderSetup(); }
    if (a === 'clear') { await setField({ action: 'clear_slot', slot: b.dataset.slot }); return renderSetup(); }
    if (a === 'confirm') { await setField({ action: 'confirm', id: b.dataset.id }); return setupGo(SETUP.step + 1); }
    if (a === 'quests-until') { await setField({ action: 'quests_until', act: +b.dataset.act }); return renderSetup(); }
    if (a === 'screenshot') {
      if (!await aiReady()) return;
      const picture = await chooseScreenshot(L('It should show the whole character panel of the game.'));
      if (!picture) return;
      busy(b); $('#setup-shot').innerHTML = L('<span class="thinking">The AI is reading the screenshot</span>');
      try {
        const r = await api('/api/ai/screenshot', picture, $('#setup-shot'));
        const w = r.values, ru = w.resi_uncapped || w.resi || {};
        if (w.is_character_panel === false) { $('#setup-shot').innerHTML = L('<span class="warning">According to the AI, this picture does not show the character panel.</span>'); return; }
        for (const [f, v] of Object.entries({ level: w.level, str: w.str, dex: w.dex, int: w.int, life: w.life, es: w.es, mana: w.mana, spirit: w.spirit, ...ru })) {
          const inp = $(`#setup-content input[data-value="${f}"]`);
          if (inp && v != null) inp.value = v;
        }
        Object.assign(SETUP, { source: r.source, place: w.place, placeAct: w.act });
        $('#setup-shot').innerHTML = L('<span class="good">Read in. Please check briefly, then click “Apply”.</span>');
      } finally { busy(b, false); }
      return;
    }
    if (a === 'sync') {
      const d = setupPanel(f => { const v = $(`#setup-content input[data-value="${f}"]`).value; return v === '' ? null : wholeAmount(v) ?? +v; });
      if ([d.str, d.dex, d.int].some(x => x == null)) return setupMessage(L('Strength, dexterity and intelligence are required.'));
      busy(b);
      await api('/api/sync', d);
      await loadSetup();
      return setupGo(SETUP.step + 1);
    }
  } catch (err) { setupMessage(esc(err.message)); busy(b, false); if (!$('#setup-message')) showMessage(err.message); }
});

// Gear step: update the slots live while items are copied in the game
setInterval(async () => {
  if ($('#setup').hidden || SETUP_STEPS[SETUP.step] !== 'gear' || SETUP.new) return;
  try {
    const old = JSON.stringify(SETUP.st.gear) + SETUP.st.mode;
    await loadSetup();
    if (JSON.stringify(SETUP.st.gear) + SETUP.st.mode !== old) renderSetup();
  } catch { /* next round */ }
}, 1500);
