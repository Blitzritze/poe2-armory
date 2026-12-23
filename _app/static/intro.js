'use strict';
// The introduction. A tour through the app after the first character has been set up, and a short word on a feature that is switched on for the
// first time. Both only show what is switched on. The server knows what has already been there (introduction.py), for browser and overlay together.
//   introState(j.introduction)   with every state from the server: begins by itself if there is something to show
//   introTour()                  from the settings: the tour once more

const INTRO = { dialog: null, steps: [], at: 0, tour: false, back: '', timer: null, state: null, had: new Set() };  // had: shown on this page, an answer that was on its way may not know it yet
const introHas = f => !!INTRO.state?.active.includes(f);
const introOverlay = () => document.documentElement.classList.contains('overlay');  // this page is the overlay
const introKey = () => esc((INTRO.state?.key || 'F2').replace('Control', L('Ctrl')).replace('Shift', L('Shift')).replace(/\+/g, ' + '));
const introTab = t => `#tabs [data-tab="${t}"]`;
const introWindow = id => () => $(id)?.closest('.window') || $(id);
const introMode = id => () => $(id)?.closest('.mode');
const introRow = (left, [name, what], right = '') => `<div class="intro-row">${left}<span><b>${name}</b><span class="quiet small">${what}</span></span>${right}</div>`;
const introMessage = k => introRow('', INTRO_MESSAGES[k], `<button type="button" class="button small" data-example="${k}">${L('Show')}</button>`);

