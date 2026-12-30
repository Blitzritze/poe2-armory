'use strict';
// AI in the settings: provider, key, model, local AI (Ollama) and suitability test.
// Keys are only sent to the server. It merely reports whether one is stored.

const AI = { d: null, shown: '', models: {}, asking: {}, wasRunning: false, off: null, typed: {} };
// What you have typed and not saved yet stays in its field, also if the fields are drawn again or you look at another provider. It is only kept in this page
const aiTyped = id => `value="${esc(AI.typed[`${AI.shown} ${id}`] || '')}"`;
const aiProvider = id => AI.d.list.find(x => x.id === id);

// Local AI: a general note and, if known, why it will be especially tight on this PC
const aiLocalText = h => h ? L`<b>Local AI: do not expect good results</b><span>This applies especially to models below ${h.min}B and graphics cards below ${h.vram} GB. ` +
  L`${h.reasons.map(x => esc(LS(x))).join(' ')}</span><span>The numbers in the comparison are calculated by the app itself, so they are still correct.</span>` : '';

// With every update of the app: active AI, warning and running download or test
function aiState(k) {
  if (!k) return;
  if (document.documentElement.classList.toggle('no-ai', !!k.off) !== AI.off) {
    AI.off = !!k.off;
    $('#tabs [data-tab="advisor"]').setAttribute('aria-label', k.off ? L('Goals') : L('Advisor'));
  }
  $('#ai-active').textContent = k.off ? L('None yet') : k.name;
  $('#ai-active').title = k.off ? '' : LS(k.provider);
  $('#ai-line').textContent = k.missing ? L`AI: ${LS(k.missing)}` : L`AI: ${k.name}${k.local ? L(' (local)') : ''}`;
  $('#ai-warning').hidden = !!k.tested;
  $('#ai-language-note').hidden = !k.tested || !!k.language_tested || !!k.missing;
  $('#ai-warning-local').innerHTML = aiLocalText(k.local_note);
  const l = k.progress || {};
  $('#ai-progress').innerHTML = l.running ? `<span class="thinking">${esc(LS(l.text))}</span><div class="ai-progress"><i style="width:${l.percent || 0}%"></i></div>`
    : l.error ? `<span class="error">${esc(LS(l.error))}</span>` : l.text ? `<span class="quiet">${esc(LS(l.text))}</span>`
    : k.missing ? `<span class="warning">${esc(LS(k.missing))}</span>` : '';
  if (AI.wasRunning && !l.running) { AI.models.ollama = null; aiMessage(''); loadAi(); }  // with the model that has just been downloaded
  AI.wasRunning = !!l.running;
}

async function loadAi(saved) {
  const first = !AI.d && !saved;
  const use = d => { AI.d = d; AI.shown = AI.shown || d.provider; renderAi(); if (first) aiMessage(''); };
  if (first) aiMessage(L('One moment'), 'thinking'); // asking all programs on this PC takes a second or two
  try {
    await (saved ? justSaved(loadAi, saved, use) : newest(loadAi, api('/api/ai'), use));
    return true;
  } catch (e) { aiMessage(e.message, 'error'); }
}
const aiMessage = (t, cls = 'quiet') => { $('#ai-message').innerHTML = t ? `<span class="${cls}">${esc(t)}</span>` : ''; };
async function aiDo(data, ok) {
  aiMessage(L('One moment'), 'thinking');
  if (!await loadAi(api('/api/ai', { provider: AI.shown, ...data }))) return false;
  aiMessage(ok || '', 'good');
  poll(true);
  return true;
}

