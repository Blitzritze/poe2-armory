'use strict';
// AI settings in the advisor: provider, key, model, local AI (Ollama) and suitability test.
// Keys are only sent to the server. It merely reports whether one is stored.

const AI = { d: null, shown: '', models: {}, wasRunning: false };
const aiProvider = id => AI.d.list.find(x => x.id === id);

// Local AI: a general note and, if known, why it will be especially tight on this PC
const aiLocalText = h => h ? L`<b>Lokale KI: keine guten Auswertungen erwarten</b><span>Das gilt besonders für Modelle unter ${h.min}B und Grafikkarten unter ${h.vram} GB. ` +
  L`${h.reasons.map(x => esc(LS(x))).join(' ')}</span><span>Die Zahlen im Vergleich rechnet die App selbst, die stimmen trotzdem.</span>` : '';

// With every update of the app: active AI, warning and running download or test
function aiState(k) {
  if (!k) return;
  $('#ai-active').textContent = k.name;
  $('#ai-active').title = k.provider;
  $('#ai-line').textContent = k.missing ? L`KI: ${LS(k.missing)}` : L`KI: ${k.name}${k.local ? L(' (lokal)') : ''}`;
  $('#ai-warning').hidden = !!k.tested;
  $('#ai-warning-local').innerHTML = aiLocalText(k.local_note);
  const l = k.progress || {};
  $('#ai-progress').innerHTML = l.running ? `<span class="thinking">${esc(LS(l.text))}</span><div class="ai-progress"><i style="width:${l.percent || 0}%"></i></div>`
    : l.error ? `<span class="error">${esc(LS(l.error))}</span>` : l.text ? `<span class="quiet">${esc(LS(l.text))}</span>`
    : k.missing ? `<span class="warning">${esc(LS(k.missing))}</span>` : '';
  if (AI.wasRunning && !l.running) loadAi();
  AI.wasRunning = !!l.running;
}

async function loadAi(fresh) {
  try {
    AI.d = fresh || await api('/api/ai');
    AI.shown = AI.shown || AI.d.provider;
    renderAi();
  } catch (e) { aiMessage(e.message, 'error'); }
}
const aiMessage = (t, cls = 'quiet') => { $('#ai-message').innerHTML = t ? `<span class="${cls}">${esc(t)}</span>` : ''; };
async function aiDo(data, ok) {
  aiMessage(L('Einen Moment …'), 'thinking');
  try { await loadAi(await api('/api/ai', { provider: AI.shown, ...data })); aiMessage(ok || '', 'good'); poll(true); return true; } catch (e) { aiMessage(e.message, 'error'); return false; }
}

const aiImages = b => b === true ? L(' · liest Bilder') : b === false ? L(' · ohne Bilder') : '';
function aiModelField(a) {
  const l = AI.models[a.id];
  const list = (l || []).map(m => `<option value="${esc(m.id)}">${esc([m.name !== m.id ? m.name : '', LS(m.info)].filter(Boolean).join(' · ') + aiImages(m.image))}</option>`).join('');
  return L`<label class="ai-field">Modell<input id="ai-model" list="ai-models" value="${esc(a.model)}" placeholder="${l ? L('tippen oder auswählen') : L('erst „Modelle laden“')}" autocomplete="off" spellcheck="false"></label>
    <datalist id="ai-models">${list}</datalist>
    <div class="ai-row"><button class="button small" data-ai="models">Modelle laden</button>${l ? L`<span class="quiet">${l.length} verfügbar</span>` : ''}</div>`;
}

