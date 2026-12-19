'use strict';
// AI settings in the advisor: provider, key, model, local AI (Ollama) and suitability test.
// Keys are only sent to the server. It merely reports whether one is stored.

const AI = { d: null, shown: '', modelle: {}, wasRunning: false };
const aiProvider = id => AI.d.liste.find(x => x.id === id);

// Local AI: a general note and, if known, why it will be especially tight on this PC
const aiLocalText = h => h ? L`<b>Lokale KI: keine guten Auswertungen erwarten</b><span>Das gilt besonders für Modelle unter ${h.min}B und Grafikkarten unter ${h.vram} GB. ` +
  L`${h.gruende.map(x => esc(LS(x))).join(' ')}</span><span>Die Zahlen im Vergleich rechnet die App selbst, die stimmen trotzdem.</span>` : '';

// With every update of the app: active AI, warning and running download or test
function aiState(k) {
  if (!k) return;
  $('#ai-active').textContent = k.name;
  $('#ai-active').title = k.anbieter;
  $('#ai-line').textContent = k.fehlt ? L`KI: ${LS(k.fehlt)}` : L`KI: ${k.name}${k.lokal ? L(' (lokal)') : ''}`;
  $('#ai-warning').hidden = !!k.getestet;
  $('#ai-warning-local').innerHTML = aiLocalText(k.lokal_hinweis);
  const l = k.lauf || {};
  $('#ai-progress').innerHTML = l.laeuft ? `<span class="thinking">${esc(LS(l.text))}</span><div class="ai-progress"><i style="width:${l.prozent || 0}%"></i></div>`
    : l.fehler ? `<span class="error">${esc(LS(l.fehler))}</span>` : l.text ? `<span class="quiet">${esc(LS(l.text))}</span>`
    : k.fehlt ? `<span class="warning">${esc(LS(k.fehlt))}</span>` : '';
  if (AI.wasRunning && !l.laeuft) loadAi();
  AI.wasRunning = !!l.laeuft;
}

async function loadAi(fresh) {
  try {
    AI.d = fresh || await api('/api/ki');
    AI.shown = AI.shown || AI.d.anbieter;
    renderAi();
  } catch (e) { aiMessage(e.message, 'error'); }
}
const aiMessage = (t, cls = 'quiet') => { $('#ai-message').innerHTML = t ? `<span class="${cls}">${esc(t)}</span>` : ''; };
async function aiDo(data, ok) {
  aiMessage(L('Einen Moment …'), 'thinking');
  try { await loadAi(await api('/api/ki', { anbieter: AI.shown, ...data })); aiMessage(ok || '', 'good'); poll(true); return true; } catch (e) { aiMessage(e.message, 'error'); return false; }
}

const aiImages = b => b === true ? L(' · liest Bilder') : b === false ? L(' · ohne Bilder') : '';
function aiModelField(a) {
  const l = AI.modelle[a.id];
  const list = (l || []).map(m => `<option value="${esc(m.id)}">${esc([m.name !== m.id ? m.name : '', LS(m.info)].filter(Boolean).join(' · ') + aiImages(m.bild))}</option>`).join('');
  return L`<label class="ai-field">Modell<input id="ai-model" list="ai-models" value="${esc(a.modell)}" placeholder="${l ? L('tippen oder auswählen') : L('erst „Modelle laden“')}" autocomplete="off" spellcheck="false"></label>
    <datalist id="ai-models">${list}</datalist>
    <div class="ai-row"><button class="button small" data-ai="modelle">Modelle laden</button>${l ? L`<span class="quiet">${l.length} verfügbar</span>` : ''}</div>`;
}

