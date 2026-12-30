'use strict';
// Updates: the hint at the top, the dialog with everything that has changed, and “What is new” later. Nothing is installed without a click.

const SECTION_NAME = { Important: L('Important'), New: L('New'), Changed: L('Changed'), Fixed: L('Fixed'), 'Known issues': L('Known issues') };
const UPDATE_STEP = { download: L('Downloading'), check: L('Checking the download'), backup: L('Backing up your characters'), replace: L('Replacing the files'), restart: L('Restarting') };
const megabytes = n => (n < 1e6 ? '< 1' : Math.round(n / 1e6)) + ' MB';

// The entries of CHANGELOG.md, written for players. Only links to the internet stay links, the others lead to files of the repository
const changeText = t => inline(esc(t)).replace(/\[([^\]]+)\]\((https:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>').replace(/\[([^\]]+)\]\([^)]*\)/g, '$1');
function changeList(items) { return `<ul>${items.map(z => `<li>${changeText(z)}</li>`).join('')}</ul>`; }
// The first lines of a version, the rest is behind “See more”. What is important and what does not work yet always stands there
function changeSections(v) {
  const first = [], rest = [], all = v.all || [], amount = v.sections.reduce((n, [, items]) => n + items.length, 0);
  let room = all.length || amount > 10 ? 8 : Infinity;
  for (const [name, items] of v.sections) {
    const always = name === 'Important' || name === 'Known issues', n = always ? items.length : Math.min(room, items.length);
    const part = (some, title) => `<div class="${name === 'Important' ? 'change-important' : ''}">${title ? `<b>${SECTION_NAME[name]}</b>` : ''}${changeList(some)}</div>`;
    if (n) first.push(part(items.slice(0, n), true));
    if (n < items.length) rest.push(part(items.slice(n), !n));
    if (!always) room -= n;
  }
  const total = all.reduce((n, [, items]) => n + items.length, 0);
  const list = total ? `<b>${total === 1 ? L('1 change by area') : L`All ${total} changes by area`}</b>` + all.map(([area, items]) => `<details><summary>${esc(area)} <span class="quiet small">${items.length}</span></summary>${changeList(items)}</details>`).join('') : '';
  return first.join('') + (rest.length || list ? `<details class="change-more"><summary>${L('See more')}</summary>${rest.join('')}${list}</details>` : '');
}
function changesHtml(versions) {
  return versions.map(v => `<section class="change"><h4>${esc(v.version)}${v.date ? ` <span class="quiet small">${esc(v.date)}</span>` : ''}</h4>` +
    v.text.split(/\n\s*\n/).filter(Boolean).map(t => `<p>${changeText(t)}</p>`).join('') +
    changeSections(v) + '</section>').join('');
}

// Called with every state from the server (app.js)
function renderUpdate(u) {
  const dismissed = sessionStorage.getItem('update-later') === u?.available || u?.failed === u?.available;
  const wanted = u?.available && !dismissed && !u.step;
  let hint = $('#update-hint');
  if (!wanted) hint?.remove();
  else if (!hint) {
    hint = Object.assign(document.createElement('div'), { id: 'update-hint', role: 'status' });
    $('#banner').after(hint);
  }
  if (wanted) hint.innerHTML = L`<span>Version <b>${esc(u.available)}</b> is available.</span> <button class="button gold mini" data-update="show">See what has changed</button> <button class="button mini" data-update="later">Later</button>`;
  if (u?.result && !renderUpdate.told) {
    renderUpdate.told = true;
    updateResult(u.result);
  }
}

// After the restart: did it work?
async function updateResult(r) {
  const versions = r.ok ? (await api('/api/changelog').catch(() => ({ versions: [] }))).versions.filter(v => newer(v.version, r.from)) : [];
  await runDialog(r.ok
    ? L`<h3>Updated to version ${esc(r.to)}</h3><div class="changes">${changesHtml(versions)}</div><div class="button-group"><button class="button gold" value="">OK</button></div>`
    : r.interrupted ? L`<h3>The update was interrupted</h3><p>Version ${esc(r.to)} was only half installed, for example because the PC was switched off. So version ${esc(r.from)} is back, and you can start the update again. Your characters and settings are unchanged.</p><div class="button-group"><button class="button gold" value="">OK</button></div>`
    : L`<h3>The update did not work</h3><p>Version ${esc(r.to)} did not start, so version ${esc(r.from)} is back. Your characters and settings are unchanged.</p><div class="button-group"><button class="button gold" value="">OK</button></div>`,
  d => d.classList.add('wide'));
  api('/api/update', { action: 'seen' }).catch(() => {});
}
// Data files that were damaged at the start, for example after a power failure (characters.repair). Said once
async function tellRepaired(files) {
  if (!files?.length || tellRepaired.told) return;
  tellRepaired.told = true;
  const list = f => f.file === 'armory-profiles.json';  // the characters themselves are in their folders
  const row = f => `<li>${f.character ? `<b>${esc(f.character)}</b>, ` : ''}${esc(f.file)}: ${f.backup ? L`now as it was on ${shortTime(f.backup)}` : list(f) ? L('there was no backup, the app has found the characters by their folders') : L('there was no backup, this part starts empty')}</li>`;
  await runDialog(L`<h3>Damaged files</h3><p>Some data files could not be read any more. This can happen if the PC is switched off while the app saves. The app has put the newest backup in their place, so what you changed after it is missing.</p>
    <ul>${files.map(row).join('')}</ul>${files.some(list) ? `<p>${L('Please check at the top whether the right character is selected.')}</p>` : ''}<p class="quiet small">The damaged files are still in their folder, with “damaged” in their names.</p><div class="button-group"><button class="button gold" value="">OK</button></div>`, d => d.classList.add('wide'));
  api('/api/repaired', {}).catch(() => {});
}

const newer = (a, b) => { const [x, y] = [a, b].map(v => v.split('.').map(Number)); const i = x.findIndex((n, k) => n !== y[k]); return i >= 0 && x[i] > y[i]; };

async function showUpdate() {
  let u;
  try { u = await api('/api/update'); } catch (e) { return showMessage(e.message); }
  if (!u.available) return showMessage(u.error ? LS(u.error) : L`You have the newest version (${u.version}).`);
  const important = u.changes.some(v => v.sections.some(([name]) => name === 'Important'));
  const button = u.kind === 'git'
    ? L('<p class="note">This folder was cloned with Git, so the app leaves it alone. Get the new version with <code>git pull</code>.</p>')
    : L`<p class="quiet small">Download: ${megabytes(u.size)}. Your characters and settings are backed up first and stay as they are. The app then restarts by itself.${u.kind === 'source' ? L(' If the new version needs other packages, run Install.cmd again.') : ''}</p>`;
  const answer = await runDialog(L`<h3>Update</h3><p>Installed: <b>${esc(u.version)}</b> · New: <b>${esc(u.available)}</b></p>
    ${important ? L('<p class="note">Please read the section “Important”.</p>') : ''}
    <div class="changes">${changesHtml(u.changes) || L('<p class="quiet">No description.</p>')}</div>${button}
    <div class="button-group">${u.kind === 'git' ? '' : L('<button class="button gold" value="install">Update now</button>')}<button class="button" value="later" data-first>Later</button></div>`, d => d.classList.add('wide'));
  if (answer === 'install') installUpdate(u.available);
}

async function installUpdate(version) {
  try { await api('/api/update', { action: 'install' }); } catch (e) { return showMessage(e.message); }
  const d = document.createElement('dialog');
  d.className = 'ask';
  d.innerHTML = L`<div class="window"><h3>Update to ${esc(version)}</h3><p class="thinking" id="update-step"></p><progress max="100"></progress><p class="quiet small">Please leave the app open. It comes back by itself.</p></div>`;
  d.setAttribute('aria-label', d.querySelector('h3').textContent);
  d.addEventListener('cancel', e => e.preventDefault());
  document.body.append(d);
  d.showModal();
  const step = d.querySelector('#update-step'), bar = d.querySelector('progress');
  for (let gone = 0; ;) {
    await new Promise(r => setTimeout(r, 700));
    try {
      const u = await api('/api/update');
      // Back again: the new version, or the old one if the new one did not start. The restart can be so short that this window did not
      // notice it. But the step is only empty without an error after a restart
      if (!u.step && (gone || !u.error)) return location.reload();
      gone = 0;
      if (u.error) { d.remove(); return showMessage(LS(u.error)); }
      step.textContent = UPDATE_STEP[u.step] || UPDATE_STEP.download;
      if (u.step === 'download') bar.value = u.percent; else bar.removeAttribute('value');
    } catch {
      gone++;
      step.textContent = UPDATE_STEP.restart;
      bar.removeAttribute('value');
      if (gone > 260) { d.remove(); return showMessage(L('The app does not answer. Please start it again with “Start Armory.cmd”.')); }
    }
  }
}

async function showChangelog() {
  try {
    const c = await api('/api/changelog');
    await runDialog(L`<h3>What is new</h3><div class="changes">${changesHtml(c.versions)}</div><div class="button-group"><button class="button gold" value="">Close</button></div>`, d => d.classList.add('wide'));
  } catch (e) { showMessage(e.message); }
}

const fillUpdateChoice = () => api('/api/update').then(u => $$('[data-update="at-start"]').forEach(x => { x.checked = u.at_start; })).catch(() => {});

document.addEventListener('click', async e => {
  const b = e.target.closest('[data-update]');
  if (!b) return;
  const what = b.dataset.update;
  if (what === 'show') showUpdate();
  if (what === 'later') { sessionStorage.setItem('update-later', S.update.available); renderUpdate(S.update); }
  if (what === 'new') showChangelog();
  if (what === 'at-start') api('/api/update', { action: 'at_start', on: b.checked }).catch(err => { b.checked = !b.checked; showMessage(err.message); });
  if (what === 'check') {
    b.disabled = true;
    try { await api('/api/update', { action: 'check' }); sessionStorage.removeItem('update-later'); await showUpdate(); } catch (err) { showMessage(err.message); }
    b.disabled = false;
  }
});