// target: what is lit up, the last one is the important one. when: only shown if this is true. more: sentences for features that are switched on
const INTRO_STEPS = {
  welcome: () => ({ title: L('Welcome to PoE 2 Armory'), text: L('A short tour shows you what the app can do. You can see it again at any time in the settings.') }),
  loot: () => ({ tab: 'loot', target: [introTab('loot'), '#tab-loot'], title: L('Copy an item in the game'),
    text: L('Point at an item and press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd>. It appears here, and you see what gets better and what gets worse compared with what you wear.'),
    more: [introHas('ai') && L('With <b>Ask AI</b> you find out whether it is worth it for your build.')] }),
  character: () => ({ tab: 'character', target: [introTab('character'), introWindow('#stands-out')], title: L('Your character'),
    text: L('Your gear and your values. <b>What stands out</b> tells you where you are weak at the moment.'),
    more: [S.game?.log && L('Level and act come from the game log by themselves.')] }),
  pob: () => ({ tab: 'character', target: ['.pob-window'], title: 'Path of Building 2',
    text: L('Here you see your damage and the largest hits you survive. Items, skills and passives also show what they change about that.'),
    more: [L('These numbers are calculations, not facts.')] }),
  campaign: () => ({ tab: 'campaign', target: [introTab('campaign'), introWindow('#camp-now')], title: L('Campaign'),
    text: L('What to do next, quest rewards that stay for good, and search strings for vendors. After a death the app helps you find out what killed you.'),
    more: [introHas('log_quests') && L('Quests with passive points are ticked off by themselves.')] }),
  tree: () => ({ tab: 'tree', target: [introTab('tree'), '.tree-sidebar'], title: L('Passive Tree'),
    text: L('Your tree next to the one of your guide. <b>What next?</b> tells you which point to set next.'),
    more: [introHas('log_tree') && L('Points you set in the game appear here by themselves.')] }),
  skills: () => ({ tab: 'skills', target: [introTab('skills'), '#skills-list'], title: L('Skills'), text: L('Your skills with their supports. Switch on <b>Gem mode</b> and copy the gems in the game to record them.') }),
  stash: () => ({ tab: 'stash', target: [introTab('stash'), '.stash-frame'], title: L('Stash'), text: L('Your currency, runes and essences. The app uses them to show you what you can craft from an item.') }),
  advisor: () => ({ tab: 'advisor', target: [introTab('advisor'), '.question-box'], title: L('Ask the AI'),
    text: L('It knows your gear, your passives, your guide and your goals. An answer takes a moment, you can keep playing in the meantime.'),
    more: [!INTRO.tour && L('You also find <b>Ask AI</b> at every item in the loot.')] }),
  goals: () => ({ tab: 'advisor', target: [introTab('advisor'), introWindow('#goals')], title: L('Goals'), text: L('Write down what you still want to do. If you set up an AI later, you can also ask it questions here.') }),
  endgame: () => ({ tab: 'endgame', target: [introTab('endgame'), introWindow('#eg-checks')], title: L('Endgame'), text: L('Are you ready for maps? The app checks it, keeps track of your maps and tells you which waystones are dangerous for your build.') }),
  modes: () => ({ target: [() => $$('.status .mode')], title: L('Where does a copied item go?'), text: L('Normally into the loot. These switches at the top change that:'),
    extra: ['vendor', 'keep', 'stash', 'gem'].map(m => introRow($(`#${m}-mode`).nextElementSibling.outerHTML, INTRO_MODES[m])).join('') }),
  overlay: () => ({ target: ['#ov-buttons'], title: L('The overlay'), text: L`${`<kbd>${introKey()}</kbd>`} opens and closes it while the game is in front. With the pin it stays open, and next to it are the settings.` }),
  overlay_there: () => ({ title: L('Also on top of the game'), text: L`Press ${`<kbd>${introKey()}</kbd>`} while you play, and the same app opens on top of the game.` }),
  messages: () => ({ title: L('Messages on top of the game'), text: L('They appear while you play, and never take the keyboard or mouse away from the game. Try them:'),
    extra: INTRO.state.examples.map(introMessage).join('') }),
  answered: () => ({ title: L('You do not have to wait'), text: L('As soon as the AI has answered, a message appears on top of the game. Try it:'), extra: introMessage('ai') }),
  log_tree: () => ({ tab: 'tree', target: [introTab('tree'), '.tree-sidebar'], title: L('Points from the game'),
    text: L('Set a point in the game, and it appears here by itself. If you take points back, the app asks you whether you confirmed that in the game.') }),
  log_quests: () => ({ tab: 'campaign', target: [introTab('campaign'), introWindow('#quests')], title: L('Quests tick themselves off'),
    text: L('If a quest gives you passive points, the app ticks it off. The game does not report other rewards, please tick them off yourself.') }),
  room: () => ({ tab: 'settings', target: ['#ov-room-more'], title: L('Make room for the game'),
    text: L('Open your inventory in the game: everything on top of the game disappears, and comes back when you close it. Here you choose for which windows.') }),
  gear: () => ({ target: ['#gear-switch'], title: L('Overwrite gear'), text: L('Every item you copy now replaces the one you wear in its slot. Switch it off here when you are done, otherwise loot replaces your gear.') }),
  vendor: () => ({ target: [introMode('#vendor-mode')], title: L('Vendor mode'), text: L('Copy what a vendor offers. The app compares it as something you could buy. Switch it off when you leave the vendor.') }),
  keep: () => ({ target: [introMode('#keep-mode')], title: L('Keep mode'), text: L('Copy gear from your stash, and it goes straight to <b>Kept</b> in the loot tab. The app tells you when you can wear it and it is better.') }),
  stash_mode: () => ({ target: [introMode('#stash-mode')], title: L('Stash mode'), text: L('Copy currency, runes and essences in your stash. The amount goes to the stash tab.') }),
  gem: () => ({ target: [introMode('#gem-mode')], title: L('Gem mode'), text: L('Copy a skill gem in the skill panel (G), then its supports. The next skill gem starts a new group in the skills tab.') }),
  end: () => ({ tab: 'settings', target: [introTab('settings')], title: L('That is it, have fun!'),
    text: L('Here you switch features on and off, and you can see this tour again.'),
    more: [INTRO.state.hints && L('When you switch on a feature for the first time, the app explains it briefly.'), introOff().length && L`You can still switch on: ${introOff().join(', ')}`] }),
};
const INTRO_MODES = {
  vendor: [L('Vendor'), L('what a vendor offers')],
  keep: [L('Keep'), L('gear that is in your stash')],
  stash: [L('Stash'), L('currency, runes and essences')],
  gem: [L('Gem'), L('your skills and their supports')],
};
const INTRO_MESSAGES = {
  level: [L('Level-up'), L('which passive comes next')],
  card: [L('Copied item'), L('what gets better and what gets worse')],
  kept: [L('Kept item'), L('when you can wear it and it is better')],
  ai: [L('The AI is finished'), L('its answer in short, with a sound')],
  tracker: [L('Quest tracker'), L('rewards you can get in this act')],
};
// What belongs to a feature that has just been switched on
const INTRO_FEATURES = { ai: ['advisor', 'answered'], pob: ['pob'], log_tree: ['log_tree'], log_quests: ['log_quests'], room: ['room'], overlay: ['overlay', 'messages'], endgame: ['endgame'],
  gear: ['gear'], vendor: ['vendor'], keep: ['keep'], stash: ['stash_mode'], gem: ['gem'] };
const introOff = () => [[!introHas('ai'), L('AI')], [!introHas('pob'), 'Path of Building 2'], [S.game?.log && !introHas('log_tree'), L('Take over points from the game')],
  [S.game?.log && !introHas('log_quests'), L('Tick off quests with passive points by itself')]].filter(([x]) => x).map(([, name]) => `<b>${name}</b>`);

