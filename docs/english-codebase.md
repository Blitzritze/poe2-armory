# Task: make the whole codebase English

Working document for the branch `english-codebase`. Delete this file in the last commit before the merge.

## Goal

Everything a contributor reads is English: comments, docstrings, names, API routes, JSON fields, CSS classes, HTML ids, test output and the source texts of the interface. Players notice nothing. The app looks and behaves exactly as before in English and in German, and existing character folders keep working.

## Rules

- Work only on the branch `english-codebase`. Never push to `main`, never merge, never force-push, never change repository settings.
- Commit in small steps that each pass the checks, and push after every phase. A reviewer tests the result on Windows before the merge.
- Use the identity configured in this clone. Do not use a global git identity.
- No personal data in the repository: no real character folders, names, e-mail addresses or local paths. `tests/demo` is the only profile.
- No game files and no data from poe2db.tw in the repository. They are downloaded and ignored by `.gitignore`.
- No new dependencies for the app. Tools for the tests may have some, kept inside `tests`.
- Do not change behaviour, texts or calculations along the way. Note bugs you find under [Findings](#findings) instead of fixing them silently.
- Do not call a real AI before phase 6.
- After each phase, update [Progress](#progress), so that a new session can continue from there.

## Phase 0: safety net

Build this first. Without it, none of the later phases can be trusted.

Write a comparison that runs **two versions of the app on the same data** and treats them as black boxes, so it survives every rename:

1. Check out the base commit (the first commit of this branch) and the current state into two temporary folders. Give both the same downloaded data (`_app/icons`, `_app/tree-data`, `_app/game-data`). Let the app download it once, then run everything with `--offline`.
2. Copy `tests/demo` for each run and start `server.py --base <copy> --port <free port> --no-browser --no-logger --no-overlay --offline --game-log <file>`.
3. In a headless Chromium, open every tab in both themes and in the overlay view (`?overlay=1`), in English and in German. Also open the setup and all collapsed sections. Compare the **visible text** and report JavaScript errors and elements that are wider than their container.
4. Find controls by position or visible English text, not by id, class or `data-` attribute, because those get renamed.
5. Record what the app sends to the AI. Configure the provider "own server" in the settings, point it to a small fake server with the OpenAI chat format, trigger every AI feature through the interface and compare the requests word for word.
6. Use fixed fake answers that contain every verdict in both languages, and compare what the interface makes of them.

Then make sure the comparison can fail: change one label and one comparison value on purpose and check that both are reported.

## Phases

| Phase | Content |
|---|---|
| 1 | Comments and docstrings |
| 2 | Python names: functions, classes, variables, constants, command line `dest` names |
| 3 | JavaScript names, CSS classes and variables, HTML ids, `data-` attributes, overlay channels (`ov:`, `tr:`) |
| 4 | API routes and JSON fields, then the keys in the data files, with a migration |
| 5 | Source texts: English lives only in the code, German becomes a normal file `de.json`, `en.json` is deleted |
| 6 | Prompts for the AI, in a separate branch `english-prompts` based on this one |

Rename with the syntax tree in Python, not with search and replace. German words such as `ki`, `baum`, `ist` or `lager` appear in texts, keys and prompts at the same time.

Use one English word per German word everywhere:

| German | English | German | English |
|---|---|---|---|
| Beute | loot | Lager | stash |
| aufbewahrt | kept | Ausrüstung | gear |
| Urteil | verdict | Händler | vendor |
| Vergleich | comparison | Abgleich | sync |
| Berater | advisor | Einrichtung | setup |
| Ziele (Spieler) | goals | Ziel (Baum) | target |
| Verlauf | history | Wissen | knowledge |
| Stufe (Mod) | tier | Stand | status |
| Schwerpunkte | focus | Eignungstest | suitability test |
| Anforderung | requirement | Knoten | node |
| Ort | place | Gebiet | area |
| Akt | act | Aszendenz | ascendancy |
| Händlerware | goods | Anbieter (KI) | provider |
| Hinweis | note | Meldung | notification, message |
| Titel | title | Grund | reason |
| Zeit | time (variable: `stamp`) | Quelle | source |
| Belohnung | reward | Aufstieg | trial |
| Endziel | final target | Endbaum, `ende` | final |
| haupt (Passivbaum) | main | eigener | own |
| Abo | subscription | Malus | penalty |
| Sockel | sockets | Fenster | window |
| Taste | hotkey | Deckkraft | opacity |
| angeheftet | pinned | Sicherung | backup |
| Muster | pattern | Vorlage | template |
| fertig (Anzahl) | finished | gesamt | total |
| Schlüsselwörter | keywords | unsicher | unsure |
| Punkte (Test, Fakten) | points | Laufen (Map) | run |
| eingelesen | read in | erfasst | recorded |
| Währung | currency | Sonstiges | other |

Extend the table when you decide on further terms.

## What breaks easily

**Data files (phase 4).** Players have folders with German keys.

- Convert them once at start, after a backup. `characters.py` already does this for file names (`OLD_NAMES`, `rename_files`). Both steps must work one after the other, because some folders still have the German file names.
- An interrupted conversion must finish at the next start. Unknown keys stay as they are. Nothing is ever overwritten or deleted.
- The same applies to `armory-settings.json`, `armory-profiles.json`, `overlay/settings.json` and the value `armory-design` in the browser (`klassisch`, `saphir` and so on).
- `drops.txt`, `gear.txt` and the archive have German and English header lines. Both must stay readable.
- Old answers in `ai-history.md` contain German verdicts. They must still be recognised.
- Downloaded data may simply be loaded again: raise the format number.

**API.** `api()` in `app.js` treats every answer with a field `fehler` as an error. When this becomes `error`, no successful answer may contain a field of that name.

**Languages (phase 5).**

- `LS()` in `language.js` and `ls()` in `translation.py` must give the same result for every text. They match server texts by pattern: texts written by the player (`{0=}`) first, then lists, then the remaining patterns.
- Both contain German words on purpose, for example the rule for "A oder B".
- `languages()` returns German first, and `canonical()` and `in_all_languages()` rely on that order. The interface sorts separately.
- `tools/languages.py` finds texts through lists of German names (`FIELDS`, `CALLS`, `CONSTANTS`, `COMPOSED`, `VERDICTS`). Change them together with the names.
- Create `static/languages/de.json` from `en.json`, then delete `en.json`. Move its header values (`_name`, `_locale`, `_ki_name`) into the code.
- The fallback for a missing translation is the English text in the code. `translation.py`, `language.js` and `overlay/main.js` no longer load or merge an English file.
- `tools/languages.py` takes the English texts from the code when it checks languages or creates a new one. Update `docs/languages.md` to match.
- Ten English texts have two German sources today, so turning the file around would lose one of them. Give these texts a context, so that German keeps both wordings. Search for them again before you start, because the list may have changed:

  | English | German |
  |---|---|
  | Keep | Aufheben (verdict), Aufbewahren (button) |
  | Discard | Weg (verdict), Verwerfen (button) |
  | Remove | Weg (button), Entfernen |
  | Stash | Lager, Stash |
  | Archive | Archiv (tab), Archivieren (button) |
  | Done | Erledigt, Fertig |
  | Level | Level, Stufe |
  | off | aus, ausschalten |
  | The AI is building the search string | Die KI baut den Such-String, Die KI baut den Suchtext |
  | Unknown slot. | Slot unbekannt., Unbekannter Slot. |

- Four English texts contain plural rules such as `{1?s}`. Decide how they look as source texts in the code.
- Test a third language: create one with the tool, translate a few texts, and check that everything else appears in English. Do not commit it.

**Verdicts.** Internally the app uses the German words Anlegen, Kaufen, Craften, Aufheben, Weg, Laufen and Umrollen. They become Equip, Buy, Craft, Keep, Discard, Run and Reroll. Answers are read in all languages.

**Windows.** Most Windows calls are behind `os.name == "nt"`. They cannot be tested on Linux, so only rename there and list each touched place under [Findings](#findings).

**Line endings.** The repository stores LF. `.cmd` files are the exception and keep CRLF.

**Prompts (phase 6).** The verdicts were tuned with German prompts and Claude Opus 5.5. Translate them separately, then let the AI judge the same items several times with the old and the new prompts. Report every verdict that differs. This uses the AI plan of the account, so keep the number of runs small.

## Before each push

- The comparison reports no difference, except changes this document asks for.
- `python tools/languages.py` ends with "Everything is translated."
- All Python files compile, and `node --check` passes for all JavaScript files.
- A copy of `tests/demo` in the old format still opens correctly and loses nothing.
- `git diff --stat` contains only files that belong to the phase.

## Progress

| Phase | State |
|---|---|
| 0 | Done. `tests/compare` compares two versions of the app, [tests/README.md](../tests/README.md) explains how. The self-test reports both deliberate mistakes |
| 1 | Done. The comparison reports no difference, and the code without comments is identical |
| 2 | Done. The comparison reports no difference |
| 3 | Done. The comparison reports no difference. Bookmarks with the old tab names still work |
| 4 | Done. With an old profile, the only difference is the line in the log about the conversion. With the converted `tests/demo` (`--profile new`) there is none |

Next: phase 5.

**How phase 4 treats old data**

- `characters.py` converts the fields of a profile once at the start (`FIELDS`, `convert_fields`), after the files have got their English names. Before that, all files are copied to `archive/backups/before-english-fields_…`. The two settings files are copied to `armory-backup_…` in the main folder.
- Tested with old field names, with old file names as well, after an interruption, with a second start, with unknown fields, and with files that contain both the old and the new name.
- The overlay converts its `settings.json` and keeps the old file as `settings.old.json`. The browser converts `armory-design`.
- The game data is loaded again once, the passive tree is built again from the files that are already there (`FORMAT = 2`). The images stay. Without an internet connection the app works as well, only the game data is missing until there is one.
- The questions to the AI are still German, and so are the fields of its JSON answers. They are translated where an answer is read (`AI_FIELDS`, `FOCUS`).

## Findings

- `characters.py` contains two text rules written for one early profile (they mention a guide author by name). Keep them working, and suggest a general solution here.
**Bugs that were there before.** Nothing of this was changed.

- `stop_old_instances` looks for `--ordner` in the command line. The start files do not use this option any more, so an old instance is not recognised.
- Loot: if the list is drawn again while the AI is still answering, its answer is lost and "The AI is thinking" stays.
- Passive tree: a click during the regular refresh can be overwritten by the older answer of the server.
- `drops_hash` ignores `character.json`. After a change of level or act, the comparisons in the loot tab stay old until something else changes.
- The English interface shows the German word "desecriert" for desecrated mods.
- "Remove support" only shows "Unknown action.": the button sends `support-weg`, the server expects `support_weg`.
- The report about changed game data shows the place of an item untranslated.
- `tracker.html` asks for `window.melden`, but `melden` is a `const` and therefore never part of `window`.
- Two texts of the setup say different things in German and English: where to find the guide images ("Reiter Kampagne" and "Character and Skills tabs"), and the instructions for the passive tree.
- If the settings contain an unknown language, the app falls back to German.
**Only renamed, not tested, because it needs Windows.** Please try these on Windows:

| Place | How to try it |
|---|---|
| `logger_loop`, `_clip_api`, `clip_text`, `beep`, `check_old_logger` in `server.py` | Copy an item in the game with Ctrl+Alt+C: it appears in the loot tab, and there is a sound |
| `foreground`, `focus_game` | F2 opens the overlay only while the game is in front, and the game gets the keyboard back |
| `start_overlay`, `stop_old_overlays` | Start the app twice: only one overlay stays |
| `set_autostart` | Switch the automatic start on and off. The shortcut in the startup folder has the right target |
| `SingleServer.server_bind`, `stop_old_instances` | Start the app twice on the same port |
| `output_to_file` | Start with `Start Armory.cmd`: `_app/armory.log` is written |
| `_dpapi`, `graphics_card` in `ai.py` | Save an API key and restart. The AI settings name the graphics card if it is too small |
| Installation and sign-in in `ai_accounts.py` | Advisor → AI: install a program and sign in |
**After the update**

- A browser tab that stays open during the update has to be reloaded once, because it still uses the old routes.
- Going back to an older version is only possible with the backups: the old version does not know the new field names.
