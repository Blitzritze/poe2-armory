'use strict';
// Design: theme (modern | klassisch, the default is modern with saphir) and accent colour (palette, in the modern theme).
// Stored per view in localStorage: browser and overlay choose separately, the quest tracker follows the overlay.
// Setting it before the first drawing (against flickering) is a one-liner in the <head> of index.html.

const DESIGN_PALETTES = [
  { id: 'bernstein', name: L('Bernstein'), a: '#f5b544', b: '#f97316' },
  { id: 'smaragd', name: L('Smaragd'), a: '#34d399', b: '#14b8a6' },
  { id: 'saphir', name: L('Saphir'), a: '#60a5fa', b: '#818cf8' },
  { id: 'amethyst', name: L('Amethyst'), a: '#a78bfa', b: '#e879f9' },
  { id: 'rubin', name: L('Rubin'), a: '#fb7185', b: '#fb923c' },
  { id: 'eis', name: L('Eis'), a: '#67e8f9', b: '#60a5fa' },
  { id: 'graphit', name: L('Graphit'), a: '#e4e4e7', b: '#a1a1aa' },
];

function readDesign() {
  try {
    const d = JSON.parse(localStorage.getItem('armory-design') || '{}');
    return { theme: d.theme === 'klassisch' ? 'klassisch' : 'modern', palette: DESIGN_PALETTES.some(p => p.id === d.palette) ? d.palette : 'saphir' };
  } catch { return { theme: 'modern', palette: 'saphir' }; }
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

// Language: applies to web page, overlay and quest tracker together, stored by the server
function languageChoiceHtml() {
  const s = window.LANGUAGE;
  if (!s || s.liste.length < 2) return '';
  return L`<div class="dw-title">Sprache</div><div class="dw-languages">${s.liste.map(x =>
    `<button class="dw-language ${x.code === s.code ? 'active' : ''}" data-language="${esc(x.code)}" lang="${esc(x.code)}">${esc(x.name)}</button>`).join('')}</div>`;
}

function designChoiceHtml() {
  const d = readDesign(), modern = d.theme === 'modern';
  return L`<div class="design-choice">
    <div class="dw-title">Design</div>
    <div class="dw-themes">
      <button class="dw-theme ${!modern ? 'active' : ''}" data-dw-theme="klassisch">
        <span class="dw-preview dw-classic"><i></i><i></i><i></i></span><b>Klassisch</b><small>angelehnt an das Spiel</small></button>
      <button class="dw-theme ${modern ? 'active' : ''}" data-dw-theme="modern">
        <span class="dw-preview dw-modern"><i></i><i></i><i></i></span><b>Modern</b><small>klar, mit Akzentfarbe</small></button>
    </div>
    <div class="dw-title">Akzentfarbe${modern ? '' : L(' <span>· im modernen Design</span>')}</div>
    <div class="dw-palettes ${modern ? '' : 'off'}">${DESIGN_PALETTES.map(p =>
      `<button class="dw-colour ${p.id === d.palette ? 'active' : ''}" data-dw-palette="${p.id}" title="${esc(p.name)}" style="--s1:${p.a};--s2:${p.b}"><i></i><span>${p.name}</span></button>`).join('')}
    </div>
    ${languageChoiceHtml()}
  </div>`;
}

function drawDesignChoice() {
  for (const box of [document.getElementById('design-panel'), document.getElementById('ov-design')]) {
    if (box) box.innerHTML = designChoiceHtml() + (box.id === 'design-panel' ? L('<button class="button small dw-quit" data-quit>Armory beenden</button>') : '');
  }
}

document.addEventListener('click', e => {
  const sp = e.target.closest('[data-language]');
  if (sp) { api('/api/sprache', { code: sp.dataset.language }).then(() => location.reload()).catch(err => alert(err.message)); return; }
  const out = e.target.closest('[data-quit]');  // without the overlay there is no tray icon, so it is here as well
  if (out) { out.disabled = true; api('/api/beenden', {}).then(() => { out.textContent = L('Beendet. Du kannst diese Seite schließen.'); }).catch(err => { out.disabled = false; alert(err.message); }); return; }
  const t = e.target.closest('[data-dw-theme]'), p = e.target.closest('[data-dw-palette]');
  if (t) return setDesign({ theme: t.dataset.dwTheme });
  if (p) return setDesign({ palette: p.dataset.dwPalette, theme: 'modern' });
  const panel = document.getElementById('design-panel');
  if (e.target.closest('#design-button')) { panel.hidden = !panel.hidden; if (!panel.hidden) drawDesignChoice(); return; }
  if (!panel.hidden && !e.target.closest('#design-panel')) panel.hidden = true;
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') document.getElementById('design-panel').hidden = true; });
// If the design is changed in another window of the same view (e.g. a second browser tab), follow here
window.addEventListener('storage', e => {
  if (e.key !== 'armory-design') return;
  applyDesign(readDesign());
  window.dispatchEvent(new Event('designchange'));
  drawDesignChoice();
});

applyDesign(readDesign());
drawDesignChoice();
if (window.overlay?.design) window.overlay.design(readDesign()).catch?.(() => {});
