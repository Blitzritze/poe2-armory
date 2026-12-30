# Task: fix the open points

The check of the whole app left a list of 76 points. 1 to 10 are in 1.18.0. **Fix 11 to 76**, one after the other, on the branch `open-points`, which starts at 1.18.0. This file and the folder `check/` are removed before anything is merged.

Nobody can answer questions while you work. The decisions are made below, so follow them. Where one turns out to be wrong or impossible, choose the careful way, write down why and go on. If you are stopped, a new session goes on from the table at the end.

## The same steps for every point

1. **Reproduce it** in 1.18.0. The descriptions come from an earlier check, so the code may look different by now. If the point is gone, write “gone” with the evidence and go on.
2. **Write the test** that fails, in `tests/`, next to the ones for the same part. Where a test wants the old behaviour and the decision below says otherwise, change that test and say so in the commit.
3. **Fix it** where the cause is, not where it shows. Look for the same mistake in other places. No change that the point does not need.
4. **Try it** as a player would: in the running app, with a browser if anything visible changes. Both designs, 380 to 1600 pixels, the overlay page (`?overlay=1`) from 900, English, German and one more language. Look at the pictures yourself.
5. **Texts:** every new or changed one in all ten files of `_app/static/languages`, with the words of the game, see [languages.md](languages.md). `cd _app && python3 -X utf8 tools/languages.py` ends with “Everything is translated.”
6. **Guide:** if [guide.md](guide.md), the README, `CONTRIBUTING.md` or the bug form say something else now, change that sentence.
7. **Commit**, one for each point, message as in [CONTRIBUTING.md](../CONTRIBUTING.md). Players read the titles of `feat`, `fix` and `perf` in the list of changes, so write them for players: “count the shield of set 2”, not “fix empty_other_hand”. `fix` for what was wrong, `feat` only for something really new.
8. **Table:** the state of the point at the end of this file.

After every group: all tests (`python3 -X utf8 -m unittest discover tests`), once with and once without a network, then `check/numbers.py` against your own baseline, then push. Read the whole diff of the group once more with fresh eyes before you push it.

**Work economically.** The player has a small subscription, and it is shared with everything else they do. No subagents, no long reports, no checks of parts that no point touches. During a point only run the tests of its part. Read the part of a file you need, `server.py` has 7,500 lines.

## Rules

- **Only the branch `open-points`.** No push to `main`, no merge, no tag, no release, no change of issues, no force push.
- **The repository is public.** Nothing about this server, its paths, its network or the account goes into commits or files. Never print the output of `claude auth status`.
- If a push is refused by a safety check, do not look for another way to push. Go on with the points. At the end write all commits into a file with `git bundle create ~/open-points.bundle v1.18.0..open-points` and tell the player in your last message.
- If you come across a mistake that somebody could use to harm players, do not put it into the repository, not as a fix or a test either. Write it to `.work/private.md` and only say in your last message that there is something in it.
- **AI requests only through `check/ask.py`.** It counts them and stops at 20. Do not work around it, do not raise it. No API keys, no other provider. Look at the question with `--dry` first, that costs nothing.
- Leave `VERSION`, `CHANGELOG.md`, `docs/changes` and the README pictures alone.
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

**The machine** has 2 cores and little free memory, no root, no npm. One heavy thing at a time: a browser, Path of Building 2, the complete tests. Other programs and other Claude sessions run here: stop only processes you started yourself, by their number, never by name.

## Tools

| | |
|---|---|
| `bash check/pob_linux.sh .work/pob` | Path of Building 2, 0.28.1, as a folder the app accepts, about a minute and 1.5 GB. If it does not work here, put `v0.27.0` behind it: that one has worked, but then `windows.json` does not fit |
| `python3 -X utf8 check/numbers.py "$PWD/.work/pob" .work/base.json` | All damage numbers of the demo character. **Run it before the first change**, that is your baseline. Afterwards with `.work/base.json` as the third argument: it prints what is different. The first run loads the game data |
| `check/windows.json` | The same numbers from 0.28.1 on Windows with 1.18.0. If your baseline differs, find out why before you go on. Other game data of poe2db.tw can be a reason, for the supports |
| `python3 -X utf8 check/ask.py 5.6 kept` | One real question to the AI, see the start of the file. Needs one run of `numbers.py` first |
| Tests with the real Path of Building 2 | `mkdir -p .work/appdata; ln -sfn "$PWD/.work/pob" ".work/appdata/Path of Building Community (PoE2)"; APPDATA="$PWD/.work/appdata" ARMORY_POB=1 python3 -X utf8 -m unittest tests.test_pob_calc` |
| `tests/compare/compare.py --base v1.18.0 --work .work/compare` | What a player would notice of your changes, see [tests/README.md](../tests/README.md). Once at the end is enough |

