# Contributing

Thanks for helping. Small fixes can go straight into a pull request. For larger changes, please open an issue first so we can agree on the direction. Your contributions are published under the [MIT license](LICENSE).

## Reporting a bug

Please include:

- what you did, what you expected and what happened
- the messages from `Start Armory (console).cmd` or `_app\armory.log`
- for a wrong comparison, the full item text (`Ctrl+Alt+C` in the game, then paste)

Never post the game's `Client.txt`. It contains the chat of other players.

## How it is built

| Path | Content |
|---|---|
| `_app\server.py` | Local web server, game log, clipboard and all API routes |
| `_app\characters.py` | The folders of the characters, their list, moving old files to new names and repairing damaged ones |
| `_app\poeitem.py` | Reads item texts and compares items |
| `_app\game_language.py` | Items from a game that is not in English |
| `_app\gamedata.py`, `images.py` | Game data and images |
| `_app\network.py` | Loading game data, images and the tree data: a website that does not answer is left alone for a minute |
| `_app\trouble.py` | Errors in plain words. What Python or Windows says about them belongs into the log |
| `_app\loading.py` | The bar that shows how far the app is with loading. What is loaded ahead is in `preload()` in `server.py`, the numbers of Path of Building 2 are kept in `_app\path-of-building` until the next start |
| `_app\tree.py`, `tree_image.py`, `tree_log.py` | Passive tree, reading it from screenshots and from the game log |
| `_app\build_file.py`, `pob_code.py` | Build files of the game and export codes of Path of Building 2 |
| `_app\pob_calc.py`, `path_of_building` | Damage numbers, calculated by the installed copy of Path of Building 2 |
| `_app\wanted.py` | Which modifiers would help most, for every slot |
| `_app\crafts.py` | What can be made of an item with the stash, rules from the texts of the game |
| `_app\item_summary.py`, `next_steps.py` | The short answer for an item, what to do next and what stands out |
| `_app\item_card.py` | The small card on top of the game after copying an item |
| `_app\search_builder.py` | Search strings for vendors and the stash |
| `_app\campaign.py`, `quests.py`, `endgame.py` | Campaign, the list of all quests, and endgame |
| `_app\deaths.py`, `death_image.py` | What killed you, read from a screenshot of the Death Summary |
| `_app\ai.py`, `ai_accounts.py` | AI providers |
| `_app\introduction.py`, `static\intro.js` | The tour for new players, the explanation of a feature that is switched on for the first time, and the examples of the messages |
| `_app\example`, `tools\example.py` | The example character of the tour, and the tool that calculates its damage numbers |
| `_app\translation.py` | Languages on the server |
| `_app\static` | Interface in plain HTML, CSS and JavaScript, no build step |
| `_app\game_keys.py` | The keys that open a window in the game, so that the overlay makes room |
| `_app\overlay` | Electron window that shows the app on top of the game |
| `_app\updates.py` | Looking for a new version and installing it. It does not import other files of the app, because it repairs an update that was interrupted |
| `_app\self_test.py` | The self-test and the text for a bug report, without anything private |
| `_app\tools` | Tools for languages, for drawing the frames and for building the package |

Names, comments and the texts in the code are English. The translations are in `_app\static\languages`, see [docs/languages.md](docs/languages.md). The questions to the AI are English too, the AI only answers in the language of the app.

## Rules of the project

