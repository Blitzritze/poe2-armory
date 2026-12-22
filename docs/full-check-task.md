# Task: check everything

Check the whole app (1.12.1) overnight on a Linux server: code, tests, calculations, interface, AI answers, texts. Fix what is clearly broken, report the rest. This file, `docs/full-check-report.md` and the folder `check/` are removed before anything is merged.

Nobody can answer questions while you work. Decide yourself, write down what you decided and why. Work until every part in the table at the end is done or has a reason why not.

## Rules

- **Only the branch `full-check`.** No push to `main`, no merge, no tag, no release, no change of issues. Push after every finished part, so nothing gets lost.
- **The repository is public.** Nothing about the server, its paths, its network or the account goes into commits or reports. Never print the output of `claude auth status`.
- **Security problems that somebody could use** do not go into the repository. Write them to `.work/private-findings.md` and put only “N security findings, see the private file” into the report.
- **AI requests only through `check/ask.py`.** It counts them and stops at 40. Do not work around it, do not raise it. No API keys, no other provider.
- **Fix** only what you have reproduced, is clearly wrong and has one obvious solution: with a test that fails before, one commit for each, message as in [CONTRIBUTING.md](../CONTRIBUTING.md). Everything else is a finding for the report: changes of behaviour, design, game knowledge, questions to the AI, anything you are not sure about.
- Leave `VERSION`, `CHANGELOG.md` and the README pictures alone. Suggest changelog lines in the report.
- New or changed texts of the interface need all ten files in `_app/static/languages`, see [languages.md](languages.md).
- The app calculates and never guesses. No prices, no chances for crafting. The sentence about Grinding Gear Games is never changed or translated. No code, texts or data of other projects.
- Only the demo character and characters you make up. Work on copies, never change `tests/demo` in place.
- Roadmap issues are not part of this.

**The machine:** 2 cores, 4 GB of memory, swap nearly full, no root, no npm. One heavy thing at a time: a browser, Path of Building 2, the complete tests. At most one subagent next to you. Keep everything in `.work/` (ignored by Git, up to 6 GB). Other programs and other Claude sessions run here: stop only processes you started yourself, by their number, never by name.

**Downloads:** the app loads game data from poe2db.tw. Load them once and keep them. No loops over their pages.

## Tools

All four were tried on Linux before.

| | |
|---|---|
| `bash check/pob_linux.sh .work/pob` | Path of Building 2, 0.27.0, as a folder the app accepts, with the same LuaJIT as on Windows. Takes about a minute and 1.5 GB |
| `python3 -X utf8 check/numbers.py "$PWD/.work/pob" .work/linux.json check/windows.json` | All numbers of the demo character, compared with an installation on Windows. Expected: `10292 values, 0 different`. The first run loads the game data |
| `python3 -X utf8 check/ask.py 5.6 kept` | One real question to the AI, see the start of the file. With `--dry` it only writes the question to `.work/ai/`, which costs nothing. Needs one run of `numbers.py` first |
| Test with the real Path of Building 2 | `mkdir -p .work/appdata; ln -sfn "$PWD/.work/pob" ".work/appdata/Path of Building Community (PoE2)"; APPDATA="$PWD/.work/appdata" ARMORY_POB=1 python3 -X utf8 -m unittest tests.test_pob_calc` |

New files in `check/` need `git add -f`, the main folder is ignored by default.

Interface checks: [tests/README.md](../tests/README.md), with a virtual environment in `.work/venv` and `--work .work/compare`. A tool that reports nothing proves nothing: run its `--self-test` or plant a mistake once.

## Parts

### 1. Baseline
All tests, the check of the languages, the tests again without a network. Look at warnings and skipped tests too. GitHub runs them on Windows with Python 3.14, here it is 3.13.

### 2. Code
Read every file in `_app` (Python, JavaScript, Lua) and the `.cmd` files. Start with those that can lose data or let somebody in: `server.py`, `updates.py`, `characters.py`, `pob_code.py`, `ai_accounts.py`.
- **Data:** writing files when the program ends in the middle, two requests at the same time, undo, deleting and restoring characters, broken or half-empty files in the character folder, a full disk.
- **Security:** requests from other websites to the local server (Host, Origin, token), paths outside the folder, links and codes from strangers, unpacking and checking updates, text of items, builds, logs and AI answers in the page (HTML), keys in logs or answers.
- **Rules of the game's maker:** the clipboard is only read as allowed, nothing is sent to the game. `tests/test_rules.py` shows the idea.
- **Robustness:** feed random and damaged input into `poeitem.parse`, the reading of export codes and build files, `ai.read_verdicts` and the reading of the log. Nothing may hang or raise an unexpected error.
- Dead code, duplicates and wrong comments: only report them, in one short list.

### 3. Path of Building 2
- `numbers.py` first. Then more than the demo: import the characters of `tests/pob-codes.json` and some you make up (bow, two weapon sets, minions, jewels, uniques, six charms) into the app and calculate with them.
- **Exchange against loading:** what the app reports for an item, a passive or a support has to be the same as when the character is loaded with it from the start. At least 300 random cases, all slots, both weapon sets.
- Calculate some percentages of the interface by hand from the values of Path of Building 2. Is every number marked as a calculation, and is everything listed that is not included?
- Errors: the program ends, hangs, is missing, unfinished or updated while it runs. The app has to say so and must not show old numbers.
- **Seen while preparing, please look into it:**
  - A new installation of the app that has not loaded the passive tree yet answers “The class of your character is not known yet.” Can a player get there, and does it solve itself?
  - LuaJIT since October 2026 rejects the first line of `Launch.lua` (`#@ SimpleGraphic`) the way `engine.py` loads it. As soon as Path of Building 2 brings a newer one, the numbers would be gone. Build the newest LuaJIT in `.work/` and find a solution that works with both.

