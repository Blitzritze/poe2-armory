'use strict';
// Einrichtung (erster Start oder neuer Charakter) und Charakterauswahl in der Kopfleiste.
// Pflicht: Charakter, Build, Ausrüstung, Charakterfenster. Empfohlen: Quests, Passivbaum, Skills, Lager.

const EIN = { st: null, klassen: [], schritt: 0, neu: false, profilStart: null, profilListe: '', autoGezeigt: false, laeuft: false };
const EIN_SCHRITTE = ['willkommen', 'charakter', 'build', 'ausruestung', 'charakterfenster', 'quests', 'baum', 'skills', 'lager', 'fertig'];
const EIN_TITEL = { willkommen: L('Übersicht'), charakter: L('Charakter'), build: L('Build'), ausruestung: L('Ausrüstung'), charakterfenster: L('Charakterfenster'),
  quests: L('Quest-Belohnungen'), baum: L('Passivbaum'), skills: L('Skills'), lager: L('Lager'), fertig: L('Fertig') };
const EIN_DAUER = { charakter: L('1 Minute'), build: L('2 Minuten, dazu ca. 1 Minute KI'), ausruestung: L('2 Minuten'), charakterfenster: L('1 Minute') };
const EIN_SLOTS = ['weapon', 'offhand', 'helmet', 'body', 'gloves', 'boots', 'belt', 'amulet', 'ring1', 'ring2', 'flask1', 'flask2', 'charm1', 'charm2', 'charm3'];
const EIN_FELDER = [['level', L('Level')], ['str', L('Stärke')], ['dex', L('Geschick')], ['int', L('Intelligenz')], ['leben', L('Leben')], ['es', 'Energy Shield'],
  ['mana', 'Mana'], ['spirit', 'Spirit'], ['fire', L('Feuer-Resi')], ['cold', L('Kälte-Resi')], ['lightning', L('Blitz-Resi')], ['chaos', L('Chaos-Resi')]];

const EIN_SP = { zauber: L('Zauber'), angriffe: L('Angriffe'), minions: L('Minions'), totems: L('Totems'), crit: L('Crits'), physisch: L('Physisch'), feuer: L('Feuer'),
  kaelte: L('Kälte'), blitz: L('Blitz'), chaos: L('Chaos'), ailments: L('Ailments'), dot: L('Schaden über Zeit'), flueche: L('Flüche') };
const einSchritt = id => EIN.st?.schritte.find(s => s.id === id);
const einErledigt = id => !EIN.neu && !!einSchritt(id)?.erledigt;
const einMarke = id => {
  const s = einSchritt(id);
  if (!s || EIN.neu) return '<span class="ein-m">○</span>';
  return s.erledigt ? '<span class="ein-m ok">✓</span>' : s.pflicht ? '<span class="ein-m pflicht">●</span>' : '<span class="ein-m">○</span>';
};

// ---------- Kopfleiste: Charakterauswahl, Einrichtungs-Knopf, Profilwechsel erkennen ----------
window.einrichtungState = j => {
  if (EIN.profilStart && j.profil !== EIN.profilStart) { location.reload(); return; } // anderes Profil (hier, im Overlay oder per Spiel-Log)
  EIN.profilStart = EIN.profilStart || j.profil;
  const liste = JSON.stringify(j.profile);
  if (liste !== EIN.profilListe) {
    EIN.profilListe = liste;
    $('#profil').innerHTML = j.profile.map(p => `<option value="${esc(p.ordner)}" ${p.aktiv ? 'selected' : ''}>${esc(p.name)}` +
      `${p.level ? L(' · Level ') + esc(p.level) : ''}</option>`).join('') + L('<option value="__neu">＋ Neuer Charakter …</option>');
  }
  const e = j.einrichtung || {};
  const k = $('#einrichtung-knopf');
  k.hidden = !(e.gesamt && e.erledigt < e.gesamt);
  k.textContent = L`Einrichtung ${e.erledigt}/${e.gesamt}`;
  k.classList.toggle('gold', !!e.offen);
  if (!EIN.autoGezeigt) {
    EIN.autoGezeigt = true;
    const gemerkt = sessionStorage.getItem('ein-schritt') ?? window.EIN_START ?? null;
    if (gemerkt !== null) { sessionStorage.removeItem('ein-schritt'); einOeffnen(+gemerkt); }
    else if (e.offen && !e.spaeter) einOeffnen(0);
  }
};

