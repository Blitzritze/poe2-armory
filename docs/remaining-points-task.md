# Task: fix the remaining points

The check of the whole app left a list of small points that nobody has fixed yet. **Fix all of them**, one after the other, on the branch `remaining-points`, which starts at 1.19.0. This file and the folder `check/` are removed before anything is merged.

Nobody can answer questions while you work. The decisions are made below, so follow them. Where one turns out to be wrong or impossible, choose the careful way, write down why and go on. If you are stopped, a new session goes on from the table at the end.

**These are small things.** Most of them need a few lines and one test. If a point turns into a large change, stop, take the smallest change that helps the player, and write down what is left.

## The same steps for every point

1. **Reproduce it** in 1.19.0. The descriptions of 21 and up come from a check of an older version, and 1.19.0 has fixed 66 other points since then. **Expect that some are gone:** write “gone” with the evidence and go on. Points marked with (*) are probably gone.
2. **Write the test** that fails, in `tests/`, next to the ones for the same part. Not for texts, documents and pure looks. Where a test wants the old behaviour and the decision below says otherwise, change that test and say so in the commit.
3. **Fix it** where the cause is, not where it shows. Look for the same mistake in other places. No change that the point does not need.
4. **Try it** as a player would: in the running app, with a browser if anything visible changes. Both designs, 380 to 1600 pixels, the overlay page (`?overlay=1`) from 900, English, German and one more language. Look at the pictures yourself.
5. **Texts:** every new or changed one in all ten files of `_app/static/languages`, with the words of the game, see [languages.md](languages.md). `cd _app && python3 -X utf8 tools/languages.py` ends with “Everything is translated.”
6. **Guide:** if [guide.md](guide.md), the README, `CONTRIBUTING.md` or the bug form say something else now, change that sentence.
7. **Commit**, one for each point, message as in [CONTRIBUTING.md](../CONTRIBUTING.md). Players read the titles of `fix` and `perf` in the list of changes, so write them for players: “read 1.234 as an amount”, not “fix setStash”. All of this is `fix`, `perf`, `docs`, `refactor` or `test`. `feat` only if something really new comes in, which only 11 could need.
8. **Table:** the state of the point at the end of this file.

After every group: all tests (`python3 -X utf8 -m unittest discover tests`), once with and once without a network, then push. `check/numbers.py` against your own baseline after the groups A, B and C and at the end. Read the whole diff of the group once more with fresh eyes before you push it.

**Work economically.** The player has a small subscription, and it is shared with everything else they do. No subagents, no long reports, no checks of parts that no point touches. During a point only run the tests of its part. Read the part of a file you need, `server.py` has 8,000 lines.

## Rules

- **Only the branch `remaining-points`.** No push to `main`, no merge, no tag, no release, no change of issues, no force push.
- **The repository is public.** Nothing about this server, its paths, its network or the account goes into commits or files.
- If a push is refused by a safety check, do not look for another way to push. Go on with the points. At the end write all commits into a file with `git bundle create ~/remaining-points.bundle v1.19.0..remaining-points` and tell the player in your last message.
- If you come across a mistake that somebody could use to harm players, do not put it into the repository, not as a fix or a test either. Write it to `.work/private.md` and only say in your last message that there is something in it.
- **No requests to an AI from the app.** Nothing here needs one, the tests have stand-ins. No API keys, no provider.
- Leave `VERSION`, `CHANGELOG.md`, `docs/changes` and the pictures of the README alone (20 names the two files that may go).
- No code, texts or data of other projects, and no downloaded game data in the repository. Load pages of poe2db.tw once and keep them in `.work/`, no loops over the website. If a website refuses programs, leave it alone.
- Only the demo character, the example of the tour and characters you make up. Work on copies, never change `tests/demo` in place.
- Files of players from every earlier version must still work. Nothing they have stored may get lost.
- New files belong into `tests/` or `check/`, everything temporary into `.work/`. Both are set up in `.gitignore`, so `git add` never needs `-f`.

**Decided already,** do not change it and do not propose it again:

- The app calculates and never guesses. What it does not know stays empty or gets a mark. Knowledge about the game (levels, amounts, rewards, rules) is only changed if the loaded data of poe2db.tw or Path of Building 2 say so, and the commit names the source.
- No prices, and the AI does not estimate market values. The chances of crafting are estimates of the community from Early Access, and wherever they are shown, the note about it is visible.
- The sentence about Grinding Gear Games is never changed or translated. No automatic pictures of the screen, no key presses, nothing of the chat leaves the PC, not even to the AI.
- Following the game log is off at first. Path of Building 2 is optional, its parts are hidden while it is off, and its numbers are marked as calculations with a list of what is not included.
- Every tab is loaded in advance. No tab may start loading only when it is opened.
- First the answer, the rest on a click. Little text in the settings, explanations in the tooltip. Nothing just added below.
- An update is only installed after a click. Stop only processes the app has started itself.
- A belt gives one or two charm slots. Life regeneration counts by the share it fills up. The message after a level-up waits 40 seconds.
- Not wanted: a price check, an editor for loot filters, act guides, a timer for speed runs, another programming language.

