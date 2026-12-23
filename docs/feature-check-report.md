# Report: every feature checked

Check of 1.15.0 on a Linux server, feature by feature. What was done for every single entry is in `check/ledger.tsv`. The report grows with every finished feature, the verdict comes at the end.

## 1. Verdict

Not finished yet, see the table at the end of `feature-check-task.md`.

## 2. Features

Words used here: **fixed** names the commit. **Finding** has a proposal, but nothing was changed. **Suspicion** could not be reproduced.

### 0. Baseline

| Check | Result |
|---|---|
| All tests | 883 in 41 modules, none failed, with a network and once more without one (only the loopback). Skipped: only the tests with the real Path of Building 2, they ran separately |
| Real Path of Building 2, 0.27.0 | all 9 tests of the class `Real` passed, none skipped |
| `numbers.py` | 10292 values, 0 different from Windows |
| Languages | "Everything is translated." |
| Statements that the tests run | 79%. 187 functions are never run by them, these get special attention in their feature |

- Python 3.13 with numpy and Pillow for the run with a network, the Python of the system without any package for the one without.
- `python3 check/runtests.py` repeats this: every module gets a process and a copy of the app of its own.

**The data of 1.0.0c** were loaded on 2026-12-23 at 17:00, five hours before the patch: 63 pages with modifiers, the passive tree, and the texts of the game in its other languages. The untouched pages are kept as well, so that a page that changes its form can be compared later.

**The long run** started on 2026-12-23 at 17:11 with 1.15.0. Its result is in part 13.

## 3. Decisions for the player

None yet.

## 4. Not checked, and what has to be done on Windows

Follows with the features.

## 5. Lines for the changelog

None yet.