function tourSteps() {
  const messages = INTRO.state.examples.length > 0;
  return ['loot', 'character', introHas('pob') && 'pob', 'campaign', introHas('endgame') && 'endgame', 'tree', 'skills', 'stash', introHas('ai') ? 'advisor' : 'goals', 'modes',
    introOverlay() ? 'overlay' : introHas('overlay') && 'overlay_there', messages && 'messages', 'end'].filter(Boolean);
}
// Only what fits this page: the window of the overlay and its settings are not in the browser
const introNew = () => (INTRO.state?.new || []).filter(f => !INTRO.had.has(f) && (introOverlay() || !['overlay', 'room'].includes(f)));
const featureSteps = list => [...new Set(list.flatMap(f => INTRO_FEATURES[f]))].filter(s => INTRO.state.examples.includes({ messages: 'level', answered: 'ai' }[s]) || !['messages', 'answered'].includes(s));

window.introState = j => {
  if (!j) return;
  INTRO.state = j;
  const hints = $('[data-intro-hints]');
  if (hints && hints !== document.activeElement) hints.checked = j.hints;
  if (INTRO.dialog) {  // answered in the other window
    if (INTRO.steps[INTRO.at] === 'welcome' && !j.tour) introEnd();
    return;
  }
  if (!document.hasFocus() || document.querySelector('dialog[open], body.setup-open')) return;  // only in the window somebody is working in, browser and overlay can both be open
  if (j.tour && !INTRO.had.has('tour')) introBegin(['welcome', ...tourSteps()], true);
  else if (introNew().length) {
    const list = introNew();
    list.forEach(f => INTRO.had.add(f));
    introSeen(list);
    introBegin(featureSteps(list), false);
  }
};
const introSeen = (list, tour = false) => api('/api/introduction', { seen: list, tour }).then(j => { INTRO.state = j; }).catch(() => {});
window.introTour = () => { introBegin(tourSteps(), true); introTold(); };

function introBegin(steps, tour) {
  if (!steps.length) return;
  const d = document.createElement('dialog');
  d.className = 'intro';
  d.innerHTML = '<svg aria-hidden="true"><defs><mask id="intro-mask"><rect width="100%" height="100%" fill="#fff"/><g fill="#000"></g></mask></defs><rect width="100%" height="100%" class="intro-dark" mask="url(#intro-mask)"/><g class="intro-ring"></g></svg><div class="intro-box window" role="document"></div>';
  Object.assign(INTRO, { dialog: d, steps, at: 0, tour, back: $('#tabs button.active')?.dataset.tab || 'character' });
  d.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); introEnd(); } });  // only ends the introduction, the overlay stays
  d.addEventListener('close', introEnd);
  d.addEventListener('click', introClick);
  document.body.append(d);
  d.showModal();
  addEventListener('resize', introPlace);
  INTRO.timer = setInterval(introPlace, 250);  // the page draws its parts again now and then, and they load
  introShow();
}
function introEnd() {
  const d = INTRO.dialog;
  if (!d) return;
  if (INTRO.steps[INTRO.at] === 'welcome' && INTRO.state.tour) introTold();
  INTRO.dialog = null;
  clearInterval(INTRO.timer);
  removeEventListener('resize', introPlace);
  d.close(); d.remove();  // not only when the browser reports that it is closed: in a window in the background that comes late
  showTab(INTRO.tour && INTRO.steps[INTRO.at] === 'end' ? 'character' : INTRO.back);
}
// From now on the tour counts as shown, together with every feature in it. Whoever does not want it does not get them one by one instead
function introTold() {
  const list = INTRO.state.active.filter(f => ['ai', 'pob', 'log_tree', 'log_quests', 'endgame', ...(introOverlay() ? ['overlay', 'room'] : [])].includes(f));
  INTRO.had = new Set(['tour', ...list]);
  introSeen(list, true);
}
function introClick(e) {
  const b = e.target.closest('button');
  if (!b) { if (!INTRO.tour && INTRO.steps.length === 1 && !e.target.closest('.intro-box')) introEnd(); return; }
  if (b.dataset.example) { api('/api/introduction', { example: b.dataset.example }).catch(err => showMessage(err.message)); return; }
  if (b.dataset.intro === 'end') { introEnd(); return; }
  if (INTRO.steps[INTRO.at] === 'welcome') introTold();
  INTRO.at += b.dataset.intro === 'back' ? -1 : 1;
  if (INTRO.at >= INTRO.steps.length) { INTRO.at = INTRO.steps.length - 1; introEnd(); } else introShow();
}

