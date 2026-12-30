'use strict';
// The settings tab: everything that is set once, in one place. The design is drawn in theme.js, the AI in ai.js, the overlay in overlay.js,
// Path of Building 2 in pob-calc.js, patches and game data in app.js.
const setRow = (text, control, small = '') => `<div class="set-row"><span>${text}${small ? `<span class="quiet small">${small}</span>` : ''}</span><span class="set-control">${control}</span></div>`;
const setSwitch = (attributes, text, on, small = '') => `<label class="set-row"><span>${text}${small ? `<span class="quiet small">${small}</span>` : ''}</span><span class="switch"><input type="checkbox" ${attributes} ${on ? 'checked' : ''}><span class="track"></span></span></label>`;

function loadSettings() {
  $('#ai-settings').open = true;  // asks which programs are there
  loadAdvisor();                  // the texts about patches and game data come with it
  loadPobCalc().catch(() => {});
  drawSettings();
}
// With every update of the app
let logSettings = '';
function renderSettings() {
  const html = S.game?.log
    ? setSwitch('data-follow="tree"', L('Take over points from the game'), S.log_tree, L('Points you set in the game appear in the passive tree by themselves.')) +
      setSwitch('data-follow="quests"', L('Tick off quests with passive points by itself'), S.log_quests, L('The game writes into its log when a quest gives you passive points. Other rewards are not in there, please tick them off by hand.')) +
      L('<div class="quiet small">Both are off by default: the game log does not say whether you confirmed a change or cancelled it.</div>')
    : L('<div class="quiet small">Game log not found</div>');
  if (html !== logSettings) $('#log-settings').innerHTML = logSettings = html;
}
$('#log-settings').addEventListener('change', async e => {
  const on = e.target.checked;
  try {
    if (e.target.dataset.follow === 'quests') await api('/api/quests/log', { on });
    else {
      const a = await api('/api/tree/log', { on, target: TREE.targetChoice || undefined });
      if (TREE.ready) { loaded(a); renderTreePage(); }
    }
  } catch (err) { logSettings = ''; showMessage(err.message); }  // drawn again, so that the switch shows what is on
  poll(true);
});

// Version, updates, self-test, and in the browser the end of the app, because there is no tray icon
function drawVersion() {
  $('#version-choice').innerHTML = setRow(`PoE 2 Armory ${esc(window.LANGUAGE.version)}`, L('<button class="button small" data-update="new">What is new</button><button class="button small" data-update="check">Check for updates</button>')) +
    setSwitch('data-update="at-start"', L('Look for updates when the app starts'), $('[data-update="at-start"]')?.checked) +
    setRow(L('Setup of this character'), L('<button class="button small" data-open-setup>Show</button>')) +
    setRow(L('Introduction to the app'), L('<button class="button small" data-intro>Show</button>')) +
    setSwitch('data-intro-hints', L('Explain a feature when I switch it on for the first time'), S?.introduction?.hints !== false) +
    setRow(L('Does everything work?'), L('<button class="button small" data-self-test title="Checks the game log, copying items, the overlay, the game data and the AI">Self-test</button>')) +
    (window.overlay ? '' : setRow(L('Quit the app'), L('<button class="button small" data-quit>Quit Armory</button>')));
  fillUpdateChoice();
}
function drawSettings() {
  drawDesignChoice();
  drawVersion();
}
document.addEventListener('click', e => { const b = e.target.closest('[data-go]'); if (b) showTab(b.dataset.go); });
$('#design-button').addEventListener('click', () => showTab('settings'));
drawSettings();
if ($('#tab-settings').classList.contains('active')) loadSettings();  // the page was opened or loaded again right here, for example after another language was chosen
