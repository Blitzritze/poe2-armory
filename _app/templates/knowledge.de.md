# Wissen für die KI-Bewertung

Allgemeine Regeln aus dem bisherigen Profil übernommen; den Build-Abschnitt schreibt die Einrichtung.

## Build (noch nicht eingerichtet)
- Die Einrichtung in der App fragt den Guide ab und schreibt hier die Build-Regeln hin.

## Mechanik (im Spiel überprüft)
- **Resi-Malus** hängt vom Akt ab, **in dem man sich gerade befindet**: Akt 1: 0, Akt 2: −10, Akt 3: −20 (beide bestätigt). Weiter angenommen: −10 pro Akt, im Endgame −60. Die Obergrenze liegt bei 75 %. Auf Chaos wirkt aktuell kein Malus.
- **1 Stärke = +2 Leben** (bestätigt). Pro Level-up etwa +12 Leben.
- **Attribut-Falle:** Gibt ein abgelegtes Item Str/Dex/Int, können andere getragene Items unbenutzbar werden. Die App rechnet das aus und warnt.
- Pro Charm braucht man einen Charm-Slot, maximal 6: 1–2 vom Gürtel und je +1 durch die Medallion-Quest (Akt 2), das Notable Hunter's Talisman (im Baum oder auf dem Amulett), eine Rune of Liberation in der aktiven Waffe und ein Idol of Maxarius in der Körperrüstung. Die App zählt sie.

## Crafting-Regeln 1.0
- **Transmutation**: weiß → magic (1 Mod). **Augmentation**: fügt einer magic einen Mod hinzu. Fehlt Präfix oder Suffix, kommt **garantiert** das Fehlende. Magic: höchstens 1 Präfix + 1 Suffix.
- **Regal**: magic → rare (+1 zufälliger Mod). **Exalted**: rare +1 Mod. Sind alle Präfixe voll, kommt **garantiert** ein Suffix (und umgekehrt). Rare: höchstens 3 + 3.
- **Alchemy**: weiß/magic → rare mit 4 Mods, alte Mods gehen verloren. Nur auf Basen mit hohem Item-Level, sonst kommen nur schwache Stufen.
- **Chaos Orb**: entfernt einen zufälligen Mod und fügt einen hinzu. Exalted und Chaos sind **Handelswährung**, in der Kampagne sparsam einsetzen.
- **Divine, Annulment, Fracturing, Vaal** fürs Endgame aufheben. Vaal korrumpiert und ist riskant.
- **Essenzen** (Lesser/normal/Greater): machen eine magic zur rare und fügen einen garantierten Mod hinzu. Geht **nicht**, wenn ein Mod aus derselben Gruppe schon drauf ist. Perfect-Essenzen nur auf rare. Beispiele: Insulation = Feuer-Resi, Thawing = Kälte, Grounding = Blitz, Body = Leben, Enhancement = Verteidigung %, Sorcery = Spell Damage (Stab 38–43 % more).
- **Artificer's Orb**: Sockel für Waffe/Stab/Rüstung (Zweihänder und Brust je 2, Helm/Handschuhe/Stiefel je 1). **Runen** lassen sich nicht zurückholen, nur überschreiben.
  - Lesser Desert/Glacial/Storm: Rüstung +10 % Feuer/Kälte/Blitz (Storm ohne „Lesser“: +14 %).
  - Lesser Body: +30 Leben auf Rüstung.
  - Lesser/normal Iron: Stab +25/+40 % Spell Damage.
- **Burg-Materialien** (seit 1.0.0c: Sanguar Resin = Waffe, Sanguar Thread = Rüstung/Gürtel, Sanguar Oil = Ring/Amulett; vorher Crimson Copper/Leather/Silver): werten die Stufe eines Mods auf, den man auswählt, am Reforging Bench. Nur bis **Item-Level 35**. Danach ist das Item **fractured**, und es geht **nur ein Burg-Material pro Item**.
- **Gnawed Jawbone/Rib/Collarbone** (Waffe/Rüstung/Schmuck und Gürtel): Desecration auf rare Items bis Item-Level 64. Am **Well of Souls** wählt man **1 aus 3** Mods. Dafür braucht es einen freien Platz, sonst wird ein zufälliger Mod ersetzt. Pro Item ist nur ein desecrated Mod möglich.
- Qualität: Whetstones nur für Angriffswaffen. Armourer's Scraps fürs Endgame aufheben. Items mit **Sockel oder Qualität zerlegen** statt verkaufen, das gibt Shards.
- Händler wechseln ihr Angebot beim Level-up. Händler-Regex aus dem Guide stehen in den Such-Strings.

## Patches
- Was sich seit 1.0.0 geändert hat, steht in patch-status.md (die App schickt die Datei bei jeder Frage mit).

## Vorlieben des Spielers
- Will kurze, klare Urteile auf Deutsch. Entscheidet manchmal anders als empfohlen, das ist in Ordnung.
- Weiße Items und für den Build unpassende Items nur kurz abhandeln.