// ChatGPT, Gemini, Mistral: the program of the provider works in the background, it is paid for with the subscription
function aiSubscription(a) {
  const o = a.subscription, l = AI.models[a.id] || [];
  const button = (what, text, gold) => `<button class="button small${gold ? ' gold' : ''}" data-ai="${what}">${esc(text)}</button>`;
  let h = L`<div class="quiet small">Läuft über dein ${esc(o.account)}-Konto, ohne API-Kosten. ${esc(LS(o.plan))}</div>`;
  if (!o.installed) {
    return h + L`<div class="note small">Dafür braucht die App einmalig das kostenlose Programm „${esc(o.program)}“ von ${esc(o.company)}. Es arbeitet unsichtbar im Hintergrund, so wie Claude Code.</div>
      <div class="ai-row">${button('subscription_install', L`${o.program} installieren`, true)}${button('subscription_check', L('Erneut prüfen'))}</div>
      <div class="quiet small">Der Knopf öffnet ein Fenster mit dem offiziellen Befehl: <code class="ai-command">${esc(o.command)}</code> <a href="${esc(o.page)}" target="_blank" rel="noopener">Anleitung</a></div>`;
  }
  if (o.missing) return h + `<div class="ai-row">${button('subscription_sign_in', L`Bei ${o.account} anmelden`, true)}${button('subscription_check', L('Erneut prüfen'))}</div>`;
  if (a.model && !l.some(m => m.id === a.model)) l.unshift({ id: a.model, name: a.model, image: null });
  h += L`<label class="ai-field">Modell<select id="ai-model"><option value="">bitte wählen</option>${l.map(m =>
    `<option value="${esc(m.id)}" ${m.id === a.model ? 'selected' : ''}>${esc(m.name)}${aiImages(m.image)}</option>`).join('')}</select></label>`;
  return h + `<div class="ai-row">${button('subscription_sign_in', o.status_unknown ? L`Bei ${o.account} anmelden` : L('Konto wechseln'))}` +
    `${o.status_unknown ? L('<span class="quiet small">Ob du angemeldet bist, zeigt der Eignungstest.</span>') : ''}</div>`;
}

function aiOllama(a) {
  const o = AI.d.ollama, l = AI.models.ollama || [];
  let h = '';
  if (!o.installed && !o.running) {
    h += L('<div class="note">Ollama ist nicht installiert. Es ist kostenlos: <a href="https://ollama.com/download" target="_blank" rel="noopener">ollama.com/download</a>. Danach hier weitermachen.</div>');
  } else if (!o.running) {
    h += L('<div class="ai-row"><button class="button small gold" data-ai="start_ollama">Ollama starten</button><span class="quiet">installiert, läuft gerade nicht</span></div>');
  } else {
    h += l.length ? L`<label class="ai-field">Modell<select id="ai-model"><option value="">bitte wählen</option>${l.map(m =>
      `<option value="${esc(m.id)}" ${m.id === a.model ? 'selected' : ''}>${esc(m.id)} · ${esc(LS(m.info))}${aiImages(m.image)}</option>`).join('')}</select></label>` : L('<div class="quiet">Noch kein Modell geladen.</div>');
    const missing = o.recommended.filter(e => !l.some(m => m.id === e.id));
    if (missing.length) h += L('<div class="quiet" style="margin-top:6px">Herunterladen:</div>') + missing.map(e =>
      `<div class="ai-row"><button class="button small" data-ai="pull_ollama" data-model="${esc(e.id)}">${esc(e.id)}</button><span class="quiet">${esc(e.size)}, ${esc(LS(e.info))}</span></div>`).join('');
    h += L('<div class="ai-row"><input id="ai-ollama-name" placeholder="anderes Modell, z. B. gemma4:e4b" spellcheck="false"><button class="button small" data-ai="pull_ollama">Laden</button></div>');
  }
  return h;
}
const aiContext = () => L`<label class="ai-field" title="So viel Text passt in eine Anfrage. Mehr braucht mehr Grafikspeicher und Zeit. Was nicht passt, lässt die App weg und sagt es dir.">Kontextlänge
  <select id="ai-context">${AI.d.context_steps.map(k => L`<option value="${k}" ${k === AI.d.context ? 'selected' : ''}>${fmt(k)} Token${k === 16384 ? L(' (empfohlen)') : ''}</option>`).join('')}</select></label>`;

