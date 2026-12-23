'use strict';
// From your stash: what can be made of an item, step by step, and what every modifier would bring (crafts.py on the server). Without an AI.
//   craftBox('loot', id, short)   the folded line for a card. It only asks while it is open
//   window.loadCraft()            the same for what you wear, in the character tab

const CRAFTS = new Map();  // the last answers, so a card that is drawn again does not jump
const craftOne = s => s.kinds.length > 1 ? L('Adds a random modifier') : s.kinds[0] === 'prefix' ? L('Adds a random prefix') : L('Adds a random suffix');
const craftBench = () => L`You get the Reforging Bench from the quest “${esc(G('Forged in Blood'))}” in Act 1. An item can be reforged once, so mark everything you want to change before that. These modifiers are fractured afterwards`;
const CRAFT_SAYS = {
  rune: s => s.first ? L`For a socket, which you can make with an ${esc(G(s.first))}` : s.maybe ? L('The text of the item does not say whether a socket is still empty, so look in the game') : L('For the empty socket'),
  quality: s => L`Makes the modifiers of one type stronger. The values are for ${s.percent}% quality, and you may need several catalysts for that` + (s.replaces ? '. ' + L('Another type replaces the quality it has now') : ''),
  socket: () => L('Adds a socket for a rune'),
  essence: s => s.mods.length > 1 ? L('Makes it rare and adds one of these. What it has stays') : L('Makes it rare and adds exactly this. What it has stays'),
  upgrade: () => `${L('Raises a modifier of your choice by one tier at the Reforging Bench.')} ${craftBench()}`,
  transmute: () => L('Makes it magic with a random modifier'),
  augment: craftOne,
  regal: () => L('Makes it rare and adds a random modifier. What it has stays'),
  alchemy: s => s.stays ? L('Makes it rare with four modifiers. The fractured one stays, the others are new') : s.sort === 'loses' ? L('Makes it rare with four new modifiers. What it has is lost') : L('Makes it rare with four random modifiers'),
  exalt: craftOne,
  desecrate: s => s.sort === 'loses' ? L('Removes a random modifier. For it you choose one of three at the Well of Souls') : L('Adds a modifier, you choose one of three at the Well of Souls'),
  perfect: () => L('Removes a random modifier and adds exactly this'),
  forgemark: () => `${L('Replaces a prefix of your choice with a random prefix, or a suffix with a suffix, at the Reforging Bench.')} ${craftBench()}`,
  chaos: () => L('Removes a random modifier and adds a random one. The one that goes can come back with another tier'),
  bloodmark: () => `${L('Replaces a suffix of your choice with a random one of these at the Reforging Bench. Nothing else brings them, and an item can only have one.')} ${craftBench()}`,
  annul: () => L('Removes a random modifier'),
  sacrifice: s => s.mods.length ? L('Raises the modifier that the corruption has given it to this, and removes a random other one') : L('Raises the modifier that the corruption has given it, and removes a random other one. The app does not know to which values'),
  divine: () => L('Rolls the values of its modifiers again, within their ranges. They can get lower'),
  fracture: s => L`Locks a random modifier for good, each with a chance of about ${craftChance([1 / s.among, 1 / s.among])}`,
  chance: () => L('Makes it unique or destroys it'),
  vaal: () => L('Corrupts it. After that, hardly anything on it can be changed. Players report four results: nothing else happens, it gets a modifier that only corruption gives, its modifiers or their values change, or it gets one more socket. Nobody has published how likely they are'),
  cultivate: () => L('A corrupted Vaal Unique gets up to two other modifiers. Any other unique item becomes a random corrupted one of the same item class'),
  architect: () => L('Changes the corrupted item unpredictably or destroys it. Nobody has published how likely that is'),
};
// Bad luck. what: the modifier that would be missed most, with its effect. Empty if nobody knows which one that is
const CRAFT_WORST = {
  open: () => L('Worst case: a modifier that does not help you, and its place is taken.'),
  alchemy: s => s.stays ? L('Worst case: only the fractured modifier stays, and the new ones do not help you.') : s.sort === 'loses' ? L('Worst case: everything it has is gone, and the new modifiers do not help you.') : L('Worst case: four modifiers that do not help you.'),
  chaos: (s, what) => what && L`Worst case: you lose ${what} and get a modifier that does not help you.`,
  perfect: (s, what) => what && L`Worst case: you lose ${what}.`,
  annul: (s, what) => what && L`Worst case: you lose ${what}.`,
  sacrifice: (s, what) => what && L`Worst case: you lose ${what}.`,
  forgemark: () => L('Worst case: a modifier that does not help you, and it stays for good.'),
  bloodmark: () => L('Worst case: a modifier that does not help you, and it stays for good.'),
  fracture: () => L('Worst case: the wrong modifier stays for good.'),
  divine: () => L('Worst case: every value drops to the lowest of its range.'),
  chance: () => L('Worst case: the item is gone.'),
  vaal: () => L('Worst case: it is worse than before, and you can hardly repair it.'),
  cultivate: () => L('Worst case: this item is gone, and the new one does not help you.'),
  architect: () => L('Worst case: the item is gone.'),
};
// The same in a few words, for the line of a folded step. cost: what goes with the modifier that would be missed most
const CRAFT_RISK = {
  rune: s => s.maybe ? L('only if a socket is empty') : '',
  alchemy: s => s.sort !== 'loses' ? '' : s.stays ? L('costs everything except the fractured modifier') : L('costs everything it has'),
  forgemark: () => L('costs a modifier of your choice'),
  bloodmark: () => L('costs a suffix of your choice'),
  fracture: () => L('can lock the wrong modifier'),
  divine: () => L('values can drop'),
  chance: () => L('can destroy it'),
  vaal: () => L('can make it worse for good'),
  cultivate: () => L('can replace the whole item'),
  architect: () => L('can destroy it'),
};
const CRAFT_OMEN = {
  prefix: () => L('only a prefix'), suffix: () => L('only a suffix'), two: () => L('two modifiers at once'), 'most prefixes': () => L('as many prefixes as possible'), 'most suffixes': () => L('as many suffixes as possible'),
  'removes prefix': () => L('removes only a prefix'), 'removes suffix': () => L('removes only a suffix'), 'removes lowest': () => L('removes the modifier with the lowest level'),
  'takes two': () => L('removes two modifiers'), 'not destroyed': () => L('the item is not destroyed'), 'any unique': () => L('a random unique item of the same class'), 'always changes': () => L('it always changes something'),
  'only implicit': () => L('only the implicit modifiers change'), sanctify: () => L('it sanctifies the item'),
  'removes desecrated': () => L('removes only the desecrated modifier'), 'same type': () => L('the new modifier has the same type as one the item already has'),
  'uses quality': () => L('uses up the catalyst quality, and modifiers of its type get more likely'), 'choose again': () => L('you can have the three drawn again once'),
  'replaces all': () => L('replaces every modifier with up to six unrevealed ones and corrupts the item'), lord: o => L`a modifier of ${o.lord} is certain`,
  'replaces prefix': () => L('a random prefix goes, and you choose a new one for it'), 'replaces suffix': () => L('a random suffix goes, and you choose a new one for it'),
};
const CRAFT_SORTS = [['sure', () => L('Certain')], ['open', () => L('Random, but nothing is lost')], ['loses', () => L('Random, and it can get worse')], ['ruin', () => L('Can ruin the item')]];
const CRAFT_ROWS = 5;

