# Task: tools that find mistakes

Bring Ruff and Hypothesis into the project and fix what they find. Work on the branch `dev-tools`, which starts at 1.20.0. This file is removed before anything is merged.

Nobody can answer questions while you work. The decisions are made below, so follow them. Where one turns out to be wrong or impossible, choose the careful way, write down why and go on. If you are stopped, a new session goes on from the table at the end.

Read [CLAUDE.md](../CLAUDE.md) and [CONTRIBUTING.md](../CONTRIBUTING.md) first. Both apply here.

**Done already, leave it as it is:** `tests/requirements.txt` with fixed versions, both workflows, `.gitignore`, `CLAUDE.md`, and the mistake in `build_file.merge()` with its test. `pytest-testmon` is left out on purpose: it only notices changes of Python files, and much of this app is JavaScript, JSON and templates.

## Rules

- **Only the branch `dev-tools`.** No push to `main`, no merge, no tag, no release, no change of issues, no force push. Push after every step.
- If a push is refused by a safety check, do not look for another way to push. Go on, write all commits into a file at the end with `git bundle create ~/dev-tools.bundle v1.20.0..dev-tools`, and say so in your last message.
- **The repository is public.** Nothing about this server, its paths, its network or the account goes into commits or files.
- If you find a mistake that somebody could use to harm players, for example a code or a file that makes the app hang or fill the memory, do not put it into the repository, not as a fix, a test or an example either. Write it to `.work/private.md` and only say in your last message that there is something in it.
- **No requests to an AI from the app,** no API keys, no loops over websites. Nothing here needs the network after the tools are installed.
- Leave `VERSION`, `CHANGELOG.md` and `docs/changes` alone.
- What players have stored must still work, from every earlier version.
- Everything temporary goes into `.work/`, which git ignores.
- **Work economically.** The player has a small subscription and shares it with everything else they do. No subagents, no long reports. Read the part of a file you need, `server.py` has 8,000 lines.
- **The machine** has 2 cores and little free memory, no root, no npm. One heavy thing at a time. Other programs and other Claude sessions run here: stop only processes you started yourself, by their number, never by name.

## Set up

```
mkdir -p .work && python3 -m venv .work/venv && . .work/venv/bin/activate
python -m pip install -r tests/requirements.txt numpy Pillow
python -X utf8 -m pytest -q -n 2 --dist loadfile tests
```

Write down how many tests pass and how many are skipped. If one fails before you changed anything, find out why first. If a tool cannot be installed in its fixed version, stop and say so, do not take another version.

## 1. Tests that depend on something else

- **`tests/test_interrupted.py`, `Equip.test_gear_and_keep_mode`** is said to pass or fail depending on what ran before, because `STATUS["_gear_done"]` is left over from other tests. It never failed on Windows. Set `STATUS` up in `Equip.setUp` so that nothing is left over from before or stays afterwards (`mock.patch.dict(server.STATUS, …)`, with a cleanup). Show that it was a real dependency: put something into `_gear_done` before the test, without your change it has to fail. If it does not, say so.
- **`tests/test_requests.py`, `QuestionsInLine.test_only_with_the_token`** gave an error once on Windows, when `tests.test_requests` and `tests.test_interrupted` ran together, and not again. A suspicion, not proven: `do_POST` in `server.py` answers 403 without reading what was sent. If a connection is closed while something is still unread, the other side can get “connection reset” instead of the answer. Repeat the test a few hundred times, also with a larger body. If that is the reason, the app reads what was sent before it refuses, up to a small fixed amount (64 KB) and never waiting for more than has been announced. Look for other places that answer without reading. If it is not the reason and you cannot make it happen again, change nothing and say so.
- Run every file in `tests/` by itself once. One that only passes together with others is fixed as well.

## 2. Ruff

