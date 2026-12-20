# Task: translate the app into the languages of the game

Working document for the branch `languages`, for issue #4. Delete this file in the last commit before the merge.

## Goal

The app speaks English and German. Afterwards it also speaks the languages below. Somebody who plays in one of them gets an app that reads as if it had been written in that language, with the words their game uses. English and German stay exactly as they are.

Nobody on the team speaks most of these languages. So the app says openly that a translation was made by an AI and has not been proofread yet, and where to report mistakes.

| Order | Code | `_name` | Address the player as | Notes |
|---|---|---|---|---|
| 1 | `fr` | Français | tu | |
| 2 | `es` | Español | tú | understandable in Spain and Latin America |
| 3 | `pt` | Português (Brasil) | você | Brazilian, not European |
| 4 | `ru` | Русский | ты | three plural forms, see below |
| 5 | `ko` | 한국어 | polite, as in game interfaces | |
| 6 | `ja` | 日本語 | です・ます | |
| 7 | `zh` | 繁體中文 | 你 | Traditional Chinese, words as used in Taiwan |
| 8 | `th` | ไทย | neutral, without ครับ/ค่ะ | no spaces between words, tall letters |
| 9 | `tr` | Türkçe | sen | the app cannot read a Turkish game, see below |

Finish one language completely before you start the next. Whatever is done by the morning can be used.

## Rules