function craftBox(from, id, short) {
  if (!short) return '';
  const key = `${from}:${id}`, names = short.names, first = [names.slice(0, 3).map(n => esc(G(n))).join(', ') + (names.length > 3 ? ` +${names.length - 3}` : ''),
    short.runes ? L`Runes (${short.runes})` : '', short.catalysts ? L`Catalysts (${short.catalysts})` : ''].filter(Boolean).join(' · ');
  return `<details class="more crafting" data-craft="${esc(key)}" ${stayOpen('craft-' + key)}><summary>${L`From your stash: ${first}`}</summary><div class="craft-body">${CRAFTS.has(key) ? craftHtml(CRAFTS.get(key)) : ''}</div></details>`;
}
const craftText = t => t.split(' / ').map(z => esc(range(G(z)))).join('<br>');
const craftNow = m => {  // “what it is now → what comes”, line by line
  const old = m.old.split(' / '), text = m.text.split(' / ');
  return old.length === text.length ? text.map((z, i) => `<span class="quiet">${withRange(G(old[i]))} →</span> ${craftText(z)}`).join('<br>') : craftText(m.text);
};
const craftOrb = o => `${iconImg([o.name], 'mini-image')}<b>${esc(G(o.name))}</b> <span class="quiet">(${fmt(o.amount)}${o.least ? ', ' + L`tiers from level ${o.least}` : ''})</span>`;