`ruff.toml` in the main folder: `target-version = "py312"`, `line-length = 200`, the rules `F`, `E9` and `B`, without `B905`. In `tests/` also without `B023`. No `ruff format`, no `--fix` for everything at once.

There are 42 messages at the start: 21 B023, 10 B904, 6 B007, 4 F401, 1 B008. **Look at each of them** and decide:

| Rule | What to do |
|---|---|
| **B023**, a function that uses a variable of the loop | The interesting one. If the function is called after its turn of the loop has ended (kept, put into a list, given to a thread or a timer), it is a real mistake: a test that fails, then the fix. If it is only used within the same turn, it is a false alarm: `# noqa: B023` with a short reason |
| **B904**, `raise` within `except` | `from e`. What players see and what is in the log must stay the same, a test shows it for one of them |
| **F401**, unused import | Look whether another file or a test uses the name through this one. If not, remove it |
| **B007**, unused variable of a loop | A `_` in front of the name |
| **B008** | In a test. Decide whether it is meant that way |

`ruff check .` ends without a message. Real mistakes get a commit of their own (`fix`), the rest one commit.

## 3. Rules that made-up input has to keep

`tests/test_properties.py`, with `unittest.TestCase` like the other tests, so that `python -m unittest discover tests` runs them as well.

**Settings:** two profiles, about 200 examples each and `deadline=None`. On GitHub (the variable `CI` is set) `derandomize=True` and `database=None`, so that a release always sees the same examples and never fails by chance. Everywhere else random ones. If Hypothesis is not installed, the file is skipped with a sentence that says how to install it, but **not** if `CI` is set: there it is an error. The whole file takes less than 60 seconds on a normal PC. No network, no loaded data, no files of players.

**Make input that gets somewhere.** Pure random text is refused in the first line and tests nothing. Build items out of real parts (header, rarity, sections, modifiers with and without the header of Ctrl+Alt+C, numbers, ranges, other languages), and then damage them: lines missing, twice, swapped, cut off. The same for build files and for export codes. Check with `hypothesis.event` or by counting that most of the examples get past the first check, and write the share into the commit.

| Part | What always has to be true |
|---|---|
| `poeitem.parse` and what works with its result (`values`, `total`, `compare`, `calculate`) | Never an exception, for any text |
| `poeitem.parse` | The same item with `\r\n` instead of `\n`, and after being stored as JSON and read again |
| `poeitem.read_price` | `None`, or an amount that is not negative |
| `pob_code` | Packing and unpacking gives the same XML. The app only unpacks, so the packing belongs into the test. `read` gives a level from 0 to 100 |
| `pob_code` with a damaged code | Only `RuntimeError`, with a text for players. No other exception, and no endless work |
| `build_file.load` with any JSON | Only `RuntimeError`. What it accepts goes through `gem_ids`, `skills`, `gear`, `start_level` and `passives` without an exception |
| `build_file.merge` | For every level and every weapon set the same answer before and after, and no two ranges of one set that touch or overlap |
| `build_file.in_the_end` | The same as `tree.at_level` at the highest level of the ranges |
| `tree.shortest` | As short as a simple breadth-first search written in the test |
| `tree.cheapest` | As cheap as trying out everything, up to 11 nodes. Read its description first: `more`, `need` and `kinds` limit what it looks for, and the test has to follow the same limits |

These expectations were written without reading every function to the end. **If the code promises something else on purpose, the rule is wrong and not the code:** adjust the rule, and say why in the commit. Never weaken one just because it fails.

**When something is found:**

1. Take the smallest example over as a normal test, next to the others of that part. It has to fail.
2. Fix it where the cause is, and look for the same mistake in other places. The smallest change that helps the player.
3. One commit for each mistake, `fix(…)`. Players read these titles in the list of changes, so write what was wrong for them: “read a price without a number”, not “fix IndexError in read_price”. If no player can ever see it, it is `refactor` or `test`.
4. If a fix would change numbers, stored data or more than about 30 lines, do not make it. Leave the rule in, mark this one test with `unittest.expectedFailure` and a sentence, and describe it in the table.

