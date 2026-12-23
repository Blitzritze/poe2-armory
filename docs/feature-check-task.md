# Task: check every feature, one after the other

Check the whole app (1.15.0) on a Linux server, feature by feature. A feature is finished completely before the next one begins. The player wants **everything checked that can be checked here**, so nothing is left out because it looks right, was checked before or is boring. Fix what is clearly broken, report the rest. This file, `docs/feature-check-report.md` and the folder `check/` are removed before anything is merged.

Nobody can answer questions while you work. Decide yourself, write down what you decided and why. This takes longer than one night, and that is fine: thorough counts, not fast. If you are stopped, a new session goes on from the table at the end.

## The list

`check/ledger.tsv` has everything there is in the app, about 4,300 entries: every function, table of fixed knowledge, address and control, every kind of question to the AI, every step of the tour, every file of a character, every sentence of the guide and the README, and the texts of every feature in ten languages. `check/ledger.py` keeps it, its start explains the commands.

- **A feature is finished when `python3 -X utf8 check/ledger.py open <number>` prints nothing.** The whole task is finished when `ledger.py` ends without an error.
- **Every entry gets a result with evidence:** what you did and how much of it, so that somebody else can do it again. Reading alone is only enough where nothing can be run, then the evidence says “read only” and why.
- Run `ledger.py update` after every commit that changes the app. What has changed since its check is open again, also in features that were finished. That is on purpose.
- The assignment to the features was made by a program. If something is in the wrong place, move it. If something is missing in the list, add it in `ledger.py`.
- Do not tick off in bulk to get done. An entry that is really still open at the end is no shame if the report says so. A wrong “ok” is the worst result of this task.

## Rules

- **Only the branch `feature-check`.** No push to `main`, no merge, no tag, no release, no change of issues. Push after every finished feature, and in between at least every two hours.
- **The repository is public.** Nothing about the server, its paths, its network or the account goes into commits, the list or the report. Never print the output of `claude auth status`.
- **Security problems that somebody could use** do not go into the repository, not even as a fix, a test or an entry in the list. Write them to `.work/private-findings.md`, a fix as a patch next to it, and put only “N security findings, see the private file” into the report.
- **AI requests only through `check/ask.py`.** It counts them and stops at 40. Do not work around it, do not raise it. No API keys, no other provider.
- **Fix** only what you have reproduced, is clearly wrong and has one obvious solution: with a test that fails before, one commit for each, message as in [CONTRIBUTING.md](../CONTRIBUTING.md). Wrong translations count as clearly wrong if the meaning is wrong, a word of the game is not the one the game uses, or the grammar is broken. Everything else is a finding for the report: changes of behaviour, design, game knowledge, questions to the AI, matters of taste, anything you are not sure about.
- Leave `VERSION`, `CHANGELOG.md` and the README pictures alone. Suggest changelog lines in the report.
- New or changed texts of the interface need all ten files in `_app/static/languages`, see [languages.md](languages.md).
- No code, texts or data of other projects, and no downloaded game data in the repository.
- Only the demo character, the example of the tour and characters you make up. Work on copies, never change `tests/demo` in place.

**Decided already,** do not change it and do not propose it again:

