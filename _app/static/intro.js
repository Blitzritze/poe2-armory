'use strict';
// The introduction. A tour through the whole app, offered after the first character has been created, and a short word on a feature that is switched
// on for the first time. The app opens nothing by itself, no tab and nothing that is folded up: it lights it up and waits for the click. What has
// been opened stays open until the tab changes, so that nothing on the page moves without a click.
// The tour shows an example character, so that there is something to see everywhere. For that the page is loaded again at its start and at its end,
// with “armory-tour” in the storage of this window: {from: 'settings' or '', back: where the page was, at: the step}. See TOUR in app.js.
// The server knows what has already been there (introduction.py), for browser and overlay together.
//   introState(j.introduction)   with every state from the server: begins by itself if there is something to show
//   introOffer(before)           after a character has been created, only once: asks whether somebody wants the tour. before() is called if it begins
//   introTour()                  from the settings: choose where to begin
//   introReady()                 the page has loaded everything

const INTRO = { dialog: null, steps: [], at: 0, tour: false, timer: null, state: null, over: false, opened: new Map(), had: new Set(), top: null, goal: null };  // had: shown on this page, an answer that was on its way may not know it yet
const introHas = f => !!INTRO.state?.active.includes(f);
const introShows = f => !!TOUR || introHas(f);  // the example has an AI and Path of Building 2, whether you use them or not
const introLater = f => TOUR && !introHas(f) && L('This is optional. You can set it up at any time in the settings.');
const introOverlay = () => document.documentElement.classList.contains('overlay');  // this page is the overlay
const introKey = () => `<kbd>${esc((INTRO.state?.key || 'F2').replace('Control', L('Ctrl')).replace('Shift', L('Shift')).replace(/\+/g, ' + '))}</kbd>`;
const introTab = t => `#tabs [data-tab="${t}"]`;
const introName = t => (t ? $(`${introTab(t)} .lbl${t === 'advisor' ? (introShows('ai') ? '[data-ai]' : '[data-no-ai]') : ''}`).textContent : L('Outside of the tabs'));
const introWindow = id => () => $(id)?.closest('.window') || $(id);
const introMode = id => () => $(id)?.closest('.mode');
const introRow = (left, [name, what], right = '') => `<div class="intro-row">${left}<span><b>${name}</b><span class="quiet small">${what}</span></span>${right}</div>`;
const introMessage = k => introRow('', INTRO_MESSAGES[k], `<button type="button" class="button small" data-example="${k}">${L('Show')}</button>`);
const EXAMPLE = '#loot-list .loot-card';  // the first one, that is the example