// How likely something is, from “at least” to “at most”. Both differ if nobody has estimated some of the modifiers yet. Only what is certain is called 100%
function craftChance(c) {
  if (!c) return '';
  const [low, high] = c.map(x => x >= .995 && x < 1 - 1e-9 ? Math.floor(x * 1000) / 10 : x >= .0995 ? Math.round(x * 100) : Math.round(x * 1000) / 10);
  return low === high ? (high || !c[1] ? `${fmt(high)}%` : `<${fmt(.1)}%`) : `${fmt(low)}–${fmt(high)}%`;
}
function craftRow(m, better) {
  const say = m.effect ? wantedShort(m.effect, '') : '';
  return `<div class="craft-row${m.effect && m.value < .5 ? ' quiet' : ''}"><span>${['rune', 'quality'].includes(m.kind) ? craftOrb(m) + '<br>' : ''}${m.old ? craftNow(m) : craftText(m.text)}${craftBetter(m, better)}</span><span class="want-effect small">${say}</span></div>`;
}
const craftBetter = (m, better) => m.better && !better ? ` <span class="craft-better">${L('then better than yours')}</span>` : '';
// A modifier that can come, with all its tiers inside: how likely, what, and what it changes
function craftMod(m, s, d) {
  const chance = x => x.chance ? x.estimated ? craftChance(x.chance) : '?' : '', cells = (x, text, effect) => `<span class="craft-chance">${chance(x)}</span><span>${text}</span><span class="want-effect small">${effect}</span>`;
  const tier = x => x.tier ? `<b class="quiet">T${x.tier}</b> ` : '', quiet = x => x.effect && x.value < .5 ? ' quiet' : '';
  const line = `${craftText(m.span)}${'n' in m ? ` <span class="craft-weak">${L('instead of the one you lose')}</span>` : ''}${craftBetter(m, d.better)}`;
  if (m.tiers.length === 1) return `<div class="craft-line${quiet(m)}">${cells(m, tier(m.tiers[0]) + line, m.effect ? wantedShort(m.effect, '') : '')}</div>`;
  const known = m.tiers.filter(x => x.effect).map(x => wantedParts(x.effect, '')), top = known.flat().sort((a, b) => b.order - a.order)[0];
  const values = top ? known.map(p => p.find(x => x.key === top.key) || { low: 0, high: 0 }) : [], low = Math.min(...values.map(v => v.low)), high = Math.max(...values.map(v => v.high));
  const effect = top ? top.say(low === high ? percentSpan(high) : `<span class="plus">+${low}–${high}%</span>`) : '';
  return `<details class="craft-mod${quiet(m)}" ${stayOpen(`craft-${d.key}-${s.do}-${s.orbs[0]?.name || ''}-${m.kind}-${m.span}`)}><summary class="craft-line">${cells(m, line, effect)}</summary>` +
    m.tiers.map(x => `<div class="craft-line craft-tier${quiet(x)}">${cells(x, tier(x) + craftText(x.text) + craftBetter(x, d.better), x.effect ? wantedShort(x.effect, '') : '')}</div>`).join('') + '</details>';
}
function craftStep(s, d) {
  if (!s.mods.some(m => m.tiers)) return craftFrame(s, d, (s.do === 'bloodmark' ? `<div class="small quiet">${L('There are no chances here, because it is not known how likely each one is.')}${s.mods.some(m => m.effect) ? ' ' + L('What you lose is not deducted from these numbers.') : ''}</div>` : '') + craftList(s, d, 'more', s.mods.slice().sort((a, b) => (b.value ?? -1) - (a.value ?? -1)), m => craftRow(m, d.better)));
  const numbers = s.mods.some(m => m.effect), helps = m => (m.tiers || [m]).some(x => x.value >= .5), likely = m => m.chance ? m.chance[1] : 0;
  const draw = m => craftMod(m.tiers ? m : { ...m, span: m.text, tiers: [m] }, s, d), rows = s.mods.slice().sort((a, b) => likely(b) - likely(a) || (b.value ?? -1) - (a.value ?? -1));
  const useful = numbers ? rows.filter(helps) : rows, useless = numbers ? rows.filter(m => !helps(m)) : [];  // bad luck belongs to it, so the rest is listed as well
  const count = !numbers || d.pending ? '' : `<div class="small">${useful.length ? L`${rows.length} modifiers can come, ${useful.length} of them help your build noticeably.` : L('Nothing that can come helps your build noticeably.')}</div>`;
  const gross = numbers && useful.length && s.loses.length ? `<div class="small quiet">${L('What you lose is not deducted from these numbers.')}</div>` : '';
  const why = s.do === 'desecrate' ? L('There are no chances here, because it is not known how the three are drawn.') : s.do === 'forgemark' ? L('There are no chances here, because it is not known how likely each one is.') : s.do === 'alchemy' && rows.some(m => m.chance) ? L('The chances say how likely a modifier is among the new ones.') : '';
  return craftFrame(s, d, count + gross + (why ? `<div class="small quiet">${why}</div>` : '') + craftList(s, d, 'more', useful, draw) +  // Path of Building does not see every use, for example more rarity, so it is not called useless
    (useless.length ? craftFold(s, d, 'useless', L`Hardly changes your numbers (${useless.length})`, useless.map(draw).join('')) : ''));
}
const craftFold = (s, d, name, title, inside) => `<details class="more" ${stayOpen(`craft-${d.key}-${s.do}-${s.orbs[0]?.name || ''}-${name}`)}><summary>${title}</summary>${inside}</details>`;
const craftList = (s, d, name, list, draw) => list.slice(0, CRAFT_ROWS).map(draw).join('') + (list.length > CRAFT_ROWS ? craftFold(s, d, name, L`${list.length - CRAFT_ROWS} more`, list.slice(CRAFT_ROWS).map(draw).join('')) : '');
// A folded step: how likely it helps, what it can bring and what it can cost. Inside: what it does, what can come, what can go and which omens fit
function craftFrame(s, d, inside) {
  const loses = s.loses.slice().sort((a, b) => (s.choose ? (b.value ?? 0) - (a.value ?? 0) : (a.value ?? 0) - (b.value ?? 0))), each = s.among || loses.length;
  const go = s.choose ? L('You give one of these away:') : s.do === 'alchemy' ? L('Lost:') : each > 1 ? L`One of these can go, each with a chance of about ${craftChance([1 / each, 1 / each])}:` : L('One of these can go:');
  const body = `<div class="small quiet">${CRAFT_SAYS[s.do](s)}.${s.unsure ? ' ' + L('The app does not know every modifier of the item, so check in the game whether it works.') : ''}</div>` + inside +
    (loses.length ? `<div class="small craft-loses">${go} ${loses.map(m => `${withRange(m.text.split(' / ').map(G).join(' / '))}${m.effect && Math.abs(m.value) >= .5 ? ` (${wantedLoss(m.effect)})` : ''}`).join(' · ')}</div>` : '') +
    craftWorst(s, loses) + s.omens.map(o => `<div class="small craft-omen">${iconImg([o.name], 'mini-image')}${L`With ${`<b>${esc(G(o.name))}</b>`} (${fmt(o.amount)}): ${CRAFT_OMEN[o.does](o)}`}${o.odds ? ` · ${craftOdds(o.odds, d)}` : ''}</div>${craftLord(s, o, d)}`).join('');
  return `<details class="craft-step" ${stayOpen(`craft-${d.key}-step-${s.do}-${s.orbs[0]?.name || ''}`)}><summary><span>${s.orbs.map(craftOrb).join(' · ') || `<b>${s.do === 'quality' ? L('Catalysts') : L('Runes')}</b> <span class="quiet">(${s.mods.length})</span>`}${craftOmens(s)}</span>` +
    `<span class="craft-sum small">${craftSum(s, d, loses)}</span></summary><div class="craft-inside">${body}</div></details>`;
}
// The omens that fit, already in the folded line, otherwise nobody looks for them
const craftOmens = s => s.omens.length ? `<span class="craft-omens small">+ ${s.omens.slice(0, 2).map(o => esc(G(o.name))).join(', ')}${s.omens.length > 2 ? ` +${s.omens.length - 2}` : ''}</span>` : '';
// The modifiers that an omen can bring, if it is one of an Abyssal Lord
function craftLord(s, o, d) {
  const his = o.lord ? s.mods.filter(m => m.lord === o.lord).sort((a, b) => (b.value ?? -1) - (a.value ?? -1)) : [];
  return his.length ? craftFold(s, d, `omen-${o.lord}`, L`Modifiers of ${o.lord} (${his.length})`, his.map(m => craftRow(m, d.better)).join('')) : '';
}
// “helps: 31%, worse: 0%”
const craftOdds = (o, d) => [o.helps[1] || !o.worse[1] ? L`helps: ${`<b><span class="plus">${craftChance(o.helps)}</span></b>`}` : '', o.worse[1] ? L`gets worse: ${`<b><span class="minus">${craftChance(o.worse)}</span></b>`}` : '',
  o.beats[1] && !d.better ? L`better than yours: ${`<b><span class="plus">${craftChance(o.beats)}</span></b>`}` : ''].filter(Boolean).join(' · ');
