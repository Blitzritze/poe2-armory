'use strict';
// PoE 2 Armory – Oberfläche. Alle Daten kommen vom lokalen Server (127.0.0.1).
// Grundsatz: Jede Information steht genau an einer Stelle.
//   Charakter = Werte (Charakterfenster) + Ausrüstung (Inventar) + Build-Übersicht (nur was dort fehlt)
//   Lager = Stash   Beute = neue Items   Berater = KI, Ziele, Quests   Archiv = Verlauf und Dateien

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = n => (Math.round(n * 10) / 10).toLocaleString(Sprache.locale);
const ELEM = { fire: L('Feuer'), cold: L('Kälte'), lightning: L('Blitz'), chaos: L('Chaos') };
const ATTR = { str: 'Str', dex: 'Dex', int: 'Int', level: L('Level') };
const ORT_AKT = { 'clearfell encampment': 1, 'the ardura caravan': 2, 'ardura caravan': 2, 'ziggurat encampment': 3, 'kingsmarch': 4 };
const ZWEIHAND = ['Staves', 'Quarterstaves', 'Bows', 'Crossbows', 'Talismans', 'Two Hand Maces', 'Two Hand Swords', 'Two Hand Axes'];

let S = null, stateText = '', dropsHash = null, drops = [], auf = [], instanzStart = null;
let FELDER = null, INV = null, LAYOUT = null;

async function api(pfad, daten, nochmal = true) {
  const opt = daten === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Token': window.TOKEN }, body: JSON.stringify(daten),
  };
  const r = await fetch(pfad, opt);
  if (r.status === 403 && daten !== undefined && nochmal) {
    // Die App wurde neu gestartet und hat ein neues Token: aus der eigenen Seite holen und einmal wiederholen
    const html = await fetch('/', { cache: 'no-store' }).then(x => x.text()).catch(() => '');
    const m = html.match(/window\.TOKEN = "([0-9a-f]+)"/);
    if (m && m[1] !== window.TOKEN) { window.TOKEN = m[1]; return api(pfad, daten, false); }
  }
  const j = await r.json().catch(() => ({ fehler: L`Antwort ${r.status}` }));
  if (!r.ok || j.fehler) throw new Error(LS(j.fehler) || L`Fehler ${r.status}`);
  return j;
}
const ladeJson = p => fetch(p).then(r => r.json());

