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

Use the same code as the app has for the language of the game: `fr`, `es`, `pt`, `ru`, `th`, `ko`, `ja` or `zh`. Then the app switches to it on its own when somebody plays in that language.

## Words of the game

Most people who use the app in your language also play in it, but not everybody. So terms of the game can have two translations:

- In `texts` and `server`, write them for somebody whose game is in **English**: "Movement Speed" stays "Movement Speed", because that is what their game shows.
- In `_same_as_game`, repeat only the lines that read differently when the game is in **your language**, with the official words of the game. `de.json` shows how: `"Movement Speed": "Bewegungsgeschwindigkeit"`.

Names of items, skills, areas and quests need no translation. The app takes them from the game data.

## What to watch out for

**The keys are the English texts of the app.** Some have an addition after a `|`, for example `Archive|button`. It tells you where the text appears, because the same English text can need two translations. Leave the addition out of your translation.

**Translate the seven verdicts first.** The AI writes them in English, the app shows your words. Until December 2026 the AI wrote the translated words, so the app still reads them in older answers. Each needs its own clear translation:

| Verdict | Meaning |
|---|---|
| `Equip` | Put the item on |
| `Buy` | Buy it from the vendor or on the market |
| `Craft` | Improve it with currency |
| `Keep` | Put it in the stash for later |
| `Discard` | Not worth keeping |
| `Run` | Waystone: run the map |
| `Reroll` | Waystone: change its modifiers first |

The translations belong in the part `server` of the file.

**Placeholders** stand for inserted values:

| Placeholder | Meaning |
|---|---|
| `{0}`, `{1}` | Inserted value. You may change the order or leave one out. |
| `{0?s}` | Writes `s` only if value 0 is not empty. Useful for plurals. |
| `{0!s}` | Writes `s` only if value 0 is empty. |
| `{0=}` | Inserts the value without translating it, for example text written by the player. |

**Keep the HTML tags** such as `<b>` as they are.

**A translation that starts with a hyphen** is joined to the word before it: `mode` becomes `-Modus` for "Lager-Modus".

**The lines at the top** of the file: `_name` is the name in the language menu, `_locale` sets how numbers and dates look, and `_ai_name` is the language in which the AI answers, with its English name first, for example `French (Français)`. With `"_date": "2-digit"` dates are written as 18.12. instead of with the name of the month.

**Item names, modifiers and game terms** stay as the game shows them. Set Path of Exile 2 to English, because the app reads English item texts.

## Optional: general knowledge

New profiles start with a text about game mechanics and crafting that the AI gets with every question. Translate `_app\templates\knowledge.en.md` as `knowledge.fr.md` if you want it in your language. Otherwise the English one is used.

## New texts in the code

Write the text in English where it is used, then add the German translation to `static\languages\de.json`. There is no file for English.

| Where | How |
|---|---|
| JavaScript with values | ``L`Text with ${value}` `` |
| JavaScript without values | `L('Text')` |
| The same English text needs two translations | `L('Archive', 'button')`, the key is then `Archive\|button` |
| Plural | ``L`${n} note${n === 1 ? '' : 's'}` ``, the key is `{0} note{1}`. Translations can use `{1?e}` |
| HTML that must not be translated | `translate="no"` in the tag directly before the text |
| Text from the server, shown by the interface | `LS(text)` |
| Python, log | `translation.report(text)` |
| Python, files | `translation.word(text)` or `translation.ls(text)` |
| Python, "A or B" with inserted values | `translation.OR.join(values)` |
| Python, part of a question to the AI | plain English. `translation.english(text)` for texts that the app stored in the language of the player |

Then run `python tools\languages.py`. It finds texts without a translation and names the file and line.

Texts from the server are recognised by their fixed words, so every text with inserted values needs some. Up to December 2026 the app stored such texts in German in the character folders. `LS` and `ls` recognise them with the help of `de.json`, so do not delete entries there.
