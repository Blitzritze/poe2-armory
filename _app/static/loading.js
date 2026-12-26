'use strict';
// The bar at the bottom right: how far the app is with everything it loads and calculates in the background (loading.py), a click shows all parts.
//   watchLoading(on)   with every update of the app, on: it is at it right now
//   preloadTabs()      once after the start: fills every tab, so that none is empty when it is opened

const LOADING = { parts: [], running: false, asking: false, tabs: null, seen: false, closed: false, hide: null, bar: null };

// Every part has its share of the bar, no matter how much there is to do for it
const loadingShare = p => p.state === 'done' || p.state === 'failed' ? 1 : p.total ? p.finished / p.total : 0;
const loadingPercent = parts => Math.floor(100 * parts.reduce((sum, p) => sum + p.weight * loadingShare(p), 0) / (parts.reduce((sum, p) => sum + p.weight, 0) || 1));
// Something that has to be done again, for example after a change of the character, must not pull the bar back: it gets what is left of it
function loadingBar(percent) {
  const b = LOADING.bar ||= { shown: 0, last: 0, from: 0, start: 0 };
  if (percent < b.last) Object.assign(b, { from: b.shown, start: percent });
  b.last = percent;
  return b.shown = Math.max(b.shown, Math.min(99, Math.floor(b.from + (100 - b.from) * (percent - b.start) / Math.max(1, 100 - b.start))));
}
// Not while somebody reads the list
function hideLoading() {
  const box = $('#loading');
  if (box.open || box.matches(':hover')) LOADING.hide = setTimeout(hideLoading, 1000); else box.hidden = true;
}
// The box is narrow: what it is at stands at the top, how much of it is done in the list. Both next to each other do not fit
const loadingCount = p => p.total ? L`${p.finished} of ${p.total}` : '';
const loadingRow = p => `<div class="loading-${p.state}"><span>${esc(LS(p.name))}</span><span class="quiet">${p.state === 'done' ? '✓' : p.state === 'failed' ? `⚠ ${L('not loaded')}` : esc(loadingCount(p) || (p.state === 'working' ? '…' : ''))}</span></div>`;

function drawLoading() {
  const parts = [...LOADING.parts, ...(LOADING.tabs ? [LOADING.tabs] : [])], open = p => p.state === 'waiting' || p.state === 'working';
  const running = LOADING.running || LOADING.seen && parts.some(open), box = $('#loading');
  if (!running && LOADING.closed) LOADING.closed = LOADING.seen = false;  // the next time it is shown again
  if (!running) LOADING.bar = null;  // and begins at zero
  if (LOADING.closed || !running && !LOADING.seen) return;  // whatever is over at once is not shown at all
  const now = parts.find(p => p.state === 'working') || parts.find(open), failed = parts.filter(p => p.state === 'failed').map(p => LS(p.name)), percent = running ? loadingBar(loadingPercent(parts)) : 100;
  $('#loading-title').textContent = running ? L`Loading ${percent}%` : failed.length ? L`Not loaded: ${failed.join(', ')}` : L('Everything is loaded');
  $('#loading-now').textContent = !running ? (failed.length ? L('The app tries again by itself.') : parts.filter(p => p.note).map(p => LS(p.note)).join(' ')) : !now ? '' : [LS(now.name), now.text ? LS(now.text) : loadingCount(now)].filter(Boolean).join(': ');
  box.classList.toggle('over', !running);
  $('#loading-bar').style.setProperty('--done', percent + '%');
  $('#loading-bar').setAttribute('aria-valuenow', percent);
  $('#loading-parts').innerHTML = parts.map(loadingRow).join('');
  box.hidden = false;
  clearTimeout(LOADING.hide);
  LOADING.seen = running;
  if (!running) LOADING.hide = setTimeout(hideLoading, failed.length || parts.some(p => p.note) ? 9000 : 3000);
}
// It must not fold the list as well. Closed while it says how it went, the next run is shown again
$('#loading-close').addEventListener('click', e => { e.preventDefault(); LOADING.closed = LOADING.seen; $('#loading').hidden = true; });
async function askLoading() {
  const d = await api('/api/loading').catch(() => null);
  LOADING.asking = !!d?.running;
  if (!d) {  // the app has quit: nobody knows how far it is. With its next update it is asked again
    LOADING.running = LOADING.seen = LOADING.closed = false;
    LOADING.bar = null;
    $('#loading').hidden = true;
    return;
  }
  LOADING.running = d.running;
  LOADING.parts = d.parts;
  drawLoading();
  if (d.running) setTimeout(askLoading, 1000);
}
window.watchLoading = on => {
  if (!on || LOADING.asking) return;
  LOADING.asking = true;
  askLoading();
};
window.preloadTabs = async () => {
  const jobs = [loadPobCalc, loadSkills, loadCampaign, loadEndgame, loadAdvisor, loadArchive, loadAi, loadTree];  // the biggest one last
  const tabs = LOADING.tabs = { name: L('Tabs'), weight: 1, state: 'working', finished: 0, total: jobs.length, text: '' };
  for (const job of jobs) {
    try { await job(); } catch { /* the tab tries again and says what is wrong when it is opened */ }
    tabs.finished++;
    drawLoading();
  }
  tabs.state = 'done';
  drawLoading();
};
