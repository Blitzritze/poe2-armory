'use strict';
// Build files (*.build) of the build planner in the game: choose, look at them, read them in, undo.
//   await importBuildFiles()   {text, link} of the files that were read in, or null

const BUILD_TARGETS = () => [...[1, 2, 3, 4, 5, 6].map(a => [String(a), L`Act ${a}`]),
  ['5,6', L('Acts 5 and 6')], ['1,2,3,4,5,6', L('The whole campaign')], ['final', L('Endgame or the whole build')], ['level', L('From level …')], ['new', L('Your own target')],
  ['skip', L('Do not read in')]];
// Files for different levels belong together, everything else needs its place for itself. CAMPAIGN_LEVEL as in build_file.py
const CAMPAIGN_LEVEL = 50;
function sameTarget(a, b) {
  if (a === 'new' || b === 'new' || a === 'skip' || b === 'skip') return false;
  const [la, lb] = [a, b].map(x => x.startsWith('level:') ? +x.slice(6) : null);
  if (la && lb) return la === lb;
  const keys = (la ? b : a).split(',');
  return la || lb ? keys.includes('final') || (la || lb) < CAMPAIGN_LEVEL : b.split(',').some(k => keys.includes(k));
}
const buildTargetName = v => (BUILD_TARGETS().find(([k]) => k === v) || [])[1] || v.split(',').map(a => L`Act ${a}`).join(', ');
const fromLevel = v => !v ? '' : v[1] >= 100 ? L`from level ${v[0]}` : L`level ${v[0]} to ${v[1]}`;
const levelNote = v => v ? ` <span class="quiet small">${fromLevel(v)}</span>` : '';

// Step 1: which files. Returns [{id}] or [{name, text}], 'undo' or null
async function chooseBuildFiles() {
  const { files, last } = await loadJson('/api/build-files').catch(sayWhy) || {};
  if (!files) return null;
  let chosen = null, boxes = [];
  const answer = await runDialog(L`<p>Which build files do you want to read?</p>
    <div class="quiet small ask-hint">Many guides offer a file for the build planner of the game (*.build). It contains the passive tree, the gems and hints for your gear. No AI is needed.</div>
    ${files.length ? L`<div class="build-files">${files.map(f => `<label><input type="checkbox" value="${f.id}"> <span>${esc(f.name)}</span> <span class="quiet small">${shortTime(f.time)}</span></label>`).join('')}</div>`
      : L('<div class="build-drop quiet">Drop the files here or choose them. Files in <b>Documents\\My Games\\Path of Exile 2\\BuildPlanner</b> show up by themselves.</div>')}
    <div class="small ask-name"></div>
    ${last ? L`<div class="quiet small build-last">Last import: ${shortTime(last.time)}, ${last.files.length === 1 ? esc(last.files[0]) : L`${last.files.length} files`} <button class="button mini" value="undo">Undo</button></div>` : ''}
    <div class="button-group">${files.length ? L('<button class="button gold" value="folder">Continue</button>') : ''}
    <button class="button${files.length ? '' : ' gold'}" type="button" data-file>${files.length ? L('Other files …') : L('Choose files …')}</button><button class="button" value="">Cancel</button></div>
    <input type="file" accept=".build" multiple hidden>`, d => {
    const file = d.querySelector('input[type="file"]'), go = d.querySelector('[value="folder"]');
    boxes = [...d.querySelectorAll('.build-files input')];
    const take = async fileList => {
      const list = [...fileList];
      if (!list.length) return;
      if (list.some(f => f.size > 2e6)) { d.querySelector('.ask-name').innerHTML = L('<span class="error">This is not a build file of the game (*.build).</span>'); return; }
      chosen = await Promise.all(list.map(async f => ({ name: f.name, text: await f.text() })));
      d.close('file');
    };
    const check = () => { if (go) go.disabled = !boxes.some(b => b.checked); };
    boxes.forEach(b => b.addEventListener('change', check)); check();
    d.querySelector('[data-file]').addEventListener('click', () => file.click());
    file.addEventListener('change', () => take(file.files));
    d.addEventListener('dragover', e => e.preventDefault());
    d.addEventListener('drop', e => { e.preventDefault(); take(e.dataTransfer.files); });
  });
  if (answer === 'folder') return boxes.filter(b => b.checked).map(b => ({ id: b.value }));
  return answer === 'undo' ? 'undo' : chosen;
}

