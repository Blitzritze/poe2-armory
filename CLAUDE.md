# For Claude

PoE 2 Armory is a local web app for Path of Exile 2 (Python standard library, plain JavaScript) with an Electron overlay.
Read [CONTRIBUTING.md](CONTRIBUTING.md) before you change anything. It says where things are and has the rules of the project, for commits and for the changelog.

## Never

- Break the [rules of Grinding Gear Games](https://www.pathofexile.com/developer/docs#policy): no key presses, no reading of memory, no changes to the files of the game. Their notice in the app stays word for word and is never translated.
- Send anything of the game's chat anywhere, or print it. `Client.txt` contains the messages of other players.
- Put private things into the repository: it is public. No names, paths, accounts, keys or characters of the person you work for, no downloaded game data.
- Guess. What the app does not know stays empty or gets a mark. Knowledge about the game needs a source.
- Add a Python package to the app itself. `tests/requirements.txt` is only for the tests, with fixed versions.
- Push, tag or publish without a clear yes. Exception: the task you were given names the branch you may push to.

## Checks

Once: `python -m pip install -r tests/requirements.txt`, in a virtual environment.

| When | Command, in the main folder |
|---|---|
| After every change of Python | `ruff check .` and the tests of the part you changed, for example `python -X utf8 -m pytest -q tests/test_build_file.py` |
| When a change is done, also one of JavaScript, CSS, HTML, JSON or a template | `python -X utf8 -m pytest -q -n 4 --dist loadfile tests` (about 90 seconds, fewer than 4 on a small machine) |
| Before every commit that changes the app | `python -X utf8 -m unittest discover tests`, and in `_app`: `python -X utf8 tools/languages.py` |

- **Never say that something works without having run it.** If a test fails or was skipped, say so.
- No `ruff format`, and no `ruff check --fix` for everything at once. A false alarm gets `# noqa: <rule>` with a short reason.
- What can be seen is looked at in the browser, in both designs, and in the overlay (`?overlay=1`).

## Tests

- **A bug:** first a test that fails, then the fix.
- **A new parser or calculation** gets a rule in `tests/test_properties.py`. Hypothesis tries it with made-up input.
- **Hypothesis finds something:** take the smallest example over as a normal test, then fix the app. Never weaken the rule so that it passes. If the rule itself is wrong, say why.
- A test must not need the network or data that was loaded before (`_app/tree-data`, `_app/game-data`), and it must run alone. GitHub starts with a fresh checkout, and the temporary folder has a short name there (`RUNNER~1`), so use `.resolve()`.
- Use the demo character in `tests/demo` or made-up ones, always as a copy. Never the characters of the person you work for.

## Texts

Everything in the repository is English. A new or changed text of the app goes into all ten files of `_app/static/languages`, with the words the game uses.
