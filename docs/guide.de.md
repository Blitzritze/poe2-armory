# PoE 2 Armory: Anleitung

[English guide](guide.md) · [README](../README.md)

Lokale Web-App für deine PoE-2-Charaktere (ein Profil pro Charakter). Sie läuft nur auf diesem PC (`http://127.0.0.1:8737`), dahinter steht eine KI deiner Wahl.
Getestet ist Claude (Opus 5.5). Wo in dieser Datei „Claude“ steht, ist die eingestellte KI gemeint.

## Installieren
Python ab 3.12 installieren (Haken bei „Add python.exe to PATH“), für das Overlay auch Node.js. Dann einmal **`Install.cmd`** ausführen.

## Starten
Doppelklick auf **`Start Armory.cmd`** im Ordner `Path of Exile 2`. Die App läuft **ohne Konsolenfenster**, ein Browser öffnet sich nicht
(bei Bedarf: Taskleisten-Symbol → „Im Browser öffnen“ oder http://127.0.0.1:8737), das Overlay startet mit. Bedient wird sie über das Symbol im Infobereich der Taskleiste (Rechtsklick): Öffnen, Quest-Tracker,
**Mit Windows starten** (startet beim Anmelden unsichtbar, ohne Browser) und **Armory beenden**. Meldungen und Fehler stehen in
`_app\armory.log`. Zum Fehlersuchen gibt es `Start Armory (console).cmd` (zeigt alles im Fenster).
Ohne Overlay gibt es kein Taskleisten-Symbol: Dann öffnet sich der Browser von selbst, beenden geht über das Paletten-Symbol oben rechts.
Läuft beim Start noch eine ältere Armory (altes Fenster offen), beendet die neue sie samt Overlay. Ihr altes Fenster kannst du dann schließen.
Wurde die App neu gestartet, lädt sich das Overlay von selbst neu. Im Browser erscheint ein Hinweis „Seite neu laden“.

## Charaktere und Einrichtung
- Jeder Charakter hat einen eigenen Ordner neben `_app` (z. B. `Druid`), die Liste steht in `armory-profiles.json`.
  **Wechseln** oben links unter „PoE 2 Armory“. Levelt oder stirbt im Spiel ein anderer eingerichteter Charakter, wechselt die App von selbst
  (am Namen im Spiel-Log). Während Claude antwortet, wird nicht gewechselt.
- **＋ Neuer Charakter …** in derselben Auswahl startet die Einrichtung. Sie zeigt zuerst, was die App kann und was sie braucht, dann:
  - Pflicht: **Charakter** (Name genau wie im Spiel, Klasse, Aszendenz, Level, Akt, Handel/SSF, Hardcore),
    **Build** (Guide-Text einfügen oder kurz beschreiben, Claude schreibt daraus den Build-Abschnitt in `knowledge.md`, Waffen,
    Schwerpunkte und Schlüsselwörter), **Ausrüstung** (Ausrüstungs-Modus: getragene Items mit Strg+Alt+C kopieren, sie landen
    direkt im richtigen Platz), **Charakterfenster** (Werte eintragen oder Screenshot einlesen lassen).
  - Empfohlen: Quest-Belohnungen, Passivbaum, Skills, Lager.
- **Charakter löschen …** am Ende der Auswahl schiebt den Ordner eines Charakters in den Papierkorb. Holst du ihn von dort zurück, steht der Charakter
  wieder in der Liste. Der einzige Charakter lässt sich nicht löschen.
- Ein neues Profil übernimmt vom bisherigen nur Allgemeines: Mechanik, Crafting-Regeln, deine Vorlieben, Patch-Stand ohne Build-Teil,
  Resi-Malus, dazu die Quest-Liste der Kampagne aus `_app\templates`.
- Fehlt noch ein Pflichtpunkt, zeigt die Kopfleiste „Einrichtung n/8“. Sie öffnet sich beim Start von selbst, bis du „Später weitermachen“ wählst.
- Die Build-Schwerpunkte steuern auch den Waystone-Check (z. B. Crit-Regeln nur für Crit-Builds) und die Zauberwerte in der Build-Übersicht.

## Design
- Zwei Designs: **Klassisch** (angelehnt an die Spieloberfläche) und **Modern** (Standard; dunkel, klar, Systemschrift) mit sieben
  Akzentfarben: Bernstein, Smaragd, Saphir, Amethyst, Rubin, Eis, Graphit.
- Umschalten im Browser über das Paletten-Symbol oben rechts, im Overlay über das Zahnrad (Einstellungen). Browser und Overlay
  merken sich ihr Design getrennt; Quest-Tracker und Einblendungen über dem Spiel folgen dem Overlay.
- Direkt öffnen geht auch per Adresse, z. B. `http://127.0.0.1:8737/?design=modern-saphir`.
- Im modernen Overlay sitzt die Navigation als schmale Icon-Leiste links, oben stehen Charakter, Status und Fensterknöpfe.
  Das Charakterfenster zeigt die Werte dort als Karten (gleiche Felder, gleicher Abgleich), Inventar, Skills und Lager
  behalten ihren Aufbau mit modernen Rahmen.
- Dateien: `static\modern.css` (alle Regeln nur mit `data-theme="modern"`), `static\theme.js` (Auswahl und Speichern).

## Overlay (über dem Spiel)
- **Im Spiel F2** öffnet und schließt das Overlay. Es zeigt dieselbe App wie der Browser, mit allen Reitern, nur in einem schlanken,
  durchscheinenden Fenster über dem Spiel. **Esc** oder ein Klick ins Spiel schließt es wieder (außer es ist angeheftet).
  Schließt du es mit F2, Esc oder ×, bekommt das Spiel sofort den Tastaturfokus zurück: weiterlaufen und Strg+Alt+C gehen ohne Klick.
- Die Taste ist nur belegt, solange Path of Exile 2 im Vordergrund ist. Ändern geht oben rechts im Overlay unter ⚙
  (dort auch Deckkraft, „Im Browser öffnen“ und „Größe und Position zurücksetzen“). F1 und F8 sind im Spiel belegt, einzelne
  Buchstaben auch, die nimmt das Overlay nicht an.
- 📌 **Anheften**: Das Overlay bleibt offen, auch wenn du ins Spiel klickst. Verschieben an der Kopfleiste, Größe am Rand.
  Position und Größe merkt es sich.
- **Strg+Alt+C** bleibt wie gehabt: Items landen in der Beute, das Overlay öffnet sich dabei nicht.
- Voraussetzung: Spiel im Fenster oder randlosen Fenster (so ist es eingestellt). Läuft das Spiel als Administrator, muss auch die App so laufen.
- Das Overlay drückt nie Tasten im Spiel und liest keinen Spielspeicher, es zeigt nur an. Im Infobereich der Taskleiste sitzt ein
  kleines Symbol (Öffnen, Anheften, Im Browser öffnen, Beenden). Ohne Overlay starten: `server.py --no-overlay`.

Der Item-Logger ist eingebaut. Den alten `Item-Logger starten.cmd` brauchst du nicht mehr, sonst landen Items doppelt in den Drops (die App warnt dann).

## Aufbau (jede Information steht genau einmal)
| Bereich | Inhalt |
|---|---|
| Kopfleiste | Charakterauswahl, Logger-Lampe, Händler-, Aufbewahren-, Lager- und Gem-Modus |
| Charakter | Charakterfenster (Werte, Abgleich) und Inventar (Ausrüstung) wie im Spiel, darunter die Build-Übersicht: Resis im nächsten Akt, knappste Anforderungen, Summen aus der Ausrüstung. Blaue Werte haben sich seit dem letzten Abgleich verändert (Tooltip zeigt alt → neu). |
| Kampagne | Gebiet, Akt und Level aus dem Spiel-Log, was es hier noch zu holen gibt, nächster Passivpunkt, Quest-Belohnungen, Such-Strings |
| Skills | Skill-Gems mit Supports wie im Skill-Fenster (G), erfasst im Gem-Modus |
| Passivbaum | der offizielle Baum wie im Spiel: Ist (tatsächlich verteilt) und Ziel (laut Guide), nächste Punkte, Unterschiede |
| Lager | Stash mit allen Tabs wie im Spiel, egal welche du im Spiel gekauft hast. Was du nicht hast, ist abgedunkelt |
| Beute | neue Items mit Tooltip im Spielstil, Vergleich und Claude-Bewertung |
| Berater | Fragen an Claude, Ziele, Patch-Stand |
| Archiv | Verlauf und archivierte Dateien; Notizen aus der Zeit vor der App eingeklappt unter „Vor der App“ (Ordner `archive\before the app`) |

## Ablauf
- **Im Spiel Strg+Alt+C** über ein Item: Es piept und erscheint sofort im Tab **Drops**, schon verglichen mit deinem getragenen Teil (Leben, Resis im aktuellen und nächsten Akt, Attribut-Fallen).
- **Claude fragen** bei einem Drop oder **Alle mit Claude prüfen** gibt dir ein Urteil: Anlegen, Kaufen, Craften, Aufheben oder Weg.
- **Alles neu prüfen** (in Beute und Berater): Claude bewertet ohne neue Drops den ganzen Stand neu, also aufbewahrte
  Items (je ein Urteil), Schwachstellen der Ausrüstung, Passivbaum gegen Ziel, Währung und die nächsten Schritte.
  Das neue Urteil zu aufbewahrten Items steht danach auf deren Karte („Claude jetzt: …“).
- **Anlegen** trägt das Item in `gear.txt` ein. Das alte Item wandert ins Archiv.
- **Markt (Handel zwischen Spielern)**: Im Markt mit dem Kopier-Knopf kopieren. Die Preisnotiz („Note: ~b/o 1 exalted“)
  macht das Item zum Markt-Angebot. Erkannt werden transmute, aug, alch, regal, exalted, chaos, vaal, annul, divine und mirror,
  auch mit Dezimalwerten oder Brüchen. Die Karte zeigt „Markt · Preis“ und ob es aus dem Lager reicht (Bestand und Anteil).
  Claude urteilt **Kaufen** oder **Weg**: Er wägt die Verbesserung gegen den Preis ab, denkt an für Ziele reservierte
  Währung und schätzt keine Marktwerte. „Gekauft: anlegen“ bzw. „Gekauft: aufbewahren“ entfernt die Preisnotiz und
  zieht den Preis vom Lagerbestand ab.
- **Waffen**: Angriffswaffen bekommen DPS (gesamt, physisch, elementar, Chaos), Angriffe pro Sekunde und Krit-Chance aus
  ihren Eigenschaften. Die lokalen Waffen-Mods stecken darin schon.
- **Weitere Werte**: Jede Mod-Zeile, die keine feste Kennzahl ist, summiert die App nach ihrem Muster über alle getragenen
  Teile, z. B. „x% increased Attack Speed“ oder „+x to Level of all Melee Skills“, mit Vorher → Nachher (aufklappbar).
  So hat jeder Build seine Zahlen von der App, auch Angriffs- oder Minion-Builds.
- **Konsistenz**: Claude bekommt zu jedem Item genau die Zahlen der App und rechnet nicht selbst. Das gilt für Drops,
  aufbewahrte Items, Waystones (rot/gelb-Einschätzung), Skills (Guide-Abgleich) und den Charakter. Er urteilt nach festen
  Regeln (Anlegen, Aufheben, Craften, Weg). Prüfst du ein Item erneut, sieht er sein früheres Urteil und bleibt dabei,
  solange sich die Zahlen nicht geändert haben; sonst nennt er, was sich geändert hat.
- **Flasks und Charms** vergleicht die App selbst mit dem, was du trägst. Grundlage sind die Werte aus dem Item-Text, die schon alle Mods enthalten.
  - Flasks: Erholung pro Nutzung und pro Sekunde, Dauer, Sofort-Anteil, Ladungen pro Nutzung, maximale Ladungen,
    Nutzungen und Ladungen pro Sekunde, dazu Nachteile wie „Removes … from Mana“.
  - Charms: je eine Variante pro Charm-Platz mit Dauer und Ladungen, Wirkung, Auslöser, neuen und wegfallenden Mods.
    Eine Warnung erscheint, wenn du denselben Charm-Typ schon trägst.
  - Bei Dauer und Ladungen pro Nutzung ist weniger besser, die Farben zeigen das richtig herum. Claude bekommt dieselben Zahlen.
- **Aufbewahren**: Rät Claude zum Aufheben (die Karte zeigt „Claude: Aufheben“, der Knopf ist dann golden) und du legst das Item
  ins Lager, klick „Aufbewahren“. Es steht dann unten im Beute-Reiter unter **Aufbewahrt**, mit Claudes Begründung und dem
  Vergleich zur aktuellen Ausrüstung („Anlegen als …“ oder „Weg“, wenn verkauft oder zerlegt). Claude bekommt die aufbewahrten
  Items bei jeder Frage mit und sagt, wenn eines jetzt angelegt werden sollte oder durch einen neuen Drop überholt ist.
  Stapelbares (Soul Cores, Runen, Währung) zählt stattdessen über den Lager-Modus.
- **Aufbewahren-Modus** (oben rechts): Kopierte Waffen, Rüstung, Schmuck usw. kommen direkt zu „Aufbewahrt“. Gedacht für alles, was schon in deinem
  Lager liegt. Kopierst du ein aufbewahrtes Item nach dem Craften noch einmal, wird sein Eintrag aktualisiert.
- **Abgelegtes behalten**: Beim Anlegen in der App kannst du das alte Teil aufbewahren. Hat Claude das geraten, ist der Haken schon gesetzt, und
  seine Begründung kommt mit.
- **Nochmal kopieren**: Ein Item liegt nie doppelt in der Beute. Schaltest du einen Modus ein und kopierst dasselbe Item noch einmal, zieht es um.
- **Aufbewahrte prüfen** (über der Liste „Aufbewahrt“): Claude prüft nur die aufbewahrten Items gegen deine getragene Ausrüstung
  und die Währung im Lager. Er sagt, ob du sie noch brauchst, ob sich weiteres Craften lohnt (womit genau) oder ob sie weg können.
  Passivbaum, Ziele und Verlauf bekommt er dabei nicht mit.
- **Händler oder Drop**: Vor dem Kopieren beim Händler oben den **Händler-Modus** einschalten und danach wieder aus. Solange er an ist, gilt
  Kopiertes als Händlerware, und Claude beurteilt es mit „Kaufen“ oder „Weg“. Ein einzelnes Item korrigierst du auf der Karte mit
  „Ist ein Drop“ bzw. „Ist Händlerware“.
- **Bilder**: Die App holt alle Bilder selbst und behält sie in `_app/icons`. Beim ersten Start lädt sie im Hintergrund vor (Anzeige
  unten rechts, knapp eine Minute): zuerst deine eigenen Items, Skills und das Porträt, dann Klassen, Quests und den ganzen Stash.
  Was noch lädt, zeigt einen ruhigen Platzhalter; gibt es kein Bild, bleibt ein neutrales Zeichen. Neue Items werden beim ersten
  Anzeigen geholt. Quellen: poe2db.tw (Items, Skill-Symbole, über `icons/catalog.json`) und poe2wiki.net (Gems, Porträts).
  Das Verzeichnis wird zusammen mit den Spieldaten aktualisiert. Die Bilder gehören GGG und gehören nicht in eine Weitergabe
  der App: Ordner `icons`, `tree-data` und `game-data` weglassen, jede Installation lädt sie selbst. Die Hintergründe
  und Symbole in `static/frames` sind selbst gezeichnet und dürfen mit.
- **Mod-Stufen**: Jeder Mod zeigt „T7/10“ (Stufe 7 von 10, T1 ist die beste). Grün heißt: höchste Stufe, die bei diesem
  Item-Level möglich ist. Auf der Karte steht aufklappbar, bis wohin es ginge, ab welchem Item-Level die nächste Stufe kommt
  und wie viele Präfix- und Suffix-Plätze frei sind. Bei Rüstung, Schilden und Foci steht dort auch die stärkste Basis für
  dein Level (ohne runengeschmiedete Varianten).
- **Aus deinem Lager**: Zu jedem Item die Essenzen und Runen aus deinem Lager mit ihren echten Werten auf dieser Item-Art, und
  warum eine Essenz nicht geht (z. B. gleiche Mod-Gruppe ist schon drauf). Dazu passende Knochen für Desecration: ob sie gehen,
  welche Plätze frei sind und ab Item-Level 65 die besonderen Mods. Claude bekommt dieselben Zahlen.
- **Empfohlene Supports**: Im Skills-Tab je Skill die Empfehlung aus den Spieldaten. Der Guide geht vor.
- **Spieldaten aktuell halten**: Nach jedem Patch, vier Tage lang täglich danach und sonst wöchentlich lädt die App
  die Mod-Daten neu (Berater → Spieldaten, dort auch von Hand). Neue Daten gelten erst nach der Prüfung: genug Seiten, genug
  Mods, passend zu deinen eigenen Items. Sonst bleibt der alte Stand. Geänderte Werte und betroffene Items stehen im Bericht.
  Widerspricht ein kopiertes Item den Daten, hat das Spiel recht: Die App meldet es und zieht die nächste Prüfung vor.
  Fest eingetragene Listen (Quests, Gebiete, Runen im Wissen, Waystone-Regeln, Passivbaum-Version) werden nur
  verglichen und gemeldet, nie still geändert. Quellen: poe2db.tw (CC BY-NC-SA 3.0), poe2wiki.net, GGG. Die Daten liegen in
  `_app/game-data` und gehören nicht in eine Weitergabe der App, jede Installation lädt sie selbst.
  Start mit `--offline` schaltet alle Abrufe von selbst ab.
- **Sprache der KI**: Die Fragen an die KI sind immer auf Englisch, sie antwortet direkt in der Sprache der App. Item-, Mod- und Skill-Namen bleiben wie
  im Spiel. Schreibt ein Modell schlechtes Deutsch, hilft der Haken „Die KI antwortet auf Englisch“ im KI-Fenster.
- **Sprache**: Englisch oder Deutsch, über das Farbpaletten-Symbol oben rechts („Design und Sprache“), im Overlay unter ⚙. Gilt für Webseite,
  Overlay, Quest-Tracker und Einblendungen zusammen. Standard ist „Automatisch (wie im Spiel)“: Spielst du auf Deutsch, ist die App deutsch.
  Gibt es sie in der Sprache deines Spiels noch nicht, ist sie englisch. Eine eigene Auswahl hat Vorrang, so geht auch ein englisches Spiel
  mit deutscher App. Umstellen geht schon in der Einrichtung. Auch die KI antwortet in dieser Sprache, und die App liest ihre Urteile in allen Sprachen. Ältere Antworten, Ziele und Wissen bleiben so, wie sie
  geschrieben wurden. Eine englische Kurzanleitung steht in `docs/guide.md`.
- **KI wählen**: Berater → Fenster „KI“ → „Anbieter und Modell“. Gilt für alles (Beute, Fragen, Screenshots) und alle Profile,
  gespeichert in `armory-settings.json`. Die Einstellung von Claude Code selbst hat keinen Einfluss auf die App.
  - **Claude** (Standard): über Claude Code, ohne Schlüssel.
  - **ChatGPT, Google Gemini, Mistral**: über dein Konto dort, ohne API-Kosten. Die App steuert dafür das offizielle Programm des
    Anbieters (Codex CLI, Antigravity CLI, Vibe CLI), so wie Claude Code. Installieren und anmelden geht im Fenster „KI“.
    API-Schlüssel aus Umgebungsvariablen gibt die App nicht weiter, und eine Codex-Anmeldung per API-Schlüssel lehnt sie ab.
    Am Limit: ChatGPT pausiert (außer du hast Credits gekauft), bei Google bleibt das KI-Guthaben aus, bei Mistral entscheidet
    „Pay-as-you-go“ in deinem Konto. Die Programme laufen in einem leeren Ordner und dürfen nichts ausführen.
  - **OpenRouter**: eigener API-Schlüssel, Kosten laut Anbieter. Windows verschlüsselt ihn für dein
    Benutzerkonto (`%LOCALAPPDATA%\PoE2-Armory\keys.json`). Er liegt nicht im App-Ordner, und die App zeigt ihn nie wieder an.
  - **Ollama** oder ein **eigener Server** (z. B. LM Studio): lokale KI. Ollama-Modelle lädt die App auf Knopfdruck.
  - Getestet ist nur Opus 5.5 (`GETESTET` in `ai.py`). Alles andere zeigt die App als „EXPERIMENTELL – nicht getestet“.
  - **Lokale KI: keine guten Auswertungen erwarten**, vor allem nicht unter 16B oder mit weniger als 16 GB Grafikspeicher. Sie bekommt
    jedes Item einzeln, dazu die möglichen Urteile. Passt nicht alles in die Kontextlänge, lässt die App Unwichtigeres weg und
    nennt es unter der Antwort. Die Zahlen im Vergleich rechnet immer die App.
  - **Eignungstest**: sechs feste Aufgaben mit bekannter Lösung zeigen, ob ein Modell Zahlen übernimmt, Regeln einhält, gleich
    urteilt und Bilder liest. Bestanden heißt nicht fehlerfrei: Die Begründungen prüft der Test nicht.
- **Craften nach Empfehlung**: Item archivieren, craften, danach wieder Strg+Alt+C. Die App erkennt das Ergebnis
  (gleiche Basis und gleiches Item-Level, und entweder sind die alten Mods noch drauf oder Claude hatte zum Craften geraten)
  und zeigt „⚒ Craft-Ergebnis“. Claude bekommt dann Vorher, Nachher und seine damalige Empfehlung und sagt, ob der Craft getroffen hat.
  Ein nachgecraftetes getragenes Item wird ebenso erkannt.
- **Lager-Modus**: Einschalten, dann im Lager Strg+Alt+C über die Stapel. Die Anzahl wird übernommen (heller Piepton).
  Das gilt für alles Stapelbare (Währung, Omen, Splitter, Katalysatoren, Emotionen, Fragmente …). Wombgifts sind nicht stapelbar:
  deren Anzahl setzt du im Breach-Tab per Klick auf die Sorte.
- **Charakter-Tab**: Das Charakterfenster im Stil des Spiels, selbst gezeichnet. Name, Porträt und Spielmodus kommen aus dem Profil.
  Die App rechnet die Werte live: Attribute und Resis aus der Ausrüstung, Leben/ES/Mana/Spirit fortgeschrieben ab dem letzten Abgleich
  (+12 Leben pro Level, Quests, getauschte Items). Weicht etwas vom Spiel ab: Wert anklicken, ändern, „Übernehmen“.
  Oder einen Screenshot vom Charakterfenster machen (Win+Shift+S) und „Screenshot einlesen“: Claude füllt die Felder, du prüfst und übernimmst.
  Jeder Knopf zum Einlesen fragt erst, welches Bild es sein soll: der neueste Screenshot (mit Vorschau), eine Datei oder ein Bild per Strg+V.
  Machst du währenddessen einen neuen Screenshot, erscheint er von selbst.
  Hier stehen auch die Quest-Belohnungen zum Abhaken.

## Kampagne
- Die App liest das Spiel-Log (Client.txt) laufend mit:
  - **Level-ups deines Charakters** (andere Spieler werden ignoriert): Das Level wird übernommen, das Overlay blendet kurz
    „Level N – nächster Passivpunkt laut Ziel: …“ über dem Spiel ein. Die Einblendung nimmt keinen Fokus, Klicks gehen durch.
  - **Gebiet:** Betrittst du ein Gebiet mit offener Quest-Belohnung aus deinem Guide, meldet sich das Overlay (z. B. „Blackjaw: +10 % Feuer“).
  - **Akt:** Beim Betreten der nächsten Stadt geht der Akt einen Schritt weiter. Größere Sprünge (z. B. ein anderer Charakter im
    Endgame) werden ignoriert, den Akt kannst du im Charakter-Reiter (neben „Screenshot einlesen“) jederzeit von Hand ändern.
- Die **Quest-Belohnungen** stammen aus dem Abschnitt „Quest Rewards“ deiner guide.txt (alle Akte, mit Gebiet). Erledigtes abhaken.
  Dazu kommen die **4 Aufstiegsprüfungen** (je 2 Aszendenz-Punkte; Sekhemas in Akt 2, Chaos in Akt 3, zwei im Endgame). Sie werden
  anhand der verteilten Aszendenz-Punkte im Ist-Baum automatisch abgehakt.
- **Level-up:** Die Meldung nennt den nächsten Passivpunkt und erinnert daran, dass die Händler neue Ware haben.
- **Aktwechsel:** Die Meldung zeigt, welche Resis durch den höheren Malus unter 75 % fallen und welches aufbewahrte Item am meisten hilft.
- **Tode** zählt die App mit (Zeit, Gebiet, Level). Claude sieht, wo du stirbst. Woran, steht nicht im Log.
- **Quest-Tracker über dem Spiel** (wie das Quest-Log): zeigt die offenen Belohnungen deines Akts, die im aktuellen Gebiet oben und
  hervorgehoben. Verschieben an der Kopfzeile (Position wird gemerkt), ▾ klappt ein, ✓ hakt ab, × blendet ihn aus, bis du ein Gebiet
  mit offener Belohnung betrittst. Er nimmt dem Spiel nie den Fokus und ist nur sichtbar, solange das Spiel vorne ist und das
  Overlay zu ist. Abschalten: im Overlay unter ⚙ oder im Taskleisten-Symbol. Gebiets-Meldungen übernimmt dann der Tracker.
- Der Knopf „✓ genommen“ beim nächsten Passivpunkt trägt ihn in den Ist-Baum ein.
- **Such-Strings:** Die Händler-Regex aus dem Guide steht schon drin. „Kopieren“, im Spiel Strg+V ins Suchfeld. Neue erstellt
  Claude aus einem Satz („Ringe mit Blitz-Resi und Leben“), eigene lassen sich speichern. Im Spiel testen, ob die richtigen Items leuchten.
- **Wiki:** „Wiki“ auf Beute- und Aufbewahrt-Karten, Klick auf Items im Inventar und auf Gems, Rechtsklick auf Passivknoten.

## Endgame
- **Bereit für die Maps?** prüft automatisch: Resis mit vollem Endgame-Malus, Chaos-Resi, Movement Speed, Level, Aszendenz-Punkte,
  offene Punkte bis zum Endziel-Baum, Leben/ES.
- **Checkliste mit Claude erstellen**: Claude schreibt aus deinem ganzen Stand höchstens 12 Punkte für den Übergang in die Maps.
  Abhaken, mit „→ Ziel“ in deine Ziele übernehmen (gehen dann an Claude), oder mit × entfernen.
- **Map-Tracker** aus dem Spiel-Log: Map betreten startet die Uhr, Versteck oder Stadt pausiert sie, Rückkehr per Portal
  (gleicher Seed) läuft im selben Lauf weiter, die nächste Map beginnt einen neuen. Gezählt werden Zeit, Tode und mit Strg+Alt+C
  kopierte Items. Die laufende Map steht auch im Quest-Tracker über dem Spiel. Claude kennt die letzten Läufe.
- **Waystones**: mit Strg+Alt+C kopieren. Über dem Spiel erscheint sofort die Einschätzung, in der Beute die Karte mit
  allen Mods (rot = gefährlich für deinen Build, gelb = aufpassen). „Claude fragen“ urteilt **Laufen**, **Umrollen** oder **Weg**.
  Ein Knopf lässt Claude einen Such-String bauen, der Waystones ohne gefährliche Mods markiert.

## Skills und Supports
- **Gem-Modus** einschalten (oben rechts oder im Reiter Skills). Dann im Spiel im Skill-Fenster (G) einen **Skill-Gem mit Strg+Alt+C**
  kopieren und danach **seine Supports** aus der Tasche. Sie gehören zu diesem Skill, bis der nächste Skill-Gem kommt. Am Ende den
  Gem-Modus ausschalten, dann landen kopierte Items wieder in der Beute.
- Einen Skill aktualisieren: ihn erneut kopieren. Die direkt danach kopierten Supports ersetzen seine alten. Nicht neu kopierte Skills bleiben.
- Der **Waffen-Skill** (z. B. Crushing Earth vom Stab, ohne Waffe Punch) kommt aus der Waffe. Seine Supports: „Supports erfassen“ beim
  Waffen-Skill klicken, dann die Supports kopieren. Unter „Verwalten“ lassen sich Skills und einzelne Supports entfernen.
- Die Anzeige zeigt die Support-Gem-Kapazität wie im Spiel: je Support 1 in seiner Farbe, Obergrenze = Attribut/5 abgerundet.
- Die Stufe ist die wirksame wie im Spiel: Gem-Stufe plus Boni der Ausrüstung („+2 to Level of all Physical Spell Skills“ zählt
  für Gems mit den Tags Physical und Spell). Blau = durch Ausrüstung erhöht.
- Die **Attribut-Anforderungen der Skill-Gems** zählen bei den Attribut-Fallen mit (Build-Übersicht und Beute-Vergleich).
- Claude bekommt alle Skills mit Level, Qualität, Sockeln, Anforderungen und Supports bei jeder Frage mit.
- **Guide-Gems:** Build-Datei einlesen (siehe „Build-Dateien“). Gibt es keine: Im Guide den Bereich „Skill Gems“ für deinen Akt öffnen, Screenshot machen und im Skills-Reiter einlesen (oder
  Strg+V). Claude liest Skills und Supports aus (`guide-gems.json`, je Akt). Danach zeigt jeder Skill, was laut Guide fehlt;
  Stufen zählen gleich („Zenith II“ = „Zenith“). „Mit Guide abgleichen“ fragt Claude nach konkreten Schritten.

## Passivbaum
- **Ist** ist, was du im Spiel verteilt hast, **Ziel** der Baum aus dem Guide. „Vergleich“ zeigt beides: Gold = verteilt,
  blauer Ring und blau gestrichelt = fehlt laut Ziel, oranger Ring = verteilt, aber nicht im Ziel.
- **Screenshot einlesen**: Im Spiel den Baum öffnen (P), Win+Shift+S, dann „Screenshot → Ist“. Oder ein Bild im Reiter mit Strg+V
  einfügen (geht auch mit einem Guide-Screenshot → Ziel). Änderungen per Klick vermerkt die App als „in der App angepasst“. Claude weiß dann, dass der Stand aktuell ist. Die App legt die offiziellen Baumdaten über das Bild und erkennt die golden
  leuchtenden Wege, im Guide auch violette Linien mancher Knotengruppen (ca. 10 Sekunden). Zeigt der Screenshot fast den
  ganzen bisherigen **Ziel**-Baum (≥ 90 %), ersetzt er das Ziel ganz; ein Teilausschnitt (und beim **Ist** immer) ersetzt
  nur seinen Bereich. Außerhalb bleibt nur, was noch mit dem Klassenstart verbunden ist. Ist im Bild kein Weg vom
  Start zu sehen, ändert sich nichts. Die Aszendenz ist im Screenshot
  anders angeordnet und wird von Hand gepflegt.
- **Ziele:** Ein Ziel-Baum pro Akt (1–6), der Endbaum und **eigene Ziele** (z. B. „Endgame günstig“ und „Endgame teuer“).
  Oben „Ziel: …“ wählen, dann den passenden Guide-Screenshot einlesen oder von Hand bearbeiten. „＋ Eigenes Ziel anlegen …“ legt
  eins an, leer oder als Kopie des gerade gezeigten. Unter „Stand“ lassen sich eigene Ziele umbenennen, löschen und als
  **Endziel** festlegen. „Automatisch“ nimmt das Ziel deines aktuellen Akts, sonst das Endziel. Danach richten sich
  „Nächste Punkte“, die Level-up-Meldung und Claude.
- **Bearbeiten**: „Ist bearbeiten“ oder „Ziel bearbeiten“, dann wie im Spiel klicken: Ein Klick verteilt den ganzen Weg zum Knoten,
  ein Klick auf einen verteilten Knoten nimmt ihn zurück (und alles, was dann nicht mehr verbunden ist). Rechtsklick auf einen
  Attributknoten wählt Stärke/Geschick/Intelligenz. Punkte zählen als Hauptpunkte oder Waffenset 1/2. „↶ Rückgängig“ geht immer.
- **Nächste Punkte** schlägt die Ziel-Knoten vor, die an deinen Baum angrenzen, zuerst Richtung nächstes Notable. ✓ übernimmt einen
  Punkt in den Ist-Baum, sobald du ihn im Spiel genommen hast.
- Claude bekommt bei jeder Frage eine Zusammenfassung: Notables und Keystones mit Werten, Summen der kleinen Knoten, was laut Ziel
  fehlt und die nächsten Punkte.
- Baumdaten und Grafiken: GGGs offizieller Export (github.com/grindinggear/poe2-skilltree-export, Version 1.0.0), beim ersten Öffnen
  einmal geladen nach `_app\tree-data\`. Gehören GGG, nur privat nutzen.

## Build-Dateien
- Viele Guides bieten eine Datei für den Build-Planer des Spiels an (`*.build`), oft eine pro Akt. **Build-Datei einlesen** (Einrichtung, Charakter,
  Skills, Passivbaum) übernimmt daraus Ziel-Baum samt Aszendenz, Guide-Gems und Guide-Ausrüstung, ganz ohne KI.
- Mehrere Dateien auf einmal gehen. Was in `Dokumente\My Games\Path of Exile 2\BuildPlanner` liegt, erscheint von selbst.
- Die Vorschau zeigt pro Datei den Inhalt, was ersetzt wird und was nicht lesbar war. Den Akt erkennt die App am Namen, ändern geht dort.
- **Rückgängig** stellt alles wieder her, auch später im selben Dialog. Was du seitdem geändert hast, bleibt.
- Pro Akt gibt es ein Ziel. Hast du mehrere Dateien für denselben Akt (z. B. von der Buildschmiede), wähle die, die du gerade brauchst.
- Dateien für verschiedene Level („31-40“, „65+“, bei Maxroll „Campaign“, „Early Mapping“, „Late“) am besten zusammen einlesen. Sie werden zu
  einem Ziel, das beim Leveln von selbst wechselt.
- Varianten wie „Cheap“ und „God Tier“ werden eigene Ziele. Ihre Gems und Ausrüstung gelten, sobald du das Ziel im Passivbaum als Endziel festlegst.
- Gibt der Guide Level an („ab Level 31“), zählt nur als fehlend, was auf deinem Level gilt, und die Ausrüstung passt zu deinem Level.
- Gibt der Guide eine Reihenfolge vor (Maxroll), richten sich die „Nächsten Punkte“ danach.
- Nicht jede Datei sagt, welches Attribut die Attributknoten geben sollen. Schon gewählte Attribute bleiben.
- Quest-Belohnungen und Notables, die vermutlich von einem Amulett kommen, zählen nicht zum Baum.
- Geprüft mit echten Dateien von mobalytics, Maxroll, Vitablo, poe.ninja und der Buildschmiede, bei Path of Building 2 anhand des Quellcodes. Die Dateien der
  Buildschmiede enthalten noch keinen Baum, und die Supports stehen dort nur als Text. Die App zeigt im Passivbaum, was der Guide dazu schreibt.
- Dateien aus Version 0.5 passen nicht mehr ganz, weil GGG den Baum geändert hat. Die Vorschau sagt, wenn Teile nicht verbunden sind.
- mobalytics hängt an den Baum eine zweite Liste mit Attributknoten an, auch solche, die nicht mehr zum Baum gehören. Die App lässt sie aus und sagt es.

## Ausrüstung laut Guide
Aus der Build-Datei (siehe oben). Gibt es keine: Im Charakter-Reiter unter der Build-Übersicht einen Screenshot vom Bereich „Equipment“ des Guides für deinen Akt einlesen (oder Strg+V).
Claude liest aus, was pro Slot empfohlen wird (`guide-gear.json`). Claude bekommt das bei Fragen, Checks und „Aufbewahrte prüfen“ mit.

## Updates
Beim Start und danach einmal am Tag fragt die App auf GitHub nach, ob es eine neue Version gibt. Über dich wird dabei nichts gesendet. Gibt es eine,
steht oben ein Hinweis. Ein Klick zeigt, was sich geändert hat, erst **Jetzt aktualisieren** installiert etwas. Unter dem Farbpaletten-Symbol
kannst du selbst suchen, **Was ist neu** noch einmal lesen oder die Suche abschalten.
1. Die neue Version wird geladen und geprüft. Meist sind das etwa 2 MB, nur bei einer neuen Version von Python oder Overlay das ganze Paket.
2. Deine Daten werden je Charakter nach `archive\backups\before <Version>` gesichert, die ersetzten App-Dateien liegen in `_update`.
3. Die App ersetzt ihre eigenen Dateien und startet neu. Charakterordner, Einstellungen, Bilder und Spieldaten bleiben unberührt.
4. Antwortet die neue Version nach 90 Sekunden nicht, kommt die alte von selbst zurück.

Einen mit Git geklonten Ordner lässt die App in Ruhe und sagt nur Bescheid (`git pull`).

## Sicherung
Einmal pro Tag kopiert die App alle Datendateien des Charakter-Ordners nach `archive\backups\daily\<Datum>`. Die letzten 14 Tage bleiben.

## Icons und Lager-Tabs
- **Icons** stammen aus dem poe2wiki (poe2wiki.net), probiert werden auch Namensvarianten (Support-Stufen „Zenith II“ → „Zenith I“,
  „Shock“ → „Shock (support gem)“). Hat das Wiki kein Bild, nimmt die App das Hauptbild der Item-Seite von poe2db.tw.
  Nicht gefundene Bilder sucht sie nach 14 Tagen erneut. Die Bilder gehören Grinding Gear Games, deshalb nur privat nutzen und nicht weitergeben.
  Sie liegen in `_app\icons\`. Fehlende Ausrüstungs-Icons lädt die App beim ersten Anzeigen einmal nach und speichert sie dort.
- **Lager-Tabs**: Anordnung der Plätze wie im Spiel (`static/layout/stash.json`). Alle Reiter gelten als vorhanden, egal
  welche du im Spiel gekauft hast: Jedes Item liegt in seinem Reiter. Leere Plätze zeigen ihr
  Item abgedunkelt, belegte in normalen Farben mit deiner Anzahl aus `stash.json`. Die Rahmen unterscheiden wie im Spiel schlicht,
  Bronze und Gold (Feld `stufe`), Greater und Perfect tragen II und III.
- **Eigene Hintergründe**: `tools/build_frames.py` zeichnet Steinplatten, Leisten und Bögen rechnerisch als Relief, dazu Symbole
  und Umrisse als SVG. Neu zeichnen: `.venv/Scripts/python.exe tools/build_frames.py [Name]`. Es steckt kein Bild aus dem Spiel darin.
- Die Ritual-Ansicht hat nur 22 Plätze;
  Omen ohne eigenen Platz landen in den Reserveplätzen der Währung.
- Nur Items, die in keinem Reiter einen festen Platz haben, kommen in die Reserveplätze der Währung.

## Patches
Die App schaut alle 6 Stunden (und per „Jetzt prüfen“ im Berater) auf poe2db.tw nach neuen Versionen und Hotfixes.
„Neuester Patch“ ist der Stand des Spiels, „Ausgewertet bis“ das, was Claude kennt.
Ist etwas neu, erscheint am Reiter Berater ein „!“. „Mit Claude auswerten“ schickt **nur die neuen Patches und Hotfixes** an Claude,
der `patch-status.md` aktualisiert (Nerfs am Build mit ⚠). Alternativ erkennt die App neue `.md`/`.txt`-Dateien im Ordner `patchnotes`.
Bilder in `patchnotes` werden nicht gebraucht.

## Daten (alle im Ordner des Charakters, bleiben lesbar und auch im Chat mit Claude nutzbar)
| Datei | Inhalt |
|---|---|
| `gear.txt` | getragene Items (Item-Texte) |
| `drops.txt` | neue, noch nicht bewertete Items |
| `character.json` | Level, Akt, Quests, Basis-Attribute, letzter Abgleich |
| `stash.json` | Währung, Runen, Essenzen |
| `kept.json` | Items, die du auf Claudes Rat im Lager hast, mit seiner Begründung |
| `deaths.json` | Tode aus dem Spiel-Log (Zeit, Gebiet, Level) |
| `maps.json` | Map-Läufe aus dem Spiel-Log (Map, Stufe, Zeit, Tode, kopierte Items) |
| `endgame.json` | Claudes Endgame-Checkliste mit Haken |
| `guide-gear.json` | Ausrüstung laut Guide, je Akt |
| `search-strings.json` | gespeicherte Such-Strings |
| `guide-gems.json` | Skills und Supports laut Guide, je Akt |
| `skills.json` | Skill-Gems und ihre Supports (Item-Texte) |
| `passive-tree.json` | Ist- und Zielbaum (Knoten, Waffenset, gewählte Attribute, Quelle und Stand) |
| `knowledge.md` | Build- und Crafting-Wissen, das Claude bei jeder Frage mitbekommt |
| `history.md` | datierter Verlauf, schreibt die App (Anlegen, Archivieren, Abgleich, erledigte Ziele) |
| `goals.json` | deine Ziele, im Berater abhakbar |
| `patch-status.md` | kompakte Zusammenfassung aller Patches seit 1.0.0, soweit für Build und Crafting relevant (geht bei jeder Frage an Claude) |
| `patch-status.json` | welcher Patch und welche Dateien schon ausgewertet sind |
| `ai-history.md` | alle Antworten von Claude |
| `archive\` | archivierte Drops, abgelegte Items, Sicherungen von `gear.txt` |

## Spielsprache
Du kannst auf Englisch, Deutsch, Französisch, Spanisch, Portugiesisch (Brasilien), Russisch, Thai, Koreanisch, Japanisch oder
Traditionellem Chinesisch spielen. Einzustellen ist nichts, die App erkennt die Sprache am kopierten Item. Englisch, Deutsch, Französisch und
Spanisch sind mit echten Items geprüft, die anderen nur gegen die Werte-Listen von poe2db.tw: Vergleiche dort die ersten Items mit dem Spiel.

Die App lädt die Texte deiner Sprache einmalig, sobald du sie im Spiel umstellst oder das erste Item kopierst. Das dauert ein paar Sekunden,
beim ersten Item jeder Art etwa eine weitere. Du kannst dabei weiter kopieren, im Reiter **Beute** steht, wie viele Items noch übersetzt
werden. Im Hintergrund holt sie auch die Texte für die Itemarten, die du trägst, und für deine erfassten Gems. Danach schlägt sie alles auf
deinem PC nach.
- **Gespeichert auf Englisch, angezeigt wie im Spiel.** Vergleich, Dateien und KI arbeiten mit den englischen Texten. Karten, Lager, Skills, Passivbaum, Quests
  und die Namen in den Antworten der KI siehst du so wie im Spiel.
- **Hat die App dieselbe Sprache wie das Spiel**, nutzen auch ihre eigenen Texte und die KI die Wörter des Spiels, zum Beispiel
  „Bewegungsgeschwindigkeit“ statt „Movement Speed“. Bei einem englischen Spiel bleiben sie englisch.
- **Einzelne Quest-Namen bleiben englisch.** Manche Guides verwenden eigene Namen, die es im Spiel nicht gibt.
- **Seltene Items behalten ihren Fantasienamen**, zum Beispiel „Ungeheuerlicher Stecken“, denn darunter suchst du sie.
- **Unbekannte Zeilen** sind auf der Karte mit „?“ markiert und fehlen im Vergleich. Geraten wird nichts. Nur in der
  Beschreibung eines Skill-Gems kann eine Zeile ohne Markierung in deiner Sprache stehen, mit ihr wird nichts berechnet.
- **Suchtexte** gehen nur in der Sprache, für die sie gemacht sind. Die KI schreibt sie für dein Spiel, **Mit KI anpassen** wandelt ältere um.
- Die App richtet sich nach der Sprache des Spiels, außer du wählst unter „Design und Sprache“ selbst eine.

## Weitere Sprache hinzufügen
Steht auf Englisch in [languages.md](languages.md).

## Technik
Python 3 ohne Zusatzpakete (`server.py`, `poeitem.py`, `tree.py`, `ai.py` und `ai_accounts.py` für die KI-Anbieter, `translation.py` für die Antwortsprache) und eine einfache HTML-Oberfläche (`static\`).
Nur die Bildauswertung des Passivbaums (`tree_image.py`) braucht numpy und Pillow, in einer eigenen Umgebung `_app\.venv`.
Das Overlay ist ein kleines Electron-Programm in `_app\overlay` (lädt nur `http://127.0.0.1:<port>/?overlay=1`). Neu einrichten: `Install.cmd`.
Claude wird über Claude Code im Hintergrund aufgerufen (`claude -p`, ohne Werkzeuge; zum Screenshot-Lesen nur mit dem Read-Werkzeug).
Dabei gehen der Item-Text und dein Charakter-Kontext an Anthropic, genau wie im Chat. Bei anderen Anbietern gehen sie dorthin,
bei lokaler KI nirgendwohin. Alles andere bleibt auf dem PC, der Spiel-Chat immer.
Der Server nimmt nur Anfragen von 127.0.0.1 an, und Änderungen brauchen ein Token, das nur die geöffnete Seite kennt.
