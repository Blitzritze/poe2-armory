# Changelog

What has changed for players, newest version first. The app shows this text before it installs an update, and under **What is new**.

<!-- For every version: ## 1.2.3 (2026-12-31), a short text if there is something to say, then any of
### Important, ### New, ### Changed, ### Fixed, ### Known issues with a list. Other headings are not shown. -->

## 1.21.0 (2026-12-31)

### New

- **Holidays:** the modern design has effects behind the page on a few days of the year: fireworks at New Year, petals and eggs at Easter, bats and pumpkins at Halloween, filled boots for St Nicholas, and snow and lights at Christmas. They stop while another window is in front, such as the game, and **Effects on holidays** in the settings switches them off

## 1.20.1 (2026-12-31)

### Fixed

- **Export codes and build files:** one with content that the game cannot have written no longer blocks the app. Such lines are left out
- **Build files:** level ranges written backwards, such as 60 to 50, are read. Until now the skill, item or passive was never shown
- **Passive tree:** a passive that a guide gives to both weapon sets no longer stands under set 2 in the final tree
- **Restart:** a page that is still open goes on after the app was restarted. Now and then it said that the app is not running

## 1.20.0 (2026-12-31)

### Important

- **All quests** in the Campaign tab showed wrong acts and “Act 1” as a reward, and many quests were missing, because poe2db.tw has changed its page. The list is right again, and your ticks are still there
- After this update the app loads the game data once more, which takes about two minutes. The bar at the bottom right shows how far it is

### New

- **Third ring:** if you have allocated the notable Unfurled Finger, the third ring has its own slot and counts everywhere
- **Quests of the endgame:** 18 more quests with a reward are listed under **Endgame** in the Campaign tab
- **Copied characters:** if you copy the folder of a character into the app's folder by hand, the list of characters offers to add it

### Changed

- **Names and marks:** every field and button has a name for screen readers, and what is chosen in the settings has a ✓ and not only another colour
- **Recommended supports** in the Skills tab: a higher tier counts as there, and for a lower one you see which tier you have
- **Parts of a skill** such as Fissures have the name of your game
- **Messages about errors** say in plain words what went wrong, for example without a connection or with a full disk

### Fixed

- **Stash:** you can type amounts such as `1.234` or `1,234`, and the app says so if it does not understand one. The list is sorted by the names you see
- **Changing the character in the game** while the AI is answering: the app follows as soon as the answer is there, and what you copy meanwhile goes to the new character
- **Overlay:** `Esc` closes open suggestions first and the overlay after that. The window stays where you have moved it, also over a taskbar at the top. Keys have the names of your keyboard
- **Loot:** prices of market offers name every currency. An item for an empty slot is better and no longer only mostly better. Lower attribute requirements are listed once
- **Endgame:** the checks name the ascendancy trial that really comes next, a higher maximum of your resistances, and say so if the app knows no gear yet
- **Crafting:** the Raven-Touched Shard is offered for helmets, and a rune shows what it gives in this item
- **Damage numbers** are calculated again if you update Path of Building 2 while the app is calculating. Two uniques that give more than the bar in **What to look for** can show say “at least”
- **Passive tree:** passives that cost no point are no longer suggested, and the lists show every value of a passive
- **Search strings:** a string you paste only becomes clicks if it still finds the same. The builder says so if a modifier never reaches your number
- **What killed me?** also reads pictures taken with another brightness of the game
- **AI:** questions are shortened to what a small local model can take. A key you have typed stays in its field until you save it. Names in the plural are translated in answers
- **Languages:** 26 items and 172 skills have their name in your language now. Bases with the same name are told apart. +1 from the corruption of a gem is told from your gear where the text allows it
- **Keyboard and narrow windows:** the focus stays where you were after a click, and nothing is cut off in windows below 480 pixels
- **Archive:** new entries appear while the tab is open, and dates of another year show the year
- **Start:** **Start with Windows** still works after you have moved the folder. Two apps on one PC never use the same characters at once. Wrong start options are explained
- **Updates:** a new version is no longer taken back because its first start ended early, for example because no port was free. Files left over from an interrupted update are removed

## 1.19.0 (2026-12-30)

### Important

- After this update the app loads the game data once more and calculates the numbers of Path of Building 2 again. The bar at the bottom right shows how far it is

### New

- **Keyboard:** gear, stash and the lists of the passive tree work without a mouse. `Tab` leads there, the arrow keys move, `Enter` and `Space` click
- **Runic Ward:** wherever the app shows what an item, a passive or a craft changes, it also says how your Runic Ward changes

### Changed

- **The damage numbers** are there about twice as fast after a new item. If your PC has too little free memory for them, the app says so and tries again by itself
- **Questions to the AI:** three are answered at a time, further ones wait in line. The rest of the page keeps working, and closing it loses no answer
- **The AI knows more:** your goals, your Spirit, which supports exclude each other, what the next points of your passive tree do, and the words of your game for everything you ask about
- **The list of models** is asked for once a day at most, and when you click **Load models**
- **What next?** in the Passive Tree tab names passives of your ascendancy only as long as you have points for them
- **Setup:** a step you skip counts as finished, so the button in the header goes away. The Settings tab opens the setup again
- **Things without a slot:** the Stash tab shows everything you own that has no slot in the tabs of the game below them, with its amount
- **Hotkey of the overlay:** `Space`, `Enter`, `Tab` and other keys that the game needs are only accepted together with `Ctrl`, `Alt` or `Shift`. If you already use one, it stays, and the app tells you