function craftSum(s, d, loses) {
  const known = s.mods.filter(m => m.effect), best = known.slice().sort((a, b) => b.value - a.value)[0], helps = known.filter(m => m.value >= .5).length, random = s.sort !== 'sure' && !['perfect', 'sacrifice'].includes(s.do);
  const gain = best?.value >= .5 ? wantedShort(best.effect, '').split(' · ')[0] : '', worst = loses[0];
  const risk = CRAFT_RISK[s.do]?.(s) || (!loses.length ? '' : worst.effect && worst.value <= -.5 ? L`can cost ${wantedLoss(worst.effect)}` : L('a modifier can go'));
  const likely = s.odds ? craftOdds(s.odds, d) : random && known.length && !d.pending ? `<span class="quiet">${L`${helps} of ${s.mods.length} help`}</span>` : '';
  return (likely ? `<span class="craft-odds">${likely}</span>` : '') + [gain && (s.mods.length > 1 ? L`can bring ${gain}` : gain), risk && `<span class="craft-risk">${risk}</span>`].filter(Boolean).map(z => `<span>${z}</span>`).join('');
}
function craftWorst(s, loses) {
  const say = CRAFT_WORST[s.do] || (s.do === 'desecrate' && s.loses.length ? CRAFT_WORST.chaos : s.sort === 'open' ? CRAFT_WORST.open : null), m = loses.length < 2 || loses.every(m => m.effect) ? loses[0] : null;
  const what = m ? `<b>${withRange(m.text.split(' / ').map(G).join(' / '))}</b>${m.effect && Math.abs(m.value) >= .5 ? ` (${wantedLoss(m.effect)})` : ''}` : '';
  const text = say?.(s, what);
  return text ? `<div class="small craft-worst">${text}</div>` : '';
}
// What goes with a modifier: the largest loss in a few words
function wantedLoss(e) {
  const damage = Math.min(0, ...e.skills.filter(s => !s.minion && 'hit' in s).map(pobTotal)), hits = pobSurvive(e), names = { mana: L('Mana'), spirit: L('Spirit'), mana_regen: L('Mana regeneration'), life_regen: L('Life regeneration'), move: L('Movement Speed') };
  const other = e.other.filter(o => names[o.key] && Math.round(o.percent || 0) < 0).sort((a, b) => a.percent - b.percent)[0];
  if (other && Math.round(damage) > -1 && Math.round(hits) > -1) return `${names[other.key]} ${percentSpan(Math.round(other.percent))}`;
  return damage <= hits ? L`Damage ${percentSpan(Math.round(damage))}` : L`Largest hits ${percentSpan(Math.round(hits))}`;
}
function craftHtml(d) {
  if (d.error) return infoBox([esc(LS(d.error))]);
  const waiting = d.pending ? L('<div class="quiet small thinking">Path of Building 2 is calculating</div>') : '';
  const way = d.way.length ? `<div class="small quiet">${L`For ${d.places} modifiers you need: ${d.way.map(w => `${w.need}× ${esc(G(w.name))} <span class="${w.has < w.need ? 'minus' : ''}">(${L`you have ${fmt(w.has)}`})</span>`).join(' → ')}`}</div>` : '';
  const numbers = d.steps.some(s => s.mods.some(m => m.effect));
  const source = craftSource(d);
  return way + (source ? `<div class="small craft-source">${source}</div>` : '') + CRAFT_SORTS.map(([sort, title]) => {
    const steps = d.steps.filter(s => s.sort === sort), most = s => Math.max(-1, ...s.mods.map(m => m.value ?? -1));
    const list = (sort === 'sure' ? steps.sort((a, b) => most(b) - most(a)) : steps).map(s => craftStep(s, d)).join('');  // what is certain can be compared
    if (!list) return '';
    return `<div class="craft-group ${sort}"><h5>${title()}</h5>${list}</div>`;
  }).join('') + waiting +
    `<div class="small quiet">${d.other_weapon ? L('There are no numbers, because it is another kind of weapon than yours.') : ''}</div>` +
    (numbers ? pobNote() : '');
}
function craftSource(d) {
  const all = d.steps.filter(s => !['desecrate', 'forgemark'].includes(s.do)).flatMap(s => s.mods).filter(m => m.tiers), draws = all.filter(m => m.chance);
  if (!all.length) return '';
  if (!draws.length) return L('There are no chances here, because nobody has estimated these modifiers yet or the game data is from an older version of the app.');
  return L('The chances are estimates of the community from poe2db.tw, not numbers of the game. They were measured in Early Access, and nobody can say whether they are still right.') + (draws.some(m => m.tiers.some(x => !x.estimated)) ? ' ' + L('Nobody has estimated the modifiers with “?” yet, which is why there are ranges.') : '');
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
