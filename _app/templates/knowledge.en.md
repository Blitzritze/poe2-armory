# Knowledge for the AI rating

General rules; the setup writes the build section.

## Build (not set up yet)
- The setup in the app asks for the guide and writes the build rules here.

## Mechanics (verified in the game)
- **Resistance penalty** depends on the act **you are currently in**: Act 1: 0, Act 2: −10, Act 3: −20 (both confirmed). Assumed beyond that: −10 per act, −60 in the endgame. The cap is 75%. There is currently no penalty on chaos.
- **1 Strength = +2 Life** (confirmed). About +12 Life per level-up.
- **Attribute trap:** if an item you take off gives Str/Dex/Int, other equipped items can become unusable. The app calculates this and warns you.
- Every charm needs a charm slot, 6 at most: 1–2 from the belt, and +1 each from the Medallion quest (Act 2), the notable Hunter's Talisman (in the tree or instilled), a Rune of Liberation in the active weapon and an Idol of Maxarius in the body armour. The app counts them.

## Crafting rules 1.0
- **Transmutation**: white → magic (1 mod). **Augmentation**: adds a mod to a magic item. If a prefix or suffix is missing, you are **guaranteed** to get the missing one. Magic: at most 1 prefix + 1 suffix.
- **Regal**: magic → rare (+1 random mod). **Exalted**: rare +1 mod. If all prefixes are full, you are **guaranteed** a suffix (and vice versa). Rare: at most 3 + 3.
- **Alchemy**: white/magic → rare with 4 mods, old mods are lost. Only on bases with a high item level, otherwise you only get weak tiers.
- **Chaos Orb**: removes a random mod and adds one. Exalted and Chaos are **trade currency**, use them sparingly in the campaign.
- Keep **Divine, Annulment, Fracturing, Vaal** for the endgame. Vaal corrupts and is risky.
- **Essences** (Lesser/normal/Greater): turn a magic item into a rare and add a guaranteed mod. Does **not** work if a mod of the same group is already on the item. Perfect essences only on rare. Examples: Insulation = fire res, Thawing = cold, Grounding = lightning, Body = life, Enhancement = defences %, Sorcery = Spell Damage (staff 38–43% more).
- **Artificer's Orb**: sockets for weapon/staff/armour (two-handers and body armour 2 each, helmet/gloves/boots 1 each). **Runes** cannot be taken out again, only overwritten.
  - Lesser Desert/Glacial/Storm: armour +10% fire/cold/lightning (Storm without “Lesser”: +14%).
  - Lesser Body: +30 Life on armour.
  - Lesser/normal Iron: staff +25/+40% Spell Damage.
- **Castle materials** (since 1.0.0c: Sanguar Resin = weapon, Sanguar Thread = armour/belt, Sanguar Oil = ring/amulet; before that Crimson Copper/Leather/Silver): upgrade the tier of a mod you choose, at the Reforging Bench. Only up to **item level 35**. Afterwards the item is **fractured**, and only **one castle material per item** is possible.
- **Gnawed Jawbone/Rib/Collarbone** (weapon/armour/jewellery and belt): desecration on rare items up to item level 64. At the **Well of Souls** you choose **1 of 3** mods. This needs a free slot, otherwise a random mod is replaced. An item can only have one desecrated modifier.
- Quality: Whetstones only for attack weapons. Keep Armourer's Scraps for the endgame. **Salvage** items with **sockets or quality** instead of selling them, this gives shards.
- Vendors change their stock when you level up. Vendor regexes from the guide are in the search strings.

## Patches
- What has changed since 1.0.0 is in patch-status.md (the app sends the file with every question).

## Player preferences
- Wants short, clear verdicts. Sometimes decides differently than recommended, which is fine.
- Deal with white items and items that do not fit the build only briefly.
