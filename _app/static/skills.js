'use strict';
// Skills: Skill-Gems mit ihren Supports wie im Skill-Fenster des Spiels (G).
// Erfasst wird im Gem-Modus per Strg+Alt+C: Skill-Gem, dann seine Supports, dann der nächste Skill-Gem …
// Hintergrund: Ausschnitte aus „beispiel tabs\skills.png“ (static\skills\), Gem-Bilder aus dem poe2wiki.

let SK = null;
const ZEILEN = 10; // Waffen-Skill + 9 Skill-Gems wie im Spiel
const SOCKEL_X = [18.16, 32.12, 44.27, 56.41, 68.67, 80.59]; // Mittelpunkte in % der Breite (881 px)
const GEM_FARBE = { str: '#c8503c', dex: '#4fae45', int: '#4a86d8' };
const ATTR_KURZ = { str: 'Str', dex: 'Dex', int: 'Int', level: L('Level') };

async function ladeSkills() {
  try { SK = await api('/api/skills'); renderSkills(); }
  catch (e) { $('#skills-fenster').innerHTML = `<div class="fehler">${esc(e.message)}</div>`; }
}
window.ladeSkills = ladeSkills;

const gemBild = (namen, farbe) => `<img class="bild laedt" src="${iconUrl(namen)}" alt="" loading="lazy" onload="bildDa(this)" ` +
  `onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'gem-ersatz',style:'background:${GEM_FARBE[farbe] || '#777'}'}))">`;
// Waffen-Skill: Symbol aus dem Skill-Fenster des Spiels (gekreuzte Waffen), eckig das Skill-Bild (Wiki/poe2db)
const WAFFE_BILD = '<img src="/static/rahmen/waffe.svg" alt="">';
const waffenSymbol = name => `<img src="${iconUrl([name + '|skill'])}" alt="" loading="lazy" onerror="this.outerHTML='${WAFFE_BILD.replace(/"/g, '&quot;')}'">`;

function gemTip(info, name, art) {
  const anf = Object.entries(info.anforderungen || {}).map(([k, v]) => k === 'level' ? L`Level <span class="tt-weiss">${v}</span>` : `<span class="tt-weiss">${v}</span> ${ATTR_KURZ[k]}`);
  const zeilen = [
    info.tags ? `<div class="tt-grau">${esc(info.tags)}</div>` : '',
    info.level ? `<div><span class="tt-grau">Level: </span><span class="${info.bonus ? 'tt-aug' : 'tt-weiss'}">${info.level}</span>` +
      (info.bonus ? L` <span class="tt-grau">(${info.gem_level} vom Gem, +${info.bonus} Ausrüstung)</span>` : '') + '</div>' : '',
    info.qualitaet ? `<div><span class="tt-grau">Quality: </span><span class="tt-aug">+${info.qualitaet}%</span></div>` : '',
    anf.length ? `<div class="tt-grau">Requires: ${anf.join(', ')}</div>` : '',
    art === 'skill' ? L`<div class="tt-grau">Support-Sockel: <span class="tt-weiss">${info.sockel}</span></div>` : '',
  ].join('');
  const wirkung = (info.wirkung || []).map(z => `<div class="tt-mod">${esc(z)}</div>`).join('');
  return `<div class="tt rar-gem"><div class="tt-kopf"><div class="tt-name">${esc(name)}</div></div><div class="tt-rumpf">${zeilen}` +
    (wirkung ? `<div class="tt-trenner"></div>${wirkung}` : '') + '</div></div>';
}

function zeileHtml(g, i) {
  if (!g) return `<div class="sk-zeile leer"></div>`;
  const ziel = SK.gem_modus && SK.ziel && SK.ziel.id === g.id;
  const info = g.info;
  const sockel = g.waffe ? g.supports.length : Math.max(info.sockel, g.supports.length);
  let h = `<div class="sk-zeile${ziel ? ' ziel' : ''}" data-gruppe="${i}">`;
  h += `<div class="sk-symbol" data-tip="${i}:-1">${g.waffe ? waffenSymbol(g.name) : gemBild([g.name + '|skill', g.name], info.farbe)}</div>`;
  h += `<div class="sk-name">${esc(g.name)}</div>`;
  if (info.level) h += `<div class="sk-level">Level: <span class="${info.bonus ? 'aug' : ''}" title="${info.bonus ? L`${info.gem_level} vom Gem, +${info.bonus} von der Ausrüstung` : L('Stufe des Gems')}">${info.level}</span></div>`;
  h += `<div class="sk-box">${g.waffe ? L('Waffen-Skill') : info.qualitaet ? L`Qualität +${info.qualitaet} %` : ''}</div>`;
  h += `<div class="sk-sockel haupt${g.waffe ? ' waffe' : ''}" style="left:${SOCKEL_X[0]}%" data-tip="${i}:-1">${g.waffe ? WAFFE_BILD : gemBild([g.name], info.farbe)}</div>`;
  for (let s = 0; s < 5; s++) {
    const sup = g.supports[s];
    if (sup) h += `<div class="sk-sockel" style="left:${SOCKEL_X[s + 1]}%" data-tip="${i}:${s}">${gemBild([sup.name], sup.farbe)}</div>`;
    else if (s < sockel || (!g.waffe && s < info.sockel)) h += `<div class="sk-sockel offen" style="left:${SOCKEL_X[s + 1]}%"></div>`;
  }
  return h + (ziel ? L('<div class="sk-zielhinweis">Supports gehen hierhin</div>') : '') + '</div>';
}