const aiImages = b => b === true ? L(' · reads images') : b === false ? L(' · no images') : '';
function aiModelField(a) {
  const l = AI.models[a.id];
  const list = (l || []).map(m => `<option value="${esc(m.id)}">${esc([m.name !== m.id ? m.name : '', LS(m.info)].filter(Boolean).join(' · ') + aiImages(m.image))}</option>`).join('');
  return L`<label class="ai-field">Model<input id="ai-model" list="ai-models" value="${esc(a.model)}" placeholder="${l ? L('type or choose') : L('“Load models” first')}" autocomplete="off" spellcheck="false"></label>
    <datalist id="ai-models">${list}</datalist>
    <div class="ai-row">${aiModelsButton()}${l ? L`<span class="quiet">${l.length} available</span>` : ''}</div>`;
}
const aiModelsButton = () => L('<button class="button small" data-ai="models">Load models</button>');

// ChatGPT, Gemini, Mistral: the program of the provider works in the background, it is paid for with the subscription
function aiSubscription(a) {
  const o = a.subscription, l = AI.models[a.id] || [];
  const button = (what, text, gold) => `<button class="button small${gold ? ' gold' : ''}" data-ai="${what}">${esc(text)}</button>`;
  let h = L`<div class="quiet small">Uses your ${esc(o.account)} account, no API costs. ${esc(LS(o.plan))}</div>`;
  if (!o.installed) {
    return h + (a.id === 'claude' ? L`<div class="note small">For this the app needs the free program “${esc(o.program)}” by ${esc(o.company)}, installed once. It works invisibly in the background.</div>`
      : L`<div class="note small">For this the app needs the free program “${esc(o.program)}” by ${esc(o.company)}, installed once. It
      works invisibly in the background, just like Claude Code.</div>`) + L`
      <div class="ai-row">${button('subscription_install', L`Install ${o.program}`, true)}${button('subscription_check', L('Check again'))}</div>
      <div class="quiet small">The button opens a window with the official command: <code class="ai-command">${esc(o.command)}</code>
      <a href="${esc(o.page)}" target="_blank" rel="noopener">Instructions</a></div>`;
  }
  if (o.missing) return h + `<div class="ai-row">${button('subscription_sign_in', L`Sign in to ${o.account}`, true)}${button('subscription_check', L('Check again'))}</div>`;
  if (a.model && !l.some(m => m.id === a.model)) l.unshift({ id: a.model, name: a.model, image: null });
  h += L`<label class="ai-field">Model<select id="ai-model"><option value="">please choose</option>${l.map(m =>
    `<option value="${esc(m.id)}" ${m.id === a.model ? 'selected' : ''}>${esc(m.name)}${aiImages(m.image)}</option>`).join('')}</select></label>`;
  return h + `<div class="ai-row">${button('subscription_sign_in', o.status_unknown ? L`Sign in to ${o.account}` : L('Switch account'))}${aiModelsButton()}` +
    `${o.status_unknown ? L('<span class="quiet small">The suitability test shows whether you are signed in.</span>') : ''}</div>`;
}

function aiOllama(a) {
  const o = AI.d.ollama, l = AI.models.ollama || [];
  let h = '';
  if (!o.installed && !o.running) {
    h += L('<div class="note">Ollama is not installed. It is free: <a href="https://ollama.com/download" target="_blank" rel="noopener">ollama.com/download</a>. Then continue here.</div>') + `<div class="ai-row"><button class="button small" data-ai="ollama_check">${L('Check again')}</button></div>`;
  } else if (!o.running) {
    h += L('<div class="ai-row"><button class="button small gold" data-ai="start_ollama">Start Ollama</button><span class="quiet">installed, not running right now</span></div>');
  } else {
    h += l.length ? L`<label class="ai-field">Model<select id="ai-model"><option value="">please choose</option>${l.map(m =>
      `<option value="${esc(m.id)}" ${m.id === a.model ? 'selected' : ''}>${esc(m.id)} · ${esc(LS(m.info))}${aiImages(m.image)}</option>`).join('')}</select></label>` : L('<div class="quiet">No model downloaded yet.</div>');
    const missing = o.recommended.filter(e => !l.some(m => m.id === e.id));
    if (missing.length) h += L('<div class="quiet" style="margin-top:6px">Download:</div>') + missing.map(e =>
      `<div class="ai-row"><button class="button small" data-ai="pull_ollama" data-model="${esc(e.id)}">${esc(e.id)}</button><span class="quiet">${esc(e.size)}, ${esc(LS(e.info))}</span></div>`).join('');
    h += L`<div class="ai-row"><input id="ai-ollama-name" ${aiTyped('ai-ollama-name')} placeholder="another model, e.g. gemma4:e4b" aria-label="another model, e.g. gemma4:e4b" spellcheck="false"><button class="button small" data-ai="pull_ollama">Download</button></div>` + `<div class="ai-row">${aiModelsButton()}</div>`;
  }
  return h;
}
const aiContext = () => L`<label class="ai-field" title="This much text fits into one request. More needs more graphics memory and time. The app leaves out what does not fit and tells you.">Context
      length
  <select id="ai-context">${AI.d.context_steps.map(k => L`<option value="${k}" ${k === AI.d.context ? 'selected' : ''}>${fmt(k)} tokens${k === 16384 ? L(' (recommended)') : ''}</option>`).join('')}</select></label>` +
  (AI.shown === AI.d.provider && AI.d.room < AI.d.context ? L`<div class="note small">${esc(AI.d.model)} takes ${fmt(AI.d.room)} tokens at most, so your questions are shortened to that.</div>` : '');