// ChatGPT, Gemini, Mistral: the program of the provider works in the background, it is paid for with the subscription
function aiSubscription(a) {
  const o = a.abo, l = AI.modelle[a.id] || [];
  const button = (what, text, gold) => `<button class="button small${gold ? ' gold' : ''}" data-ai="${what}">${esc(text)}</button>`;
  let h = L`<div class="quiet small">Läuft über dein ${esc(o.konto)}-Konto, ohne API-Kosten. ${esc(LS(o.plan))}</div>`;
  if (!o.installiert) {
    return h + L`<div class="note small">Dafür braucht die App einmalig das kostenlose Programm „${esc(o.programm)}“ von ${esc(o.firma)}. Es arbeitet unsichtbar im Hintergrund, so wie Claude Code.</div>
      <div class="ai-row">${button('abo_installieren', L`${o.programm} installieren`, true)}${button('abo_pruefen', L('Erneut prüfen'))}</div>
      <div class="quiet small">Der Knopf öffnet ein Fenster mit dem offiziellen Befehl: <code class="ai-command">${esc(o.befehl)}</code> <a href="${esc(o.seite)}" target="_blank" rel="noopener">Anleitung</a></div>`;
  }
  if (o.fehlt) return h + `<div class="ai-row">${button('abo_anmelden', L`Bei ${o.konto} anmelden`, true)}${button('abo_pruefen', L('Erneut prüfen'))}</div>`;
  if (a.modell && !l.some(m => m.id === a.modell)) l.unshift({ id: a.modell, name: a.modell, bild: null });
  h += L`<label class="ai-field">Modell<select id="ai-model"><option value="">bitte wählen</option>${l.map(m =>
    `<option value="${esc(m.id)}" ${m.id === a.modell ? 'selected' : ''}>${esc(m.name)}${aiImages(m.bild)}</option>`).join('')}</select></label>`;
  return h + `<div class="ai-row">${button('abo_anmelden', o.status_unbekannt ? L`Bei ${o.konto} anmelden` : L('Konto wechseln'))}` +
    `${o.status_unbekannt ? L('<span class="quiet small">Ob du angemeldet bist, zeigt der Eignungstest.</span>') : ''}</div>`;
}

function aiOllama(a) {
  const o = AI.d.ollama, l = AI.modelle.ollama || [];
  let h = '';
  if (!o.installiert && !o.laeuft) {
    h += L('<div class="note">Ollama ist nicht installiert. Es ist kostenlos: <a href="https://ollama.com/download" target="_blank" rel="noopener">ollama.com/download</a>. Danach hier weitermachen.</div>');
  } else if (!o.laeuft) {
    h += L('<div class="ai-row"><button class="button small gold" data-ai="ollama_starten">Ollama starten</button><span class="quiet">installiert, läuft gerade nicht</span></div>');
  } else {
    h += l.length ? L`<label class="ai-field">Modell<select id="ai-model"><option value="">bitte wählen</option>${l.map(m =>
      `<option value="${esc(m.id)}" ${m.id === a.modell ? 'selected' : ''}>${esc(m.id)} · ${esc(LS(m.info))}${aiImages(m.bild)}</option>`).join('')}</select></label>` : L('<div class="quiet">Noch kein Modell geladen.</div>');
    const missing = o.empfohlen.filter(e => !l.some(m => m.id === e.id));
    if (missing.length) h += L('<div class="quiet" style="margin-top:6px">Herunterladen:</div>') + missing.map(e =>
      `<div class="ai-row"><button class="button small" data-ai="ollama_laden" data-model="${esc(e.id)}">${esc(e.id)}</button><span class="quiet">${esc(e.groesse)}, ${esc(LS(e.info))}</span></div>`).join('');
    h += L('<div class="ai-row"><input id="ai-ollama-name" placeholder="anderes Modell, z. B. gemma4:e4b" spellcheck="false"><button class="button small" data-ai="ollama_laden">Laden</button></div>');
  }
  return h;
}
const aiContext = () => L`<label class="ai-field" title="So viel Text passt in eine Anfrage. Mehr braucht mehr Grafikspeicher und Zeit. Was nicht passt, lässt die App weg und sagt es dir.">Kontextlänge
  <select id="ai-context">${AI.d.kontext_stufen.map(k => L`<option value="${k}" ${k === AI.d.kontext ? 'selected' : ''}>${fmt(k)} Token${k === 16384 ? L(' (empfohlen)') : ''}</option>`).join('')}</select></label>`;