### Fixed

- **Weapon sets:** if set 2 uses the same weapon or shield as set 1, it keeps it when you equip something else in set 1. A weapon for an empty first set is compared with your second set
- **Overwrite gear** finds the right ring, also after you have crafted on it
- **Loot:** an item goes to the character you had when you copied it. Shields are compared by their block chance and crossbows by their reload time. Clicks no longer get lost while the app is calculating
- **Way of the Stonefist:** this passive changes the text of your gloves, so gloves cannot be compared while you have it. The app says so instead of showing wrong numbers
- **Damage numbers** no longer disappear because of a single line of a rune. The app names the line that is not counted
- **Skills:** the Skills tab lists the skills of all your items, passives count in the level of a skill, and copying another tier of a support replaces the old one
- **Crafting:** the app knows the modifiers that runes and special bases add to the possible ones. Ranges of chances are narrower
- **Passive tree from the game log:** if you confirm or cancel several times with the tree open, the log does not always settle your points. The app now says so and names them instead of guessing
- **Editing the passive tree:** what the game refuses is refused here as well, and the tooltip says why
- **Quests:** a quest from your guide is listed only once, and the tab no longer waits for poe2db.tw
- **Map tracker:** the time stops when you quit the game inside a map
- **Waystones:** the search string leaves out what your build cannot take, and dangerous modifiers are marked in every language of the game
- **Languages:** the texts of the game load again in Spanish and Portuguese. History, archive, maps and items with quality have the names of your game. **Create with AI** understands wishes in Korean, Japanese, Chinese and Thai
- **Export codes and build files:** the higher level stays if the one in the code is lower. Names such as “50+ Million DPS” are no longer read as a level
- **Start:** if another program uses the usual address, a second start opens the app that is already running. Damaged settings are repaired from a backup. Options such as `--game-log` work with `Start Armory.cmd`
- **Updates:** if Windows refuses the new Python after an update, the app starts with the one from before
- **Patches:** the login page of a Wi-Fi no longer counts as “Up to date”

## 1.18.0 (2026-12-30)

### New

- **See more:** under **What is new** and before an update, you first see the most important lines. A click opens the rest, and from version 1.17.0 on also the complete list of every change. The list is only in English

### Changed

- **Claude Code with an API key, a Console account or a cloud provider** costs money for every request. The app counted it as signed in and said that there are no costs. It now asks you to sign in with your Claude subscription

### Fixed

- **Maximum resistances:** modifiers such as “+1% to all Maximum Elemental Resistances” count, from your gear and your passive tree. The app always stopped at 75%
- **Requirements:** without the values of your character panel, the app said that you cannot wear nearly every item, and told the AI so. It now says that it does not know your attributes yet. Passives and modifiers that lower requirements count as well
- **Two weapons at once:** two one-handed weapons can be different ones. The app also knows what Arcane Archery, Lord of the Wilds and Instruments of Power allow in your other hand
- **Changing the character:** a click right after the game log or another window had changed it went to the wrong character. Nothing is changed now, and the page shows the right one
- **Update values:** a field that you leave empty keeps its value. It used to count as 0
- **Screenshots of a guide** count for the act that is chosen on them. They used to count for the act you are in, and could take the place of your endgame target
- **Screenshots of the passive tree:** the app names the passives it can only guess because something covers them, and says if a JPEG may have lost some
- **Start:** if the app cannot start, for example in a folder it may not write to, a window says why
- **Small grey texts** are easier to read in both designs

## 1.17.0 (2026-12-29)

For this version, the whole app was checked once from start to end, feature by feature and in all ten languages. Most of what was found is small, but some of it was not. The most important corrections come first.

### Important

- The app loads the game data once more after this update. You can go on using it meanwhile, the old data stays until the new one is there

### New

- **Runic Ward** is part of the comparison of two items. It has a row of its own and counts as much as Energy Shield
- **All dangerous waystone modifiers have a rating**, also the desecrated ones such as “deal no damage for 3 out of every 10 seconds”. If the app does not know a modifier, it says so instead of calling the waystone fine
- **Ascendancy:** you only get it in act 2, when the setup is long finished. The app now takes it from the game log at your next level-up. **Edit character** under **More** in the Character tab changes it by hand, together with the name, class, act and game mode

### Fixed