**Not part of this task:** the open issues on GitHub (5, 6, 23, 24, 25), and what can only be seen in the game: the trials, Olroth, mixed pairs of one-handed weapons, the timer after quitting inside a map, gloves with Way of the Stonefist.

**The machine** has 2 cores and little free memory, no root, no npm. One heavy thing at a time: a browser, Path of Building 2, the complete tests. Other programs and other Claude sessions run here: stop only processes you started yourself, by their number, never by name.

## Tools

| | |
|---|---|
| `bash check/pob_linux.sh .work/pob` | Path of Building 2, 0.28.1, as a folder the app accepts, about a minute and 1.5 GB |
| `python3 -X utf8 check/numbers.py "$PWD/.work/pob" .work/base.json` | All damage numbers of the demo character. **Run it before the first change**, that is your baseline. Afterwards with `.work/base.json` as the third argument: it prints what is different. The first run loads the game data |
| `check/windows.json` | The same 9,134 numbers from 0.28.1 on Windows, equal in 1.18.0 and 1.19.0. If your baseline differs, find out why before you go on. Other game data of poe2db.tw can be a reason, for the supports |
| Tests with the real Path of Building 2 | `mkdir -p .work/appdata; ln -sfn "$PWD/.work/pob" ".work/appdata/Path of Building Community (PoE2)"; APPDATA="$PWD/.work/appdata" ARMORY_POB=1 python3 -X utf8 -m unittest tests.test_pob_calc` |
| `tests/compare/compare.py --base v1.19.0 --work .work/compare` | What a player would notice of your changes, see [tests/README.md](../tests/README.md). Once at the end is enough |

`tests.test_deaths` and `tests.test_tree_image` need numpy and Pillow. Use a virtual environment in `.work/venv`, also for Playwright.

## The points

The names in brackets say where to look. The player knows the numbers 1 to 20, so keep all numbers in the table.

### A. The twenty that were seen in 1.19.0

- **1. Amounts in the stash** (`app.js`, `setStash`, the dialog and the fields of the list). “1.234” is stored as 1, and what is no number is dropped without a word. → Amounts are whole, so a point, a comma, an apostrophe or a space before exactly three digits separates thousands. Everything else that is not a whole number changes nothing, and a message says what was not understood.
- **2. “Stage 3” of the ascendancy** (`server.py`, `endgame_checks`) also stands there if the first or the second trial is what is missing. → Name the next one: below 2 points the first, below 4 the second, below 6 the third, with the texts of the trials in the Campaign tab, from one place in the code. When the check is fulfilled stays as it is.
- **3. No gear recorded** (`endgame_checks`): the checks say “135% missing”. → As long as no item is recorded, resistances, movement speed and the like say that the app knows no gear yet and how to record it. Level and ascendancy are still checked.
- **4. Another character in the game while the AI answers** (`server.py`, `switch_profile`, `not_while_the_ai_is_working`). The change that the game log reports is dropped until the next level-up or death. → Remember the last one reported and make it as soon as the last answer is stored. Until then the page says that it waits. What is copied in between belongs to the new character and waits as well, so that it never replaces gear of the old one. A click on another character still gets today's message.
- **5. Esc in the search builder** closes the whole overlay while suggestions are open. → The first Esc closes the suggestions, the next one the overlay. The same for every other list that opens in the page.
- **6. Currencies of market offers** (`poeitem.py`, `MARKET_CURRENCY`): ten have a name, all others show their short form. → Take the names out of a list the app loads anyway, or out of the official list of the trade site with one more request, kept like the other game data. Add nothing from memory. A short form nobody knows stays as it is, with a hint in the tooltip. No conversion, no value.
- **7. An open Archive tab** does not follow. → A new entry appears while the tab is open. What is unfolded, the place on the page and the focus stay.
- **8. The list of the stash** is sorted by the English names (`app.js`, about line 693). → By the names that are shown, with the rules of that language (`Intl.Collator`). Look for other lists with the same mistake.
- **9. Two texts.** “1 items” in the small window (`tracker.html`): singular and plural in every language, and look for others like it. The German file says “Skilltree” once, everywhere else “Passivbaum”.
- **10. Code nobody uses:** `gamedata.py:_b`, `tree_image.py:is_gold`, `tree_log.py:Follower.gone`, `tree.js:isAllocated`, `tools/build_frames.py:slab`. → Look for uses once more, then remove them.
- **11. Worn items without a place:** a third ring, the second of two Prospero's Coins, the limbs of “Transcendent” (`pob_code.py`, `SLOTS`, `build_file.py`). → First find out in the data of Path of Building 2 what opens such a place. If that is clear and the change stays small, the app gets it: it is only shown while the thing that opens it is worn or allocated, and it counts in totals, comparisons, import and calculation. Otherwise nothing disappears silently: the preview of the import names these items as “not taken over, the app has no place for them”. Guides read by an earlier version still say “Weapon3” for the weapon of a third set: read them as what they mean.
- **12. A link that cannot be opened** (`pob_code.py`, about line 66) shows English text of Python. → One plain sentence each for no network, no answer in time, refused, and an answer nobody expected. The technical text goes into the log.
- **13. “Recommended ✓”** (`skills.js`, `server.py` where `recommended` is filled) only for exactly the tier you have. → A higher tier of the same support counts as there. A lower one shows which tier you have.
- **14. The guide** does not say that the craft adviser leaves out Vaal Infusers, the Orb of Extraction, the Mirror of Kalandra and Hinekora's Lock, and does not name Intricate Sigils as a source of a charm slot. → Look in the code whether that is still so, then add it, in the sentences that are there already.
- **15. “… reports error 400: ”** with nothing behind it (`ai.py`, about line 373). → Without a text of the server say in words what the number means (400, 401, 403, 404, 408, 413, 429, 5xx), for all others that it gave no reason.
- **16. The German knowledge file** (`templates/knowledge.de.md`, line 3) speaks of “dem bisherigen Profil”, also for the first character. → A sentence that is right for everybody. Look at the English one too. Files players already have stay untouched.
- **17. A taskbar at the top** (`overlay/main.js`, `targetArea`): the window of the overlay jumps back to the middle if it was moved over the taskbar. → A place on a screen that is there is kept, as long as the bar to move the window can be reached. Test the function by itself with node, for a taskbar on each side and two screens. The rest is tried on Windows.
- **18. The scroll bar** moves what stands on the right by 10 pixels when a part of the page opens. → `scrollbar-gutter: stable` where the page scrolls. No empty strip in the overlay and in dialogs.
- **19. Crimson Copper, Crimson Leather, Crimson Silver** (`crafts.py`, `UPGRADES`, and `ICON_ALT` in `app.js`) are in no official list. → Look for them in the loaded pages of poe2db.tw and in the data of Path of Building 2. If one of them knows them, say so in the commit and leave them. If neither does, take them out everywhere, together with their pictures. An amount somebody has stored under these names stays visible in the stash.
- **20. Two pictures nobody shows:** `docs/images/advisor.webp` and `endgame.webp`. → Remove them if no file of the repository and no text of a release on GitHub names them.

