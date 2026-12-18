'use strict';
// KI-Einstellungen im Berater: Anbieter, Schlüssel, Modell, lokale KI (Ollama) und Eignungstest.
// Schlüssel werden nur hingeschickt. Der Server meldet lediglich, ob einer gespeichert ist.

const KI = { d: null, zeigt: '', modelle: {}, lief: false };
const kiAnbieter = id => KI.d.liste.find(x => x.id === id);

// Lokale KI: allgemeiner Hinweis und, falls bekannt, warum es auf diesem PC besonders eng wird
const kiLokalText = h => h ? L`<b>Lokale KI: keine guten Auswertungen erwarten</b><span>Das gilt besonders für Modelle unter ${h.min}B und Grafikkarten unter ${h.vram} GB. ` +
  L`${h.gruende.map(x => esc(LS(x))).join(' ')}</span><span>Die Zahlen im Vergleich rechnet die App selbst, die stimmen trotzdem.</span>` : '';

// Bei jeder Aktualisierung der App: aktive KI, Warnung und laufender Download oder Test
function kiState(k) {
  if (!k) return;
  $('#ki-aktiv').textContent = k.name;
  $('#ki-aktiv').title = k.anbieter;
  $('#ki-zeile').textContent = k.fehlt ? L`KI: ${LS(k.fehlt)}` : L`KI: ${k.name}${k.lokal ? L(' (lokal)') : ''}`;
  $('#ki-warnung').hidden = !!k.getestet;
  $('#ki-warnung-lokal').innerHTML = kiLokalText(k.lokal_hinweis);
  const l = k.lauf || {};
  $('#ki-lauf').innerHTML = l.laeuft ? `<span class="denkt">${esc(LS(l.text))}</span><div class="ki-balken"><i style="width:${l.prozent || 0}%"></i></div>`
    : l.fehler ? `<span class="fehler">${esc(LS(l.fehler))}</span>` : l.text ? `<span class="leise">${esc(LS(l.text))}</span>`
    : k.fehlt ? `<span class="warnung">${esc(LS(k.fehlt))}</span>` : '';
  if (KI.lief && !l.laeuft) ladeKi();
  KI.lief = !!l.laeuft;
}

async function ladeKi(frisch) {
  try {
    KI.d = frisch || await api('/api/ki');
    KI.zeigt = KI.zeigt || KI.d.anbieter;
    renderKi();
  } catch (e) { kiMeldung(e.message, 'fehler'); }
}
const kiMeldung = (t, kl = 'leise') => { $('#ki-meldung').innerHTML = t ? `<span class="${kl}">${esc(t)}</span>` : ''; };
async function kiTun(daten, ok) {
  kiMeldung(L('Einen Moment …'), 'denkt');
  try { await ladeKi(await api('/api/ki', { anbieter: KI.zeigt, ...daten })); kiMeldung(ok || '', 'gut'); poll(true); return true; } catch (e) { kiMeldung(e.message, 'fehler'); return false; }
}

const kiBild = b => b === true ? L(' · liest Bilder') : b === false ? L(' · ohne Bilder') : '';
function kiModellFeld(a) {
  const l = KI.modelle[a.id];
  const liste = (l || []).map(m => `<option value="${esc(m.id)}">${esc([m.name !== m.id ? m.name : '', LS(m.info)].filter(Boolean).join(' · ') + kiBild(m.bild))}</option>`).join('');
  return L`<label class="ki-feld">Modell<input id="ki-modell" list="ki-modelle" value="${esc(a.modell)}" placeholder="${l ? L('tippen oder auswählen') : L('erst „Modelle laden“')}" autocomplete="off" spellcheck="false"></label>
    <datalist id="ki-modelle">${liste}</datalist>
    <div class="ki-reihe"><button class="knopf klein" data-ki="modelle">Modelle laden</button>${l ? L`<span class="leise">${l.length} verfügbar</span>` : ''}</div>`;
}