`tests.test_deaths` and `tests.test_tree_image` need numpy and Pillow. Use a virtual environment in `.work/venv`, also for Playwright.

## The points

The names in brackets say where to look. The numbers are the ones the player knows, so keep them in the table.

### A. Wrong numbers, wrong place, lost things

- **11. Level of a build out of its name** (`build_file.py`, `_LEVELS`). “50+ Million DPS Bow”, “10-15 Div Budget Warrior” and “5-10 Exalt Starter” count as a part from level 50, 10 and 5. → A number without the word “level” only counts if nothing or a separator follows, as in “31-40 - Guide” and “65+ - Guide”.
- **13. A shield both sets use** (`server.py`, `empty_other_hand`). If set 1 gets a two-handed weapon, the shield also disappears from set 2. → Set 2 keeps it, nothing goes to the archive while a set still wears it. The same the other way round, and for a quiver and a focus.
- **14. Importing a code can lower the level** (`pob-code.js`, and the server if it decides too). It happens if only the ascendancy is new. → The higher level stays, and the preview shows both.
- **19. “Equip” archives a weapon that set 2 still wears** (`server.py`, `keep`, `set_slot`). → Only what no set wears any more goes to the archive.
- **20. Overwrite gear** (`server.py`, `keep_copied`, `setup_slot`). A kept item that you put on and copy in this mode stays on the list of kept items. A ring that you wear, craft and copy again goes into the other ring slot. → Take it off the list, as “Equip” does. The same name, base and item level as a worn ring means this ring, as Keep mode already does it. If both rings fit, ask as today.
- **22. Way of the Stonefist** also changes the modifiers of gloves. Worn gloves have it in their text, copied ones do not, so every comparison of gloves is wrong. → As long as the passive is allocated, a note at gloves says why both cannot be compared, and there is no “better” or “worse” for them. The AI gets the same note.
- **23. An item copied while its language is still loading** (`server.py`, `take_foreign`) goes to the character that is active when it is ready. → It goes to the one that was active when it was copied, also if that one is no longer active.
- **25. An answer without a verdict** (`server.py`, `last_advice`) hides the older verdict of the item in the loot tab and in Kept, and the AI is told this sentence as its earlier verdict. → An answer without a verdict only counts if there is no verdict.
- **29. Clicks that get lost in crafting** (`craft.js`, `askCraft`). While Path of Building 2 is calculating, the open list is drawn again every second. → Only draw it if the answer is another one, and then keep the focus, the place and what is open.
- **32. A rune with two lines hides all numbers** (`pob_calc.py`, `item_problems`), for example “Increases and Reductions to Movement Speed also apply to Energy Shield Recharge Rate” next to other runes: Path of Building 2 itself loses the line. → Name the line under what is not counted and calculate the rest.
- **35. An empty first weapon set** (`pob_calc.py`, `_calculate`). A new weapon for it is compared with bare hands, while the Character tab shows the second set. → Compare with the set the page shows, and say which one it is.
- **36. Passives to give up** (`server.py`, `not_shown`). In a group a line that the numbers cannot show is only named if the whole group changes nothing, and 37 lines of the tree with a condition are not recognised (“Triggered Spells …”, “within 3 metres”). → Look at every passive of a group by itself, and recognise those lines.
- **40. Another tier of a support** (`server.py`, `record_gem`) copied without its skill stays next to the old one. → Replace the one of the same category, as the game does.
- **43. “What next?”** (`tree.py`, `next_nodes`) shows ascendancy passives you have no points for. → At first as many as you have free ascendancy points, then the tree, the other ascendancy passives last. A test wants the order of the guide: change it.
- **46. The editor of the tree** allows what the game does not: keystones and jewel sockets for one weapon set, and main points behind a point of one set. Path of Building 2 then drops everything behind it, and there are no numbers. → Refuse the click and say why. If a tree has such points already, name them and the reason instead of “does not know 5 of your passives”.
- **47. Many changes without closing the tree** (`tree_log.py`). Of 2,500 made-up games with several decisions in between 1,905 ended wrong, and only 988 of them said so. → Never wrong without a word. What the log does not settle is not taken over: the tree stays at the last sure state, and the app says that it needs a look, with the way to a screenshot. What is sure is still taken over by itself. Write a simulation in `check/` with at least 2,500 games: no wrong tree without a message, and the simple cases (one decision, then closed) all right as before.
- **48. An ascendancy out of the name of a build** (`tree.py`, `find_class`). “Witch (Blood Mage Comet)” gets the tree of a Blood Mage. → Only read the part before the parenthesis. If a character has no ascendancy yet but the name of the build has one of its class, the Passive Tree tab says that none is chosen, with a button that opens “Edit character”.
- **52. A guide that names the quest and not the boss** (`campaign.py`, `merge_quests`) makes a second entry: “Tribal Vengeance” next to “Ignagduk”, with the same 30 Spirit. → Also compare the field `quest` of the template. If `DOUBLE_IN_GUIDE` is not needed any more, take it out.
- **62. A full disk loses an answer of the AI**, although the request is used up. → Show the answer, and say that it could not be saved.