function renderAi() {
  if (!AI.d) return;
  const d = AI.d, a = aiProvider(AI.shown), active = a.id === d.provider;
  $('#ai-provider').innerHTML = d.list.map(x => `<option value="${x.id}" ${x.id === AI.shown ? 'selected' : ''}>${esc(LS(x.name))}${x.id === d.provider ? L(' · aktiv') : ''}</option>`).join('');
  let h = a.note ? `<div class="quiet small">${esc(LS(a.note))}</div>` : '';
  if (a.local_note && !active) h += `<div class="ai-warning" role="note">${aiLocalText(a.local_note)}</div>`; // if active, it is already shown at the top
  if (a.id === 'claude') {
    h += L`<label class="ai-field">Modell<select id="ai-model">${(AI.models.claude || []).map(m => `<option value="${m.id}" ${m.id === a.model ? 'selected' : ''}>${esc(LS(m.name))}</option>`).join('')}</select></label>`;
  } else if (a.kind === 'subscription') {
    h += aiSubscription(a);
  } else if (a.kind === 'ollama') {
    h += aiOllama(a) + (d.ollama.running ? aiContext() : '');
  } else {
    if (a.id === 'own') h += L`<label class="ai-field">Adresse<input id="ai-url" value="${esc(a.url)}" spellcheck="false"></label>`;
    h += L`<label class="ai-field">API-Schlüssel${a.needs_key ? '' : L(' (falls nötig)')}<input id="ai-key" type="password" autocomplete="off" placeholder="${a.key ? L('gespeichert, zum Ersetzen neu eingeben') : L('hier einfügen')}"></label>
      <div class="ai-row"><button class="button small" data-ai="key">Speichern</button>${a.key ? L('<button class="button small" data-ai="key_delete">Schlüssel löschen</button>') : ''}` +
      `${a.page ? L`<a class="small" href="${esc(a.page)}" target="_blank" rel="noopener">Schlüssel erstellen</a>` : ''}</div>` + aiModelField(a);
    if (a.id === 'own') h += aiContext();
  }
  h += a.local ? L`<div class="quiet small">Nichts verlässt deinen PC. Ein lokales Modell teilt sich die Grafikkarte mit dem Spiel: Während einer Prüfung kann PoE 2 ruckeln. Nach einer Minute ohne Anfrage gibt ${a.kind === 'ollama' ? L('Ollama den Speicher') : L('der Server je nach Einstellung den Speicher')} wieder frei.</div>`
    : L`<div class="quiet small">Charakterdaten, Items, Screenshots zum Einlesen und deine Fragen gehen an ${esc(LS(a.name).split(' (')[0])}.${a.id === 'claude' ? '' : a.kind === 'subscription' ? L(' Es gelten die Datenschutzregeln des Anbieters.') : L(' Es gelten die Preise und Datenschutzregeln des Anbieters.')} Der Spiel-Chat wird nie mitgeschickt.</div>`;
  const needsSetup = a.subscription && (!a.subscription.installed || a.subscription.missing); // install and sign in first, then offer “use”
  h += `<div class="ai-row">${active ? L('<span class="good">Wird gerade benutzt</span>') : needsSetup ? '' : L`<button class="button gold small" data-ai="use">${esc(LS(a.name).split(' (')[0])} benutzen</button>`}${a.missing && !(a.subscription && !a.subscription.installed) ? `<span class="warning small">${esc(LS(a.missing))}</span>` : ''}</div>`;
  $('#ai-fields').innerHTML = h;
  renderAiTest();
  if (a.id === 'claude' && !AI.models.claude) loadAiModels();
  else if (a.id === 'ollama' && d.ollama.running && !AI.models.ollama) loadAiModels();
  else if (a.kind === 'subscription' && a.subscription.installed && !a.subscription.missing && !AI.models[a.id]) loadAiModels();
}

async function loadAiModels() {
  const a = AI.shown;
  try { AI.models[a] = (await api('/api/ai', { action: 'models', provider: a })).models; renderAi(); return true; } catch (e) { AI.models[a] = null; aiMessage(e.message, 'error'); return false; }
}

