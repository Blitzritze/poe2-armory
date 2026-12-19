'use strict';
// Design: theme (modern | klassisch, the default is modern with saphir) and accent colour (palette, in the modern theme).
// Stored per view in localStorage: browser and overlay choose separately, the quest tracker follows the overlay.
// Setting it before the first drawing (against flickering) is a one-liner in the <head> of index.html.

const DESIGN_PALETTEN = [
  { id: 'bernstein', name: L('Bernstein'), a: '#f5b544', b: '#f97316' },
  { id: 'smaragd', name: L('Smaragd'), a: '#34d399', b: '#14b8a6' },
  { id: 'saphir', name: L('Saphir'), a: '#60a5fa', b: '#818cf8' },
  { id: 'amethyst', name: L('Amethyst'), a: '#a78bfa', b: '#e879f9' },
  { id: 'rubin', name: L('Rubin'), a: '#fb7185', b: '#fb923c' },
  { id: 'eis', name: L('Eis'), a: '#67e8f9', b: '#60a5fa' },
  { id: 'graphit', name: L('Graphit'), a: '#e4e4e7', b: '#a1a1aa' },
];

function designLesen() {
  try {
    const d = JSON.parse(localStorage.getItem('armory-design') || '{}');
    return { theme: d.theme === 'klassisch' ? 'klassisch' : 'modern', palette: DESIGN_PALETTEN.some(p => p.id === d.palette) ? d.palette : 'saphir' };
  } catch { return { theme: 'modern', palette: 'saphir' }; }
}

function designAnwenden(d) {
  const h = document.documentElement;
  h.dataset.theme = d.theme;
  h.dataset.palette = d.palette;
}

function designSetzen(teil) {
  const d = { ...designLesen(), ...teil };
  localStorage.setItem('armory-design', JSON.stringify(d));
  designAnwenden(d);
  if (window.overlay?.design) window.overlay.design(d).catch?.(() => {});  // the notification on top of the game uses the same colours
  window.dispatchEvent(new Event('designwechsel'));
  designWahlZeichnen();
}

// Language: applies to web page, overlay and quest tracker together, stored by the server
function sprachWahlHtml() {
  const s = window.SPRACHE;
  if (!s || s.liste.length < 2) return '';
  return L`<div class="dw-titel">Sprache</div><div class="dw-sprachen">${s.liste.map(x =>
    `<button class="dw-sprache ${x.code === s.code ? 'aktiv' : ''}" data-sprache="${esc(x.code)}" lang="${esc(x.code)}">${esc(x.name)}</button>`).join('')}</div>`;
}

function designWahlHtml() {
  const d = designLesen(), modern = d.theme === 'modern';
  return L`<div class="design-wahl">
    <div class="dw-titel">Design</div>
    <div class="dw-themes">
      <button class="dw-theme ${!modern ? 'aktiv' : ''}" data-dw-theme="klassisch">
        <span class="dw-vorschau dw-klassisch"><i></i><i></i><i></i></span><b>Klassisch</b><small>angelehnt an das Spiel</small></button>
      <button class="dw-theme ${modern ? 'aktiv' : ''}" data-dw-theme="modern">
        <span class="dw-vorschau dw-modern"><i></i><i></i><i></i></span><b>Modern</b><small>klar, mit Akzentfarbe</small></button>
    </div>
    <div class="dw-titel">Akzentfarbe${modern ? '' : L(' <span>· im modernen Design</span>')}</div>
    <div class="dw-paletten ${modern ? '' : 'aus'}">${DESIGN_PALETTEN.map(p =>
      `<button class="dw-farbe ${p.id === d.palette ? 'aktiv' : ''}" data-dw-palette="${p.id}" title="${esc(p.name)}" style="--s1:${p.a};--s2:${p.b}"><i></i><span>${p.name}</span></button>`).join('')}
    </div>
    ${sprachWahlHtml()}
  </div>`;
}

function designWahlZeichnen() {
  for (const box of [document.getElementById('design-panel'), document.getElementById('ov-design')]) {
    if (box) box.innerHTML = designWahlHtml() + (box.id === 'design-panel' ? L('<button class="knopf klein dw-beenden" data-beenden>Armory beenden</button>') : '');
  }
}

document.addEventListener('click', e => {
  const sp = e.target.closest('[data-sprache]');
  if (sp) { api('/api/sprache', { code: sp.dataset.sprache }).then(() => location.reload()).catch(err => alert(err.message)); return; }
  const aus = e.target.closest('[data-beenden]');  // without the overlay there is no tray icon, so it is here as well
  if (aus) { aus.disabled = true; api('/api/beenden', {}).then(() => { aus.textContent = L('Beendet. Du kannst diese Seite schließen.'); }).catch(err => { aus.disabled = false; alert(err.message); }); return; }
  const t = e.target.closest('[data-dw-theme]'), p = e.target.closest('[data-dw-palette]');
  if (t) return designSetzen({ theme: t.dataset.dwTheme });
  if (p) return designSetzen({ palette: p.dataset.dwPalette, theme: 'modern' });
  const panel = document.getElementById('design-panel');
  if (e.target.closest('#design-knopf')) { panel.hidden = !panel.hidden; if (!panel.hidden) designWahlZeichnen(); return; }
  if (!panel.hidden && !e.target.closest('#design-panel')) panel.hidden = true;
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') document.getElementById('design-panel').hidden = true; });
// If the design is changed in another window of the same view (e.g. a second browser tab), follow here
window.addEventListener('storage', e => {
  if (e.key !== 'armory-design') return;
  designAnwenden(designLesen());
  window.dispatchEvent(new Event('designwechsel'));
  designWahlZeichnen();
});

designAnwenden(designLesen());
designWahlZeichnen();
if (window.overlay?.design) window.overlay.design(designLesen()).catch?.(() => {});
