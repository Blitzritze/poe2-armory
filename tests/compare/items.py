"""Copied items for the loot tab, in addition to tests/items.json: one for every special case of the comparison."""

WAYSTONE = """Item Class: Waystones
Rarity: Rare
Dread Passage
Waystone (Tier 5)
--------
Waystone Tier: 5
Item Rarity: +22% (augmented)
Monster Pack Size: +12% (augmented)
Waystone Drop Chance: +85% (augmented)
--------
Item Level: 69
--------
{ Prefix Modifier "Armoured" (Tier: 1) }
Monsters are Armoured
{ Prefix Modifier "Chilling" (Tier: 2) }
Monsters deal 24% of Damage as Extra Cold
{ Suffix Modifier "of Smothering" (Tier: 1) }
Players have 40% less Recovery Rate of Life and Energy Shield
{ Suffix Modifier "of Haste" (Tier: 3) }
28% increased Monster Movement Speed
--------
Can be used in a Map Device, allowing you to enter a Map. Waystones can only be used once."""
WAYSTONE_OK = """Item Class: Waystones
Rarity: Magic
Waystone (Tier 1) of Plenty
--------
Waystone Tier: 1
Revives Available: 5
--------
Item Level: 65"""
FLASK = """Item Class: Life Flasks
Rarity: Magic
Dizzying Colossal Life Flask of the Distillery
--------
Quality: +12% (augmented)
Recovers 620 Life over 3 Seconds
Consumes 10 of 75 Charges on use
Currently has 75 Charges
--------
Requires: Level 40
--------
Item Level: 41
--------
{ Prefix Modifier "Dizzying" (Tier: 1) }
30% of Recovery applied Instantly
12% reduced Amount Recovered
{ Suffix Modifier "of the Distillery" (Tier: 3) }
Gains 0.2 Charges per Second
--------
Right click to drink. Can only hold charges while in belt. Refill at Wells or by killing monsters."""
CHARM = """Item Class: Charms
Rarity: Magic
Analyst's Ruby Charm
--------
Lasts 4 Seconds
Consumes 40 of 80 Charges on use
Currently has 80 Charges
+25% to Fire Resistance
--------
Requires: Level 5
--------
Item Level: 30
--------
{ Prefix Modifier "Analyst's" (Tier: 2) }
20% increased Charges per use
--------
Used when you take Fire damage from a Hit"""
MARKET = """Item Class: Rings
Rarity: Rare
Storm Loop
Topaz Ring
--------
Requires: Level 32
--------
Item Level: 40
--------
{ Implicit Modifier — Elemental, Lightning, Resistance }
+28(20-30)% to Lightning Resistance
--------
{ Prefix Modifier "Robust" (Tier: 5) — Life }
+72(70-84) to maximum Life
{ Suffix Modifier "of the Student" (Tier: 7) — Attribute }
+10(9-12) to Intelligence
--------
Note: ~b/o 5 exalted"""
MARKET_DEAR = MARKET.replace("Storm Loop", "Golden Loop").replace("~b/o 5 exalted", "~price 1/2 divine")
MARKET_ODD = MARKET.replace("Storm Loop", "Odd Loop").replace("~b/o 5 exalted", "~b/o 3 chance")
BELT = """Item Class: Belts
Rarity: Normal
Rawhide Belt
--------
Item Level: 12
--------
{ Implicit Modifier — Life }
20(20-30)% increased Life Recovery from Flasks"""
QUIVER = """Item Class: Quivers
Rarity: Magic
Sharp Broadhead Quiver
--------
Requires: Level 20
--------
Item Level: 40
--------
{ Prefix Modifier "Sharp" (Tier: 3) — Damage }
20(15-25)% increased Projectile Damage"""
AMULET = """Item Class: Amulets
Rarity: Rare
Doom Idol
Jade Amulet
--------
Requires: Level 60
--------
Item Level: 62
--------
{ Implicit Modifier — Attribute }
+12(10-15) to Dexterity
--------
{ Prefix Modifier "Robust" (Tier: 5) — Life }
+72(70-84) to maximum Life
{ Suffix Modifier "of the Walrus" (Tier: 5) — Elemental, Cold, Resistance }
+23(21-25)% to Cold Resistance
--------
Corrupted"""
BOW = """Item Class: Bows
Rarity: Unique
Widowhail
Crude Bow
--------
Physical Damage: 6-9
Critical Hit Chance: 5.00%
Attacks per Second: 1.20
--------
Item Level: 20
--------
{ Unique Modifier }
200(150-250)% increased bonuses gained from Equipped Quiver
--------
A song of sorrow."""
CURRENCY = """Item Class: Stackable Currency
Rarity: Currency
Exalted Orb
--------
Stack Size: 4/20
--------
Augments a Rare item with a new random modifier"""
PLAIN = """Item Class: Helmets
Rarity: Normal
Cultist Crown
--------
Quality: +8% (augmented)
Armour: 28
Energy Shield: 12
--------
Requires: Level 11, 8 Str, 8 Int
--------
Sockets: S
--------
Item Level: 38"""
OLD_BOOTS = """Item Class: Boots
Rarity: Rare
Old Spur
Pelt Leggings
--------
Item Level: 35
--------
{ Prefix Modifier "Defender's" (Tier: 6) }
9(6-13)% increased Armour and Energy Shield
+12(8-13) to Stun Threshold"""

# (time, what the game log said about the vendor as it stands in drops.txt, text); the German and the English word must both be readable
EXTRA = [("11:31:00", " · Händler: Renly", PLAIN), ("11:32:00", " · Vendor: Una", FLASK), ("11:33:00", " · Händler", CHARM), ("11:34:00", "", MARKET),
         ("11:35:00", "", MARKET_DEAR), ("11:36:00", "", MARKET_ODD), ("11:37:00", "", BELT), ("11:38:00", "", QUIVER), ("11:39:00", "", AMULET),
         ("11:40:00", "", BOW), ("11:41:00", "", CURRENCY), ("11:42:00", "", WAYSTONE), ("11:43:00", " · Vendor", WAYSTONE_OK)]

# Old answers with verdicts in both languages and in the notations the AI used
HISTORY = """## 2026-12-18 11:50:00 · Check: Damnation Barb, Hypnotic Pole, Kraken Circle, Gale League

### Damnation Barb
**Anlegen**
- Mehr Level für Zauber.

**Aufheben:** Kraken Circle (für später)

**Weg:** Hypnotic Pole, Spiny Votive Raiment

## 2026-12-18 11:51:00 · Frage: Was als Nächstes?

**Als Nächstes:** nichts.

## 2026-12-18 11:52:00 · Check: Gale League (+2) · Craft-Ergebnis: Gale League

**Equip**: Gale League

## 2026-12-18 11:53:00 · Question: What now?

**Next:** nothing.

## 2026-12-18 11:54:00 · Gesamt-Check

**Run**: Dread Passage

"""
CLIENT_LINE = "2026/12/18 {time} 1 a [INFO Client 1] {text}\n"