- **Setting up an AI:** whoever had no AI yet could not set one up in the app. The buttons to install one, sign in and choose it were hidden, in the settings and in the setup
- **Updates:** if an update does not work, the app now says why and lets you try again. After a full disk, a PC that was switched off or a new version that does not start, you still have one complete version
- **Resistances:** comparing an item in the endgame took another 10% off. Values you enter count for the act they are from, and the app knows the towns of the last acts
- **Copied items are no longer lost** on a full disk, after a power failure or if the connection breaks off while the app is loading the language of your game. If an item cannot be saved, the app says so. One item with an unusual modifier no longer hides the whole loot list
- **Levels of your skills** count every line of your gear that raises them, only the weapons of one set, and what a corruption has changed
- **Passive tree:** Witchhunter, Abyssal Lich and passives that are different for your class are right. Passives that need others are only suggested when you can take them, and free ascendancy passives cost nothing
- **Following the game log:** points and quests are no longer left out after points without a connection, after two quests within an hour or after a level-up of somebody in your party
- **Crafting on staves and wands** only lists modifiers that this base can get, so the chances fit as well. A modifier from a bone or an essence rules out others of its group
- **Wrong modifiers for bucklers:** for a day after the patch, poe2db.tw had modifiers of weapons on that page. Whoever loaded the data then kept them. They are gone after this update
- **Search strings** find the skill of a wand, sceptre or staff and modifiers that the game writes in two ways, and light up fewer wrong items. The search builder knows the modifiers of Bloodvials. A string from somewhere else is kept whole, also beyond 250 characters
- **Market offers:** for a currency you have never copied in Stash mode, the app says that the stock is unknown. It used to count as “you have none”, so the AI advised against every offer
- **Comparison:** extra damage and slower casting count, and so do implicit, fractured and desecrated lines of items copied without Alt. For builds that only cast or only use minions, the damage of the weapon no longer counts
- **Damage numbers** also appear with items that make runes stronger, for a new character without gear and after a quest that you only ticked off. **Would add damage** names the support that has to go, and also has something for a free socket
- **Verdicts of the AI** are read far more reliably, in every language and however the answer is written. The message on top of the game names every item, and an answer always goes to the character you asked for
- **What killed me?** notices a window that lies on a bar, reads very small windows and shows the death from an older screenshot instead of the latest one
- **Map tracker:** 22 more maps start the timer, and a map keeps its name after a restart
- **Overlay:** it opens with exactly the key you pressed, also on German and French keyboards. The quest tracker is always on a screen you can see
- **Keyboard and screen reader:** every switch can be reached with Tab, and every button has a name
- **Setup and characters:** a character that was refused no longer blocks its name. Build files keep their weapon sets, and Olroth's Conviction and Enervation are read
- **Documents in OneDrive:** the app finds the language and the keys of the game there as well
- **Words of your game:** names in answers of the AI, currencies, tiers, quests, rewards and maps are called as in the game, and one thing has one name in all ten languages
- **Narrow and low windows:** far less sticks out or is cut off
- **If something cannot be saved,** the switch or the number goes back to what is really stored, and the app says why
- **The page stays usable** while pictures and texts are being loaded, and what you have just clicked no longer disappears for a moment
- **Ollama** ends with the app if the app has started it, and a model whose download broke off is no longer called ready

## 1.16.0 (2026-12-24)

### New

- **Updates of Path of Building 2:** if you use its damage numbers, the app now tells you when there is a newer version. After a patch of the game, only a new version has the new numbers, and until now you only noticed when you opened the program. You see it below the numbers in the Character tab and in the Settings tab, together with whether this version has already been tested with the app. The **!** on the Settings tab goes as soon as you have seen it. The app never updates Path of Building 2 for you

### Fixed

- **Reading a file while it is being saved:** very rarely, the app took the file for missing at that moment. Something could then look empty for a moment, and your saved search strings could have been replaced by the ones the app starts with. Now it waits until the file is there

## 1.15.1 (2026-12-24)

For patch 1.0.1 of the game. The app loads the new passive tree the first time it starts after this update. If you use Path of Building 2, update it as well: it knows this tree from version 0.28.0 on.

### Changed

- **Passive tree of patch 1.0.1**, with the new and changed passives
- **Version of the passive tree:** you see it below the tree and in the Settings tab under **Version and data**, also whether it is the newest one from Grinding Gear Games

### Fixed

- **A new passive tree was not always noticed.** The app now also finds versions that Grinding Gear Games publishes without marking them as a release
- **Old numbers in the passive tree** if you do not use the app in English: after a patch it can take a while until poe2db.tw has the new texts in every language. Until then the app shows the changed passives in English, with the right numbers
- **The ! on the Settings tab stayed** after you had read the note about the game data. Now it goes, and comes back when there is something new. A click on the note takes you to the details
- **Checks that failed** were easy to miss and were only repeated with the next game data. Now the Settings tab says so, and the app tries again every six hours and at the start
- **“Access is denied” in the check of the game data:** the app gave up when a file was in use for a moment. Now it waits and tries again

## 1.15.0 (2026-12-23)

An introduction for everybody who is new to the app. If you already use it, you find it in the Settings tab under **Version and data**, or the app asks you when you create your next character.

### New

- **Introduction for new players:** when you have created a character, the app offers you a tour, in the browser and in the overlay. It shows the whole app with an example character, so you see everything filled even if your own is brand new. You open everything yourself with a click. You can stop at any time, and start it again whenever you like
- **New features introduce themselves:** when you switch something on for the first time, for example the AI, Path of Building 2 or Vendor mode, the app explains it briefly. You can switch that off in the Settings tab
- **Try the messages on top of the game:** the tour shows you the level-up, the card of a copied item, a kept item that you can wear now, the answer of the AI and the quest tracker, also without the game

### Changed

- **First start:** the game data is loaded before the item images, so modifier tiers and the crafting help are there sooner

### Fixed

- **New patches for new players:** if you had never evaluated a patch, the app did not look for new ones, and the newest patch stayed “unknown”. Now it finds them, and **Evaluate with AI** starts with the newest version. In this case the game data is loaded again once
- **The card after copying an item** often only appeared for the first item after the start of the overlay. Now it appears for every one
- **Buttons that moved away when you clicked them:** **More** in the Character and Skills tabs and **What the AI knows about you** in the Advisor tab now stay where they are when they open

## 1.14.6 (2026-12-23)