### B. Items, crafting, data, damage

- **21. Not compared:** the block chance of shields and the reload time of crossbows. → Compare both. A shorter reload time is better.
- **27. Modifiers the lists do not know** (`gamedata.py`, `crafts.py`): the otherworldly ones of an Altered Collarbone, those that Medved's Tending, Uhtred's Sidereus, Thrud's Might, Kolr's Hunt, Katla's Gloom and Vorana's Carnage open, 125 of the Grasping Mail, and the Trarthan Cannon (9 missing, 2 too many). → Read these parts too, the pages are loaded already. Raise the number of the reader so that players get them. The chances of the others get lower by that: check them against your own simulation.
- **28. Chances with a “?”** (`crafts.py`, `by_modifier`) have a range up to 10 points too wide. With u tiers nobody has estimated the most is (w + u·top) / (known + u·top). → Use it, after your own simulation says it is right. The note about the chances stays.
- **31. After a patch** (`gamedata.py`, `compare_data`) changed desecrated and corrupted modifiers and those of the Bloodvials are not named. → Name them like the others.
- **33. Runic Ward and Path of Building 2** (`pob_calc.py`). It is missing among the numbers, although the largest hits depend on it. → If the program calculates it, show it and compare it like Energy Shield. If not, name it under what is not included. It never counts twice.
- **34. After every new item** Path of Building 2 calculates about 3,900 numbers for the crafting help, around ten minutes with one core. → Less work with the same result: measure first where the time goes, then for example calculate what cannot differ only once, stop the work for items that are gone, begin with what is on the screen, and calculate only the set that is shown. Everything that is shown today is still shown, `numbers.py` stays the same. The goal is half the time or less. When memory is short, say so in plain words instead of “Gone: no answer within 10 seconds”.
- **37. The weights in “What to look for”** (`pob_calc.py`, `WORTH_CHARACTER`, `WORTH_SKILL`) have no source. → Change nothing in the order. One sentence in the guide and in the tooltip: the order is an estimate of the app, the numbers are not.
- **41. A line for the skill of a weapon** (`server.py`, `weapon_skill`) only exists for the first set and the first skill of an item. → For every set in use and every skill an item gives, each once.
- **42. Small mistakes of the Skills tab.** A skill that the guide has twice for the same level: the answer at the top, the line and the damage must use the same one, the last. Endless Blizzard, Dark Entries and Clever Construction are missing in the level that is shown: count them if the data say how. A gem without a picture has an empty circle: show the symbol other pictures get. No number and no reason (`server.py`, `pob_more`): the app reads whether there is a problem first and the result afterwards. Read the reason after the result.
- **50. 165 things that stack have no slot in the Stash tab** (`layout/stash.json`), and 95 are under “Other” in the list. → Do not invent a tab of the game. What has no slot stands completely, with picture, name and amount, in one part of its own below the tabs, and can be changed there as in a slot. In the list soul cores, idols and ancient augments get a group each. If a thing is new, the app must not need a new version to show it.
- **53. Blackjaw shows the picture of “Burning Heart”** (`campaign.py`, `QUEST_IMAGES`). The quest page of poe2db.tw names “The Flame Core”. → Use that one, after a look at the page.
- **56. Searches for modifiers of a Bloodvial.** “Curse Skills have … Skill Effect Duration” goes from reduced to increased: put the word into the string if a modifier has both signs. “Ambushing Hits inflict Corrupted Blood …” has two lines in some languages: only use one of them, also when a string is read.