At the end run the file five times with ten times as many examples (a variable for the number is fine), and once with `CI=1`, twice in a row with the same result.

## 4. At the end

Every one of these once more, on the last commit:

```
ruff check .
python -X utf8 -m unittest discover tests
python -X utf8 -m pytest -q -n 2 --dist loadfile tests
cd _app && python -X utf8 tools/languages.py
```

And the tests as GitHub runs them: a fresh clone in `.work/`, without `_app/tree-data` and `_app/game-data`, `CI=1`, everything in one run. In 1.20.0 seven tests passed on two computers and failed there, because they needed loaded data.

Read the whole diff since the first commit of yours with fresh eyes. Compare `CLAUDE.md` with what is there now, and correct it if a command or a name is different. Then push.

**Your last message is in German,** short, for a player and not for a programmer: what was found and fixed, what was a false alarm, what is left open, the numbers of the tests, and whether everything is pushed. Say plainly what you did not check.

## Progress

Fill in the state and one sentence of evidence, and push the table after every step.

| Step | State | Result |
|---|---|---|
| Set up, first run of all tests | done | Python 3.13: 1712 passed, 18 skipped (they need Path of Building 2), none failed |
| 1. `Equip.test_gear_and_keep_mode` | done | A real dependency: with a slot in `_gear_done` before, it failed. Now it passes, and what was there is still there afterwards |
| 1. `test_only_with_the_token` | done | The suspicion was right. On Linux the connection was cut in 29 of 300 requests with 2 bytes and in 300 of 300 with 60,000, but the answer still arrived. Since the fix in 0 of 300. Not tried on Windows. A refused request of more than 64 KB is still cut |
| 1. Every file by itself | done | All 45 files, without network. Two tests in `test_skill_weapons` failed: they needed a tree that `test_interrupted` had loaded from the network. Fixed, and also two tests that wrote into `_app/game-data` |
| 2. B023, one line for each real mistake | done | No real mistake. All 21 are functions that are only called in the same turn of the loop |
| 2. The other rules | done | 10 `from e`, 4 imports nobody used, 4 names with a `_`. Two of B007 and the one of B008 are false alarms: `held` is used by a function above the loop, and the time is meant to be read only once |
| 3. Items | done | 4 rules. One mistake that no player can see, fixed |
| 3. Export codes | done | 3 rules, also for everything the app does with a code it has read. No mistake |
| 3. Build files | done | 3 rules. One mistake, fixed |
| 3. Passive tree | done | 2 rules, up to 20 passives for `shortest` and 11 for `cheapest`. No mistake |
| 3. More examples, and `CI=1` twice | done | Five times 2000 examples for each rule: nothing new. The first two runs with `CI=1` were not quite the same, because of the order of sets. Fixed: every example of three starts is the same. One normal run takes about 25 seconds |
| 4. All checks, fresh clone | done | On `a6d19bc`, afterwards only this table has changed: `ruff check .` without a message, unittest 1747 tests with 18 skipped, pytest 1729 passed and 18 skipped, everything is translated. The same in a fresh clone with `CI=1` and without network. All 46 files also pass by themselves. One test of `test_pob_calc` failed on the way: it counted before the page was told about an answer, in 2 of 300 runs, also in 1.20.0. Fixed, 0 of 500. Not checked: Windows, the real Path of Building 2, the page in a browser and in the overlay |

**Mistakes found by the made-up input:**

- `build_file.levels`: a level range written backwards, [60, 50], applied at no level, so the skill, item or passive was never shown. Fixed in “read level ranges that a build file has backwards”
- `poeitem.base_values`: an error for “+5 to Physical Damage”, a modifier the game does not have. Fixed in “do not expect two numbers in “+5 to Physical Damage””
- Nothing is marked with `expectedFailure`