- The app calculates and never guesses. What it does not know stays empty or gets a mark. Fixed game knowledge is only compared and reported, never changed silently.
- No prices, and the AI does not estimate market values. The chances of crafting are estimates of the community from Early Access, and wherever they are shown, the note about it is visible.
- The sentence about Grinding Gear Games is never changed or translated. No automatic pictures of the screen, no key presses, nothing of the chat leaves the PC.
- Following the game log is off at first. Path of Building 2 is optional, its parts are hidden while it is off, and its numbers are marked as calculations. Only the tour shows them anyway.
- A belt gives one or two charm slots. Life regeneration counts by the share it fills up. The message after a level-up waits 40 seconds.
- Open questions about the game that nobody can answer here: whether Sanguar materials raise crafted modifiers (#24), runes in mirrored and sanctified items (#25), how much quality a single catalyst adds.
- Not wanted: a price check, an editor for loot filters, act guides, a timer for speed runs, another programming language.

**The machine:** 2 cores, 4 GB of memory, swap nearly full, no root, no npm. One heavy thing at a time: a browser, Path of Building 2, the complete tests. At most one subagent next to you. Keep everything in `.work/` (ignored by Git, up to 6 GB). Other programs and other Claude sessions run here: stop only processes you started yourself, by their number, never by name.

**Downloads:** the app loads game data from poe2db.tw. Load them once and keep them. No loops over their pages. If a website refuses programs, leave it alone.

**The game gets a new version while you work:** 1.0.1 comes on 2026-12-23 at 22:00 German time, its notes are on poe2db.tw already. Do not wait for it, use it. Nobody has ever watched the app during a real patch.

- **Before:** load the data at once and keep them as `.work/data-1.0.0c`, game data and passive tree. If 1.0.1 is out already when you begin, say so in the table and leave this comparison out. All checks use one fixed copy of the data, so nothing changes in the middle of a feature.
- **During:** the app of the long run is online and looks for patches every six hours. Write down what it shows and does: the announcement, the new version, loading the data again, what is still missing on the pages, the message if something contradicts the game.
- **After:** poe2db.tw often needs a few days. Look once a day whether the data are there, then load them once as `.work/data-1.0.1` and compare both. The features that come after that use the new copy. For those that are finished, check again what depends on data that have changed.
- A difference that only comes from the new version is no mistake of the app. That the app does not cope with it is one.

## Tools

| | |
|---|---|
| `python3 -X utf8 check/ledger.py` | The list, see above. `texts <feature> <language>` prints every text next to its translation |
| `bash check/pob_linux.sh .work/pob` | Path of Building 2, 0.27.0, as a folder the app accepts. Takes about a minute and 1.5 GB |
| `python3 -X utf8 check/numbers.py "$PWD/.work/pob" .work/linux.json check/windows.json` | All damage numbers of the demo character, compared with an installation on Windows. Expected: `10292 values, 0 different`, also for 1.15.0. The first run loads the game data |
| `python3 -X utf8 check/ask.py 5.6 kept` | One real question to the AI, see the start of the file. It knows every kind of question the app has. With `--dry` it only writes the question to `.work/ai/`, which costs nothing. Needs one run of `numbers.py` first |
| Test with the real Path of Building 2 | `mkdir -p .work/appdata; ln -sfn "$PWD/.work/pob" ".work/appdata/Path of Building Community (PoE2)"; APPDATA="$PWD/.work/appdata" ARMORY_POB=1 python3 -X utf8 -m unittest tests.test_pob_calc` |
| `tests/compare/compare.py`, `layout.py` | See [tests/README.md](../tests/README.md), with `--work .work/compare`. `--base v1.15.0` shows what your fixes have changed for a player |

New files in `check/` need `git add -f`, the main folder is ignored by default. `tests.test_deaths` needs numpy and Pillow, use a virtual environment in `.work/venv`, also for `coverage` and Playwright. **A tool that reports nothing proves nothing:** plant a mistake first and see whether it is found, for every checking program you write.

## The same steps for every feature

1. **Read** everything the list has for it, the code and the guide. Write down in your own words what it should do before you look at how it does it.
2. **Promises.** Every sentence of the guide and the README about it, tried out in the running app.
3. **Facts.** Every fixed table (`const`, `template`) against the loaded game data, the texts of the game or Path of Building 2. Say which source it was. What has no source here is a finding “not provable”.
4. **Logic and numbers.** A second program of your own, written from the rules and not from the code, against the app: many random cases and all borders you can think of.
5. **Trouble.** Empty, half, damaged and very old files, a full disk, no network, a website that hangs, two requests at once, two open pages, a change of character, of language or of a setting in the middle, undo, strange and hostile input, a new character with nothing.
6. **Interface.** Use every control at least once and see whether it does what it says. Every state: empty, little, full, waiting, failed. Both designs, browser and overlay page (`?overlay=1`), 380 to 1600 pixels (the overlay from 900), also low windows, with and without an AI and Path of Building 2. No error on the page, nothing cut off, nothing that jumps. Keyboard, focus and names for screen readers. Look at the pictures yourself.
7. **Languages.** Read every text of the feature in all ten languages: right meaning, the words of the game (compare with the game data in that language), the informal address, the same word for the same thing everywhere, placeholders in the right place. Then look at the feature in each language.
8. **AI.** Read its questions first (`--dry`): everything right, complete, without contradictions? Then real answers, as many as the table below allows. Check every answer against its question: only what is possible, only numbers from the question, no prices, nothing invented, and does the app read it right?
9. **What nobody has run.** Measure with `coverage` which lines neither the tests nor your programs have run (`ledger.py ran`), and the same for the scripts of the page with `Profiler.takePreciseCoverage` of the browser. Run what is left, or read it line by line and say so.
10. **Fix** what is clear. Let a subagent that only gets the code look at your fixes of this feature. Then all tests.
11. **Close.** `ledger.py update`, results into the list, the section of the feature in the report, the table below, commit, push. Only then the next feature.

## Parts

### 0. Baseline
Push once at the very beginning, for example the table below with this part as started. If that fails, say so at once and stop, the player may still be awake. Then all tests, once more without a network, the check of the languages, `numbers.py`, and the test with the real Path of Building 2. If a number is different, find out why before anything else.

Keep the data of the game as they are now, see above. Start the **long run** now and let it go on next to everything else, on a copy of 1.15.0: the demo character with the numbers on, two open pages, every few minutes copied items, changes of gear, level-ups and deaths through log lines, a change of character, undo, the tour. This one app may use the network, so that it sees the patch. Memory, threads, processes, open files, size of the data files and time for an answer every minute. At least 24 hours, it was never longer than 3 hours 20 before.

### 1. Setup, characters, imports
- The setup in every order, with every step left out, stopped and gone on with, as the first character and as another one. Its window with the tour comes once, and never for somebody who has answered.
- Characters: create, change, delete, put back, odd names (as folders of Windows: `CON`, dots, 200 characters, emoji, two that only differ in capital letters), change by a level-up or a death in the log.
- Build files: every form the guide names, made up from its description, and damaged ones. Export codes: the ones of the tests and at least 30 of your own from Path of Building 2, with every kind of item, against the program. Preview, choice, undo and what has been changed since.
- Screenshots: draw a character panel, gems and gear as in the game, also in other languages. Without an AI the app has to say what else is possible.

### 2. Items, comparison, card
- Texts of items as the game copies them, all classes, rarities and states, in all ten languages of the game, against the English ones. Every line of the modifier lists at least once.
- The comparison against your own addition: every slot, both and three weapon sets, two rings, two weapons, flasks, charms, requirements, resistances in every act, quality from catalysts, runes. The short answer and “better” against its own rule in the guide.
- Every mode (vendor, keep, stash, gem, overwriting gear), copying again, taking off, kept items, archive, undo, market offers. The card in the game for every kind of item.

### 3. Crafting
- Which steps are possible: independent reading of the texts of the currency for at least 10,000 random items. New since the last check and never checked by a second program: the nine omens, Forgemarks, free sockets next to a rune, catalysts, Bloodvials, Orbs of Sacrifice, the Architect's Orb, ancient bones, unique items, `+1 Suffix Modifier allowed`, corrupted items.
- What can come and how likely: against your own simulation, with the weights, tiers, groups and levels of the data. What it changes: against the finished item in the real Path of Building 2.
- The note about the chances: visible wherever a chance is, in both designs, all languages, narrow windows, the overlay and the questions to the AI.
- The game data themselves: is every page read completely? Compare the numbers of modifiers, bases, essences, runes and omens with the pages. Compare the data before and after 1.0.1: does the app show everything that is new, and does it cope with pages that change their form?

### 4. Character, weapon sets, damage numbers
- Totals, attributes, resistances with the penalty of every act, requirements, charm slots, what stands out, the values that are only estimated, reading the panel.
- Damage: exchange against loading everything for at least 1,000 random items, passives and supports, 15 characters of every class, all weapon sets. Changes of everything in the middle of a calculation. Kept results after every kind of change: never an old number.
- “What to look for” against a character who wears it, in every choice. “What is not included?” against what is really left out. Also the newest release of Path of Building 2, if there is one after 0.27.0.

### 5. Skills
- Recording in every order, supports of the wrong skill, twice, the skill of a weapon, levels with bonuses from gear, requirements. Every gem the data has. The comparison with a guide for every act and level range.
- The damage of every support against loading it, and the names and weapons of skills the player only names in a question, in all languages.

### 6. Passive tree
- All classes and ascendancies: allocate, take back, points of weapon sets, attributes, jewel sockets, the number of points at every level. The shortest way against your own search. Taking back never cuts the tree.
- The game log: at least 5,000 made-up sequences of clicks, confirmed, cancelled, closed, several characters, a log that starts anew. Reading a picture: drawn at different sizes and zooms, wrong and damaged pictures. A wrong tree is worse than none.
- Targets, level ranges, order, undo, editing by hand, moving and zooming the page, all tooltips.

### 7. Stash
- Everything that stacks, against the game data: is every tab complete, in the right place, with the right picture and name in every language? Amounts at the borders, copying in the stash mode, by hand, what crafting and buying take away.

### 8. Campaign, search strings, what killed me
- Every quest and reward against the data, choices of the guide, the tracker, areas and acts out of the log in all ten languages of the log. Every rule of “What to do next” with a character for and one against it.
- Search strings: every modifier in ten languages, finds its line and no other, 250 characters, reading strings of others, all parts of the builder.
- The Death Summary: drawn pictures in all sizes, wrong and damaged ones, the numbers, the advice.

### 9. Endgame
- Every modifier of waystones against the data: danger for each kind of build. The tracker with every order of areas, towns, deaths, a restart in the middle. The checks for maps against their own rules, the checklist.

### 10. Advisor, AI, archive
- What the AI knows: is every part of the question right and up to date for 20 different characters? What is shortened if it is too long, and does it say so? Verdicts in every form an AI could write them, in eleven languages.
- Every provider without a real account: programs that you replace by your own, which answer, fail, hang, are signed out, too old, or print something else. The questions, the cost warnings, that no key is passed on or logged, the list of models, the suitability test (only `--dry`, a real one takes 6 requests).
- The separate window of an answer, goals, history, archive, the knowledge files in all languages.

### 11. Settings, languages, introduction, overlay
- Every setting: does it work, does it stay after a restart, does it show what is really on? Both designs in all seven colours: contrast of every text, also of the marks for better and worse.
- The style sheets, never read completely before: rules without effect, contradictions, what only one design has.
- The tour from every chapter, stopped and gone on with, while the data still load, without a network, in all languages, with two open pages. The example never touches the real character. Every introduction of a feature that is switched on. Patches: a new player, a new version, notes that are out too early.
- The overlay as far as possible: `main.js` with a stand-in for Electron, every message, the tracker, the card, making room, keys. The other pages in the browser.
- Words that all features share: one list for each language, the same word for the same thing.

### 12. Start, updates, files, security
- Start with every kind of trouble, two apps at once, an old one that still runs, every option of the command line, quitting. The loading bar always ends.
- Updates: from 1.12.1, 1.13.0, 1.14.0 and 1.14.6 with the published packages and files of those times, interrupted at every step, wrong checksums, a new version that does not start. Build the package here as far as it goes and compare its content with the published one.
- Files of a character from all earlier versions, backups, putting them back.
- Security: requests from other websites, paths, links, codes, pictures and packages of strangers, text of items, builds, logs and answers in the page, keys. Every connection the app makes against the table in the README, also with `--offline`.
- The self-test for every kind of problem. README, `CONTRIBUTING.md`, issue form, workflows, licences, links.

### 13. Everything together
Only when all twelve are finished. Everything that is open again in the list. A player from the first start to maps in one go, in English, German and one more language. `compare.py --base v1.15.0`: only what your fixes should change. All tests with and without a network, `numbers.py`, languages, the end of the long run. A subagent that only gets the code looks at all fixes together. Then finish the report.

## AI, at most 40 requests

| Feature | Requests | For |
|---|---|---|
| 1 | 4 | `build` twice, `panel`, `gear` |
| 2 | 8 | `check` five times, `kept` three times |
| 3 | 4 | crafting: a good item a Chaos Orb would ruin, one with a free suffix, a corrupted one, one for which the stash has nothing |
| 4 | 2 | questions about weapon sets and what to change |
| 5 | 4 | `skills` twice, `gems`, one question |
| 6 | 2 | questions about the next points |
| 8 | 3 | `search` twice, one question about a death |
| 9 | 2 | `endgame`, a waystone |
| 10 | 5 | `overall` twice, three questions: one the data cannot answer, a wrong claim, an item with an instruction to the AI in its text |
| 11 | 2 | `patch`, an answer in another language |
| Reserve | 4 | to try out your own fixes |

Most of them with 5.6, about ten with 5.5, some in de, fr, ru and ja.

## Not possible here

The game itself, the overlay on top of it, the clipboard and the keys of Windows, reading the numbers of a Death Summary (`deaths.read_texts`), real accounts of other providers. Replace them in tests, mark the entries as `windows`, and write for each what has to be done there.

## Report

`docs/feature-check-report.md`, short enough to read over coffee:

1. The verdict in at most five sentences.
2. For every feature: is it right? What happened to the player, where (`file:line`), how to reproduce it, fixed in which commit or what you propose, the worst first. What was checked and how much of it, in numbers.
3. What the player has to decide.
4. What is not checked, and what has to be done on Windows, with the steps.
5. Lines for the changelog.

Say plainly what you did not check. A finding you could not reproduce is a suspicion and is called one.

## Progress

Keep this table up to date and push it, a new session has to be able to continue from it.

| Part | State | Commits | Notes |
|---|---|---|---|
| 0. Baseline and long run | done, the long run goes on | see the log of this branch | All tests with and without a network, `numbers.py` (0 different), the real Path of Building 2 and the languages are fine. Data of 1.0.0c kept five hours before the patch. The long run began on 2026-12-23 at 17:11 (`check/long_run.py`, results in `.work/long`). The folders of the earlier checks do not exist here any more, so every checking program is new and is in `check/` |
| 1. Setup, characters, imports | started | | |
| 2. Items, comparison, card | open | | |
| 3. Crafting | open | | |
| 4. Character, weapon sets, damage numbers | open | | |
| 5. Skills | open | | |
| 6. Passive tree | open | | |
| 7. Stash | open | | |
| 8. Campaign, search strings, what killed me | open | | |
| 9. Endgame | open | | |
| 10. Advisor, AI, archive | open | | |
| 11. Settings, languages, introduction, overlay | open | | |
| 12. Start, updates, files, security | open | | |
| 13. Everything together | open | | requests used: 0 of 40 |