function renderAi() {
  if (!AI.d) return;
  const d = AI.d, a = aiProvider(AI.shown), active = a.id === d.provider;
  $('#ai-provider').innerHTML = d.list.map(x => `<option value="${x.id}" ${x.id === AI.shown ? 'selected' : ''}>${esc(LS(x.name))}${x.id === d.provider && !x.missing ? L(' · active') : ''}</option>`).join('');
  let h = a.note ? `<div class="quiet small">${esc(LS(a.note))}</div>` : '';
  if (a.local_note && !active) h += `<div class="ai-warning" role="note">${aiLocalText(a.local_note)}</div>`; // if active, it is already shown at the top
  if (a.id === 'claude' && !a.subscription.missing) {
    const l = AI.models.claude || [], option = m => `<option value="${esc(m.id)}" ${m.id === a.model ? 'selected' : ''}>${esc(LS(m.name))}${m.tested ? L(' · tested') : ''}</option>`;
    if (!l.some(m => m.id === a.model)) l.unshift({ id: a.model, name: active ? d.name : a.model });
    const older = l.filter(m => m.older);
    h += L`<label class="ai-field">Model<select id="ai-model">${l.filter(m => !m.older).map(option).join('')}${older.length ? `<optgroup label="${L('Older models')}">${older.map(option).join('')}</optgroup>` : ''}</select></label>` + `<div class="ai-row">${aiModelsButton()}</div>`;
  } else if (a.kind === 'subscription' || a.id === 'claude') {
    h += aiSubscription(a);
  } else if (a.kind === 'ollama') {
    h += aiOllama(a) + (d.ollama.running ? aiContext() : '');
  } else {
    if (a.id === 'own') h += L`<label class="ai-field">Address<input id="ai-url" value="${esc(a.url)}" spellcheck="false"></label>`;
    h += L`<label class="ai-field">API key${a.needs_key ? '' : L(' (if needed)')}<input id="ai-key" ${aiTyped('ai-key')} type="password" autocomplete="off" placeholder="${a.key ? L('saved, enter a new one to replace it') : L('paste here')}"></label>
      <div class="ai-row"><button class="button small" data-ai="key">Save</button>${a.key ? L('<button class="button small" data-ai="key_delete">Delete key</button>') : ''}` +
      `${a.page ? L`<a class="small" href="${esc(a.page)}" target="_blank" rel="noopener">Create a key</a>` : ''}</div>` + aiModelField(a);
    if (a.id === 'own') h += aiContext();
  }
  h += a.local ? L`<div class="quiet small">Nothing leaves your PC. A local model shares the graphics card with the game: PoE 2 may stutter during a check. After a minute without requests, ${a.kind === 'ollama' ? L('Ollama releases the memory') : L('the server releases the memory, depending on its settings')}.</div>`
    : L`<div class="quiet small">Character data, items, screenshots to read in and your questions are sent to ${esc(LS(a.name).split(' (')[0])}.${a.id === 'claude' ? '' : a.kind === 'subscription' ? L(' The provider’s privacy rules apply.') : L(' The provider’s prices and privacy rules apply.')} The game chat is never sent.</div>`;
  if (window.LANGUAGE.code !== 'en') h += L`<label class="ai-check" title="For models that write your language badly. The questions to the AI are always in English."><input type="checkbox" id="ai-answers" ${d.answers_english ? 'checked' : ''}> The AI answers in English</label>`;
  const needsSetup = a.subscription && (!a.subscription.installed || a.subscription.missing); // install and sign in first, then offer “use”
  h += `<div class="ai-row">${active && !a.missing ? L('<span class="good">Currently in use</span>') : active || needsSetup ? '' : L`<button class="button gold small" data-ai="use">Use ${esc(LS(a.name).split(' (')[0])}</button>`}${a.missing && !(a.subscription && !a.subscription.installed) ? `<span class="warning small">${esc(LS(a.missing))}</span>` : ''}</div>`;
  redraw($('#ai-fields'), h);
  renderAiTest();
  if (!AI.models[a.id] && !(a.subscription ? a.subscription.missing || !a.subscription.installed : a.id === 'ollama' ? !d.ollama.running : a.needs_key && !a.key)) knownAiModels(a);
}

