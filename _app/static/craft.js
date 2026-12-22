'use strict';
// From your stash: what can be made of an item, step by step, and what every modifier would bring (crafts.py on the server). Without an AI.
//   craftBox('loot', id, short)   the folded line for a card. It only asks while it is open
//   window.loadCraft()            the same for what you wear, in the character tab

const CRAFTS = new Map();  // the last answers, so a card that is drawn again does not jump
const craftOne = s => s.kinds.length > 1 ? L('Adds a random modifier') : s.kinds[0] === 'prefix' ? L('Adds a random prefix') : L('Adds a random suffix');
const CRAFT_SAYS = {
  rune: s => s.first ? L`For a socket, which you can make with an ${esc(G(s.first))}` : L('For the empty socket'),
  socket: () => L('Adds a socket for a rune'),
  essence: s => s.mods.length > 1 ? L('Makes it rare and adds one of these. What it has stays') : L('Makes it rare and adds exactly this. What it has stays'),
  upgrade: () => L('Raises one modifier of your choice by one tier at the Reforging Bench. This works once, then the item is fractured'),
  transmute: () => L('Makes it magic with a random modifier'),
  augment: craftOne,
  regal: () => L('Makes it rare and adds a random modifier. What it has stays'),
  alchemy: s => s.sort === 'loses' ? L('Makes it rare with four new modifiers. What it has is lost') : L('Makes it rare with four random modifiers'),
  exalt: craftOne,
  desecrate: s => s.sort === 'loses' ? L('Removes a random modifier. For it you choose one of three at the Well of Souls') : L('Adds a modifier, you choose one of three at the Well of Souls'),
  perfect: () => L('Removes a random modifier and adds exactly this'),
  forgemark: () => L('Replaces a modifier of your choice with a random one at the Reforging Bench. Then the item is fractured'),
  chaos: () => L('Removes a random modifier and adds a random one. The one that goes can come back with another tier'),
  annul: () => L('Removes a random modifier'),
  divine: () => L('Rolls the values of its modifiers again, within their ranges. They can get lower'),
  fracture: () => L('Locks a random modifier for good'),
  chance: () => L('Makes it unique or destroys it'),
  vaal: () => L('Changes it unpredictably and corrupts it. After that, hardly anything on it can be changed'),
};
// Bad luck. what: the modifier that would be missed most, with its effect
const CRAFT_WORST = {
  open: () => L('Worst case: a modifier that does not help you, and its place is taken.'),
  alchemy: s => s.sort === 'loses' ? L('Worst case: everything it has is gone, and the new modifiers do not help you.') : L('Worst case: four modifiers that do not help you.'),
  chaos: (s, what) => L`Worst case: you lose ${what} and get a modifier that does not help you.`,
  perfect: (s, what) => L`Worst case: you lose ${what}.`,
  annul: (s, what) => L`Worst case: you lose ${what}.`,
  forgemark: () => L('Worst case: a modifier that does not help you, and it stays for good.'),
  fracture: () => L('Worst case: the wrong modifier stays for good.'),
  divine: () => L('Worst case: every value drops to the lowest of its range.'),
  chance: () => L('Worst case: the item is gone.'),
  vaal: () => L('Worst case: it is worse than before, and you can hardly repair it.'),
};
// The same in a few words, for the line of a folded step. cost: what goes with the modifier that would be missed most
const CRAFT_RISK = {
  alchemy: s => s.sort === 'loses' ? L('costs everything it has') : '',
  forgemark: () => L('costs a modifier of your choice'),
  fracture: () => L('can lock the wrong modifier'),
  divine: () => L('values can drop'),
  chance: () => L('can destroy it'),
  vaal: () => L('can make it worse for good'),
};
const CRAFT_OMEN = {
  prefix: () => L('only a prefix'), suffix: () => L('only a suffix'), two: () => L('two modifiers at once'), 'most prefixes': () => L('as many prefixes as possible'), 'most suffixes': () => L('as many suffixes as possible'),
  'removes prefix': () => L('removes only a prefix'), 'removes suffix': () => L('removes only a suffix'), 'removes lowest': () => L('removes the modifier with the lowest level'),
  'takes two': () => L('removes two modifiers'), 'not destroyed': () => L('the item is not destroyed'), 'any unique': () => L('a random unique item of the same class'), 'always changes': () => L('it always changes something'),
  'only implicit': () => L('only the implicit modifiers change'), sanctify: () => L('it sanctifies the item'),
};
const CRAFT_SORTS = [['sure', () => L('Certain')], ['open', () => L('Random, but nothing is lost')], ['loses', () => L('Random, and it can get worse')], ['ruin', () => L('Can ruin the item')]];
const CRAFT_ROWS = 4;