function introShow() {
  const id = INTRO.steps[INTRO.at], s = INTRO_STEPS[id](), last = INTRO.at === INTRO.steps.length - 1, more = (s.more || []).filter(Boolean);
  if (s.tab && !$('#tab-' + s.tab).classList.contains('active')) showTab(s.tab);
  INTRO.target = s.target || [];
  const box = INTRO.dialog.querySelector('.intro-box');
  const first = INTRO.steps[0] === 'welcome' ? 1 : 0, count = !INTRO.tour ? L('New for you') : id === 'welcome' ? '' : L`${INTRO.at + 1 - first} of ${INTRO.steps.length - first}`;
  const buttons = id === 'welcome' ? L('<button class="button" data-intro="end">No, thanks</button><button class="button gold" data-intro="next" data-first>Show me around</button>')
    : `${INTRO.tour && !last ? L('<button class="button intro-skip" data-intro="end">Skip</button>') : ''}${INTRO.at > first ? L('<button class="button" data-intro="back">Back</button>') : ''}` +
      `<button class="button gold" data-intro="next" data-first>${last ? L('Got it') : L('Next')}</button>`;
  box.innerHTML = `${count ? `<div class="intro-count small">${count}</div>` : ''}<h3 id="intro-title">${s.title}</h3><p>${s.text}</p>${s.extra ? `<div class="intro-list">${s.extra}</div>` : ''}` +
    `${more.map(t => `<p>${t}</p>`).join('')}<div class="button-group">${buttons}</div>`;
  INTRO.dialog.setAttribute('aria-labelledby', 'intro-title');
  scrollTo(0, 0);
  const important = introParts().at(-1), r = important && introRect(important);
  if (r && r.bottom > innerHeight - 8 && r.bottom - r.top < innerHeight - 160) important[0].scrollIntoView({ block: 'center' });
  introPlace();
  box.querySelector('[data-first]').focus();
}
// Every part is a list of elements that are lit up together, without those that are not visible in this layout
const introParts = () => INTRO.target.map(t => [typeof t === 'function' ? t() : $(t)].flat().filter(e => e && e.getClientRects().length)).filter(p => p.length);
const introRect = part => { const all = part.map(e => e.getBoundingClientRect()), f = (how, side) => Math[how](...all.map(r => r[side])); return { left: f('min', 'left'), top: f('min', 'top'), right: f('max', 'right'), bottom: f('max', 'bottom') }; };

// Lights up the parts and puts the box next to the last one: where there is room, otherwise at the bottom
function introPlace() {
  if (!INTRO.dialog) return;
  const W = innerWidth, H = innerHeight, gap = 14, box = INTRO.dialog.querySelector('.intro-box');
  const holes = introParts().map(introRect).map(r => ({ l: Math.max(4, r.left - 6), t: Math.max(4, r.top - 6), r: Math.min(W - 4, r.right + 6), b: Math.min(H - 4, r.bottom + 6) })).filter(r => r.r > r.l && r.b > r.t);
  const shape = holes.map(r => `<rect x="${r.l}" y="${r.t}" width="${r.r - r.l}" height="${r.b - r.t}" rx="10"/>`).join('');
  const [mask, ring] = INTRO.dialog.querySelectorAll('svg g');
  if (mask.innerHTML !== shape) mask.innerHTML = ring.innerHTML = shape;
  const w = box.offsetWidth, h = box.offsetHeight, r = holes.at(-1), inside = (x, from, to) => Math.max(from, Math.min(to, x));
  let x = (W - w) / 2, y = (H - h) / 2;
  if (r) {
    const middle = inside((r.l + r.r - w) / 2, 12, W - w - 12), beside = inside(r.t, 12, H - h - 12);
    if (r.b + gap + h < H - 8) [x, y] = [middle, r.b + gap];
    else if (r.r + gap + w < W - 8) [x, y] = [r.r + gap, beside];
    else if (r.l - gap - w > 8) [x, y] = [r.l - gap - w, beside];
    else if (r.t - gap - h > 8) [x, y] = [middle, r.t - gap - h];
    else [x, y] = [middle, H - h - 24];  // it is nearly as large as the window
  }
  box.style.left = `${Math.round(x)}px`; box.style.top = `${Math.round(Math.max(8, y))}px`;
}

document.addEventListener('click', e => { if (e.target.closest('[data-intro=""]')) introTour(); });
document.addEventListener('change', e => { if ('introHints' in (e.target.dataset || {})) api('/api/introduction', { hints: e.target.checked }).then(j => { INTRO.state = j; }).catch(err => showMessage(err.message)); });