// What each tab is for, before you open it
const INTRO_TABS = {
  loot: () => L('Every item that you copy in the game appears here.'),
  character: () => L('Your gear, your values and what you could improve.'),
  campaign: () => L('What to do next, quest rewards and search strings.'),
  endgame: () => L('Everything for maps. Have a look, even if you are not there yet.'),
  skills: () => L('Your skill gems with their supports.'),
  tree: () => L('Your passives next to the tree of your guide.'),
  stash: () => L('Your currency, runes and essences.'),
  advisor: () => L('Your questions to the AI, and your goals.'),
  archive: () => L('What has happened so far.'),
  settings: () => L('Here you switch everything on and off.'),
};
// target: what is lit up. open: what has to be clicked first, one after the other, with a sentence for that if there is one. more: sentences for features that are switched on.
// maybe: left out if it is not there, because its data is missing
const INTRO_STEPS = {
  example: () => ({ target: ['.profile-row'], title: L`This is ${`<b>${esc(S.char.name)}</b>`}`, text: L('The tour shows you this example character, so that you see everything once. Your own character is back as soon as the tour is over.'),
    more: [L('You open the tabs yourself. You can stop at any time and go on later in the settings.')] }),
  start: () => ({ title: L('Introduction to the app'), text: L('Where do you want to begin? From there it goes on to the end. You see an example character, yours is back after the tour.'),
    extra: `<div class="intro-from">${introChapters().map(t => `<button type="button" class="button small${t === (INTRO.state.place || INTRO.steps[1].slice(5)) ? ' gold' : ''}" data-from="${t}">${esc(introName(t))}</button>`).join('')}</div>`,
    more: [INTRO.state.place && L`Last time you stopped at <b>${esc(introName(INTRO.state.place))}</b>.`] }),

  loot: () => ({ tab: 'loot', target: [EXAMPLE], title: L('Copy an item in the game'),
    text: L('Point at an item and press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd>, and it appears here. The newest one is at the top.') }),
  tiers: () => ({ tab: 'loot', target: [EXAMPLE + ' .tt'], title: L('How good are its modifiers?'),
    text: L('<b>P</b> is a prefix, <b>S</b> a suffix. <b>T6/8</b> means tier 6 of 8, and T1 is the best.'),
    more: [L('Green is the best an item of this level can have. This ring has two of them, only its last suffix could be better.')] }),
  answer: () => ({ tab: 'loot', target: [EXAMPLE + ' .variant'], title: L('The short answer'),
    text: L('The first line says what the item brings and what it costs, compared with what you wear. Below it are the most important values. If it fits several slots, there is an answer for each.'),
    more: [L('With Path of Building 2 you also see how your damage changes.')] }),
  numbers: () => ({ tab: 'loot', target: [EXAMPLE + ' .all-numbers'],
    open: [[EXAMPLE + ' .all-numbers', L('Much of the app is folded up, so that you see the most important things first. A click opens it, another one closes it.')]], title: L('All numbers'),
    text: L('The whole comparison, folded up at first: green is better, red is worse. It also has your resistances now and in the next act.') }),
  craft: () => ({ tab: 'loot', target: [EXAMPLE + ' .crafting'], open: [EXAMPLE + ' .loot-extra', EXAMPLE + ' .crafting'], title: L('What can you make of it?'),
    text: L('Under <b>More</b> the app shows what works on this item with the currency in your stash, from certain to risky. In every step you see what can come and what can go wrong.') }),
  odds: () => ({ tab: 'loot', maybe: true, target: [EXAMPLE + ' .craft-group.loses .craft-step'], open: [EXAMPLE + ' .craft-group.loses .craft-step'], title: L('What can come?'),
    text: L('The modifiers that can come, each with its chance, and below them what can go.'),
    more: [L('The chances are estimates of the community from Early Access, not numbers of the game.')] }),
  ask: () => ({ tab: 'loot', target: [EXAMPLE + ' [data-action="ai"]'], title: L('Ask the AI'),
    text: L('It gets exactly these numbers, knows your build and gives you a verdict with reasons. That takes a moment, you can keep playing in the meantime.'),
    more: [L('Its verdict then stands above the comparison, here it is <b>Equip</b>.'), introLater('ai')] }),
  decide: () => ({ tab: 'loot', target: [EXAMPLE + ' .loot-foot'], title: L('What happens to the item?'),
    extra: [[L('Equip', 'button'), L('you have put it on in the game')], [L('Keep'), L('it is in your stash for later')], [L('Archive', 'button'), L('you do not need it')]].map(x => introRow('', x)).join(''),
    text: L('Tell the app what you do with it in the game:') }),
  warned: () => ({ tab: 'loot', target: [EXAMPLE + ' ~ .loot-card .comparison'], title: L('When something does not fit'),
    text: L('These boots need more Dexterity than the character has, so the app warns you. It also tells you if another item would stop working.'),
    more: [L('They are from a vendor. Then you decide whether you have bought them.')] }),
  waystone: () => ({ tab: 'loot', target: [EXAMPLE + ' ~ .loot-card ~ .loot-card .comparison'], title: L('Waystones too'), text: L('For a waystone you see at once whether its modifiers are dangerous for your build.') }),
  kept: () => ({ tab: 'loot', target: ['#kept'], title: L('Kept items'), text: L('Your items for later. The app tells you as soon as you can wear one of them and it is better than your gear.') }),

  loot_all: () => ({ tab: 'loot', target: ['#tab-loot > .window-bar'], open: ['#loot-extra'], title: L('Everything at once'), text: L('With <b>Archive all</b> under <b>More</b> you clear the loot when you are done with it.'),
    more: [L('<b>Check all with AI</b> gives you a verdict on all new items together.')] }),

  gear: () => ({ tab: 'character', target: [() => $$('#inventory, #charm-slots')], title: L('What you wear'), text: L('Point at an item to see it. <b>I</b> and <b>II</b> switch between your weapon sets. As soon as you equip something in the loot, it is here.'),
    more: [L('The app works out your charm slots by itself. If that is wrong, set them below.')] }),
  character: () => ({ tab: 'character', target: [introWindow('#stands-out')], title: L('What stands out'),
    text: L('Where you are weak at the moment: low resistances, what falls in the next act, requirements that are only just met, and empty slots.') }),
  values: () => ({ tab: 'character', target: [introWindow('#char-panel')], title: L('Resistances and values'),
    text: L('Below every resistance you see what is left of it in the next act, because the penalty grows. After a level, a quest or new gear the app calculates your values again. The changed ones are blue.'),
    more: [L('If something is different in the game, correct it with <b>Update values</b>.')] }),
  pob: () => ({ tab: 'character', target: ['.pob-window'], title: L('Damage and the largest hits'),
    text: L('Here you see your damage and the largest hits you survive. Items, skills and passives also show what they change about that.'),
    more: [L('These numbers are calculations, not facts.'), introLater('pob')] }),
  guide_gear: () => ({ tab: 'character', target: ['#guide-gear-part'], open: ['#guide-gear-part'], title: L('Gear according to the guide'), text: L('What your guide recommends for your act. The app reads it from the build file of the guide.') }),
  gear_gives: () => ({ tab: 'character', target: ['[data-open="build"]'], open: ['[data-open="build"]'], title: L('What your gear gives'),
    text: L('What all your items give together, and which requirements are the tightest. So you know what you can take off without losing the use of something else.') }),
  wanted: () => ({ tab: 'character', target: ['#wanted-part'], open: ['#wanted-part'], title: L('What to look for'), text: L('The modifiers that would help you most, slot by slot. Click a slot to see more, and to get a search string for vendors.') }),
  craft_worn: () => ({ tab: 'character', target: ['#craft-part'], open: ['#craft-part'], title: L('What you can craft with your stash'),
    text: L('The crafting help for everything you wear: every item that you could improve with your currency, runes or essences, and how.'),
    more: [L('For that the app has to know your stash. More about it in the Stash tab.')] }),
  char_more: () => ({ tab: 'character', target: ['.char-head'], open: ['#char-extra'], title: L('Level, act and what is under “More”'), text: L('Level and act come from the game log by themselves. Under <b>More</b> there is:'),
    extra: [[L('Read screenshot'), L('the AI enters your values for you')], ['Path of Building 2', L('takes over your whole character from an export code')], [L('Overwrite gear'), L('every item you copy replaces the one you wear')]].map(x => introRow('', x)).join('') }),

  camp_head: () => ({ tab: 'campaign', target: ['#camp-head'], title: L('Where you are'), text: L('Area, act, level and deaths come from the game log. If there is a reward in your area that you do not have yet, it is here too.') }),
  campaign: () => ({ tab: 'campaign', target: [introWindow('#camp-now')], title: L('What to do next'), text: L('What helps you most at the moment, each with its reason. <b>Later</b> hides a step for a while.') }),
  log_quests: () => ({ tab: 'campaign', target: [introWindow('#quests')], title: L('Quest rewards'),
    text: L('Everything that stays for good: resistances, Spirit, Life and passive points. Tick off what you have, then the app counts it. <b>★</b> is what your guide takes, and <b>All quests</b> opens the complete list of an act.'),
    more: [introHas('log_quests') && L('Quests with passive points are ticked off by themselves. The game does not report other rewards.')] }),
  death: () => ({ tab: 'campaign', target: ['#death-part'], open: ['#death-part', ['#death-help', L('Behind every <b>?</b> there is a short explanation.')]], title: L('What killed me?'), text: L('Take a screenshot of the Death Summary when you have died. The app reads it and tells you what would have helped.') }),
  search: () => ({ tab: 'campaign', target: [introWindow('#search-list')], title: L('Search strings'),
    text: L('Copy one and paste it into the search field of a vendor or of your stash in the game, and what you are looking for lights up. With <b>Build a search</b> you put your own together by clicking.') }),

  endgame: () => ({ tab: 'endgame', target: [introWindow('#eg-checks')], title: L('Ready for maps?'), text: L('The app checks your resistances, movement speed, level, ascendancy and passive points, and tells you what is still missing.') }),
  checklist: () => ({ tab: 'endgame', target: ['#eg-list-window'], title: L('Checklist'), text: L('The AI writes down what you should do before your first maps. Tick it off, or turn a point into a goal.') }),
  maps: () => ({ tab: 'endgame', target: [introWindow('#eg-map-now')], title: L('Map tracker'), text: L('Time, deaths and copied items for every map, from the game log. In your hideout and in towns the time stops.') }),
  waystones: () => ({ tab: 'endgame', target: [introWindow('#eg-rules')], open: ['[data-open="eg-rules"]'], title: L('Waystones'), text: L('Copy a waystone, and the app tells you whether it is dangerous for your build. The list shows what it looks for: red is dangerous, yellow needs care.') }),

  skills_guide: () => ({ tab: 'skills', target: ['.skills-top'], title: L('Does it match your guide?'), text: L('Here is what is different from your guide in your act: missing skills, missing supports and those that do not belong there.'),
    more: [L('With <b>Compare with guide</b> the AI tells you what to change first.')] }),
  skills: () => ({ tab: 'skills', target: ['#skills-list'], open: ['#skills-list .sk-row ~ .sk-row'], title: L('Your skills'), text: L('One line for every skill, with its level, its supports and the most useful hint. Click it for all suggestions.'),
    more: [L('You also see how much damage every support adds, and which one would add more.')] }),
  record: () => ({ tab: 'skills', target: ['#skills-mode'], title: L('Record your skills'), text: L('Switch on Gem mode and copy a skill gem in the skill panel of the game (G), then its supports. The next skill gem starts a new line.') }),

  tree: () => ({ tab: 'tree', target: ['.tree-area'], title: L('Your tree and the one of your guide'),
    text: L('<b>Current</b> is yours, <b>Target</b> the one of your guide, and <b>Comparison</b> shows both: you have the golden ones, the blue ones are missing, and the orange ones are not in the target. Click a passive to see the way to it.') }),
  tree_next: () => ({ tab: 'tree', target: ['.tree-sidebar'], open: ['#tree-tabs [data-tree-tab="next"]'], title: L('What next?'), text: L('Which points come next on the way to the target.'),
    more: [L('You also see what every point brings, and strong notables nearby.')] }),
  tree_diff: () => ({ tab: 'tree', target: ['.tree-sidebar'], open: ['#tree-tabs [data-tree-tab="diff"]'], title: L('Differences'), text: L('What you do not have yet, and what is not in the target.') }),
  tree_update: () => ({ tab: 'tree', target: ['.tree-sidebar'], open: ['#tree-tabs [data-tree-tab="update"]'], title: L('Update tree'),
    text: L('This is how your tree gets into the app: from the game log, a screenshot or a build file.'),
    more: [introHas('log_tree') && L('Points you set in the game appear here by themselves.')] }),
  log_tree: () => ({ tab: 'tree', target: ['.tree-sidebar'], title: L('Points from the game'),
    text: L('Set a point in the game, and it appears here by itself. If you take points back, the app asks you whether you confirmed that in the game.') }),

  stash: () => ({ tab: 'stash', target: ['.stash-frame'], title: L('Your stash'),
    text: L('Switch on <b>Stash mode</b> at the top and copy your currency, runes and essences in the game. The app uses them to show you what you can craft. What you do not have is dimmed.') }),

  advisor: () => ({ tab: 'advisor', target: ['.question-box'], title: L('Ask the AI'),
    text: L('It knows your gear, your passives, your guide and your goals. An answer takes a moment, you can keep playing in the meantime.'),
    more: [INTRO.tour ? introLater('ai') : L('You also find <b>Ask AI</b> at every item in the loot.')] }),
  answers: () => ({ tab: 'advisor', target: ['#ai-history'], title: L('Earlier answers'), text: L('Every answer stays here, also those about items. <b>⧉</b> opens an answer in a small window on top of the game, for example while you craft.') }),
  goals: () => ({ tab: 'advisor', target: [introWindow('#goals')], title: L('Goals'), text: L('Write down what you still want to do, and tick it off when it is done.'),
    more: [L('The AI gets your goals with every question.')] }),
  knows: () => ({ tab: 'advisor', target: ['.advisor > details'], open: ['.advisor > details'], title: L('What the AI knows about you'), text: L('The rules for your build and the knowledge about the game that it gets with every question.') }),

  archive: () => ({ tab: 'archive', target: ['.archive'], title: L('History and archive'), text: L('New levels, quests, and every item you have put on, kept or removed. On the left you find the items you have archived, day by day.') }),

  look: () => ({ tab: 'settings', target: [introWindow('#design-choice')], title: L('Look and language'), text: L('Two designs, one of them in seven colours, and eleven languages. The browser and the overlay each remember their own design.') }),
  set_ai: () => ({ tab: 'settings', target: ['#ai-window'], title: L('AI'), text: L('Choose here who answers your questions. The comparison and most of the app work without an AI.') }),
  set_log: () => ({ tab: 'settings', target: [introWindow('#log-settings')], title: L('From the game log'),
    text: L('If you like, the app takes over passive points and ticks off quests by itself. Both are off at first, because the game log does not say everything.') }),
  set_pob: () => ({ tab: 'settings', target: [introWindow('#pob-settings')], title: 'Path of Building 2', text: L('A free program of the community. If you have it, the app calculates what items, passives and supports change about your damage.') }),
  set_overlay: () => ({ tab: 'settings', target: ['#ov-panel', '#ov-elsewhere'], title: L('Overlay'),
    text: introOverlay() ? L('Its key, how see-through it is, the card after copying, the quest tracker, and whether it makes room for the windows of the game.') : L('Its key, the card after copying and the quest tracker are in the settings of the overlay itself.') }),
  set_data: () => ({ tab: 'settings', target: [introWindow('#version-choice')], title: L('Version and data'), text: L('Updates, new patches and the game data. When a patch is out, the AI can evaluate it for your build. If something does not work, the <b>Self-test</b> finds out why. You can also see this tour here again.') }),

  profiles: () => ({ target: ['.profile-row'], title: L('Your characters'), text: L('Here you switch between your characters or set up a new one. Each has its own gear, tree and stash.') }),
  logger: () => ({ target: ['#logger'], title: L('Is copying switched on?'), text: L('As long as this light is on, the app takes over what you copy with <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd>. It only looks while the game is in front.') }),
  modes: () => ({ target: [() => $$('.status .mode')], title: L('Where does a copied item go?'), text: L('Normally into the loot. These switches at the top change that:'),
    extra: ['vendor', 'keep', 'stash', 'gem'].map(m => introRow($(`#${m}-mode`).nextElementSibling.outerHTML, INTRO_MODES[m])).join('') }),
  overlay: () => ({ target: ['#ov-buttons'], title: L('The overlay'), text: L`${introKey()} opens and closes it while the game is in front. With the pin it stays open, and next to it are the settings.` }),
  overlay_there: () => ({ title: L('Also on top of the game'), text: L`Press ${introKey()} while you play, and the same app opens on top of the game.` }),
  messages: () => ({ title: L('Messages on top of the game'), text: L('They appear while you play, and never take the keyboard or mouse away from the game. Try them:'),
    extra: INTRO.state.examples.map(introMessage).join('') }),
  answered: () => ({ title: L('You do not have to wait'), text: L('As soon as the AI has answered, a message appears on top of the game. Try it:'), extra: introMessage('ai') }),
  room: () => ({ tab: 'settings', target: ['#ov-room-more'], title: L('Make room for the game'),
    text: L('Open your inventory in the game: everything on top of the game disappears, and comes back when you close it. Here you choose for which windows.') }),
  overwrite: () => ({ target: ['#gear-switch'], title: L('Overwrite gear'), text: L('Every item you copy now replaces the one you wear in its slot. Switch it off here when you are done, otherwise loot replaces your gear.') }),
  vendor: () => ({ target: [introMode('#vendor-mode')], title: L('Vendor mode'), text: L('Copy what a vendor offers. The app compares it as something you could buy. Switch it off when you leave the vendor.') }),
  keep: () => ({ target: [introMode('#keep-mode')], title: L('Keep mode'), text: L('Copy gear from your stash, and it goes straight to <b>Kept</b> in the loot tab. The app tells you when you can wear it and it is better.') }),
  stash_mode: () => ({ target: [introMode('#stash-mode')], title: L('Stash mode'), text: L('Copy currency, runes and essences in your stash. The amount goes to the stash tab.') }),
  gem: () => ({ target: [introMode('#gem-mode')], title: L('Gem mode'), text: L('Copy a skill gem in the skill panel (G), then its supports. The next skill gem starts a new group in the skills tab.') }),
  end: () => ({ title: L('That is it, have fun!'), text: L('You can see the tour or a part of it again at any time, in the settings under <b>Version and data</b>.'),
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
const INTRO_FEATURES = { ai: ['advisor', 'answered'], pob: ['pob', 'wanted'], log_tree: ['log_tree'], log_quests: ['log_quests'], room: ['room'], overlay: ['overlay', 'messages'], endgame: ['endgame', 'maps', 'waystones'],
  gear: ['overwrite'], vendor: ['vendor'], keep: ['keep'], stash: ['stash_mode'], gem: ['gem'] };
const introOff = () => [[!introHas('ai'), L('AI')], [!introHas('pob'), 'Path of Building 2'], [S.game?.log && !introHas('log_tree'), L('Take over points from the game')],
  [S.game?.log && !introHas('log_quests'), L('Tick off quests with passive points by itself')]].filter(([x]) => x).map(([, name]) => `<b>${name}</b>`);

function tourSteps() {
  return ['loot', 'tiers', 'answer', 'numbers', 'craft', 'odds', 'ask', 'decide', 'warned', 'waystone', 'kept', 'loot_all',
    'gear', 'character', 'values', 'pob', 'guide_gear', 'gear_gives', 'wanted', 'craft_worn', 'char_more',
    'camp_head', 'campaign', 'log_quests', 'death', 'search', 'endgame', 'checklist', 'maps', 'waystones', 'skills_guide', 'skills', 'record', 'tree', 'tree_next', 'tree_diff', 'tree_update', 'stash',
    'advisor', 'answers', 'goals', 'knows', 'archive', 'look', 'set_ai', 'set_log', 'set_pob', 'set_overlay', 'set_data',
    'profiles', 'logger', 'modes', introOverlay() ? 'overlay' : introHas('overlay') && 'overlay_there', INTRO.state.examples.length > 0 && 'messages', 'end'].filter(Boolean);
}
// Only what fits this page: the window of the overlay and its settings are not in the browser
const introNew = () => (INTRO.state?.new || []).filter(f => !INTRO.had.has(f) && (introOverlay() || !['overlay', 'room'].includes(f)));
const featureSteps = list => [...new Set(list.flatMap(f => INTRO_FEATURES[f]))].filter(s => INTRO.state.examples.includes({ messages: 'level', answered: 'ai' }[s]) || !['messages', 'answered'].includes(s));
// Before the first step of every tab comes “open:<tab>”, and before a step with something to open “click:<step>:<which>”. A step without a tab can be shown anywhere
const introIsClick = s => /^(open|click):/.test(s);
const introTabOf = s => (s.startsWith('open:') ? s.slice(5) : INTRO_STEPS[s.replace(/^click:|:\d+$/g, '')]().tab || '');
const introClickOf = s => { const [, id, n] = s.split(':'), step = INTRO_STEPS[id](), [q, hint] = [step.open[n]].flat(); return { step, q, hint, before: step.open.slice(0, n) }; };
function withTabs(steps) {
  let now = '';
  return steps.flatMap(s => { const t = introTabOf(s), opens = t && t !== now; now = t || now; return [...(opens ? ['open:' + t] : []), ...(INTRO_STEPS[s]().open || []).map((q, i) => `click:${s}:${i}`), s]; });
}
const INTRO_FIRST = ['example', 'start'];  // before the first tab
const introChapters = () => [...new Set(INTRO.steps.filter(s => !INTRO_FIRST.includes(s)).map(introTabOf))];

window.introState = j => {
  if (!j) return;
  INTRO.state = j;
  const hints = $('[data-intro-hints]');
  if (hints) hints.checked = j.hints;
  if (INTRO.dialog || TOUR || !document.hasFocus() || document.querySelector('dialog[open], body.setup-open')) return;  // only in the window somebody is working in, browser and overlay can both be open
  if (j.tour) window.introOffer();
  else if (introNew().length) {
    const list = introNew();
    list.forEach(f => INTRO.had.add(f));
    introSend({ seen: list });
    introBegin(withTabs(featureSteps(list)), false);
  }
};
const introSend = d => api('/api/introduction', d).then(j => { INTRO.state = j; });
window.introTour = (from = 'settings') => {
  sessionStorage.setItem('armory-tour', JSON.stringify({ from, back: location.hash }));
  history.replaceState(null, '', location.pathname + location.search + '#character');
  location.reload();
};
window.introOffer = async before => {
  if (!INTRO.state?.offer || INTRO.had.has('tour') || document.querySelector('dialog[open]')) return;
  INTRO.had.add('tour');
  const setup = !!before;
  const answer = await runDialog(L`<h3>Would you like to see the app first?</h3><p>The tour shows you everything once, with an example character. Then you set up your own.</p>` +
    `<div class="intro-choice"><button class="button gold" value="tour">${L('Start the tour')}<span class="small">${L('Recommended')}</span></button><button class="button" value="own">${setup ? L('Set up my character') : L('Not now')}</button></div>` +
    L`<p class="quiet small">You can start the tour again at any time, in the settings under <b>Version and data</b>.</p>`, d => { d.dataset.stay = ''; });
  await introTold();
  if (answer !== 'tour') return;
  before?.();
  introTour('');
};

// The page of the tour. Until everything is there it only says so, because nobody should click anything in the meantime
if (TOUR) {
  const wait = document.createElement('dialog');
  wait.className = 'ask';
  wait.setAttribute('aria-label', L('One moment …'));
  wait.innerHTML = `<div class="window"><h3>${L('One moment …')}</h3><p id="intro-wait"></p><progress max="100"></progress><div class="button-group"><button type="button" class="button" value="go" hidden>${L('Start anyway')}</button><button type="button" class="button" value="end">${L('Not now')}</button></div></div>`;
  let here = false, go = false;
  const begin = () => {
    if (!here || !go || INTRO.dialog || !INTRO.state) return;
    wait.remove();
    const steps = [TOUR.from ? 'start' : 'example', ...withTabs(tourSteps())];
    introBegin(steps, true, Math.max(0, steps.indexOf(TOUR.at)));
  };
  const look = async () => {
    if (go) return;
    const d = await api('/api/loading').catch(() => null), open = d ? d.parts.filter(p => ['tree', 'game_data'].includes(p.id) && ['waiting', 'working'].includes(p.state)) : [];
    if (d?.running && open.length) {  // without them the example is only half there
      $('#intro-wait').textContent = L('The app is loading the passive tree and the data of the game. The tour begins by itself.');
      wait.querySelector('progress').value = loadingPercent(open.map(p => ({ ...p, weight: 1 })));
      wait.querySelector('[value="go"]').hidden = false;
      INTRO.waited = true;
      setTimeout(look, 1000);
    } else if (INTRO.waited) location.reload();  // so that every part of the page has the new data
    else { go = true; begin(); }
  };
  wait.addEventListener('click', e => { const v = e.target.closest('button')?.value; if (v === 'go') { go = true; begin(); } else if (v === 'end') introLeave(); });
  wait.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); introLeave(); } });
  document.body.append(wait);
  wait.showModal();
  window.introReady = () => { here = true; begin(); };
  look();
}
// Back to the own character
function introLeave() {
  sessionStorage.removeItem('armory-tour');
  history.replaceState(null, '', location.pathname + location.search + (TOUR.back || '#character'));
  location.reload();
}

