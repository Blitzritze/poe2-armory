'use strict';
// Setup (first start or new character) and choice of the character in the header.
// Required: character, build, gear, character panel. Recommended: quests, passive tree, skills, stash.

const SETUP = { st: null, klassen: [], schritt: 0, neu: false, profileStart: null, profileList: '', autoShown: false, laeuft: false };
const SETUP_STEPS = ['willkommen', 'charakter', 'build', 'ausruestung', 'charakterfenster', 'quests', 'baum', 'skills', 'lager', 'fertig'];
const SETUP_TITLES = { willkommen: L('Übersicht'), charakter: L('Charakter'), build: L('Build'), ausruestung: L('Ausrüstung'), charakterfenster: L('Charakterfenster'),
  quests: L('Quest-Belohnungen'), baum: L('Passivbaum'), skills: L('Skills'), lager: L('Lager'), fertig: L('Fertig') };
const SETUP_DURATION = { charakter: L('1 Minute'), build: L('2 Minuten, dazu ca. 1 Minute KI'), ausruestung: L('2 Minuten'), charakterfenster: L('1 Minute') };
const SETUP_SLOTS = ['weapon', 'offhand', 'helmet', 'body', 'gloves', 'boots', 'belt', 'amulet', 'ring1', 'ring2', 'flask1', 'flask2', 'charm1', 'charm2', 'charm3'];
const SETUP_FIELDS = [['level', L('Level')], ['str', L('Stärke')], ['dex', L('Geschick')], ['int', L('Intelligenz')], ['leben', L('Leben')], ['es', 'Energy Shield'],
  ['mana', 'Mana'], ['spirit', 'Spirit'], ['fire', L('Feuer-Resi')], ['cold', L('Kälte-Resi')], ['lightning', L('Blitz-Resi')], ['chaos', L('Chaos-Resi')]];

const SETUP_FOCUS = { zauber: L('Zauber'), angriffe: L('Angriffe'), minions: L('Minions'), totems: L('Totems'), crit: L('Crits'), physisch: L('Physisch'), feuer: L('Feuer'),
  kaelte: L('Kälte'), blitz: L('Blitz'), chaos: L('Chaos'), ailments: L('Ailments'), dot: L('Schaden über Zeit'), flueche: L('Flüche') };
const setupStep = id => SETUP.st?.schritte.find(s => s.id === id);
const setupDone = id => !SETUP.neu && !!setupStep(id)?.erledigt;
const setupMark = id => {
  const s = setupStep(id);
  if (!s || SETUP.neu) return '<span class="setup-m">○</span>';
  return s.erledigt ? '<span class="setup-m ok">✓</span>' : s.pflicht ? '<span class="setup-m required">●</span>' : '<span class="setup-m">○</span>';
};

// ---------- Header: choice of the character, setup button, recognising a change of the profile ----------
window.setupState = j => {
  if (SETUP.profileStart && j.profil !== SETUP.profileStart) { location.reload(); return; } // another profile (here, in the overlay or via the game log)
  SETUP.profileStart = SETUP.profileStart || j.profil;
  const list = JSON.stringify(j.profile);
  if (list !== SETUP.profileList) {
    SETUP.profileList = list;
    $('#profile').innerHTML = j.profile.map(p => `<option value="${esc(p.ordner)}" ${p.aktiv ? 'selected' : ''}>${esc(p.name)}` +
      `${p.level ? L(' · Level ') + esc(p.level) : ''}</option>`).join('') + L('<option value="__neu">＋ Neuer Charakter …</option>');
  }
  const e = j.einrichtung || {};
  const k = $('#setup-button');
  k.hidden = !(e.gesamt && e.erledigt < e.gesamt);
  k.textContent = L`Einrichtung ${e.erledigt}/${e.gesamt}`;
  k.classList.toggle('gold', !!e.offen);
  if (!SETUP.autoShown) {
    SETUP.autoShown = true;
    const remembered = sessionStorage.getItem('ein-schritt') ?? window.SETUP_START ?? null;
    if (remembered !== null) { sessionStorage.removeItem('ein-schritt'); openSetup(+remembered); }
    else if (e.offen && !e.spaeter) openSetup(0);
  }
};