function renderAi() {
  if (!AI.d) return;
  const d = AI.d, a = aiProvider(AI.shown), active = a.id === d.anbieter;
  $('#ai-provider').innerHTML = d.liste.map(x => `<option value="${x.id}" ${x.id === AI.shown ? 'selected' : ''}>${esc(LS(x.name))}${x.id === d.anbieter ? L(' · aktiv') : ''}</option>`).join('');
  let h = a.hinweis ? `<div class="quiet small">${esc(LS(a.hinweis))}</div>` : '';
  if (a.lokal_hinweis && !active) h += `<div class="ai-warning" role="note">${aiLocalText(a.lokal_hinweis)}</div>`; // if active, it is already shown at the top
  if (a.id === 'claude') {
    h += L`<label class="ai-field">Modell<select id="ai-model">${(AI.modelle.claude || []).map(m => `<option value="${m.id}" ${m.id === a.modell ? 'selected' : ''}>${esc(LS(m.name))}</option>`).join('')}</select></label>`;
  } else if (a.art === 'abo') {
    h += aiSubscription(a);
  } else if (a.art === 'ollama') {
    h += aiOllama(a) + (d.ollama.laeuft ? aiContext() : '');
  } else {
    if (a.id === 'eigener') h += L`<label class="ai-field">Adresse<input id="ai-url" value="${esc(a.url)}" spellcheck="false"></label>`;
    h += L`<label class="ai-field">API-Schlüssel${a.braucht_schluessel ? '' : L(' (falls nötig)')}<input id="ai-key" type="password" autocomplete="off" placeholder="${a.schluessel ? L('gespeichert, zum Ersetzen neu eingeben') : L('hier einfügen')}"></label>
      <div class="ai-row"><button class="button small" data-ai="schluessel">Speichern</button>${a.schluessel ? L('<button class="button small" data-ai="schluessel_weg">Schlüssel löschen</button>') : ''}` +
      `${a.seite ? L`<a class="small" href="${esc(a.seite)}" target="_blank" rel="noopener">Schlüssel erstellen</a>` : ''}</div>` + aiModelField(a);
    if (a.id === 'eigener') h += aiContext();
  }
  h += a.lokal ? L`<div class="quiet small">Nichts verlässt deinen PC. Ein lokales Modell teilt sich die Grafikkarte mit dem Spiel: Während einer Prüfung kann PoE 2 ruckeln. Nach einer Minute ohne Anfrage gibt ${a.art === 'ollama' ? L('Ollama den Speicher') : L('der Server je nach Einstellung den Speicher')} wieder frei.</div>`
    : L`<div class="quiet small">Charakterdaten, Items, Screenshots zum Einlesen und deine Fragen gehen an ${esc(LS(a.name).split(' (')[0])}.${a.id === 'claude' ? '' : a.art === 'abo' ? L(' Es gelten die Datenschutzregeln des Anbieters.') : L(' Es gelten die Preise und Datenschutzregeln des Anbieters.')} Der Spiel-Chat wird nie mitgeschickt.</div>`;
  const needsSetup = a.abo && (!a.abo.installiert || a.abo.fehlt); // install and sign in first, then offer “use”
  h += `<div class="ai-row">${active ? L('<span class="good">Wird gerade benutzt</span>') : needsSetup ? '' : L`<button class="button gold small" data-ai="benutzen">${esc(LS(a.name).split(' (')[0])} benutzen</button>`}${a.fehlt && !(a.abo && !a.abo.installiert) ? `<span class="warning small">${esc(LS(a.fehlt))}</span>` : ''}</div>`;
  $('#ai-fields').innerHTML = h;
  renderAiTest();
  if (a.id === 'claude' && !AI.modelle.claude) loadAiModels();
  else if (a.id === 'ollama' && d.ollama.laeuft && !AI.modelle.ollama) loadAiModels();
  else if (a.art === 'abo' && a.abo.installiert && !a.abo.fehlt && !AI.modelle[a.id]) loadAiModels();
}

async function loadAiModels() {
  const a = AI.shown;
  try { AI.modelle[a] = (await api('/api/ki', { aktion: 'modelle', anbieter: a })).modelle; renderAi(); return true; } catch (e) { AI.modelle[a] = null; aiMessage(e.message, 'error'); return false; }
}