// The last list is there at once. The provider is asked for a new one once a day at most: the program of a subscription takes seconds
async function knownAiModels(a) {
  if (TOUR || AI.asking[a.id]) return;
  AI.asking[a.id] = true;
  try {
    const k = await api('/api/ai', { action: 'models', provider: a.id, known: true });
    if (k.models.length) { AI.models[a.id] = k.models; if (AI.shown === a.id) renderAi(); }
    if (k.renew && (k.models.length || a.subscription || a.id === 'ollama')) await loadAiModels(a.id, k.models);  // with a key only after “Load models” the first time
  } catch { /* the button is still there */ } finally { AI.asking[a.id] = false; }
}

// old: a list that is already shown. Then nobody is waiting, and nothing is said if it does not work
async function loadAiModels(a = AI.shown, old = []) {
  if (TOUR) return false;  // the example asks nobody
  try {
    const l = (await api('/api/ai', { action: 'models', provider: a })).models, writing = old.length && $('#ai-fields').contains(document.activeElement);
    AI.models[a] = l;
    if (AI.shown === a && !writing && JSON.stringify(l) !== JSON.stringify(old)) renderAi();
    return true;
  } catch (e) {
    if (!old.length) { AI.models[a] = null; aiMessage(e.message, 'error'); }
    return false;
  }
}

function renderAiTest() {
  const d = AI.d, t = d.tests[`${d.provider}/${d.model}`];
  $('#ai-test-content').innerHTML = L`<div class="quiet">Six fixed tasks with a known solution show whether ${esc(d.name)} is suitable for the app: use numbers correctly, follow rules, give consistent verdicts, handle long text, read an image. ` +
    `${['ollama', 'own'].includes(d.provider) ? L('16 requests, a few minutes depending on model and graphics card') : L('Six requests, about 55,000 tokens in total')}.</div>` +
    L`<div class="ai-row"><button class="button small gold" data-ai="test" ${d.missing ? 'disabled' : ''}>Test ${esc(d.name)}</button></div>` +
    (t ? L`<div><b class="${t.passed === t.total ? 'good' : ''}">${t.passed} of ${t.total} passed</b> <span class="quiet">on ${shortTime(t.time)}, ${fmt(t.seconds)} s${t.context ? L`, ${fmt(t.context)} tokens context` : ''}</span></div>` +
      t.points.map(p => `<div class="ai-item"><span class="${p.ok ? 'yes' : 'no'}">${p.ok ? '✓' : '✗'}</span> ${esc(LS(p.name))} <span class="quiet">(${esc(LS(p.detail))})</span></div>`).join('') +
      (t.passed < t.total ? L('<div class="note">Not everything passed: double-check this AI’s verdicts and the values it reads.</div>') : '') : '');
}