- **Everything is written in English.** Names, comments, texts in the code, log messages, file names, documentation and commit messages.
- **Every text is translated.** A change that adds or alters a visible text also updates every file in `_app\static\languages`. This covers the web app, the overlay, the quest tracker and the log. You do not speak all of these languages? Send the pull request anyway and say so, we add the missing ones before the release.
- **Every change that players notice** gets a line in [CHANGELOG.md](CHANGELOG.md), under **New**, **Changed** or **Fixed**. Write it for players: what is different, not how it was built.
- **The app calculates, the AI judges.** Numbers belong in the code, not in a prompt.
- **No tab loads when it is opened.** Whatever takes longer than a moment belongs in `preload()` in `_app\server.py` or in `preloadTabs()` in `_app\static\loading.js`, with its own part in the bar.
- **A feature that can be switched on introduces itself.** Add it to `FEATURES` in `_app\introduction.py` and to `active_features()` in `_app\server.py`, and its text to `_app\static\intro.js`. Keep it to one or two sentences.
- **The tour shows everything.** A new part of a tab needs a step in `INTRO_STEPS` and its place in `tourSteps()`, a test fails otherwise. The app never changes the tab or unfolds something by itself: what has to be clicked first belongs into `open` of the step.
- **The tour uses the example character, never your own.** Its files are in `_app\example`, what is written about it is in `_app\introduction.py`, because it is translated. The page sends `X-Example` with every request, and the server answers from its copy in `_app\example-profile` and refuses every change. A new part of a tab needs something to show there. After a change to its gear, loot, passives or skills run `python _app\tools\example.py`, it needs Path of Building 2, the game data and the passive tree.
- **What has been clicked stays where it is.** What opens grows downwards or gets a row of its own, so that the button or line does not move away from the mouse.
- **No AI, no trace of it.** Mark buttons and texts that need one with `data-ai`, and what replaces them with `data-no-ai`. In code, `S.ai.off` tells you that none is set up. Only the tour shows them anyway, and says that they are optional.
- **The [rules of Grinding Gear Games](https://www.pathofexile.com/developer/docs#policy) come first.** No automatic key presses, no reading of memory, no changes to the files of the game. The clipboard is read once per copy and only while the game is in front. Their notice stays visible in the app, in exactly their wording and never translated.
- **No prices.** There is no reliable source for them. The chances in the crafting help are estimates of the community, so a note that says so always stands next to them.
- **Private stays private.** Nothing from the game's chat may leave the PC.
- **No extra Python packages** for the app itself. Only reading screenshots of the passive tree and of the Death Summary needs numpy and Pillow.
- **No game files in the repository.** Each installation downloads images and data itself.

## When a patch changes the game

Items, modifiers, gems, areas and the list of all quests are loaded by each installation and renewed every one or two weeks. If a source is down or has a different structure, the stored data stays. These things come with an update of the app:

| What | Where |
|---|---|
| **Passive tree**, classes and ascendancies | `VERSION` and `COMMIT` in `_app\tree.py`. Every installation then loads this version of GGG's export and keeps the old one until everything is there |
| **Newest tested version of Path of Building 2** | `TESTED` in `_app\pob_calc.py`. Raise it when all tests have passed with this version installed. For a newer one, the **Settings** tab says that it has not been tested yet |
| **Permanent quest rewards** | `_app\templates\quests.json`. Keep the `id` when something changes. For a reward that no longer exists, leave `{"id": "…", "gone": true}`. Characters take over the changes, their ticks stay |
| **Towns** | `TOWN_ACT` in `_app\campaign.py` |
| **Crafting rules** | `steps()` in `_app\crafts.py`, and `RULES` there for the AI |
| **Mechanics and crafting tips** for the AI | `_app\templates\knowledge.*.md`. Put the old line into `knowledge-old.json`, with the new English line behind it or an empty text if it is gone. Then existing profiles get the change |

The app compares these with the sources and says in the **Settings** tab under **Version and data** when something no longer matches.

## Before a pull request

1. Work with a copy of your character folder and another port:

   ```
   cd _app
   python server.py --base C:\path\to\test-folder --port 8790 --no-overlay --no-logger
   ```

2. Run `python tools\languages.py`. It must end with "Everything is translated." Then, in the main folder:

   ```
   python -m pip install -r tests/requirements.txt
   ruff check .
   python -m unittest discover tests
   ```

   The first line is only needed once. Without it the tests with made-up input (`tests\test_properties.py`) are skipped.
3. Look at your change in both designs and in the overlay (`http://127.0.0.1:8790/?overlay=1`).

## Commit messages

Since version 1.6.0 they follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/). Older ones stay as they are.