function craftBox(from, id, short) {
  if (!short) return '';
  const key = `${from}:${id}`, names = short.names, first = [names.slice(0, 3).map(n => esc(G(n))).join(', ') + (names.length > 3 ? ` +${names.length - 3}` : ''),
    short.runes ? L`Runes (${short.runes})` : ''].filter(Boolean).join(' · ');
  return `<details class="more crafting" data-craft="${esc(key)}" ${stayOpen('craft-' + key)}><summary>${L`From your stash: ${first}`}</summary><div class="craft-body">${CRAFTS.has(key) ? craftHtml(CRAFTS.get(key)) : ''}</div></details>`;
}
const craftText = t => t.split(' / ').map(z => esc(range(G(z)))).join('<br>');
const craftOrb = o => `${iconImg([o.name], 'mini-image')}<b>${esc(G(o.name))}</b> <span class="quiet">(${fmt(o.amount)}${o.least ? ', ' + L`tiers from level ${o.least}` : ''})</span>`;

function craftRow(m, better) {
  const say = m.effect ? wantedShort(m.effect, '') : '';
  return `<div class="craft-row${m.effect && m.value < .5 ? ' quiet' : ''}"><span>${m.kind === 'rune' ? craftOrb(m) + '<br>' : ''}${m.old ? `<span class="quiet">${withRange(G(m.old))} →</span> ` : ''}${craftText(m.text)}${m.weakest ? `<span class="craft-weak">${L`weakest: ${esc(range(m.weakest.split(' / ').map(G).join(' / ')))}`}</span>` : ''}` +
    `${m.better && !better ? ` <span class="craft-better">${L('then better than yours')}</span>` : ''}</span><span class="want-effect small">${say}</span></div>`;
}
function craftStep(s, d) {
  const numbers = s.mods.some(m => m.effect), sure = s.sort === 'sure' || s.do === 'perfect', texts = JSON.stringify(s.mods.map(m => m.text));
  const same = !sure && s.mods.length && d.steps.slice(0, d.steps.indexOf(s)).find(x => x.sort !== 'sure' && JSON.stringify(x.mods.map(m => m.text)) === texts);
  if (same) return craftFrame(s, d, `<div class="small quiet">${L`The same modifiers can come as with ${esc(G(same.orbs[0].name))}.`}</div>`);
  const rows = numbers ? s.mods.slice().sort((a, b) => (b.value ?? -1) - (a.value ?? -1)) : s.mods, draw = list => list.map(m => craftRow(m, d.better)).join('');
  const useful = numbers && !sure ? rows.filter(m => m.value >= .5) : rows, shown = numbers || sure ? useful.slice(0, CRAFT_ROWS) : [], rest = useful.slice(shown.length);
  // Bad luck belongs to it, so the rest is listed as well. Path of Building does not see every use, for example more rarity, so it is not called useless
  const useless = numbers && !sure ? rows.filter(m => m.effect && m.value < .5) : [], unknown = numbers && !sure && !d.pending ? rows.filter(m => !m.effect) : [];
  const fold = (name, title, list) => list.length ? `<details class="more" ${stayOpen(`craft-${d.key}-${s.do}-${s.orbs[0]?.name || ''}-${name}`)}><summary>${title}</summary>${draw(list)}</details>` : '';
  const count = !numbers || sure || d.pending ? '' : `<div class="small">${useful.length ? L`${rows.length} modifiers can come, ${useful.length} of them help your build noticeably.` : L('Nothing that can come helps your build noticeably.')}</div>`;
  const gross = count && useful.length && s.loses.length ? `<div class="small quiet">${L('What you lose is not deducted from these numbers.')}</div>` : '';
  const secret = ['forgemark', 'vaal'].includes(s.do) ? `<div class="small">${L('The app does not know what can come here.')}</div>` : '';
  return craftFrame(s, d, secret + count + gross + draw(shown) +
    fold('more', shown.length ? L`${rest.length} more` : L('What can come'), rest) + fold('useless', L`Hardly changes your numbers (${useless.length})`, useless) + fold('unknown', L`Without a number (${unknown.length})`, unknown));
}
// One line for a step: what it can bring and what it can cost. The rest is folded: what it does, what can come (inside), what can go and which omens fit
function craftFrame(s, d, inside) {
  const loses = s.loses.slice().sort((a, b) => (s.choose ? (b.value ?? 0) - (a.value ?? 0) : (a.value ?? 0) - (b.value ?? 0)));
  const body = `<div class="small quiet">${CRAFT_SAYS[s.do](s)}.${s.unsure ? ' ' + L('The app does not know every modifier of the item, so check in the game whether it works.') : ''}</div>` + inside +
    (loses.length ? `<div class="small craft-loses">${s.choose ? L('You give one of these away:') : s.do === 'alchemy' ? L('Lost:') : L('One of these can go:')} ${loses.map(m => `${withRange(m.text.split(' / ').map(G).join(' / '))}${m.effect && Math.abs(m.value) >= .5 ? ` (${wantedLoss(m.effect)})` : ''}`).join(' · ')}</div>` : '') +
    craftWorst(s, loses) + s.omens.map(o => `<div class="small quiet">${L`With ${esc(G(o.name))} (${fmt(o.amount)}): ${CRAFT_OMEN[o.does]()}`}</div>`).join('');
  return `<details class="craft-step" ${stayOpen(`craft-${d.key}-step-${s.do}-${s.orbs[0]?.name || ''}`)}><summary><span>${s.orbs.map(craftOrb).join(' · ') || `<b>${L('Runes')}</b> <span class="quiet">(${s.mods.length})</span>`}</span>` +
    `<span class="craft-sum small">${craftSum(s, loses)}</span></summary><div class="craft-inside">${body}</div></details>`;
}
function craftSum(s, loses) {
  const known = s.mods.filter(m => m.effect), best = known.slice().sort((a, b) => b.value - a.value)[0], helps = known.filter(m => m.value >= .5).length, random = s.sort !== 'sure' && s.do !== 'perfect';
  const gain = best?.value >= .5 ? wantedShort(best.effect, '').split(' · ')[0] : '', worst = loses[0];
  const risk = CRAFT_RISK[s.do]?.(s) || (!loses.length ? '' : worst.effect && worst.value <= -.5 ? L`can cost ${wantedLoss(worst.effect)}` : L('a modifier can go'));
  return [gain && (s.mods.length > 1 ? L`can bring ${gain}` : gain), random && known.length ? `<span class="quiet">${L`${helps} of ${s.mods.length} help`}</span>` : '', ].filter(Boolean).map(z => `<span>${z}</span>`).join('') + (risk ? `<span class="craft-cost craft-risk">${risk}</span>` : '');
}
function craftWorst(s, loses) {
  const say = CRAFT_WORST[s.do] || (s.do === 'desecrate' && s.loses.length ? CRAFT_WORST.chaos : s.sort === 'open' ? CRAFT_WORST.open : null), m = loses[0];
  const what = m ? `<b>${withRange(m.text.split(' / ').map(G).join(' / '))}</b>${m.effect && Math.abs(m.value) >= .5 ? ` (${wantedLoss(m.effect)})` : ''}` : '';
  return say ? `<div class="small craft-worst">${say(s, what)}</div>` : '';
}
// What goes with a modifier: the largest loss in a few words
function wantedLoss(e) {
  const damage = Math.min(0, ...e.skills.filter(s => !s.minion && 'hit' in s).map(pobTotal)), hits = pobSurvive(e);
  return damage <= hits ? L`Damage ${percentSpan(Math.round(damage))}` : L`Largest hits ${percentSpan(Math.round(hits))}`;
}
function craftHtml(d) {
  if (d.error) return infoBox([esc(LS(d.error))]);
  const waiting = d.pending ? L('<div class="quiet small thinking">Path of Building 2 is calculating …</div>') : '';
  const way = d.way.length ? `<div class="small quiet">${L`To six modifiers: ${d.way.map(w => `${w.need}× ${esc(G(w.name))} <span class="${w.has < w.need ? 'minus' : ''}">(${L`you have ${fmt(w.has)}`})</span>`).join(' → ')}`}</div>` : '';
  const numbers = d.steps.some(s => s.mods.some(m => m.effect));
  return way + CRAFT_SORTS.map(([sort, title]) => {
    const steps = d.steps.filter(s => s.sort === sort), most = s => Math.max(-1, ...s.mods.map(m => m.value ?? -1));
    const list = (sort === 'sure' ? steps.sort((a, b) => most(b) - most(a)) : steps).map(s => craftStep(s, d)).join('');  // what is certain can be compared
    if (!list) return '';
    return `<div class="craft-group ${sort}"><h5>${title()}</h5>${list}</div>`;
  }).join('') + waiting +
    `<div class="small quiet">${L`The numbers are for the best tier at item level ${d.level}. How likely each modifier is, the app does not know.`}${d.other_weapon ? ' ' + L('There are no numbers, because it is another kind of weapon than yours.') : ''}</div>` +
    (numbers ? pobNote() : '');
}
function askCraft(box) {
  const key = box.dataset.craft, [from, ...id] = key.split(':'), tab = box.closest('.tab').id;
  const show = d => {
    d.key = key;
    CRAFTS.set(key, d);
    $$(`[data-craft="${CSS.escape(key)}"] > .craft-body`).forEach(el => { el.innerHTML = craftHtml(d); });
  };
  pobPoll('craft ' + key, () => `/api/craft?from=${from}&id=${encodeURIComponent(id.join(':'))}`, tab, show, true);
}
document.addEventListener('toggle', e => { if (e.target.dataset?.craft && e.target.open) askCraft(e.target); }, true);

window.loadCraft = async () => {
  if (!$('#craft-part').open) return;
  const d = await api('/api/craft');
  $('#craft-worn').innerHTML = d.slots.map(s => `<div class="craft-worn"><div><b>${esc(LS(s.label))}</b> <span class="quiet small">${esc(G(s.item))}</span></div>${craftBox('worn', s.slot, s.short)}</div>`).join('') ||
    `<div class="quiet small">${L('Nothing in your stash works on what you wear. Copy your currency and runes with Ctrl+Alt+C, then the app knows them.')}</div>`;
};
$('#craft-part').addEventListener('toggle', () => window.loadCraft());
