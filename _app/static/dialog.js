'use strict';
// Questions and messages in the look of the app. Those of the browser do not fit the design, and the overlay window
// cannot ask for text at all (Electron has no prompt()).
//   await askYesNo(text, yes, no)   true, false or null (Esc or a click next to it)
//   await askWithName(text, name, yes)   true or false. The button only works when the name has been typed
//   await askText(text, value)      the text or null. A number as value asks for a number
//   showMessage(text)               stays until OK or Esc
//   await showWork(text, work)      one window that says what happens and then the result, work() returns its text
//   showUnsaved(text, answer)       an answer of the AI that could not be saved, with a button to copy it
//   await chooseScreenshot(hint)    what the server needs to read the picture, or null

// Amounts are whole, so a sign before exactly three digits separates thousands: “1.234”, “1,234”, “1'234” and “1 234” are the same. null: no amount
const wholeAmount = t => (t = t.normalize('NFKC').trim(), /^(\d+|[1-9]\d{0,2}([.,'’ ]\d{3})+)$/.test(t) ? +t.replace(/\D/g, '') : null);
// Fields for an amount are of the type “text”: the one for numbers does not tell what it has not understood. The arrow keys work as in that one
document.addEventListener('keydown', e => {
  const step = { ArrowUp: 1, ArrowDown: -1 }[e.key], n = step && e.target.matches?.('input[inputmode="numeric"]') ? wholeAmount(e.target.value || '0') : null;
  if (n === null) return;
  e.preventDefault();
  e.target.value = Math.max(0, n + step);
  e.target.dispatchEvent(new Event('change', { bubbles: true }));
});

// The last errors of this page, for the self-test (self-test.js). It shortens them itself, after it has taken out names and folders: half a name would stay
const PAGE_ERRORS = [];
const rememberError = t => { PAGE_ERRORS.push(String(t).slice(0, 2000)); if (PAGE_ERRORS.length > 5) PAGE_ERRORS.shift(); };
window.addEventListener('error', e => { if (e.message) rememberError(`${e.message} in ${(e.filename || '').split('/').pop().split('?')[0]}:${e.lineno}`); });
window.addEventListener('unhandledrejection', e => rememberError(e.reason?.stack?.split('\n').slice(0, 2).join(' ') || e.reason));

// What the player has to know or do. It must not get lost between the rest, so it has a symbol and the accent colour. list: HTML
const infoBox = list => (list.length ? `<div class="info-box">${list.map(x => `<span class="info-i" aria-hidden="true">i</span><div>${x}</div>`).join('')}</div>` : '');

// Shows a <dialog> and waits until it is closed. Returns the value of the button, '' for Esc or a click next to it
const runDialog = (html, prepare) => new Promise(done => {
  const d = document.createElement('dialog');
  d.className = 'ask';
  d.innerHTML = `<form method="dialog" class="window">${html}</form>`;  // the first button is the one for Enter
  d.addEventListener('keydown', e => {
    if (e.key === 'Escape') e.stopPropagation();  // only closes the dialog, not the overlay
    if (e.key === 'Enter' && e.repeat) e.preventDefault();  // a key that is still held down from the last window is no answer
  });
  d.addEventListener('mousedown', e => { if (e.target === d && !('stay' in d.dataset)) d.close(''); });
  d.addEventListener('close', () => { d.remove(); done(d.returnValue); });
  prepare(d);
  d.setAttribute('aria-label', (d.querySelector('h3, h4, p') || d).textContent.trim());  // what a screen reader calls the window
  document.body.append(d);
  d.showModal();
  const input = d.querySelector('input:not([type="file"], [type="checkbox"], [type="radio"], [data-level])');
  if (input) input.select(); else (d.querySelector('[data-first]') || d.querySelector('button'))?.focus();
});

async function openDialog({ text, yes, no, value }) {
  const asksText = value !== undefined;
  let input;
  const answer = await runDialog(`<p></p>${asksText ? '<input type="text">' : ''}
    <div class="button-group"><button class="button gold" value="yes"></button>${no ? '<button class="button" value="no"></button>' : ''}</div>`, d => {
    d.querySelector('p').textContent = text;
    d.querySelector('[value="yes"]').textContent = yes;
    if (no) d.querySelector('[value="no"]').textContent = no;
    if (!no) d.dataset.stay = '';  // a message: a click next to it does not close it
    input = d.querySelector('input');
    if (!input) return;
    input.setAttribute('aria-label', text);
    if (typeof value === 'number') input.inputMode = 'numeric';
    input.value = value;
  });
  if (asksText) return answer === 'yes' ? input.value : null;
  return answer === 'yes' ? true : answer === 'no' ? false : null;
}
const askYesNo = (text, yes, no = L('Cancel')) => openDialog({ text, yes, no });
const askText = (text, value = '') => openDialog({ text, value, yes: L('OK'), no: L('Cancel') });
const showMessage = text => openDialog({ text, yes: L('OK') });
const sayWhy = async e => { await showMessage(e.message); return null; };  // for .catch()
const showUnsaved = (text, answer) => runDialog(`<p>${esc(text)}</p><div class="md unsaved">${md(aiText(answer))}</div>
  <div class="button-group"><button class="button gold" type="button" data-copy>${L('Copy')}</button><button class="button" value="">${L('Close')}</button></div>`, d => {
  d.dataset.stay = '';  // the answer would be gone
  d.classList.add('wide');
  d.querySelector('[data-copy]').addEventListener('click', async e => { if (await copyText(answer)) e.target.textContent = L('Copied ✓'); });
});
const askWithName = async (text, name, yes) => await runDialog(L`<p>${esc(text)}</p>
  <label class="small quiet">Type the name to confirm:<input type="text" autocomplete="off" spellcheck="false"></label>
  <div class="button-group"><button class="button gold" value="yes" disabled>${esc(yes)}</button><button class="button" value="">Cancel</button></div>`, d => {
  const plain = t => t.normalize('NFC').trim().toLowerCase();
  d.querySelector('input').addEventListener('input', e => { d.querySelector('[value="yes"]').disabled = plain(e.target.value) !== plain(name); });
}) === 'yes';
async function showWork(text, work) {
  const result = work();
  await runDialog(L('<p class="thinking"></p><div class="button-group"><button class="button gold" value="ok" disabled>OK</button></div>'), d => {
    const p = d.querySelector('p'), ok = d.querySelector('button');
    d.dataset.stay = '';
    p.textContent = text;
    d.addEventListener('keydown', e => { if (e.key === 'Escape' && ok.disabled) e.preventDefault(); });
    result.catch(e => e.message).then(t => {
      p.textContent = t; p.className = '';
      setTimeout(() => { ok.disabled = false; ok.focus(); }, 500);  // a click that was meant for the window before does not close it
    });
  });
  await result.catch(() => {});
}

// ---------- Screenshots ----------
const readFile = blob => new Promise((ok, failed) => {
  const r = new FileReader();
  r.onload = () => ok(r.result); r.onerror = () => failed(r.error);
  r.readAsDataURL(blob);
});
// The providers of the AI only take PNG and JPEG, everything else the browser can show becomes a PNG
async function pictureData(blob) {
  const image = await createImageBitmap(blob).catch(() => { throw new Error(L('This file is not a picture the app can read.')); });
  if (/^image\/(png|jpeg)$/.test(blob.type)) return readFile(blob);
  const canvas = document.createElement('canvas');
  canvas.width = image.width; canvas.height = image.height;
  canvas.getContext('2d').drawImage(image, 0, 0);
  return canvas.toDataURL('image/png');
}
const pastedPicture = e => [...(e.clipboardData?.files || [])].find(f => f.type.startsWith('image/'));

// Asks which picture to read: the latest screenshot, a file or one that is pasted. hint: what should be visible on it
async function chooseScreenshot(hint) {
  let latest = null, picture = null, timer = null;
  const answer = await runDialog(L`<p>Which screenshot do you want to read?</p><div class="quiet small ask-hint">${esc(hint)}</div>
    <div class="ask-shot"><img alt=""><div class="ask-none quiet">No screenshot yet. Press Win+Shift+S now and it shows up here.</div></div>
    <div class="small ask-name"></div>
    <div class="button-group"><button class="button gold" value="latest">Use this one</button>
    <button class="button" type="button" data-file>Choose a file …</button><button class="button" value="">Cancel</button></div>
    <input type="file" accept="image/*" hidden>`, d => {
    const image = d.querySelector('img'), file = d.querySelector('input'), use = d.querySelector('[value="latest"]');
    const take = async blob => {
      try { picture = { image: await pictureData(blob), name: blob.name, time: blob.lastModified }; d.close('file'); }
      catch { d.querySelector('.ask-name').innerHTML = L('<span class="error">This file is not a picture the app can read.</span>'); }
    };
    // A screenshot you take while the dialog is open shows up by itself
    const refresh = async () => {
      const s = (await loadJson('/api/screenshot').catch(() => ({ screenshot: latest }))).screenshot;
      if (s && s.id === latest?.id && s.time === latest.time) return;
      const first = !latest;
      latest = s;
      image.hidden = use.hidden = !s; d.querySelector('.ask-none').hidden = !!s;
      if (s && first) use.focus();
      if (s) image.src = `/api/screenshot/image?id=${s.id}&t=${encodeURIComponent(s.time)}`;
      d.querySelector('.ask-name').textContent = s ? `${s.name} · ${shortTime(s.time)}` : '';
    };
    image.hidden = use.hidden = true;
    refresh(); timer = setInterval(refresh, 1500);
    d.querySelector('[data-file]').addEventListener('click', () => file.click());
    file.addEventListener('change', () => { if (file.files[0]) take(file.files[0]); });
    d.addEventListener('paste', e => {
      const f = pastedPicture(e);
      if (!f) return;
      e.preventDefault(); e.stopPropagation();
      take(new Blob([f], { type: f.type }));  // without a name: it was pasted
    });
  });
  clearInterval(timer);
  if (answer === 'file') return picture;
  if (answer !== 'latest' || !latest) return null;
  if (!/\.bmp$/i.test(latest.name)) return { screenshot: latest.id };
  try {
    const file = await (await fetch(`/api/screenshot/image?id=${latest.id}`).catch(noConnection)).blob();
    return { image: await pictureData(file), name: latest.name, time: new Date(latest.time.replace(' ', 'T')).getTime() };
  } catch (e) { return sayWhy(e); }
}