- Work only on the branch `languages`. Never push to `main` or to another branch, never merge, never force-push. Do not touch issues, releases, tags or settings on GitHub. The repository is **public**: everything you push can be read by everybody.
- Use the identity configured in this clone. Do not use a global git identity. End commit messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- No personal data in the repository: no names, e-mail addresses, computer names or local paths. `tests/demo` is the only profile.
- No downloaded game data in the repository. Keep notes, word lists and screenshots in `.work/` in this clone and add that folder to `.git/info/exclude`.
- Translate yourself. Do not send the texts to a translation service, and do not call the AI of the app.
- Do not change the English texts, the German translation or the behaviour of the app, except where this document asks for it. Write bugs you find under [Findings](#findings).
- Do not change `VERSION` or `CHANGELOG.md`.
- Code, comments and commit messages are in English.
- At most two subagents at the same time, so that the plan of the account lasts for the night. If a usage limit stops you, the [Progress](#progress) table has to be good enough for a new session to go on.

## Read first

- [languages.md](languages.md): how a language file works, the two sections for words of the game, placeholders, plural
- `_app/static/languages/de.json`: the model for tone and for `_same_as_game`
- `_app/tools/languages.py`: creates and checks the files
- `_app/game_language.py`: reads the game in other languages, and therefore knows the official words
- `_app/static/language.js` and `_app/translation.py`: how texts are found

## Phase 0: preparation (once)

1. Check that the tests pass: `python3 -X utf8 -m unittest discover tests` and `cd _app && python3 -X utf8 tools/languages.py`.
2. **The note about the translation.** A language file gets the field `"_reviewed": true` or `false`. `de.json` is `true`, a new file from `tools/languages.py new` starts with `false`. If the language that is shown is not reviewed, the language part of the design panel (`theme.js`) shows a short line below the buttons: "Translated by an AI and not proofread yet." and the link "Report a mistake", which opens a new issue on GitHub with the language in the title. The link opens in the normal browser, also from the overlay. Add both texts to every language, and add a test.
3. `test_language_of_the_app` in `tests/test_game_language.py` uses French as a language the app does not have. Give the test its own list of languages, so that it stays a real test of the fallback to English.
4. **`lang` of the page.** `language.js` writes the code into `<html lang>`. For `zh` it has to be `zh-Hant` and for `pt` `pt-BR`, otherwise the browser picks the wrong shapes of letters. Check that nothing else reads that value.
5. **A check for the layout** in `tests/compare` or next to it: opens every tab, the setup, the design panel and the dialogs with `tests/demo`, in both designs, in the browser (1120, 1366, 1700 and 2560 px wide) and in the overlay (900, 1180 and 1700 px), and reports texts that are cut off, overlap or stick out of their box. German is the yardstick: whatever it also reports there is not new. Break something on purpose once to see that it is found.

Commit and push.

## For every language

1. **Word list.** Collect the official words of the game before you translate: classes, attributes, resistances, Life, Mana, Spirit, Energy Shield, Armour, Evasion, item classes, rarities, waystone, charm, flask, currency, essence, rune, skill gem, support gem, ascendancy, trials, the leagues in the stash tabs, desecration, breach, abyss, ritual, expedition and delirium. `game_language.load(code)` loads the dictionary, `glossary()` and `game_words()` search it, and poe2db has the pages of the language. Take what the game says. If a word cannot be found, write it into the list as not found and describe it in normal words instead of inventing a term.
2. **Create the file** with `python3 -X utf8 tools/languages.py new <code> "<_name>"` and set `_locale`, `_ai_name` (English name first, `French (Français)`) and, if needed, `_date`.
3. **The seven verdicts first.** They stand on small badges: short, clearly different from each other, and a clear instruction.
4. **Translate in blocks** of about 100 to 150 texts. Look up where a text appears whenever the English alone is not clear. `Level`, `Run`, `Keep`, `Stash`, `off` and similar words mean different things in different places, and the part after `|` says which.
5. **`texts` and `server`** are for somebody whose game is in **English**: terms of the game stay English there. **`_same_as_game`** repeats only the lines that read differently when the game is in this language, with the words from your list. Search systematically for every English term of the list, so that no line is forgotten.
6. **General knowledge:** translate `_app/templates/knowledge.en.md` as `knowledge.<code>.md`. Values and the structure with headings and dashes stay the same, because the app reads them.
7. **Review with fresh eyes.** Give a new subagent the English texts, your translations and the word list, but not your reasoning. It acts as a native speaker who plays Path of Exile 2 and looks for wrong meaning, stiff or literal sentences, wrong or changing terms, the wrong form of address, and spelling. Correct what is justified and repeat with another fresh subagent until only matters of taste are left, at most three rounds.
8. **Look at it.** Run the layout check, then look at screenshots of every tab yourself. Shorten the translation first. Change the CSS only if that is not enough, and then so that English and German look the same as before.
9. **Check, commit, push,** update the table under [Progress](#progress).

## What makes a good translation here

- Short and friendly, the way a player would explain it to a friend. Not more formal than the English text.
- Translate the meaning. If a sentence sounds translated, write it again.
- One word for one thing in the whole file.
- The punctuation of the language: « » with narrow spaces in French, „ “ or « » in Russian, 「」 in Japanese and Chinese, full-width punctuation there, decimal comma where it is used.
- Keys on the keyboard have the names printed on keyboards of that country. `Ctrl+Alt+C` stays as it is where nobody says anything else.
- **Numbers.** `{1?s}` only knows "with" or "without". Languages with more plural forms, such as Russian, need a wording that is right for every number: "Предметов: {0}" instead of "{0} предметов".
- **Gender and cases.** Inserted names can have any gender and do not change their form. Build the sentence so that it is right for all of them.
- Every placeholder of the English text appears, unless leaving it out is on purpose. HTML tags stay.

## What breaks easily

- `LS()` and `ls()` recognise texts of the server by their fixed words. The keys must stay exactly as they are.
- The app reads the verdicts from older answers in every language. A verdict that is also a common word or part of another verdict leads to wrong badges.
- The notice `This product isn't affiliated with or endorsed by Grinding Gear Games in any way.` is never translated.
- The classic design uses small capitals, capitals and letter spacing in many places. They tear Thai apart, do nothing useful in Korean, Japanese and Chinese, and turn the Turkish `i` into the wrong capital letter without the right `lang`. Switch them off per language where needed, for example with `:lang(th)`.
- Fonts: players use Windows. Add the fonts Windows has for these languages to the font lists: Malgun Gothic (Korean), Yu Gothic UI and Meiryo (Japanese), Microsoft JhengHei UI (Traditional Chinese), Leelawadee UI (Thai). The fonts of the classic design lack Cyrillic, so check that Russian falls back to something that suits it. Install Noto fonts for your own screenshots if you can.
- **Turkish** has no source for the words of the game, so the app cannot read a Turkish game, and `_same_as_game` stays empty. It can only be chosen by hand. Say so in `docs/languages.md`.
- The overlay program and the quest tracker read the same files. Check their texts too.

## At the end

- `docs/languages.md`: the field `_reviewed`, and how somebody proofreads a language and sends the corrections.
- `README.md` and `docs/guide.md`: which languages the app speaks, and that most of them were translated by an AI.
- All tests pass, and `tools/languages.py` ends with "Everything is translated."
- `tests/compare/compare.py --base b76d435` shows no difference in English and German, except the new languages in the design panel.
- The final message lists: what is finished, what is not, which words of the game were not found, and what has to be checked on Windows.

## Before each push

- `python3 -X utf8 -m unittest discover tests` passes.
- `python3 -X utf8 tools/languages.py` finds no problem in finished languages. An unfinished language is not pushed.
- `git diff --stat` contains only files that belong to this task, and no private data.

## Progress

| Step | State |
|---|---|
| Preparation | done |
| French | done, not proofread by a person yet |
| Spanish | done, not proofread by a person yet |
| Portuguese (Brazil) | done, not proofread by a person yet |
| Russian | done, not proofread by a person yet |
| Korean | done, not proofread by a person yet |
| Japanese | done, not proofread by a person yet |
| Traditional Chinese | done, not proofread by a person yet |
| Thai | done, not proofread by a person yet |
| Turkish | done, not proofread by a person yet |
| Final checks and documents | done |

## Findings

Bugs and open points that were found on the way. Nothing of this was changed, except where it says so.

- **Comparison, fixed here:** `tests/compare/boot.py` stopped loading too early. Since the app looks for updates, that loop also sleeps for hours, and the comparison took this as "everything is loaded". Both versions then ran without game data.
- `knowledge.en.md` and `knowledge.de.md` name the file `patch-stand.md`. The app calls it `patch-status.md`. The new languages have the right name.
- `knowledge.en.md` and `knowledge.de.md` say "6 charm slots at most". The game text says at most 3, and the app only has Charm 1 to 3. Please check it in the game; the new languages follow the English file.
- Some words are fixed in the code and stay English in every language, also in German: "Inventory" above the inventory, "Stash" above the stash, "Energy Shield", "Mana" and "Spirit" in the setup, "Level:" in the skills panel, "Map" in the quest tracker, and the marks `fractured`, `Impl`, `Unique`, `Notable` and `Keystone`.
- **Quest rewards next to a game in the same language:** the name of the trial is replaced before the sentence is translated, so half of it stays English, also in German: "Aufstieg 2: the other trial, e.g. Die Prüfung des Chaos". With an English game the line is right.
- The character window of the classic design has the words of the game, so in English for an English game. Only "Chaos" goes through the translation (`['chaos', L('Chaos'), …]` in `app.js`). In German that is the same word, in Spanish it reads Fire, Cold, Lightning, Caos.
- Str, Dex and Int next to "Support Gem Capacity" in the skills panel stay English, also next to a game in the same language. `skills.js` has its own list for them. The build overview does use the words of the game.
- **Words of the game without a confirmed source:** "Support Gem Capacity", "Ancient Augments" (only Spanish is confirmed), "Castle materials", "Reforging Bench", "Desecration" as a noun, "Basic attack" and salvaging an item. They are translated by their meaning or stay English. Please compare them with the game.
- **Turkish:** there is no source at all, so the terms of the game stay English and everything around them is a free translation.
- **Thai game:** 340 gem names in the dictionary still carry markup of the game, for example `<size:37>{ศรสายฟ้า}` for Lightning Arrow. The app shows it like that on the cards and in the skills tab. `game_language.py` would have to remove it when it reads the names.
- The button "Tick off everything before Act {0}" says "before Act Endgame" as soon as the character is in the endgame, in every language (`setup.js`).
- The AI window calls every model "experimental, not tested" as soon as the app is in one of the new languages, because `TESTED_LANGUAGES` in `ai.py` only has English and German. That is true for now, but it will surprise people who use a tested model.
- `tools/languages.py` lists "Towns and areas" as no longer used. The German file already had this text, so the new languages have it too.
- `CONTRIBUTING.md` asks for every changed text in every language file. With ten files that is a lot for a small pull request. Maybe allow a missing translation there, the app then shows the English text.
- The act is put together as "Act " + number. Korean says "3장", with the number first, so the Korean app uses the word "액트 3" that players use.