function renderAiTest() {
  const d = AI.d, t = d.tests[`${d.provider}/${d.model}`];
  $('#ai-test-content').innerHTML = L`<div class="quiet">Sechs feste Aufgaben mit bekannter Lösung zeigen, ob sich ${esc(d.name)} für die App eignet: Zahlen übernehmen, Regeln einhalten, gleiche Urteile, langer Text, Bild lesen. ` +
    `${['ollama', 'own'].includes(d.provider) ? L('16 Anfragen, je nach Modell und Grafikkarte einige Minuten') : L('Sechs Anfragen, zusammen etwa 55.000 Token')}.</div>` +
    L`<div class="ai-row"><button class="button small gold" data-ai="test" ${d.missing ? 'disabled' : ''}>${esc(d.name)} testen</button></div>` +
    (t ? L`<div><b class="${t.passed === t.total ? 'good' : ''}">${t.passed} von ${t.total} bestanden</b> <span class="quiet">am ${shortTime(t.time)}, ${fmt(t.seconds)} s${t.context ? L`, ${fmt(t.context)} Token Kontext` : ''}</span></div>` +
      t.points.map(p => `<div class="ai-item"><span class="${p.ok ? 'yes' : 'no'}">${p.ok ? '✓' : '✗'}</span> ${esc(LS(p.name))} <span class="quiet">(${esc(LS(p.detail))})</span></div>`).join('') +
      (t.passed < t.total ? L('<div class="note">Nicht alles bestanden: Prüfe Urteile und eingelesene Werte dieser KI selbst nach.</div>') : '') : '');
}

$('#ai-settings').addEventListener('toggle', e => { if (e.target.open) loadAi(); });
$('#ai-test').addEventListener('toggle', e => { if (e.target.open) loadAi(); });
$('#ai-provider').addEventListener('change', e => { AI.shown = e.target.value; aiMessage(''); renderAi(); });
$('#ai-fields').addEventListener('change', async e => {
  const v = e.target.value.trim();
  if (e.target.id === 'ai-model' && v) await aiDo({ action: 'model', model: v }, L`Modell gemerkt: ${v}`);
  else if (e.target.id === 'ai-context') await aiDo({ action: 'context', context: +v }, L('Kontextlänge gespeichert.'));
  else if (e.target.id === 'ai-url' && v) { AI.models.own = null; await aiDo({ action: 'url', url: v }, L('Adresse gespeichert.')); }
});
$('#ai-window').addEventListener('click', async e => {
  const b = e.target.closest('[data-ai]');
  if (!b) return;
  const what = b.dataset.ai;
  b.disabled = true;
  try {
    if (what === 'key') {
      const v = $('#ai-key').value.trim();
      if (!v) return aiMessage(L('Bitte erst den Schlüssel einfügen.'), 'warning');
      if (await aiDo({ action: 'key', key: v }, L('Schlüssel verschlüsselt gespeichert.'))) { if (await loadAiModels()) aiMessage(L('Schlüssel gespeichert und angenommen. Jetzt ein Modell wählen.'), 'good'); }
    } else if (what === 'key_delete') { AI.models[AI.shown] = null; await aiDo({ action: 'key', key: '' }, L('Schlüssel gelöscht.')); }
    else if (what === 'subscription_install') await aiDo({ action: what }, L('Installation läuft im neuen Fenster. Ist sie fertig, auf „Erneut prüfen“ klicken.'));
    else if (what === 'subscription_sign_in') { AI.models[AI.shown] = null; await aiDo({ action: what }, L('Melde dich im neuen Fenster an und klick danach auf „Erneut prüfen“.')); }
    else if (what === 'subscription_check') await aiDo({ action: what }, '');
    else if (what === 'models') { aiMessage(L('Lade Modelle …'), 'thinking'); if (await loadAiModels()) aiMessage(''); }
    else if (what === 'start_ollama') { AI.models.ollama = null; if (await aiDo({ action: what }, L('Ollama läuft.'))) await loadAiModels(); }
    else if (what === 'pull_ollama') {
      const m = b.dataset.model || $('#ai-ollama-name').value.trim();
      if (!m) return aiMessage(L('Bitte einen Modellnamen eingeben.'), 'warning');
      AI.models.ollama = null; await aiDo({ action: what, model: m }, L('Der Download läuft, du kannst weiterspielen.'));
    } else if (what === 'test') await aiDo({ action: what, provider: AI.d.provider }, '');
    else if (what === 'use') await aiDo({ action: what }, L('Gilt ab der nächsten Anfrage, für alle Profile.'));
  } finally { b.disabled = false; }
});
