# Adding a language

A language is one file in `_app\static\languages`. It covers the web app, the overlay, the quest tracker, the log and the language the AI answers in. You need Node.js for the check.

1. Create the file. It is filled with the English texts.

   ```
   cd _app
   python tools\languages.py new it "Italiano"
   ```

2. Translate the **right-hand side** of each line in `static\languages\it.json`. Leave the left-hand side alone, it is the key. Whatever you have not translated yet appears in English.

3. Check the file. The tool lists missing texts, wrong placeholders and entries that are still in English.

   ```
   python tools\languages.py
   ```

4. Restart the app and choose the language in the Settings tab under **Look and language**.

`de`, `fr`, `es`, `pt`, `ru`, `th`, `ko`, `ja` and `zh` are the codes the app has for the language of the game. It switches to these on its own when somebody plays in that language.

Turkish (`tr`) is an exception, and so is every language that is not in this list. The app has no source for the Turkish words of the game, so it cannot read a Turkish game. The language can only be chosen by hand, its file has no `_same_as_game`, and the terms of the game stay English.

## Proofreading a language

An AI translated every language except English and German, and nobody has proofread them yet. As long as that is so, the file says `"_reviewed": false`, and the app shows a note with a link for reporting mistakes under **Look and language**. If you speak one of these languages, this is how you can help:

- **A single mistake:** click **Report a mistake** in the app, or open an [issue](https://github.com/Blitzritze/poe2-armory/issues/new). Write down the wrong text, where you saw it and how it should read.
- **The whole language:**
  1. Open `_app\static\languages\<code>.json`, for example `fr.json`. On the left is the English text, on the right the translation. Only change the right-hand side.
  2. Start with the verdicts, the tabs and the buttons, then use the app for a while and correct what sounds wrong. `texts` and `server` are for somebody who plays in English, `_same_as_game` is for somebody whose game is in your language too.
  3. Read `_app\templates\knowledge.<code>.md` as well. Players see this text under **What the AI knows about you**, the AI gets the English one. Every line has to stay in its place.
  4. Run `python tools\languages.py` in the folder `_app`. It must end with "Everything is translated."
  5. When you have gone through all of it, set `"_reviewed": true`. Then the note disappears.
  6. Send a pull request, or attach the changed file to an issue if you do not use Git.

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

**The lines at the top** of the file: `_name` is the name in the language menu, `_locale` sets how numbers and dates look, and `_ai_name` is the language in which the AI answers, with its English name first, for example `French (Français)`. With `"_date": "2-digit"` dates are written as 18.12. instead of with the name of the month. `_reviewed` says whether somebody who speaks the language has [proofread it](#proofreading-a-language). A new file starts with `false`.

**Look at the result.** `tests/compare/layout.py` finds texts that are cut off or stick out of their box, see [tests/README.md](../tests/README.md#checking-the-layout-of-a-language). Make the text shorter first. What only your language needs in the layout, for example another font, belongs in `_app\static\languages.css`.

**Item names, modifiers and game terms** stay as the game shows them, see [Words of the game](#words-of-the-game). If the app cannot read a game in your language, set Path of Exile 2 to English.

## Optional: general knowledge

New profiles start with a text about game mechanics and crafting. The AI always gets it in English, players see it in the Advisor in the language of the app. Translate `_app\templates\knowledge.en.md` as `knowledge.it.md` if you want it in your language, line by line: the app finds the English rule by the number of its line. Otherwise the English text is shown.

## New texts in the code

Write the text in English where it is used, then add the translation to every file in `static\languages`. There is no file for English. If you do not speak a language, say so in the pull request.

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