The game data is loaded again once after this update, and the damage numbers are calculated again.

### Changed

- **More currency in the crafting help:** Bloodvials with every modifier they can bring, and for corrupted items the Orbs of Sacrifice and the Architect's Orb
- **Crafting help for unique items:** runes, sockets, the Divine Orb, the Vaal Orb and the Vaal Cultivation Orb
- **Ancient bones** are a step of their own, because they cannot bring the weak tiers
- **Damage numbers for skills from your ascendancy or an item**, for example Moment of Vulnerability, as far as Path of Building 2 knows them. A third weapon set, as with Manifold Master, counts too
- **What killed me?** compares the hits with the Life you had when you died, and says that one of many hits can still have been much larger

### Fixed

- **Orb of Alchemy:** the chances are more exact. Every new modifier rules out others for the next one, and the app only estimated that before
- **Reading a Death Summary:** pale pictures, as from a display with HDR, no longer give wrong shares. If the mouse pointer covers a bar, the app uses the numbers or asks for a new picture. Seconds and hits are only shown if they can be read without doubt
- **The same Death Summary twice** no longer counts as two deaths
- **What killed me?** in a narrow window: the bars fit and have the same scale
- **The loading bar** stays while you read its list, no longer goes back, and says if something has failed. A website that does not answer no longer holds up the start for minutes
- **After a change of the character** its own numbers come first, not those of the character before
- **Passive tree:** moving the mouse over the tree no longer asks for the same numbers again and again
- **Translations:** clearer words in Portuguese and Turkish, and no doubled dots while something is calculated
- **A shield or focus next to a two-handed weapon:** the app says that it is not possible, no longer offers **Equip** for it and no longer calls such a kept item better. After a click on it, the damage numbers were missing
- **Search strings without a guide or a build:** 36 of them also found items by the name of a skill. The app now loads the names of the skills at the start
- **More or fewer modifiers than usual:** the crafting help counts lines such as **+1 Suffix Modifier allowed**, from the rune Serle's Triumph or on rings and amulets such as the Gloam Ring
- **Orb of Alchemy on an item with a fractured modifier:** this modifier stays, and three new ones come
- **Divine Orb:** the crafting help also offers it for a normal item if the value of its implicit modifier can change
- **Runes and idols:** Idol of Silk is no longer there twice for bucklers, and internal names of the game are gone from the texts

## 1.14.5 (2026-12-23)

### Changed

- **Catalysts in the crafting help:** for a ring or amulet the app shows what each of your catalysts would make of its modifiers with full quality, and what that changes for your build

### Fixed

- **A second rune:** if an item has a rune and another socket is still empty, the app now offers your runes for it, also in **What to do next**. If the text of the item does not say whether a socket is empty, the app tells you to look in the game
- **Rings and amulets with quality from catalysts:** Life, resistances and the other values in your character include the quality now. Before, they were a little too low

## 1.14.4 (2026-12-23)

### Changed

- **Crafting knows nine more omens:** the Omens of Light, Putrefaction, Abyssal Echoes, the Sovereign, the Liege and the Blackblooded, both of Homogenising and the one of Catalysing. For the Omens of the Abyssal Lords it lists the modifiers they can bring
- **Omens you own** already stand in the folded line of the step they change, not only after a click
- **Forgemarks:** the app lists every modifier that can come, for a prefix only prefixes and for a suffix only suffixes. It also says where the Reforging Bench comes from and that you have to mark everything before you reforge the item

### Fixed

- **Traps** can have two sockets
- **Corrupted items:** the app offers runes for a free socket
- **Omens of Necromancy** are also listed if this side of the item is full. One of its modifiers goes then
- The remark “There are no chances here” no longer stands above steps that have some

## 1.14.3 (2026-12-23)

### Fixed

- **Patches that are not live yet:** the patch notes of 1.0.1 were out before the patch, and the app took it for the version of the game. Now it says when a patch comes. It uses the notes and loads the new game data once the game has it

## 1.14.2 (2026-12-23)

The new functions of 1.14.0 have been checked with many different characters, items and languages. This version corrects what turned up.

### Important

- **Search strings:** if you have saved one from the app in the game, please make it again and copy the new one. Some of them missed items or found wrong ones, in every language

### Changed

- **What to look for:** the first line of a slot is now about everything you wear, so it no longer recommends resistances that are already full. The list below it shows what a new item there should have
- **Life regeneration** now counts by how much of your Life it fills up. Before, it was often at the top only because you had little of it

### Fixed

- **Two weapon sets:** Life, defences and skills are calculated with the right set, also if you only have weapons in the second one. A sceptre is compared together with its focus or shield
- **Many items in the loot** no longer slow the app down, and Path of Building 2 needs less memory in the background
- **Crafting:** Ancient bones, Masterwork Runes, Perfect Essences, Divine Orbs and several omens are only offered where they work, and nothing is missing any more for an item that is full. Only what is certain is called 100%. If the app does not know what an omen does, it says so
- **What killed me?** Screenshots are read more reliably, and “What helps against it” no longer recommends resistances that are full
- **After a level-up** the message names the best kept item you can wear now, and only once. It also comes when the damage numbers take a little longer
- **Damage numbers:** skills that Path of Building 2 does not know no longer show the numbers of the default attack. The numbers stay when you change the character or switch them off and on again
- **Passive tree and guide:** if you change the character while a screenshot is being read, it no longer ends up in the other character. The app tells you to try again
- “Path of Building 2 is calculating …” no longer stays in a craft box after you have looked at another tab
- The loading bar goes away when the app is closed, and comes back when something is loaded again
- New texts use the words of your game in every language, and craft boxes are easier to read in a small window

