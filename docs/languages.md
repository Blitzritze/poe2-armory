# Adding a language

A language is one file in `_app\static\languages`. It covers the web app, the overlay, the quest tracker, the log and the language the AI answers in. You need Node.js for the check.

1. Create the file. It is filled with the English texts.

   ```
   cd _app
   python tools\languages.py new fr "Français"
   ```

2. Translate the **right-hand side** of each line in `static\languages\fr.json`. Leave the left-hand side alone, it is the key. Whatever you have not translated yet appears in English.

3. Check the file. The tool lists missing texts, wrong placeholders and entries that are still in English.

   ```
   python tools\languages.py
   ```

4. Restart the app and choose the language under **Design and language**.

## What to watch out for

**The keys are German.** The app was first written in German, and its German texts serve as keys. You do not need to understand them: `en.json` has the English text for every key.

**Translate the seven verdicts first.** The app reads these words from the answers of the AI. Each needs its own clear translation:

| Key | English |
|---|---|
| `Anlegen` | Equip |
| `Kaufen` | Buy |
| `Craften` | Craft |
| `Aufheben` | Keep |
| `Weg` | Discard |
| `Laufen` | Run |
| `Umrollen` | Reroll |

**Placeholders** stand for inserted values:

| Placeholder | Meaning |
|---|---|
| `{0}`, `{1}` | Inserted value. You may change the order or leave one out. |
| `{0?s}` | Writes `s` only if value 0 is not empty. Useful for plurals. |
| `{0!s}` | Writes `s` only if value 0 is empty. |
| `{0=}` | Inserts the value without translating it, for example text written by the player. |

**Keep the HTML tags** such as `<b>` as they are.

**Item names, modifiers and game terms** stay as the game shows them. Set Path of Exile 2 to English, because the app reads English item texts.

## Optional: general knowledge

New profiles start with a text about game mechanics and crafting that the AI gets with every question. Translate `_app\templates\knowledge.en.md` as `knowledge.fr.md` if you want it in your language. Otherwise the English one is used.

## New texts in the code

| Where | How |
|---|---|
| JavaScript with values | ``L`Text with ${value}` `` |
| JavaScript without values | `L('Text')` |
| Text from the server, shown by the interface | `LS(text)` |
| Python, log | `uebersetzung.melden(text)` |
| Python, files | `uebersetzung.wort(text)` or `uebersetzung.ls(text)` |

Then run `python tools\languages.py`. It finds texts without a translation and names the file and line.
