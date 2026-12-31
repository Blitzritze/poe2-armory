<a id="top"></a>

<p align="center">
  <img src="docs/images/banner.webp" alt="PoE 2 Armory: your Path of Exile 2 gear, stash and passive tree in one place" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Path_of_Exile_2-1.0-b8863b" alt="Path of Exile 2 1.0">
  <img src="https://img.shields.io/badge/Windows-11-2b6cb0" alt="Windows 11">
  <img src="https://img.shields.io/badge/installation-not_needed-3776ab" alt="Nothing has to be installed">
  <img src="https://img.shields.io/badge/runs-on_your_PC-2f855a" alt="Runs on your PC">
  <a href="#built-with-claude"><img src="https://img.shields.io/badge/built_with-Claude-d97757" alt="Built with Claude"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-6b46c1" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/guide.md">Guide</a> ·
  <a href="#safety-and-privacy">Can I get banned?</a> ·
  <a href="#troubleshooting">Troubleshooting</a>
</p>

**PoE 2 Armory tells you whether the item you just found is better than the one you are wearing.** Press `Ctrl+Alt+C` on an item in the game. The app compares it with your gear, shows what happens to your resistances in the next act, and lists what in your stash could improve it. With Path of Building 2 it also calculates how much damage you gain or lose. If you want a second opinion, an AI of your choice gives a verdict with reasons.

<p align="center">
  <img src="docs/images/demo.gif" alt="An item is copied in the game, compared with the equipped weapon and judged by the AI" width="900">
  <br>
  <sub>A real answer from Claude Opus 5.5. The waiting time (9 seconds) is shortened.</sub>
</p>

## Contents