// ---------- Markdown (klein, reicht für die Antworten der KI) ----------
function inline(t) {
  return t.replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/~~([^~]+)~~/g, '<del>$1</del>').replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>');
}
function md(text) {
  const zeilen = esc(text || '').split('\n');
  let html = '', liste = null, tabelle = null, code = false;
  const zu = () => { if (liste) { html += `</${liste}>`; liste = null; } if (tabelle) { html += '</table>'; tabelle = null; } };
  for (const roh of zeilen) {
    const z = roh.trimEnd();
    if (z.startsWith('```')) { zu(); html += code ? '</pre>' : '<pre>'; code = !code; continue; }
    if (code) { html += z + '\n'; continue; }
    if (/^\|.*\|$/.test(z.trim())) {
      const zellen = z.trim().slice(1, -1).split('|').map(c => c.trim());
      if (zellen.every(c => /^:?-{2,}:?$/.test(c))) continue;
      if (!tabelle) { if (liste) { html += `</${liste}>`; liste = null; } html += '<table>'; tabelle = 'kopf'; }
      const tag = tabelle === 'kopf' ? 'th' : 'td';
      html += '<tr>' + zellen.map(c => `<${tag}>${inline(c)}</${tag}>`).join('') + '</tr>';
      tabelle = 'rumpf'; continue;
    }
    if (tabelle) { html += '</table>'; tabelle = null; }
    let m;
    if ((m = z.match(/^(#{1,4})\s+(.*)$/))) { zu(); html += `<h${m[1].length}>${inline(m[2])}</h${m[1].length}>`; continue; }
    if ((m = z.match(/^\s*[-*]\s+(.*)$/))) { if (liste !== 'ul') { zu(); html += '<ul>'; liste = 'ul'; } html += `<li>${inline(m[1])}</li>`; continue; }
    if ((m = z.match(/^\s*\d+\.\s+(.*)$/))) { if (liste !== 'ol') { zu(); html += '<ol>'; liste = 'ol'; } html += `<li>${inline(m[1])}</li>`; continue; }
    if (/^---+$/.test(z)) { zu(); html += '<hr>'; continue; }
    if (!z.trim()) { zu(); continue; }
    zu(); html += `<p>${inline(z)}</p>`;
  }
  zu(); if (code) html += '</pre>';
  return html;
}

// ---------- Reiter ----------
const TABS = ['charakter', 'kampagne', 'endgame', 'skills', 'baum', 'lager', 'beute', 'berater', 'archiv'];
function zeigeTab(t) {
  if (!TABS.includes(t)) t = 'charakter';
  $$('#tabs button').forEach(b => b.classList.toggle('aktiv', b.dataset.tab === t));
  $$('.tab').forEach(s => s.classList.toggle('aktiv', s.id === 'tab-' + t));
  tip.style.display = 'none';
  if (t === 'berater') ladeBerater();
  if (t === 'archiv') ladeArchiv();
  if (t === 'baum' && window.baumZeigen) window.baumZeigen();
  if (t === 'skills' && window.ladeSkills) window.ladeSkills();
  if (t === 'kampagne' && window.ladeKampagne) window.ladeKampagne();
  if (t === 'endgame' && window.ladeEndgame) window.ladeEndgame();
  history.replaceState(null, '', '#' + t + (t === 'lager' ? '/' + lagerTab : ''));
}
$$('#tabs button').forEach(b => b.addEventListener('click', () => zeigeTab(b.dataset.tab)));

// ---------- Tooltip & Item-Darstellung (wie im Spiel) ----------
const tip = $('#tooltip');
function zeigeTip(e, html) { tip.innerHTML = html; tip.style.display = 'block'; tipPos(e); }
function tipPos(e) {
  const w = tip.offsetWidth, h = tip.offsetHeight;
  let x = e.clientX + 20, y = e.clientY + 14;
  if (x + w > innerWidth - 8) x = Math.max(8, e.clientX - w - 20);
  if (y + h > innerHeight - 8) y = Math.max(8, innerHeight - h - 8);
  tip.style.left = x + 'px'; tip.style.top = y + 'px';
}
function tooltipBereich(el, finde) {
  el.addEventListener('mouseover', e => { const html = finde(e.target); if (html) zeigeTip(e, html); else tip.style.display = 'none'; });
  el.addEventListener('mousemove', e => { if (tip.style.display === 'block') tipPos(e); });
  el.addEventListener('mouseleave', () => { tip.style.display = 'none'; });
}
const rarKlasse = it => ({ Normal: 'rar-normal', Magic: 'rar-magic', Rare: 'rar-rare', Unique: 'rar-unique', Currency: 'rar-currency' }[it?.seltenheit] || 'rar-normal');
const mitRange = t => esc(t).replace(/(\d)\((-?[\d.,]+)-(-?[\d.,]+)\)/g, '$1<span class="range">($2–$3)</span>');
const iconUrl = namen => '/api/icon?' + (namen || []).filter(Boolean).map(n => 'name=' + encodeURIComponent(n)).join('&');
// Wiki: Suche springt direkt auf die Seite, wenn es sie gibt
const wikiUrl = n => 'https://www.poe2wiki.net/index.php?title=Special%3ASearch&go=Go&search=' + encodeURIComponent(n);
const wikiName = it => it.seltenheit === 'Unique' || /Gem/.test(it.klasse || '') ? it.name : (it.basis || (it.icon_namen || []).slice(-1)[0] || it.name);
const wikiLink = n => L`<a class="wiki-link" href="${wikiUrl(n)}" target="_blank" rel="noopener" title="„${esc(n)}“ im poe2wiki öffnen">Wiki</a>`;
// Bild mit ruhigem Platzhalter, bis es da ist; gibt es keins, bleibt ein neutrales Zeichen stehen
const BILD_FEHLT = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" fill="none" stroke="#8a8172" stroke-width="2"><path d="M24 7l14 10-5 20H15L10 17z" opacity=".55"/><path d="M10 17h28M24 7v30" opacity=".3"/></svg>');
function bildDa(el) { if (!el.dataset.src) el.classList.remove('laedt'); }
function bildFehlt(el) {
  if (el.dataset.src) return;
  el.dataset.src = el.src; el.classList.remove('laedt'); el.classList.add('fehlt'); el.src = BILD_FEHLT;
}
function bilderNeuVersuchen() {
  document.querySelectorAll('img.fehlt').forEach(el => {
    const s = el.dataset.src; delete el.dataset.src;
    el.classList.remove('fehlt'); el.classList.add('laedt'); el.src = s + '&neu=' + Date.now();
  });
}
const iconImg = (namen, kl = '') => `<img class="bild laedt ${kl}" loading="lazy" src="${iconUrl(namen)}" alt="" onload="bildDa(this)" onerror="bildFehlt(this)">`;

let bildLauf = false;
const bereich = t => String(t).replace(/(\d)-(\d)/g, '$1–$2');
// Einordnung eines Mods: T1 ist die beste Stufe, das Item-Level begrenzt, was überhaupt möglich ist
function stufeSatz(it, i) {
  if (i.beste == null) return L`Stufe ${i.stufe} von ${i.von}`;
  return i.beste === i.stufe
    ? L`Höchste Stufe für Item-Level ${it.ilvl}` + (i.naechste_ab ? L`, T${i.stufe - 1} erst ab Item-Level ${i.naechste_ab}` : L(' und überhaupt'))
    : L`Bis T${i.beste} möglich: ${bereich(i.beste_text)}`;
}
function stufenHtml(it) {
  const mods = it.mods.filter(m => m.info && m.info.passt), p = it.plaetze;
  if (!mods.length) return '';
  const hoch = mods.filter(m => m.info.beste === m.info.stufe).length;
  const frei = p ? [p.prefix ? L`${p.prefix} Präfix` : '', p.suffix ? L`${p.suffix} Suffix` : ''].filter(Boolean).join(', ') : '';
  return L`<details class="weitere stufen"><summary>Mod-Stufen: ${hoch} von ${mods.length} am Maximum für Item-Level ${it.ilvl}${frei ? L` · frei: ${frei}` : ''}</summary>` +
    mods.map(m => L`<div class="delta"><span>${esc(m.zeilen[0].replace(/\((-?[\d.,]+)-(-?[\d.,]+)\)/g, ''))}</span><span class="vn"><b class="${m.info.beste === m.info.stufe ? 'hoechste' : ''}">T${m.info.stufe}/${m.info.von}</b> ${esc(stufeSatz(it, m.info))}</span></div>`).join('') +
    L('<div class="leise klein">T1 ist die beste Stufe. Daten: poe2db.tw, geprüft gegen den Item-Text aus dem Spiel.</div></details>');
}
function basisHtml(b) {
  if (!b) return '';
  const z = k => L`${esc(b[k])} <span class="leise">(ab Level ${b[k + '_level']}: ${esc([b[k + '_werte'], ...b[k + '_implizit']].join(', '))})</span>`;
  return L`<div class="var-info">Basis: ${z('eigene')}. Für dein Level gibt es ${z('beste')}.</div>`;
}
function craftingHtml(c) {
  if (!c) return '';
  const geht = c.essenzen.filter(e => e.geht), des = c.desecration, kn = des ? des.knochen.filter(k => k.geht) : [];
  const titel = [geht.length ? L`${geht.length} Essenz${geht.length > 1 ? 'en' : ''}` : '', c.sockel.length ? L`${c.sockel.length} Runen/Kerne` : '',
    kn.length ? L`${kn.length} Knochen` : ''].filter(Boolean).join(', ') || L('nichts Passendes');
  return L`<details class="weitere crafting"><summary>Aus deinem Lager: ${titel}</summary>` +
    c.essenzen.map(e => `<div class="delta${e.geht ? '' : ' leise'}"><span>${iconImg([e.name], 'mini-bild')}${esc(e.name)} (${fmt(e.anzahl)})</span><span class="vn">${e.geht ? `${esc(LS(e.art))}: ${esc(bereich(e.text))}${e.unsicher ? L(' · im Spiel prüfen') : ''}` : esc(LS(e.grund))}</span></div>`).join('') +
    (c.sockel.length ? L`<div class="klein leise stufen-trenner">Für Sockel (Item hat ${c.sockel_zahl}):</div>` : '') +
    c.sockel.map(s => `<div class="delta"><span>${iconImg([s.name], 'mini-bild')}${esc(s.name)} (${fmt(s.anzahl)})</span><span class="vn">${esc(s.text)}</span></div>`).join('') +
    (des ? L`<div class="klein leise stufen-trenner">Desecration, 1 aus 3 Mods am Well of Souls${kn.length ? ` (${esc(LS(des.platz))})` : ''}:</div>` +
      des.knochen.map(k => `<div class="delta${k.geht ? '' : ' leise'}"><span>${iconImg([k.name], 'mini-bild')}${esc(k.name)} (${fmt(k.anzahl)})</span><span class="vn">${esc(LS(k.grund) || [L('geht'), LS(k.zusatz)].filter(Boolean).join(' · '))}</span></div>`).join('') +
      (des.spezial.length ? L`<details class="weitere besondere"><summary>Besondere Mods, die dabei kommen können (${des.spezial.length})</summary>` +
        des.spezial.map(x => `<div class="delta"><span>${esc(LS(x.art))}</span><span class="vn">${esc(bereich(x.text))}</span></div>`).join('') + '</details>' : '') : '') + '</details>';
}
function itemHtml(it) {
  if (!it) return '';
  const bloecke = [];
  const b1 = [`<div class="tt-grau">${esc(it.klasse)}</div>`];
  for (const [l, v] of it.eigenschaften) {
    const aug = /\(augmented\)/.test(v);
    b1.push(`<div><span class="tt-grau">${esc(l)}: </span><span class="${aug ? 'tt-aug' : 'tt-weiss'}">${esc(v.replace(/\s*\((augmented|unmet)\)/g, ''))}</span></div>`);
  }
  // Flasks und Charms: Kernwerte stehen als freie Zeilen im Kopf („Recovers 788 Life over 4 Seconds“, „Lasts 4 Seconds“ …)
  if (/^(Life Flasks|Mana Flasks|Charms)$/.test(it.klasse)) {
    for (const z of it.sonstiges.filter(z => !/\.$/.test(z.trim()) && !/^Used when /.test(z))) {
      b1.push(`<div class="${/\(augmented\)/.test(z) ? 'tt-aug' : 'tt-weiss'}">${esc(z.replace(/\s*\(augmented\)/g, ''))}</div>`);
    }
  }
  if (it.qualitaet != null) b1.push(`<div><span class="tt-grau">Quality: </span><span class="tt-aug">+${it.qualitaet}%</span></div>`);
  if (it.stack) b1.push(`<div><span class="tt-grau">Stack Size: </span><span class="tt-weiss">${esc(it.stack)}</span></div>`);
  bloecke.push(b1.join(''));
  const a = it.anforderungen || {};
  const req = [a.level ? L`Level <span class="tt-weiss">${a.level}</span>` : null,
    ...['str', 'dex', 'int'].filter(k => a[k]).map(k => `<span class="tt-weiss">${a[k]}</span> ${ATTR[k]}`)].filter(Boolean);
  if (req.length) bloecke.push(`<div class="tt-grau">Requires: ${req.join(', ')}</div>`);
  const b3 = [];
  if (it.sockel) b3.push(`<div class="tt-grau">Sockets: <span class="tt-sockel">${'◆'.repeat(it.sockel)}</span></div>`);
  if (it.ilvl != null) b3.push(`<div class="tt-grau">Item Level: <span class="tt-weiss">${it.ilvl}</span></div>`);
  if (b3.length) bloecke.push(b3.join(''));
  if (it.runen.length) bloecke.push(it.runen.map(r => `<div class="tt-rune">${esc(r)}</div>`).join(''));
  if (it.skills.length) bloecke.push(it.skills.map(s => `<div class="tt-skill">Grants Skill: ${esc(s)}</div>`).join(''));
  const modHtml = m => {
    const art = { prefix: 'P', suffix: 'S', implicit: 'Impl', unique: 'Unique' }[m.art] || '';
    const flags = m.flags.map(f => ({ fractured: 'fractured', desecrated: 'desecriert', crafted: L('Essenz') }[f]));
    const i = m.info && m.info.passt ? m.info : null;
    const tag = [art + (m.tier ? ' T' + m.tier + (i ? '/' + i.von : '') : ''), ...flags].filter(Boolean).join(' · ');
    const hoch = i && i.beste === i.stufe;
    return m.zeilen.map((z, i) => `<div class="tt-mod ${m.art} ${m.flags.join(' ')}">${mitRange(z)}${i === 0 && tag ? `<span class="tag${hoch ? ' hoechste' : ''}"${i ? ` title="${esc(stufeSatz(it, i))}"` : ''}>${esc(tag)}</span>` : ''}</div>`).join('');
  };
  const impl = it.mods.filter(m => m.art === 'implicit'), expl = it.mods.filter(m => m.art !== 'implicit');
  if (impl.length) bloecke.push(impl.map(modHtml).join(''));
  if (expl.length) bloecke.push(expl.map(modHtml).join(''));
  if (!it.mods.length && it.sonstiges.length) bloecke.push(it.sonstiges.map(s => `<div class="tt-grau">${esc(s)}</div>`).join(''));
  if (it.flags.length) bloecke.push(`<div class="tt-fractured">${esc(it.flags.join(' · '))}</div>`);
  return `<div class="tt ${rarKlasse(it)}"><div class="tt-kopf"><div class="tt-name">${esc(it.name)}</div>` +
    (it.basis && it.basis !== it.name ? `<div class="tt-name">${esc(it.basis)}</div>` : '') +
    `</div><div class="tt-rumpf">${bloecke.join('<div class="tt-trenner"></div>')}</div></div>`;
}
function namensTip(name, zeilen) {
  return `<div class="tt rar-currency"><div class="tt-kopf"><div class="tt-name">${esc(name)}</div></div><div class="tt-rumpf">${zeilen}</div></div>`;
}

// ---------- Kopfleiste ----------
function renderKopf() {
  const st = S.status;
  if (document.activeElement !== $('#akt')) $('#akt').value = String(S.char.akt);
  const lg = $('#logger');
  lg.className = 'lampe' + (st.logger ? ' an' : '');
  lg.textContent = st.logger ? L('Logger') : L('Logger aus');
  lg.title = st.letztes ? L`Zuletzt kopiert: ${st.letztes.name} → ${LS(st.letztes.ziel)} (${st.letztes.zeit.slice(11, 16)})` : L('Im Spiel Strg+Alt+C drücken');
  $('#lagermodus').checked = !!st.lager_modus;
  $('#gemmodus').checked = !!st.gem_modus;
  const bl = S.bilder || {}, lauf = $('#bilder-lauf');
  lauf.hidden = !bl.laeuft || !bl.gesamt;
  if (!lauf.hidden) lauf.innerHTML = L`<span>${esc(LS(bl.text))}: ${bl.fertig} von ${bl.gesamt}</span><i style="width:${Math.round(100 * bl.fertig / bl.gesamt)}%"></i>`;
  if (bildLauf && !bl.laeuft) bilderNeuVersuchen();
  bildLauf = !!bl.laeuft;
  kiState(S.ki);
  const sp = S.spiel || {}, spEl = $('#spiel');
  spEl.hidden = !sp.log || !sp.haendler;
  spEl.className = 'spiel-ort' + (sp.haendler ? ' haendler' : '');
  spEl.textContent = sp.haendler ? L`Händler: ${sp.haendler}` : (sp.ort || '');
  spEl.title = sp.haendler ? L('Laut Spiel-Log ist gerade ein Handelsfenster offen: Kopierte Items gelten als Händlerware.')
    : L('Aktuelles Gebiet laut Spiel-Log. Öffnest du einen Händler, gelten kopierte Items als Händlerware.');
  $('#beute-zahl').textContent = S.drops_anzahl || '';
  instanzStart = instanzStart || S.instanz;
  $('#banner').innerHTML = st.alter_logger
    ? L('Der alte Item-Logger (PowerShell-Fenster) läuft noch. Bitte schließen, sonst landen Items doppelt in der Beute.')
    : S.instanz !== instanzStart ? L('Die App wurde neu gestartet. <a href="#" onclick="location.reload();return false">Seite neu laden</a>, damit alles auf dem neuesten Stand ist.') : '';
}
$('#akt').addEventListener('change', e => speichereChar({ akt: +e.target.value }));
$('#lagermodus').addEventListener('change', async e => { await api('/api/lager/mode', { an: e.target.checked }); poll(true); });
$('#gemmodus').addEventListener('change', async e => { await api('/api/skills/modus', { an: e.target.checked }); poll(true); });
async function speichereChar(d) { try { await api('/api/character', d); } catch (e) { alert(e.message); } poll(true); }

// ---------- Charakter: Charakterfenster ----------
// Hintergrund: dein Screenshot mit übermalten Zahlen. Werte live: Attribute/Resis aus der Ausrüstung,
// Leben/ES/Mana/Spirit ab dem letzten Abgleich fortgeschrieben. Abweichungen vom Abgleich erscheinen blau wie
// „augmented“-Werte im Spiel (mit Erklärung im Tooltip).
let charDirty = false, charQuelle = null, charAktOrt = null;
function charWerte() {
  const c = S.char, b = S.berechnet, sy = c.abgleich || {};
  const r = e => b.resi[e].ungekappt;
  return {
    level: c.level, ort: sy.ort || '', str: b.attribute.str, dex: b.attribute.dex, int: b.attribute.int,
    leben: b.leben_geschaetzt ?? sy.leben ?? '', es: b.es_geschaetzt ?? b.summe.es ?? '',
    mana: b.mana_geschaetzt ?? sy.mana ?? '', spirit: b.spirit_geschaetzt ?? sy.spirit ?? '',
    armour: sy.armour_pct ?? '', evasion: sy.evasion_pct ?? '', block: sy.block_pct ?? '',
    fire: r('fire'), cold: r('cold'), lightning: r('lightning'), chaos: r('chaos'),
  };
}
function abgleichWert(k) {
  const sy = S.char.abgleich || {};
  if (k in ELEM) return sy.akt_ort === S.char.akt ? sy.resi_ungekappt?.[k] : undefined;
  return { level: sy.level, leben: sy.leben, es: sy.es, mana: sy.mana, spirit: sy.spirit, str: sy.str, dex: sy.dex, int: sy.int }[k];
}
const breite = v => `width:${Math.max(1, String(v ?? '').length) + 0.1}ch`;
function renderCharakter(erzwingen) {
  if (!S) return;
  const c = S.char, sy = c.abgleich || {};
  $('#char-stand').textContent = sy.zeit ? L`Abgeglichen am ${zeitKurz(sy.zeit)}` : L('Noch nicht abgeglichen');
  if (!FELDER || (!erzwingen && (charDirty || $('#charfenster').contains(document.activeElement)))) return;
  const w = charWerte();
  const pos = k => { const [x, y, bw, bh] = FELDER[k]; return `left:${x}%;top:${y}%;height:${bh}%;min-width:${bw}%`; };
  const feld = (k, typ = 'number') => `<input data-feld="${k}" type="${typ}" value="${esc(w[k])}" style="${breite(w[k])}">`;
  const fort = k => {
    const ref = abgleichWert(k);
    return ref != null && w[k] !== '' && +ref !== +w[k] ? { kl: 'fort', titel: L`Seit dem Abgleich verändert: ${ref} → ${w[k]} (Ausrüstung, Level oder Quests)` } : { kl: '', titel: '' };
  };
  const box = (k, kl, inhalt) => { const f = fort(k); return `<div class="cf ${kl} ${f.kl}" style="${pos(k)}" title="${esc(f.titel)}">${inhalt}</div>`; };
  const aufstieg = (c.klasse || '').match(/\/\s*([A-Za-zÄÖÜäöü]+)/)?.[1] || '';
  if (document.documentElement.dataset.theme === 'modern') {  // modernes Design: Werte als Karten statt Spielbild, dieselben Felder
    const karte = (k, titel, inhalt, kl = '') => { const f = fort(k); return `<div class="cf mc-feld ${kl} ${f.kl}" title="${esc(f.titel)}"><span class="mc-label">${titel}</span><span class="mc-wert">${inhalt}</span></div>`; };
    const klasse = (c.klasse || '').replace(/\s*\(.*\)\s*$/, '');
    let m = `<div class="mc-kopf"><div class="mc-avatar">${esc((c.name || '?').slice(0, 1).toUpperCase())}${(S.portraet || []).length ? `<img src="${iconUrl(S.portraet)}" alt="" onerror="this.remove()">` : ''}</div><div>` +
      L`<div class="mc-name">${esc(c.name || L('Charakter'))}</div><div class="mc-sub"><span class="cf ${fort('level').kl}" title="${esc(fort('level').titel)}">Level ${feld('level')}</span>` +
      L`<span>· ${esc(klasse)}</span><span class="cf cf-ort">· <input data-feld="ort" type="text" value="${esc(w.ort)}" placeholder="Ort"></span></div></div></div>`;
    const ATTR_N = { str: L('Stärke'), dex: L('Geschick'), int: L('Intelligenz') };
    m += L`<div class="mc-gruppe"><h5>Attribute</h5><div class="mc-raster" style="--n:3">${['str', 'dex', 'int'].map(k => karte(k, `<i></i>${ATTR_N[k]}`, feld(k), 'mc-attr-' + k)).join('')}</div></div>`;
    m += L`<div class="mc-gruppe"><h5>Leben und Ressourcen</h5><div class="mc-raster">${[['leben', L('Leben')], ['es', 'Energy Shield'], ['mana', 'Mana'], ['spirit', 'Spirit']].map(([k, t]) => karte(k, t, feld(k))).join('')}</div></div>`;
    m += L`<div class="mc-gruppe"><h5>Verteidigung</h5><div class="mc-raster" style="--n:3">${[['armour', 'Armour'], ['evasion', 'Evasion'], ['block', 'Block']].map(([k, t]) => karte(k, t, `${feld(k)}%`, 'mc-pct')).join('')}</div></div>`;
    m += L`<div class="mc-gruppe"><h5>Resistenzen</h5><div class="mc-raster">${Object.keys(ELEM).map(e => {
      const f = fort(e);
      return `<div class="cf mc-feld mc-resi e-${e} ${f.kl}" title="${esc(f.titel)}"><span class="mc-label">${ELEM[e]}</span>` +
        L`<span class="mc-wert"><span data-cap="${e}">${Math.min(75, w[e])}%</span></span><span class="mc-unc">ungekappt ${feld(e)}%</span></div>`;
    }).join('')}</div></div>`;
    $('#charfenster').innerHTML = m;
    $('#char-uebernehmen').disabled = true;
    charDirty = false;
    return;
  }
  // Das Hintergrundbild enthält nur leere Felder: Name, Porträt, Beschriftung und Symbole kommen von hier
  const txt = (t, x, y, kl = '') => `<div class="cf-txt ${kl}" style="left:${x}%;top:${y}%">${t}</div>`;
  const sym = (n, x, y, b = 5.4) => `<img class="cf-sym" src="/static/frames/stat-${n === 'leben' ? 'life' : n}.svg" alt="" style="left:${x}%;top:${y}%;width:${b}%">`;
  const modus = c.modus || {};
  let h = txt('Character', 50, 11.75, 'titel') + txt(esc(c.name || ''), 50, 18.9, 'name') +
    `<div class="cf-portraet">${(S.portraet || []).length ? `<img src="${iconUrl(S.portraet)}" alt="" onerror="this.remove()">` : ''}</div>` +
    txt(`${modus.handel === false ? 'SSF' : L('Handel')} · ${modus.hardcore ? 'Hardcore' : 'Softcore'}`, 11.4, 31.8, 'links leise') +
    ['Strength', 'Dexterity', 'Intelligence'].map((t, n) => txt(t, 62.8, 23.7 + n * 4.07, 'links attr')).join('') +
    [['leben', 'Life'], ['es', 'Energy Shield'], ['mana', 'Mana'], ['spirit', 'Spirit']].map(([k, t], n) => sym(k, 16.5 + n * 22.4, 41.9) + txt(t, 16.5 + n * 22.4, 46.9)).join('') +
    [['armour', 'Armour'], ['evasion', 'Evasion'], ['block', 'Block']].map(([k, t], n) => sym(k, 26.85 + n * 23.55, 60.6, 5) + txt(t, 26.85 + n * 23.55, 65)).join('') +
    txt('Resistances', 50, 75.25, 'leise') +
    [['fire', 'Fire', 0, 0], ['cold', 'Cold', 1, 0], ['lightning', 'Lightning', 0, 1], ['chaos', L('Chaos'), 1, 1]].map(([k, t, x, y]) =>
      sym(k, 12.74 + x * 43, 82.8 + y * 9.8, 3.9) + txt(t, 17.6 + x * 43, 82.8 + y * 9.8, 'links')).join('');
  h += box('level', 'cf-level', L`Level ${feld('level')} ${esc(aufstieg)}`);
  h += L`<div class="cf cf-ort" style="${pos('ort')}"><input data-feld="ort" type="text" value="${esc(w.ort)}" placeholder="Ort"></div>`;
  for (const k of ['str', 'dex', 'int', 'leben', 'es', 'mana', 'spirit']) h += box(k, '', feld(k));
  for (const k of ['armour', 'evasion', 'block']) h += box(k, '', `${feld(k)}%`);
  for (const e of Object.keys(ELEM)) h += box(e, 'cf-resi', `<span data-cap="${e}">${Math.min(75, w[e])}%</span><span class="cf-unc">(${feld(e)}%)</span>`);
  $('#charfenster').innerHTML = h;
  $('#char-uebernehmen').disabled = true;
  charDirty = false;
}
$('#charfenster').addEventListener('input', e => {
  const inp = e.target.closest('input[data-feld]');
  if (!inp) return;
  charDirty = true;
  $('#char-uebernehmen').disabled = false;
  const box = inp.closest('.cf'); box.classList.add('geaendert'); box.classList.remove('fort');
  if (inp.type === 'number') inp.style.width = `${Math.max(1, inp.value.length) + 0.1}ch`;
  const cap = $(`[data-cap="${inp.dataset.feld}"]`);
  if (cap && inp.value !== '') cap.textContent = `${Math.min(75, +inp.value)}%`;
});
function charFeld(k) { const x = $(`#charfenster input[data-feld="${k}"]`)?.value; return x === '' || x == null ? null : (k === 'ort' ? x : +x); }
$('#char-uebernehmen').addEventListener('click', async () => {
  const ort = charFeld('ort') || '';
  const d = {
    level: charFeld('level'), ort, akt_ort: charAktOrt || ORT_AKT[ort.trim().toLowerCase()] || S.char.akt,
    leben: charFeld('leben'), es: charFeld('es'), mana: charFeld('mana'), spirit: charFeld('spirit'),
    str: charFeld('str'), dex: charFeld('dex'), int: charFeld('int'),
    armour_pct: charFeld('armour'), evasion_pct: charFeld('evasion'), block_pct: charFeld('block'),
    resi_ungekappt: Object.fromEntries(Object.keys(ELEM).map(e => [e, charFeld(e)])),
    bild_uebernehmen: !!charQuelle, quelle: charQuelle,
  };
  if ([d.str, d.dex, d.int].some(x => x == null)) return alert(L('Str, Dex und Int werden gebraucht.'));
  try {
    const r = await api('/api/sync', d);
    charDirty = false; charQuelle = null; charAktOrt = null;
    const sonst = Object.entries(r.char.sonstige_resi || {}).filter(([, v]) => v);
    $('#char-hinweis').innerHTML = sonst.length
      ? L`<span class="hinweis">Übernommen. Die App findet Resistenzen, die weder aus Ausrüstung noch aus Quests kommen: ${
          sonst.map(([e, v]) => `${ELEM[e]} ${v > 0 ? '+' : ''}${v} %`).join(', ')}. Kommt das aus dem Skilltree, ist alles gut;
          sonst ist vermutlich ein getauschtes Item noch nicht in der App eingetragen.</span>` : '';
    await poll(true);
    renderCharakter(true);
  } catch (e) { alert(e.message); }
});
$('#char-zuruecksetzen').addEventListener('click', () => { charQuelle = null; charAktOrt = null; $('#char-hinweis').innerHTML = ''; renderCharakter(true); });
$('#char-screenshot').addEventListener('click', async e => {
  const k = e.target;
  k.disabled = true; k.textContent = L('KI liest …');
  try {
    const r = await api('/api/ai/screenshot', {});
    const w = r.werte, ru = w.resi_ungekappt || w.resi || {};
    const setze = (f, v) => { const inp = $(`#charfenster input[data-feld="${f}"]`); if (inp && v != null) { inp.value = v; inp.dispatchEvent(new Event('input', { bubbles: true })); } };
    if (w.ist_charakterfenster !== false) {
      for (const [f, v] of Object.entries({ level: w.level, ort: w.ort, str: w.str, dex: w.dex, int: w.int, leben: w.leben,
        es: w.es, mana: w.mana, spirit: w.spirit, armour: w.armour_pct, evasion: w.evasion_pct, block: w.block_pct, ...ru })) setze(f, v);
      charQuelle = r.quelle; charAktOrt = w.akt || null;
    }
    $('#char-hinweis').innerHTML = (w.ist_charakterfenster === false
      ? L('<span class="warnung">Der neueste Screenshot ist laut KI kein Charakterfenster.</span>')
      : L('<span class="hinweis">Eingelesen. Geänderte Werte leuchten golden. Bitte prüfen und „Übernehmen“.</span>')) +
      `<div class="leise klein">${esc(LS(r.quelle))}</div><img src="/api/image?name=${encodeURIComponent(r.bild)}&t=${Date.now()}" alt="">`;
  } catch (err) { alert(L('Einlesen fehlgeschlagen: ') + err.message); }
  k.disabled = false; k.textContent = L('Screenshot einlesen');
});

// ---------- Charakter: Inventar (Ausrüstung) ----------
function renderInventar() {
  if (!INV || !S) return;
  const waffe = S.equip.weapon, zweihand = waffe && ZWEIHAND.includes(waffe.klasse);
  let h = '<div class="panel-titel">Inventory</div>';
  for (const [slot, [x, y, w, hh]] of Object.entries(INV.slots)) {
    const it = S.equip[slot], pos = `left:${x}%;top:${y}%;width:${w}%;height:${hh}%`;
    if (it) h += `<div class="islot" style="${pos}" data-slot="${slot}">${iconImg(it.icon_namen)}</div>`;
    else if (slot === 'offhand' && zweihand) h += `<div class="islot geist" style="${pos}" data-slot="weapon">${iconImg(waffe.icon_namen)}</div>`;
    else h += `<div class="islot leer" style="${pos};--umriss:url('/static/frames/slot-${slot.replace(/\d/, '')}.svg')" data-label="${esc(S.slot_label?.[slot] || slot)}"></div>`;
  }
  $('#inventar').innerHTML = h;
}
tooltipBereich($('#inventar'), t => { const el = t.closest('[data-slot]'); return el ? itemHtml(S.equip[el.dataset.slot]) + L('<div class="tip-hinweis">Klick: im Wiki öffnen</div>') : ''; });
$('#inventar').addEventListener('click', e => { const el = e.target.closest('[data-slot]'); const it = el && S.equip[el.dataset.slot]; if (it) window.open(wikiUrl(wikiName(it)), '_blank'); });

// ---------- Charakter: Build-Übersicht (nur was im Fenster fehlt) ----------
function resiKlasse(v) { return v >= 75 ? 'cap' : v >= 40 ? 'gut' : v >= 30 ? 'ok' : 'schlecht'; }
function renderBuild() {
  const c = S.char, b = S.berechnet, s = b.summe;
  const n = b.akt + 1, malus = c.resi_malus?.[String(n)] ?? -10 * (n - 1);
  const bestaetigt = (c.resi_malus_bestaetigt || []).includes(n);
  const zeile = (l, v, kl = '') => `<div class="zeile"><span>${l}</span><span class="wert ${kl}">${v}</span></div>`;
  const resi = Object.keys(ELEM).map(e => {
    const r = b.resi_naechster[e];
    return zeile(`<span class="e-${e}">${ELEM[e]}</span>`, `${r.wert}%` + (r.ungekappt > r.wert ? ` <span class="leise">(${r.ungekappt}%)</span>` : ''), resiKlasse(r.wert));
  }).join('');
  const anf = ['str', 'dex', 'int'].map(a => {
    const x = b.anforderungen.filter(q => q.attr === a).sort((p, q) => p.marge - q.marge)[0];
    if (!x) return zeile(ATTR[a], L('keine Anforderung'), '');
    const kl = x.marge < 0 ? 'sehr-knapp' : x.marge <= 3 ? 'knapp' : '';
    return zeile(L`${ATTR[a]} · ${esc(x.slot === 'gem' ? x.name : S.slot_label[x.slot])} braucht ${x.braucht}`, L`Spielraum ${x.marge}`, kl);
  }).join('');
  const aus = [
    zeile(L('Leben'), L`+${s.life || 0} <span class="leise">(+${2 * (s.str || 0)} über Str)</span>`),
    zeile('Energy Shield', s.es || 0), zeile(L('Movement Speed'), `${s.ms || 0}%`),
  ].concat(zauberBuild() ? [
    zeile(L('+Level Physical / alle Spells'), `+${s.lvl_phys || 0} / +${s.lvl_all || 0}`),
    zeile(L('Spell Damage (increased / more)'), `${s.spell_inc || 0}% / ${s.spell_more || 0}%`),
    zeile(L('Extra Lightning / Cold'), `${s.extra_lightning || 0}% / ${s.extra_cold || 0}%`),
    zeile(L('Cast Speed'), `${s.cast_speed || 0}%`),
  ] : []).join('');
  $('#build').innerHTML = L`<div class="build-raster">
    <div><h4>Resistenzen in ${n >= 7 ? L('Endgame') : L('Akt ') + n} <span class="leise klein">(Malus ${malus} %${bestaetigt ? '' : L(', angenommen')})</span></h4>${resi}</div>
    <div><h4>Knappste Anforderungen</h4>${anf}</div>
    <div><h4>Aus der Ausrüstung</h4>${aus}</div></div>`;
}

// Zauberwerte nur zeigen, wenn der Build zaubert (oder noch keine Schwerpunkte aus der Einrichtung hat)
function zauberBuild() { const sp = S?.char?.build?.schwerpunkte || []; return !sp.length || sp.includes('zauber'); }

// ---------- Charakter: Ausrüstung laut Guide (pro Akt, per Screenshot) ----------
function renderGuideGear() {
  const g = S.guide_gear;
  $('#guide-gear').innerHTML = g
    ? L`<div class="leise klein">Guide-Reiter Akt ${esc(g.akt)} · ${esc(LS(g.quelle || ''))}</div>` +
      `<div class="gear-raster">${g.slots.map(s => `<div class="gear-slot"><b>${esc(LS(s.slot))}</b> <span class="leise">${esc(s.item || '')}</span>` +
        (s.werte.length ? `<div class="klein">${s.werte.map(esc).join(' · ')}</div>` : '') + '</div>').join('')}</div>` +
      (g.hinweise ? L`<details class="notiz"><summary>Notiz der KI zum Bild</summary><div class="leise klein">${esc(g.hinweise)}</div></details>` : '')
    : L('<div class="leise klein">Noch nicht eingelesen.</div>');
}
async function gearEinlesen(bild, knopf) {
  $('#gear-meldung').innerHTML = L('<span class="denkt">Die KI liest die Ausrüstung aus dem Bild</span>');
  if (knopf) knopf.disabled = true;
  try {
    const r = await api('/api/guide/ausruestung', { akt: S.berechnet.akt, bild });
    $('#gear-meldung').innerHTML = L`<span class="gut">${r.eingelesen.anzahl} Slots für ${esc(r.eingelesen.akt)} eingelesen.</span>`;
    poll(true);
  } catch (e) { $('#gear-meldung').innerHTML = `<span class="fehler">${esc(e.message)}</span>`; }
  if (knopf) knopf.disabled = false;
}
$('#gear-shot').addEventListener('click', e => gearEinlesen(null, e.target));
addEventListener('paste', e => {
  if (!$('#tab-charakter').classList.contains('aktiv')) return;
  const datei = [...(e.clipboardData?.files || [])].find(f => f.type.startsWith('image/'));
  if (!datei) return;
  e.preventDefault();
  const r = new FileReader();
  r.onload = () => gearEinlesen(r.result, $('#gear-shot'));
  r.readAsDataURL(datei);
});

// ---------- Beute ----------
async function ladeDrops() { const j = await api('/api/drops'); drops = j.drops; auf = j.aufbewahrt || []; dropsHash = j.drops_hash; renderBeute(); renderAufbewahrt(); }
const KAT = { ausruestung: L('Ausrüstung'), waehrung: L('Währung'), flask: L('Flask'), charm: L('Charm'), sonstiges: L('Sonstiges') };
function deltaZeile(label, vorher, nachher, einheit = '', niedrigerBesser = false) {
  const d = Math.round((nachher - vorher) * 10) / 10, besser = niedrigerBesser ? d < 0 : d > 0;
  const kl = d === 0 ? 'gleich' : besser ? 'plus' : 'minus';
  return `<div class="delta"><span>${label}</span><span><span class="vn">${fmt(vorher)}${einheit} → ${fmt(nachher)}${einheit}</span> <span class="${kl}">${d > 0 ? '+' : ''}${fmt(d)}${einheit}</span></span></div>`;
}
function waystoneKarte(d) {
  const it = d.item, w = d.waystone;
  const urteil = { gefährlich: [L('Vorsicht'), 'u-weg ws-rot'], vorsicht: [L('Aufpassen'), 'u-aufheben'], ok: [L('Für deinen Build ok'), 'u-anlegen'] }[w.urteil];
  const boni = Object.entries(w.boni).map(([k, v]) => `<span class="ws-bonus">${esc(k)}: <b>${esc(v)}</b></span>`).join('');
  const mods = w.mods.map(m => `<div class="ws-mod ${m.stufe || ''}">${esc(m.text)}${m.grund ? `<span class="leise klein"> · ${esc(LS(m.grund))}</span>` : ''}</div>`).join('');
  const r = L`<div class="vgl-kopf">${esc(d.zeit.slice(11, 16))} · Waystone${w.tier ? L(' Tier ') + w.tier : ''} · ` +
    (d.markt ? `${marktChip(d.markt)} · ` : '') +
    `<span class="urteil ${urteil[1]}">${urteil[0]}</span>` +
    (d.urteil ? L` · <span class="urteil u-${d.urteil.toLowerCase()}">KI: ${esc(LS(d.urteil))}</span>` : '') + `</div>` +
    (boni ? `<div class="ws-boni">${boni}</div>` : '') + (mods || L('<div class="leise">Keine Mods erkannt.</div>')) +
    L`<div class="leise klein" style="margin-top:6px">Einschätzung der App: rot = gefährlich für deinen Build, gelb = aufpassen. Die KI bewertet genauer.</div>` +
    L`<div class="knopfgruppe" style="margin-top:10px"><button class="knopf gold klein" data-aktion="ki" data-id="${d.id}">KI fragen</button>` +
    L`<button class="knopf klein" data-aktion="archiv" data-id="${d.id}">Archivieren</button></div><div class="ki-antwort md" id="ki-${d.id}"></div>`;
  return `<div class="beute-karte"><div class="beute-links">${iconImg(it.icon_namen, 'beute-icon')}${itemHtml(it)}</div>` +
    L`<div class="fenster vergleich"><h4>Waystone-Check</h4>${r}</div></div>`;
}
// Markt-Angebot: Preis und ob er aus dem Lager bezahlbar ist (rechnet die App, die KI bekommt dieselben Zahlen)
function marktChip(m) {
  const stand = m.hat == null ? L('Bestand unbekannt') : m.bezahlbar ? L`du hast ${fmt(m.hat)} · ${m.anteil} %` : L`du hast ${fmt(m.hat)}: reicht nicht`;
  return L`<span class="quelle-markt ${m.bezahlbar === false ? 'zu-teuer' : ''}" title="Preisnotiz: ${esc(m.roh)}">Markt · ${esc(m.anzeige)}</span>` +
    ` <span class="leise klein">(${esc(stand)})</span>`;
}
function beuteKarte(d) {
  const it = d.item, v = d.vergleich;
  if (!it) return `<div class="beute-karte"><pre>${esc(d.text)}</pre></div>`;
  if (d.waystone) return waystoneKarte(d);
  const markt = d.markt, vomHaendler = !markt && d.haendler !== null && d.haendler !== undefined, zuKaufen = vomHaendler || !!markt;
  let r = `<div class="vgl-kopf">${esc(d.zeit.slice(11, 16))} · ${KAT[v.kategorie] || v.kategorie}` +
    (d.urteil ? L` · <span class="urteil u-${d.urteil.toLowerCase()}" title="Letztes Urteil der KI zu diesem Item">KI: ${esc(LS(d.urteil))}</span>` : '') +
    ` · ${wikiLink(wikiName(it))}` +
    (markt ? ` · ${marktChip(markt)}` : '') +
    (vomHaendler ? L` · <span class="quelle-haendler">Händlerware${d.haendler ? L(' bei ') + esc(d.haendler) : ''}</span>` : '') +
    (markt ? '' : L`<button class="knopf mini" data-aktion="quelle" data-id="${d.id}" data-haendler="${vomHaendler ? '' : '1'}" title="Falls die App sich geirrt hat">${vomHaendler ? L('Ist ein Drop') : L('Ist Händlerware')}</button>`) + '</div>';
  if (d.craft) r += L`<div class="hinweis craft">⚒ Craft-Ergebnis: ${d.craft.art === 'archiv'
    ? L`vorher „${esc(d.craft.name)}“ (archiviert ${esc(d.craft.zeit.slice(11, 16))})` : L`dein getragenes „${esc(d.craft.name)}“`}. Die KI bekommt das Vorher und ihre Empfehlung mit.</div>`;
  r += v.hinweise.map(h => `<div class="hinweis">${esc(LS(h))}</div>`).join('');
  for (const va of v.varianten) {
    const jetzt = va.resi.filter(x => x.akt === S.berechnet.akt), next = va.resi.filter(x => x.akt === S.berechnet.akt + 1);
    r += L`<div class="variante"><div class="var-titel">Statt ${esc(LS(va.slot_label))}${va.alt_name ? ' · ' + esc(va.alt_name) : L(' (leer)')}</div><div class="deltas">` +
      va.deltas.map(x => deltaZeile(esc(LS(x.label)), x.vorher, x.nachher, x.einheit, x.niedriger_besser)).join('') +
      jetzt.map(x => deltaZeile(`<span class="e-${x.element}">${ELEM[x.element]}</span>`, x.vorher, x.nachher, '%')).join('') + '</div>' +
      (next.length ? L`<div class="leise klein">In Akt ${S.berechnet.akt + 1}: ${next.map(x => `${ELEM[x.element]} ${x.vorher} → ${x.nachher}`).join(' · ')}</div>` : '') +
      (va.infos || []).map(i => `<div class="var-info klein">${esc(LS(i))}</div>`).join('') +
      ((va.weitere || []).length ? L`<details class="weitere"><summary>Weitere Werte (${va.weitere.length})</summary>` +
        va.weitere.map(x => `<div class="delta"><span>${esc(LS(x.label))}</span><span class="vn">${x.vorher.map(fmt).join('–')} → ${x.nachher.map(fmt).join('–')}</span></div>`).join('') +
        L('<div class="leise klein">Summe über alle getragenen Teile. Ob ein Wert zählt, hängt vom Build ab; die KI bekommt dieselbe Liste.</div></details>') : '') +
      (!va.deltas.length && !va.resi.length && !(va.infos || []).length ? L('<div class="leise">Keine Änderung an den erfassten Werten.</div>') : '') +
      va.warnungen.map(w => `<div class="warnung">⚠ ${esc(LS(w))}</div>`).join('') +
      `<div class="knopfgruppe" style="margin-top:6px"><button class="knopf klein" data-aktion="anlegen" data-id="${d.id}" data-slot="${va.slot}">${zuKaufen ? L('Gekauft: anlegen als') : L('Anlegen als')} ${esc(LS(va.slot_label))}</button></div></div>`;
  }
  r += basisHtml(d.basis) + stufenHtml(it) + craftingHtml(d.crafting);
  r += L`<div class="knopfgruppe" style="margin-top:10px"><button class="knopf gold klein" data-aktion="ki" data-id="${d.id}">KI fragen</button>` +
    L`<button class="knopf klein${d.urteil === 'Aufheben' ? ' gold' : ''}" data-aktion="aufbewahren" data-id="${d.id}" title="Du legst es ins Lager: Es kommt in die Liste „Aufbewahrt“, und die KI weiß bei jeder Frage, dass du es hast.">${zuKaufen ? L('Gekauft: aufbewahren') : L('Aufbewahren')}</button>` +
    L`<button class="knopf klein" data-aktion="archiv" data-id="${d.id}">Archivieren</button></div><div class="ki-antwort md" id="ki-${d.id}"></div>`;
  return `<div class="beute-karte"><div class="beute-links">${iconImg(it.icon_namen, 'beute-icon')}${itemHtml(it)}</div>` +
    L`<div class="fenster vergleich"><h4>Vergleich</h4>${r}</div></div>`;
}
function renderBeute() {
  const liste = $('#beute-liste'), offen = {};
  $$('.ki-antwort[id^="ki-"]', liste).forEach(el => { if (el.innerHTML) offen[el.id] = el.innerHTML; });
  $('#beute-info').textContent = drops.length ? L`${drops.length} neue${drops.length === 1 ? 's' : ''} Item${drops.length === 1 ? '' : 's'}` : '';
  $('#alle-pruefen').hidden = $('#alle-archiv').hidden = !drops.length;
  liste.innerHTML = drops.length ? drops.slice().reverse().map(beuteKarte).join('')
    : L`<div class="leer-hinweis${auf.length ? ' klein-leer' : ''}">Keine neue Beute. Im Spiel Strg+Alt+C auf ein Item drücken, es erscheint hier sofort.</div>`;
  for (const [id, html] of Object.entries(offen)) { const el = document.getElementById(id); if (el) el.innerHTML = html; }
}
// Aufbewahrt: liegt im Lager, die KI kennt diese Items und ihre Begründung von damals
function grundKurz(g) {
  const z = String(g || '').split('\n').map(s => s.trim()).filter(s => s && !/^\(\d{4}-/.test(s) && !/^#/.test(s));
  const s = z.slice(0, 3).join(' ').replace(/\*\*/g, '').replace(/^- /, '').replace(/ - /g, ' · ');
  return s.length > 280 ? s.slice(0, s.lastIndexOf(' ', 270)) + ' …' : s;
}
function aufKarte(a) {
  const it = a.item, v = a.vergleich;
  if (!it) return '';
  const varianten = (v?.varianten || []).map(va => {
    const resi = va.resi.filter(x => x.akt === S.berechnet.akt + 1 && x.vorher !== x.nachher)
      .map(x => `<span class="e-${x.element}">${ELEM[x.element]}</span> ${x.vorher}→${x.nachher}`);
    const werte = va.deltas.filter(x => x.vorher !== x.nachher).slice(0, 4)
      .map(x => `${esc(LS(x.label))} <span class="${(x.nachher > x.vorher) !== !!x.niedriger_besser ? 'plus' : 'minus'}">${x.nachher > x.vorher ? '+' : ''}${fmt(x.nachher - x.vorher)}</span>`);
    return L`<div class="auf-variante"><button class="knopf mini" data-auf="anlegen" data-id="${a.id}" data-slot="${va.slot}">Anlegen als ${esc(LS(va.slot_label))}</button>` +
      `<span class="klein">${[...werte, ...resi].join(' · ') || L('<span class="leise">keine Änderung</span>')}` +
      `${resi.length ? L` <span class="leise">(Akt ${S.berechnet.akt + 1})</span>` : ''}</span>` +
      va.warnungen.map(w => `<div class="warnung klein">⚠ ${esc(LS(w))}</div>`).join('') + '</div>';
  }).join('');
  return `<div class="auf-karte fenster"><div class="auf-kopf">${iconImg(it.icon_namen, 'auf-icon')}` +
    `<div><div class="auf-name ${rarKlasse(it)}" data-auf-tip="${a.id}">${esc(it.name)}</div>` +
    L`<div class="leise klein">${esc(it.basis && it.basis !== it.name ? it.basis + ' · ' : '')}aufbewahrt seit ${zeitKurz(a.zeit)}</div></div>` +
    L`<span class="knopfgruppe">${wikiLink(wikiName(it))}<button class="knopf mini auf-weg" data-auf="weg" data-id="${a.id}" title="Verkauft, zerlegt oder nicht mehr im Lager">Weg</button></span></div>` +
    (a.urteil ? L`<div><span class="urteil u-${a.urteil.toLowerCase()}" title="Neuestes Urteil der KI">KI jetzt: ${esc(LS(a.urteil))}</span></div>` : '') +
    ((a.grund_aktuell || a.grund) ? L`<div class="auf-grund klein">KI: ${esc(grundKurz(a.grund_aktuell || a.grund))}</div>` : '') + varianten + basisHtml(a.basis) + stufenHtml(it) + craftingHtml(a.crafting) + '</div>';
}
function renderAufbewahrt() {
  $('#aufbewahrt').hidden = !auf.length;
  $('#auf-liste').innerHTML = auf.slice().reverse().map(aufKarte).join('');
}
$('#auf-pruefen').addEventListener('click', e => kiAufruf($('#ki-auf'), '/api/ai/aufbewahrt', {}, e.target));
$('#aufbewahrt').addEventListener('click', async e => {
  const k = e.target.closest('[data-auf]');
  const a = k && auf.find(x => x.id === k.dataset.id);
  if (!a) return;
  if (k.dataset.auf === 'weg' && !confirm(L`„${a.item.name}“ aus der Liste nehmen (verkauft, zerlegt oder weg)?`)) return;
  if (k.dataset.auf === 'anlegen' && !confirm(L`„${a.item.name}“ als ${S.slot_label[k.dataset.slot]} anlegen? Das alte Item wandert ins Archiv.`)) return;
  try { await api('/api/aufbewahrt', { aktion: k.dataset.auf, id: a.id, slot: k.dataset.slot }); } catch (err) { return alert(err.message); }
  await ladeDrops(); poll(true);
});
tooltipBereich($('#aufbewahrt'), el => { const k = el.closest('[data-auf-tip]'); const a = k && auf.find(x => x.id === k.dataset.aufTip); return a ? itemHtml(a.item) : null; });

async function kiAufruf(el, pfad, daten, knopf) {
  el.innerHTML = L('<div class="denkt">Die KI denkt nach, meist 10–60 Sekunden</div>');
  if (knopf) knopf.disabled = true;
  try {
    const r = await api(pfad, daten);
    el.innerHTML = md(r.antwort) + `<div class="ki-meta">${esc(r.modell || L('KI'))}${r.experimentell ? L(' (experimentell)') : ''} · ${r.dauer_ms ? fmt(Math.round(r.dauer_ms / 1000)) + ' s' : ''}${(r.gekuerzt || []).length ? L` · aus Platzgründen ohne: ${esc(r.gekuerzt.map(x => LS(x)).join(', '))}` : ''}</div>`;
  } catch (e) { el.innerHTML = L`<div class="fehler">Fehler: ${esc(e.message)}</div>`; }
  if (knopf) knopf.disabled = false;
}
$('#beute-liste').addEventListener('click', async e => {
  const k = e.target.closest('[data-aktion]');
  const d = k && drops.find(x => x.id === k.dataset.id);
  if (!d) return;
  if (k.dataset.aktion === 'ki') return kiAufruf($('#ki-' + d.id), '/api/ai/check', { ids: [d.id] }, k);
  if (k.dataset.aktion === 'quelle') { await api('/api/drops/quelle', { id: d.id, haendler: !!k.dataset.haendler }); return ladeDrops(); }
  if (k.dataset.aktion === 'archiv') { await api('/api/drops/archive', { ids: [d.id] }); await ladeDrops(); return poll(true); }
  if (k.dataset.aktion === 'aufbewahren') { await api('/api/drops/aufbewahren', { id: d.id }); await ladeDrops(); return poll(true); }
  if (k.dataset.aktion === 'anlegen') {
    const slot = k.dataset.slot;
    if (!confirm(L`„${d.item.name}“ als ${S.slot_label[slot]} anlegen? Das alte Item wandert ins Archiv.`)) return;
    try { await api('/api/drops/equip', { id: d.id, slot }); } catch (err) { return alert(err.message); }
    await ladeDrops(); poll(true);
  }
});
$('#alle-pruefen').addEventListener('click', e => { if (drops.length) kiAufruf($('#ki-sammel'), '/api/ai/check', { ids: [] }, e.target); });
$('#gesamt-beute').addEventListener('click', e => kiAufruf($('#ki-sammel'), '/api/ai/gesamt', {}, e.target));
$('#gesamt-berater').addEventListener('click', e => kiAufruf($('#antwort-neu'), '/api/ai/gesamt', {}, e.target));
$('#alle-archiv').addEventListener('click', async () => {
  if (!drops.length || !confirm(L`Alle ${drops.length} Items ins Archiv verschieben?`)) return;
  await api('/api/drops/archive', {}); $('#ki-sammel').innerHTML = ''; await ladeDrops(); poll(true);
});

// ---------- Lager (Stash) ----------
let lagerTab = 'currency', lagerListe = false, wombWahl = 'Lavish Wombgift';
const TAB_FARBE = { currency: 'gruen', essence: 'blau', Augments: 'orange', fragments: 'gelb', delirium: 'grau', ritual: 'rot', Breach: 'violett', expedition: 'tuerkis', abyss: 'oliv' };
const lagerAnzahl = n => S.lager.items?.[n]?.anzahl || 0;
const ICON_ALT = { 'Sanguar Resin': 'Crimson Copper', 'Sanguar Thread': 'Crimson Leather', 'Sanguar Oil': 'Crimson Silver' };
const lagerIcon = n => iconImg([n, ICON_ALT[n]]);
const RASTER_MAX = 96; // eine Seite Wombgifts: 12 × 8
function loseItems() {
  // Jedes Item liegt in seinem Reiter. Nur was nirgends einen festen Platz hat, kommt in die Reserveplätze der Währung
  const fest = new Set();
  LAYOUT.tabs.forEach(t => t.slots.forEach(s => s.item && fest.add(s.item)));
  return Object.keys(S.lager.items || {}).filter(n => !fest.has(n) && lagerAnzahl(n) > 0).sort();
}
function stashHtml(t) {
  const lose = t.id === 'currency' ? loseItems() : [];
  const reserve = t.slots.filter(s => s.art === 'reserve').sort((a, b) => (a.y - b.y) || (a.x - b.x));
  const imRaster = Math.min(lagerAnzahl(wombWahl), RASTER_MAX);
  let zelle = 0;
  // Leere Plätze zeigen ihr Item abgedunkelt, vorhandene in normalen Farben. Rahmen: schlicht, Bronze, Gold wie im Spiel.
  const RAHMEN = ['', ' bronze', ' gold'];
  const rang = n => t.id !== 'currency' ? '' : /^Greater /.test(n) ? '<span class="rang">II</span>' : /^Perfect /.test(n) ? '<span class="rang">III</span>' : '';
  const slots = t.slots.map(s => {
    const lage = `style="left:${s.x}%;top:${s.y}%;width:${s.w}%;height:${s.h}%"`;
    if (s.art === 'mulde') return `<div class="sslot mulde" ${lage}></div>`;
    if (s.art === 'auswahl') {
      const n = lagerAnzahl(s.item);
      return `<div class="sslot wahl bronze ${n ? 'voll' : 'leer'} ${s.item === wombWahl ? 'aktiv' : ''}" ${lage} data-name="${esc(s.item)}" data-wahl="1">${lagerIcon(s.item)}${n ? `<span class="anz">${n}</span>` : ''}</div>`;
    }
    if (s.art === 'zelle') return zelle++ < imRaster ? `<div class="sslot voll zelle" ${lage} data-name="${esc(wombWahl)}">${lagerIcon(wombWahl)}</div>` : `<div class="sslot zelle" ${lage}></div>`;
    const name = s.art === 'reserve' ? (lose[reserve.indexOf(s)] || '') : s.item, n = name ? lagerAnzahl(name) : 0;
    if (!name) return `<div class="sslot reserve" ${lage}></div>`;
    return `<div class="sslot ${n ? 'voll' : 'leer'}${RAHMEN[s.stufe || 0]}" ${lage} data-name="${esc(name)}">${lagerIcon(name)}${rang(name)}${n ? `<span class="anz">${n}</span>` : ''}</div>` +
      (s.marke ? `<div class="omen-marke" style="left:${s.x}%;top:${s.y}%">${lagerIcon(s.marke)}</div>` : '');
  }).join('');
  return `<div class="stash" style="aspect-ratio:${t.seitenverhaeltnis};background-image:url('/static/frames/stash-${t.id}.webp')">${slots}</div>` +
    (lose.length > reserve.length ? L`<div class="leise klein">Kein Reserveplatz mehr frei für: ${esc(lose.slice(reserve.length).join(', '))}</div>` : '');
}
const LISTEN_GRUPPEN = [
  [L('Orbs'), n => /\bOrb\b/.test(n) && !/Shard/.test(n)], [L('Shards'), n => /Shard/.test(n)], [L('Runen'), n => /Rune$/.test(n)],
  [L('Essenzen'), n => /Essence/.test(n)], [L('Desecration'), n => /(Jawbone|Rib|Collarbone|Cranium|Vertebrae)$/.test(n)],
  [L('Burg-Materialien'), n => /^(Crimson|Scarlet|Vermilion|Sanguar)|Bloodstone/.test(n)],
  [L('Qualität'), n => /(Etcher|Scrap|Whetstone|Bauble|Prism)/.test(n)],
  [L('Omen'), n => /^Omen of|Saga$/.test(n)], [L('Breach'), n => /Catalyst|Breach|Wombgift/.test(n)],
  [L('Delirium'), n => /Liquid|Simulacrum|Raven's Reflection/.test(n)],
  [L('Expedition'), n => /Alloy|Flux$|Verisium|Crest of|Logbook|Triskelion|Starlit/.test(n)],
  [L('Fragmente'), n => /Fragment|Fate$|^Origin|King$|Shadows|Kulemak|Tablet|Ultimatum|Reliquary/.test(n)], [L('Sonstiges'), () => true],
];
function listeHtml() {
  const gruppen = LISTEN_GRUPPEN.map(([name]) => [name, []]);
  for (const [n, v] of Object.entries(S.lager.items || {}).sort()) if (v.anzahl) gruppen[LISTEN_GRUPPEN.findIndex(([, f]) => f(n))][1].push([n, v]);
  return '<div class="liste">' + gruppen.filter(([, l]) => l.length).map(([name, l]) => `<h4>${name}</h4>` + l.map(([n, v]) =>
    `<div class="listen-zeile">${lagerIcon(n)}<span>${esc(n)}</span><input type="number" min="0" value="${esc(v.anzahl)}" data-lager="${esc(n)}"></div>`).join('')).join('') + '</div>';
}
function renderLager() {
  if (!LAYOUT || !S || $('#lager').contains(document.activeElement)) return;
  const aktiv = LAYOUT.tabs.find(t => t.id === lagerTab) || LAYOUT.tabs[0];
  const haupt = [];
  for (const t of LAYOUT.tabs) { const id = t.gruppe || t.id; if (!haupt.some(h => h.id === id)) haupt.push({ id, titel: t.gruppe || t.titel, erster: t.id }); }
  const gruppe = aktiv.gruppe || aktiv.id;
  $('#lager-tabs').innerHTML = haupt.map(h => `<button class="sreiter ${TAB_FARBE[h.id] || 'grau'} ${!lagerListe && gruppe === h.id ? 'aktiv' : ''}" ` +
    `data-tab="${h.erster}">${esc(LS(h.titel))}</button>`).join('');
  $('#lager-untertabs').innerHTML = !lagerListe && aktiv.gruppe ? LAYOUT.tabs.filter(t => t.gruppe === aktiv.gruppe)
    .map(t => `<button class="sreiter unter ${t.id === aktiv.id ? 'aktiv' : ''}" data-tab="${t.id}">${esc(LS(t.titel))}</button>`).join('') : '';
  $('#lager').innerHTML = lagerListe ? listeHtml() : stashHtml(aktiv);
  $('#lager-ansicht').textContent = lagerListe ? L('Als Stash') : L('Als Liste');
  $('#lager-info').textContent = lagerListe ? L('Alle vorhandenen Items. Anzahl direkt ändern.')
    : L('Platz anklicken, um die Anzahl zu ändern. Items ohne festen Platz liegen in den Reserveplätzen der Währung.');
  $$('[data-lager]').forEach(inp => inp.addEventListener('change', async () => { await api('/api/lager/set', { name: inp.dataset.lager, anzahl: +inp.value }); poll(true); }));
}
const wechsleLager = e => { const b = e.target.closest('[data-tab]'); if (b) { lagerTab = b.dataset.tab; lagerListe = false; renderLager(); history.replaceState(null, '', '#lager/' + lagerTab); } };
$('#lager-tabs').addEventListener('click', wechsleLager);
$('#lager-untertabs').addEventListener('click', wechsleLager);
$('#lager-ansicht').addEventListener('click', () => { lagerListe = !lagerListe; renderLager(); });
tooltipBereich($('#lager'), t => {
  const el = t.closest('.sslot');
  if (!el || !el.dataset.name) return '';
  const n = el.dataset.name, v = S.lager.items?.[n], waehlen = el.dataset.wahl && n !== wombWahl;
  return namensTip(n, (v?.anzahl ? L`<div>Im Lager: <span class="tt-weiss">${v.anzahl}</span></div>` +
    (v.aktualisiert ? L`<div class="tt-grau klein">erfasst ${zeitKurz(v.aktualisiert)}</div>` : '')
    : L('<div class="tt-grau">nicht vorhanden</div>')) + `<div class="tt-grau klein">${waehlen ? L('Klicken zum Anzeigen') : L('Klicken zum Ändern')}</div>`);
});
$('#lager').addEventListener('click', async e => {
  const el = e.target.closest('.sslot');
  if (!el || !el.dataset.name) return;
  const n = el.dataset.name;
  if (el.dataset.wahl && n !== wombWahl) { wombWahl = n; renderLager(); return; }
  const neu = prompt(L`Anzahl „${n}“:`, lagerAnzahl(n));
  if (neu === null || neu.trim() === '' || isNaN(+neu)) return;
  await api('/api/lager/set', { name: n, anzahl: Math.max(0, Math.round(+neu)) });
  poll(true);
});

// ---------- Berater: KI, Ziele, Quests ----------
async function ladeBerater() {
  const j = await api('/api/notes');
  $('#wissen').innerHTML = md(j.wissen);
  $('#patch-md').innerHTML = md(j.patch_md);
  ladeSpieldaten();
  const kopf = /^## (\d{4})-(\d{2})-(\d{2}) (\d{2}:\d{2}):\d{2} · (.*)$/m;
  const eintraege = (j.ki || '').split(/^(?=## \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} · )/m).filter(x => kopf.test(x)).reverse();
  const eintrag = e => {
    const m = e.match(kopf), rumpf = e.slice(e.indexOf('\n') + 1);
    return `<details class="ki-eintrag"><summary><span class="wann">${zeitKurz(`${m[1]}-${m[2]}-${m[3]} ${m[4]}`)}</span> ${esc(LS(m[5]))}</summary>${md(rumpf)}</details>`;
  };
  const SICHTBAR = 10, aeltere = eintraege.slice(SICHTBAR);
  $('#ki-verlauf').innerHTML = eintraege.length ? L('<h3>Frühere Antworten</h3>') + eintraege.slice(0, SICHTBAR).map(eintrag).join('') +
    (aeltere.length ? L`<details class="aeltere"><summary>Ältere Antworten anzeigen (${aeltere.length})</summary>${aeltere.map(eintrag).join('')}</details>` : '') : '';
}
$('#frage-senden').addEventListener('click', async e => {
  const frage = $('#frage').value.trim();
  if (!frage) return;
  await kiAufruf($('#antwort-neu'), '/api/ai/frage', { frage }, e.target);
  ladeBerater();
});
$('#frage').addEventListener('keydown', e => { if (e.key === 'Enter' && e.ctrlKey) $('#frage-senden').click(); });
function renderZiele() {
  const box = $('#ziele');
  if (box.contains(document.activeElement)) return;
  const ziele = S.ziele || [];
  box.innerHTML = ziele.length ? ziele.map(z => `<div class="ziel"><label><input type="checkbox" data-ziel="${esc(z.id)}" ${z.erledigt ? 'checked' : ''}>` +
    L`<span class="${z.erledigt ? 'erledigt' : ''}">${esc(z.text)}</span></label><button class="ziel-weg" data-ziel-weg="${esc(z.id)}" title="Löschen">×</button></div>`).join('')
    : L('<div class="leise">Keine Ziele.</div>');
}
async function zielAktion(d) { try { S.ziele = (await api('/api/ziele', d)).ziele; renderZiele(); } catch (e) { alert(e.message); } }
$('#ziele').addEventListener('change', e => { const cb = e.target.closest('[data-ziel]'); if (cb) zielAktion({ aktion: 'erledigt', id: cb.dataset.ziel, erledigt: cb.checked }); });
$('#ziele').addEventListener('click', e => { const b = e.target.closest('[data-ziel-weg]'); if (b && confirm(L('Ziel löschen?'))) zielAktion({ aktion: 'loeschen', id: b.dataset.zielWeg }); });
$('#ziel-plus').addEventListener('click', () => { const t = $('#ziel-text').value.trim(); if (t) { $('#ziel-text').value = ''; zielAktion({ aktion: 'neu', text: t }); } });
$('#ziel-text').addEventListener('keydown', e => { if (e.key === 'Enter') $('#ziel-plus').click(); });
function renderQuests() {
  const box = $('#quests');
  if (box.contains(document.activeElement)) return;
  const jetztAkt = S.berechnet.akt, gebiet = S.status.gebiet || S.spiel?.ort;
  const nachAkt = new Map();
  for (const q of S.char.quests || []) { if (!nachAkt.has(q.akt)) nachAkt.set(q.akt, []); nachAkt.get(q.akt).push(q); }
  const zeile = q => {
    const hier = gebiet && q.gebiet === gebiet;
    const bild = (S.quest_bilder || {})[q.id];
    return `<label class="${hier ? 'quest-hier' : ''}"><input type="checkbox" data-quest="${esc(q.id)}" ${q.erledigt ? 'checked' : ''}>` +
      `<i class="quest-bild">${bild ? iconImg([bild]) : ''}</i><span class="${q.erledigt ? 'erledigt' : ''}">` +
      `${esc(LS(q.name.split(' (')[0]))} <span class="leise">${esc(q.gebiet || '')}</span> · <b>${esc(LS(q.belohnung || ''))}</b></span></label>`;
  };
  let h = '';
  for (const [akt, qs] of nachAkt) {
    const name = akt >= 7 ? L('Endgame') : L('Akt ') + akt;
    if (akt < jetztAkt && qs.every(q => q.erledigt)) {  // fertige Akte: eine Zeile, aufklappbar
      h += L`<details class="akt-fertig" data-akt="${akt}" ${renderQuests.offen.has(akt) ? 'open' : ''}><summary>${name} <span class="leise">· alle ${qs.length} erledigt</span></summary>${qs.map(zeile).join('')}</details>`;
    } else {
      h += `<div class="akt-kopf${akt === jetztAkt ? ' jetzt' : ''}">${name}${akt === jetztAkt ? L(' · du bist hier') : ''}</div>` + qs.map(zeile).join('');
    }
  }
  box.innerHTML = h;
}
renderQuests.offen = new Set();
$('#quests').addEventListener('toggle', e => {
  const d = e.target.closest('.akt-fertig');
  if (d) d.open ? renderQuests.offen.add(+d.dataset.akt) : renderQuests.offen.delete(+d.dataset.akt);
}, true);
$('#quests').addEventListener('change', e => { const cb = e.target.closest('[data-quest]'); if (cb) speichereChar({ quests: { [cb.dataset.quest]: cb.checked } }); });

// ---------- Berater: Patch-Stand ----------
function renderPatch() {
  const p = S.patch || {}, neu = p.neu || [];
  $('#patch-stand').textContent = p.stand || L('unbekannt');
  $('#patch-neu').innerHTML = neu.length
    ? L`<span class="hinweis">Neu: ${neu.map(n => esc(LS(n.name)) + (n.nur_hotfix ? L(' (neuer Hotfix)') : '') + (n.quelle === 'datei' ? L(' (Datei)') : L(' (Wiki)'))).join(', ')}</span>`
    : `<span class="leise">${p.fehler ? esc(LS(p.fehler)) : L('Aktuell') + (p.geprueft ? L` · im Wiki geprüft um ${p.geprueft.slice(11, 16)}` : '')}</span>`;
  $('#patch-auswerten').hidden = !neu.length;
  const sd = S.spieldaten || {};
  $('#berater-neu').textContent = neu.length || sd.warnungen ? '!' : '';
  $('#sd-stand').textContent = sd.geprueft ? `${zeitKurz(sd.geprueft)}` : L('noch nicht geladen');
  $('#sd-info').innerHTML = sd.laeuft ? L`<span class="denkt">Prüft: ${esc(LS(sd.text || ''))}</span>`
    : sd.fehler ? `<span class="fehler">${esc(LS(sd.fehler))}</span>`
    : sd.warnungen ? L`<span class="hinweis">${sd.warnungen} Hinweis${sd.warnungen > 1 ? 'e' : ''}, siehe unten</span>`
    : sd.geprueft ? L('<span class="leise">Aktuell, keine Widersprüche zum Spiel</span>') : '';
  $('#sd-pruefen').disabled = !!sd.laeuft;
  if (renderPatch.lief && !sd.laeuft) { ladeSpieldaten(); ladeDrops(); }
  renderPatch.lief = !!sd.laeuft;
}
// Was die letzte Prüfung ergeben hat: Widersprüche, betroffene Items, feste Listen, geänderte Werte
async function ladeSpieldaten() {
  try { zeigeSpieldaten(await api('/api/spieldaten')); }
  catch (e) { $('#sd-liste').innerHTML = L`<div class="fehler">Bericht nicht lesbar: ${esc(e.message)}</div>`; }
}
function zeigeSpieldaten(j) {
  const teile = [], zeile = (a, b) => `<div class="sd-punkt"><b>${esc(a)}</b> ${b}</div>`;
  if ((j.abweichungen || []).length) teile.push(L('<h4>Widerspruch zum Spiel</h4>') + j.abweichungen.map(a => zeile(a.item, L`${esc(a.mod)}: im Spiel ${esc(bereich(a.spiel))}, in den Daten ${esc(bereich(a.daten))}`)).join(''));
  if ((j.betroffen || []).length) teile.push(L('<h4>Deine Items mit geänderten Mods</h4>') + j.betroffen.map(a => zeile(`${a.ort}: ${a.item}`, `${esc(a.mod)}: ${esc(bereich(a.alt))} → ${esc(bereich(a.neu || L('entfernt')))}`)).join(''));
  if ((j.fakten || []).length) teile.push(L('<h4>Feste Listen der App</h4>') + j.fakten.map(f => zeile(`${f.ok ? '✓' : f.ok === false ? '⚠' : '?'} ${LS(f.thema)}`,
    f.ok ? L`<span class="leise">stimmt mit ${esc(LS(f.quelle))} überein</span>` : f.punkte.map(p => esc(bereich(LS(p)))).join('; '))).join(''));
  for (const b of j.berichte || []) {
    const kopf = `${zeitKurz(b.zeit)}`;
    const fehl = Object.keys(b.fehler || {});
    teile.push(`<h4>${kopf} · ${b.erstmals ? L`${b.seiten} Item-Arten erstmals geladen` : L`${b.anzahl} Änderung${b.anzahl === 1 ? '' : 'en'}`}</h4>` +
      (fehl.length ? L`<div class="hinweis">Nicht lesbar, alter Stand bleibt: ${esc(fehl.join(', '))}</div>` : '') +
      b.aenderungen.slice(0, 30).map(a => zeile(a.name, `${a.art === 'geändert' ? `${esc(bereich(a.alt))} → ${esc(bereich(a.neu))}` : `${LS(a.art)}: ${esc(bereich(a.neu || a.alt))}`} <span class="leise">(${esc(a.seiten.slice(0, 3).join(', ').replace(/_/g, ' '))}${a.seiten.length > 3 ? ` +${a.seiten.length - 3}` : ''})</span>`)).join('') +
      (b.anzahl > 30 ? L`<div class="leise">und ${b.anzahl - 30} weitere</div>` : ''));
  }
  if (j.probe) teile.push(L`<div class="leise">Kontrolle mit deinen Items: ${j.probe[0]} von ${j.probe[1]} Mods stimmen mit dem Spiel überein.</div>`);
  $('#sd-liste').innerHTML = teile.join('') || L('<div class="leise">Noch nichts geprüft.</div>');
}
$('#sd-pruefen').addEventListener('click', async e => {
  e.target.disabled = true;
  try { await api('/api/spieldaten/pruefen', {}); renderPatch.lief = true; await poll(true); } catch (err) { alert(err.message); e.target.disabled = false; }
});
$('#patch-pruefen').addEventListener('click', async e => {
  e.target.disabled = true;
  try { await api('/api/patch/pruefen', {}); await poll(true); } catch (err) { alert(err.message); }
  e.target.disabled = false;
});
$('#patch-auswerten').addEventListener('click', async e => {
  const k = e.target;
  k.disabled = true; $('#patch-meldung').innerHTML = L('<span class="denkt">Die KI wertet die Patch Notes aus, das kann ein paar Minuten dauern</span>');
  try {
    const r = await api('/api/ai/patch', {});
    $('#patch-meldung').innerHTML = L`<span class="hinweis">Ausgewertet. Neuer Stand: ${esc(r.stand)}. Die Zusammenfassung ist aktualisiert.</span>`;
    await ladeBerater(); await poll(true);
    $('#patch-md').closest('details').open = true;
  } catch (err) { $('#patch-meldung').innerHTML = L`<span class="fehler">Fehler: ${esc(err.message)}</span>`; }
  k.disabled = false;
});

// ---------- Archiv: Verlauf und Dateien ----------
let archivAuswahl = 'verlauf';
async function ladeArchiv() {
  const j = await api('/api/archive');
  const knopf = n => `<button data-datei="${esc(n)}" class="${archivAuswahl === n ? 'aktiv' : ''}">${esc(n.split('/').pop())}</button>`;
  const neu = j.dateien.filter(n => !n.includes('/')), alt = j.dateien.filter(n => n.includes('/'));
  $('#archiv-liste').innerHTML = L`<button data-datei="verlauf" class="${archivAuswahl === 'verlauf' ? 'aktiv' : ''}">Verlauf</button>` +
    neu.map(knopf).join('') +
    (alt.length ? L`<details class="archiv-alt" ${alt.includes(archivAuswahl) ? 'open' : ''}><summary>Vor der App (${alt.length})</summary>${alt.map(knopf).join('')}</details>` : '');
  zeigeArchiv(archivAuswahl);
}
async function zeigeArchiv(name) {
  archivAuswahl = name;
  $$('#archiv-liste button').forEach(b => b.classList.toggle('aktiv', b.dataset.datei === name));
  $('#archiv-titel').textContent = name === 'verlauf' ? L('Verlauf') : name.split('/').pop().replace(/\.txt$/, '');
  if (name === 'verlauf') {
    const v = (await api('/api/notes')).verlauf || '';
    $('#archiv-inhalt').innerHTML = v.split('\n').filter(z => z.startsWith('- ')).map(z => {
      const m = z.match(/^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2})(?: \(App\))? (.*)$/);
      return m ? `<div class="verlauf-zeile"><span class="wann">${zeitKurz(m[1])}</span><span>${inline(esc(LS(m[2])))}</span></div>` : '';
    }).join('') || L('<div class="leise">Noch kein Verlauf.</div>');
  } else {
    const j = await api('/api/archive/file?name=' + encodeURIComponent(name));
    $('#archiv-inhalt').innerHTML = `<pre>${esc((j.text || L('(leer)')).replace(/^(===== .*? · )(.+?)( =====)\r?$/gm, (_, a, b, c) => a + LS(b) + c))}</pre>`;
  }
}
$('#archiv-liste').addEventListener('click', e => { const b = e.target.closest('[data-datei]'); if (b) zeigeArchiv(b.dataset.datei); });

// ---------- Aktualisierung ----------
async function poll(erzwingen) {
  try {
    const j = await api('/api/state');
    if (j.sprache && j.sprache !== Sprache.code) { location.reload(); return; } // in einem anderen Fenster umgestellt
    if (window.einrichtungState) window.einrichtungState(j);
    const txt = JSON.stringify(j);
    if (erzwingen || txt !== stateText) {
      stateText = txt; S = j;
      for (const k in S.slot_label) S.slot_label[k] = LS(S.slot_label[k]);
      renderKopf(); renderCharakter(); renderInventar(); renderBuild(); renderGuideGear(); renderLager(); renderZiele(); renderQuests(); renderPatch();
    }
    if (j.drops_hash !== dropsHash) await ladeDrops();
    if ($('#tab-kampagne').classList.contains('aktiv') && window.ladeKampagne) {
      const kp = `${j.status.gebiet}|${j.status.hinweis?.id || ''}|${j.char.level}`;
      if (kp !== poll.kamp) { poll.kamp = kp; window.ladeKampagne(); }
    }
    const sk = `${j.skills_stand}|${j.status.gem_modus}|${j.status.gem_ziel?.id || ''}`;
    if (sk !== poll.skills && $('#tab-skills').classList.contains('aktiv') && window.ladeSkills) { poll.skills = sk; window.ladeSkills(); }
  } catch (e) {
    $('#banner').textContent = L('Keine Verbindung zur App. Läuft das Fenster „PoE 2 Armory“ noch?');
  }
}
Promise.all([ladeJson('/static/layout/character.json'), ladeJson('/static/layout/inventory.json'), ladeJson('/static/layout/stash.json')])
  .then(([f, i, l]) => { FELDER = f.felder; INV = i; LAYOUT = l; poll(true).then(() => renderCharakter(true)); });
setInterval(poll, 2000);
{
  const [tab, unter] = location.hash.slice(1).split('/');
  if (tab === 'einrichtung') window.EIN_START = +unter || 0;  // #einrichtung/3 öffnet die Einrichtung bei Schritt 3
  if (unter) lagerTab = unter;
  zeigeTab(tab || 'charakter');
}

// Designwechsel (theme.js): Teile, die je nach Design anders aufgebaut sind, neu zeichnen
window.addEventListener('designwechsel', () => { if (S) { renderCharakter(true); renderInventar(); } });