function introBegin(steps, tour, at = 0) {
  if (!steps.length) return;
  const d = document.createElement('dialog');
  d.className = 'intro';
  d.innerHTML = '<svg aria-hidden="true"><defs><mask id="intro-mask"><rect width="100%" height="100%" fill="#fff"/><g fill="#000"></g></mask></defs><rect width="100%" height="100%" class="intro-dark" mask="url(#intro-mask)"/><g class="intro-ring"></g></svg>' +
    '<button type="button" class="intro-hit" data-intro="open" hidden></button><div class="intro-box window" role="document"></div>';
  Object.assign(INTRO, { dialog: d, steps, at, tour, goal: null, still: false, back: at > 0 });
  d.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); introEnd(); } });  // only ends the introduction, the overlay stays
  d.addEventListener('close', () => INTRO.dialog === d && introEnd());  // it can come late, when the next one is already open
  d.addEventListener('click', introClick);
  document.body.append(d);
  d.showModal();
  addEventListener('resize', introPlace);
  addEventListener('scroll', introMoves, true);
  addEventListener('scrollend', introStops, true);
  INTRO.watch = new ResizeObserver(introHold);  // is called before the page is drawn, so nobody sees it move
  INTRO.timer = setInterval(introTick, 250);  // the page draws its parts again now and then, and they load
  introShow();
}
function introEnd() {
  const d = INTRO.dialog, id = INTRO.steps[INTRO.at];
  if (!d || INTRO.over) return;
  if (INTRO.tour) {  // the dialog stays until the page is loaded again
    INTRO.over = true;
    const told = INTRO_FIRST.includes(id) ? null : introSend({ place: id === 'end' ? '' : introTabOf(id) }).catch(() => {});
    Promise.race([told, new Promise(done => setTimeout(done, 1500))]).then(introLeave);
    return;
  }
  INTRO.dialog = null;
  INTRO.opened.clear();  // what is open in this tab stays open, the user has opened it
  INTRO.watch.disconnect();
  clearInterval(INTRO.timer);
  removeEventListener('resize', introPlace);
  removeEventListener('scroll', introMoves, true);
  removeEventListener('scrollend', introStops, true);
  d.close(); d.remove();  // not only when the browser reports that it is closed: in a window in the background that comes late
  introRoom(false);
}
// From now on the tour counts as shown, together with every feature in it. Whoever does not want it does not get them one by one instead
function introTold() {
  const list = INTRO.state.active.filter(f => ['ai', 'pob', 'log_tree', 'log_quests', 'endgame', ...(introOverlay() ? ['overlay', 'room'] : [])].includes(f));
  INTRO.had = new Set(['tour', ...list]);
  return introSend({ seen: list, tour: true }).catch(() => {});
}
function introClick(e) {
  const b = e.target.closest('button'), id = INTRO.steps[INTRO.at];
  if (INTRO.over) return;
  if (!b) { if (!INTRO.tour && INTRO.steps.length === 1 && !e.target.closest('.intro-box')) introEnd(); return; }
  if (b.dataset.example) { introSend({ example: b.dataset.example }).catch(err => showMessage(err.message)); return; }
  if (b.dataset.intro === 'end') { introEnd(); return; }
  if (INTRO_FIRST.includes(id)) introTold();
  INTRO.still = id.startsWith('click:');
  if (id.startsWith('open:')) { if (b.dataset.intro === 'open') $(introTab(introTabOf(id))).click(); }
  else if (b.dataset.intro === 'open') {
    const { q } = introClickOf(id), line = introOpener(q), was = line.getBoundingClientRect().top;
    introOpen(q);
    const moved = introSeen(line) && !line.closest('header') ? line.getBoundingClientRect().top - was : 0;
    if (Math.abs(moved) > 1) introArea().scrollTop += moved;  // what has been clicked stays under the mouse
  }
  if ('from' in b.dataset) introGo(INTRO.steps.findIndex((s, i) => i && introTabOf(s) === b.dataset.from), 1);
  else if (b.dataset.intro === 'skip') introGo(introNextTab(), 1);
  else introGo(INTRO.at + (b.dataset.intro === 'back' ? -1 : 1), b.dataset.intro === 'back' ? -1 : 1);
}
const introNextTab = () => { const t = introTabOf(INTRO.steps[INTRO.at]), i = INTRO.steps.findIndex((s, k) => k > INTRO.at && introTabOf(s) !== t); return i < 0 ? INTRO.steps.length : i; };
// To another step. There is nothing to click if it is already open or not there, and on the way back nobody has to click again
function introGo(to, way) {
  const passes = s => {
    if (!s) return false;
    if (s.startsWith('open:')) return way < 0 || $('#tab-' + introTabOf(s)).classList.contains('active');
    if (s.startsWith('click:')) { const { q } = introClickOf(s); return way < 0 || introIsOpen(q) || !introSeen(introOpener(q)); }
    return !!INTRO_STEPS[s]().maybe && !introAll(INTRO_STEPS[s]().target[0]).length;
  };
  while (passes(INTRO.steps[to])) to += way;
  if (to >= INTRO.steps.length) return introEnd();
  if (to < 0) return;
  Object.assign(INTRO, { at: to, back: way < 0 });
  introShow();
}

