<a id="top"></a>

<p align="center">
  <img src="docs/images/banner.webp" alt="PoE 2 Armory: your Path of Exile 2 gear, stash and passive tree in one place" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Path_of_Exile_2-1.0-b8863b" alt="Path of Exile 2 1.0">
  <img src="https://img.shields.io/badge/Windows-11-2b6cb0" alt="Windows 11">
  <img src="https://img.shields.io/badge/Python-3.12+-3776ab" alt="Python 3.12 or newer">
  <img src="https://img.shields.io/badge/runs-on_your_PC-2f855a" alt="Runs on your PC">
  <a href="#built-with-claude"><img src="https://img.shields.io/badge/built_with-Claude-d97757" alt="Built with Claude"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-6b46c1" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/guide.md">Guide</a> ·
  <a href="#troubleshooting">Troubleshooting</a> ·
  <a href="docs/guide.de.md">Anleitung auf Deutsch</a>
</p>

**PoE 2 Armory tells you whether the item you just found is better than the one you are wearing.** Press `Ctrl+Alt+C` on an item in the game. The app compares it with your gear, shows what happens to your resistances in the next act, and lists what in your stash could improve it. If you want a second opinion, an AI of your choice gives a verdict with reasons.

<p align="center">
  <img src="docs/images/demo.gif" alt="An item is copied in the game, compared with the equipped weapon and judged by the AI" width="900">
  <br>
  <sub>A real answer from Claude Opus 5.5. The waiting time (21 seconds) is shortened.</sub>
</p>

## Contents