// ChatGPT, Gemini, Mistral: das Programm des Anbieters arbeitet im Hintergrund, bezahlt wird über das Abo
function kiAbo(a) {
  const o = a.abo, l = KI.modelle[a.id] || [];
  const knopf = (was, text, gold) => `<button class="knopf klein${gold ? ' gold' : ''}" data-ki="${was}">${esc(text)}</button>`;
  let h = L`<div class="leise klein">Läuft über dein ${esc(o.konto)}-Konto, ohne API-Kosten. ${esc(LS(o.plan))}</div>`;
  if (!o.installiert) {
    return h + L`<div class="hinweis klein">Dafür braucht die App einmalig das kostenlose Programm „${esc(o.programm)}“ von ${esc(o.firma)}. Es arbeitet unsichtbar im Hintergrund, so wie Claude Code.</div>
      <div class="ki-reihe">${knopf('abo_installieren', L`${o.programm} installieren`, true)}${knopf('abo_pruefen', L('Erneut prüfen'))}</div>
      <div class="leise klein">Der Knopf öffnet ein Fenster mit dem offiziellen Befehl: <code class="ki-befehl">${esc(o.befehl)}</code> <a href="${esc(o.seite)}" target="_blank" rel="noopener">Anleitung</a></div>`;
  }
  if (o.fehlt) return h + `<div class="ki-reihe">${knopf('abo_anmelden', L`Bei ${o.konto} anmelden`, true)}${knopf('abo_pruefen', L('Erneut prüfen'))}</div>`;
  if (a.modell && !l.some(m => m.id === a.modell)) l.unshift({ id: a.modell, name: a.modell, bild: null });
  h += L`<label class="ki-feld">Modell<select id="ki-modell"><option value="">bitte wählen</option>${l.map(m =>
    `<option value="${esc(m.id)}" ${m.id === a.modell ? 'selected' : ''}>${esc(m.name)}${kiBild(m.bild)}</option>`).join('')}</select></label>`;
  return h + `<div class="ki-reihe">${knopf('abo_anmelden', o.status_unbekannt ? L`Bei ${o.konto} anmelden` : L('Konto wechseln'))}` +
    `${o.status_unbekannt ? L('<span class="leise klein">Ob du angemeldet bist, zeigt der Eignungstest.</span>') : ''}</div>`;
}

function kiOllama(a) {
  const o = KI.d.ollama, l = KI.modelle.ollama || [];
  let h = '';
  if (!o.installiert && !o.laeuft) {
    h += L('<div class="hinweis">Ollama ist nicht installiert. Es ist kostenlos: <a href="https://ollama.com/download" target="_blank" rel="noopener">ollama.com/download</a>. Danach hier weitermachen.</div>');
  } else if (!o.laeuft) {
    h += L('<div class="ki-reihe"><button class="knopf klein gold" data-ki="ollama_starten">Ollama starten</button><span class="leise">installiert, läuft gerade nicht</span></div>');
  } else {
    h += l.length ? L`<label class="ki-feld">Modell<select id="ki-modell"><option value="">bitte wählen</option>${l.map(m =>
      `<option value="${esc(m.id)}" ${m.id === a.modell ? 'selected' : ''}>${esc(m.id)} · ${esc(LS(m.info))}${kiBild(m.bild)}</option>`).join('')}</select></label>` : L('<div class="leise">Noch kein Modell geladen.</div>');
    const fehlt = o.empfohlen.filter(e => !l.some(m => m.id === e.id));
    if (fehlt.length) h += L('<div class="leise" style="margin-top:6px">Herunterladen:</div>') + fehlt.map(e =>
      `<div class="ki-reihe"><button class="knopf klein" data-ki="ollama_laden" data-modell="${esc(e.id)}">${esc(e.id)}</button><span class="leise">${esc(e.groesse)}, ${esc(LS(e.info))}</span></div>`).join('');
    h += L('<div class="ki-reihe"><input id="ki-ollama-name" placeholder="anderes Modell, z. B. gemma4:e4b" spellcheck="false"><button class="knopf klein" data-ki="ollama_laden">Laden</button></div>');
  }
  return h;
}
const kiKontext = () => L`<label class="ki-feld" title="So viel Text passt in eine Anfrage. Mehr braucht mehr Grafikspeicher und Zeit. Was nicht passt, lässt die App weg und sagt es dir.">Kontextlänge
  <select id="ki-kontext">${KI.d.kontext_stufen.map(k => L`<option value="${k}" ${k === KI.d.kontext ? 'selected' : ''}>${fmt(k)} Token${k === 16384 ? L(' (empfohlen)') : ''}</option>`).join('')}</select></label>`;