function introShow() {
  const id = INTRO.steps[INTRO.at], opens = id.startsWith('open:'), clicks = id.startsWith('click:'), waits = opens || clicks, step = clicks ? id.split(':')[1] : id, tab = introTabOf(id), last = INTRO.at === INTRO.steps.length - 1;
  const box = INTRO.dialog.querySelector('.intro-box'), first = INTRO_FIRST.includes(id), texts = INTRO.steps.filter(x => !introIsClick(x) && !INTRO_FIRST.includes(x));
  if (tab && !opens && !$('#tab-' + tab).classList.contains('active')) showTab(tab);  // only on the way back
  introFold();
  if (INTRO.tour) sessionStorage.setItem('armory-tour', JSON.stringify({ ...TOUR, at: id }));  // if the page is loaded again, it goes on here
  introRoom(true);
  const s = opens ? introOpens(tab) : clicks ? introClicks(id) : INTRO_STEPS[id](), more = (s.more || []).filter(Boolean), chapter = texts.filter(x => introTabOf(x) === tab);
  Object.assign(INTRO, { target: s.target || [], open: (s.open || []).map(q => [q].flat()[0]), clicks, until: Date.now() + 2500, size: '' });
  const count = !INTRO.tour ? L('New for you') : first ? '' : opens ? esc(introName(tab)) : `${esc(introName(tab))} · ${L`${chapter.indexOf(step) + 1} of ${chapter.length}`}`;
  const back = INTRO.steps.slice(0, INTRO.at).some(x => texts.includes(x));
  const button = (what, text, cls = '') => `<button type="button" class="button ${cls}" data-intro="${what}"${cls === 'gold' ? ' data-first' : ''}>${text}</button>`;
  const buttons = id === 'start' ? '' : opens && !INTRO.tour ? button('end', L('No, thanks')) :
    (INTRO.tour && tab ? button('skip', L('Skip this tab'), 'intro-skip') : '') + (back ? button('back', L('Back')) : '') + (waits ? '' : button('next', last ? L('Got it') : L('Next'), 'gold'));
  box.innerHTML = `${INTRO.tour && !first ? `<div class="intro-bar"><i style="width:${Math.round(100 * INTRO.at / (INTRO.steps.length - 1))}%"></i></div>` : ''}<div class="intro-count small"><span>${count}</span>` +
    `<button type="button" class="intro-x" data-intro="end" title="${esc(L('Close'))}" aria-label="${esc(L('Close'))}">×</button></div><h3 id="intro-title">${s.title}</h3><p>${s.text}</p>${s.extra ? `<div class="intro-list">${s.extra}</div>` : ''}` +
    `${more.map(t => `<p>${t}</p>`).join('')}${buttons ? `<div class="button-group">${buttons}</div>` : ''}`;
  INTRO.dialog.setAttribute('aria-labelledby', 'intro-title');
  INTRO.dialog.classList.toggle('waits', waits);
  const hit = INTRO.dialog.querySelector('.intro-hit');
  hit.hidden = !waits;
  if (waits) hit.setAttribute('aria-label', s.name);
  if (INTRO.tour && id === 'endgame' && !INTRO.had.has(id)) { INTRO.had.add(id); introSend({ seen: [id] }).catch(() => {}); }  // no need to explain it again when the character gets there
  introUnfold();
  INTRO.watch.disconnect();
  const page = document.querySelector('.tab.active');
  if (page) INTRO.watch.observe(page);
  if (!introScroll()) introGlide();  // the light moves on to the next part, unless the page moves
  introPlace();
  INTRO.top = introTop();
  (waits ? hit : box.querySelector('[data-first], .gold') || box.querySelector('button')).focus({ preventScroll: true });
}
function introOpens(tab) {
  const name = `<b>${esc(introName(tab))}</b>`, next = INTRO_STEPS[INTRO.steps.slice(INTRO.at).find(x => !introIsClick(x))]();
  return { target: [introTab(tab)], name: introName(tab), title: INTRO.tour ? L`Open ${name}` : next.title, text: INTRO.tour ? INTRO_TABS[tab]() : L`Click on ${name} to see it.`, more: [INTRO.tour && L`Click on ${name}, it is lit up.`] };
}
function introClicks(id) {
  const { step, q, hint, before } = introClickOf(id), name = introLabel(introOpener(q));
  return { target: [() => introOpener(q)], open: before, name, title: step.title, text: L`Click on ${`<b>${esc(name)}</b>`} to open it.`, more: [hint] };
}