$('#ai-settings').addEventListener('toggle', e => { if (e.target.open) loadAi(); });
$('#ai-test').addEventListener('toggle', e => { if (e.target.open) loadAi(); });
$('#ai-provider').addEventListener('change', e => { AI.shown = e.target.value; aiMessage(''); renderAi(); });
$('#ai-fields').addEventListener('input', e => {
  if (['ai-key', 'ai-ollama-name'].includes(e.target.id)) AI.typed[`${AI.shown} ${e.target.id}`] = e.target.value;
});
$('#ai-fields').addEventListener('change', async e => {
  const v = e.target.value.trim();
  if (e.target.id === 'ai-model' && v) await aiDo({ action: 'model', model: v }, L`Model saved: ${v}`);
  else if (e.target.id === 'ai-answers') { if (!await aiDo({ action: 'answers_english', on: e.target.checked }, L('Applies from the next request on, for all profiles.'))) e.target.checked = !e.target.checked; }
  else if (e.target.id === 'ai-context') await aiDo({ action: 'context', context: +v }, L('Context length saved.'));
  else if (e.target.id === 'ai-url' && v) { AI.models.own = null; await aiDo({ action: 'url', url: v }, L('Address saved.')); }
});
const aiClick = async e => {
  const b = e.target.closest('[data-ai]');
  if (!b) return;
  const what = b.dataset.ai;
  busy(b);
  try {
    if (what === 'key') {
      const v = $('#ai-key').value.trim();
      if (!v) return aiMessage(L('Please paste the key first.'), 'warning');
      const field = `${AI.shown} ai-key`;
      delete AI.typed[field];  // the fields are drawn without it as soon as it is saved
      if (!await aiDo({ action: 'key', key: v }, L('Key saved, encrypted.'))) AI.typed[field] = v;
      else { if (await loadAiModels()) aiMessage(L('Key saved and accepted. Now choose a model.'), 'good'); }
    } else if (what === 'key_delete') { AI.models[AI.shown] = null; await aiDo({ action: 'key', key: '' }, L('Key deleted.')); }
    else if (what === 'subscription_install') await aiDo({ action: what }, L('The installation runs in the new window. When it is done, click “Check again”.'));
    else if (what === 'subscription_sign_in') { AI.models[AI.shown] = null; await aiDo({ action: what }, L('Sign in in the new window, then click “Check again”.')); }
    else if (what === 'subscription_check') await aiDo({ action: what }, '');
    else if (what === 'models') { aiMessage(L('Loading models'), 'thinking'); if (await loadAiModels()) aiMessage(''); }
    else if (what === 'ollama_check') { aiMessage(L('One moment'), 'thinking'); if (await loadAi()) aiMessage(''); }
    else if (what === 'start_ollama') { AI.models.ollama = null; if (await aiDo({ action: what }, L('Ollama is running.'))) await loadAiModels(); }
    else if (what === 'pull_ollama') {
      const m = b.dataset.model || $('#ai-ollama-name').value.trim();
      if (!m) return aiMessage(L('Please enter a model name.'), 'warning');
      AI.models.ollama = null;
      if (await aiDo({ action: what, model: m }, L('The download is running, you can keep playing.'))) AI.wasRunning = true;  // both can fail before the page asks the next time
    } else if (what === 'test') { if (await aiDo({ action: what, provider: AI.d.provider }, '')) AI.wasRunning = true; }
    else if (what === 'use') await aiDo({ action: what }, L('Applies from the next request on, for all profiles.'));
  } finally { busy(b, false); }
};
for (const box of ['#ai-window', '#setup']) $(box).addEventListener('click', aiClick); // the setup borrows the settings, see setup.js