$('#profil').addEventListener('change', async e => {
  const v = e.target.value;
  if (v === '__neu') { e.target.value = EIN.profilStart; einOeffnen(0, true); return; }
  try { await api('/api/profile', { aktion: 'wechseln', ordner: v }); location.reload(); }
  catch (err) { alert(err.message); e.target.value = EIN.profilStart; }
});
$('#einrichtung-knopf').addEventListener('click', async () => {
  await einLaden();
  const offen = EIN_SCHRITTE.findIndex(id => einSchritt(id) && !einSchritt(id).erledigt);
  einOeffnen(offen > 0 ? offen : 0);
});

// ---------- Öffnen, Schließen, Navigation ----------
async function einLaden() {
  const j = await api('/api/einrichtung');
  EIN.st = j;
  if (j.klassen?.length) EIN.klassen = j.klassen;
}
async function einOeffnen(schritt = 0, neu = false) {
  EIN.neu = neu;
  try { await einLaden(); } catch (e) { alert(e.message); return; }
  if (EIN.st.neu) EIN.neu = false; // leeres Profil (erste Nutzung): direkt dieses ausfüllen
  $('#einrichtung').hidden = false;
  document.body.classList.add('ein-offen');
  einGehe(schritt);
}
async function einSchliessen(spaeter) {
  if (EIN.st?.modus) await api('/api/einrichtung', { aktion: 'modus', an: false }).catch(() => {});
  if (spaeter && !EIN.neu) await api('/api/einrichtung', { aktion: 'spaeter', wert: true }).catch(() => {});
  $('#einrichtung').hidden = true;
  document.body.classList.remove('ein-offen');
  EIN.neu = false;
  poll(true);
}
async function einGehe(i) {
  const vorher = EIN_SCHRITTE[EIN.schritt];
  EIN.schritt = Math.max(0, Math.min(EIN_SCHRITTE.length - 1, i));
  const id = EIN_SCHRITTE[EIN.schritt];
  // Ausrüstungs-Modus nur auf seinem Schritt: kopierte Items landen dann direkt in der Ausrüstung
  const soll = id === 'ausruestung' && !EIN.neu;
  if (soll !== !!EIN.st?.modus && (soll || vorher === 'ausruestung')) {
    try { EIN.st = { ...EIN.st, ...(await api('/api/einrichtung', { aktion: 'modus', an: soll })) }; } catch (e) { /* weiter */ }
  }
  einRender();
  $('#ein-inhalt').scrollTop = 0;
}

function einRender() {
  const id = EIN_SCHRITTE[EIN.schritt];
  $('#ein-nav').innerHTML = `<div class="ein-nav-kopf">${EIN.neu ? L('Neuer Charakter') : L('Einrichtung')}</div>` +
    EIN_SCHRITTE.map((s, i) => {
      const gesperrt = EIN.neu && i > 1;
      const pf = einSchritt(s)?.pflicht;
      return `<button class="ein-nav-p ${i === EIN.schritt ? 'aktiv' : ''}" data-ein="gehe" data-i="${i}" ${gesperrt ? 'disabled' : ''}>` +
        `${s === 'willkommen' || s === 'fertig' ? '<span class="ein-m">◆</span>' : einMarke(s)}<span>${EIN_TITEL[s]}</span>` +
        `${pf ? L('<span class="ein-pf">Pflicht</span>') : ''}</button>`;
    }).join('') + L`<div class="ein-nav-legende leise klein">● Pflicht offen · ✓ erledigt · ○ empfohlen</div>`;
  $('#ein-inhalt').innerHTML = EIN_SEITEN[id]();
  const letzte = EIN.schritt === EIN_SCHRITTE.length - 1;
  $('#ein-fuss').innerHTML = `<button class="knopf klein" data-ein="spaeter">${EIN.neu ? L('Abbrechen') : L('Später weitermachen')}</button><span class="ein-luecke"></span>` +
    (EIN.schritt > 0 ? L('<button class="knopf" data-ein="zurueck">Zurück</button>') : '') +
    (letzte ? L('<button class="knopf gold" data-ein="ende">Los geht’s</button>')
      : `<button class="knopf ${id === 'willkommen' ? 'gold' : ''}" data-ein="weiter" ${EIN.neu && EIN.schritt >= 1 ? `disabled title="${L('Erst den Charakter anlegen')}"` : ''}>` +
        `${id === 'willkommen' ? L('Los geht’s') : einSchritt(id) && !einSchritt(id).erledigt ? L('Überspringen') : L('Weiter')}</button>`);
  if (id === 'charakter') einKlasseWahl();
}