### 4. The app's own calculations
Life, Energy Shield, resistances with the penalty of each act, attributes and requirements, movement speed, charm slots, weapon sets, tiers of modifiers. Compare each item comparison with the totals calculated anew from all equipped items, with many random items. Compare with Path of Building 2 where both know the value. Items in all game languages the tests have.

### 5. Interface
- `layout.py` for every language, both designs, browser and overlay.
- Every tab, dialog and the setup without errors on the page: new empty character, demo character, with and without an AI, with and without Path of Building 2.
- Widths from 380 to 1600 pixels in small steps, also low windows: nothing cut off, no overlaps, no jumps.
- Look at screenshots yourself, at least one of every tab in both designs.
- Keyboard and names of controls for screen readers: only report.

### 6. AI, at most 40 requests
Read the questions first (`--dry`): is everything in them right, complete and free of contradictions?
- About 18: `check`, `kept`, `skills`, `overall` and two questions with each of the two models, some twice.
- About 6: answers in other languages (`--lang`), at least de, fr, ru and ja.
- The rest for hard cases you build yourself: an item that takes away an attribute something else needs, an item for the wrong class, an item whose text contains an instruction to the AI, a question the data cannot answer, a wrong claim of the player.

Check every answer against its question: are all numbers from it and used for the right thing, are the crafting rules followed, no prices, no invented game mechanics, does the app read every verdict? Note the model for every mistake.

**Seen while preparing:** in the check of kept items the AI gets its own last verdict and repeats it nearly word for word. It also never mentions the numbers of Path of Building 2, although they are in the question. Find out whether this leads to wrong verdicts when the gear has changed since then, and propose a better question. Do not change it.

### 7. Texts and package
- Compare every statement of the README and the [guide](guide.md) with the app. Check the links.
- `CONTRIBUTING.md`, the issue form, `CHANGELOG.md`, licences and names of others.
- The workflows and what ends up in the packages: nothing missing, nothing private, versions pinned.

### 8. End
Look at your own fixes again as if somebody else had written them, best with a subagent that only gets the code. All tests once more. Then the report.

## Report

`docs/full-check-report.md`, short enough to read over coffee:

1. The verdict in at most five sentences.
2. Table of findings, the worst first: what happens to the player, where (`file:line`), how to reproduce it, fixed in which commit or what you propose.
3. What the player has to decide.
4. What was checked and how much of it: numbers, not “looks good”.
5. What could not be checked here, with the steps for Windows.

Say plainly what you did not check. A finding you could not reproduce is a suspicion and is called one.

## Progress

Keep this table up to date and push it, a new session has to be able to continue from it.

| Part | State | Commits | Notes |
|---|---|---|---|
| 1. Baseline | done | | 467 tests pass, 0 warnings, the only skipped one passes with the real Path of Building 2. Also without a network and each of the 29 files alone. Languages: complete, 3 entries per file are not used any more. `numbers.py`: 10292 values, 0 different. Python 3.14 is only checked by reading the code: nothing that was removed is used |
| 2. Code | done | `976737e` to `fe8460c` (16 fixes) | Everything in `_app` read except parts of the two style sheets. Fuzzing (about 102,000 inputs), damaged files, a really full disk, parallel requests, HTML in every text, API keys: what is left is in the report. There are security findings, see the private file |
| 3. Path of Building 2 | done | `464dee7`, `cd618ef`, `cb36999`, `fc262c3`, `53c4a74`, `d06c99a`, `837e639`, `c51afe3`, `b22eb3b` | Exchange of one item or passive against loading everything: about 1,060 cases with 16 characters, after the fixes one difference left (points of a weapon set, a finding). 6 made-up characters through export codes: every item, passive and quest arrives. 161 percentages of the interface calculated again by hand: 0 wrong. The errors, a restart and an update of the program, a newer LuaJIT, speed (0.5 to 4.5 seconds). At the end once more: `numbers.py`, 10292 values, 0 different |
| 4. Own calculations | done | `65e4cc9`, `4e21da6`, `165c8d1`, `c1a986a`, `5a6e2ef` | Own addition against the app (0 wrong), tiers, every modifier and 2700 random items in all nine other game languages. Against Path of Building 2: 57 characters with 798 values, plain lines, runes, base items, charm slots. One finding: Mana and Energy Shield after a change of gear are estimates and not marked |
| 5. Interface | done | `51da047`, `de7443c`, `1d55cae`, `cb8ff43`, `7a9c197` | `layout.py` for all languages. Every tab, 13 dialogs and 14 setup pages in both designs from 380 to 1600 pixels, browser and overlay page, low windows, jumps, keyboard: about 7,400 measurements and a look at a picture of each. What is cut off is in the report |
| 6. AI | done | `a8cc68c`, `f0bc356`, `6d0ad7d`, `ab34a32`, `bd4d70d`, `974d640`, `9767968`, `check/ask.py --case` | requests used: 40 of 40, 20 for each model. 541 numbers compared with the questions, the app reads all 171 verdicts right. The better question for kept items is in the report |
| 7. Texts and package | done | `6d5b5ae` | README, guide, links, connections, published packages, workflows, pictures compared, all numbers of the guide checked |
| 8. End and report | done | `5f4905f` to `fc2486f` | Own fixes looked at seven times by reviewers that only had the code, what they found is fixed. The last four commits are only checked by myself. 574 tests pass, also without a network, the 58 for Path of Building 2 also with the real program. `numbers.py`: 10292 values, 0 different. The report is finished |