### B. Items, comparison, crafting

- **21. A magic flask for an empty slot** is only “Mostly better” because of its “New: …” lines (`item_summary.py`, `poeitem.py`). → If the slot is empty and nothing gets worse, it is better.
- **22. “…% reduced Attribute Requirements”** stands under More although “Requires” already has it. → Only once.
- **23. “More stats”** (`loot.js`, and where `label` is made) writes x for every number, also for one that belongs to the text (“… against Enemies further than xm”), and some lines stay English. → Only the values that change are left open. The lines in the language of the game, as everywhere else.
- **24. A sign too many:** a German quiver shows “+14% Chance …”, the game writes no plus. → The sign as the text of the game in that language has it. Look through all languages for others with a program, not by hand.
- **25. Two things with one name:** in Portuguese two amulets differ only in their implicit, and the app always takes the first. → Decide by the implicit, in every language and for every class. If that does not decide it either, say so.
- **26. An empty list of modifiers** from GitHub is not noticed. → Empty or much shorter than the stored one is a failed download: keep the last one, with the usual message that the last loaded data are used.
- **27. The Raven-Touched Shard** is missing among the runes for helmets. → Find out why and look for others with the same reason.
- **28. The Omen of Whittling** is also offered if a desecrated modifier has the lowest level. The text of the item does not tell how the game decides then. → Without a source: still offer it, and say in this case that it is not known whether the desecrated one counts.
- **29. One name for two modifiers** on 14 pages, so “Your items with changed mods” can name the wrong one (*). → Tell them apart by group, level and values.
- **30. A rune in the crafting list** shows what it does elsewhere (“+14%”), also on an item that increases its effect. The number next to it is right. → The value for this item.
- **31. Quest rewards** (`gamedata.py`, the text in the settings). The settings say they are compared with poe2db.tw, but only one list of the page is, not the Goddess of Justice, the Boons of the Grand Expedition and the ascensions. → Compare them too if the page that is loaded has them. Otherwise the settings only name what is compared.

### C. Damage, skills, passive tree

