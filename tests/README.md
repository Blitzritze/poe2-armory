# Test data

- `demo`: a character folder for tests. Always work on a copy.
- `items.json`: six copied items for the loot tab.
- `client.txt`: a game log with one area, for `--game-log`.
- `test_rules.py`: checks the rules of Grinding Gear Games, for example that the clipboard is only read while the game is in front. Run `python -m unittest discover tests` in the main folder.
- `test_build_file.py`: reads made-up build files (`*.build`): odd formats, level ranges, import and undo.
- `test_pob_code.py`: export codes of Path of Building 2: every kind of item, broken and hostile codes, preview, import and undo. `pob-codes.json` has characters that do not exist, exported by Path of Building 2 itself, with the values it calculates for each item.
- `test_ai_requests.py`: what the app asks the AI is English in every language of the app, and the answers are read correctly. No real AI is called.
- `test_copying.py`: what happens to copied items in every mode, copying the same item again, keeping what is taken off.
- `test_profiles.py`: deleting characters and putting them back.
- `test_item_text.py`: odd item texts: strange price notes, long gaps, corrupted and enchanted items.
- `test_data_files.py`: files of the app with a wrong letter or a mark at the start, as an editor may save them.
- `test_interrupted.py`: a full disk or a file that is open in another program, in the middle of an action.
- `test_properties.py`: rules that have to be true for any input, tried with made-up items, export codes, build files and trees. Needs Hypothesis (`python -m pip install -r tests/requirements.txt`). `ARMORY_EXAMPLES=2000` tries ten times as many.
- `test_page.py`: single functions of the page, run by Node.js without a browser.
- `test_languages.py`: the language files, and the note about translations that nobody has proofread. Needs Node.js.
- `compare`: compares two versions of the app, see below.

# Comparing two versions

`compare/compare.py` runs an older and the current version on copies of the same character folder and reports everything a player could notice. Use it after a change that must not be visible, for example renaming or moving code. It knows nothing about names in the code: controls are found by their visible text.

```
python -m venv venv
venv/bin/pip install -r tests/compare/requirements.txt
venv/bin/playwright install chromium-headless-shell
venv/bin/python tests/compare/compare.py
```

It needs Linux, Git and Node.js. The first run downloads the images and the game data of the app and takes a while. Keep these downloads with `--work <folder>`.

| Option | Meaning |
|---|---|
| `--base <commit>` | Version to compare with |
| `--new <commit or folder>` | Version to check, default: the working folder |
| `--lang en` or `--lang de` | Only one language, default: both |
| `--profile new` | The new version gets the current `tests/demo`, default: both get the one of the base version |
| `--show <number>` | How many differences are printed |
| `--self-test` | Puts two mistakes into the new version. The comparison must report both |

What it compares in about 360 steps per language:

- visible text, tooltips, form values, dialogs and JavaScript errors of every tab, in both designs, in the browser and in the overlay
- size, position and look of every element, and elements that are wider than their container
- every request to the AI, word for word. A fake AI answers with verdicts in both languages, no real AI is called
- the log, the overlay program, and the content of all files in the character folder. The names of fields do not count

The clock, random numbers and downloads are fixed, so two runs of the same version give the same result.

| File | Content |
|---|---|
| `compare.py` | Prepares both versions, runs them and prints the differences |
| `scenario.py` | The steps of a run. The environment variable `COMPARE_PARTS=campaign,quit` runs only some parts, `COMPARE_DEBUG=1` shows why a step failed |
| `page.js` | Records the page and lets the scenario wait until it is at rest |
| `boot.py` | Starts the server with a fixed clock and cached downloads |
| `fake_ai.py`, `electron.js` | Stand-ins for the AI providers and for Electron |
| `items.py` | Additional items and old entries |

# Checking the layout of a language

`compare/layout.py` opens every tab, the setup, the design panel, the dialogs and the quest tracker in several widths, in both designs, in the browser and in the overlay. It reports texts that are cut off, lie on top of each other, stick out of their box or need more lines than in German. German is the yardstick: what it reports as well is not new. Use it after translating a language or changing the layout.

```
venv/bin/python tests/compare/layout.py --lang fr --shots shots
```

It needs the same packages as the comparison and shares its downloads.

| Option | Meaning |
|---|---|
| `--lang fr,es` | Only these languages, default: all |
| `--game yes`, `no` or `both` | Next to a game in the same language, next to an English one, or both (default) |
| `--shots <folder>` | Saves a screenshot of every view |
| `--self-test` | Makes a few German texts too long. The check must report all of them |

`layout.py` opens the views, `fit.js` measures them in the page.
