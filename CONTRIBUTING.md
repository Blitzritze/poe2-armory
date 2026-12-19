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
| `_app\poeitem.py` | Reads item texts and compares items |
| `_app\game_language.py` | Items from a game that is not in English |
| `_app\gamedata.py`, `images.py` | Game data and images |
| `_app\tree.py`, `tree_image.py` | Passive tree and reading it from screenshots |
| `_app\campaign.py`, `endgame.py` | Campaign and endgame |
| `_app\ai.py`, `ai_accounts.py` | AI providers |
| `_app\translation.py` | Languages on the server |
| `_app\static` | Interface in plain HTML, CSS and JavaScript, no build step |
| `_app\overlay` | Electron window that shows the app on top of the game |
| `_app\tools` | Tools for languages and for drawing the frames |

Names, comments and the texts in the code are English. The translations are in `_app\static\languages`, see [docs/languages.md](docs/languages.md). The questions to the AI are English too, the AI only answers in the language of the app.

## Rules of the project

- **Everything is written in English.** Names, comments, texts in the code, log messages, file names, documentation and commit messages.
- **Every text is translated.** A change that adds or alters a visible text also updates every file in `_app\static\languages`. This covers the web app, the overlay, the quest tracker and the log.
- **Every change that players notice** gets a line in [CHANGELOG.md](CHANGELOG.md), under **New**, **Changed** or **Fixed**. Write it for players: what is different, not how it was built.
- **The app calculates, the AI judges.** Numbers belong in the code, not in a prompt.
- **The [rules of Grinding Gear Games](https://www.pathofexile.com/developer/docs#policy) come first.** No automatic key presses, no reading of memory, no changes to the files of the game. The clipboard is read once per copy and only while the game is in front. Their notice stays visible in the app, in exactly their wording and never translated.
- **No prices and no crafting odds.** There is no reliable source for them.
- **Private stays private.** Nothing from the game's chat may leave the PC.
- **No extra Python packages** for the app itself. Only reading tree screenshots needs numpy, scipy and Pillow.
- **No game files in the repository.** Each installation downloads images and data itself.

## Before a pull request

1. Work with a copy of your character folder and another port:

   ```
   cd _app
   python server.py --base C:\path\to\test-folder --port 8790 --no-overlay --no-logger
   ```

2. Run `python tools\languages.py`. It must end with "Everything is translated." Then run `python -m unittest discover tests` in the main folder.
3. Look at your change in both designs and in the overlay (`http://127.0.0.1:8790/?overlay=1`).