- [Why](#why)
- [Features](#features)
- [Themes](#themes)
- [Quick start](#quick-start)
- [Using it in the game](#using-it-in-the-game)
- [Choosing an AI](#choosing-an-ai)
- [Privacy and fair play](#privacy-and-fair-play)
- [Troubleshooting](#troubleshooting)
- [Built with Claude](#built-with-claude)
- [Contributing](#contributing)
- [Credits and legal](#credits-and-legal)
- [License](#license)

## Why

A ring with more Life looks like an upgrade until you reach Act 4, the resistance penalty grows and Lightning drops to 48%. Or until your body armour stops working because the old ring had the Dexterity it needs.

You can check that by hand for every item. This app does it for you, and it keeps two jobs apart:

- **The app does the maths.** Resistances, requirements, DPS, modifier tiers and crafting options are calculated by fixed rules from the item text.
- **The AI only judges.** It receives these numbers and weighs them against your build, your goals and your stash. The comparison works without any AI.

## Features

<p align="center">
  <img src="docs/images/character.webp" alt="Character panel and inventory" width="100%">
</p>

| Feature | What it does |
|---|---|
| **Loot check** | Compares every copied item with each slot it fits: Life, resistances now and in the next act, spell and weapon stats, flasks and charms. Warns you when swapping would break a requirement. |
| **Crafting help** | Shows the tier of each modifier, what is still possible at this item level, and which essences, runes and bones from your stash fit. |
| **Vendors and market** | Tells you whether to buy what you copy from a vendor. Recognises market offers by their price note and checks whether your stash covers the price. |
| **Passive tree** | Your current tree next to the target from your guide. Reads both from a screenshot and suggests the next points. |
| **Guide import** | Reads the build files (`*.build`) that many guides offer for the game's build planner: target tree, gems and gear for each act, without an AI. |
| **Skills and stash** | Skill gems with supports, effective levels and guide comparison. All stash tabs with your amounts. |
| **Campaign** | Follows your act, area and level, lists open quest rewards and shows a small quest tracker on top of the game. |
| **Endgame** | Checks whether you are ready for maps, tracks your runs and rates waystones against your build. |
| **Your game's language** | Play in English, German or one of [eight other languages](docs/guide.md#language-of-the-game). The app recognises it and shows items as they are in your game. |
| **Advisor** | Answers questions about your character and knows your gear, tree, goals and the latest patch notes. |

<table>
  <tr>
    <td width="50%"><img src="docs/images/passive-tree.webp" alt="Passive tree with current and target path"><br><sub><b>Passive tree:</b> gold is allocated, blue is missing from your target</sub></td>
    <td width="50%"><img src="docs/images/skills.webp" alt="Skill gems with their supports"><br><sub><b>Skills:</b> gems, supports and what the guide recommends</sub></td>
  </tr>
  <tr>
    <td><img src="docs/images/stash.webp" alt="Currency stash tab"><br><sub><b>Stash:</b> what you own is bright, the rest is dimmed</sub></td>
    <td><img src="docs/images/campaign.webp" alt="Campaign view with quest rewards"><br><sub><b>Campaign:</b> open rewards and search strings for vendors</sub></td>
  </tr>
</table>

### On top of the game

Press `F2` and the whole app opens over the game. Press it again and you can keep playing without clicking first.

<p align="center">
  <img src="docs/images/overlay.webp" alt="The overlay and the quest tracker" width="900">
  <br>
  <sub>The overlay with the quest tracker on the right. The background is a placeholder, not the game.</sub>
</p>

## Themes

All features are the same in both themes. **Modern** is the default and the one in the pictures above. **Classic** is based on the look of the game.

<table>
  <tr>
    <td width="50%"><img src="docs/images/theme-modern.webp" alt="The character tab in the modern theme"><br><sub><b>Modern</b></sub></td>
    <td width="50%"><img src="docs/images/theme-classic.webp" alt="The character tab in the classic theme"><br><sub><b>Classic</b></sub></td>
  </tr>
</table>

Modern comes in seven accent colours:

<p align="center">
  <img src="docs/images/accent-colours.webp" alt="Amber, Emerald, Sapphire, Amethyst, Ruby, Ice and Graphite" width="700">
</p>

Switch with the palette icon at the top right, or under ⚙ in the overlay. The browser and the overlay each remember their own theme.

## Quick start

**You need**

| Requirement | Notes |
|---|---|
| Windows | Tested on Windows 11. |
| [Python](https://www.python.org/downloads/) 3.12 or newer | Tick **Add python.exe to PATH** in the installer. |
| [Node.js](https://nodejs.org/) | Only for the overlay. Without it you use the app in the browser. |
| An AI | Optional, see [Choosing an AI](#choosing-an-ai). |

**Install**

1. [Download the ZIP](https://github.com/Blitzritze/poe2-armory/archive/refs/heads/main.zip) and unpack it into a folder of its own.
2. Run **`Install.cmd`** once. It installs the packages for reading tree screenshots and the overlay.
3. Run **`Start Armory.cmd`**. The app starts without a window and puts an icon in the system tray. Without the overlay it opens your browser instead.
4. Press `F2` in the game, or open <http://127.0.0.1:8737>.

The setup opens by itself and asks for your character, your build, your gear and your character panel. Until then the app has nothing to compare with. On the first start it downloads item images and game data in the background.

> [!NOTE]
> The build step needs an AI, because it turns your guide or a short description into rules for your build. Without one, choose **Continue later**. The item comparison works anyway.

## Using it in the game

| Key | What it does |
|---|---|
| `Ctrl+Alt+C` | Copies the item under your cursor. It appears in **Loot**, already compared. |
| `F2` | Opens and closes the overlay. You can change the key in the overlay under ⚙. |
| `Esc` | Closes the overlay. |
| `Win+Shift+S` | Takes a screenshot of your character panel, a passive tree or a guide. Click the screenshot button in the matching tab to read it, or paste it there with `Ctrl+V`. |

The AI always answers with one of these verdicts:

| For | Verdicts |
|---|---|
| Items | **Equip**, **Buy**, **Craft**, **Keep**, **Discard** |
| Waystones | **Run**, **Reroll**, **Discard** |

If you follow a **Keep**, click the button of the same name. The app remembers the item and tells you when it becomes useful or outdated.

Four switches at the top right decide what happens to the items you copy: **Vendor mode** for items at a vendor, **Keep mode** for gear in your stash that you want to keep, **Stash mode** to record your currency and **Gem mode** to record your skills. Switch them off again when you are done. Everything else is in the [guide](docs/guide.md).

## Choosing an AI

Go to **Advisor → AI → Provider and model**. The choice applies to everything in the app.

| Provider | How you pay | Status |
|---|---|---|
| **Claude** (default) | Your Claude plan, through [Claude Code](https://code.claude.com/docs) | Tested with Opus 5.5 |
| **ChatGPT** | Your ChatGPT plan, through the Codex CLI | Experimental |
| **Google Gemini** | Your Google account, through the Antigravity CLI | Experimental |
| **Mistral** | Your Mistral account, through the Vibe CLI | Experimental |
| **OpenRouter** | Your own API key, pay per use | Experimental |
| **Ollama** or your own server | Free, runs on your graphics card | Experimental |

> [!WARNING]
> Only Claude Opus 5.5 has been tested thoroughly. Other models can be inconsistent, miscalculate or draw wrong conclusions. The ChatGPT, Gemini and Mistral connections have not been tried with real accounts yet.
>
> Do not expect good results from local models, especially below 16B parameters or with less than 16 GB of graphics memory.

The built-in **suitability test** gives a model six tasks with known answers, so you can see for yourself whether it follows the rules.

## Privacy and fair play

- **It only reads.** The app uses the clipboard, the game's log file, and the screenshots and build files you choose. It never presses keys in the game, reads its memory or changes its files.
- **The clipboard is only read while the game is in front**, right after you copy something there. What you copy in other programs is never looked at.
- **Your data stays on your PC** in plain, readable files, one folder per character.
- **The AI provider you choose** receives item texts, your character data, your questions and the screenshots you want read. With a local model, nothing leaves your PC.
- **The in-game chat is never sent anywhere.** The log file contains it, but the app only looks for areas, levels and deaths.
- **API keys** are encrypted for your Windows account and never shown again.
- **Downloads** come from poe2db.tw, poe2wiki.net, RePoE, GGG's passive tree export and, if your game is not in English, Exiled Exchange 2 (both on GitHub). Start with `--offline` to switch the automatic ones off.

The app does not automate anything in the game. Grinding Gear Games alone decides which tools are allowed, so use it at your own risk.

## Troubleshooting

<details>
<summary><b>F2 does nothing</b></summary>

- Run the game in **Windowed** or **Windowed Fullscreen** mode. The overlay cannot appear over exclusive fullscreen.
- If the game runs as administrator, start the app as administrator too.
- If the tray icon is missing, the overlay is not installed. Install Node.js and run `Install.cmd` again.
</details>

<details>
<summary><b>Ctrl+Alt+C does not add the item</b></summary>

- The **Logger** light at the top must be green.
- Path of Exile 2 must be the window in front. Items copied in a browser are not picked up.
- With **Stash mode**, **Gem mode** or **Keep mode** on, matching items go there instead of Loot. Copied it too early? Switch the mode on and copy the item again: it moves. With **Vendor mode** on, they count as vendor items.
- Copying the same item twice in a row counts once.
</details>

<details>
<summary><b>Areas or levels are not recognised</b></summary>

The app did not find the game log. Start it with the path to the file:

```
cd _app
python server.py --game-log "D:\Games\Path of Exile 2\logs\Client.txt"
```
</details>

<details>
<summary><b>Something else is wrong</b></summary>

Start the app with **`Start Armory (console).cmd`** to see all messages. Otherwise they are in `_app\armory.log`. Check the log for personal data before you share it, because it contains item and character names and folder paths.
</details>

## Built with Claude

This app was programmed with AI, and that should be no secret. [Claude](https://claude.com/product/claude-code), the AI from Anthropic, wrote the code, the tests and this documentation in Claude Code. The ideas, the decisions and the testing in the game come from [Blitzritze](https://github.com/Blitzritze), who plays with the app.

What that means for you:

- The commits name Claude as co-author, so you can see where it was involved.
- The calculations are fixed rules in the code, not guesses by an AI. They were checked against item texts from the game and against poe2db.tw.
- Mistakes are still possible. If a number looks wrong, please [report it](CONTRIBUTING.md#reporting-a-bug) with the item text.

This is separate from the AI inside the app: that one is optional, and you choose it yourself.

## Contributing

What is planned is on the [roadmap](https://github.com/users/Blitzritze/projects/1), for example the app in more languages, updates with one click and Linux.

Bug reports, ideas and translations are welcome. [CHANGELOG.md](CHANGELOG.md) lists what has changed. [CONTRIBUTING.md](CONTRIBUTING.md) explains how the project is built and what to check before a pull request.

The app itself speaks English and German and follows the language of your game. A new language is a single file, and [docs/languages.md](docs/languages.md) shows how to add one.

## Credits and legal

- Modifier data, item images and patch notes: [poe2db.tw](https://poe2db.tw) (CC BY-NC-SA 3.0)
- Gems, portraits and quests: [Path of Exile 2 Wiki](https://www.poe2wiki.net)
- Names of the gems in build files and of the areas: [RePoE](https://repoe-fork.github.io/poe2/)
- Item texts in the other languages of the game: [Exiled Exchange 2](https://github.com/Kvan7/Exiled-Exchange-2) (MIT)
- Passive tree: [official export](https://github.com/grindinggear/poe2-skilltree-export) by Grinding Gear Games

Each installation downloads this data itself. It is not part of this repository, and you must not redistribute it. The panels, frames and stat symbols of the app are drawn by its own code.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

It is not affiliated with Anthropic either. Path of Exile is a trademark of Grinding Gear Games, and the game content in the screenshots belongs to them.

## License

The code is available under the [MIT license](LICENSE). It does not cover the game content described above.

<p align="right"><a href="#top">Back to top</a></p>