## 1.14.1 (2026-12-22)

### Fixed

- **Damage numbers:** if you switched them off and on again while the app was still calculating, it said for about 30 seconds that Path of Building 2 does not start. Now it goes on calculating at once

## 1.14.0 (2026-12-22)

The app now tells you what to look for, what you can craft with your stash and what killed you. All of it works without an AI.

### New

- **What you can craft with your stash:** under every item you see what your currency, essences, bones and runes can make of it, from certain to risky. Every random step lists all modifiers and tiers that can come, how likely they are, what you can lose and whether it can ruin the item. For what you wear it is in the **Character** tab, for new loot under **More**
- **Where the chances come from:** the game does not publish them. They are estimates of the community from poe2db.tw, measured in Early Access, and nobody can say whether they are still right. The app says so wherever it shows them. After this update it loads the game data again by itself, which takes about two minutes, and then the chances are there
- **What to look for:** the **Character** tab shows for every slot which modifiers would help you most, and makes a search string of them. This needs Path of Building 2
- **What killed me?** Take a screenshot of the Death Summary of the game and choose it in the **Campaign** tab. The app shows which damage it was, whether it was one big hit or many small ones, and what helps against it
- **Kept items you can wear now:** after a level-up, a message on top of the game names a kept item that is better than yours and only needed this level. It is also under **What to do next**
- **Everything is loaded at the start:** no tab has to load any more when you open it. A small bar at the bottom right shows how far the app is, and you can use it in the meantime

### Changed

- **The damage numbers are there at once** when you start the app again and nothing has changed. The first start after this update calculates everything once, which can take up to two minutes
- **While you play,** the app only calculates the crafting steps of items you open. It does the rest when you are out of the game
- **The AI gets the crafting steps and their chances** instead of general rules, and only recommends what your stash can really do

## 1.13.0 (2026-12-22)

**Please install this version.** Without it, runes, Soul Cores and idols are missing from the game data. The whole app has also been checked from front to back, and this version fixes what turned up.

### Important

- **Runes, Soul Cores and idols are back:** since 22 December, poe2db.tw sorts them into new lists. Older versions no longer find them, report hundreds of them as removed and leave the runes from your stash out of their suggestions. This version reads the new lists and loads the game data again once after the update, which takes about two minutes
- **Invoker, Warbringer, Gemling Legionnaire and Lich** now have their real names, and the damage numbers work for them. If your ascendancy is missing after the update, choose it once in the setup
- **Export codes:** import your code once more if one of your items has a value “per second”. Copy items with a catalyst once more in the game
- **Portuguese game:** copy items with a line “menos” once more

### Changed

- **Opus 5.6 is the new default for Claude.** In 40 real questions about gear, skills and kept items it made fewer mistakes than Opus 5.5 and answered faster. If you have chosen a model yourself, it stays
- **You see when the game data is old:** if poe2db.tw cannot be reached or has changed its pages, the app goes on with the data it loaded last. A **!** on the **Settings** tab and a note under **Game data** now say so, with the date of this data
- **Kept items are judged anew each time:** the AI no longer follows its last answer, and it names the number that has changed if it now sees an item differently

### Fixed

- **Damaged files:** if the PC is switched off while the app saves, a data file can become unreadable. The app then started with an empty character. Now it puts the newest backup in its place and tells you
- **Interrupted updates:** if the PC is switched off while an update is being installed, the next start puts the old version back, and you can start the update again
- **Nothing gets lost** if a file cannot be saved, for example because the disk is full or another program has it open. This goes for equipping, keeping and selling items and for “Undo”
- **Passive tree:** clicks are no longer lost if the game log, a picture or another window changes the tree at the same moment. “Undo” only takes back its own step
- **Damage numbers:** catalysts and skills that come from items or passives now count. The numbers also work with four and more charms and after an update of Path of Building 2
- **Passives behind a point of one weapon set** only count for this set. The app now says so in the list and in the tooltip
- Modifiers from corruptions and enchantments count, and so does “Has +2 Charm Slots”
- **Mana** goes up with Intelligence and with your level. Life, Energy Shield and Mana that the app has carried on since you last entered them are now marked as “estimated”
- The verdict of the AI is shown at the right item, also in long lists
- With Claude Code from npm, the AI now gets all rules of the app
- The AI knows that an item can only have one desecrated modifier
- Some search strings, price notes and very long item texts could stop the app
- The app starts although another program has saved a data file in a different encoding, and an interrupted daily backup is made again
- In an English game, level-ups of ascendancies with several words, such as Blood Mage, are noticed
- After an error, the app looks for new game data and updates again without a restart
- **Security:** the app is stricter about which files, links and texts it opens and shows
- Several messages now say what is really wrong

## 1.12.1 (2026-12-22)

### Changed

- **Opus 5.6 counts as tested:** it judged 37 real items five times each, nearly always like Opus 5.5, and made up no numbers. Opus 5.5 stays the default, you choose the model under **Settings**

### Fixed

- **Kept items with the damage numbers for the AI:** when you let the AI check your kept items, it now also gets what Path of Building 2 calculates for them. Until now it only got these numbers for new loot, although the app showed them for both
- If the AI sorts the items to discard by their kind, for example all gloves in one line, the app now recognises the verdict for each of them