### C. Questions to the AI

Look at every question with `--dry` before and after. It gets longer only by what is needed: local models have little room, and what is shortened has to be said, as today.

- **15. What the AI is not sure about in a build** (`server.py`, `setup_build`) is cut after 200 characters in the middle of a word, and only 8 are kept. → 400 characters, cut at a word with “…”, and 20 of them.
- **24. Words of the game** (`game_language.py`, `glossary`). In other languages the AI only gets 32 usual values and makes up the rest (“Präzisionswert”, the game says “Treffgenauigkeit”). → Add the words for every value, currency and item class that stands in this question, not the whole dictionary.
- **30. Crafting** (`server.py`, `OTHER_WORDS`). The page says that a modifier changes evading, deflecting, blocking, stun, projectiles, area or cost, the question does not. → The same facts in both, out of one place in the code.
- **38. Skills** (`server.py`, `skills_text`, `char_text`). The AI does not know your Spirit, what each skill reserves, and which supports exclude each other. → Add all three, out of what the app knows. What it does not know is called unknown.
- **45. The next points of the tree** (`tree.py`, `summary`). The AI only gets their names. → What each of them does in short, how many points are free, and a mark for what belongs to a later level. Translate names of passives in a question as names of skills are.
- **55. “Create with AI”** (`game_language.py`, `_matching`) finds 45 to 53 of 150 wished modifiers in Korean, Japanese and Chinese, and 137 to 143 in German: it looks for runs of four letters. → Runs of two or three characters for these languages, measured with the same kind of test, at least 120 of 150, and not many wrong ones. Also add the words for Corrupted, Mirrored and Unidentified in every language.
- **57. “Waystones without dangerous mods”** (`endgame.js`) asks for the same string for every build, also for “reflect”, which is no modifier in 1.0. → Make the wish out of the modifiers that are red for this build (`endgame.py`, `WAYSTONE_RULES`).
- **61. Your goals** are missing in “Check kept items”, the check of the skills and the search strings (`server.py`, `context`), although the guide says that they go along with every question. → Add them.
- **64. The list of models** is asked for with every page that loads (`loading.js`, `ai.js`). → Keep the last list and use it at once, renew it in the background at most once a day and with the button. Correct the sentence in the table of the README.
- **65. Six questions at once** take all connections of the browser, and the page waits. → At most three at a time, the others wait in line and say so. Closing the page or changing the character loses none that has been asked.
- **66. Patch notes** (`server.py`, `evaluate_patch`) are evaluated without your skills. → Add the names of your skills and supports. A name alone is enough.
- **67. The verdict as a fixed last line.** The app reads verdicts out of running text in eleven languages, with a lot of code that breaks easily. → Every question that asks for verdicts also asks for a block at the very end, one line for each item with its number and one fixed English word, whatever the language of the answer. The app reads this block first, checks that every item asked about is in it once, and never shows it. If it is missing or does not fit, the app reads the text as today, and old answers stay as they are. Keep that old way of reading. If block and text disagree, the block counts. Test it with recorded and made-up answers of all kinds, then with real ones: `check`, `kept`, a question about one item, in English, German and Japanese, with 5.5 and 5.6.

### D. Languages

- **16. Attributes in the text of a build file** (`build_file.py`, `ATTRIBUTES`). Russian only in the basic form (“Сила”, not “к силе”), nothing for Japanese, Korean, Chinese and Thai. → Add them, with the words the game uses. Also acts in Turkish, Thai, Korean, Japanese and Chinese.
- **26. A white item with quality** (`game_language.py`) lacks its word in other languages: “Goliath-Großhelm” instead of “Goliath-Großhelm (hochwertig)”. → Give back the whole name.
- **54. English in other languages:** the rewards “Delirium Drop” and “Grants a Passive Skill Point”. No page in another language has them. → Translate them as texts of the app. Names that the game itself leaves in English stay.
- **58. Maps have English names after a restart** until you enter the area again (`server.py`, `area_in_english`). → Store the name of the game with the map. Old entries stay as they are.
- **60. A Chinese modifier of waystones** gets no yellow mark (“Monsters gain n% of maximum Life as Extra maximum Energy Shield”), because the trade site and poe2db.tw write it in two ways. → Know both. Look for others with the same reason in all languages.
- **63. The Archive** shows names of bases, quests, areas and passives in English. → Show them in the language of the game, with the functions the Campaign tab uses. Store entries of the history in English from now on, so that the AI gets one language, and still read the old ones.