function renderKi() {
  if (!KI.d) return;
  const d = KI.d, a = kiAnbieter(KI.zeigt), aktiv = a.id === d.anbieter;
  $('#ki-anbieter').innerHTML = d.liste.map(x => `<option value="${x.id}" ${x.id === KI.zeigt ? 'selected' : ''}>${esc(LS(x.name))}${x.id === d.anbieter ? L(' · aktiv') : ''}</option>`).join('');
  let h = a.hinweis ? `<div class="leise klein">${esc(LS(a.hinweis))}</div>` : '';
  if (a.lokal_hinweis && !aktiv) h += `<div class="ki-warnung" role="note">${kiLokalText(a.lokal_hinweis)}</div>`; // aktiv steht er schon oben
  if (a.id === 'claude') {
    h += L`<label class="ki-feld">Modell<select id="ki-modell">${(KI.modelle.claude || []).map(m => `<option value="${m.id}" ${m.id === a.modell ? 'selected' : ''}>${esc(LS(m.name))}</option>`).join('')}</select></label>`;
  } else if (a.art === 'abo') {
    h += kiAbo(a);
  } else if (a.art === 'ollama') {
    h += kiOllama(a) + (d.ollama.laeuft ? kiKontext() : '');
  } else {
    if (a.id === 'eigener') h += L`<label class="ki-feld">Adresse<input id="ki-url" value="${esc(a.url)}" spellcheck="false"></label>`;
    h += L`<label class="ki-feld">API-Schlüssel${a.braucht_schluessel ? '' : L(' (falls nötig)')}<input id="ki-schluessel" type="password" autocomplete="off" placeholder="${a.schluessel ? L('gespeichert, zum Ersetzen neu eingeben') : L('hier einfügen')}"></label>
      <div class="ki-reihe"><button class="knopf klein" data-ki="schluessel">Speichern</button>${a.schluessel ? L('<button class="knopf klein" data-ki="schluessel_weg">Schlüssel löschen</button>') : ''}` +
      `${a.seite ? L`<a class="klein" href="${esc(a.seite)}" target="_blank" rel="noopener">Schlüssel erstellen</a>` : ''}</div>` + kiModellFeld(a);
    if (a.id === 'eigener') h += kiKontext();
  }
  h += a.lokal ? L`<div class="leise klein">Nichts verlässt deinen PC. Ein lokales Modell teilt sich die Grafikkarte mit dem Spiel: Während einer Prüfung kann PoE 2 ruckeln. Nach einer Minute ohne Anfrage gibt ${a.art === 'ollama' ? L('Ollama den Speicher') : L('der Server je nach Einstellung den Speicher')} wieder frei.</div>`
    : L`<div class="leise klein">Charakterdaten, Items, Screenshots zum Einlesen und deine Fragen gehen an ${esc(LS(a.name).split(' (')[0])}.${a.id === 'claude' ? '' : a.art === 'abo' ? L(' Es gelten die Datenschutzregeln des Anbieters.') : L(' Es gelten die Preise und Datenschutzregeln des Anbieters.')} Der Spiel-Chat wird nie mitgeschickt.</div>`;
  const einrichten = a.abo && (!a.abo.installiert || a.abo.fehlt); // erst installieren und anmelden, dann „benutzen“ anbieten
  h += `<div class="ki-reihe">${aktiv ? L('<span class="gut">Wird gerade benutzt</span>') : einrichten ? '' : L`<button class="knopf gold klein" data-ki="benutzen">${esc(LS(a.name).split(' (')[0])} benutzen</button>`}${a.fehlt && !(a.abo && !a.abo.installiert) ? `<span class="warnung klein">${esc(LS(a.fehlt))}</span>` : ''}</div>`;
  $('#ki-felder').innerHTML = h;
  renderKiTest();
  if (a.id === 'claude' && !KI.modelle.claude) kiModelle();
  else if (a.id === 'ollama' && d.ollama.laeuft && !KI.modelle.ollama) kiModelle();
  else if (a.art === 'abo' && a.abo.installiert && !a.abo.fehlt && !KI.modelle[a.id]) kiModelle();
}

async function kiModelle() {
  const a = KI.zeigt;
  try { KI.modelle[a] = (await api('/api/ki', { aktion: 'modelle', anbieter: a })).modelle; renderKi(); return true; } catch (e) { KI.modelle[a] = null; kiMeldung(e.message, 'fehler'); return false; }
}