```
feat(import): set up a character from an export code

One code replaces copying every item. The character panel needs the gear of the
code, because the app takes the gear off its values.

Refs: #21
```

- **Type:** what kind of change it is

  | Type | For |
  |---|---|
  | `feat` | Something new for players, or something that works differently |
  | `fix` | Something that was wrong in the app |
  | `perf` | The same, but faster or with less memory |
  | `refactor` | The code is different, the app is not |
  | `docs` | Only documentation |
  | `test` | Only tests |
  | `build` | The package, its versions of Python and Electron, a new version of the app |
  | `ci` | The workflows on GitHub |
  | `chore` | Everything else |

- **Scope:** the part of the app, if there is one: `import`, `character`, `gear`, `loot`, `stash`, `crafting`, `skills`, `tree`, `campaign`, `quests`, `endgame`, `archive`, `pob` (Path of Building 2), `ai`, `search`, `setup`, `introduction`, `settings`, `profiles` (the list of characters), `overlay`, `design`, `ui` (the page in general), `languages`, `game-data`, `images`, `loading`, `start`, `server`, `app` (everything at once), `self-test`, `update`. Outside of the app: `readme`, `guide`, `check` and `compare` (the tools in `check` and `tests\compare`), `release`
- **Description:** what the commit does, as an instruction: “save the chosen reward”, not “saved” or “saves”. It starts with a small letter, has no full stop, and the whole line has at most 72 characters
- **Body:** why the change is needed, and what is not obvious from the code. Leave it out if there is nothing to say
- **Footer:** `Refs: #21` for a ticket. A ticket is closed when the version is out, so do not write `Closes`
- **Breaking change:** a `!` after the type and a footer `BREAKING CHANGE:` that says what players have to do, for example if stored data can no longer be read
- **One change per commit.** If you need two types, make two commits

The changelog is not made from these messages. Commits are for people who read the code, [CHANGELOG.md](CHANGELOG.md) is for players. But every `feat`, `fix` and `perf` that players notice needs a line there. The titles of these three also become the complete list of a version, on GitHub and in the app behind **See more**, so write them so that players understand them.

## Publishing a version

Version numbers are `major.feature.patch`, as in [Semantic Versioning](https://semver.org/). Instead of an API, what counts here is what players have: a new version must still work with their characters, their settings and everything else that is stored. The commits since the last version say which one is next:

- **Patch** (1.2.1): only fixes, no `feat`
- **Feature** (1.3.0): something new, at least one `feat`. Everything that is stored keeps working
- **Major** (2.0.0): rare, a breaking change. Players have to do something themselves, something important is gone, or the app changes completely

1. Write what has changed for players into `CHANGELOG.md`, with the date. The app shows this text before it updates, so it should say what players notice and not what changed in the code.
2. Run the tests that calculate with the real Path of Building 2. GitHub does not have it and skips them, so nobody else does. It has to be installed, and they take up to two minutes. None of the class `Real` may be skipped:

   ```
   $env:ARMORY_POB = 1; python -m unittest tests.test_pob_calc
   ```

3. Set `VERSION` in `_app\updates.py` and run `python _app\tools\all_changes.py`. It writes the complete list into `docs\changes`. The tests check that both match the changelog. The commit is called `build(release): 1.3.0`.
4. Push a tag like `v1.2.3`. GitHub runs the tests, builds the package, starts it once and publishes the release.

To try a package before: `python _app\tools\package.py build`, then `python _app\tools\try_package.py build`. The versions of Python, its packages and Electron are in `_app\tools\runtime.json` with their checksums. Changing one of them makes the next update bigger, because players then need the whole package.
