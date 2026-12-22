# Check of PoE 2 Armory 1.12.1

The calculations are right except for three open points below: 290,000 numbers of the app agree with a second program, and the 10,292 damage numbers of the demo character are the same here as on your Windows. The weak side was what happens when something goes wrong or two things happen at once: an item, passives or a daily backup could be lost. That is repaired on this branch, together with everything else that had one clear solution, in 73 commits. Two ways to lose data are left and need [your decision](#what-you-have-to-decide), a damaged character file and an interrupted update. I would release this after one run of the tests on Windows and a look at the private security findings.

Lines are those of this branch. Python files are in `_app/`, `.js` and `.css` in `_app/static/`, `.lua` in `_app/path_of_building/`.

## Findings

### Still open

They change what the app does, need knowledge of the game or a new text, so I left them alone. The worst first.

| What happens to the player | Where | How to see it | Proposal |
|---|---|---|---|
| **A damaged `character.json` is replaced by an empty one at the next start, without a word.** Level, quests and goals are then only in the daily backups | `server.py:133`, `server.py:876` | Cut the file in half, as after a power failure, and start the app | Decision 1 |
| **An interrupted update leaves old and new files mixed,** and nothing repairs it | `updates.py:213` | End the app while it copies: 14 new and 26 old files | Decision 2 |
| **Quality from catalysts does not count in totals and comparisons.** In the damage numbers it does now | `poeitem.py:288` | A ring with “+100 to maximum Life” and 20% quality counts as 100 | Decision 3 |
| **Passives behind a point of one weapon set are offered for both sets.** 1,770 of 4,955 ways in four such characters. The numbers for the other set are too good | `tree.py:371` | Set a point for set 1 only, look at “Strong notables nearby” | Offer them for this set only |
| **Mana and Energy Shield are estimates after a change of gear, but look like facts.** At worst 559 Mana instead of 627 and 415 Energy Shield instead of 251. Life is within 9 | `poeitem.py:577` | Enter the character panel, then equip an item with Intelligence | Add 2 Mana per Intelligence and 4 per level, and write “estimated” there, as in the Endgame tab |
| The Abyssal Lich cannot be chosen, a second form of the Lich with 13 other passives | `tree.py:138` | Look for it in the setup | Offer it as an ascendancy of its own |
| Items with a catalyst or a hybrid modifier from an export code read by 1.12.1 stay a little wrong. A second import says “Nothing has changed” | `pob_code.py:403` | Import the same code again after the update | Say it in the changelog, see below |
| Modern design below a width of about 600: the buttons at the top right, the target of the tree and “Add” are off the screen. The app's own window starts at 900 | `modern.css` | Make the browser window narrow | Let the header wrap, as in the classic design |

### Fixed

Each has a test that failed before, except for one translated message. The worst first.

| What happened to the player | Where | How to see it in 1.12.1 | Commits |
|---|---|---|---|
| **“Undo” overwrote the target of the guide** after you had deleted a target of your own | `server.py:4451` | Demo: make a target, change it, delete it, “Undo”. The target of act 3 has 1 of 58 passives left | `de7443c` |
| **Clicks in the passive tree were lost,** also weapon sets and attributes, if a picture, the game log or another window changed it at the same moment, or if one save failed | `tree.js:239`, `server.py:4458` | Two windows with random clicks: 1.12.1 lost something in 30 of 30 runs, now none in 420 | `a606ca9`, `e7957c8`, `9943c69`, `2521de7`, before them `51da047`, `1d55cae`, `cb8ff43`, `b2cfea5`, `ae686d5`, `90d8cd2` |
| **A click in a target replaced the whole target of another character** if the character had changed in another window up to 2 seconds before | `server.py:4458` | 3 passives became 131. Now only the clicked one is added | `a606ca9` |
| **An item was gone** if a file could not be written while you equipped, kept or sold it or used “Undo” | `server.py:3637` | Full disk, “Equip” in the stash. 812 cases tried, nothing is lost now | `1599609`, `d97b9e1`, `bef7a82`, `4fead9c`, `ee4407f` |
| **The app did not start, or the weapon was gone,** after an editor had saved a file in another encoding | `translation.py:45` | Save a file with one “ü” as ANSI, or `gear.txt` as “UTF-8 with BOM” | `3e622af`, `9b982e3`, `881498e`, `c23f0d6` |
| **An interrupted daily backup counted as done** | `server.py:4637` | End the app during the backup | `34a68aa`, `c1d26f8`, `6ee66ad` |
| **The verdict of another item was shown,** such as “Equip” for one to put away | `ai.py:901`, `server.py:1069` | The AI writes “**Equip** instead of Murky Loop” about the crown and “**Discard:** Murky Loop” below: the loop shows “Equip”. 7 items in 6 of my 40 real answers, now none. Of 4,446 verdicts in made-up answers 410 were wrong, now 7 | `a8cc68c`, `f0bc356`, `6d0ad7d`, `ab34a32`, `bd4d70d`, `974d640`, `9767968`, `5f4905f`, `781ffdb`, `8e0ca50`, `20b48f4`, `cd6b0aa`, `abd3c76`, `2efc497`, `81fe466`, `fc2486f` |
| **No damage numbers at all** for Invoker, Warbringer, Gemling Legionnaire and Lich, in some cases with four charms, after some export codes, and soon with a newer LuaJIT | `tree.py:251`, `pob_calc.py:613`, `window.lua:41` | Choose “Brute” as ascendancy, open the loot tab | `5e07831`, `fd10a67`, `b22eb3b`, `837e639`, `cd618ef`, `d06c99a` |
| **Wrong damage numbers:** no catalysts, skills of items and passives not exchanged, and the old version after an update of Path of Building 2 | `pob_calc.py:235`, `pob_calc.py:544` | Compare two items of which one grants a skill | `fc262c3`, `c51afe3`, `cb36999` |
| **Modifiers did not count:** below `{ Corruption Enhancement … }` and `{ Enhancement }`, “Has +2 Charm Slots”, and 134 of 5,782 texts of a Portuguese game | `poeitem.py:16`, `game_language.py:129` | Copy a corrupted ring with an enhancement | `2bdf7e7`, `4e21da6`, `5a6e2ef`, `c1a986a`, `65e4cc9`, `165c8d1`, `0bb3338` |
| **The app hung** with some search strings, item texts and price notes | `search_builder.py:341` | Paste `"(.*)*x!"` into the search, copy an item with the note `~b/o 1/0 divine` | `bec8263`, `e60237c`, `46974dc`, `70a0f7a`, `976737e`, `8044313` |
| **No level-ups** in an English game with an ascendancy of several words | `server.py:277` | Log line “: Name (Blood Mage) is now level 41”. I know its form only from your tests | `5997aee` |
| **No new game data and updates** until the next start after one error | `server.py:2384`, `server.py:4810` | One file that cannot be saved | `fe8460c`, `3ad77da` |
| A text ran over the arrow in the Skills tab, modern design | `pob-more.js:180` | “Rapid Casting I”, no guide | `7a9c197` |
| Wrong or missing messages, for example “The class of your character is not known yet” or “Illegal trailing comma …” | see the commits | | `464dee7`, `19760f0`, `88171b5`, `4ab929b`, `53c4a74`, `fdfe3ac`, `f1f9281`, `cf6b9c6` |

Reviewers that only had the code went through my fixes seven times and found real mistakes in them. The worst: clicks lost after a failed save (`90d8cd2`), and “Discard” for waystones the AI wanted to run (`ab34a32`). The confirmed ones are fixed, so some later commits repair earlier ones. The last four, `abd3c76` to `fc2486f`, answer the seventh look, and nobody but me has read them. They are only about reading the verdict.

6 security findings, see the private file.

### Questions to the AI

40 answers, 20 from each model. No price, no chance, nothing invented; every number I checked is in the question, and the verdicts can be defended. An instruction hidden in an item, a wrong claim of the player and an item for the wrong class did not mislead either model.

| What I saw | Where | Better |
|---|---|---|
| **5.5** says in 5 of 16 answers that the numbers of the kept items are “the same as before”. The question has no old numbers, and its history shows new runes since then. **5.6:** 0 of 15 | `server.py:1173` | Decision 4 |
| **5.5** proposes a second desecrated modifier for the same item in 3 answers, **5.6** in none. The app knows that only one is possible: `gamedata.py:744` | `templates/knowledge.*.md` | “An item can only have one desecrated modifier” |
| **Both** say that the app shows no Spirit. The question about the skills asks for it, but has neither your Spirit nor what the gems reserve | `server.py:4373` | Add both, the app has them |
| Every comparison is for one item alone. Two new items can each be fine and together break a requirement. Both models noticed it by themselves | `server.py:2401` | “Each comparison is for this item alone” |
| Without a guide, the question about kept items tells the AI to look at skills and passives that are not in it | `server.py:2589` | Leave the sentence out there |
| The note of a seller is in the question three times | `server.py:5048` | Once, and only with known currencies |

Small slips of **5.5**: it calls Thunderstorm the lowest damage skill (Ravenous Swarm is lower) and says no requirement is at risk, although new boots without Dexterity would cost Grim Shroud. 5.6 names that.

### Suspicions

Not reproduced, they need Windows: saving fails while the app reads the same file (`server.py:119`) · a character cannot be called Con or Nul (`characters.py`) · with Claude Code from npm the rules for the AI end after their first line (`ai.py:367`) · a folder with `[` in its name keeps the old overlay open during an update (`server.py:4613`).

### Small things

- **Tree:** clicks are lost if you close the page within 0.7 seconds, and end up in the other character's tree up to 2 seconds after the character has changed in another window · “Undo” of a picture does not bring back level ranges, order and notes of a build file · “Strong notables nearby” jumps down by 150 pixels when the numbers arrive · the tooltip does not say that its numbers are calculated (`pob-more.js:167`), every other place does
- **Items:** “Undo” of a copied item does not put it back into the loot list · maximum resistance is always 75%, also with “+1% to maximum” (`poeitem.py:55`) · “Amuleto Distorcido” is the Portuguese name of two bases, the app takes the second · two items of the same name in one check both get the verdict of the first · “all others” in an answer only counts in English and German, “**Discard:** the rest” and a heading “Discard” above several items not at all: then there is no verdict in the loot list · lines before the first header of `gear.txt` disappear
- **Texts:** “skills for Act 7” in the endgame (`skills.js:97`) · “6,6 GB” with a comma in English (`ai.py:209`) · “Newest patch: unknown … Up to date” before the first check · “'str' object has no attribute 'get'” for some damaged AI answers · no word in the loot tab if the folder of Path of Building 2 is gone
- **Layout:** the last stash tab sticks out by 18 pixels between 950 and 980 (`modern.css:272`) · the buttons of the two import dialogs are cut off below a height of 580 (Russian 640)
- **Search:** “Copy” within a quarter of a second after typing takes the old string
- **Keyboard:** of 754 controls only the stash slots, the rows under “What next?” and the passives need a mouse. The field that asks for the name of a target has no label (`dialog.js:56`)
- **Code without effect:** 3 unused entries in each language file, `docs/images/advisor.webp` and `endgame.webp`, 5 names and 3 variables in the style sheets, a wrong comment about `takt()` in `overlay/main.js` and in `updates.allowed()`

## What you have to decide

1. **A damaged character file.** Put it aside, start with the newest backup and say so? I would, and also use `fsync` when saving.
2. **An interrupted update.** Go back to the old version at the next start and try again? I would.
3. **Catalysts.** Does the game show a modifier before or after the increase? Path of Building 2 says before. Compare your character panel with and without such a ring. If it is “before”: `git apply check/catalyst.patch`, it has tests.
4. **The question about kept items.** An old verdict does not lead to wrong ones: after a change of gear all 4 answers were right. But see 5.5 above. With the following wording none of 6 answers claimed that, all were right and named the number that had changed. I would take it (`check/cases.json`, `kept-proposal`):
   - instead of “Your last assessment: …”: “What you said on 2026-12-18 08:52, before the gear changed, so its numbers may be out of date: …”
   - in the task: “Judge every item anew from the comparison above, as if you had not said anything before. Only then look at what you said earlier: if the verdict is another one now, name the number that has changed. If there are numbers of Path of Building 2, name the most important one.”
5. **The default model** is 5.5 (`ai.py:47`). All mistakes in the answers are from 5.5, and it took 52 seconds for one, 5.6 took 22 (median). I would change it.
6. **Charm slots from the belt.** The guide (`docs/guide.md:191`) and the rules for the AI say one or two, Path of Building 2 up to three. Which is right?
7. **Desecrated modifiers.** Only one for each item, also on gear you wear? Then the rules for the AI should say it.

## What was checked

The checking programs had to find planted mistakes first.

| Part | How much | Result |
|---|---|---|
| Tests | 574 tests, 467 of them from 1.12.1. Also without a network, and the 58 for Path of Building 2 with the real program | All pass |
| Texts from outside | 102,000 damaged or odd items, codes, AI answers, log lines and search strings | Nothing hangs, no unexpected error after the fixes |
| Files | 18 data files damaged in 5 ways, a full disk in 812 cases, the app ended at every step of the backup, 495 requests at once while 240 items were copied | Nothing is lost after the fixes, except `character.json` |
| Own calculations | Added up again by another program: 1,435 items, 4,000 comparisons, 290,000 numbers | 0 wrong |
| Against Path of Building 2 | 57 characters with 798 values, 1,088 base items, 7,803 modifier tiers, 4,241 effects of runes | The same, except for Mana and Energy Shield above, “Idol of Silk” in a buckler and the required level of 29 bases |
| Languages of the game | 9 tables with about 5,700 texts, 2,700 whole items | Right after the fix for Portuguese |
| Damage numbers of the demo | `check/numbers.py` against your numbers from Windows | 10,292 values, 0 different |
| Damage numbers of others | One item or passive exchanged against loading everything again: about 1,060 cases, 16 characters | 1 different, the passives of a weapon set above |
| Percentages | 161 calculated by hand from raw values | 0 wrong. Every list says that it is calculated and what is left out |
| Export codes | 6 characters with 54 items | Every item, passive and quest arrives |
| Path of Building 2 fails | Killed, hanging, damaged, updated, moved, too old: 9 cases | Never an old number, back at the next try. Loading takes 0.5 to 1.3 seconds |
| Interface | Every tab, 13 dialogs, 14 setup pages, both designs, browser and overlay page, with and without AI and Path of Building 2, 380 to 1600 pixels: 7,400 measurements. `layout.py` in all ten languages. I looked at a picture of every tab, dialog and setup page | No error on a page. What is cut off is in the lists above |
| AI | 40 of 40 requests: 12 checks, 13 about kept items, 3 skills, 3 full checks, 9 questions, in 7 languages | 541 numbers compared by a program, the rest by hand. The app reads all 171 verdicts right |
| README and guide | 57 links, 136 names of buttons, all numbers | Right after `6d5b5ae` |
| Connections | Network blocked and written down, every action | Only the addresses in the README, none with `--offline` |
| Package 1.12.1 | Both zip files against the tag and the manifest | The same, licences inside, no private data |
| Keys and input | 89 answers and all files searched for API keys, every call of Windows in the code | No key anywhere. The app sends no key and no click to the game and reads no memory |

One of my helpers downloaded the public passive tree of Grinding Gear Games twice (7 MB each), although it was told not to use the network. Nothing was sent.

## What could not be checked here

This machine has Linux, Python 3.13 and no game. On Windows:

| What | How |
|---|---|
| All tests with Python 3.14 | Open a draft pull request for this branch, then `tests.yml` runs. Here I only made sure that nothing is used that Python 3.14 has removed |
| Three of the suspicions | `python check/windows.py`, ten seconds |
| `claude.cmd` from npm | `npm install -g @anthropic-ai/claude-code`, take the other one out of the PATH, check an item: is the verdict in bold? |
| The overlay on top of the game | Copy an item, press the hotkey, click through the card, switch to another program and back |
| Catalysts, enhancements and Portuguese texts as the game copies them | Copy one item of each kind, compare the loot tab with the game |
| Installing an update | Set `VERSION` to 1.12.0 in a copy of the folder, start it, “Install update” |
| Path of Building 2 with its own `lua51.dll` | Choose the real folder and look at the numbers |

Not checked at all: real answers of other providers (OpenAI, Gemini, Mistral, OpenRouter, Ollama), only their code and tests · a new build of the package · the app running for many hours · how good the translations are, only that they are complete and fit · parts of the two style sheets.

## Lines for the changelog

**Important**

- **Invoker, Warbringer, Gemling Legionnaire and Lich** now have their real names. If your ascendancy is missing after the update, choose it once in the setup
- **Export codes:** import your code once more if an item has a value “per second”. Copy items with a catalyst once more in the game
- **Portuguese game:** copy items with a line “menos” once more

**Fixed**

- Passive tree: clicks are no longer lost, and “Undo” only takes back its own step
- Nothing is lost any more if a file cannot be saved, for example because the disk is full
- The app starts although a data file was saved in another encoding
- An interrupted daily backup is made again
- The verdict of the AI is shown at the right item
- Damage numbers count catalysts and the skills of items and passives. They also work with four and more charms, after an update of Path of Building 2 and with the next version of LuaJIT
- Modifiers from corruptions and enchantments and “Has +2 Charm Slots” count
- Search strings, price notes and long item texts can no longer stop the app
- Level-ups of ascendancies with several words are noticed in an English game
- New game data and updates are looked for again after an error
- Several messages say what is really wrong