## 1.12.0 (2026-12-21)

### New

- **All models of your account:** the app now asks Claude Code which models you can use, instead of offering three fixed ones. Opus 5.6, Sonnet 5.6 and Fable 5.2 are there, older ones too, and new ones will appear by themselves. The same goes for Mistral. With Google you also see the models of other companies that your account includes. Your choice stays as it is until you change it

### Fixed

- If a model is not part of your subscription, the message of the app says so

## 1.11.0 (2026-12-21)

### Changed

- **Nothing about an AI if you do not use one:** as long as none is set up, the app leaves out the buttons and texts that need one, also in the setup. The **Advisor** tab is called **Goals** then. As soon as you set up an AI under **Settings** or in the setup, everything appears. If you are only signed out, the buttons stay and tell you what is missing
- **The setup says what is worth it:** Path of Building 2 is strongly recommended, because one export code fills in almost everything and the damage numbers need it. An AI is recommended. Only your character is required, as before

### Fixed

- **A pinned overlay no longer covers other programs:** if you change to your browser or another program, it disappears, and it comes back with the game
- Some messages sent you to the Advisor to choose an AI, although it is in the **Settings** tab since 1.9.0
- In a small overlay, all steps of the setup fit into the list on the left without scrolling

## 1.10.0 (2026-12-21)

### New

- **The overlay makes room:** open your inventory, your character, your skills, the passive tree or the world map in the game, and the quest tracker, the card and a pinned overlay disappear. They come back when you close the window. The app takes the keys from the settings of your game, and you choose the windows. If you close a window with the mouse, press `Space` afterwards, because the app only notices keys. Switch it on in the overlay under **Settings**, it is off by default

## 1.9.0 (2026-12-21)

The app had become crowded, so the whole interface has been tidied up. Nothing has been removed.

### Changed

- **The loot answers first:** every item starts with one line, such as “Damage +5%, but Lightning falls to 38% in Act 4”, “Mostly worse” or “You cannot wear it”. Below it are only the most important values. **All numbers** opens the whole comparison
- **Kept items are a list** with one line for each item. Click it to see the reason of the AI and the numbers
- **Fewer buttons:** what you need less often is behind **More**, such as the wiki, the modifier tiers and **Archive all**
- **The character tab fits on one screen:** your gear on the left, your values on the right, and **What stands out** at the top, such as low resistances or attributes that are only just enough. Every resistance shows its value in the next act. The fields only appear when you click **Update values**
- **The campaign fits on one screen:** where you are at the top, one list of what to do next, and only your act is open. Finished acts and search strings take one line each
- **All settings are in one tab:** design and language, the AI, the overlay, the game log, Path of Building 2, updates and patches. Before, they were in five different places. The Advisor is now only about your questions, the answers and your goals
- **The tabs have names in the browser too:** in the modern design they are on the left, as in the overlay
- **Endgame** says first how many checks you pass, and the archive shows days instead of file names
- **The passive tree has one panel instead of five windows,** never longer than the tree: how many points you have used, and **What next?**, **Differences** and **Update tree**. A node is only listed once
- **Every skill is listed once:** one line with its supports, what they bring and the best suggestion. Click it for everything else. At the top you see whether your skills match the guide
- **Editing the tree** is behind **Edit** above the tree, so there is more room to look at it
- What you have opened stays open when the list is updated

### Fixed

- The corners of the overlay are really round now. Before, dark tips stuck out behind the round frame
- In the modern design the header fits into narrow browser windows

## 1.8.1 (2026-12-21)

### Changed

- If you do not use Path of Building 2, you see nothing of it in the passive tree and in the Skills tab any more. In the Character tab only one closed line is left, where you can switch it on

### Fixed

- If Path of Building 2 was installed but never started, the app stayed at “is starting” forever. Now it tells you to start it once, and goes on by itself afterwards

## 1.8.0 (2026-12-21)

The new numbers need Path of Building 2, a free program of the community, on the same PC. Without it the app works as before.

### New

- **Damage and the largest hits you survive:** The app can let Path of Building 2 calculate what an item changes. Every comparison then shows the change of each of your skills in percent and the largest hit of each kind that you survive, against normal monsters, a boss or a pinnacle boss. Your kept items show it too, and the AI gets the same numbers. Switch it on in the Character tab. There you also see your damage per hit, as in the skill window of the game, and what you survive now and in the next act
- **Passives and supports with numbers:** The passive tree shows what your next points change and which notables nearby bring the most for every point, on the best way there. The tooltip of every passive shows what gets better and worse, also the Mana cost, area and duration of your skills, names what Path of Building 2 cannot count, and the whole way to it lights up in the tree. The Skills tab shows how much damage each support adds and which ones would add more
- **Not enough points?** Click a passive to see what the way there costs. If you do not have the points, the app names the allocated ones you can most easily do without. It knows the limits of 123 passive points and 8 ascendancy points
- These numbers are calculations of Path of Building 2, not facts. **What is not included?** opens the list of everything it does not understand
- The numbers are checked first: Life, attributes, resistances and more have to be the same as in your character panel. If something does not match, the app tells you what it is and shows no numbers
- The app only reads the program files of Path of Building 2. Your builds in it are not touched

## 1.7.0 (2026-12-21)

### New