function renderSkills() {
  if (!SK) return;
  const g = SK.gruppen;
  const k = SK.kapazitaet, m = SK.kapazitaet_max;
  const kap = ['str', 'dex', 'int'].map(a => `${ATTR_KURZ[a]} <span class="sk-kap">(${k[a]}/${m[a]})</span>`).join(', ');
  const zeilen = [];
  for (let i = 0; i < Math.max(ZEILEN, g.length); i++) zeilen.push(zeileHtml(g[i], i));
  $('#skills-fenster').innerHTML = L`<div class="sk-kopf"><div class="panel-titel">Skills</div><div class="sk-kapazitaet"><div>Support Gem Capacity:</div><div>${kap}</div></div></div>` +
    zeilen.join('') + '<div class="sk-fuss"></div>';
  const z = SK.ziel;
  $('#skills-status').innerHTML = SK.gem_modus
    ? L`<div class="gut">Gem-Modus an.</div><div class="klein">${z ? L`Kopierte Supports gehen zu <b>${esc(z.name)}</b>${z.neu ? L(' (ersetzen seine bisherigen)') : ''}.` : L('Jetzt einen Skill-Gem kopieren.')}</div>` +
      L`<button class="knopf klein" data-sk="modus-aus" style="margin-top:6px">Gem-Modus ausschalten</button>`
    : L`<div class="leise klein">Skill-Gem und danach seine Supports mit Strg+Alt+C kopieren, während der Gem-Modus an ist.</div><button class="knopf gold klein" data-sk="modus-an" style="margin-top:6px">Gem-Modus einschalten</button>`;
  const gv = SK.guide || {};
  const abw = name => {
    const v = (gv.skills || []).find(s => s.skill === name);
    if (!v) return '';
    return v.fehlt.map(n => L`<span class="sk-guide fehlt" title="Laut Guide (Akt ${gv.akt}) gehört dieser Support dazu">+ ${esc(n)}</span>`).join('') +
      v.extra.map(n => L`<span class="sk-guide extra" title="Steht im Guide (Akt ${gv.akt}) nicht bei diesem Skill">${esc(n)} nicht im Guide</span>`).join('');
  };
  renderGuide();
  $('#skills-liste').innerHTML = g.map((x, i) => `<div class="sk-eintrag"><div class="sk-eintrag-kopf"><b>${esc(x.name)}</b>` +
    `<span class="leise klein">${x.waffe ? L('Waffe') : L`Level ${x.info.level || '?'} · ${x.supports.length}/${x.info.sockel} Supports`}</span></div>` +
    `<div class="sk-supports">${x.supports.map(s => `<span class="sk-sup" style="border-color:${GEM_FARBE[s.farbe] || '#666'}">${esc(s.name)}` +
      L`<button title="Support entfernen" data-sk="support-weg" data-id="${x.id}" data-name="${esc(s.name)}">×</button></span>`).join('') ||
      L('<span class="leise klein">keine Supports erfasst</span>')}</div>` +
    (abw(x.name) ? `<div class="sk-supports">${abw(x.name)}</div>` : '') +
    ((x.empfohlen || []).length ? L`<details class="weitere sk-empf"><summary>Vom Spiel empfohlene Supports</summary>` +
      x.empfohlen.map(e => L`<div class="klein"><span class="leise">Stufe ${e.stufe}:</span> ${e.supports.map(s => `<span class="sk-empf-gem${s.hat ? ' gut' : ''}"><i class="mini-gem">${gemBild([s.name])}</i>${s.hat ? '✓ ' : ''}${esc(s.name)}</span>`).join(' ')}</div>`).join('') +
      L('<div class="klein leise">Der Guide geht vor. Daten: poe2db.tw</div></details>') : '') +
    L`<div class="knopfgruppe"><button class="knopf mini" data-sk="ziel" data-id="${x.id}" title="Gem-Modus an: Die nächsten kopierten Supports ersetzen die von ${esc(x.name)}">Supports erfassen</button>` +
    (x.waffe ? '' : L`<button class="knopf mini" data-sk="loeschen" data-id="${x.id}">Entfernen</button>`) + '</div></div>').join('');
}