$('#profile').addEventListener('change', async e => {
  const v = e.target.value;
  if (v === '__neu') { e.target.value = SETUP.profileStart; openSetup(0, true); return; }
  try { await api('/api/profile', { aktion: 'wechseln', ordner: v }); location.reload(); }
  catch (err) { alert(err.message); e.target.value = SETUP.profileStart; }
});
$('#setup-button').addEventListener('click', async () => {
  await loadSetup();
  const remaining = SETUP_STEPS.findIndex(id => setupStep(id) && !setupStep(id).erledigt);
  openSetup(remaining > 0 ? remaining : 0);
});

// ---------- Opening, closing, navigation ----------
async function loadSetup() {
  const j = await api('/api/einrichtung');
  SETUP.st = j;
  if (j.klassen?.length) SETUP.klassen = j.klassen;
}
async function openSetup(step = 0, fresh = false) {
  SETUP.neu = fresh;
  try { await loadSetup(); } catch (e) { alert(e.message); return; }
  if (SETUP.st.neu) SETUP.neu = false; // empty profile (first use): fill in this one
  $('#setup').hidden = false;
  document.body.classList.add('setup-open');
  setupGo(step);
}
async function closeSetup(later) {
  if (SETUP.st?.modus) await api('/api/einrichtung', { aktion: 'modus', an: false }).catch(() => {});
  if (later && !SETUP.neu) await api('/api/einrichtung', { aktion: 'spaeter', wert: true }).catch(() => {});
  $('#setup').hidden = true;
  document.body.classList.remove('setup-open');
  SETUP.neu = false;
  poll(true);
}
async function setupGo(i) {
  const before = SETUP_STEPS[SETUP.schritt];
  SETUP.schritt = Math.max(0, Math.min(SETUP_STEPS.length - 1, i));
  const id = SETUP_STEPS[SETUP.schritt];
  // Gear mode only on its own step: copied items then go straight to the gear
  const wanted = id === 'ausruestung' && !SETUP.neu;
  if (wanted !== !!SETUP.st?.modus && (wanted || before === 'ausruestung')) {
    try { SETUP.st = { ...SETUP.st, ...(await api('/api/einrichtung', { aktion: 'modus', an: wanted })) }; } catch (e) { /* go on */ }
  }
  renderSetup();
  $('#setup-content').scrollTop = 0;
}

function renderSetup() {
  const id = SETUP_STEPS[SETUP.schritt];
  $('#setup-nav').innerHTML = `<div class="setup-nav-header">${SETUP.neu ? L('Neuer Charakter') : L('Einrichtung')}</div>` +
    SETUP_STEPS.map((s, i) => {
      const locked = SETUP.neu && i > 1;
      const pf = setupStep(s)?.pflicht;
      return `<button class="setup-nav-p ${i === SETUP.schritt ? 'active' : ''}" data-setup="gehe" data-i="${i}" ${locked ? 'disabled' : ''}>` +
        `${s === 'willkommen' || s === 'fertig' ? '<span class="setup-m">◆</span>' : setupMark(s)}<span>${SETUP_TITLES[s]}</span>` +
        `${pf ? L('<span class="setup-required">Pflicht</span>') : ''}</button>`;
    }).join('') + L`<div class="setup-nav-legend quiet small">● Pflicht offen · ✓ erledigt · ○ empfohlen</div>`;
  $('#setup-content').innerHTML = SETUP_PAGES[id]();
  const last = SETUP.schritt === SETUP_STEPS.length - 1;
  $('#setup-footer').innerHTML = `<button class="button small" data-setup="spaeter">${SETUP.neu ? L('Abbrechen') : L('Später weitermachen')}</button><span class="setup-gap"></span>` +
    (SETUP.schritt > 0 ? L('<button class="button" data-setup="zurueck">Zurück</button>') : '') +
    (last ? L('<button class="button gold" data-setup="ende">Los geht’s</button>')
      : `<button class="button ${id === 'willkommen' ? 'gold' : ''}" data-setup="weiter" ${SETUP.neu && SETUP.schritt >= 1 ? `disabled title="${L('Erst den Charakter anlegen')}"` : ''}>` +
        `${id === 'willkommen' ? L('Los geht’s') : setupStep(id) && !setupStep(id).erledigt ? L('Überspringen') : L('Weiter')}</button>`);
  if (id === 'charakter') setupClassChoice();
}