- **The AI knows which weapon a skill needs:** It is told for each of your skills whether it works with the weapons you wear, and also for skills you only name in a question. This helps smaller models most, which often do not know it

### Changed

- **A build is no longer required:** Only your character is. If you want the app as a quest helper, enter the name and the class, and you are done. Quests, passive tree, maps and search strings work without anything else. The comparison of items needs your gear and your character panel, but no build
- Without a build, the AI goes by your skills, your weapon and your passive tree. It says what it assumes and what its verdict depends on, instead of asking for a guide

### Fixed

- If the passive tree cannot be loaded, for example without a connection at the first start, the app says why
- **What the AI knows about your build and the rules** is now in the language of the app. A new character took it over from the previous one, also in another language and with older rules. What you wrote yourself stays as it is

## 1.6.0 (2026-12-21)

### New

- **Your whole character from one code:** If you use Path of Building 2, one export code replaces copying and typing. It fills in your gear with all weapon sets, flasks and charms, the character panel, the quest rewards, the skills and the passive tree. No AI is needed. The setup has its own step for it right after the overview, and in the Character tab you update your character in the same way. A link of pobb.in or pastebin.com works too, and so does the file of a build
- You see first what was recognised and what it replaces, choose what you want, and can undo it later. Weapons whose base has elemental damage of its own have to be copied in the game, because the code does not say how much

- **Overwrite your gear with a copy:** Click **Overwrite gear** below your inventory. While it is on, every item you copy in the game with `Ctrl+Alt+C` replaces the one in its slot, without a click in the loot tab. The old one goes to the archive. You choose the weapon set it is for. With two rings or several charms you can pick the other slot afterwards, and you can undo it
- The character panel shows armour and evasion in per cent after reading a code. They follow your gear and your level

### Changed

- In the setup, the quest rewards come before the character panel
- Skills without a known number of sockets no longer show “0 sockets”

### Fixed

- The setup counted quest rewards twice if you ticked them off after entering the character panel, so resistances, Life and Spirit were too high. If yours are too high, enter the values of the character panel once more and click **Apply**
- Choosing one of several quest rewards in the Campaign tab, for example Cold Resistance or Intelligence, was not saved. This has not worked since 1.2.0
- Items that are “Twice Corrupted” got suggestions for crafting, although nothing can be changed on them any more
- In the overlay with the classic design, golden buttons could not be read while the mouse was on them
- Magic flasks and charms had no picture if they were copied with `Ctrl+C` instead of `Ctrl+Alt+C`
- The English sentence about the gear mode in the setup was garbled

## 1.5.0 (2026-12-20)

### New

- **Answers of the AI next to the game:** Click ⧉ at an answer to open it in a small window of its own. It stays on top of the game while you craft, so you do not need the whole app. You can move and resize it, and the game keeps the focus. Open it while the AI is still thinking, and the answer appears there by itself
- **A message when the AI has answered:** If you have gone back to the game, it appears on top of it with the most important verdicts and a sound. You can switch it off under ⚙ in the overlay

### Changed

- Answers of the AI can be closed with ×

### Fixed

- The answer above the loot stayed there after you had kept, equipped or archived all the items it was about

## 1.4.0 (2026-12-20)

### New

- **Build search strings by clicking:** For the search field of vendors and your stash, without an AI. Choose items, rarity and modifiers with a least value, and the app writes a short search string in the language of your game. It suggests searches for your character, for example the resistances you need. You can change saved searches later or paste one from somewhere else and go on with it. You find it in the Campaign tab

### Fixed

- In version 1.3.0 with the modern design, you could not click the act, “Read screenshot”, “Reset” and “Apply” in the Character tab if the inventory was below them
- Targes and crest shields were not recognised as offhand, so the app did not compare them and you could not equip them. Tower shields and bucklers always worked

## 1.3.0 (2026-12-20)

### New

- **Weapon sets:** The app knows your second weapon set, and the third one of the Master-at-Arms. A new weapon or offhand is compared with every set it fits into, and the AI judges each set separately. If you use a two-handed weapon, the AI also gets the values for a one-handed weapon and an offhand as a pair. Your build decides what each set is for, for example two maces in the first and a shield in the second. If you set up your build by pasting a guide, repeat the step “Build” in the setup once so that the AI knows this. Switch between the sets in the inventory
- **See the result in the game:** After copying an item, a small card shows what gets better, what gets worse, your resistances now and in the next act, and warnings. No AI needed. If you ask the AI about an item and return to the game, its verdict appears there as well. You can switch the card off and choose its place under ⚙ in the overlay
- **What to do next:** The Campaign tab lists up to five steps for your character, each with its reason: missing resistances, a weapon far behind your level, empty sockets and charm slots, free passive points, open quest rewards and more. It works without an AI, and you can put a step off until later
- **Self-test:** One click under the palette icon checks the game log, copying items, the overlay, the game data and the AI, and says what to do if something does not work. It also writes a text for a bug report, without names, folders or keys

### Changed

- In the modern design, the inventory no longer has a large empty area above the gear
- Removed a leftover check that used PowerShell in the background once a minute. It looked through the running programs for one small script, which recorded the copied items before the app could do that itself. Both together would have saved every item twice. The check changed nothing and sent nothing, and the script was never part of a release, so nobody needs it any more
- The readme now answers whether you can get banned, what the app reads and writes, which addresses it contacts, and how to remove it

### Fixed

