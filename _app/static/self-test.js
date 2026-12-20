'use strict';
// The self-test under the palette icon: what works on this PC, what to do if something does not, and a text for a bug report.
// The text is shown before it is copied. The server has taken out names, folders, addresses and keys (self_test.py).

const REPORT_BUG = 'https://github.com/Blitzritze/poe2-armory/issues/new?template=bug.yml';
const TEST_MARK = { true: ['✓', 'works'], false: ['✗', 'fails'], null: ['–', 'open'] };

async function showSelfTest(button) {
  let t;
  button.disabled = true;
  try { t = await api('/api/self-test', { page: PAGE_ERRORS }); } catch (e) { return showMessage(e.message); } finally { button.disabled = false; }
  const wrong = t.points.filter(p => p.ok === false).length;
  await runDialog(L`<h3>Self-test</h3><p>${wrong === 1 ? L('One point does not work.') : wrong ? L`${wrong} points do not work.` : L('Everything that can be checked works.')}</p>
    <div class="self-test-all"><ul class="self-test">${t.points.map(p => `<li class="${TEST_MARK[p.ok][1]}"><span aria-hidden="true">${TEST_MARK[p.ok][0]}</span><div><b>${esc(LS(p.name))}</b> ${esc(LS(p.result))}` +
      `${p.advice ? `<div class="quiet small">${esc(LS(p.advice))}</div>` : ''}</div></li>`).join('')}</ul>
    <details${wrong ? ' open' : ''}><summary>Text for a bug report</summary>
      <div class="quiet small">In English, because it is read on GitHub. Names, folders, addresses and keys have been removed. Please read it before you share it.</div>
      <pre class="self-test-text" tabindex="0">${esc(t.report)}</pre>
      <div class="button-group"><button type="button" class="button small" data-copy-report>Copy for a bug report</button><a class="button small" href="${REPORT_BUG}" target="_blank" rel="noopener">Report a bug on GitHub</a></div></details></div>
    <div class="button-group"><button class="button gold" value="" data-first>Close</button></div>`, d => {
    d.classList.add('wide');
    d.querySelector('[data-copy-report]').addEventListener('click', async e => {
      const b = e.currentTarget;
      b.textContent = await copyText(t.report) ? L('Copied ✓') : L('Error');
      setTimeout(() => { b.textContent = L('Copy for a bug report'); }, 1800);
    });
  });
}
document.addEventListener('click', e => { const b = e.target.closest('[data-self-test]'); if (b) showSelfTest(b); });