- **32. Path of Building 2 replaced during a calculation** (`pob_calc.py`, `_calculate`): numbers can be half from the new one until something changes. → Look at the version before and after. If it is another one, drop the numbers and calculate again.
- **33. Runeseeker's Call and Mahuxotl's Machination** give more than the bar in “What to look for” says. → Calculate what is missing if Path of Building 2 can do it. Otherwise the bar says “at least”. Look for other uniques with the same reason.
- **34. Names of parts of a skill** (“Fissure”) come from Path of Building 2 and stay English. → Translate those the loaded game data know, leave the rest.
- **35. An entry without a value** in the data of the last reading, only possible by hand, stops every page. → Leave it out and write it into the log.
- **36. Gems in other languages** (`game_language.py`, `_pair`): 29 of 486 sections cannot be matched with the English page, because of a sign (10), a number (14) or the number of lines (5). → Match what is clear in spite of that. A line that could belong to two stays English. Not one wrong pair: check all of them with a program against the values.
- **37. Skills from an export code** have no tags. → Take them out of the data of the gem.
- **38. A corrupted gem in another language** with a single “+1” counts as one with a bonus of the gear. → Decide by the line that says it is corrupted. What cannot be told apart is said.
- **39. Gems recorded by an earlier version** keep their old lines until they are copied again. → If the text of the gem is stored, read it again once. Otherwise leave it.
- **40. The free first passive of an ascendancy**, such as Sanguimancy, is suggested if your tree lacks it (`tree.py`, `next_nodes`, `isFree`). → What costs nothing is never a suggestion for a point. The tree draws it as allocated as soon as the ascendancy is chosen, if the data say that it is given.
- **41. The rows on the right of the tree** only show the first line of a value. → All of it, from the second line on in the tooltip if there is no room.
- **42. The question to the AI** has the small passives of both weapon sets as one sum. → One sum for what both sets share and one for each set.
- **43. “The game log has no passive points of this character.”** also stands there if it has some without a connection (`server.py`, about line 1199). → Say what it is in this case.
- **44. Damaged files of the tree and no network:** every tab says so and nothing else, while the app works without these files. → Treat damaged like missing. Only what needs the tree says so.
- **45. The pictures of the tree** are never kept by the browser because of two headers. → Let it keep them, with an address that changes when the picture does.

### D. Stash, search, campaign, endgame, What killed me?

- **46. Five digits** do not fit into the field of the list in the modern design. → They do, in both.
- **47. “Lesser Charging Rune”** stays English in every language, because one list does not have it. The pages of the item types on poe2db.tw do. → Fill gaps of the one list from the other. Look for more.
- **48. Six names differ** between the trade site and poe2db.tw (Spanish, Japanese, Thai). Which one the game shows can only be seen there. → Both are understood when an item is read. What is shown stays.
- **49. 31 quests of the endgame** are missing in “All quests” (`quests.py`), three are there. → All that have a name and a reward, in a group of their own behind the acts, folded at first. The counter of the campaign does not count them.
- **50. A pasted search string** that is read into clicks can find fewer items than before (29 of 3,000 random pieces in ten languages): a piece that also stands in the name of an item or a class, one that only stands in the second line of a modifier, or a number that is the first of “6 to 9”. → What is not clear stays text. Test it with random pieces: the string that comes out always finds the same items as the one that went in.
- **51. “At least 1”** of a modifier that never reaches 1 finds every value. → Say what the highest value is and leave the number out.
- **52. Skills of unique items** are not in the data, so “Spirits of Solerai” also finds “Spirits of Ngamahu”. → If a name cannot be told apart, the builder says what else the string finds.
- **53. Your own searches:** Enter does nothing in the fields, saving one that another window has deleted says “Unknown action.”, and a name is cut at 80 characters without a word. → Enter saves, the deleted one is stored as a new one, and the field takes no more than fits.
- **54. What killed me?** (`death_image.py`). With another brightness of the game 13 of 100 windows are said to be covered, a bar of less than a pixel was read as 9%, and of pictures shrunk to about 250 pixels 2 of 400 are wrong. → Better only if a large set of made-up pictures shows no new mistake at the usual brightness. A bar that cannot be read says so and gives no number.
- **55. A higher maximum** of a resistance is not counted in the checks for maps. → The goal stays 75%. If your maximum is higher, the check names it, with both sets of weapons, and does not call what is above 75% too much.
- **56. The Endgame tab** is drawn anew every 10 seconds, so the keyboard loses its place (*). → Only change what is different.

### E. AI

- **57. A model with less context** than the chosen one gets every question refused (`ai.py`, `limit_chars`). → Shorten for the smaller of the two, and say so as today. If even the shortest question does not fit, say that before it is sent.
- **58. A typed key that is not saved** is lost when another field changes (`ai.js`). → It stays in its field until it is saved or the page is closed. It is never stored, logged or sent anywhere before that.
- **59. Plurals of names** stay English in answers (“3 Exalted Orbs”). → Know the plural of every name the app translates. No other word may be caught by it.
- **60. The rules under “What the AI knows about you”** name “Exalted”, “Whetstone” and “Armourer's Scrap” in English also if your game is in another language (*). → The whole names, translated like all others.
- **61. The Advisor and the Archive tab** say nothing if they cannot be loaded (`loadAdvisor`, `loadArchive`). → The same message as in the other tabs, with a way to try again.
- **62. Times of another year** stand there without the year, and a date without a time looks as if something is missing (`language.js`, `shortTime`). → With the year if it is not this one. Without a time there is no empty space.

### F. Interface