function renderAiTest() {
  const d = AI.d, t = d.tests[`${d.anbieter}/${d.modell}`];
  $('#ai-test-content').innerHTML = L`<div class="quiet">Sechs feste Aufgaben mit bekannter Lösung zeigen, ob sich ${esc(d.name)} für die App eignet: Zahlen übernehmen, Regeln einhalten, gleiche Urteile, langer Text, Bild lesen. ` +
    `${['ollama', 'eigener'].includes(d.anbieter) ? L('16 Anfragen, je nach Modell und Grafikkarte einige Minuten') : L('Sechs Anfragen, zusammen etwa 55.000 Token')}.</div>` +
    L`<div class="ai-row"><button class="button small gold" data-ai="testen" ${d.fehlt ? 'disabled' : ''}>${esc(d.name)} testen</button></div>` +
    (t ? L`<div><b class="${t.bestanden === t.gesamt ? 'good' : ''}">${t.bestanden} von ${t.gesamt} bestanden</b> <span class="quiet">am ${shortTime(t.zeit)}, ${fmt(t.sekunden)} s${t.kontext ? L`, ${fmt(t.kontext)} Token Kontext` : ''}</span></div>` +
      t.punkte.map(p => `<div class="ai-item"><span class="${p.ok ? 'yes' : 'no'}">${p.ok ? '✓' : '✗'}</span> ${esc(LS(p.name))} <span class="quiet">(${esc(LS(p.detail))})</span></div>`).join('') +
      (t.bestanden < t.gesamt ? L('<div class="note">Nicht alles bestanden: Prüfe Urteile und eingelesene Werte dieser KI selbst nach.</div>') : '') : '');
}

$('#ai-settings').addEventListener('toggle', e => { if (e.target.open) loadAi(); });
$('#ai-test').addEventListener('toggle', e => { if (e.target.open) loadAi(); });
$('#ai-provider').addEventListener('change', e => { AI.shown = e.target.value; aiMessage(''); renderAi(); });
$('#ai-fields').addEventListener('change', async e => {
  const v = e.target.value.trim();
  if (e.target.id === 'ai-model' && v) await aiDo({ aktion: 'modell', modell: v }, L`Modell gemerkt: ${v}`);
  else if (e.target.id === 'ai-context') await aiDo({ aktion: 'kontext', kontext: +v }, L('Kontextlänge gespeichert.'));
  else if (e.target.id === 'ai-url' && v) { AI.modelle.eigener = null; await aiDo({ aktion: 'url', url: v }, L('Adresse gespeichert.')); }
});
$('#ai-window').addEventListener('click', async e => {
  const b = e.target.closest('[data-ai]');
  if (!b) return;
  const what = b.dataset.ai;
  b.disabled = true;
  try {
    if (what === 'schluessel') {
      const v = $('#ai-key').value.trim();
      if (!v) return aiMessage(L('Bitte erst den Schlüssel einfügen.'), 'warning');
      if (await aiDo({ aktion: 'schluessel', schluessel: v }, L('Schlüssel verschlüsselt gespeichert.'))) { if (await loadAiModels()) aiMessage(L('Schlüssel gespeichert und angenommen. Jetzt ein Modell wählen.'), 'good'); }
    } else if (what === 'schluessel_weg') { AI.modelle[AI.shown] = null; await aiDo({ aktion: 'schluessel', schluessel: '' }, L('Schlüssel gelöscht.')); }
    else if (what === 'abo_installieren') await aiDo({ aktion: what }, L('Installation läuft im neuen Fenster. Ist sie fertig, auf „Erneut prüfen“ klicken.'));
    else if (what === 'abo_anmelden') { AI.modelle[AI.shown] = null; await aiDo({ aktion: what }, L('Melde dich im neuen Fenster an und klick danach auf „Erneut prüfen“.')); }
    else if (what === 'abo_pruefen') await aiDo({ aktion: what }, '');
    else if (what === 'modelle') { aiMessage(L('Lade Modelle …'), 'thinking'); if (await loadAiModels()) aiMessage(''); }
    else if (what === 'ollama_starten') { AI.modelle.ollama = null; if (await aiDo({ aktion: what }, L('Ollama läuft.'))) await loadAiModels(); }
    else if (what === 'ollama_laden') {
      const m = b.dataset.model || $('#ai-ollama-name').value.trim();
      if (!m) return aiMessage(L('Bitte einen Modellnamen eingeben.'), 'warning');
      AI.modelle.ollama = null; await aiDo({ aktion: what, modell: m }, L('Der Download läuft, du kannst weiterspielen.'));
    } else if (what === 'testen') await aiDo({ aktion: what, anbieter: AI.d.anbieter }, '');
    else if (what === 'benutzen') await aiDo({ aktion: what }, L('Gilt ab der nächsten Anfrage, für alle Profile.'));
  } finally { b.disabled = false; }
});