// ---------- Seiten ----------
const einKarte = (titel, text) => `<div class="ein-karte"><b>${titel}</b><span>${text}</span></div>`;
const EIN_SEITEN = {
  willkommen() {
    const s = EIN.st.schritte;
    const pflicht = s.filter(x => x.pflicht), empf = s.filter(x => !x.pflicht);
    const zeile = x => `<li>${einMarke(x.id)}<div><b>${esc(LS(x.titel))}</b>${EIN_DAUER[x.id] ? ` <span class="leise klein">· ${EIN_DAUER[x.id]}</span>` : ''}` +
      `<div class="leise klein">${esc(LS(x.warum))}</div></div></li>`;
    return L`${EIN.neu ? '' : `<div class="ein-sprache">${sprachWahlHtml()}</div>`}<div class="ein-hero"><h1>${EIN.neu ? L('Neuen Charakter einrichten') : L('Willkommen bei PoE 2 Armory')}</h1>
      <p>Dein Begleiter für Path of Exile 2: Die App bewertet jeden Drop für deinen Build, rechnet Resistenzen und Anforderungen
      und berät dich mit einer KI. Damit das stimmt, braucht sie ein paar Angaben. Die Pflichtpunkte dauern zusammen etwa 5 Minuten.</p></div>
      <div class="ein-zwei">
        <div><h3>Das macht die App</h3><div class="ein-karten">
          ${einKarte(L('Beute bewerten'), L('Item im Spiel mit <kbd>Strg</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd> kopieren: sofortiger Vergleich mit deiner Ausrüstung, die KI urteilt Anlegen, Craften, Aufheben oder Weg.'))}
          ${einKarte(L('Overlay über dem Spiel'), L('<kbd>F2</kbd> öffnet alles direkt im Spiel. Meldungen bei Level-up, Aktwechsel, Tod und Waystones.'))}
          ${einKarte(L('Kampagne'), L('Quest-Belohnungen pro Akt, Quest-Tracker über dem Spiel, Such-Strings für Händler, Ziele.'))}
          ${einKarte(L('Passivbaum'), L('Ist- und Ziel-Baum per Screenshot, nächster Punkt laut Guide, Ziele pro Akt.'))}
          ${einKarte(L('Skills'), L('Gems und Supports wie im Skill-Fenster, wirksame Gem-Level, Attribut-Anforderungen.'))}
          ${einKarte(L('Endgame'), L('Checkliste vor den Maps, Map-Tracker aus dem Spiel-Log, Waystone-Check für deinen Build.'))}
        </div></div>
        <div><h3>Das brauche ich von dir</h3><ul class="ein-liste">${pflicht.map(zeile).join('')}</ul>
          <h3>Empfohlen, geht auch später</h3><ul class="ein-liste">${empf.map(zeile).join('')}</ul></div>
      </div>`;
  },

  charakter() {
    const c = EIN.neu ? { name: '', klasse: '', aszendenz: '', level: 1, akt: 1, handel: true, hardcore: false } : EIN.st.charakter;
    return L`<h2>Charakter</h2><p class="ein-text">Lege im Spiel den Charakter an und trage ihn hier ein. Der Name muss genau stimmen
      (auch Groß- und Kleinschreibung): Daran erkennt die App im Spiel-Log Level-ups und Tode und wechselt automatisch zum richtigen Profil.</p>
      <div id="ein-portraet" class="ein-portraet"></div>
      <div class="ein-form">
        <label>Name im Spiel<input id="ein-name" value="${esc(c.name)}" maxlength="40" autocomplete="off" spellcheck="false"></label>
        <label>Klasse<select id="ein-klasse">${EIN.klassen.map(k => `<option ${k.name === c.klasse ? 'selected' : ''}>${esc(k.name)}</option>`).join('')}</select></label>
        <label>Aszendenz<select id="ein-asz" data-wert="${esc(c.aszendenz)}"></select></label>
        <label>Level<input id="ein-level" type="number" min="1" max="100" value="${c.level}"></label>
        <label>Akt<select id="ein-akt">${[1, 2, 3, 4, 5, 6, 7].map(a => `<option value="${a}" ${a === c.akt ? 'selected' : ''}>${a === 7 ? L('Endgame') : L('Akt ') + a}</option>`).join('')}</select></label>
        <div class="ein-modi"><span>Spielmodus</span>
          <label><input type="radio" name="ein-handel" value="1" ${c.handel ? 'checked' : ''}> Handel</label>
          <label><input type="radio" name="ein-handel" value="0" ${c.handel ? '' : 'checked'}> SSF</label>
          <label><input type="checkbox" id="ein-hc" ${c.hardcore ? 'checked' : ''}> Hardcore</label></div>
      </div>
      <p class="leise klein">Spielmodus: Bei SSF schlägt die KI keinen Handel vor, bei Hardcore hat Verteidigung Vorrang.
      ${EIN.neu ? L('Allgemeines Wissen (Crafting-Regeln, Mechaniken, Patch-Stand) übernimmt das neue Profil vom aktuellen.') : ''}</p>
      <button class="knopf gold" data-ein="charakter">${EIN.neu ? L('Charakter anlegen') : L('Speichern')}</button> <span id="ein-meldung" class="klein"></span>`;
  },

  build() {
    const b = EIN.st.build;
    const fertig = b ? L`<div class="ein-ok"><b>Eingerichtet: ${esc(b.name)}</b>
        ${(b.schwerpunkte || []).map(x => `<span class="ein-chip">${esc(EIN_SP[x] || x)}</span>`).join('')}
        ${(b.waffen || []).length ? L`<div class="leise klein">Waffen: ${b.waffen.map(esc).join(', ')}</div>` : ''}
        ${b.unsicher?.length ? L`<div class="leise klein" style="margin-top:6px">Das konnte die KI aus deinen Angaben nicht sicher ablesen:</div>
          <ul class="ein-unsicher">${b.unsicher.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}</div>
        ${EIN.st.build_text ? L`<details class="ein-details"><summary>Was die KI sich über den Build merkt</summary><div class="md">${md(EIN.st.build_text)}</div></details>` : ''}` : '';
    return L`<h2>Build</h2><p class="ein-text">Füge den Text deines Build-Guides ein, zum Beispiel von mobalytics oder maxroll: auf der Seite
      <kbd>Strg</kbd>+<kbd>A</kbd>, dann <kbd>Strg</kbd>+<kbd>C</kbd>. Ohne Guide reichen auch ein paar Sätze, was du spielst.
      Die KI fasst daraus zusammen, welche Mods zählen, welche Waffen passen und was nutzlos ist.</p>${S?.ki?.fehlt ? L`<div class="hinweis">Noch keine KI verbunden: ${esc(LS(S.ki.fehlt))} Im Berater unter „KI“ kannst du einen Anbieter wählen, auch einen kostenlosen lokalen.</div>` : ''}${fertig}
      <details class="ein-details" ${b ? '' : 'open'}><summary>${b ? L('Neu auswerten (z. B. anderer Guide)') : L('Guide eingeben')}</summary>
        <label class="ein-block">Guide-Text<textarea id="ein-guide" rows="9" placeholder="Hier den kopierten Guide einfügen …"></textarea></label>
        <label class="ein-block">Oder kurz beschreiben<textarea id="ein-beschreibung" rows="3" placeholder="z. B. Lightning Arrow Deadeye, Bogen, Crits, Leben + Evasion"></textarea></label>
        <label class="ein-block">Link zum Guide (optional, nur zum Merken)<input id="ein-link" placeholder="https://…"></label>
        <button class="knopf gold" data-ein="build" ${EIN.laeuft ? 'disabled' : ''}>Mit KI auswerten</button> <span id="ein-meldung" class="klein"></span>
      </details>
      <p class="leise klein">Guide-Bilder (Ausrüstung pro Akt, Gems) liest später der Reiter Kampagne per Screenshot ein.</p>`;
  },

  ausruestung() {
    const a = EIN.st.ausruestung, lbl = S?.slot_label || {};
    const logger = S?.status?.logger;
    return L`<h2>Ausrüstung</h2>
      <ol class="ein-anleitung"><li>Im Spiel das Inventar öffnen (<kbd>I</kbd>).</li>
        <li>Mit der Maus über jedes getragene Teil und <kbd>Strg</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd> drücken, auch Flasks und Charms.</li>
        <li>Jedes Teil landet automatisch im richtigen Platz, ein hoher Piepton bestätigt es.</li></ol>
      <div class="ein-modus ${EIN.st.modus ? 'an' : ''}"><span class="ein-punkt"></span>Ausrüstungs-Modus ${EIN.st.modus ? L('an: kopierte Items gehen direkt in die Ausrüstung') : L('aus')}
        <button class="knopf mini" data-ein="modus">${EIN.st.modus ? L('ausschalten') : L('einschalten')}</button></div>
      ${logger === false ? L('<div class="warnung klein">Der Item-Logger läuft nicht, Strg+Alt+C kommt gerade nicht an.</div>') : ''}
      <div class="ein-slots">${EIN_SLOTS.map(s => `<div class="ein-slot ${a[s] ? 'voll' : ''}"><span class="leise klein">${esc(LS(lbl[s] || s))}</span>` +
        `<b>${a[s] ? esc(a[s]) : '–'}</b>${a[s] ? L`<button class="knopf mini" data-ein="leeren" data-slot="${s}" title="Platz leeren">×</button>` : ''}</div>`).join('')}</div>
      <p class="leise klein">Neue Charaktere tragen anfangs nur die Startwaffe, leere Plätze sind in Ordnung. Ringe gehen erst in Ring 1, dann in Ring 2,
      eine zweite Einhandwaffe in die Offhand. Später legst du Drops über die Beute an.</p>
      <button class="knopf gold" data-ein="bestaetigen" data-id="ausruestung" ${Object.keys(a).length ? '' : 'disabled'}>Alles erfasst</button>`;
  },

  charakterfenster() {
    const a = EIN.st.abgleich || {}, ru = a.resi_ungekappt || {};
    const wert = f => f === 'level' ? EIN.st.charakter.level : ru[f] ?? a[f] ?? '';
    return L`<h2>Charakterfenster</h2><p class="ein-text">Öffne im Spiel das Charakterfenster (<kbd>C</kbd>) und trage die Werte ab.
      Schneller: Screenshot machen (<kbd>Druck</kbd> oder <kbd>Win</kbd>+<kbd>Umschalt</kbd>+<kbd>S</kbd>) und von der KI einlesen lassen.
      Aus dem Unterschied zur erfassten Ausrüstung berechnet die App deine Grund-Attribute und Resis, deshalb erst die Ausrüstung, dann das hier.</p>
      ${einErledigt('ausruestung') ? '' : L('<div class="warnung klein">Die Ausrüstung ist noch nicht vollständig erfasst. Der Abgleich rechnet mit dem, was jetzt drin ist.</div>')}
      <button class="knopf klein" data-ein="screenshot">Neuesten Screenshot einlesen</button> <span id="ein-shot" class="klein"></span>
      <div class="ein-form ein-werte">${EIN_FELDER.map(([f, t]) => `<label>${t}<input type="number" data-wert="${f}" value="${esc(wert(f))}"></label>`).join('')}</div>
      <p class="leise klein">Resistenzen ohne Obergrenze eintragen: Zeigt das Spiel einen zweiten Wert in Klammern, diesen nehmen.</p>
      <button class="knopf gold" data-ein="abgleich">Übernehmen</button> <span id="ein-meldung" class="klein"></span>`;
  },

  quests() {
    const akt = EIN.st.charakter.akt;
    const nachAkt = {};
    for (const q of EIN.st.quests) (nachAkt[q.akt] = nachAkt[q.akt] || []).push(q);
    return L`<h2>Quest-Belohnungen</h2><p class="ein-text">Belohnungen mit Resistenzen, Leben, Spirit oder Charm-Slots fließen in die Berechnung ein.
      Hake ab, was du schon hast. Bei einem neuen Charakter ist hier nichts zu tun.</p>
      ${akt > 1 ? L`<button class="knopf klein" data-ein="quests-bis" data-akt="${akt}">Alles vor Akt ${akt > 6 ? L('Endgame') : akt} abhaken</button>` : ''}
      <div class="ein-quests">${Object.entries(nachAkt).map(([a, qs]) => `<div><h4>${a >= 7 ? L('Endgame') : L('Akt ') + a}</h4>${qs.map(q => {
        const auto = q.id.startsWith('aufstieg');
        return `<label class="ein-quest" ${auto ? `title="${L('Wird aus den Aszendenz-Punkten im Passivbaum abgeleitet')}"` : ''}>` +
          `<input type="checkbox" data-quest="${esc(q.id)}" ${q.erledigt ? 'checked' : ''} ${auto ? 'disabled' : ''}>` +
          `<span>${esc(LS(q.name.split(' (')[0]))}<span class="leise klein"> · ${esc(LS(q.belohnung || ''))}</span></span></label>`;
      }).join('')}</div>`).join('')}</div>
      <button class="knopf gold" data-ein="bestaetigen" data-id="quests">Passt so</button>`;
  },

  baum: () => einInfo('baum', L('Passivbaum'), L`<ol class="ein-anleitung">
      <li><b>Ist-Baum:</b> im Spiel den Passivbaum öffnen (<kbd>P</kbd>), so weit herauszoomen, dass deine Punkte zu sehen sind, Screenshot machen.</li>
      <li>Im Reiter Passivbaum „Ist“ wählen und „Screenshot einlesen“. Die App erkennt die verteilten Punkte (ca. 10 Sekunden).</li>
      <li><b>Ziel-Baum:</b> den Baum aus dem Guide genauso als Screenshot einlesen, gern auch pro Akt (Akt 1–6, Endbaum, eigene Varianten).</li></ol>
      <p class="leise klein">Die Aszendenz pflegst du dort per Klick. Danach zeigt die App bei jedem Level den nächsten Punkt laut Ziel.</p>`, 'baum'),
  skills: () => einInfo('skills', L('Skills'), L`<ol class="ein-anleitung">
      <li>Im Reiter Skills oder oben rechts den <b>Gem-Modus</b> einschalten.</li>
      <li>Im Spiel das Skill-Fenster öffnen (<kbd>G</kbd>), einen Skill-Gem mit <kbd>Strg</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd> kopieren,
      danach seine Supports (die liegen dafür in der Tasche). Der nächste Skill-Gem beginnt eine neue Gruppe.</li></ol>
      <p class="leise klein">Damit zählen die Gem-Anforderungen bei den Attributen mit, und die KI bewertet +Level-Mods für deine echten Skills.</p>`, 'skills'),
  lager: () => einInfo('lager', L('Lager'), L`<ol class="ein-anleitung">
      <li>Oben rechts den <b>Lager-Modus</b> einschalten.</li>
      <li>Im Lager jeden Stapel Währung, Runen, Essenzen usw. mit <kbd>Strg</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd> kopieren: Die Anzahl landet im Reiter Lager.</li></ol>
      <p class="leise klein">Die KI schlägt Crafts dann nur mit Währung vor, die du wirklich hast. Mengen kannst du dort auch per Klick ändern.</p>`, 'lager'),

  fertig() {
    const s = EIN.st.schritte, fehlt = s.filter(x => x.pflicht && !x.erledigt);
    return L`<div class="ein-hero"><h1>${fehlt.length ? L('Fast fertig') : L('Alles bereit')}</h1>
      <p>${fehlt.length ? L`Es fehlt noch: <b>${fehlt.map(x => esc(LS(x.titel))).join(', ')}</b>. Ohne das sind Bewertungen ungenau. Über „Einrichtung“ oben links kommst du jederzeit zurück.`
        : L('Die App kennt jetzt deinen Charakter, deinen Build und deine Ausrüstung. Viel Spaß!')}</p></div>
      <ul class="ein-liste ein-liste-eng">${s.map(x => `<li>${einMarke(x.id)}<div><b>${esc(LS(x.titel))}</b> <span class="leise klein">${esc(LS(x.info || ''))}</span></div></li>`).join('')}</ul>
      <h3>Im Spiel</h3><div class="ein-karten">
        ${einKarte(L('<kbd>Strg</kbd>+<kbd>Alt</kbd>+<kbd>C</kbd>'), L('Item kopieren: landet in der Beute (oder im Lager bzw. bei den Skills, wenn der Modus an ist).'))}
        ${einKarte(L('<kbd>F2</kbd>'), L('Overlay öffnen und schließen, solange das Spiel im Vordergrund ist.'))}
        ${einKarte(L('Charakter wechseln'), L('Oben links. Levelt oder stirbt ein anderer eingerichteter Charakter, wechselt die App von selbst.'))}
      </div>`;
  },
};

function einInfo(id, titel, inhalt, tab) {
  const s = einSchritt(id);
  return L`<h2>${titel}</h2><p class="ein-text">${esc(LS(s?.warum || ''))}</p>${inhalt}
    <div class="ein-ok ${s?.erledigt ? '' : 'leer'}">${s?.erledigt ? '✓ ' : ''}${esc(LS(s?.info || ''))}</div>
    <button class="knopf gold" data-ein="zum-tab" data-tab="${tab}">Jetzt im Reiter ${titel} machen</button>
    ${s?.erledigt ? '' : L`<button class="knopf" data-ein="bestaetigen" data-id="${id}">Später</button>`}`;
}

function einKlasseWahl() {
  const k = EIN.klassen.find(x => x.name === $('#ein-klasse')?.value);
  const sel = $('#ein-asz');
  if (!sel) return;
  const wert = sel.value || sel.dataset.wert || '';
  sel.innerHTML = L('<option value="">noch keine</option>') + (k?.aszendenzen || []).map(a => `<option ${a === wert ? 'selected' : ''}>${esc(a)}</option>`).join('');
  einPortraet();
}
function einPortraet() {
  const box = $('#ein-portraet');
  if (box) box.innerHTML = [$('#ein-klasse')?.value, $('#ein-asz')?.value].filter(Boolean)
    .map(n => `<figure>${iconImg([n + '|portrait'])}<figcaption>${esc(n)}</figcaption></figure>`).join('');
}

// ---------- Aktionen ----------
const einMeldung = (t, art = 'fehler') => { const m = $('#ein-meldung'); if (m) m.innerHTML = t ? `<span class="${art}">${t}</span>` : ''; };

$('#einrichtung').addEventListener('change', async e => {
  if (e.target.id === 'ein-klasse') einKlasseWahl();
  if (e.target.id === 'ein-asz') einPortraet();
  const q = e.target.closest('[data-quest]');
  if (q) {
    try { await api('/api/character', { quests: { [q.dataset.quest]: q.checked } }); await einLaden(); } catch (err) { alert(err.message); }
  }
});

$('#einrichtung').addEventListener('click', async e => {
  const b = e.target.closest('[data-ein]');
  if (!b || b.disabled) return;
  const a = b.dataset.ein;
  const setze = async d => { EIN.st = { ...EIN.st, ...(await api('/api/einrichtung', d)) }; };
  try {
    if (a === 'gehe') return einGehe(+b.dataset.i);
    if (a === 'weiter') return einGehe(EIN.schritt + 1);
    if (a === 'zurueck') return einGehe(EIN.schritt - 1);
    if (a === 'spaeter') return einSchliessen(true);
    if (a === 'ende') return einSchliessen(EIN.st.schritte.some(x => x.pflicht && !x.erledigt));
    if (a === 'zum-tab') { await einSchliessen(false); zeigeTab(b.dataset.tab); return; }
    if (a === 'charakter') {
      const d = { aktion: 'charakter', neu: EIN.neu, name: $('#ein-name').value.trim(), klasse: $('#ein-klasse').value,
        aszendenz: $('#ein-asz').value, level: +$('#ein-level').value || 1, akt: +$('#ein-akt').value || 1,
        handel: $('input[name="ein-handel"]:checked')?.value !== '0', hardcore: $('#ein-hc').checked };
      if (!d.name) return einMeldung(L('Bitte den Namen eintragen.'));
      b.disabled = true;
      await setze(d);
      if (EIN.neu) { sessionStorage.setItem('ein-schritt', '2'); location.reload(); return; } // neues Profil ist jetzt aktiv
      return einGehe(EIN.schritt + 1);
    }
    if (a === 'build') {
      const d = { aktion: 'build', guide: $('#ein-guide').value, beschreibung: $('#ein-beschreibung').value, link: $('#ein-link').value };
      if (d.guide.trim().length < 200 && d.beschreibung.trim().length < 15) return einMeldung(L('Bitte den Guide einfügen oder den Build kurz beschreiben.'));
      EIN.laeuft = true; b.disabled = true;
      einMeldung(L('Die KI liest den Guide, meist 30 bis 90 Sekunden …'), 'denkt');
      try { await setze(d); } finally { EIN.laeuft = false; }
      return einRender();
    }
    if (a === 'modus') { await setze({ aktion: 'modus', an: !EIN.st.modus }); return einRender(); }
    if (a === 'leeren') { await setze({ aktion: 'slot_leeren', slot: b.dataset.slot }); return einRender(); }
    if (a === 'bestaetigen') { await setze({ aktion: 'bestaetigen', id: b.dataset.id }); return einGehe(EIN.schritt + 1); }
    if (a === 'quests-bis') { await setze({ aktion: 'quests_bis', akt: +b.dataset.akt }); return einRender(); }
    if (a === 'screenshot') {
      b.disabled = true; $('#ein-shot').innerHTML = L('<span class="denkt">Die KI liest den Screenshot …</span>');
      try {
        const r = await api('/api/ai/screenshot', {});
        const w = r.werte, ru = w.resi_ungekappt || w.resi || {};
        if (w.ist_charakterfenster === false) { $('#ein-shot').innerHTML = L('<span class="warnung">Der neueste Screenshot ist laut KI kein Charakterfenster.</span>'); return; }
        for (const [f, v] of Object.entries({ level: w.level, str: w.str, dex: w.dex, int: w.int, leben: w.leben, es: w.es, mana: w.mana, spirit: w.spirit, ...ru })) {
          const inp = $(`#ein-inhalt input[data-wert="${f}"]`);
          if (inp && v != null) inp.value = v;
        }
        EIN.quelle = r.quelle;
        $('#ein-shot').innerHTML = L('<span class="gut">Eingelesen. Bitte kurz prüfen, dann „Übernehmen“.</span>');
      } finally { b.disabled = false; }
      return;
    }
    if (a === 'abgleich') {
      const w = f => { const v = $(`#ein-inhalt input[data-wert="${f}"]`).value; return v === '' ? null : +v; };
      const d = { level: w('level'), akt: EIN.st.charakter.akt, akt_ort: EIN.st.charakter.akt, str: w('str'), dex: w('dex'), int: w('int'),
        leben: w('leben'), es: w('es'), mana: w('mana'), spirit: w('spirit'),
        resi_ungekappt: Object.fromEntries(['fire', 'cold', 'lightning', 'chaos'].map(f => [f, w(f) || 0])),
        bild_uebernehmen: !!EIN.quelle, quelle: EIN.quelle };
      if ([d.str, d.dex, d.int].some(x => x == null)) return einMeldung(L('Stärke, Geschick und Intelligenz werden gebraucht.'));
      b.disabled = true;
      await api('/api/sync', d);
      EIN.quelle = null;
      await einLaden();
      return einGehe(EIN.schritt + 1);
    }
  } catch (err) { einMeldung(esc(err.message)); b.disabled = false; if (!$('#ein-meldung')) alert(err.message); }
});

// Ausrüstungs-Schritt: Plätze live nachziehen, während im Spiel kopiert wird
setInterval(async () => {
  if ($('#einrichtung').hidden || EIN_SCHRITTE[EIN.schritt] !== 'ausruestung' || EIN.neu) return;
  try {
    const alt = JSON.stringify(EIN.st.ausruestung) + EIN.st.modus;
    await einLaden();
    if (JSON.stringify(EIN.st.ausruestung) + EIN.st.modus !== alt) einRender();
  } catch { /* nächste Runde */ }
}, 1500);