- [Why](#why)
- [Features](#features)
- [Themes](#themes)
- [Quick start](#quick-start)
- [Using it in the game](#using-it-in-the-game)
- [Updates](#updates)
- [Choosing an AI](#choosing-an-ai)
- [Safety and privacy](#safety-and-privacy)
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
  <img src="docs/images/character.webp" alt="The character tab: gear on the left, what stands out, resistances, damage per hit and the largest hits you survive on the right" width="100%">
  <br>
  <sub>The damage numbers in the pictures need the free program <a href="#optional-damage-numbers-with-path-of-building-2">Path of Building 2</a>. Everything else works without it.</sub>
</p>

| Feature | What it does |
|---|---|
| **Loot check** | Shows the result in the game right after you copy an item. Starts with one line, such as “Cast Speed +7%, but Lightning falls to 48% in Act 4”, or with your damage if you use Path of Building 2. All numbers are one click away. Compares the item with each slot and weapon set it fits: Life, resistances now and in the next act, spell and weapon stats, flasks and charms. Warns you when swapping would break a requirement. |
| **Character** | Your gear and your values on one page. **What stands out** at the top names low resistances, what falls in the next act and attributes that are only just enough. |
| **Crafting help** | Shows the tier of each modifier and what you can make of an item with your stash: every modifier and tier that can come, how likely it helps your build or makes the item worse, and what happens with bad luck. The chances are estimates of the community from Early Access, not numbers of the game. |
| **Vendors and market** | Tells you whether to buy what you copy from a vendor. Recognises market offers by their price note and checks whether your stash covers the price. |
| **Passive tree** | Your current tree next to the target from your guide, with the points you have used, what to take next and where the two differ. Reads both from a screenshot, your own also from the game log. |
| **Guide import** | Reads the build files (`*.build`) that many guides offer for the game's build planner: target tree, gems and gear for each act, without an AI. |
| **Path of Building 2** | Sets up your whole character from one export code: gear, character panel, quest rewards, skills and passive tree, with a preview and undo. **If it is installed,** the app also shows how items, passives and supports change your damage, see [below](#optional-damage-numbers-with-path-of-building-2). |
| **Skills and stash** | Skill gems with supports, effective levels and guide comparison. All stash tabs with your amounts. |
| **Campaign** | Tells you what to do next and why, without an AI. Follows your act, area and level. Knows every quest and its rewards, marks the ones your guide takes, and shows a small quest tracker on top of the game. Reads the Death Summary of the game from a screenshot and tells you what would have helped. Builds search strings for vendors and your stash by clicking. |
| **Endgame** | Checks whether you are ready for maps, tracks your runs and rates waystones against your build. |
| **Your game's language** | Play in English, German or one of [eight other languages](docs/guide.md#language-of-the-game). The app recognises it and shows items as they are in your game. The app itself speaks all of them, and Turkish. |
| **Advisor** | Answers questions about your character and knows your gear, tree, goals and the latest patch notes. Needs an AI. Without one you find your goals there. |

<table>
  <tr>
    <td width="50%"><img src="docs/images/passive-tree.webp" alt="Passive tree with current and target path, and what the next points would bring"><br><sub><b>Passive tree:</b> gold is allocated, blue is missing from your target. On the right is what every point brings</sub></td>
    <td width="50%"><img src="docs/images/skills.webp" alt="Skill gems with their supports and the damage each support adds"><br><sub><b>Skills:</b> how much every support adds, which one would add more, and what the guide recommends</sub></td>
  </tr>
  <tr>
    <td><img src="docs/images/stash.webp" alt="Currency stash tab"><br><sub><b>Stash:</b> what you own is bright, the rest is dimmed</sub></td>
    <td><img src="docs/images/campaign.webp" alt="Campaign view with quest rewards"><br><sub><b>Campaign:</b> what to do next, open rewards, what killed you and search strings for vendors</sub></td>
  </tr>
</table>

### Optional: let the app follow your passive tree

The game writes every click on a passive node into its log. Switch on **Take over points from the game** in the Settings tab, and points you set appear in the app by themselves. There you can also let the app tick off quests that give passive points.

Both are **off by default**, because some things are not in the log and no app can find them out:

- **Confirmed or cancelled:** the log does not say whether you saved a change. New points appear at once, and one click undoes the last change. When you take points back, the app asks.
- **Set and taken back:** if you set a point, save it and take it back without closing the tree, it looks like a wrong click. The app leaves the point out then.
- **Attribute and weapon set:** the app takes them from the target of your guide. Without one it asks for the attribute.
- **Other quest rewards:** only passive points are in the log. Resistances, Spirit and Life are ticked off by hand.

You can do without it and still use **Read from the game log**: one click builds your tree from every point the log has for this character.

### Optional: damage numbers with Path of Building 2

> [!IMPORTANT]
> **These features need [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) on the same PC.** It is a free program of the community. The app does not contain it and does not install it.

| Where | What you get with it |
|---|---|
| **Character** | Your damage per hit, also against a boss, and the largest hit of each kind that you survive, now and in the next act |
| **What to look for** | Which modifiers would help you most, for every slot, and a search string for them |
| **Loot and kept items** | How an item changes your damage and the largest hits |
| **Crafting** | What every modifier and tier would change, how likely a step helps your build or makes the item worse, and whether it can become better than yours |
| **What killed me?** | Which kept items and modifiers would let you survive a larger hit of the kind that killed you |
| **Passive tree** | What your next points and any other passive change, strong notables nearby with the best way to them, and which points you could take back |
| **Skills** | How much damage every support adds, and which ones would add more |
| **AI** | Judges items, skills and passives with these numbers instead of estimating |

<p align="center">
  <img src="docs/images/damage.webp" alt="A ring compared with the one you wear: damage and speed of three skills, and the largest hit of each element you survive before and after" width="900">
  <br>
  <sub><b>All numbers</b> of a ring: more speed for your skills, but a single lightning hit could only be 2324 instead of 3904.</sub>
</p>

<table>
  <tr>
    <td width="50%"><img src="docs/images/what-to-look-for.webp" alt="What to look for: the modifiers that would help most, for every slot"><br><sub><b>What to look for:</b> the modifiers that would help you most, slot by slot</sub></td>
    <td width="50%"><img src="docs/images/crafting.webp" alt="Crafting steps for an amulet, from certain to risky, with their chances"><br><sub><b>Crafting:</b> what your stash can make of an amulet, and what can go wrong. The chances are estimates of the community</sub></td>
  </tr>
</table>

Install it and **start it once**, because it loads the rest of its files then. After that switch it on in the Settings tab under **Path of Building 2**. Path of Building 2 does not have to be running, and your builds in it are not touched. Everything else in the app works without it, and as long as it is off, you see nothing of it but the switch.

The numbers are calculations, not facts. The app checks them against your character panel and tells you what is not included. [More in the guide](docs/guide.md#damage-and-the-largest-hits-you-survive).

### On top of the game

Copy an item with `Ctrl+Alt+C`, and for a few seconds a small card shows what gets better and what gets worse. It works without an AI, and clicks go through it into the game. You can switch it off or move it in the settings of the overlay.

Ask the AI and go back to the game: a message tells you when it has answered. Click **⧉** at an answer to keep it open in a small window while you craft.

<p align="center">
  <img src="docs/images/card.webp" alt="The card after copying a pair of boots: values, a warning about Dexterity and the resistances now and in the next act" width="800">
  <br>
  <sub>These boots would switch off the body armour, because the old ones have the Dexterity it needs. The background is a placeholder, not the game.</sub>
</p>

Press `F2` and the whole app opens over the game. Press it again and you can keep playing without clicking first. If you like, the quest tracker and a pinned overlay make room by themselves when you open your inventory or another window in the game. You switch that on in the settings of the overlay.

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

Switch under **Settings**. The browser and the overlay each remember their own theme.

On a few holidays, Modern has effects behind the page, such as snow at Christmas or bats at Halloween. A switch in the settings turns them off.

## Quick start

You need Windows (tested on Windows 11) and Path of Exile 2. Everything else is in the package. Two more things are optional, but make the app a lot better:

- **[Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2), strongly recommended:** one export code fills in almost your whole character, and the [damage numbers](#optional-damage-numbers-with-path-of-building-2) need it. It is free.
- **An AI, recommended:** it gives verdicts with reasons and answers questions, see [Choosing an AI](#choosing-an-ai).

1. Open the [latest release](https://github.com/Blitzritze/poe2-armory/releases/latest) and download **`PoE2-Armory-….zip`** (about 180 MB, not the one with `-app`).
2. Right-click the file, choose **Properties**, tick **Unblock** and click **OK**. Then unpack it into a folder of its own, for example in Documents.
3. Run **`Start Armory.cmd`**. The app starts without a window and puts an icon in the system tray.
4. Press `F2` in the game, or open <http://127.0.0.1:8737>.

<details>
<summary><b>Windows or your antivirus program warns about the file</b></summary>

The package is not signed, because a certificate costs money every year. If you skip **Unblock** in step 2, Windows can show "Windows protected your PC". Click **More info** and then **Run anyway**.

An antivirus program can react as well, because the app is new and unsigned, brings its own copy of Python and reads the clipboard. Only make an exception if the checksum is right.

You do not have to trust this blindly: the package is [built by GitHub](.github/workflows/release.yml) from the code in this repository, and `SHA256SUMS.txt` in the release has its checksum. To compare it, open PowerShell in the folder of the download and run:

```
Get-FileHash .\PoE2-Armory-*.zip
```

The app needs no administrator rights and installs nothing. [Removing it](#removing-the-app) takes a minute.
</details>

<details>
<summary><b>Start from the source code instead</b></summary>

For this you need [Python](https://www.python.org/downloads/) 3.12 or newer (tick **Add python.exe to PATH**) and, for the overlay, [Node.js](https://nodejs.org/).

1. Clone this repository or [download the code](https://github.com/Blitzritze/poe2-armory/archive/refs/heads/main.zip).
2. Run **`Install.cmd`** once. It installs the packages for reading screenshots without an AI and the overlay.
3. Run **`Start Armory.cmd`**. Without the overlay it opens your browser.
</details>

The setup opens by itself. Only your character is required. To compare items, the app also needs your gear and your character panel. On the first start it downloads the passive tree, item images and game data in the background, a bar at the bottom right shows how far it is.

As soon as your character is created, the app offers you a tour. It shows the whole app with an example character, tab by tab, and the messages on top of the game. You open everything yourself with a click, so you see where it is. After it you go on with your own character. You can start the tour again at any time under **Settings**. If you switch on something else later, the app explains it then.

> [!NOTE]
> In the build step an AI turns your guide or a short description into rules for your build. Without one, read in the build file of your guide, or choose your weapons and what your damage is based on. You can also skip the step, the item comparison works anyway.

## Using it in the game

| Key | What it does |
|---|---|
| `Ctrl+Alt+C` | Copies the item under your cursor. It appears in **Loot**, already compared. |
| `F2` | Opens and closes the overlay. You can change the key in the overlay under **Settings**. |
| `Esc` | Closes the overlay. |
| `Win+Shift+S` | Takes a screenshot of your character panel, a passive tree, a guide or the Death Summary. Then click the screenshot button in the matching tab, usually under **More** or **Update tree**. It shows the latest one and asks before reading it. |

The AI always answers with one of these verdicts:

| For | Verdicts |
|---|---|
| Items | **Equip**, **Buy**, **Craft**, **Keep**, **Discard** |
| Waystones | **Run**, **Reroll**, **Discard** |

If you follow a **Keep**, click the button of the same name. The app remembers the item and tells you when it becomes useful or outdated.

Four switches at the top right decide what happens to the items you copy: **Vendor mode** for items at a vendor, **Keep mode** for gear in your stash that you want to keep, **Stash mode** to record your currency and **Gem mode** to record your skills. Switch them off again when you are done. Everything else is in the [guide](docs/guide.md). To replace the gear you wear with every copy, click **More** and then **Overwrite gear** in the Character tab.

## Updates

When the app starts, it looks for a new version on GitHub. If there is one, a line at the top tells you. Click it to see what has changed, and then decide between **Update now** and **Later**. Nothing is installed without your click.

Your characters and settings are backed up first and stay as they are. If the new version does not start, the old one comes back by itself. Under **Settings** you can check by hand, read **What is new** again or switch the check off.

## Choosing an AI

The setup asks you once. Later you find the choice under **Settings**. It applies to everything in the app. You can also use the app without an AI: then it leaves out the buttons and texts that need one.

| Provider | How you pay | Status |
|---|---|---|
| **Claude** (default) | Your Claude plan, through [Claude Code](https://code.claude.com/docs) | Uses Opus 5.6. Also tested with Opus 5.5 |
| **ChatGPT** | Your ChatGPT plan, through the Codex CLI | Experimental |
| **Google Gemini** | Your Google account, through the Antigravity CLI | Experimental |
| **Mistral** | Your Mistral account, through the Vibe CLI | Experimental |
| **OpenRouter** | Your own API key, pay per use | Experimental |
| **Ollama** or your own server | Free, runs on your graphics card | Experimental |

> [!WARNING]
> Only Claude Opus 5.5 and Opus 5.6 have been tested thoroughly. Other models can be inconsistent, miscalculate or draw wrong conclusions. The ChatGPT, Gemini and Mistral connections have not been tried with real accounts yet.
>
> Do not expect good results from local models, especially below 16B parameters or with less than 16 GB of graphics memory.

The built-in **suitability test** gives a model six tasks with known answers, so you can see for yourself whether it follows the rules.

## Safety and privacy

### Can I get banned for this?

**Nobody can promise that you won't.** Grinding Gear Games (GGG) has not approved this app, its rules can change, and GGG alone decides about your account. You use the app at your own risk and responsibility.

The app is built to follow the [rules of GGG for third-party tools](https://www.pathofexile.com/developer/docs#policy), as they were in December 2026:

| What the rules say | What the app does |
|---|---|
| Programs that run separately from the game are permitted, but GGG does not encourage them. | It is a program of its own with its own windows. |
| Programs that interact with the game or its files are forbidden and lead to a ban. | It presses no keys and clicks nothing in the game, does not read the game's memory and changes none of its files. |
| The clipboard may be read once per key press. | It reads the clipboard once after you copy something, and only while the game is in front. What you copy in other programs is never looked at. |
| You have to know what happens with data from the clipboard, the screen and the game's log. | It is listed below. There are no automatic screen captures. |

GGG's [privacy policy](https://www.pathofexile.com/legal/terms-of-use-and-privacy-policy) says that the game collects a list of the programs running on your PC. So assume that GGG can see that you use this app.

### What it reads and writes

It reads:

- **The item you copy** in the game
- **The game's log** (`Client.txt`): the area you enter, your level, your deaths, and the passive points you set. Passive points are only used if you click **Read from the game log** or switch one of the two options on. The log also contains the chat. The app skips those lines, and the log itself is never sent anywhere.
- **The language and the key bindings** in the game's settings file
- **Whether a key is pressed that opens a window in the game**, only if you let the overlay make room, only for the windows you choose, and only while the game is in front. The game gets the key as always, and nothing is stored
- **Screenshots**, when you click the button for it, and **build files** or export codes of Path of Building 2 that you choose
- **The program files of Path of Building 2**, only if you switch on its damage numbers. They run in a process of their own that cannot write files or open a connection. Your builds are not read
- **Which window is in front**, to know whether you are in the game

It writes only into its own folder, with two exceptions: the window data of the overlay (`%APPDATA%\poe2-armory-overlay`) and, if you enter one, your API key (`%LOCALAPPDATA%\PoE2-Armory`, encrypted for your Windows account). If you let it start with Windows, it also adds a shortcut to your startup folder. There are no accounts, no statistics and no telemetry.

### Every connection it makes

| Address | When | What for |
|---|---|---|
| `127.0.0.1` | Always | The app itself. Only your own PC can reach it. |
| `api.github.com`, `github.com` | At the start and once a day. You can switch this off under **Settings**. | Is there a new version? It is only downloaded after you click **Update now**. |
| `poe2db.tw`, `cdn.poe2db.tw` | First start, every six hours for new patches, missing images, export codes with charms, gems you record or name in a question, and new kinds of items if your game is not in English | Modifiers, quests, patch notes, images, what a charm does, the supports and weapons of a gem, texts in your language |
| `www.poe2wiki.net` | Missing images | Images of items, gems and classes |
| `raw.githubusercontent.com`, `api.github.com` | First start, once a week, new patches | Passive tree from GGG's official export, once a week the short names of currencies in market offers from Exiled Exchange 2. If your game is not in English, also its item words |
| `raw.githubusercontent.com` | At the start and every six hours, only if you calculate with Path of Building 2 | The number of its newest version |
| `repoe-fork.github.io` | First start, once a week, new patches, build files, export codes of Path of Building 2 | Names of areas and gems, values of the item bases and of monsters |
| `pobb.in`, `pastebin.com` | Only when you paste a link from there as an export code and click **Continue** | The export code behind this link. pobb.in asks programs for a contact, so it is told the address of this project |
| **The AI you chose** | Only when you ask it something, and for the list of its models: once a day at most, and when you click **Load models** | Item texts, your character data, your question, and a screenshot if you want it read |

Apart from the AI, these sites never receive anything about your character. They see your IP address, as with every website, and the name of an item or gem when the app asks for its picture or its data. With a local model the AI runs on your PC as well.

If you click **Install** for an AI program, the app runs the official installer of that provider. Start the app with `--offline` to switch off all automatic downloads and the check for updates.

### No warranty

The app is free and comes without any warranty. It can contain errors, and an AI can be wrong. Look at an item yourself before you destroy, sell or change it. The [MIT license](LICENSE) says the same in legal terms.

### Removing the app

1. Click the tray icon with the right mouse button and choose **Quit Armory**. If **Start with Windows** is ticked there, switch it off first.
2. Delete the app folder. Your characters are in it, so keep their folders if you want to come back.
3. Delete `%APPDATA%\poe2-armory-overlay` and, if it exists, `%LOCALAPPDATA%\PoE2-Armory`.

Nothing else is left. An AI program you installed for the app, for example Claude Code, stays until you remove it yourself.

## Troubleshooting

<details>
<summary><b>F2 does nothing</b></summary>

- Run the game in **Windowed** or **Windowed Fullscreen** mode. The overlay cannot appear over exclusive fullscreen.
- If the game runs as administrator, start the app as administrator too.
- If the tray icon is missing and you started from the source code, the overlay is not installed. Install Node.js and run `Install.cmd` again.
</details>

<details>
<summary><b>Ctrl+Alt+C does not add the item</b></summary>

- The light at the top, next to the switches, must be green. **Logger off** usually means that the app was started with `--no-logger`.
- Path of Exile 2 must be the window in front. Items copied in a browser are not picked up.
- With **Stash mode**, **Gem mode** or **Keep mode** on, matching items go there instead of Loot. Copied it too early? Switch the mode on and copy the item again: it moves. With **Vendor mode** on, they count as vendor items.
- Copying the same item twice in a row counts once.
</details>

<details>
<summary><b>Areas or levels are not recognised</b></summary>

The app did not find the game log. Quit the app first: tray icon → **Quit Armory**. Then open the folder of the app in the Explorer, type `cmd` into the address bar and press `Enter`. Start the app there with the path to the file, with the quotation marks:

```
"Start Armory.cmd" --game-log "D:\Games\Path of Exile 2\logs\Client.txt"
```

If you want the app to start with Windows, switch that on afterwards. Then it keeps the path.
</details>

<details>
<summary><b>Something else is wrong, or you want to report a bug</b></summary>

Click **Self-test** in the **Settings** tab. It checks the game log, copying items, the overlay, the game data, the folder and the AI, and tells you what to do.

If that does not help, click **Copy for a bug report** there and [report the bug](https://github.com/Blitzritze/poe2-armory/issues/new?template=bug.yml). The app takes out names, folders, addresses and keys. You see the text before you copy it.

If the app cannot start, a window says why. **`Start Armory (console).cmd`** shows all messages. Otherwise they are in `_app\armory.log`. Check this file for personal data before you share it, because it contains item and character names and folder paths.
</details>

## Built with Claude

This app was programmed with AI, and that should be no secret. [Claude](https://claude.com/product/claude-code), the AI from Anthropic, wrote the code, the tests and this documentation in Claude Code. The ideas, the decisions and the testing in the game come from [Blitzritze](https://github.com/Blitzritze), who plays with the app.

What that means for you:

- The commits name Claude as co-author, so you can see where it was involved.
- The calculations are fixed rules in the code, not guesses by an AI. They were checked against item texts from the game and against poe2db.tw. The chances in the crafting help are the exception: they build on estimates of the community.
- Mistakes are still possible. If a number looks wrong, please [report it](CONTRIBUTING.md#reporting-a-bug) with the item text.

This is separate from the AI inside the app: that one is optional, and you choose it yourself.

## Contributing

What is planned is on the [roadmap](https://github.com/users/Blitzritze/projects/1), for example Linux.

Bug reports, ideas and translations are welcome. [CHANGELOG.md](CHANGELOG.md) lists what has changed. [CONTRIBUTING.md](CONTRIBUTING.md) explains how the project is built and what to check before a pull request.

The app itself speaks English, German, French, Spanish, Portuguese (Brazil), Russian, Korean, Japanese, Traditional Chinese, Thai and Turkish, and follows the language of your game. Except for English and German, an AI made the translations and nobody has proofread them yet. If you speak one of these languages, please [help us proofread it](docs/languages.md#proofreading-a-language). A new language is a single file, and [docs/languages.md](docs/languages.md) shows how to add one.

## Credits and legal

- Modifier data, item images and patch notes: [poe2db.tw](https://poe2db.tw) (CC BY-NC-SA 3.0). The chances of the modifiers there are estimates of the community.
- Gems, portraits and quests: [Path of Exile 2 Wiki](https://www.poe2wiki.net)
- Names of the gems in build files and of the areas, values of the item bases and of monsters: [RePoE](https://repoe-fork.github.io/poe2/)
- Item texts in the other languages of the game, short names of currencies: [Exiled Exchange 2](https://github.com/Kvan7/Exiled-Exchange-2) (MIT)
- Export codes: [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) (MIT). The app reads its format with its own code and contains nothing of it. The damage numbers are calculated by the copy you have installed
- Passive tree: [official export](https://github.com/grindinggear/poe2-skilltree-export) by Grinding Gear Games

Each installation downloads this data itself. It is not part of this repository, and you must not redistribute it. The panels, frames and slot symbols of the app are drawn by its own code.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

It is not affiliated with Anthropic either. Path of Exile is a trademark of Grinding Gear Games, and the game content in the screenshots belongs to them.

## License

The code is available under the [MIT license](LICENSE). It does not cover the game content described above.

<p align="right"><a href="#top">Back to top</a></p>