- **63. “More” in the Loot tab** jumps by about 30 pixels in a window of 560 when it is clicked. → The rule the Character and Skills tabs have for it (`style.css`, `#char-extra, #skills-extra`).
- **64. The focus is lost** after a tick in the campaign, the goals and the endgame, after “✓”, “Undo” and the switch of the view in the tree, after choosing a design or a colour, after the switch for Path of Building 2, “Check now”, “Check game data” and “Turn on Gem mode”. → It stays on the button, or on the one that takes its place. One way for all, there is one since 1.19.0.
- **65. Names for screen readers** are missing for the goals, “×” and some fields. Chosen languages, designs and colours are only marked by their colour. → Names for all controls, found with a program, and `aria-pressed` together with a mark that can be seen without colours.
- **66. Below 420 pixels:** words are broken in the middle in the crafting list, long choices are cut off by a few pixels in Russian, Turkish, Thai and Japanese, and tables in an answer are scrolled sideways. → Nothing is cut off. Tables may scroll inside their own frame.
- **67. Names of keys** such as “Space” or “Up” stay English. → As they stand on the keyboards of that language. What is stored stays the same.
- **68. Uneven translations:** French, Spanish, Portuguese and Chinese have two words for “app”, 14 Japanese texts have a half-width colon and 449 the wide one, and two lines of `_same_as_game` say the same as the normal translation (`pt.json` “Damage over time”, `th.json` “Import your character there first …”). → The word used more often, the wide colon, without the two lines.
- **69. The palette button of the overlay** opens the settings without reading “Start with Windows” anew (`overlay.js`), so after a change in the tray it shows the old state. → Read it.
- **70. “Check game data”** names modifiers in English, whatever the language of your game is (*). → In the language of the game.
- **71. The settings file of the game is not found:** the slots stay English until you copy the first item. → Until then use the language of the app, if the game has it. That is only for what is shown, nothing is stored in it.
- **72. The example character** has a second ring with a modifier that needs a higher item level than the ring has. → Raise the item level, nothing else, in the example of the tour and in `tests/demo` if it is there too. Here `tests/demo` may be changed. The numbers must stay the same.

### G. Start, files, documents

- **73. “Start with Windows”** (`server.py`, `set_autostart`) still shows on after the folder of the app was moved, and the shortcut leads nowhere. In the root of a drive it gets a broken folder. → If the shortcut is there and its target is not, write it anew for this folder at the next start. If it leads to another Armory that exists, leave it, and the switch shows off. Test what the shortcut would contain. The rest is tried on Windows.
- **74. A character folder copied into the folder of the app** by hand is not in the list (`characters.py`). → The list of characters shows it as found, with a button that adds it. Never by itself: it can be a copy somebody made to be safe, and then items could go to the wrong one. Deleted ones stay away.
- **75. Wrong options at the start:** `--folder` with a name that does not exist starts with another character and says nothing, `--port 0`, `65536` and `-1` end with an error of Python. → One plain sentence, for the folder with the names there are, and the program ends.
- **76. Pictures.** One that could not be loaded stays a symbol until its tab is drawn again. Every skill also loads a second, square picture that no page shows. → Try it again in its place when the source answers again, without a loop. Do not load what nobody shows, after a look at the tour, the overlay and the small windows.
- **77. A game that is not in English:** the first answers after a start take 2 to 3 seconds. → Do this work while the app loads, before the first click. Not more memory than today.
- **78. Technical messages:** a missing network and a damaged picture in the tree, a file that is no picture, a huge picture, the whole path of a file in messages of Windows, “Failed to fetch” if the app is gone. → Plain sentences as in 12, the technical text goes into the log. A search through all `except` that hand on the text of an error belongs to it.
- **79. A character deleted while the disk is full** is in the recycle bin and gone from the list, but the page says “No space left on device”. → Say what has happened and what has not. After a start the list is right.
- **80. The self-test and its text for a bug report:** names of folders with typographic quotation marks are not shortened completely, messages without certain words (“Card on top of the game: …”) are not remembered, and Duelist and Shadow are missing in the list of classes. → All three.
- **81. Two apps with the same characters** at once give an error message now and then (*). → The second start opens the first since 1.19.0. Look whether there is still a way to it. If there is, a plain sentence.
- **82. The form for a bug report** asks for the text of the window or `_app\armory.log` if the app does not start. This is in 1.19.0 already, nothing to do.
- **83. `CONTRIBUTING.md`** leaves five files out of its table and many scopes that are used. → Add both. The sentence about versions stays.

### H. Updates

Do these last. All of them are rare, and an update that works today must never get worse. For each one: only if the change is small, and if a simulation that stops at every step of an update shows more good ends than before and not one new bad one. Otherwise change nothing and write into the table what would be needed.

- **84. The first start after an update ends early for another reason** (no free port, `--help`), and 90 seconds later the next start goes back to the old version although the new one is fine. → Only an end that shows a broken version counts.
- **85. A file with the state of the update stays in use** for more than three seconds: a mixture of both versions can run at one start. → Rather start the old one completely than a mixture.
- **86. The same version unpacked by hand** over one that has crashed at its first start goes back to the old one once. → A complete, correct set of files counts as good.
- **87. A second start in the half second** in which an update restarts the app takes back a good update, and one in the moment in which the new version answers but has not noted it yet could be taken for a crash. → The second start waits for the first or opens it.
- **88. Files left behind** if the PC goes off while one is being written, and the one that 1.13.0 to 1.16.0 leave. → Remove at the start what the app surely wrote itself, by its exact name. Nothing else, and never in a character folder.
- **89. An update from 1.12.1 or older** that was switched off in the middle leaves a mixture (66 of 119 tries). → The old version cannot be changed any more. If the new one can notice it at its start and put it right, do that. Otherwise one sentence in the guide about how to repair it by unpacking the new version over it.