// What can be opened: a fold, something behind “More” or “?”, or one of several buttons that share a place
const introSeen = e => !!e?.getClientRects().length;
const introAll = t => [typeof t === 'function' ? t() : $(t)].flat().filter(introSeen);
const introIsOpen = q => { const e = $(q); return !!e && (e.tagName === 'DETAILS' ? e.open : e.tagName === 'BUTTON' ? e.classList.contains('active') : !e.hidden); };
const introOpener = q => { const e = $(q); return !e || e.tagName === 'BUTTON' ? e : e.tagName === 'DETAILS' ? e.querySelector('summary') : $(`[data-more="${e.id}"]`); };
// What is written on it, without what is only true at the moment: the first text, up to a colon
function introLabel(e) {
  const texts = e ? document.createTreeWalker(e, NodeFilter.SHOW_TEXT) : null;
  while (texts?.nextNode()) { const t = texts.currentNode.data.trim(); if (t) return t.split(/[:：]/)[0].trim(); }
  return '';
}
function introOpen(q) {
  const e = $(q), one = introOpener(q);
  if (!introSeen(one)) return;
  if (!INTRO.opened.has(q)) INTRO.opened.set(q, { tab: one.closest('.tab'), before: e.tagName === 'BUTTON' ? e.parentElement.querySelector('.active') : null });
  one.click();
}
// Lists are drawn anew and may have lost it, and on the way back everything is open at once
function introUnfold() {
  for (const q of INTRO.open) if (!introIsOpen(q) && (INTRO.back || INTRO.opened.has(q))) introOpen(q);
}
// It was not there yet when its turn came, because it was still loading: then the click comes now
function introLate() {
  const n = INTRO.clicks ? -1 : INTRO.open.findIndex(q => !introIsOpen(q) && introSeen(introOpener(q)));
  if (n < 0) return false;
  Object.assign(INTRO, { at: INTRO.steps.indexOf(`click:${INTRO.steps[INTRO.at]}:${n}`), still: false });
  introShow();
  return true;
}
// Closes it again as soon as the tab is out of sight
function introFold() {
  for (const [q, { tab, before }] of [...INTRO.opened].reverse()) {
    if (!tab || tab.classList.contains('active')) continue;
    const e = $(q);
    if (before) before.click();
    else if (e?.tagName === 'DETAILS') e.open = false;
    else if (e && !e.hidden) introOpener(q)?.click();
    INTRO.opened.delete(q);
  }
}
function introTick() {
  introUnfold();
  if (introLate()) return;
  const part = introParts().at(-1), r = part && introRect(part), size = r ? `${Math.round(r.right - r.left)} ${Math.round(r.bottom - r.top)}` : '';
  if (size !== INTRO.size && Date.now() < INTRO.until) introScroll();  // it has just loaded
  INTRO.size = size;
  introHold();
}
// Every part is a list of elements that are lit up together, without those that are not visible in this layout
const introParts = () => INTRO.target.map(introAll).filter(p => p.length);
const introRect = part => { const all = part.map(e => e.getBoundingClientRect()), f = (how, side) => Math[how](...all.map(r => r[side])); return { left: f('min', 'left'), top: f('min', 'top'), right: f('max', 'right'), bottom: f('max', 'bottom') }; };