// ---------- Pages ----------
const setupCard = (title, text) => `<div class="setup-card"><b>${title}</b><span>${text}</span></div>`;
const SETUP_PAGES = {
  willkommen() {
    const s = SETUP.st.schritte;
    const required = s.filter(x => x.pflicht), recommended = s.filter(x => !x.pflicht);
    const row = x => `<li>${setupMark(x.id)}<div><b>${esc(LS(x.titel))}</b>${SETUP_DURATION[x.id] ? ` <span class="quiet small">· ${SETUP_DURATION[x.id]}</span>` : ''}` +
      `<div class="quiet small">${esc(LS(x.warum))}</div></div></li>`;
    return L`${SETUP.neu ? '' : `<div class="setup-language">${languageChoiceHtml()}</div>`}<div class="setup-hero"><h1>${SETUP.neu ? L('Neuen Charakter einrichten') : L('Willkommen bei PoE 2 Armory')}</h1>
      <p>Dein Begleiter für Path of Exile 2: Die App bewertet jeden Drop für deinen Build, rechnet Resistenzen und Anforderungen
      und berät dich mit einer KI. Damit das stimmt, braucht sie ein paar Angaben. Die Pflichtpunkte dauern zusammen etwa 5 Minuten.</p></div>
      <div class="setup-two">
        <div><h3>Das macht die App</h3><div class="setup-cards">
          ${setupCard(L('Beute bewerten'), L('Item im Spiel mit <kbd>Strg</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd> kopieren: sofortiger Vergleich mit deiner Ausrüstung, die KI urteilt Anlegen, Craften, Aufheben oder Weg.'))}
          ${setupCard(L('Overlay über dem Spiel'), L('<kbd>F2</kbd> öffnet alles direkt im Spiel. Meldungen bei Level-up, Aktwechsel, Tod und Waystones.'))}
          ${setupCard(L('Kampagne'), L('Quest-Belohnungen pro Akt, Quest-Tracker über dem Spiel, Such-Strings für Händler, Ziele.'))}
          ${setupCard(L('Passivbaum'), L('Ist- und Ziel-Baum per Screenshot, nächster Punkt laut Guide, Ziele pro Akt.'))}
          ${setupCard(L('Skills'), L('Gems und Supports wie im Skill-Fenster, wirksame Gem-Level, Attribut-Anforderungen.'))}
          ${setupCard(L('Endgame'), L('Checkliste vor den Maps, Map-Tracker aus dem Spiel-Log, Waystone-Check für deinen Build.'))}
        </div></div>
        <div><h3>Das brauche ich von dir</h3><ul class="setup-list">${required.map(row).join('')}</ul>
          <h3>Empfohlen, geht auch später</h3><ul class="setup-list">${recommended.map(row).join('')}</ul></div>
      </div>`;
  },

  charakter() {
    const c = SETUP.neu ? { name: '', klasse: '', aszendenz: '', level: 1, akt: 1, handel: true, hardcore: false } : SETUP.st.charakter;
    return L`<h2>Charakter</h2><p class="setup-text">Lege im Spiel den Charakter an und trage ihn hier ein. Der Name muss genau stimmen
      (auch Groß- und Kleinschreibung): Daran erkennt die App im Spiel-Log Level-ups und Tode und wechselt automatisch zum richtigen Profil.</p>
      <div id="setup-portrait" class="setup-portrait"></div>
      <div class="setup-form">
        <label>Name im Spiel<input id="setup-name" value="${esc(c.name)}" maxlength="40" autocomplete="off" spellcheck="false"></label>
        <label>Klasse<select id="setup-class">${SETUP.klassen.map(k => `<option ${k.name === c.klasse ? 'selected' : ''}>${esc(k.name)}</option>`).join('')}</select></label>
        <label>Aszendenz<select id="setup-asc" data-value="${esc(c.aszendenz)}"></select></label>
        <label>Level<input id="setup-level" type="number" min="1" max="100" value="${c.level}"></label>
        <label>Akt<select id="setup-act">${[1, 2, 3, 4, 5, 6, 7].map(a => `<option value="${a}" ${a === c.akt ? 'selected' : ''}>${a === 7 ? L('Endgame') : L('Akt ') + a}</option>`).join('')}</select></label>
        <div class="setup-modes"><span>Spielmodus</span>
          <label><input type="radio" name="setup-trade" value="1" ${c.handel ? 'checked' : ''}> Handel</label>
          <label><input type="radio" name="setup-trade" value="0" ${c.handel ? '' : 'checked'}> SSF</label>
          <label><input type="checkbox" id="setup-hc" ${c.hardcore ? 'checked' : ''}> Hardcore</label></div>
      </div>
      <p class="quiet small">Spielmodus: Bei SSF schlägt die KI keinen Handel vor, bei Hardcore hat Verteidigung Vorrang.
      ${SETUP.neu ? L('Allgemeines Wissen (Crafting-Regeln, Mechaniken, Patch-Stand) übernimmt das neue Profil vom aktuellen.') : ''}</p>
      <button class="button gold" data-setup="charakter">${SETUP.neu ? L('Charakter anlegen') : L('Speichern')}</button> <span id="setup-message" class="small"></span>`;
  },

  build() {
    const b = SETUP.st.build;
    const finished = b ? L`<div class="setup-ok"><b>Eingerichtet: ${esc(b.name)}</b>
        ${(b.schwerpunkte || []).map(x => `<span class="setup-chip">${esc(SETUP_FOCUS[x] || x)}</span>`).join('')}
        ${(b.waffen || []).length ? L`<div class="quiet small">Waffen: ${b.waffen.map(esc).join(', ')}</div>` : ''}
        ${b.unsicher?.length ? L`<div class="quiet small" style="margin-top:6px">Das konnte die KI aus deinen Angaben nicht sicher ablesen:</div>
          <ul class="setup-unsure">${b.unsicher.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}</div>
        ${SETUP.st.build_text ? L`<details class="setup-details"><summary>Was die KI sich über den Build merkt</summary><div class="md">${md(SETUP.st.build_text)}</div></details>` : ''}` : '';
    return L`<h2>Build</h2><p class="setup-text">Füge den Text deines Build-Guides ein, zum Beispiel von mobalytics oder maxroll: auf der Seite
      <kbd>Strg</kbd>+<kbd>A</kbd>, dann <kbd>Strg</kbd>+<kbd>C</kbd>. Ohne Guide reichen auch ein paar Sätze, was du spielst.
      Die KI fasst daraus zusammen, welche Mods zählen, welche Waffen passen und was nutzlos ist.</p>${S?.ki?.fehlt ? L`<div class="note">Noch keine KI verbunden: ${esc(LS(S.ki.fehlt))} Im Berater unter „KI“ kannst du einen Anbieter wählen, auch einen kostenlosen lokalen.</div>` : ''}${finished}
      <details class="setup-details" ${b ? '' : 'open'}><summary>${b ? L('Neu auswerten (z. B. anderer Guide)') : L('Guide eingeben')}</summary>
        <label class="setup-block">Guide-Text<textarea id="setup-guide-text" rows="9" placeholder="Hier den kopierten Guide einfügen …"></textarea></label>
        <label class="setup-block">Oder kurz beschreiben<textarea id="setup-description" rows="3" placeholder="z. B. Lightning Arrow Deadeye, Bogen, Crits, Leben + Evasion"></textarea></label>
        <label class="setup-block">Link zum Guide (optional, nur zum Merken)<input id="setup-link" placeholder="https://…"></label>
        <button class="button gold" data-setup="build" ${SETUP.laeuft ? 'disabled' : ''}>Mit KI auswerten</button> <span id="setup-message" class="small"></span>
      </details>
      <p class="quiet small">Guide-Bilder (Ausrüstung pro Akt, Gems) liest später der Reiter Kampagne per Screenshot ein.</p>`;
  },

  ausruestung() {
    const a = SETUP.st.ausruestung, lbl = S?.slot_label || {};
    const logger = S?.status?.logger;
    return L`<h2>Ausrüstung</h2>
      <ol class="setup-guide"><li>Im Spiel das Inventar öffnen (<kbd>I</kbd>).</li>
        <li>Mit der Maus über jedes getragene Teil und <kbd>Strg</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd> drücken, auch Flasks und Charms.</li>
        <li>Jedes Teil landet automatisch im richtigen Platz, ein hoher Piepton bestätigt es.</li></ol>
      <div class="setup-mode ${SETUP.st.modus ? 'on' : ''}"><span class="setup-dot"></span>Ausrüstungs-Modus ${SETUP.st.modus ? L('an: kopierte Items gehen direkt in die Ausrüstung') : L('aus')}
        <button class="button mini" data-setup="modus">${SETUP.st.modus ? L('ausschalten') : L('einschalten')}</button></div>
      ${logger === false ? L('<div class="warning small">Der Item-Logger läuft nicht, Strg+Alt+C kommt gerade nicht an.</div>') : ''}
      <div class="setup-slots">${SETUP_SLOTS.map(s => `<div class="setup-slot ${a[s] ? 'full' : ''}"><span class="quiet small">${esc(LS(lbl[s] || s))}</span>` +
        `<b>${a[s] ? esc(a[s]) : '–'}</b>${a[s] ? L`<button class="button mini" data-setup="leeren" data-slot="${s}" title="Platz leeren">×</button>` : ''}</div>`).join('')}</div>
      <p class="quiet small">Neue Charaktere tragen anfangs nur die Startwaffe, leere Plätze sind in Ordnung. Ringe gehen erst in Ring 1, dann in Ring 2,
      eine zweite Einhandwaffe in die Offhand. Später legst du Drops über die Beute an.</p>
      <button class="button gold" data-setup="bestaetigen" data-id="ausruestung" ${Object.keys(a).length ? '' : 'disabled'}>Alles erfasst</button>`;
  },

  charakterfenster() {
    const a = SETUP.st.abgleich || {}, ru = a.resi_ungekappt || {};
    const value = f => f === 'level' ? SETUP.st.charakter.level : ru[f] ?? a[f] ?? '';
    return L`<h2>Charakterfenster</h2><p class="setup-text">Öffne im Spiel das Charakterfenster (<kbd>C</kbd>) und trage die Werte ab.
      Schneller: Screenshot machen (<kbd>Druck</kbd> oder <kbd>Win</kbd>+<kbd>Umschalt</kbd>+<kbd>S</kbd>) und von der KI einlesen lassen.
      Aus dem Unterschied zur erfassten Ausrüstung berechnet die App deine Grund-Attribute und Resis, deshalb erst die Ausrüstung, dann das hier.</p>
      ${setupDone('ausruestung') ? '' : L('<div class="warning small">Die Ausrüstung ist noch nicht vollständig erfasst. Der Abgleich rechnet mit dem, was jetzt drin ist.</div>')}
      <button class="button small" data-setup="screenshot">Neuesten Screenshot einlesen</button> <span id="setup-shot" class="small"></span>
      <div class="setup-form setup-values">${SETUP_FIELDS.map(([f, t]) => `<label>${t}<input type="number" data-value="${f}" value="${esc(value(f))}"></label>`).join('')}</div>
      <p class="quiet small">Resistenzen ohne Obergrenze eintragen: Zeigt das Spiel einen zweiten Wert in Klammern, diesen nehmen.</p>
      <button class="button gold" data-setup="abgleich">Übernehmen</button> <span id="setup-message" class="small"></span>`;
  },

  quests() {
    const act = SETUP.st.charakter.akt;
    const byAct = {};
    for (const q of SETUP.st.quests) (byAct[q.akt] = byAct[q.akt] || []).push(q);
    return L`<h2>Quest-Belohnungen</h2><p class="setup-text">Belohnungen mit Resistenzen, Leben, Spirit oder Charm-Slots fließen in die Berechnung ein.
      Hake ab, was du schon hast. Bei einem neuen Charakter ist hier nichts zu tun.</p>
      ${act > 1 ? L`<button class="button small" data-setup="quests-bis" data-act="${act}">Alles vor Akt ${act > 6 ? L('Endgame') : act} abhaken</button>` : ''}
      <div class="setup-quests">${Object.entries(byAct).map(([a, qs]) => `<div><h4>${a >= 7 ? L('Endgame') : L('Akt ') + a}</h4>${qs.map(q => {
        const auto = q.id.startsWith('aufstieg');
        return `<label class="setup-quest" ${auto ? `title="${L('Wird aus den Aszendenz-Punkten im Passivbaum abgeleitet')}"` : ''}>` +
          `<input type="checkbox" data-quest="${esc(q.id)}" ${q.erledigt ? 'checked' : ''} ${auto ? 'disabled' : ''}>` +
          `<span>${esc(LS(q.name.split(' (')[0]))}<span class="quiet small"> · ${esc(LS(q.belohnung || ''))}</span></span></label>`;
      }).join('')}</div>`).join('')}</div>
      <button class="button gold" data-setup="bestaetigen" data-id="quests">Passt so</button>`;
  },

  baum: () => setupInfo('baum', L('Passivbaum'), L`<ol class="setup-guide">
      <li><b>Ist-Baum:</b> im Spiel den Passivbaum öffnen (<kbd>P</kbd>), so weit herauszoomen, dass deine Punkte zu sehen sind, Screenshot machen.</li>
      <li>Im Reiter Passivbaum „Ist“ wählen und „Screenshot einlesen“. Die App erkennt die verteilten Punkte (ca. 10 Sekunden).</li>
      <li><b>Ziel-Baum:</b> den Baum aus dem Guide genauso als Screenshot einlesen, gern auch pro Akt (Akt 1–6, Endbaum, eigene Varianten).</li></ol>
      <p class="quiet small">Die Aszendenz pflegst du dort per Klick. Danach zeigt die App bei jedem Level den nächsten Punkt laut Ziel.</p>`, 'tree'),
  skills: () => setupInfo('skills', L('Skills'), L`<ol class="setup-guide">
      <li>Im Reiter Skills oder oben rechts den <b>Gem-Modus</b> einschalten.</li>
      <li>Im Spiel das Skill-Fenster öffnen (<kbd>G</kbd>), einen Skill-Gem mit <kbd>Strg</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd> kopieren,
      danach seine Supports (die liegen dafür in der Tasche). Der nächste Skill-Gem beginnt eine neue Gruppe.</li></ol>
      <p class="quiet small">Damit zählen die Gem-Anforderungen bei den Attributen mit, und die KI bewertet +Level-Mods für deine echten Skills.</p>`, 'skills'),
  lager: () => setupInfo('lager', L('Lager'), L`<ol class="setup-guide">
      <li>Oben rechts den <b>Lager-Modus</b> einschalten.</li>
      <li>Im Lager jeden Stapel Währung, Runen, Essenzen usw. mit <kbd>Strg</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd> kopieren: Die Anzahl landet im Reiter Lager.</li></ol>
      <p class="quiet small">Die KI schlägt Crafts dann nur mit Währung vor, die du wirklich hast. Mengen kannst du dort auch per Klick ändern.</p>`, 'stash'),

  fertig() {
    const s = SETUP.st.schritte, missing = s.filter(x => x.pflicht && !x.erledigt);
    return L`<div class="setup-hero"><h1>${missing.length ? L('Fast fertig') : L('Alles bereit')}</h1>
      <p>${missing.length ? L`Es fehlt noch: <b>${missing.map(x => esc(LS(x.titel))).join(', ')}</b>. Ohne das sind Bewertungen ungenau. Über „Einrichtung“ oben links kommst du jederzeit zurück.`
        : L('Die App kennt jetzt deinen Charakter, deinen Build und deine Ausrüstung. Viel Spaß!')}</p></div>
      <ul class="setup-list setup-list-tight">${s.map(x => `<li>${setupMark(x.id)}<div><b>${esc(LS(x.titel))}</b> <span class="quiet small">${esc(LS(x.info || ''))}</span></div></li>`).join('')}</ul>
      <h3>Im Spiel</h3><div class="setup-cards">
        ${setupCard(L('<kbd>Strg</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd>'), L('Item kopieren: landet in der Beute (oder im Lager bzw. bei den Skills, wenn der Modus an ist).'))}
        ${setupCard(L('<kbd>F2</kbd>'), L('Overlay öffnen und schließen, solange das Spiel im Vordergrund ist.'))}
        ${setupCard(L('Charakter wechseln'), L('Oben links. Levelt oder stirbt ein anderer eingerichteter Charakter, wechselt die App von selbst.'))}
      </div>`;
  },
};

function setupInfo(id, title, content, tab) {
  const s = setupStep(id);
  return L`<h2>${title}</h2><p class="setup-text">${esc(LS(s?.warum || ''))}</p>${content}
    <div class="setup-ok ${s?.erledigt ? '' : 'empty'}">${s?.erledigt ? '✓ ' : ''}${esc(LS(s?.info || ''))}</div>
    <button class="button gold" data-setup="zum-tab" data-tab="${tab}">Jetzt im Reiter ${title} machen</button>
    ${s?.erledigt ? '' : L`<button class="button" data-setup="bestaetigen" data-id="${id}">Später</button>`}`;
}

function setupClassChoice() {
  const k = SETUP.klassen.find(x => x.name === $('#setup-class')?.value);
  const sel = $('#setup-asc');
  if (!sel) return;
  const value = sel.value || sel.dataset.value || '';
  sel.innerHTML = L('<option value="">noch keine</option>') + (k?.aszendenzen || []).map(a => `<option ${a === value ? 'selected' : ''}>${esc(a)}</option>`).join('');
  setupPortrait();
}
function setupPortrait() {
  const box = $('#setup-portrait');
  if (box) box.innerHTML = [$('#setup-class')?.value, $('#setup-asc')?.value].filter(Boolean)
    .map(n => `<figure>${iconImg([n + '|portrait'])}<figcaption>${esc(n)}</figcaption></figure>`).join('');
}

// ---------- Actions ----------
const setupMessage = (t, kind = 'error') => { const m = $('#setup-message'); if (m) m.innerHTML = t ? `<span class="${kind}">${t}</span>` : ''; };

$('#setup').addEventListener('change', async e => {
  if (e.target.id === 'setup-class') setupClassChoice();
  if (e.target.id === 'setup-asc') setupPortrait();
  const q = e.target.closest('[data-quest]');
  if (q) {
    try { await api('/api/character', { quests: { [q.dataset.quest]: q.checked } }); await loadSetup(); } catch (err) { alert(err.message); }
  }
});

$('#setup').addEventListener('click', async e => {
  const b = e.target.closest('[data-setup]');
  if (!b || b.disabled) return;
  const a = b.dataset.setup;
  const setField = async d => { SETUP.st = { ...SETUP.st, ...(await api('/api/einrichtung', d)) }; };
  try {
    if (a === 'gehe') return setupGo(+b.dataset.i);
    if (a === 'weiter') return setupGo(SETUP.schritt + 1);
    if (a === 'zurueck') return setupGo(SETUP.schritt - 1);
    if (a === 'spaeter') return closeSetup(true);
    if (a === 'ende') return closeSetup(SETUP.st.schritte.some(x => x.pflicht && !x.erledigt));
    if (a === 'zum-tab') { await closeSetup(false); showTab(b.dataset.tab); return; }
    if (a === 'charakter') {
      const d = { aktion: 'charakter', neu: SETUP.neu, name: $('#setup-name').value.trim(), klasse: $('#setup-class').value,
        aszendenz: $('#setup-asc').value, level: +$('#setup-level').value || 1, akt: +$('#setup-act').value || 1,
        handel: $('input[name="setup-trade"]:checked')?.value !== '0', hardcore: $('#setup-hc').checked };
      if (!d.name) return setupMessage(L('Bitte den Namen eintragen.'));
      b.disabled = true;
      await setField(d);
      if (SETUP.neu) { sessionStorage.setItem('ein-schritt', '2'); location.reload(); return; } // the new profile is active now
      return setupGo(SETUP.schritt + 1);
    }
    if (a === 'build') {
      const d = { aktion: 'build', guide: $('#setup-guide-text').value, beschreibung: $('#setup-description').value, link: $('#setup-link').value };
      if (d.guide.trim().length < 200 && d.beschreibung.trim().length < 15) return setupMessage(L('Bitte den Guide einfügen oder den Build kurz beschreiben.'));
      SETUP.laeuft = true; b.disabled = true;
      setupMessage(L('Die KI liest den Guide, meist 30 bis 90 Sekunden …'), 'thinking');
      try { await setField(d); } finally { SETUP.laeuft = false; }
      return renderSetup();
    }
    if (a === 'modus') { await setField({ aktion: 'modus', an: !SETUP.st.modus }); return renderSetup(); }
    if (a === 'leeren') { await setField({ aktion: 'slot_leeren', slot: b.dataset.slot }); return renderSetup(); }
    if (a === 'bestaetigen') { await setField({ aktion: 'bestaetigen', id: b.dataset.id }); return setupGo(SETUP.schritt + 1); }
    if (a === 'quests-bis') { await setField({ aktion: 'quests_bis', akt: +b.dataset.act }); return renderSetup(); }
    if (a === 'screenshot') {
      b.disabled = true; $('#setup-shot').innerHTML = L('<span class="thinking">Die KI liest den Screenshot …</span>');
      try {
        const r = await api('/api/ai/screenshot', {});
        const w = r.werte, ru = w.resi_ungekappt || w.resi || {};
        if (w.ist_charakterfenster === false) { $('#setup-shot').innerHTML = L('<span class="warning">Der neueste Screenshot ist laut KI kein Charakterfenster.</span>'); return; }
        for (const [f, v] of Object.entries({ level: w.level, str: w.str, dex: w.dex, int: w.int, leben: w.leben, es: w.es, mana: w.mana, spirit: w.spirit, ...ru })) {
          const inp = $(`#setup-content input[data-value="${f}"]`);
          if (inp && v != null) inp.value = v;
        }
        SETUP.quelle = r.quelle;
        $('#setup-shot').innerHTML = L('<span class="good">Eingelesen. Bitte kurz prüfen, dann „Übernehmen“.</span>');
      } finally { b.disabled = false; }
      return;
    }
    if (a === 'abgleich') {
      const w = f => { const v = $(`#setup-content input[data-value="${f}"]`).value; return v === '' ? null : +v; };
      const d = { level: w('level'), akt: SETUP.st.charakter.akt, akt_ort: SETUP.st.charakter.akt, str: w('str'), dex: w('dex'), int: w('int'),
        leben: w('leben'), es: w('es'), mana: w('mana'), spirit: w('spirit'),
        resi_ungekappt: Object.fromEntries(['fire', 'cold', 'lightning', 'chaos'].map(f => [f, w(f) || 0])),
        bild_uebernehmen: !!SETUP.quelle, quelle: SETUP.quelle };
      if ([d.str, d.dex, d.int].some(x => x == null)) return setupMessage(L('Stärke, Geschick und Intelligenz werden gebraucht.'));
      b.disabled = true;
      await api('/api/sync', d);
      SETUP.quelle = null;
      await loadSetup();
      return setupGo(SETUP.schritt + 1);
    }
  } catch (err) { setupMessage(esc(err.message)); b.disabled = false; if (!$('#setup-message')) alert(err.message); }
});

// Gear step: update the slots live while items are copied in the game
setInterval(async () => {
  if ($('#setup').hidden || SETUP_STEPS[SETUP.schritt] !== 'ausruestung' || SETUP.neu) return;
  try {
    const old = JSON.stringify(SETUP.st.ausruestung) + SETUP.st.modus;
    await loadSetup();
    if (JSON.stringify(SETUP.st.ausruestung) + SETUP.st.modus !== old) renderSetup();
  } catch { /* next round */ }
}, 1500);
