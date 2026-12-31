'use strict';
// Design: theme (modern | classic, the default is modern with sapphire) and accent colour (palette, in the modern theme).
// Stored per view in localStorage: browser and overlay choose separately, the quest tracker follows the overlay.
// Setting it before the first drawing (against flickering) is a one-liner in the <head> of index.html.

const DESIGN_PALETTES = [
  { id: 'amber', name: L('Amber'), a: '#f5b544', b: '#f97316' },
  { id: 'emerald', name: L('Emerald'), a: '#34d399', b: '#14b8a6' },
  { id: 'sapphire', name: L('Sapphire'), a: '#60a5fa', b: '#818cf8' },
  { id: 'amethyst', name: L('Amethyst'), a: '#a78bfa', b: '#e879f9' },
  { id: 'ruby', name: L('Ruby'), a: '#fb7185', b: '#fb923c' },
  { id: 'ice', name: L('Ice'), a: '#67e8f9', b: '#60a5fa' },
  { id: 'graphite', name: L('Graphite'), a: '#e4e4e7', b: '#a1a1aa' },
];

function readDesign() {
  try {
    const d = JSON.parse(localStorage.getItem('armory-design') || '{}');
    return { theme: d.theme === 'classic' ? 'classic' : 'modern', palette: DESIGN_PALETTES.some(p => p.id === d.palette) ? d.palette : 'sapphire', holidays: d.holidays !== false };
  } catch { return { theme: 'modern', palette: 'sapphire', holidays: true }; }
}

function applyDesign(d) {
  const h = document.documentElement;
  h.dataset.theme = d.theme;
  h.dataset.palette = d.palette;
}

function setDesign(part) {
  const d = { ...readDesign(), ...part };
  localStorage.setItem('armory-design', JSON.stringify(d));
  applyDesign(d);
  if (window.overlay?.design) window.overlay.design(d).catch?.(() => {});  // the notification on top of the game uses the same colours
  window.dispatchEvent(new Event('designchange'));
  drawDesignChoice();
}

// A translation that nobody has proofread says so. Mistakes are reported on GitHub, in the normal browser also from the overlay
const REPORT_MISTAKE = 'https://github.com/Blitzritze/poe2-armory/issues/new?title=';
function translationNoteHtml(own) {
  if (!own || own._reviewed) return '';
  const url = REPORT_MISTAKE + encodeURIComponent(`Translation into ${own._ai_name || own._name}: `);
  return L`<div class="quiet small dw-translation"><span>Translated by an AI and not proofread yet.</span> <a href="${esc(url)}" target="_blank" rel="noopener">Report a mistake</a></div>`;
}

// Language: applies to web page, overlay and quest tracker together, stored by the server
// App and game in different languages: otherwise it looks as if the translation was incomplete
function gameLanguageNoteHtml(s) {
  const game = typeof gameLanguage === 'string' && gameLanguage && s.list.find(x => x.code === gameLanguage);
  if (!game || game.code === s.code) return '';
  let name = game.name;
  try { name = new Intl.DisplayNames([Language.tag(s.code)], { type: 'language' }).of(Language.tag(game.code)) || name; } catch { /* its own name is fine as well */ }
  return L`<div class="quiet small dw-translation">Your game is in ${esc(name)}. So items, gems, quests and modifiers keep the names they have there.</div>`;
}
function languageChoiceHtml() {
  const s = window.LANGUAGE;
  if (!s || s.list.length < 2) return '';
  return L`<div class="dw-title">Language</div><div class="dw-languages">
    <button class="dw-language ${s.choice === 'auto' ? 'active' : ''}" data-language="auto" aria-pressed="${s.choice === 'auto'}" title="The app uses the language of your game. If it is not available in that language yet, it is in English.">Automatic (as in the game)</button>${s.list.map(x =>
    `<button class="dw-language ${x.code === s.choice ? 'active' : ''}" data-language="${esc(x.code)}" lang="${esc(Language.tag(x.code))}" aria-pressed="${x.code === s.choice}">${esc(x.name)}</button>`).join('')}</div>` + gameLanguageNoteHtml(s) + translationNoteHtml(s.own);
}

function designChoiceHtml() {
  const d = readDesign(), modern = d.theme === 'modern';
  return L`<div class="design-choice">
    <div class="dw-title">Design</div>
    <div class="dw-themes">
      <button class="dw-theme ${!modern ? 'active' : ''}" data-dw-theme="classic" aria-pressed="${!modern}">
        <span class="dw-preview dw-classic"><i></i><i></i><i></i></span><b>Classic</b><small>inspired by the game</small></button>
      <button class="dw-theme ${modern ? 'active' : ''}" data-dw-theme="modern" aria-pressed="${modern}">
        <span class="dw-preview dw-modern"><i></i><i></i><i></i></span><b>Modern</b><small>clean, with an accent colour</small></button>
    </div>
    <div class="dw-title">Accent colour${modern ? '' : L(' <span>· in the modern design</span>')}</div>
    <div class="dw-palettes ${modern ? '' : 'off'}">${DESIGN_PALETTES.map(p =>
      `<button class="dw-colour ${p.id === d.palette ? 'active' : ''}" data-dw-palette="${p.id}" aria-pressed="${p.id === d.palette}" title="${esc(p.name)}" style="--s1:${p.a};--s2:${p.b}"><i></i><span>${p.name}</span></button>`).join('')}
    </div>
    ${modern ? L`<label class="set-row dw-holidays" title="For example fireworks at New Year and snow at Christmas. Only on these days, and only while the app is in front."><span>Effects on holidays</span><span class="switch"><input type="checkbox" data-dw-holidays ${d.holidays ? 'checked' : ''}><span class="track"></span></span></label>` : ''}
    ${languageChoiceHtml()}
  </div>`;
}

function drawDesignChoice() {
  redraw(document.getElementById('design-choice'), designChoiceHtml());
}

document.addEventListener('click', e => {
  const sp = e.target.closest('[data-language]');
  if (sp) { api('/api/language', { code: sp.dataset.language }).then(() => location.reload()).catch(err => showMessage(err.message)); return; }
  const out = e.target.closest('[data-quit]');  // without the overlay there is no tray icon, so it is here as well
  if (out) { out.disabled = true; api('/api/quit', {}).then(() => { out.textContent = L('Armory has quit. You can close this page.'); }).catch(err => { out.disabled = false; showMessage(err.message); }); return; }
  const t = e.target.closest('[data-dw-theme]'), p = e.target.closest('[data-dw-palette]');
  if (t) return setDesign({ theme: t.dataset.dwTheme });
  if (p) return setDesign({ palette: p.dataset.dwPalette, theme: 'modern' });
});
document.addEventListener('change', e => { if (e.target.matches('[data-dw-holidays]')) setDesign({ holidays: e.target.checked }); });
// If the design is changed in another window of the same view (e.g. a second browser tab), follow here
window.addEventListener('storage', e => {
  if (e.key !== 'armory-design') return;
  applyDesign(readDesign());
  window.dispatchEvent(new Event('designchange'));
  drawDesignChoice();
});
window.addEventListener('gamelanguage', drawDesignChoice);  // opened right here, the page only hears afterwards in which language the game runs

applyDesign(readDesign());
drawDesignChoice();
if (window.overlay?.design) window.overlay.design(readDesign()).catch?.(() => {});
