# Test data

- `demo`: a character folder for tests. Always work on a copy.
- `items.json`: six copied items for the loot tab.
- `client.txt`: a game log with one area, for `--game-log`.
- `test_rules.py`: checks the rules of Grinding Gear Games, for example that the clipboard is only read while the game is in front. Run `python -m unittest discover tests` in the main folder.
- `test_build_file.py`: reads made-up build files (`*.build`): odd formats, level ranges, import and undo.
- `test_ai_requests.py`: what the app asks the AI is English in every language of the app, and the answers are read correctly. No real AI is called.
- `test_copying.py`: what happens to copied items in every mode, copying the same item again, keeping what is taken off.
- `test_profiles.py`: deleting characters and putting them back.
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