**Left as it is, on purpose:** the first 82 pictures of a page take 4.0 instead of 3.2 seconds, so that the clicks do not wait for them. Old versions with a wrong number stay what they are.

**At the end:** everything of the table that is still open once more. All tests with and without a network, the tests with the real Path of Building 2, `numbers.py`, the languages, `compare.py --base v1.19.0`: only what the points should change. Then push.

## Last message to the player

In German, short: what is fixed, what was gone already, what is not fixed and why, what has to be tried on Windows or in the game and how, what you decided differently than written here. Say plainly what you did not check.

## Progress

Keep this table up to date and push it with every group. State: open, done, gone, or not done with the reason. Under “Windows” stands what cannot be tried here.

| Point | State | Commit | Notes, Windows |
|---|---|---|---|
| Baseline | done |  | 9,134 numbers, 0 different from `check/windows.json`. 1,590 tests, 17 skipped |
| **A** | | | |
| 1. Amounts in the stash | done | `2a3fb53` | An empty field or a negative number changes nothing |
| 2. “Stage 3” of the ascendancy | done | `fbe20cb` |  |
| 3. No gear recorded | done | `5a9a176` |  |
| 4. Another character in the game while the AI answers | done | `ff7040c` | Windows: start a question to the AI, change the character in the game, copy an item. After the answer the app changes and the item is with the new character |
| 5. Esc in the search builder | done | `882e97b` | Windows: Esc in the overlay with open suggestions closes only these |
| 6. Currencies of market offers | done | `ffacc76` | Names from the list of Exiled Exchange 2, 34 of 658 short forms are not in it and stay as they are |
| 7. An open Archive tab | done | `a5f4e4b` |  |
| 8. The list of the stash | done | `8f8683a` |  |
| 9. Two texts | done | `59e1d1a` | Lines already stored in a history keep their “(s)” |
| 10. Code nobody uses | done | `bb8f8a4` |  |
| 11. Worn items without a place | done | `ad619be` | The third ring has a slot. Coins and limbs are named in the import, they have none |
| 12. A link that cannot be opened | done | `2c06458` |  |
| 13. “Recommended ✓” | done | `1a36163` | `numbers.py`: a support that is there in a higher tier is not tried any more (4 values) |
| 14. The guide | done | `934165a` |  |
| 15. “… reports error 400: ” | done | `e10e066` |  |
| 16. The German knowledge file | done | `9246551` |  |
| 17. A taskbar at the top | done | `60a586c` | Windows: taskbar at the top, move the overlay to the top edge and to a second screen, F2 twice |
| 18. The scroll bar | done | `a99c43f` |  |
| 19. Crimson Copper, Crimson Leather, Crimson Silver | done | `6579f6c` | In neither of the two sources |
| 20. Two pictures nobody shows | done | `f113bae` | None of 31 releases names them |
| **B** | | | |
| 21. A magic flask for an empty slot | done | `dabbda9` | Also for gear in an empty slot. A flask or charm that brings a new drawback stays “Mostly better” |
| 22. “…% reduced Attribute Requirements” | done | `453f520` |  |
| 23. “More stats” | done | `835d0e7` | Checked with the list of the trade site and poe2db.tw: no number with a range is taken for a fixed one |
| 24. A sign too many | done | `d6631d7` | The German plus could not be reproduced, poe2db.tw has it in the German text as well. French and Russian were wrong. Only the page of the quivers was compared in all languages |
| 25. Two things with one name | done | `bbfd102` | Implicit, then armour or damage, then Runic Ward for runeforged bases: 272 of 272 cases in nine languages. Some support gems and two Korean runes cannot be told apart, a message says so |
| 26. An empty list of modifiers | done | `2ee1d59` | The list of names as well |
| 27. The Raven-Touched Shard | done | `d706a6a` | poe2db.tw has a list of its own for it. The only one that was missing, compared with Path of Building 2. All pages are loaded once more after the update |
| 28. The Omen of Whittling | done | `fcce089` | No source says it, so the remark stands there |
| 29. One name for two modifiers | done | `f93dbd0` | The text decides. Name and text together are unique on all pages |
| 30. A rune in the crafting list | done | `cf99e12` | Numbers like “per 10 maximum Runic Ward” do not grow, now also in the calculation |
| 31. Quest rewards | done | `75d1371` | The Goddess of Justice, three Boons and every choice are compared. Points, ascensions, the charm slot and the Reforging Bench are not in the list, the settings say so |
| **C** | | | |
| 32. Path of Building 2 replaced during a calculation | done | `56c90e7` | All numbers of the character are calculated again. Not tried with the real updater |
| 33. Runeseeker's Call and Mahuxotl's Machination | done | `2fef916` | “At least” only stands there if a unique has more sockets than a rare item or counts as another type |
| 34. Names of parts of a skill | done | `09218ae` | Only with the page of the skill, it is loaded for every skill you have |
| 35. An entry without a value | done | `850e5de` | For every value of `character.json`, not only the last reading |
| 36. Gems in other languages | done | `f0b397c` | Checked with 8 skills, not with all. Pages already loaded are read once more |
| 37. Skills from an export code | done | `a95f51c` | From the page of the skill, loaded once more for this |
| 38. A corrupted gem in another language | done | `e953e46` | The word in the line decides, then your gear. Otherwise the app counts it for the corruption and says so. Wanted: the text of a corrupted gem with a single +1 in another language |
| 39. Gems recorded by an earlier version | done | `2eb39ab` | At the start and when you change the character |
| 40. The free first passive of an ascendancy | done | `2483b80` | Nothing is written into the tree. Path of Building 2 gets the passive as well |
| 41. The rows on the right of the tree | done | `66856ea` | Up to three lines in the row. Also the next point of the Campaign tab and the message after a level-up |
| 42. The question to the AI | done | `e0e9d6f` | Also for the attributes |
| 43. “The game log has no passive points of this character.” | done | `01376c3` |  |
| 44. Damaged files of the tree and no network | done | `16499a6` |  |
| 45. The pictures of the tree | done | `62b568c` |  |
| **D** | | | |
| 46. Five digits | done | `3107093` | The arrows of the number field were the reason, they are gone since point 1. The padding is smaller now, six digits fit in both designs |
| 47. “Lesser Charging Rune” | done | `fbd1451` | Five more pages of poe2db.tw are loaded once with every new dictionary. 26 items and 172 skills were missing in every language. 43 bases that are not in the game yet and 138 skills have no source and stay English |
| 48. Six names differ | done | `c52983b` | A second name is only understood when reading, what is shown stays. Also twelve unique items that were missing. Not tried by copying an item in the running app, only by script with the real pages |
| 49. 31 quests of the endgame | done | `d13e837` | 18 of them have a reward and stand under the endgame, folded. Those without a reward are left out. Also 5d2cd9f: poe2db.tw has changed its quest page, so 1.19.0 shows wrong acts at the moment |
| 50. A pasted search string | done | `f04b56c` | Strict: “ring” or “rare” alone stay text, modifiers have the words as well. 0 of 2,998 random pieces are different, before 20 of 599 |
| 51. “At least 1” | done | `fd899c4` | Also for modifiers that are always negative |
| 52. Skills of unique items | done | `b345b7a` | “Spirits of Ngamahu” is the line on the item, the skill has another name. Six such names stand in the code for English. Only one pair really has the same name (Chinese) |
| 53. Your own searches | done | `a7119a8` |  |
| 54. What killed me? | done | `afdf55a` | Only made-up windows. With another brightness 1 of 1,000 was wrong instead of 129, and that one is read as well now. No change at the usual brightness. Pictures shrunk to about 250 pixels: a quarter is refused as before, about 1 of 300 says that a bar cannot be read. To try: a real picture with another brightness |
| 55. A higher maximum | done | `27c575a` | The other weapon sets are named, but do not count for “passed” |
| 56. The Endgame tab | done | `83d2fe7` |  |
| **E** | | | |
| 57. A model with less context | done | `38b94bb` | The app asks the model before every question (Ollama, LM Studio, llama.cpp and servers whose list of models says it). With less than 9,000 tokens a third is for the answer. 8,192 tokens work, with 4,096 it says so before sending. Only tried with a stand-in, not with a real LM Studio, llama.cpp or Ollama. |
| 58. A typed key that is not saved | done | `6c297dd` | Also the name of an Ollama model to download. Only in the memory of the page, for every provider on its own. Saving a key needs Windows, so that the field is empty afterwards is only tested with the page. |
| 59. Plurals of names | done | `58b6ca6` | For names of more than one word, 2,998 of them, checked against all modifiers and the own texts. No source has the plural of the other languages, so the normal name stands there: “3 Erhabene Sphäre”. |
| 60. The rules under “What the AI knows about you” | done | `b39ad90` | Was not gone. The names were not translated there at all, whole or not. Now also in the patch notes. |
| 61. The Advisor and the Archive tab | done | `0fdd1fc` | The button to try again is in Skills, Campaign and Endgame as well. A closed app is named instead of “Failed to fetch”. |
| 62. Times of another year | done | `3dbe8b9` | Also the date of a picture that was read, from now on. Without any date “30 Nov” stood there, now nothing. |
| **F** | | | |
| 63. “More” in the Loot tab | done | `f561941` | The buttons under “More” have a row of their own at every width |
| 64. The focus is lost | done | `032a642` | 16 of 24 controls lost the focus, now none. Also stash tabs, search strings and every button that waits for an answer |
| 65. Names for screen readers | done | `af0a319` | Also which tab, view or weapon set is chosen, and what an “×” deletes |
| 66. Below 420 pixels | done | `846febd` | From 480 pixels down. Tables in answers and the table of the maps still scroll in their own frame. Left: the entry “New character” in German is 6 px wider than the closed list, one AI provider in Japanese 4 px |
| 67. Names of keys | done | `aa7661e` | Also the menu next to the clock, the tour and the messages. To try on Windows: the menu next to the clock |
| 68. Uneven translations | done | `b644019` | 26 Japanese texts instead of 14. A test keeps one word for the app |
| 69. The palette button of the overlay | done | `8c70a88` | The palette button is already hidden in the overlay in 1.19.0. Other ways into the settings had the same gap. To try on Windows: in the real overlay |
| 70. “Check game data” | done | `4b7071f`, `e4bb7e7` | Was not gone. The names of the modifiers come from two pages of poe2db.tw per type of item, loaded once. A name that is not known is left out in the list of changes |
| 71. The settings file of the game is not found | done | `0e11421` | For all words that differ, not only the slots. Whoever has loot already has told the app the language |
| 72. The example character | done | `e96e4b2` | Item level 24 instead of 20 (poe2db.tw). All 106 modifiers of both examples checked, the numbers stay the same. Found on the way: `e75aa14`, an answer of Path of Building 2 from before it was switched off could be kept |
| **G** | | | |
| 73. “Start with Windows” | done | `eebcf79` | Also a base in the root of a drive (“D:\”), and a Python that is gone. A shortcut of another Armory on this PC is left alone and the switch shows off. Checked with made-up shortcuts and a stand-in for PowerShell. **Windows:** move the folder, start the app, look at the shortcut in the autostart folder, also in the root of a drive |
| 74. A character folder copied into the folder of the app | done | `1d65eaf` | “Found in the app folder (n) …” at the end of the list of characters, with a button. Nothing is taken over without a click, and the app stays with its character |
| 75. Wrong options at the start | done | `ea9acec` | Also `--base` that does not exist, unknown options and `--port abc`. The bare name of a folder works now. **Windows:** the message window appears through what 1.19.0 has already, not tried |
| 76. Pictures | done | `eec9e2c` | The picture that was loaded although it is never shown is the one of the gem from the wiki. After a failure one picture is tried after 30 s, 1, 2, 5, 15, 30 and 60 minutes. Also the portrait and the symbol of weapon skills |
| 77. A game that is not in English | done | `5f83bdd` | The cause: the page asks for nine things at once, and each question read the texts of the game on its own. First answers with six questions at a time in French 1.1 instead of 1.9 s (Thai 1.05 instead of 1.8, English 0.75), memory at most 111 instead of 128 MB |
| 78. Technical messages | done | `1043363`, `966d034` | One file (`trouble.py`) for all of them: no connection, no answer in time, refused, unexpected, disk full, file in use, gone or not readable, a mistake of the app. Also three windows that did not open and said nothing when the app was gone. A damaged picture of the tree is named with its folder, the app does not replace it by itself |
| 79. A character deleted while the disk is full | done | `7a937d4` | The list was right after a start already. If it is the active character and the disk is full, nothing is deleted |
| 80. The self-test and its text for a bug report | done | `86b96df` | 60,000 made-up paths without a leak. Whatever is written while an error is being handled is remembered now, the same message only once. Marauder and Templar as well |
| 81. Two apps with the same characters | done | `76b5b23` | Not gone: another `--port`, or two starts at the same moment. The app marks the folder as long as it runs (a file in the folder for temporary files). Two PCs with one shared folder are still not noticed. **Windows:** start twice quickly, and once with `--port 9000` |
| 82. The form for a bug report | gone | | in 1.19.0 already |
| 83. `CONTRIBUTING.md` | done | `2afb13c` | Also `trouble.py`, which is new. No other names for the scopes, only the ones in use |
| **H** | | | |
| 84. The first start after an update ends early for another reason | done | `a9f93be` | Simulation of 84 to 87 (stopped at each of 36 steps, then up to five starts of all sorts, 15,910 cases): 1,549 end better than in 1.19.0. 65 are different and not better, see 85. If the version that the update itself has started ends early, the old one still comes back at once |
| 85. A file with the state of the update stays in use | done | `57f7c68` | Waits up to 60 seconds more, only if the files are a mixture. If the file is in use for even longer, it is as before. The 65 cases: the old version is complete again, and then somebody unpacks a broken version over it by hand. It stays, as in 1.19.0 if no file is in use |
| 86. The same version unpacked by hand | done | `d6a636b` | If it crashes once more, the old version comes back |
| 87. A second start in the half second | done | `07a2f35` | Tried with two real starts: in 1.19.0 two Armories ran in one folder, now the second opens the first. **Windows:** start the app by hand while an update restarts it |
| 88. Files left behind | done | `b064b7e` | Only files older than ten minutes, and only in the folders of the app, plus the ones of the self-test and of the settings next to the characters |
| 89. An update from 1.12.1 or older | done | `12d2aee` | These versions follow the order of the new package, so the two files that can repair it come first there. Measured with the real 1.12.1, switched off after each of 190 files: before, 165 left a mixture or an app that does not start, now 188 go back completely and 2 run as 1.12.1. One of the two shows the new number until the next version. The sentence is in the guide for earlier packages |
| At the end | done | | 1,729 tests with and without a network, 18 skipped. 128 tests with the real Path of Building 2. 4 of 9,134 numbers different, see 13. All languages complete. Compared with 1.19.0 in English and German: only what the points change |