### E. Interface

- **12. The setup** is a plain box: the focus stays on the page behind it, and after “Next” it is lost. Below 640 pixels the steps leave no room, below 480 “Next” is outside. → A real dialog with a name, everything behind it `inert`, the focus goes in, stays in and comes back. In narrow windows the steps stand above the content. Nothing is cut off from 380 pixels on.
- **18. “Setup 8/9”** stays for ever if you leave out a step. → A step that is left out on purpose counts as finished for the button. When nothing is left, the button is gone, and the setup can still be opened from the Settings tab.
- **39. The hint for a new player without skills** never appears, because the skill of the weapon is always in the list (`skills.js`, `renderSkills`). → Show it below that line as long as no gem is recorded.
- **44. Without a network another class has no tree** (`server.py`, `/api/tree/data`), only because its background picture is missing. → Draw it without the picture. If the data of the tree themselves are missing, say that, and do not open the setup for a finished character.
- **49. The hint in the search field of the tree** is cut off next to “Undo”. → It fits at every width, or it is shorter there.
- **51. Amounts from 100 on** cover the next slot in narrow windows. → They stay inside their slot in both designs up to five digits, if necessary shortened (“12k”) with the exact amount in the tooltip.
- **68. Only with the mouse:** the slots of the inventory and the stash and the rows of the Passive Tree tab. → Reachable with Tab, opened with Enter and Space, a visible focus, a name for screen readers. In a grid the arrow keys move, so that nobody has to press Tab a hundred times. The focus stays where it was when something is drawn again.
- **69. Space, Enter and Tab alone** are accepted as the key for the overlay (`overlay/main.js`, `ov:hotkey`), but the game needs them. → Refuse them like single letters. Also Backspace, Delete, the arrow keys and Esc. Whoever has one of them already keeps it and is told.
- **70. A browser that stores nothing:** the design cannot be changed, the introduction and the setup do not start. → One stand-in for `localStorage` and `sessionStorage` in the head of every page. Nothing else has to know about it.

### F. Start, network, files, documents

- **17. Damaged `armory-settings.json` and `armory-profiles.json`** are not repaired from a backup, and the settings start anew without a word. Valid JSON of another shape (`[]`) stops the app. → Treat both like the files of a character: backup, repair, message, and keep the damaged file next to it. The same check of the shape for `character.json`, `skills.json`, `guide-gems.json`, `kept.json` and `stash.json`.
- **59. Quitting the game inside a map** leaves the timer running. A real log shows how to notice it: every start of the game writes a line with `LOG FILE OPENING`, seen in 61 of 61 starts, and the line before it has the time at which the game was last there (60 of 61, the other one is the start of the file). → Such a line ends the map at the time of the line before it. While the log is silent for a long time, the average does not count this map.
- **71. `python server.py --game-log …`** does not work with the package, there is no `python`. → Both starters hand on what stands behind them (`%*`), and the README, the guide and the self-test name the starter. Paths with spaces, brackets and `&` have to work.
- **72. The check for patches says “Up to date”** on the login page of a Wi-Fi. → If no version stands on the page, it is an error and is shown as one. A test expects the opposite: change it.
- **73. An old Armory on another port** is not found by the next start. → Look at all ports the app may take, at the same time and with a short limit, so that the start does not get slower. Only an Armory of the same folder counts. Open it instead of starting a second one, never end it.
- **74. “All quests” waits up to 20 seconds** once in 14 days, although the stored list is there. → Show the stored one and renew it in the background. If that fails, the message about the last loaded data appears, as elsewhere.
- **75. The form for a bug report** asks for the self-test only. If the app does not start there is none. → One more sentence: the text of the window, or `_app\armory.log`. The three old pictures of the README are made on Windows, leave them.
- **76. Rare cases of an update,** above all the first one with a new Python or Electron: if Windows refuses the new Python after the files have been replaced and the PC was switched off at that moment, nothing can go back, because no Python starts. → Do this one last. The starters notice that the Python of `_programs\current.txt` does not start and take the one before, if it is still there. Only do it if the change is small, and if a simulation that switches the PC off at every step of an update shows more good ends than before and not one new bad one. Otherwise change nothing and write into the table what would be needed.