// Step 2: what is in the files, where it goes and what it replaces
const buildNow = (now, amount) => !now ? L('<span class="good">new</span>') : now.same ? L('<span class="quiet">same as now</span>')
  : L`<span class="warning">replaces ${amount(now.amount)}${now.source ? ` (${esc(LS(now.source))})` : ''}</span>`;
const buildOptional = v => v?.length ? L`<div class="quiet small">Optional: ${v.map(esc).join(' · ')}</div>` : '';
const buildNote = t => t ? `<div class="quiet small build-text">${esc(t)}</div>` : '';
function buildCard(b, i) {
  const level = b.target.startsWith('level:') ? b.target.slice(6) : '', key = level ? 'level' : b.target, options = BUILD_TARGETS();
  if (!options.some(([k]) => k === key)) options.push([key, buildTargetName(key)]);
  const row = (part, title, content, now) => `<div class="build-row" data-part="${part}"><b>${title}</b><span>${content}${now ? ` · ${now}` : ''}</span></div>`;
  const skip = key === 'skip', names = new Set(b.skills.map(s => s.skill)).size, places = new Set(b.gear.map(g => g.slot)).size, skills = n => L`${n} skill${n === 1 ? '' : 's'}`, slots = n => L`${n} slot${n === 1 ? '' : 's'}`;
  return `<div class="build-card${skip ? ' skip' : ''}"><div class="build-title"><b>${esc(b.name)}</b><label class="small">${L('For')} <select data-build="${i}">${options.map(([k, t]) => `<option value="${k}" ${k === key ? 'selected' : ''}>${t}</option>`).join('')}</select>${level ? ` <input type="number" min="1" max="100" value="${level}" data-level="${i}" aria-label="${L('Level')}">` : ''}</label></div>
    <div class="quiet small">${[b.author ? L`by ${esc(b.author)}` : '', esc(b.ascendancy)].filter(Boolean).join(' · ')}</div>
    ${row('tree', L('Passive Tree'), b.tree ? pointsText(b.tree.amount) : L('nothing in the file'), b.tree && !skip && buildNow(b.now.tree, pointsText))}
    ${row('skills', L('Skills'), names ? skills(names) : L('nothing in the file'), names && !skip && buildNow(b.now.skills, skills))}
    ${row('gear', L('Gear'), places ? slots(places) : L('nothing in the file'), places && !skip && buildNow(b.now.gear, slots))}
    ${b.infos.length ? `<ul class="build-infos small">${b.infos.map(x => `<li>${esc(LS(x))}</li>`).join('')}</ul>` : ''}
    <details class="more"><summary>${L('Show content')}</summary><div class="small build-content">
      ${b.description ? `<div class="build-text">${esc(b.description)}</div>` : ''}
      ${b.tree?.notables.length ? `<div><b>${L('Notables')}</b> ${b.tree.notables.map(esc).join(', ')}</div>` : ''}
      ${b.skills.map(s => `<div><b>${esc(s.skill)}</b>${levelNote(s.levels)} ${[...(s.contains || []).map(c => c.skill), ...s.supports].map(esc).join(', ')}${buildNote(s.note)}</div>`).join('')}
      ${b.gear.map(g => `<div><b>${esc(LS(g.slot))}</b>${levelNote(g.levels)} ${[g.item, ...g.values].filter(Boolean).map(esc).join(' · ')}${buildOptional(g.optional)}${buildNote(g.note)}</div>`).join('')}
    </div></details></div>`;
}
async function previewBuildFiles(files) {
  const check = () => api('/api/build-file', { action: 'check', files });
  let { builds, give_way } = await check();
  files.forEach((f, i) => { f.target = builds[i].target; });
  const parts = new Set(['tree', 'skills', 'gear']);
  const answer = await runDialog(L`<p>Read in these build files?</p><div class="quiet small ask-hint"></div><div class="build-cards"></div>
    <div class="build-parts small"><label><input type="checkbox" value="tree" checked> Passive Tree</label><label><input type="checkbox" value="skills" checked> Skills</label><label><input type="checkbox" value="gear" checked> Gear</label></div>
    <div class="small ask-name"></div>
    <div class="button-group"><button class="button gold" value="import">Read in</button><button class="button" value="">Cancel</button></div>`, d => {
    d.classList.add('ask-build');
    const cards = d.querySelector('.build-cards'), go = d.querySelector('[value="import"]'), message = d.querySelector('.ask-name');
    const draw = () => {
      const parted = files.some(f => f.target.startsWith('level:'));
      d.querySelector('.ask-hint').innerHTML = !parted ? L('There is one target for each act. If you have several files for the same act, choose the one you need now.')
        : L('The files for different levels become one target. It changes by itself when you reach the next level.') + (give_way ? ' ' + L('It takes the place of your targets for the acts.') : '');
      const open = [...cards.querySelectorAll('details')].map(x => x.open);
      cards.innerHTML = builds.map(buildCard).join('');
      cards.querySelectorAll('details').forEach((x, i) => { x.open = !!open[i]; });
      cards.querySelectorAll('[data-part]').forEach(r => r.classList.toggle('off', !parts.has(r.dataset.part)));
      go.disabled = !parts.size || files.every(f => f.target === 'skip');
    };
    draw();
    cards.addEventListener('change', async e => {
      const nr = +(e.target.dataset.build ?? e.target.dataset.level), level = Math.min(100, Math.max(1, Math.round(+e.target.value) || 1));
      const others = files.filter((f, i) => i !== nr && f.target.startsWith('level:')).map(f => +f.target.slice(6));
      const target = e.target.dataset.level ? `level:${level}` : e.target.value !== 'level' ? e.target.value : `level:${others.length ? Math.min(100, Math.max(...others) + 10) : 1}`;
      // Every target only once: another file that has it so far is left out
      files.forEach((f, i) => { if (i === nr) f.target = target; else if (sameTarget(target, f.target)) f.target = 'skip'; });
      go.disabled = true;
      try { ({ builds, give_way } = await check()); draw(); } catch (err) { message.innerHTML = `<span class="error">${esc(err.message)}</span>`; }
    });
    d.querySelector('.build-parts').addEventListener('change', e => { parts[e.target.checked ? 'add' : 'delete'](e.target.value); draw(); });
  });
  return answer === 'import' ? [...parts] : null;
}

