# Benchmark: seven past fixes replayed on a local model only

Date: 2026-12-01. No frontier model and no paid API was used at any point.

## Headline

**`gemma-4-26b-a4b` on Ollama passed 1, 3 and 2 of 7 tasks across three variants of
the same loop.** The best single variant is 3 of 7 (43%). Three tasks passed at
least once; four never passed.

- **What the number means:** the share of small, already-merged fixes with tests
  that this model finished alone, given the original commit message and four or
  five tools. It is the first estimate of how much of the owner's small-fix Claude
  CLI work a local model can take.
- **Why it is only a screen:** n = 7, one run per task per variant. Each task is 14
  points. The same task passed in one variant and timed out in another, so
  run-to-run noise is at least one task. Read it as "between 1 and 3 of 7", not 43%.
- **Against the bars in `VISION.md`:** the "confirms" bar was at least 2 of 7
  passing, or at least 4 of 7 finding the right code and failing on edit mechanics.
  Two of three variants meet the first bar. The S1 win condition is 3 of 7; one
  variant reaches it, with no margin.
- **The model is a stand-in.** It is the only installed model that survived the
  20-call probe and is large enough to try (`DISCOVERY.md` section 1). The owner is
  choosing the real first-tier code model; rerun this benchmark on it before
  reading the rate as a forecast.

## Method

- **Tasks:** fix commits from this workspace's history that changed two to four
  files and included a test. Each task is replayed SWE-bench style: check out the
  parent commit, add the fix commit's test files, hand the model the original
  commit message, and ask it to make the acceptance command pass.
- **Validity check, run first:** the acceptance command must fail at the parent and
  pass once the real fix's source files are applied. Seven of ten candidates passed
  this check. Three were dropped because the command did not pass with the real fix
  in a clean clone: paperagents `9a7e8ae` and `5c2a5ca` (need a built `dist/`) and
  nucleus `133afacd` (its venv is Python 3.9 and the code needs 3.11).
- **Pass:** after the loop ends, a separate run of the acceptance command exits 0
  and the test files are unchanged. The model's own claim is never used.
- **Loop:** temperature 0, thinking off, 64k context, cap of 30 model turns and 10
  minutes per task. Tools: `read_file` (120 lines per call), `search`, `edit_file`
  (exact-match replace), `run_tests`; test files are read-only.
- **Isolation:** each task ran in a throwaway `git clone --shared` outside the
  repos. No source repo was written to.
- **Variants:** A = the tools above. B = A plus `replace_lines` (edit by line
  range). C = B plus up to three "the tests still fail, continue" messages when the
  model replies without a tool call.
- **Not product code:** the replay script is a measurement probe with no context
  compaction, no planning step and no sandbox. S1 should beat it; that is the point
  of recording the baseline.

## Results

Pass (P) or the reason it stopped. "Real fix" is the size of the merged change to
source files.

| Task | Repo | Real fix | A: exact-match edit | B: + line-range edit | C: + continue nudge |
|---|---|---|---|---|---|
| `pa-config` (`493c1e1`) | paperagents (TS) | 1 file, 4 lines | stopped, no edit | **P** | **P** |
| `arail-doctor` (`2eb75e65`) | arail (Python) | 1 file, 23 lines | **P** | **P** | **P** |
| `3de-queuellm` (`1ec8891`) | 3d-eval (TS) | 1 file, 1 line | stopped, no edit | **P** | provider timeout after an edit |
| `arail-nav` (`be08e223`) | arail (JS) | 1 file, 24 lines | stopped, no edit | stopped, no edit | turn cap, 23 edits, tests fail |
| `ddac-manifest` (`669483c`) | ddac (TS) | 1 file, 48 lines | turn cap, 20 failed edits | stopped, no edit | turn cap, 24 edits, tests fail |
| `buddy-cli` (`56cc1670e`) | buddy (Python) | 1 file, 3 lines | turn cap, no edit | turn cap, 4 edits, tests fail | provider timeout, no edit |
| `site-board` (`2f4d3ab`) | site (TS) | 1 file, 20 lines | stopped, no edit | stopped, no edit | turn cap, 9 edits, tests fail |
| **Passed** | | | **1 of 7** | **3 of 7** | **2 of 7** |

Cost of the runs (all local, so tokens and time, not money):

| Variant | Prompt tokens, summed over turns | Output tokens | Wall time, 7 tasks |
|---|---|---|---|
| A | 1,544,718 | 6,743 | 4 min 14 s |
| B | 1,050,456 | 7,890 | 3 min 55 s |
| C | 1,619,142 | 15,914 | 28 min 4 s (two 10-minute provider timeouts) |

Prompt tokens are re-sent context counted once per turn, so they measure how much
the loop re-reads, not how much text exists. A passing task took 11 to 23 turns and
12 to 37 seconds.

## What passed and what failed

- **Passed: one-site fixes where the test names the gap.** A wrong call in one
  place (`pa-config`), one comparison (`3de-queuellm`), one status string
  (`arail-doctor`). In every pass the model changed the same file as the real fix,
  with a diff of 2 to 6 lines.
- **Never passed: fixes of about 20 lines or more that restructure a block**
  (`arail-nav`, `ddac-manifest`, `site-board`). With the nudge the model edited the
  right file many times and never got the tests green. This is a capability limit of
  this model on this loop, not an edit-format problem.
- **Never passed: `buddy-cli`,** a 3-line argument-parser fix. The model read files
  until the turn cap or produced a wrong edit. Small is not sufficient; the fix has
  to be findable from the failing test.

## Where the failures sit

Out of 21 task runs, 6 passed. The 15 failures:

| Failure | Runs | Where it lives | What S1 does about it |
|---|---|---|---|
| Model replied with no tool call and no edit | 7 | Loop policy. The probe treats an empty reply as "done" | Never accept "done" from the model; only the acceptance command ends a task |
| Turn cap reached with edits applied and tests still failing | 4 | Model capability on larger fixes | This is the escalation trigger: no progress after N iterations |
| Turn cap with failed or no edits | 2 | Edit mechanics (20 exact-match misses in one run) and aimless reading | Line-range edits by default; cap reads without an edit |
| Provider call exceeded 10 minutes | 2 | Provider. No output-token limit was set | Set an output cap and a per-call deadline; treat a timeout as a failed iteration, not a failed task |

Two findings follow directly:

- **Edit format matters more than any other single change tried.** Adding a
  line-range edit moved the result from 1 to 3 of 7. In variant A one task burned 20
  turns on exact-match edits that never applied.
- **Telling the model to keep going did not help.** Variant C converted "stopped
  early" into "edited a lot and still failed", and cost seven times the wall time.
  More turns on the same model is not a substitute for a stronger tier.

## Limits

- One model, one run per cell, seven tasks, all small fixes with an existing test.
  Nothing here measures feature work, refactors, or tasks with no test.
- The task text is the real commit message, which was written after the fix and may
  describe it more precisely than a request written beforehand would.
- Three candidate tasks were dropped for environment reasons, not difficulty; the
  set is slightly biased toward repos whose tests run from a clean clone.
- Variants differ in more than the named change in practice: at temperature 0 the
  same task still took different paths between variants.