**At the end:** everything of the table that is still open once more. All tests with and without a network, the tests with the real Path of Building 2, `numbers.py`, the languages, `compare.py --base v1.18.0`: only what the points should change. Then push.

## AI, at most 20 requests

67 needs about nine of them, 24, 38 and 45 one each, 15, 55, 57 and 66 one each, the rest is for trying your own changes again. All answers stay in `.work/ai/`: read each one against its question. Only what is possible, only numbers from the question, no prices, nothing invented.

## Last message to the player

In German, short: what is fixed, what is not and why, what has to be tried on Windows or in the game and how, what you decided differently than written here. Say plainly what you did not check.

## Progress

Keep this table up to date and push it with every group. State: open, done, gone, or not done with the reason. Under “Windows” stands what cannot be tried here.

| Point | State | Commit | Notes, Windows |
|---|---|---|---|
| Baseline | done | | 0.28.1, 9,134 values, the same as in windows.json |
| **A** | done | | 1,486 tests with and without a network, 9,134 values the same as before |
| 11. Level of a build out of its name | done | 1f59392 | |
| 13. A shield both sets use | done | dc817a4 | |
| 14. Importing a code can lower the level | done | 6ecf594 | For another class the level of the code counts, if you tick it |
| 19. “Equip” archives a weapon of set 2 | done | 56e3d6a | |
| 20. Overwrite gear | done | 8268cf2 | |
| 22. Way of the Stonefist | done | 4f29287 | In the game: copy worn gloves with the passive, their base should be “Fists of Stone” |
| 23. Item copied while its language loads | done | 7816dc3 | In the game: a game in another language, copy an item right after the first start and switch the character |
| 25. Answer without a verdict | done | 76b0698 | |
| 29. Lost clicks in crafting | done | 4d98fa0 | Also for the loot, Kept, “What to look for” and the notables nearby |
| 32. Rune with two lines | done | 3d6bf88 | |
| 35. Empty first weapon set | done | a418030 | |
| 36. Passives to give up | done | a335439 | |
| 40. Another tier of a support | done | 84f1a53 | |
| 43. “What next?” and ascendancy points | done | 63184a8 | |
| 46. Editor of the tree | done | be36e8f | |
| 47. Many changes without closing the tree | done | 5e2b232 | a plan that was cancelled looks in the log like one that was not: such points are shown as before and named |
| 48. Ascendancy out of the name of a build | done | c289e13 | |
| 52. Quest instead of boss in a guide | done | 05758b7 | a second entry from earlier goes, its tick and reward stay |
| 62. Full disk loses an answer | done | a88f3e5 | the five checks show it in place; lists, search strings, the patch status and the build in a window with “Copy” |
| **B** | done | | 1,523 tests with and without a network, 9,134 values the same as before |
| 21. Block chance, reload time | done | 16873ae | |
| 27. Unknown modifiers | done | c5e155e | lists and tiers checked against the data of PoB2, chances against a simulation, looked at in the browser |
| 28. Range of chances with “?” | done | b089c8b | the same mistake the other way round at the Orb of Alchemy, whose “at most” was up to 13 points too low |
| 31. Changed modifiers after a patch | done | 7deff54 | a corruption is recognised on own items by its value, a Bloodvial by its text |
| 33. Runic Ward | done | 6220bc3 | the program calculates it and has it in the largest hits, tested with the real one |
| 34. Ten minutes of calculating | done | 894d1a0 | 101 s → 48 s for the demo character, every answer exactly the same, also with two weapon sets; numbers.py 0 different. A modifier has no say in the damage if its highest values change nothing |
| 37. Weights without a source | done | 517e6be | one sentence in the guide and in the tooltip, only for “Everything”; nothing in the order changed |
| 41. Skill of a weapon | done | 46a0522 | weapons and offhands of all sets and the other gear (an amulet with Blink), each skill once, with supports of its own. Stored files stay as they are, the supports of the weapon stay with their skill. A code of Path of Building 2 still only brings the supports of the weapon |
| 42. Small mistakes of the Skills tab | done | d9aa3f9 | Burnout counts too, the data name it as well (four passives in all); also when a notable is instilled into an amulet, and only with its weapon set |
| 50. Things without a slot | done | c9180be | listed under every tab with picture, name and amount, a click changes it; the spare slots of the currency tab stay empty now, because nobody can say what is in them |
| 53. Picture of Blackjaw | done | 3ed8c16 | The page “Quest” of poe2db.tw names The Flame Core for Blackjaw. The other 13 pictures compared with the same page: all right |
| 56. Searches for Bloodvial modifiers | done | c0620da | Reduced and increased are two modifiers to click now. Of a text with a line break only the line with the value counts. All searches in pt, ko, zh compared with before: only these two are different (and one in zh, just as good). On the way: poe2db.tw has moved the Spanish and Portuguese pages, fixed in a commit of its own |
| **C** | done | | 1,549 tests with and without a network, 9,134 values the same as before, 13 of 20 requests to the AI used |
| 15. What the AI is not sure about | done | 9fbe22b | The page shows five of them, the rest opens with a click. Four other texts of the AI that were cut in a word end at one now |
| 24. Words of the game | done | 6299576 | Of modifiers with the same words only one goes along, so a question of 73,000 characters gets 5,000 more. With little room the list ends earlier, the 32 usual values always come. Tried with a real answer in point 67 |
| 30. Effects in crafting | done | c4df3ef | The words, units and weights stand in one table in pob_calc.py. A test runs the function of the page and the one for the question with 400 made-up effects and compares them. The page names Energy Shield and Runic Ward now too, if nothing bigger changes |
| 38. Spirit and supports | done | 5501d85 | Spirit from the character panel, what the text of a gem says about reserving, cost multipliers and the category of a support where its name does not say it. Unknown and said so: what items reserve, what supports add, what is switched on, the category of supports that are not recorded |
| 45. Next points of the tree | done | ee44cf8 | Each next point with its effect, free passive and ascendancy points, “only from level N” in the target of a build file. Notables and keystones named in a question, in English or in the words of the game, come with their English name, effect and whether they are allocated or in the target |
| 55. “Create with AI” in Asian languages | done | d7a937e | 150 wishes in whole sentences, before → now: Korean 44 → 138, Japanese under 50 → 148, Chinese 0 → 146, Thai 83 → 112, German 140 as before. In Korean, Japanese and Chinese what hardly fits is left out (44 to 69 modifiers instead of up to 100). A real Japanese wish got a right string |
| 57. Waystones for your build | done | 071b746 | The wish is made of the red rules of this build, and the AI gets the official texts of exactly these modifiers in the language of the game (before, 2 or 3 of 9 were missing there and the list was twice as long). A real English answer: 90 characters, covers all nine |
| 61. Goals in every question | done | 3e7fbc5 | In all three, with a test for every question. With the demo character that is 246 characters more |
| 64. List of models | done | a6466ac | Kept in the folder of the keys, on this PC only, and forgotten with another key, address or sign-in. “Load models” is now there for Claude, the other subscriptions and Ollama too. Ollama runs on this PC and is asked with every page as before, because models can be loaded without the app |
| 65. Six questions at once | done | c4259e1 | The line is in the app and not in the browser: a question is taken at once, the page asks once a second for all of them. Six at once with a stand-in for the AI: the page answers in 0.1 s, all six answers in the history after closing the page. The character cannot be changed until the last one is answered, as before with one |
| 66. Patch notes and your skills | done | b870249 | Your skills, also those of weapon and items, with their supports: 227 characters more. In very long notes the lines about them are kept as well. A real answer went through each of them (Ravenous Swarm and Accelerated Growth were found) |
| 67. Verdict as a fixed last line | done | 9c200cb | Checks, kept items, the full check, and questions that name your items end with a block, which the app takes out and stores as a comment with the answer. Nine real answers (check, kept, question in English, German, Japanese, with 5.5 and 5.6): every block fitted, and the text said the same. The suitability test still asks without the block, so that earlier results stay valid |
| **D** | done | | 1,560 tests with and without a network, 9,134 values the same as before |
| 16. Attributes in build files | done | ecb942c | Russian in every case, the words of the game for Japanese, Korean and Chinese; Thai has the English ones. Acts in the five languages also as “3막”, “第3章”, “3. Perde”. The words for campaign and endgame were missing for them too, added |
| 26. White item with quality | done | 633193a | A copied item keeps the name the game gave it. For items of earlier versions the word is put on by the rule of the game, in French with the form that fits the base. “Exceptional” had the same mistake; in German and Russian its form cannot be told from the base, so such an old item shows only the base there |
| 54. English rewards | done | 5d02457 | Also in the quest window on top of the game and in the message for an area. “Two Weapon Set Passive Skill Points” is in the texts of the game, the app loads it with the names of the places |
| 58. Names of maps after a restart | done | 770bd2f | Only while the app runs: what it reads at its start can be from a time when the game ran in another language. The names also help the list of deaths and the small window |
| 60. Chinese waystone modifier | done | 7a178d4 | The page of the waystones has tables, which were only read in English: now both lists are known. All 126 rows of the page read and marked in nine languages. “1 Grasping Vine”, as the game writes it for one, had lost its mark in every language, English too |
| 63. Names in the Archive | done | 6e88245 | Whole items in the archive as well, apart from the lines above the modifiers. Entries of earlier versions in German are still read like English ones; those in the other eight languages stay as they were written, only the names in them cannot be found |
| **E** | done | | 1,574 tests with and without a network, 9,134 values the same as before |
| 12. Setup with the keyboard, narrow windows | done | 20cce68 | Tried with the keyboard at 380, 480, 640, 900 and 1600 px. Below 640 px the steps are symbols in one row above the content, the name is the title below. Esc does not close it, because typed texts would be lost |
| 18. “Setup 8/9” | done | fafc650 | Skip leaves out one step, Let’s go at the end leaves out all that are still open, Continue later leaves the button. The required step cannot be left out. In the setup a left-out step is still shown as open |
| 39. Hint without skills | done | 13819be | |
| 44. Tree without a network | done | 63cef75 | Tried offline with a Witch whose picture was missing, and without any data of the tree. The class of a finished character is then taken from its own file |
| 49. Hint in the search field | done | eda6a0e | Measured in all eleven languages and both designs from 380 to 1600 px. In very narrow windows “Undo” is only its symbol |
| 51. Amounts from 100 on | done | 5db661d | Measured with amounts up to 99,999 in every tab of the stash from 380 to 1600 px. The number gets smaller with the slot, and in small slots 12,345 is “12k” |
| 68. Only with the mouse | done | ef25d34 | Each of these areas is one stop for Tab, the arrow keys, Home and End move in it. Tried with the keyboard only at 380, 900 and 1300 px. The tree itself is still for the mouse, its lists name the points |
| 69. Keys for the overlay | done | 443b667 | On Windows with the game: set the hotkey to Space in the Settings of the overlay, it has to be refused. Whoever has such a key already is told once when the overlay opens, and below the key |
| 70. Browser that stores nothing | done | 3c7a65f | Tried with a browser whose storage is switched off: design, introduction, setup and the window with an answer work. What is chosen there lasts until the tab is closed |
| **F** | done | | 1,590 tests with and without a network, 9,134 values the same as before |
| 17. Damaged settings | done | c1695e4 | Both files are in the daily backup and in the one before an update from now on. Without a backup the characters are found by their folders |
| 59. Quitting inside a map | done | 0c8cc92 | Tried with a log written by hand, in the browser. The running map was already left out of the average, there is a test for it now. In the game: quit it inside a map, start it again, the timer in the Endgame tab has to stand at the time of quitting |
| 71. `--game-log` in the package | done | 259393a | On Windows: start the app in a cmd window with a path that has spaces, brackets and &, then look at the game log in the self-test. The start with Windows keeps the path now too |
| 72. Patches behind a login page | done | 4b6245f | The test that expected the opposite is changed. “Up to date” only stands there after a look now, before it and with --offline it is “Nothing checked yet.” |
| 73. Old Armory on another port | done | 8b7eb32 | Tried with two real starts and another program on the first port. On the first port itself nothing changed: on Windows the old one is still ended there, as before, so that a start after unpacking a new version runs it. An Armory up to 1.18.0 does not say which folder it has and is not found |
| 74. “All quests” waits | done | fc09833 | Tried without a network and with a list from 1 December: there at once, with the message in “All quests”. After an attempt that did not work the next one is six hours later, as the message says |
| 75. Form for a bug report | done | b5b82bb | Read as YAML. How it looks on GitHub can only be seen once it is on main |
| 76. Rare cases of an update | done | 0a50c48 | Simulated at each of 88 steps, with a new Python that Windows refuses: 77 good ends before, 88 now. With one that runs the same as before. The starters were tried with the cmd of Wine and the Python of the package, also in a folder with spaces, brackets and &. On a real Windows: start both starters once |
| **The end** | done | | 1,590 tests with and without a network, 123 with the real Path of Building 2, numbers.py 0 different, languages complete. compare.py in English: only what the points change. Its part for the passive tree broke off once at a click and ran through in every repetition, also four at once. Not compared in German, nothing tried on a real Windows or in the game |