function renderKiTest() {
  const d = KI.d, t = d.tests[`${d.anbieter}/${d.modell}`];
  $('#ki-test-inhalt').innerHTML = L`<div class="leise">Sechs feste Aufgaben mit bekannter Lösung zeigen, ob sich ${esc(d.name)} für die App eignet: Zahlen übernehmen, Regeln einhalten, gleiche Urteile, langer Text, Bild lesen. ` +
    `${['ollama', 'eigener'].includes(d.anbieter) ? L('16 Anfragen, je nach Modell und Grafikkarte einige Minuten') : L('Sechs Anfragen, zusammen etwa 55.000 Token')}.</div>` +
    L`<div class="ki-reihe"><button class="knopf klein gold" data-ki="testen" ${d.fehlt ? 'disabled' : ''}>${esc(d.name)} testen</button></div>` +
    (t ? L`<div><b class="${t.bestanden === t.gesamt ? 'gut' : ''}">${t.bestanden} von ${t.gesamt} bestanden</b> <span class="leise">am ${zeitKurz(t.zeit)}, ${fmt(t.sekunden)} s${t.kontext ? L`, ${fmt(t.kontext)} Token Kontext` : ''}</span></div>` +
      t.punkte.map(p => `<div class="ki-punkt"><span class="${p.ok ? 'ja' : 'nein'}">${p.ok ? '✓' : '✗'}</span> ${esc(LS(p.name))} <span class="leise">(${esc(LS(p.detail))})</span></div>`).join('') +
      (t.bestanden < t.gesamt ? L('<div class="hinweis">Nicht alles bestanden: Prüfe Urteile und eingelesene Werte dieser KI selbst nach.</div>') : '') : '');
}

$('#ki-einst').addEventListener('toggle', e => { if (e.target.open) ladeKi(); });
$('#ki-test').addEventListener('toggle', e => { if (e.target.open) ladeKi(); });
$('#ki-anbieter').addEventListener('change', e => { KI.zeigt = e.target.value; kiMeldung(''); renderKi(); });
$('#ki-felder').addEventListener('change', async e => {
  const v = e.target.value.trim();
  if (e.target.id === 'ki-modell' && v) await kiTun({ aktion: 'modell', modell: v }, L`Modell gemerkt: ${v}`);
  else if (e.target.id === 'ki-kontext') await kiTun({ aktion: 'kontext', kontext: +v }, L('Kontextlänge gespeichert.'));
  else if (e.target.id === 'ki-url' && v) { KI.modelle.eigener = null; await kiTun({ aktion: 'url', url: v }, L('Adresse gespeichert.')); }
});
$('#ki-fenster').addEventListener('click', async e => {
  const b = e.target.closest('[data-ki]');
  if (!b) return;
  const was = b.dataset.ki;
  b.disabled = true;
  try {
    if (was === 'schluessel') {
      const v = $('#ki-schluessel').value.trim();
      if (!v) return kiMeldung(L('Bitte erst den Schlüssel einfügen.'), 'warnung');
      if (await kiTun({ aktion: 'schluessel', schluessel: v }, L('Schlüssel verschlüsselt gespeichert.'))) { if (await kiModelle()) kiMeldung(L('Schlüssel gespeichert und angenommen. Jetzt ein Modell wählen.'), 'gut'); }
    } else if (was === 'schluessel_weg') { KI.modelle[KI.zeigt] = null; await kiTun({ aktion: 'schluessel', schluessel: '' }, L('Schlüssel gelöscht.')); }
    else if (was === 'abo_installieren') await kiTun({ aktion: was }, L('Installation läuft im neuen Fenster. Ist sie fertig, auf „Erneut prüfen“ klicken.'));
    else if (was === 'abo_anmelden') { KI.modelle[KI.zeigt] = null; await kiTun({ aktion: was }, L('Melde dich im neuen Fenster an und klick danach auf „Erneut prüfen“.')); }
    else if (was === 'abo_pruefen') await kiTun({ aktion: was }, '');
    else if (was === 'modelle') { kiMeldung(L('Lade Modelle …'), 'denkt'); if (await kiModelle()) kiMeldung(''); }
    else if (was === 'ollama_starten') { KI.modelle.ollama = null; if (await kiTun({ aktion: was }, L('Ollama läuft.'))) await kiModelle(); }
    else if (was === 'ollama_laden') {
      const m = b.dataset.modell || $('#ki-ollama-name').value.trim();
      if (!m) return kiMeldung(L('Bitte einen Modellnamen eingeben.'), 'warnung');
      KI.modelle.ollama = null; await kiTun({ aktion: was, modell: m }, L('Der Download läuft, du kannst weiterspielen.'));
    } else if (was === 'testen') await kiTun({ aktion: was, anbieter: KI.d.anbieter }, '');
    else if (was === 'benutzen') await kiTun({ aktion: was }, L('Gilt ab der nächsten Anfrage, für alle Profile.'));
  } finally { b.disabled = false; }
});