// Where the box fits next to a part: below, beside or above. null: nowhere
function introBeside(r) {
  const W = innerWidth, H = innerHeight, gap = 14, box = INTRO.dialog.querySelector('.intro-box'), w = box.offsetWidth, h = box.offsetHeight, inside = (x, from, to) => Math.max(from, Math.min(to, x));
  const middle = inside((r.l + r.r - w) / 2, 12, W - w - 12), beside = inside(r.t, 12, H - h - 12);
  if (r.b + gap + h < H - 8) return [middle, r.b + gap];
  if (r.r + gap + w < W - 8) return [r.r + gap, beside];
  if (r.l - gap - w > 8) return [r.l - gap - w, beside];
  if (r.t - gap - h > 8) return [middle, r.t - gap - h];
  return null;
}
const introHole = r => ({ l: Math.max(4, r.left - 6), t: Math.max(4, r.top - 6), r: Math.min(innerWidth - 4, r.right + 6), b: Math.min(innerHeight - 4, r.bottom + 6) });

// --- The page moves before a click, never because of it ---

const introArea = () => (introOverlay() ? $('main') : document.scrollingElement);
// Free space below the page, so that even its last line can get to the top. At the end the page moves back gently
function introRoom(on) {
  const page = document.documentElement, area = introArea();
  clearTimeout(INTRO.leaving);
  if (on || !page.classList.contains('intro-room')) { page.classList.toggle('intro-room', on); return; }
  const gone = () => page.classList.remove('intro-room'), to = area.scrollHeight - area.clientHeight - parseFloat(getComputedStyle($('main'), '::after').height);
  if (INTRO.dialog || !(area.scrollTop > to)) return gone();
  area.scrollTo({ top: Math.max(0, to), behavior: introCalm() ? 'auto' : 'smooth' });
  INTRO.leaving = setTimeout(gone, 700);
}
const introCalm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
// Moves the page if the part is not in view or leaves no room for the box. true: it moves
function introScroll() {
  let part = introParts().at(-1);
  if (!part) return false;
  const area = introArea(), head = $('header').getBoundingClientRect(), above = part[0].closest('header');  // the header of the classic design moves with the page
  const top = (introOverlay() ? area.getBoundingClientRect().top : getComputedStyle($('header')).position === 'sticky' ? head.bottom : 0) + 14, room = innerHeight - top;
  let r = introRect(part);
  if (above && (r.top >= 0 || introOverlay())) return false;
  if (INTRO.still && r.bottom > top && r.top < (INTRO.clicks ? top + room * .5 : innerHeight - 60)) return false;  // something has just been clicked, so everything stays where it is
  if (INTRO.clicks) {  // what opens grows downwards. So the whole part it belongs to goes to the top before the click
    const whole = introAll(introClickOf(INTRO.steps[INTRO.at]).step.target[0]);
    if (whole.length && r.top - introRect(whole).top < room * .3) r = introRect(whole);
  }
  if (r.top >= top - 4 && (INTRO.clicks ? r.top < top + room * .2 : r.bottom <= innerHeight - 4 && introBeside(introHole(r)))) return false;
  const to = above ? 0 : Math.max(0, Math.min(area.scrollHeight - area.clientHeight, area.scrollTop + r.top - top));
  if (Math.abs(to - area.scrollTop) < 2) return false;
  INTRO.goal = introCalm() ? null : to;
  INTRO.dialog.classList.remove('glide');
  area.scrollTo({ top: to, behavior: introCalm() ? 'auto' : 'smooth' });
  clearTimeout(INTRO.arrives);
  INTRO.arrives = setTimeout(introStops, 1500);  // for browsers that do not report the end, and if somebody scrolls in between
  return true;
}
const introTop = () => { const part = introParts().at(-1); return part && !part[0].closest('header') ? introRect(part).top : null; };
function introMoves() {
  if (!INTRO.dialog) return;
  INTRO.top = introTop();
  introPlace();
}
function introStops(e) {
  if (!INTRO.dialog || INTRO.goal === null || (e && Math.abs(introArea().scrollTop - INTRO.goal) > 2)) return;  // the end of another one, for example of the step before
  clearTimeout(INTRO.arrives);
  INTRO.goal = null;
  if (Date.now() < INTRO.until) introScroll();  // something above it may have loaded in the meantime
  introMoves();
}
// Something above the part has got larger or smaller, for example because its numbers have arrived. The part stays where it is
function introHold() {
  if (!INTRO.dialog) return;
  const top = introTop();
  if (INTRO.goal === null && top !== null) {
    if (INTRO.top !== null && Math.abs(top - INTRO.top) > 1) introArea().scrollTop += top - INTRO.top;
    INTRO.top = introTop();
    introGlide();
  }
  introPlace();
}
function introGlide() {
  INTRO.dialog.classList.add('glide');
  clearTimeout(INTRO.glides);
  INTRO.glides = setTimeout(() => INTRO.dialog?.classList.remove('glide'), 340);
}
// Lights up the parts and puts the box next to the last one, at the bottom if there is no room. While the page moves, the box already goes to where it will be
function introPlace() {
  if (!INTRO.dialog) return;
  const box = INTRO.dialog.querySelector('.intro-box'), rects = introParts().map(introRect), holes = rects.map(introHole).filter(r => r.r > r.l && r.b > r.t);
  for (const g of INTRO.dialog.querySelectorAll('svg g')) {
    while (g.children.length > holes.length) g.lastChild.remove();
    holes.forEach((r, i) => {
      const e = g.children[i] || g.appendChild(document.createElementNS('http://www.w3.org/2000/svg', 'rect')), at = `x:${r.l}px;y:${r.t}px;width:${r.r - r.l}px;height:${r.b - r.t}px;rx:10px`;
      if (e.dataset.at !== at) e.style.cssText = e.dataset.at = at;
    });
  }
  const way = INTRO.goal === null ? 0 : INTRO.goal - introArea().scrollTop, there = rects.at(-1), r = there && introHole({ ...there, top: there.top - way, bottom: there.bottom - way }), w = box.offsetWidth, h = box.offsetHeight;
  const [x, y] = !r ? [(innerWidth - w) / 2, (innerHeight - h) / 2] : introBeside(r) || [Math.max(12, Math.min(innerWidth - w - 12, (r.l + r.r - w) / 2)), innerHeight - h - 24];
  box.style.left = `${Math.round(x)}px`; box.style.top = `${Math.round(Math.max(8, y))}px`;
  const now = holes.at(-1);
  if (now) INTRO.dialog.querySelector('.intro-hit').style.cssText = `left:${now.l}px;top:${now.t}px;width:${now.r - now.l}px;height:${now.b - now.t}px`;
}

document.addEventListener('click', e => { if (e.target.closest('[data-intro=""]')) introTour(); });
document.addEventListener('change', e => { if ('introHints' in (e.target.dataset || {})) introSend({ hints: e.target.checked }).catch(err => showMessage(err.message)); });