- If you fight with two weapons, a new one was only compared with your main hand. Now you see both hands, and weapon DPS is the average of the two
- A new bow was compared as if you took off your quiver
- When you equip a two-handed weapon, the offhand is taken off as well. Until now its values were still counted
- Sceptres can be compared and equipped in the offhand
- Giant's Blood: two-handed axes, maces and swords fit into one hand, and the higher attribute requirements count
- With `--offline`, missing images and the passive tree were still downloaded when you opened a tab

## 1.2.0 (2026-12-20)

### New

- **Your passive tree from the game log:** One click in the Passive Tree tab builds it from every point you have set with this character. You only need a screenshot if the log does not go back far enough
- **The tree can follow you while you play:** Switch on “Take over points from the game” there. A point you set in the game then appears in the app, and the overlay names the next one of your guide. This also works for points you set while the app was closed
- **Quests with passive points can be ticked off by themselves:** The switch is in the Campaign tab above the quest rewards

### Known issues

- Both switches are off by default, because the game log does not say whether you confirmed a change or cancelled it. The app asks when you take points back, and one click undoes the last change
- If you set a point, save it and take it back without closing the tree, it looks like a wrong click and the app leaves the point out
- The attribute you choose and the weapon set are not in the log. The app takes them from your guide or asks for the attribute

## 1.1.0 (2026-12-20)

### New

- **Nine more languages:** French, Spanish, Portuguese (Brazil), Russian, Korean, Japanese, Traditional Chinese, Thai and Turkish. The app uses the words of your game and switches to its language by itself. You can choose another one at the palette icon
- **Every quest of the game:** For each act, with rewards and what to do. The permanent rewards are complete now, and where you can choose, ★ shows what your guide takes
- **Up to six charms:** The app counts your charm slots: belt, quest, passive tree, rune and idol. If it is wrong, choose the number below your inventory. A new charm is only compared with the slots you really have

### Changed

- The warning “experimental, not tested” now only depends on the model. If the answers of the AI have not been tested in your language, the AI settings say so
- If app and game are in different languages, the app explains why names and modifiers stay in the language of the game

### Fixed

- Games in Thai: some names and modifiers contained leftover marks of the game, so the app did not recognise them
- Charm slots from the quest, from runes, idols and the passive tree were not counted
- A few words such as “Level”, “Notable” and “Inventory” were always in English
- Quest rewards: the second ascendancy trial was half English if your game was not in English
- **When the game changes:** An update of the app can now bring a new passive tree and changed quest rewards to the characters you already have. Your ticks stay. In saved trees, only points that no longer exist are left out
- If a source of the game data is down or sends something unexpected, the app keeps what it has and tries again later. Until now it could lose supports, names of areas or texts of gems that way

### Known issues

- An AI made the translations and nobody has proofread them yet. Found a mistake? There is a link for it below the languages
- The app cannot read a game in Turkish

## 1.0.2 (2026-12-20)

### New

- The setup has a step for the AI: choose a provider, install its program and sign in, or continue without an AI
- Claude Code can be installed from the app, and the app tells you when you are not signed in
- You can enter your build yourself. Until now the setup could not be finished without an AI

### Fixed

- Buttons that need an AI ended in an error when there was none. Now they say what is missing and lead to the choice

## 1.0.1 (2026-12-20)

### Fixed

- Deleting a character asks you to type its name first. Until now one click was enough
- The message that the character is in the recycle bin stays until you close it
- The overlay loaded twice after you switched or created a character. The setup of a new character started from the beginning because of that
- The update window could stay at “Downloading” although the new version was already running
- `SHA256SUMS.txt` next to the download can be checked with `sha256sum -c` on every system

## 1.0.0 (2026-12-19)

Hello Exiles! This is the first public version of PoE 2 Armory. It runs on your own PC, compares what you find with what you are wearing, and knows your build, your stash and your passive tree.

Something does not work, or you have an idea? Please [report it on GitHub](https://github.com/Blitzritze/poe2-armory/issues).

### New

- **Loot check:** Copy an item with `Ctrl+Alt+C` and see at once what it would change: Life, resistances now and in the next act, damage and requirements
- **Crafting help:** The tier of every modifier, what is still possible on the item, and which essences, runes and bones from your stash fit
- **Advice from an AI, if you want it:** A clear verdict with reasons that fit your build. It uses the subscription you already have, for example Claude
- **Overlay:** Press `F2` and the whole app opens on top of the game, with a small quest tracker next to it
- **Build import:** Reads the build files that many guides offer, with the passive tree, skills and gear for every act
- **Passive tree:** Your tree next to the one from your guide, with the next points to take. Both can be read from a screenshot
- **Skills and stash:** Your gems with their real levels, and all stash tabs with your amounts
- **Campaign and endgame:** Follows your act, area and level, reminds you of quest rewards, times your maps and warns you about dangerous waystones
- **Your language:** Play in any of ten languages. The app itself speaks English and German
- **Updates with one click:** The app tells you when there is a new version and what has changed. Your characters are backed up first

### Known issues

- Only Claude Opus 5.5 has been tested thoroughly. The connections to ChatGPT, Gemini and Mistral have not been tried with real accounts yet, and small local models often give poor advice
- If your game is not in English, waystones, level-ups and deaths have only been tested with imitated texts
- The overlay cannot appear over exclusive fullscreen. Use windowed fullscreen
- Windows can warn about the download, because the app is not signed