function renderGuide() {
  const gv = SK.guide || {};
  $('#skills-guide').innerHTML = gv.akt
    ? L`<div class="klein">Guide-Gems für <b>Akt ${esc(gv.akt)}</b>${String(gv.akt) !== String(S?.berechnet?.akt) ? L` <span class="leise">(für Akt ${S.berechnet.akt} noch keine)</span>` : ''}` +
      ` · <span class="leise">${esc(LS(gv.quelle || ''))}, ${esc((gv.stand || '').slice(8, 10))}.${esc((gv.stand || '').slice(5, 7))}.</span></div>` +
      (gv.fehlende_skills.length ? L`<div class="klein" style="margin-top:4px">Im Guide, aber nicht erfasst: ${gv.fehlende_skills.map(s => `<span class="sk-guide fehlt">${esc(s)}</span>`).join(' ')}</div>` : '') +
      (gv.skills.every(s => !s.fehlt.length && !s.extra.length) && !gv.fehlende_skills.length ? L('<div class="gut klein" style="margin-top:4px">Alles wie im Guide.</div>') : '') +
      (gv.hinweise ? L`<details class="notiz"><summary>Notiz der KI zum Bild</summary><div class="leise klein">${esc(gv.hinweise)}</div></details>` : '')
    : L('<div class="leise klein">Noch keine Guide-Gems. Im Guide den Bereich „Skill Gems“ öffnen, deinen Akt wählen, Screenshot machen (Win+Shift+S) und hier einlesen oder mit Strg+V einfügen.</div>');
}
async function guideEinlesen(bild, knopf) {
  $('#guide-meldung').innerHTML = L('<span class="denkt">Die KI liest die Gems aus dem Bild</span>');
  if (knopf) knopf.disabled = true;
  try {
    SK = await api('/api/skills/guide', { akt: S.berechnet.akt, bild });
    $('#guide-meldung').innerHTML = L`<span class="gut">${SK.eingelesen.anzahl} Skills für Akt ${SK.eingelesen.akt} eingelesen.</span>`;
    renderSkills();
  } catch (e) { $('#guide-meldung').innerHTML = `<span class="fehler">${esc(e.message)}</span>`; }
  if (knopf) knopf.disabled = false;
}
$('#guide-shot').addEventListener('click', e => guideEinlesen(null, e.target));
$('#guide-ki').addEventListener('click', e => kiAufruf($('#ki-skills'), '/api/ai/skills', {}, e.target));
addEventListener('paste', e => {
  if (!$('#tab-skills').classList.contains('aktiv')) return;
  const datei = [...(e.clipboardData?.files || [])].find(f => f.type.startsWith('image/'));
  if (!datei) return;
  e.preventDefault();
  const r = new FileReader();
  r.onload = () => guideEinlesen(r.result, $('#guide-shot'));
  r.readAsDataURL(datei);
});
$('#skills-fenster').addEventListener('click', e => {
  const t = e.target.closest('[data-tip]');
  if (!t || !SK) return;
  const [gi, si] = t.dataset.tip.split(':').map(Number);
  const g = SK.gruppen[gi];
  const name = g && (si >= 0 ? g.supports[si]?.name : g.name);
  if (name) window.open(wikiUrl(name), '_blank');
});

async function skAktion(daten, pfad = '/api/skills') {
  try { SK = await api(pfad, daten); renderSkills(); poll(true); } catch (e) { alert(e.message); }
}
$('#tab-skills').addEventListener('click', e => {
  const b = e.target.closest('[data-sk]');
  if (!b) return;
  const a = b.dataset.sk;
  if (a === 'modus-an' || a === 'modus-aus') return skAktion({ an: a === 'modus-an' }, '/api/skills/modus');
  if (a === 'loeschen' && !confirm(L('Skill samt Supports entfernen?'))) return;
  skAktion({ aktion: a, id: b.dataset.id, name: b.dataset.name });
});
tooltipBereich($('#skills-fenster'), el => {
  const t = el.closest('[data-tip]');
  if (!t || !SK) return null;
  const [gi, si] = t.dataset.tip.split(':').map(Number);
  const g = SK.gruppen[gi];
  if (!g) return null;
  const hinweis = L('<div class="tip-hinweis">Klick: im Wiki öffnen</div>');
  if (si >= 0) return g.supports[si] ? gemTip(g.supports[si], g.supports[si].name, 'support') + hinweis : null;
  return (g.waffe ? namensTip(g.name, L('<div class="tt-grau">Skill deiner Waffe</div>')) : gemTip(g.info, g.name, 'skill')) + hinweis;
});
if ($('#tab-skills').classList.contains('aktiv')) ladeSkills();