// After an import or undo everything that shows guide data is loaded again
function refreshGuide() {
  poll(true);
  if (TREE.ready) loadTree();
  if ($('#tab-skills').classList.contains('active')) loadSkills();
}
async function undoBuildFiles() {
  const r = await api('/api/build-file', { action: 'undo' });
  refreshGuide();
  await showMessage(L('The last import is undone.') + (r.kept.length ? ' ' + L`Kept, because you have changed it since then: ${r.kept.map(LS).join(', ')}` : ''));
}
async function importBuildFiles() {
  try {
    const files = await chooseBuildFiles();
    if (files === 'undo') { await undoBuildFiles(); return null; }
    if (!files?.length) return null;
    const parts = await previewBuildFiles(files);
    if (!parts) return null;
    const r = await api('/api/build-file', { action: 'import', files, parts });
    refreshGuide();
    const amount = files.filter(f => f.target !== 'skip').length;
    if (await askYesNo(amount === 1 ? L('The build file is read in.') : L`${amount} build files are read in.`, L('OK'), L('Undo')) === false) { await undoBuildFiles(); return null; }
    return r;
  } catch (e) { showMessage(e.message); return null; }
}
document.addEventListener('click', e => { if (e.target.closest('[data-build-file]')) importBuildFiles(); });
