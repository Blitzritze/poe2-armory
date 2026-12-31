# Guide

Everything the app can do, tab by tab. For installation see the [README](../README.md#quick-start).

- [Starting and quitting](#starting-and-quitting)
- [Characters and setup](#characters-and-setup)
- [Introduction](#introduction)
- [Overlay](#overlay)
- [Loot](#loot)
- [Character](#character)
- [Skills](#skills)
- [Passive tree](#passive-tree)
- [Stash](#stash)
- [Campaign](#campaign)
- [Endgame](#endgame)
- [Advisor](#advisor)
- [Archive](#archive)
- [AI providers](#ai-providers)
- [Game data and images](#game-data-and-images)
- [Language of the game](#language-of-the-game)
- [Settings](#settings)
- [Updates](#updates)
- [Self-test](#self-test)
- [Your files](#your-files)
- [Command line](#command-line)

## Starting and quitting

`Start Armory.cmd` starts the app and the overlay without a window. You control it with a right-click on the tray icon: open the overlay or the browser, switch the quest tracker, **Start with Windows**, and **Quit Armory**.

The tray icon belongs to the overlay. If the overlay is not installed, your browser opens instead. You then quit under **Settings** with **Quit Armory**.

If the app cannot start, a window says why. Messages and errors are in `_app\armory.log`. `Start Armory (console).cmd` shows them in a window instead.

If an older Armory is still running, the new one closes it. After an update the overlay reloads itself, and the browser asks you to reload the page.

**The app loads everything as soon as it starts**, so that no tab has to load when you open it: the passive tree, images, quests, patch notes, game data and all [damage numbers](#damage-and-the-largest-hits-you-survive). A bar at the bottom right shows how far it is and what it is at. Click it to see every part, × hides it.

- **You can use the app in the meantime.** Whatever you open gets its numbers first.
- **The damage numbers take the longest**, up to two minutes with many items and skills. With a full stash or on a slow processor it can be several minutes. They run with low priority and on one core, so that the game comes first. If your PC has too little free memory for them, the app says so and tries again by itself.
- **They are kept until the next start.** If nothing has changed since then, all of them are there at once. After an update of the app or of Path of Building 2 they are calculated again.
- **Crafting waits while you play.** It takes longer than everything else together. While the game is in front, the app only calculates it for an item that you open, and does the rest when you are out of the game.
- **After a change**, for example a new item, a level or a passive, the app calculates again by itself. The bar only comes back if that takes more than a few seconds.
- **Something could not be loaded?** The bar says what it is. The app goes on with the data it has and tries again by itself. A website that does not answer does not hold up the rest.

## Characters and setup

Each character has its own folder next to `_app`. You switch characters at the top left. If another character that you have set up levels or dies in the game, the app switches by itself. While the AI is still answering, it waits until the answer is there, and what you copy in the meantime already belongs to the other character.

**＋ New character …** in the same list starts the setup:

| Step | Required | What to do |
|---|---|---|
| Path of Building 2 | no, but strongly recommended | One [export code](#path-of-building-2) fills in everything below except the build and the stash. Only the name has to be typed |
| Character | yes | Name exactly as in the game, class, ascendancy, level, act, trade or SSF, hardcore |
| AI | no, but recommended | Choose a [provider](#ai-providers), install its program and sign in. Or continue [without an AI](#without-an-ai). |
| Build | no | Without one the AI goes by your skills, your weapon and your passive tree, and says what it assumes. With one it knows exactly what matters to you. Read in the [build file](#build-files) of your guide if it has one. Then paste the text of the guide or describe the build in a few sentences. The AI turns it into build rules. Without an AI, choose your weapons and what your damage is based on. |
| Gear | for the comparison | Copy the items you wear with `Ctrl+Alt+C`. They go straight into the right slot. |
| Quest rewards | no | Tick off what you have. Do this before the character panel, otherwise the rewards count twice |
| Character panel | for the comparison | Enter your values, or let an AI read a screenshot |
| Passive tree, skills, stash | no | Makes the answers better |

**Only the character is required.** Quests, passive tree, maps and search strings work with nothing else. You can stop at any time with **Continue later**. The header then shows how many steps are finished, and a click there goes on with the next one. A step you leave out with **Skip** counts as finished, and **Let’s go** at the end leaves out all that are still open. When nothing is left, the button is gone. **Setup of this character** in the Settings tab opens the setup again whenever you want to add something.

A new profile takes over only what applies to every character: mechanics, crafting rules, your preferences and the patch status without its build section.

**Delete a character …** at the end of the list moves the folder of a character to the recycle bin. If you put it back from there, the character is in the list again.

**Found in the app folder …** appears in the list if you have copied a character folder next to `_app` by hand, for example from another PC. A click on **Add to the list** takes it over. The app never does that by itself, because the folder can be a copy that you only made to be safe.

## Introduction

As soon as your first character is created, the app asks whether you would like to see it first, in the browser and in the overlay. Choose **Start the tour**, which is recommended, or set up your character right away. After the tour the setup goes on where it was.

- **It uses an example character.** Your own has no gear, loot or stash yet, so the tour shows Briarwen, a Druid who has all of it. You see every part of every tab filled, also what needs an AI or Path of Building 2. Nothing can be changed in the example, and your own character stays as it is. It is back as soon as the tour is over.
- **You open everything yourself.** The app lights up the next tab, or a part that is folded up, and waits until you click it. Then it explains what is inside. What you have opened stays open until you change the tab.
- **Skip this tab** goes on with the next one. `Esc` or **×** ends the tour.
- **What is optional** says so. At the end the tour tells you what you can still switch on.

**When you switch on a feature for the first time**, the app explains it in one or two steps, with your own character. This applies to the AI, Path of Building 2, points and quests from the game log, making room for windows of the game, overwriting gear and the switches at the top. The Endgame tab gets its turn when your character reaches the endgame, unless the tour has already shown it, and the overlay when you open it for the first time.

**Try the messages:** if the overlay is running, a click in the tour shows you what appears on top of the game: the message after a level-up, the card after copying an item, a kept item that you can wear now, an answer of the AI and the quest tracker. The game does not have to run for that. The examples are marked, change nothing about your character and disappear after a few seconds. The app only offers those that are switched on.

You find the tour again in the Settings tab under **Version and data**, with **Show** next to **Introduction to the app**. There you choose the tab to begin with, and the app remembers where you stopped. You can also switch off the explanations of new features there. If you already used the app before it had an introduction, it asks you when you create your next character.

## Overlay

- `F2` opens and closes it. `Esc` or a click into the game closes it too, unless it is pinned. The game gets the keyboard back immediately.
- The keyboard is enough: `Tab` goes from part to part, the arrow keys move in the inventory, in the stash and in the lists of the Passive Tree tab, and `Enter` or `Space` is a click.
- The key is only taken while Path of Exile 2 is in front. Change it in the **Settings** tab of the overlay. `F1`, `F8`, single letters and digits, `Space`, `Enter`, `Tab`, `Backspace`, `Delete`, `Esc` and the arrow keys are only accepted together with `Ctrl`, `Alt` or `Shift`, or not at all, because the game uses them.
- **The result in the game:** after `Ctrl+Alt+C` a small card shows for a few seconds what gets better and what gets worse, your resistances now and in the next act, and warnings. Waystones show their dangerous modifiers. Clicks go through the card into the game. In the settings of the overlay you can switch it off and choose where it appears and how long it stays.
- 📌 pins the overlay, so it stays open when you click into the game. If you change to another program, for example your browser, it disappears and comes back with the game. Move it by its header and resize it at the edges. It remembers both.
- **Make room when you open a window in the game:** switch this on in the settings of the overlay and choose the windows, for example the inventory and the passive tree. When you open one of them, the quest tracker, the card and a pinned overlay disappear at once.
  - Everything comes back when you close the window with the same key, with the key that closes all windows or with `Esc`, and in every new area.
  - The app knows the keys from the settings file of the game. If you change them there, it follows by itself.
  - The game does not say whether a window is open, so the app only follows the keys. If you close a window with the mouse, press the key that closes all windows (usually `Space`) afterwards. Otherwise everything stays hidden and then appears over the window when you open it again. `Space`, `Esc` or a new area puts it right. Letters you type in the chat count as well.
  - If you copy an item while the inventory is open, the card still appears. A window with an answer of the AI stays too, because you need it while crafting.
- ⚙ opens the **Settings** tab. In the overlay it also has the opacity, the quest tracker, **Start with Windows** and **Reset size and position**. In the browser you do not see these.
- The game must run in a window or in windowed fullscreen.

## Loot

Press `Ctrl+Alt+C` on an item. It beeps, and the item appears in **Loot**.

### The comparison

The answer comes first, in one line for every slot the item fits:

- **What it brings and what it costs**, for example “Damage +5%, but Lightning falls to 38% in Act 4”. These are the biggest gain and the biggest loss. The damage of your skills needs [Path of Building 2](#damage-and-the-largest-hits-you-survive). Without it, you see the modifier instead, for example “Cast Speed +7%”.
- **Better**, **Mostly better**, **Mostly worse** or **Worse** if it is clearly one-sided.
- **You cannot wear it**, or **You could no longer use** another item or gem, because an attribute or your level is not enough.

The most important values are below it, up to four gains and four losses. **All numbers** opens the whole comparison. **More** has the modifier tiers, what your stash has for the item, the link to the wiki, and what you need less often.

This answer is only calculated by the app and has a simple rule: damage, Life and resistances count a lot, Mana and attributes little. It does not know your build, so ask the AI if you are not sure.

**All numbers** in detail:

- Green is better, red is worse.
- Resistances are shown for your current act and with the higher penalty of the next one.
- Attack weapons get DPS (total, physical, elemental, chaos), attacks per second and critical hit chance.
- Any modifier without a fixed value of its own is added up across all your gear and shown as before and after.
- Flasks are compared by recovery, duration, charges and uses, charms by effect, trigger, duration and charges.

### Damage and the largest hits you survive

> [!IMPORTANT]
> **All of this needs [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) on the same PC.** It is a free program of the community, and the app does not contain it. Without it the rest of the app works as usual.

| Where | What you get with it |
|---|---|
| **Character** | Your damage per hit, also against a boss, and the largest hit of each kind that you survive, now and in the next act |
| **What to look for** | Which modifiers would help you most, for every slot, and a search string for them |
| **Loot and kept items** | How an item changes your damage and the largest hits |
| **Crafting** | What every modifier and tier would change, how likely a step helps your build or makes the item worse, and whether it can become better than yours |
| **What killed me?** | Which kept items and modifiers would let you survive a larger hit of the kind that killed you |
| **Passive tree** | What your next points and any other passive change, strong notables nearby with the best way to them, and which points you could take back |
| **Skills** | How much damage every support adds, and which ones would add more |
| **AI** | Judges items, skills and passives with these numbers instead of estimating |

1. Install Path of Building 2 and **start it once**. It loads the rest of its files then, and without them there are no numbers. After that it does not have to be running.
2. Switch it on: in the Settings tab with **Calculate damage and the largest hits**, or in the Character tab, where the line **Optional: damage numbers with Path of Building 2** has the same switch. It is off at first, and as long as it is, you see nothing else of it.

Reading a character from an [export code](#path-of-building-2) is something else: for that you only need the code.

The Character tab then shows the average damage per hit of your skills, and how large a single hit of each kind can be that you survive now and in the next act. The damage is the same as in the skill window of the game, and in brackets is what is left of it against the enemy you choose. For a new or a kept item, the damage is part of the short answer. **All numbers** shows everything that would change:

- **Hit** and **Speed** for each of your recorded skills, as a change in percent. Damage over time if a skill does not hit. If the change is different against the enemy, for example because of its armour, it is next to it
- **Mana cost**, **Life cost**, **Area**, **Duration**, **Cooldown** and **Projectiles** of the skill, if they change. A lower cost is green
- **Largest hit** for each kind of damage: how large a single hit can be that you survive with full Life

Damage is calculated as in the skill window of the game: with full Life and Mana, without an enemy, and without damage of a random element. The largest hits and the damage in brackets are for the enemy you choose: normal monsters of your level, a boss or a pinnacle boss. The largest hits contain Life, Energy Shield and Runic Ward. Charges, other temporary effects and ailments such as Ignite are not included.

**What to look for** in the Character tab shows for every slot the modifier you are missing most, and what it changes on top of everything you wear. More of a resistance that is full already does not count. The slot with the most room for improvement comes first. With **Everything** the order is an estimate of the app: nobody can say exactly how much damage a larger hit you survive is worth. The numbers come from Path of Building 2.

- **The bar** compares your item with the best modifiers for your level all together. Hardly any item has all of them, so it does not have to be full.
- **Click a slot** to see the best modifiers for a new item there. Your old item is gone then, so a resistance it gives you now can be at the top of this list. ✓ marks what your item already has. Point at it to see your value.
- **Best for** sorts by everything together, by the damage of one skill or by the largest hits you survive. Under **Everything**, Spirit counts little, because more of it only helps with another persistent skill. Life regeneration counts by how much of your Life it fills up, not by how much you have already.
- **Search string** opens the search builder with four modifiers for this slot: the one you are missing most and the best ones of the list. An item with one of them is enough to be found.

Every modifier is calculated in the best tier an item of your level can have, in the middle of its range. The list is for your item without its own prefixes and suffixes. How rare a modifier is, is not taken into account. Flasks, charms and jewels are not in the list. Right after the first start or a change it can take a moment until all numbers are there.

**Passive tree:** every point under **What next?** shows what it changes. **Strong notables nearby** lists what is within five points, sorted by what every point brings, for the skill you choose or for the largest hits you survive. The way to a notable is included, because some passives only work together. If there are several ways, the app calculates all of them and shows the best one, even if it is a point longer. The attributes on the way are not included. If a way begins at a point that you have only taken for one weapon set, it only counts for this set, and the app says so. Point at one to see the whole way in light blue, click it to keep the way. With **No extra cost** the list leaves out everything that raises the Mana or Life cost. ★ is in your target tree. **Point at any passive in the tree** and its tooltip shows what it changes: what an allocated one gives you, what another one would bring alone, and what it brings with the way there. **Your character** names the rest, for example Life, regeneration or the chance to evade. **Not counted** are lines that Path of Building 2 does not understand, about one in seven: such a passive can be better than its numbers. The best way lights up in the tree, also without Path of Building 2, then it is the shortest one.

**Skills:** every support shows how much damage it adds, damage per hit and speed together. **Would add damage** names the best ones of those the game recommends and of your guide. If all sockets are taken, compare them with your weakest support. “No damage” does not mean useless: area, duration and ailments are not part of the damage. Cost, area and duration are next to it if they change.

**Not enough points?** Click a passive in the tree or in the list. The app shows how many points the way there costs, how many you have free now and how many you can still get. Nobody can have more than 123 passive points, including the ones from quests, at level 100, and 8 ascendancy points. If the points are not enough, the app names the allocated passives you can most easily do without, and what is left of it all in all. Point at them to see them in orange. It keeps the tree connected and the requirements of your gear, and leaves jewel sockets and points of weapon sets alone. Passives of your target tree and those whose effect the numbers cannot show are only suggested if nothing else is cheaper.

> [!NOTE]
> **These numbers are calculations, not facts.** They come from Path of Building 2, a program of the community. It does not understand every line of the game, and nobody can calculate how you play. **What is not included?** below the numbers opens the exact list, for your character and for the whole passive tree.

**Before there are any numbers, the app checks them.** Life, Mana, Energy Shield, Spirit, attributes and resistances have to be the same as in your character panel, and every item and passive has to arrive. If something does not match, the app shows what it is instead of a number. The usual reasons are an old character panel or an attribute that is missing in the passive tree.

- **What it needs:** your gear, your character panel, your passive tree and your skills. An [export code](#path-of-building-2) fills in all of them.
- **What it does with Path of Building 2:** it reads the program files and calculates in the background, without a window. It never sees your builds and changes nothing. You can keep using and updating the program. It ends by itself after ten minutes with nothing new to calculate.
- **The AI gets the same numbers** when it judges an item, compares your skills with the guide, or answers a question in the Advisor.
- **Keep it up to date:** after a patch of the game, only a new version has the new numbers. Path of Building 2 only tells you about it when you open it. So the app says it below the numbers in the Character tab and in the **Settings** tab, and whether this version has already been tested with the app. The **!** on the Settings tab goes as soon as you have seen the line there, and comes back with the next version. To update, open Path of Building 2 and click **Update Ready** at the bottom left. The app never updates it for you.
- **Not found?** With the version without an installer, enter its folder.
- **Your skills need more Spirit than you have:** you have recorded more persistent skills than you can switch on. All of them count, so remove the ones you do not use in the Skills tab.

### Modifier tiers

`T7/10` means tier 7 of 10, with T1 being the best. A green tier is the highest one possible at this item level. **Mod tiers** under **More** also shows how far the modifier could go, the item level of the next tier, and how many prefixes and suffixes are open.

### Crafting

**From your stash** under an item shows what you can make of it with the currency, essences, bones, runes and catalysts you own. It works without an AI. In the loot tab it is under **More**, for kept items you open the line, and for what you wear there is **What you can craft with your stash** in the Character tab.

At the top you see what it still takes until the item has all modifiers it can have. That is six on most rare items, unless a line such as **+1 Suffix Modifier allowed** changes it. Below that the steps are in four groups:

- **Certain:** you know the result, for example runes, essences on a magic item, or a castle material that raises a modifier of your choice by one tier.
- **Random, but nothing is lost:** for example an Exalted Orb on a rare item with room. If only prefixes or only suffixes are open, the app says so.
- **Random, and it can get worse:** for example a Chaos Orb. It shows which modifiers can go, the worst loss first. A fractured one always stays. That is also true for an Orb of Alchemy: it then brings three new modifiers instead of four. Divine and Fracturing Orbs are here as well.
- **Can ruin the item:** the Vaal Orb, the Orb of Chance on a normal item, the Architect's Orb on a corrupted item, and the Vaal Cultivation Orb on a unique one. Afterwards the item can be gone, or hardly anything on it can be changed.

Each step is one line: how likely it helps your build or makes the item worse, what it can bring and what it can cost. For an item you do not wear it also says how likely it becomes better than yours. Click the line to see the details. There every random step also names the **worst case**, for example which modifier you would miss most.

Every random step lists all modifiers that can come, not only the good ones, each with its chance. Click a modifier to see every tier with its own chance and what it changes. [Path of Building 2](#damage-and-the-largest-hits-you-survive) calculates the changes, without it you only see the chances. Modifiers that never help noticeably are under **Hardly changes your numbers**. That does not mean useless: Path of Building does not count more rarity or a shorter freeze as a gain. **then better than yours** marks what would make a new item better than the one you wear. For another kind of weapon than yours there are no such numbers.

**Where the chances come from:** the game does not publish them. They are estimates of the community, and the app reads them from poe2db.tw. They were measured in Early Access, and nobody can say whether they are still right. Take them as a guide, not as a fact. The same note is at the top of the steps in the app.

- Nobody has estimated some modifiers yet. They have a **?**. The app then calculates with everything from never to as often as the most common modifier, and shows a range such as 10–20%. Helmets, boots, bucklers and daggers have none of them, and about a third of the modifiers on staves and wands are missing. For some items there is no estimate at all: claws, flails, axes, swords, traps, targes, crest shields, tower shields, and body armour with armour, evasion and energy shield together.
- For what an orb removes, every modifier is equally likely.
- The chance that a Chaos Orb helps adds up what you lose and what you get. That is close, but not exact.
- There are no chances for desecration, Forgemarks, Bloodvials, the Vaal Orb, the Orb of Chance, the Architect's Orb and the Vaal Cultivation Orb, because nobody has published how they are drawn.
- After an update from an older version, the chances appear once the app has loaded the game data again.

- The app only shows what works on this item. A Greater or Perfect orb or an Ancient bone is missing if the item level is below its own level, and an essence if the item already has a modifier of this group.
- Some staves and wands only get modifiers for one kind of spells, for example an Ashen Staff for fire. On all others, a modifier for one kind rules out those for the other kinds. The lists leave out what cannot come.
- Omens you own are named below the orb or bone they change. Click the line to see what they do. If the app can calculate the chances with the omen, they are next to it. Otherwise, for example with an Omen of Homogenising Exaltation, only the chances without it are there.
- **Reforging Bench:** you get it from the quest **Forged in Blood** in Act 1. An item can be reforged once, so mark everything you want to change before that, each modifier with its own material. Sanguar materials raise a modifier by one tier, Forgemarks replace it with a random one, a prefix with a prefix and a suffix with a suffix. Bloodvials replace a suffix with a modifier that nothing else brings, from item level 65 on. Afterwards these modifiers are fractured.
- **Corrupted items** take a rune in a free socket. An Orb of Sacrifice raises the modifier that the corruption has given a rare item, and removes a random other one. The app shows the new values if it knows them.
- **Unique items** take runes, an Artificer's Orb, a Divine Orb, a Vaal Orb and a Vaal Cultivation Orb.
- For mirrored and sanctified items the app shows no steps.
- The AI gets the same steps and chances, and only recommends what is possible with your stash. If they are not calculated yet, for example right after a change or because you have been playing, an answer can take up to a quarter of a minute longer.
- It does not say what an item is worth.
- **Empty sockets:** the text of an item says how many sockets it has, but not how many runes are in them. The app works it out from the values of the runes. Sometimes one strong rune and two weak ones give the same, then it says **only if a socket is empty**, and you have to look in the game.
- **Catalysts** make the modifiers of one type on a ring or amulet stronger. The app shows each of yours with full quality, which is 20% on most items. How much a single catalyst adds is not known to the app.
- Not included: fluxes, Vaal Infusers, the Orb of Extraction, the Mirror of Kalandra, Hinekora's Lock, and the quality of weapons and armour. Flasks, charms and jewels have no steps.
- After crafting, copy the item again. The next steps are then for the new item.

### Verdicts

**Ask AI** judges one item, **Check all with AI** judges all of them. The AI gets exactly the numbers you see and does not calculate itself. If you ask again, it knows its earlier verdict and keeps it unless the numbers have changed.

- **Equip**: click **Equip** next to the slot. The old item goes to the archive. The button is missing where the game does not allow the item, for example a shield next to a two-handed weapon.
- **Keep**: click **Keep** and put the item in your stash. It then appears under **Kept**, one line for each item with the short answer compared with your current gear. Click it to see the reason of the AI and all numbers. **Check kept items** asks the AI only about those.
- **Overwrite gear** (under **More** in the Character tab): while it is on, a copied item replaces the one you wear in its slot, without the loot. The old one goes to the archive. Choose there which weapon set your weapons go to; it is the one the inventory shows. If the app has chosen the wrong ring or charm, click the other slot, or **Undo**. Items with a price are never worn. A symbol at the top right shows from every tab that it is on.
- **Keep mode** (top right): copied weapons, armour, jewellery and other gear go straight to **Kept**. Use it for what is already in your stash. If you copy a kept item again after crafting on it, its entry is updated.
- **Keep what you take off:** when you equip an item in the app, you can keep the old one. If the AI wrote that you should, this is already ticked, and its reason goes along.
- **Copy again:** an item is never in the loot twice. If you switch on a mode and copy the same item again, it moves to the right place.
- **Craft**: archive the item, craft it and copy it again. The app recognises the result, and the AI tells you whether the craft worked.
- **Re-check everything** (under **More** at the top) judges your whole character without new loot: kept items, weak spots, tree, currency and next steps.

### Answers of the AI

At the top right of every answer:

- **⧉** opens it in a small window of its own, for example to follow the steps while crafting. It stays on top of the game without taking the focus, and it is only there while the game or the overlay is in front. Drag it by its title, resize it at its edges, and change the size of the text with **A−** and **A+**. It also works while the AI is still thinking: the answer then appears there by itself. Older answers in the Advisor have the button as well.
- **×** closes the answer. You still find it in the Advisor. The answer above the loot also goes away by itself as soon as none of its items is left there.

If you are back in the game when the AI is done, a message appears with the verdicts, and you hear two short sounds. For a single item the card shows the verdict. You can switch the messages off under **Settings** in the overlay.

### Vendors and market

Switch on **Vendor mode** at the top right before you copy items from a vendor, and switch it off afterwards. While it is on, copied items count as vendor items and get **Buy** or **Discard**. You can correct a single item with **Is a drop** or **Is a vendor item** under **More**.

An item copied from the market has a price note and becomes a market offer. The card shows the price and whether your stash covers it. For a currency you have never copied in **Stash** mode, it says that the stock is unknown. The AI weighs the improvement against the price but does not estimate market values. **Bought: equip** and **Bought: keep** subtract the price from your stash.

## Character

On the left is what you wear, on the right are your values. At the top you see your level, your act and when you last entered the values. **What stands out** comes first: low resistances, what falls below 75% in the next act, requirements you do not meet or only just meet, and slots without an item. Each resistance also shows its value in the next act. **Gear according to the guide** and **What your gear gives, and the tightest requirements** are folded up below the inventory.

The app keeps the values up to date when you level, finish quests or swap items. A value that has changed since you last entered it is blue. Life, Energy Shield and Mana are then only estimated, because passives and other bonuses can change them too. If something differs from the game, click **Update values**, change it and click **Apply**. What you leave empty stays as it was. You can also take a screenshot of the panel with `Win+Shift+S`, click **More** and **Read screenshot**, and choose the picture. The AI fills in the fields, and you check them before you click **Apply**.

A new character has no ascendancy yet. After you have chosen one in the game, the app takes it from the game log at your next level-up. You can also enter it yourself: **More** and **Edit character** in the Character tab. The name, the class, the act and the game mode can be changed there as well.

**Attributes and resistances from quests** count as soon as you tick the quest off under [Campaign](#campaign).

**Weapon sets:** **I** and **II** next to the weapon switch between your sets, **III** appears with the notable Manifold Master. In the same way the slot for a third ring appears with the notable Unfurled Finger.

- A copied weapon or offhand is compared within the set that has one of the same kind. If no set has one, you see the comparison for each set. What else it could replace, for example the focus of your other set, is folded up below it. The card in the game only shows the first part.
- **What fits into the other hand** follows Path of Building 2: two one-handed weapons can be different ones, a spear only goes into the main hand. Arcane Archery, Lord of the Wilds and Instruments of Power are taken into account, if they are allocated in your tree.
- The AI gets all of these comparisons and judges each set separately. If you use a two-handed weapon, the app also calculates a one-handed weapon and an offhand as a pair against it. The partner comes from your kept items or from the loot you check together, so keep a good shield, focus or wand if you are thinking about a change.
- **Your build decides what each set is for**, for example two maces in set 1 and a mace with a shield in set 2. The AI takes this from the gear of your guide, from a build file or a screenshot, and from the build rules of the setup. If your guide uses a set that you have not recorded yet, it already counts as empty in the comparison. If you set up your build before version 1.3.0 by pasting a guide, repeat the step **Build** in the setup once, then the rules say what belongs into which set.
- If you fight with two weapons, a new one is compared with both hands. Weapon DPS is the average of the two, because the attacks alternate.
- If one weapon is used in several sets, click **Use the weapon of set 1** in the empty set. It then changes along with the first one.
- The values of the character panel belong to set 1, so have that set active when you read them in. Below the inventory you see what is different with the other set, and a warning if you do not meet a requirement there.

**Charm slots:** you can have six at most, and most characters have fewer. The app counts them: one or two from the belt, and one each from the Medallion quest (tick it off), the notable Hunter's Talisman (in your tree or on your amulet), the notable Intricate Sigils of the Ritualist, a Rune of Liberation in your weapon and an Idol of Maxarius in your body armour. The line below the inventory shows what it found. If that is wrong, choose the number there. A new charm is only compared with the slots you have.

**Gear according to the guide** shows what your guide wants for each slot, and the AI knows it too. It comes from a build file or from a screenshot of the gear section. A screenshot counts for the act that is chosen on it, otherwise for yours.

### Build files

Many guides offer a file for the game's build planner (`*.build`), often one for each act. The app reads the target tree, the gems and the gear from it in one go, without an AI.

1. Click **Read build file** in the setup. Later you find it in the Character tab under **Gear according to the guide**, in the Skills tab under **More**, and in the Passive Tree tab as **Build file** under **Update tree**. All of them open the same window.
2. Choose one or more files. Files in `Documents\My Games\Path of Exile 2\BuildPlanner` show up by themselves.
3. Check the preview. It shows what each file contains, what it replaces and what could not be read. You can change what each file is for:

   | For | When |
   |---|---|
   | An act, several acts or the whole campaign | The name says so, for example “Act 3” |
   | From level … | The files are parts of one build, for example “31-40” or a tree that applies from level 55. Read them in together. They become one target, which changes by itself when you level. |
   | Endgame or the whole build | Everything else |
   | Your own target | Variants such as “Cheap” and “God Tier”. Its gems and gear count as soon as you click **Use as final target** in the Passive Tree tab under **Update tree**. |
   | Do not read in | There is already another file for the same act |

4. Click **Read in**. **Undo** puts everything back, also later in the same dialog. Whatever you have changed since then stays.

Every site fills the files in its own way. These have been checked with real files, Path of Building with the code of its export:

| Source | What the app gets |
|---|---|
| mobalytics | One file for each act, level range or variant: tree, gems with supports, gear with mods |
| Maxroll, Vitablo | One file for each part of the build: the order of the points, gems, gear with required and optional mods |
| Path of Building 2 | Tree with the chosen attributes, gems and your items |
| poe.ninja | Tree and gems of a character, no gear |
| Buildschmiede | Gems and gear. Its files have no tree yet, and the supports are only text. The app shows what the guide writes about the tree. |

- **Level ranges:** the app only counts what applies at your level as missing, and shows the gear for your level.
- **Order:** if the guide gives one, **What next?** follows it.
- **Attributes:** some files do not say which attribute to choose for attribute nodes. The attributes you have already chosen stay.
- **Left out:** rewards of quests, and notables that probably come from an amulet. They cost no points.
- **Older versions of the game:** Grinding Gear Games has changed the tree. The preview tells you when parts of a tree are not connected.

If a guide has no build file, use screenshots.

### Path of Building 2

If you use [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2), this is the recommended way: one export code contains your whole character, so there are the fewest mistakes. You do not have to copy or type anything, and no AI is needed.

1. Open a build in Path of Building 2 and click **Import/Export Build**. If your character is not in it yet, click **Authorize with Path of Exile**, choose your character, then click **Passive Tree and Jewels** and **Items and Skills**.
2. Click **Generate** and **Copy**.
3. In the app, click **Read export code** in the setup, or **Path of Building 2** under **More** in the Character tab.
4. Paste the code. You can also paste a link of pobb.in or pastebin.com, or choose the file of the build (`Documents\Path of Building (PoE2)\Builds`). Codes from other sites: copy the code there and paste it here.
5. Check the preview. It shows for each slot what was recognised and what it replaces, and nothing has changed yet. Untick what you do not want. If the code contains several sets of gear or skills, choose one, the active one comes first.
6. Click **Take over**. The replaced items go to the archive. **Undo** puts everything back, also later in the same dialog. Whatever you have changed since then stays.

| Part | What the app takes over |
|---|---|
| Gear | All slots, the weapons of every set, flasks and charms. What the code does not contain stays as it is |
| Skills | Skill gems with level, quality and supports |
| Character panel | Strength, Dexterity, Intelligence, Life, Energy Shield, Mana, Spirit, resistances, armour, evasion and block |
| Quest rewards | Resistances, Life, Spirit, charm slots and so on, with the reward you have chosen. Nothing is unticked |
| Passive tree | Your current tree with its attributes. Not the target, that comes from a [build file](#build-files) |
| Level and class | Ticked if the level in the code is higher or the ascendancy is new. If your level is the higher one, it stays |

- **Lines the app cannot read** are shown in red, and the item is not ticked then. It never guesses a value.
- **Some items have to be copied in the game:** weapons whose base has elemental damage of its own, such as a Crackling Quarterstaff, because the code does not say how much, weapons with a modifier that makes other modifiers stronger, and items the app does not know yet after a patch.
- **Tiers:** the code only has the values of the modifiers on rare items. The app finds name and tier in the modifier data, but only if the values leave no other possibility. The preview names the items where one is missing.
- **What the code does not contain:** tags of gems, and which gem has which requirement. The app knows the highest one and shows it as **Skill gems**. An item that you have copied in the game and that is still the same keeps its text, also in another slot.
- **Left out:** jewels, and items for slots the app does not have, like Prospero's Coins and the limbs of the Transcendent (the preview names them), gems that are switched off, passive points of a third weapon set, and quests that give passive points. Tick those off in the Campaign tab.
- **The character panel needs the gear of the code**, because the app takes the gear off its values. If you leave out an item, it cannot be ticked. Path of Building 2 calculates the percentages of armour and evasion for enemies of level 82. The app takes the ratings and calculates them for monsters of your level, as the game does.
- **When something has changed in the game,** import your character in Path of Building 2 again and paste the new code. The preview shows what is different.

### Reading screenshots

Every button that reads a screenshot first asks which one. It shows the latest screenshot from Windows or the game, and one you take in the meantime appears by itself. **Use this one** reads it, **Choose a file …** takes any other picture, and `Ctrl+V` pastes one.

## Skills

> [!NOTE]
> How much damage a support adds, and which ones would add more, needs [Path of Building 2](#damage-and-the-largest-hits-you-survive). Everything else here works without it.

At the top you see whether your skills match your guide. Below, every skill has one line: its level, its supports and what they bring. On the right is the most useful hint: what your guide has and you do not, a free socket, or the support that would add the most damage. Click a line to see all suggestions and the supports the game recommends, and to remove something.

To record your skills:

1. Switch on **Gem mode**, with the button in this tab or at the top right.
2. Open the skill window in the game and copy a skill gem with `Ctrl+Alt+C`.
3. Copy its supports. They belong to this skill until you copy the next skill gem.
4. Switch **Gem mode** off again.

Copy a skill again to update it. The skill that comes from your weapon is added automatically. Click its line and use **Record supports** for its supports.

Levels are shown as in the game, including the bonuses from your gear. The requirements of your gems count when the app looks for attribute traps.

The AI knows which weapon each recorded skill needs and whether you wear it. It also gets this for skills you only name in a question, for example “Is Lightning Arrow any good for me?”. The app reads it from poe2db.tw.

**Read build file** or **Read guide screenshot** (both under **More**) stores the gems your guide recommends for your act. Each skill then shows what is missing, and **Compare with guide** asks the AI for concrete steps.

## Passive tree

> [!NOTE]
> The numbers at the passives, **Strong notables nearby** and the points you could take back need [Path of Building 2](#damage-and-the-largest-hits-you-survive). Everything else here works without it.

**Current** is what you have allocated, **Target** is the tree from your guide, and **Comparison** shows both: gold is allocated, blue is missing, orange is allocated but not in the target. Next to it you choose the target. **Search nodes** marks every node with your words in its name or text, and **Fit** shows your whole tree again.

The panel on the right shows how many of your points you have used, and has three parts:

- **What next?** The nodes of your guide that bring you to the next notable, and with Path of Building 2 strong notables nearby. ✓ adds a point once you have taken it.
- **Differences:** what is still missing, and what is not in your target.
- **Update tree:** everything that reads a tree in, see below.

Click a node to see the way there and what it costs. Questions of the app, for example whether you have confirmed a change in the game, are at the top of the panel.

How your tree gets into the app:

- **From the game log:** **Read from the game log** builds the whole tree from every point the log has for your character. If you like, the app also follows your points while you play. See [below](#points-from-the-game).
- **Read a screenshot:** open the tree in the game, press `Win+Shift+S`, then click **Screenshot** under **Your tree** and choose the picture. This works with guide screenshots for the target too. It takes about 10 seconds, runs on your PC and needs no AI. Maintain the ascendancy by hand. Nothing should cover the tree: below a tooltip the app can only guess, and it names these passives so that you can check them. A JPEG can lose thin lines.
- **Read a build file:** fills the target, including the ascendancy. See [Build files](#build-files).
- **Targets:** one for each act, one final tree and as many of your own as you like. With the automatic setting the app uses the target of your current act.
- **Edit by hand:** **Edit** above the tree, then click as in the game. Right-click an attribute node to choose the attribute. **Undo** appears as soon as there is something to undo. What the game does not allow is refused here as well, for example a keystone for only one weapon set, and the tooltip says why.

### Points from the game

The game writes a line into its log for every click on a node. Switch on **Take over points from the game**, under **Update tree** or in the Settings tab, and the app reads these lines while you play, also those from the time when it was closed. It starts with the moment you switch it on, for all your characters.

It is off by default, because some things are not in the log:

- **Did you confirm it?** The log has every click, but not whether you confirmed the change or cancelled it. If you confirm or cancel several times without closing the tree and the log does not settle it, these points stay as they were, and the app says that your tree needs a look. Compare it with the game, then read a screenshot, correct it by hand or click **The tree is right**. Under **Update tree** the app also names every other point the log does not prove.
  - **New points** appear at once, because you nearly always confirm them. If you did not, click **I cancelled that** under **Update tree**.
  - **Points you take back** stay in the tree until you answer the question.
  - Later clicks often show what really happened. Then the app corrects the tree and needs no answer.
  - If you set a point, save it and take it back without closing the tree, it looks like a wrong click. The app leaves the point out, and **I cancelled that** brings it back.
- **Which attribute?** The log does not say whether you chose Strength, Dexterity or Intelligence. If your target names one, the app uses it. The same goes for weapon sets.
- **Something is missing:** the app tells you when a point has no connection to your tree, or when the tree has more points than your level and quests allow. Then read it from the game log or from a screenshot.

Points of your other characters do not count.

## Stash

Switch on **Stash mode** and copy your stacks with `Ctrl+Alt+C`. The app takes over the amount. This works for everything that stacks. For Wombgifts, set the amount with a click in the Breach tab.

All tabs are shown, whichever ones you own in the game. Items you do not have are dimmed.

## Campaign

At the top you see where you are, your act, your level and your deaths.

**What to do next** lists up to five steps for your character, the most important first, each with its reason. It works without an AI, with fixed rules:

- an item whose attribute requirements you no longer meet
- resistances below 75%, now or in the next act. If a kept item or an open quest helps, it is named
- a weapon or flask that is 9 or 13 levels behind you, armour from 16 levels on
- empty gear slots, charm slots and sockets, with a rune from your stash if one fits
- a kept item that you can wear by now and that is better than what you wear
- magic gear that a Regal Orb from your stash would make rare
- passive points you have not set, quest rewards you have left behind, and skills your guide uses in this act

Below them is the next passive point of your target. **Later** hides a step until you have gained two levels or reached the next act. The list is only as good as what the app knows: copy new gear with `Ctrl+Alt+C`, and tick off your quests.

The app follows the game log:

- **Level:** the overlay briefly shows the next passive point of your target. If you can now wear a kept item and it is better than yours, a second message names it. An item with clear advantages and disadvantages is not announced, that decision is yours.
- **Area:** it tells you when an area has an open quest reward.
- **Act:** it goes up when you enter the next town, and the app shows which resistances fall below 75%. You can correct the act by hand in the Character tab.
- **Passive points**, if you switch it on: see [Points from the game](#points-from-the-game).
- **Deaths:** time, area and level are recorded. The log does not say what killed you, but the [Death Summary](#what-killed-me) of the game does.

**Quest rewards** lists everything that stays for good: resistances, Spirit, Life, passive points, charm slots. Tick off what you have, then it counts in the calculations. Only your act is open, click another one to see it. If you have left something behind in an earlier act, its count is yellow.

- Quests that give **passive points** can be ticked off by themselves, because the game writes that into its log. Switch it on in the Settings tab. If several are possible, the app asks. The other rewards are not in the log.
- Some quests let you choose. **★** is what your guide takes. The app finds it in the text of the guide that you pasted in the setup. If the guide says nothing, **Ask AI** prepares the question for the Advisor.
- Click the reward you have taken. If you only tick the quest, the app assumes the one from your guide.
- **All quests** under each act opens the complete list with main and side quests, their rewards and what to do, in the language of your game. It comes from poe2db.tw.

The **quest tracker** shows the open rewards of your act on top of the game. Drag it by its header, ▾ collapses it, ✓ ticks off a reward and × hides it until the next area with a reward. It never takes the focus from the game. You can switch it off with a right-click on the tray icon or in the settings of the overlay.

### What killed me?

The game shows a **Death Summary** when you have died. The app reads it from a screenshot and tells you what would have helped.

1. Click the small chart next to **Resurrect at Checkpoint**, before you resurrect.
2. Press `Win+Shift+S` and select the whole window. All five bars have to be visible, without the mouse pointer on them.
3. Open **What killed me?** in the Campaign tab, click **Read Death Summary** and choose the picture.

- **The bars** show the share of every kind of damage, and how much of it was mitigated. That is the striped part.
- **Many small hits or few big ones:** the app compares the average hit with the Life and Energy Shield you had when you died. If neither is clear, or if it does not know them because the death was before the app was running, it only shows the numbers. One of many hits can still have been much larger, the game does not tell.
- **What helps against it** names a resistance below 75%. With [Path of Building 2](#damage-and-the-largest-hits-you-survive) it also lists the kept items and the modifiers that let you survive a larger hit of this kind. They are for your character as it is now.
- **When and where** comes from the game log, if it has a death in the 30 minutes before the picture.

This works without an AI. The bars are measured, and Windows reads the numbers next to them, all on your PC. A number that does not fit its bar is not used, then you only see the shares. Seconds and hits have no bar, so they are read twice and only shown if both are the same. If a bar cannot be read, because something covers it or the picture is too small, and the numbers cannot replace it, the app asks for a new picture. The picture is not kept. The AI knows the result if you ask it something later.

### Search strings

A search string highlights matching items at vendors and in your stash. Copy it here and paste it into the search field in the game. Click its line to see the text itself, to change or to delete it.

**Build a search** puts one together by clicking, without an AI. **Close** in the same place closes it again:

- **Suggestions** start with what your character needs: missing resistances, a weapon for your build, faster boots, and the gear of your guide.
- **Items**, **Rarity** and **Item level** limit the search. If you choose nothing, it looks at everything.
- **Modifiers:** type a word, in the language of your game or in English, and click the modifier. **from** is the least value. Behind it you see what is possible in the game.
- Every line has to fit. **+ or** adds another modifier to a line, then one of them is enough. Click **with** to change it to **without**.
- The app always looks for the shortest text that finds only this modifier. The search field takes 250 characters, and the counter shows how many you have used. A longer string from somewhere else is kept whole, and the list says that it is too long for the game.

**Change** opens a saved search again. You can also paste a search string from somewhere else and go on with it. Parts that cannot be shown as clicks stay as they are.

Under **More** you can describe in your own words what you are looking for and let the AI write the string, or save one of your own.

## Endgame

- **Ready for maps?** checks resistances with the full penalty, movement speed, level, ascendancy and passive points. The goal for resistances is 75%. If yours can get higher, or if another weapon set changes them, it says so. The first line says how many checks you pass.
- **Create checklist with AI** writes up to 12 points for your way into maps. Tick them off or turn them into goals.
- **Map tracker** records time, deaths and copied items for each map. Your hideout and towns pause it. If you quit the game inside a map, the time stops at that moment. The app notices it at the next start of the game.
- **Waystones:** copy one, and the rating appears on top of the game. Red is dangerous for your build, yellow needs care. If the app does not know a modifier, it says **no rating** instead of calling the waystone fine. The AI answers **Run**, **Reroll** or **Discard**. **Which mods are dangerous for your build** lists them all, and with **Search string: waystones without dangerous mods** the AI writes a search that highlights the others in your stash.

## Advisor

Without an AI this tab is called **Goals**. It then has your goals and, if there are any, your earlier answers.

- **Ask** anything about your character. The AI knows your gear, skills, tree, stash, goals and the patch status. Three questions are answered at a time, further ones wait in line. If you close the page meanwhile, you find the answers under **Earlier answers**.
- **Goals** are sent with every question. Completed ones move to the history.
- **Earlier answers** keeps every answer, also those about items. Click one to open it.
- **What the AI knows about you** shows the build rules and the game knowledge it gets with every question. To change them, edit [`knowledge.md`](#your-files).

## Archive

**History** lists what happened when: items you equipped, kept or removed, new levels and acts, passive points and imports. Every day also has the items you archived, with their full text.

## AI providers

Choose one in the setup or in the Settings tab under **AI**. It applies to all features and characters. 
- **Claude** runs through Claude Code. You can install it and sign in there. It needs Claude Pro or higher. If Claude Code is signed in with an API key or a cloud provider, every request would cost money, so the app asks for your subscription instead.
- **ChatGPT, Google Gemini and Mistral** run through the official programs of these companies (Codex CLI, Antigravity CLI, Vibe CLI). You can install them and sign in there as well. The app does not pass on API keys from your environment, so requests go through your account. What happens at the limit depends on the provider:
  - ChatGPT pauses, unless you have bought credits.
  - With Google, the app never uses purchased AI credits.
  - With Mistral, switch off pay-as-you-go in your account to avoid costs.
- **OpenRouter** needs your own API key and costs what the provider charges.
- **Ollama** or your **own server** (for example LM Studio) runs locally. The app can download Ollama models for you. If you start Ollama from the app, it also ends with the app. Local models get each item separately, and if something does not fit into the context, the answer says what was left out. If your model can take less than the length you have chosen, the shorter one counts.

**Which models you can choose** is up to the program of the provider: the app asks it for the models of your account, so new ones appear by themselves. That is no request to the AI and costs nothing. If one is missing, update the program, for example Claude Code. Vibe has to be started once before it knows the list. If a program does not answer, the app offers the models it knows from the manual. **tested** marks the ones this app was tested with. The app never changes your model by itself.

**Language:** the questions to the AI are always English, so it judges by the same rules for everybody. It answers in the language of the app. Names of items, modifiers and skills are the ones of your game. If a model writes your language badly, tick **The AI answers in English**.

The **suitability test** checks with six fixed tasks whether a model uses the given numbers, follows the rules, repeats its verdicts and reads images. Passing does not mean that its reasons are always right.

### Without an AI

The comparison, the crafting help, the passive tree, the campaign and the search strings work without one. As long as none is set up, the app leaves out everything that needs one, also in the setup, and the **Advisor** tab is called **Goals**. You find the AI under **Settings** whenever you want to set one up, and then everything appears at once.

If an AI is set up but not ready, for example because you are signed out, its buttons stay and tell you what is missing.

## Game data and images

Modifier data is reloaded after each patch, daily for four days after that, and otherwise once a week. New data is only used if it passes several checks, including a comparison with your own items. Otherwise the old data stays. If poe2db.tw cannot be reached or has changed its pages, the app goes on with the data it loaded last. A **!** on the **Settings** tab and a note under **Game data** tell you so, with the date of this data. The app tries again every six hours and at the start. If an item from the game contradicts the data, the game is right, and the app checks again sooner.

If a patch has changed a modifier on your items, or something contradicts the game, you also get the **!** and a note under **Game data**. Click the note to see what it is about. As soon as you have seen the list, the **!** goes and the note says **already read**, until something new comes. A problem stays there until it is solved, for example if poe2db.tw cannot be reached or one of the fixed lists below could not be checked.

Fixed lists in the app, such as quests and waystone rules, are only compared and reported. They are never changed silently.

Images are downloaded on the first start and when a new item appears. They are stored in `_app\icons`.

> [!IMPORTANT]
> The folders `icons`, `tree-data` and `game-data` in `_app` contain material from Grinding Gear Games and poe2db.tw, and `path-of-building` contains parts of that program and numbers of your items. Do not include them when you pass the app on.

## Language of the game

You can play in any of these languages. There is nothing to set, the app recognises the language of a copied item.

| Language | State |
|---|---|
| English, German, French, Spanish | Checked with real items |
| Portuguese (Brazil), Russian, Thai, Korean, Japanese, Traditional Chinese | Works, but only checked against the modifier lists of poe2db.tw. Please compare the first items with the game. |

The app loads the texts of your language once, as soon as you change it in the game or copy the first item. That takes a few seconds, and the first item of each type about one more. You can go on copying in the meantime, the **Loot** tab shows how many items are still being translated. In the background it also gets the texts for the types of items you wear and for your recorded gems. After that it looks everything up on your PC.

- **Stored in English, shown as in your game.** The comparison, your files and the AI use the English texts. The cards, the stash, your skills, the passive tree, the quests and the names in the answers of the AI appear as you know them.
- **If the app is in the language of your game**, its own texts and the AI also use the words of the game, for example "Bewegungsgeschwindigkeit" instead of "Movement Speed".
- **A few quest names stay English.** Some guides use their own names that do not exist in the game.
- **Rare items keep their invented name**, for example "Ungeheuerlicher Stecken", because you look for it under that name.
- **Unknown lines are marked** with a "?" on the card and are missing from the comparison. Nothing is guessed. Only the description of a skill gem can contain a line in your language without a mark, because nothing is calculated with it.
- **Search strings** only work in the language they were made for. The app writes them for your game, and **Adapt** converts older ones. If a part cannot be converted, **Adapt with AI** can help.
- The app follows the language of the game, unless you choose [another one](#settings).

If something is wrong, please [report it](../CONTRIBUTING.md#reporting-a-bug) with the copied text of the item.

## Settings

Everything you set once is in the **Settings** tab: design and language, the AI, what the app takes from the game log, Path of Building 2, updates, patches and game data. What belongs to the overlay, such as its key and the quest tracker, is only there when you open the tab in the overlay. The palette icon in the browser and ⚙ in the overlay lead there as well.

**Design:** **Modern** in seven colours, which is the default, or **Classic**. The browser and the overlay remember their design separately. On some holidays the modern design has effects behind the page: fireworks on 31 December and 1 January, petals and eggs from Good Friday to Easter Monday, bats and pumpkins on 31 October, filled boots for St Nicholas on 6 December, and snow from 24 to 26 December. They stop while another window is in front, and **Effects on holidays** switches them off.

The app speaks English, German, French, Spanish, Portuguese (Brazil), Russian, Korean, Japanese, Traditional Chinese, Thai and Turkish. All of them except English and German were translated by an AI and not proofread yet. The app says so below the languages, and **Report a mistake** opens a new issue on GitHub.

The language applies to everything, including the answers of the AI. **Automatic (as in the game)** is the default: if you play in German, the app is in German. If the app is not available in the language of your game yet, it is in English. A language you choose yourself counts more, so you can play in English and use the app in German. Turkish can only be chosen by hand, because the app cannot read a Turkish game. Older answers and your own texts stay in the language they were written in. To proofread a language or to add one, see [languages.md](languages.md).

**Patches:** every 6 hours the app looks for new patches and hotfixes on poe2db.tw. **Newest patch** is what the game has, **Evaluated up to** is what the AI knows. If the notes of a patch are out before the patch, the app only says when it comes, and uses them from then on. **Evaluate with AI** adds what matters for your build, the first time from the newest version, and **What the app knows about the patches** shows the result. You can also put patch notes as a file into the `patchnotes` folder.

**Passive Tree** says which version of the game the tree of the app is from, and whether it is the newest one of Grinding Gear Games. The version is also below the tree in the Passive Tree tab. Not every patch changes the tree, so it can be older than the newest patch. If there is a newer one, it comes with an update of the app, and the version is highlighted until then.

**Game data** says when the app last loaded the modifiers, and whether anything contradicts the game. **Check game data** does it right away. See [Game data and images](#game-data-and-images).

## Updates

The app checks GitHub for a new version when it starts and then once a day. Only the list of versions is requested, nothing about you is sent. You can switch this off in the Settings tab under **Version and data**, where you also find **Check for updates** and **What is new**. Of every version you first see the most important lines. **See more** opens the rest, and from 1.17.0 on every single change, sorted by area. That list is only in English.

What happens after **Update now**:

1. The app downloads the new version and compares its checksums. Usually this is about 2 MB. Only if Python or the overlay has a new version, it is the whole package.
2. It copies your data files to `archive\backups\before <version>` of each character and keeps the replaced app files in `_update`.
3. It replaces its own files and restarts. Character folders, settings, images and game data are not touched.
4. If the new version does not answer within 90 seconds, the old files come back and the old version starts again. The same happens at the next start if the PC is switched off during step 3. You can then start the update again.

**If the app does not start any more** because the PC was switched off during an update from 1.12.1 or older, download the newest version from GitHub again and unpack it over the folder of the app. Your characters and settings stay.

If you cloned the repository with Git, the app only tells you about new versions. Use `git pull` then.

## Self-test

Click **Self-test** in the Settings tab. The app checks the game log, the language of the game, copying items, the overlay and its key, the game data, the passive tree, whether it can write into its folder, and whether the AI is ready. ✓ works, ✗ does not, and – means there is nothing to say yet. Below each problem you read what you can do.

**Text for a bug report** contains the versions, these results and the last error messages, in English. Names of characters, your Windows name, folders, addresses and keys are taken out. Read it, then click **Copy for a bug report** and paste it into the form on GitHub. Nothing is sent by the app itself.

## Your files

All files are plain text and stay in the folder of your character. Once a day the app copies them to `archive\backups\daily` and keeps the last 14 days.

If a file with the ending `.json` can no longer be read, for example after a power failure, the app puts the newest backup in its place at the next start and tells you. The damaged file stays next to it, with `damaged` in its name. The settings and the list of the characters are treated the same way, their backups are with those of the characters.

<details>
<summary>All files</summary>

| File | Content |
|---|---|
| `character.json` | Level, act, quests, base attributes, values from the character panel |
| `gear.txt` | The items you wear |
| `drops.txt` | New loot |
| `kept.json` | Items you keep in your stash, with the reason |
| `stash.json` | Currency, runes, essences |
| `skills.json` | Skill gems and their supports |
| `passive-tree.json` | Current tree and targets |
| `at-last-sync.json` | Your character when you last read the character panel, to check the numbers of Path of Building 2. Only if they are switched on |
| `goals.json` | Your goals |
| `knowledge.md` | Build rules and game knowledge the AI gets with every question. You can edit it. The app shows the rules that came with it in its own language and sends them to the AI in English. Your own lines stay as you wrote them. |
| `guide.txt` | The text of your guide |
| `guide-gear.json`, `guide-gems.json` | What the guide recommends for each act |
| `before-build-file.json`, `before-pob-code.json` | What the last import has replaced, for **Undo** |
| `search-strings.json` | Saved search strings |
| `deaths.json`, `maps.json`, `endgame.json` | Deaths and what the Death Summary said, map runs, endgame checklist |
| `patch-status.md`, `patch-status.json` | Summary of the patches and what has been evaluated |
| `history.md` | What happened when |
| `ai-history.md` | All answers of the AI. A comment below an answer has its verdicts, for the app |
| `images\` | The last screenshots you let the app read. Older ones of the character panel are in `archive\` |
| `archive\` | Archived loot, old items and backups |

</details>

Next to the character folders are `armory-profiles.json` (list of characters) and `armory-settings.json` (AI and language). API keys are not stored there but encrypted in `%LOCALAPPDATA%\PoE2-Armory`.

## Command line

Open the folder of the app in the Explorer, type `cmd` into the address bar and press `Enter`. Then run `"Start Armory.cmd"` with these options, for example `"Start Armory.cmd" --game-log "D:\Games\Path of Exile 2\logs\Client.txt"`. Paths need the quotation marks. `"Start Armory (console).cmd"` takes the same options and shows all messages.

| Option | Effect |
|---|---|
| `--port 8737` | Use another port, from 1 to 65535 |
| `--folder NAME` | Open the character in this folder. A whole path works too |
| `--base PATH` | Folder that contains the character folders |
| `--game-log PATH` | Path to the game's `Client.txt` |
| `--no-browser` | Do not open the browser |
| `--no-overlay` | Do not start the overlay |
| `--no-logger` | Do not watch the clipboard |
| `--offline` | No automatic downloads and no check for updates |
