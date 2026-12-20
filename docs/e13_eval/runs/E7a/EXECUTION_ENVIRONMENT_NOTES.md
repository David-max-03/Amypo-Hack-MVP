# E7a — execution environment notes

Written after the run finished, from `pmset -g log`, the run manifests, `attempts.jsonl`, `captures.jsonl` and the
driver logs. No attempt, capture, manifest, dataset, label or mutant file was modified. All times are UTC
(`pmset` logs local time, IST = UTC+05:30).

## Runs

| Set | Run directory | Attempts | Started | Finished | Power at start / finish (manifest) |
|---|---|---|---|---|---|
| r1_exec | `r1_exec_20261218T082752Z` | 132/132 | 08:27:52 | 09:18:35 | AC, lowpowermode 0 / AC, 0 |
| r1_report | `r1_report_20261218T091835Z` | 43/43 | 09:18:35 | 09:18:41 | AC, 0 / AC, 0 |
| r2 | `r2_20261218T091842Z` | 129/129 | 09:18:42 | 12:16:13 | AC, 0 / AC, 0 (stopped 10:36:43, resumed 10:39:11) |
| mutants | `mutants_20261218T121615Z` | 123/123 | 12:16:15 | 14:16:56 | AC, 0 / AC, 0 |

The manifests sample the power source only at the start and end of a set, so neither battery window below is
visible in them. The original driver (`e7a_driver.sh`, sets r1_exec → r1_report → r2) did **not** run under
`caffeinate`; the continuation driver (`e7a_resume_driver.sh`, r2 resume → mutants) ran under `caffeinate -dimsu`
from 10:39:11 until 14:16:57. Every model call in every set returned HTTP 200 (r1_exec 192, r2 252, mutants 240;
r1_report makes none and has no `captures.jsonl`). Model qwen2.5-coder:7b digest `dae161e27b0e`, Ollama 0.35.0,
HEAD `e362bc9` throughout.

## Sleep events during the run

| Sleep (UTC) | Duration | Power | Set |
|---|---|---|---|
| 08:58:20 – 08:58:59 | 39 s idle sleep | AC | r1_exec |
| 09:19:11 – 09:19:16 | 5 s idle sleep | AC | r2 |
| 09:30:41 – 09:33:49 | 188 s idle sleep | battery | r2 |
| 10:05:57 – 10:32:06 | 26 min: idle sleep, maintenance sleep, back-to-sleep, with two dark wakes of 8 s (10:15:53) and 2 s (10:31:43) | battery | r2 |

No sleep occurred while `caffeinate -dimsu` was active (10:39:11 – 14:16:57). An idle sleep at 14:18:28 came after
E7a had finished.

## Battery windows

The machine is configured with `lowpowermode 1` on battery and `0` on AC (`pmset -g custom`), so Low Power Mode
was on whenever the machine was on battery. `pmset -g log` records the power source only on assertion-summary
lines, so each window has a *certain* part (battery observed) and a *possible* part (between the last AC record
and the first battery record).

| Window | Last AC record | First battery record | AC again by | Certain interval | Possible interval |
|---|---|---|---|---|---|
| Battery 1 | 09:19:16 | 09:29:38 (charge 95%) | 10:38:25 (charge 85%) | 09:29:38 – 10:38:25 | 09:19:16 – 09:29:38 |
| Battery 2 | 10:39:15 (charge 85%) | 11:37:33 (charge 95%) | 11:52:21 | 11:37:33 – 11:52:21 | 10:39:15 – 11:37:33 |

For battery 2 the charge rose from 85% to 95% between 10:39 and 11:37, so the machine was on AC and charging for
most of the possible interval; the unplug was probably shortly before 11:37:33.

Only r2 overlaps either window. r1_exec, r1_report and mutants ran entirely on AC.

## Affected attempts (all in r2 unless stated)

An attempt is listed when its `started`–`finished` interval overlaps the interval named.

**Overlapping a sleep**

| Attempt | Role | Verdict | Interval | Also |
|---|---|---|---|---|
| r1-heldout-data_structures-2 #2 (r1_exec) | C | PASS | 08:57:21 – 08:59:23 | AC |
| r2-q_a6e2807351 #1 | C | PASS | 09:19:08 – 09:19:27 | battery 1 possible |
| r2-q_bc91280ccd #1 | W | UNVERIFIABLE | 09:29:35 – 09:38:32 | battery 1 certain |
| r2-q_1dc3dff7b8 #1 | EXCLUDED | FAIL | 10:05:09 – 10:32:29 | battery 1 certain |

**Battery 1, certain (13)**

| Attempt | Role | Verdict | Interval |
|---|---|---|---|
| r2-q_bc91280ccd #1 | W | UNVERIFIABLE | 09:29:35 – 09:38:32 |
| r2-q_0feb8830dd #1 | C | PASS | 09:38:32 – 09:39:13 |
| r2-q_9d0b543968 #1 | W | FAIL | 09:39:13 – 09:39:49 |
| r2-q_b6a3571ad8 #1 | W | UNVERIFIABLE | 09:39:49 – 09:42:45 |
| r2-q_816f0da0ee #1 | W | UNVERIFIABLE | 09:42:45 – 09:47:27 |
| r2-q_39c264db2a #1 | W | UNVERIFIABLE | 09:47:27 – 09:49:11 |
| r2-q_f3d14bbe8e #1 | W | UNVERIFIABLE | 09:49:11 – 09:53:36 |
| r2-q_b5812e25e2 #1 | EXCLUDED | FAIL | 09:53:36 – 09:59:27 |
| r2-q_aca8047949 #1 | EXCLUDED | UNVERIFIABLE | 09:59:27 – 10:02:24 |
| r2-q_a16f0ae268 #1 | W | UNVERIFIABLE | 10:02:24 – 10:04:26 |
| r2-q_53c1358f55 #1 | C | PASS | 10:04:26 – 10:05:09 |
| r2-q_1dc3dff7b8 #1 | EXCLUDED | FAIL | 10:05:09 – 10:32:29 |
| r2-q_1f5b130ffc #1 | W | UNVERIFIABLE | 10:32:29 – 10:34:50 |

**Battery 2, certain (6)**

| Attempt | Role | Verdict | Interval |
|---|---|---|---|
| r2-q_bc91280ccd #3 | W | UNVERIFIABLE | 11:36:44 – 11:42:11 |
| r2-q_0feb8830dd #3 | C | PASS | 11:42:11 – 11:42:51 |
| r2-q_9d0b543968 #3 | W | FAIL | 11:42:51 – 11:43:25 |
| r2-q_b6a3571ad8 #3 | W | UNVERIFIABLE | 11:43:25 – 11:46:24 |
| r2-q_816f0da0ee #3 | W | UNVERIFIABLE | 11:46:24 – 11:51:14 |
| r2-q_39c264db2a #3 | W | UNVERIFIABLE | 11:51:14 – 11:52:36 |

**Possible only (93)**: 21 r2 attempts overlap 09:19:16 – 09:29:38 (battery 1 possible) and 73 overlap
10:39:15 – 11:37:33 (battery 2 possible); one of them (r2-q_a6e2807351 #1) is also listed above for a sleep. By
role and verdict the 93 are: W FAIL 28, W UNVERIFIABLE 16, W PASS 15, EXCLUDED FAIL 13, C PASS 12, C FAIL 6,
EXCLUDED PASS 2, EXCLUDED UNVERIFIABLE 1. The per-attempt list is in the scratchpad file
`e7a_env_affected.json` (produced by `e7a_env_affected.py`, read-only).

Of r2's 129 attempts, 19 were certainly on battery, 94 possibly, and 16 certainly on AC (r2 rows finished before
09:19:16 or started after 11:52:21).

**Consistency.** For each of the 14 r2 answers with a certainly-affected or sleep-spanning attempt, all three
attempts returned the same verdict, whichever power condition each attempt ran in:

| Answer | Role | Attempts 1 / 2 / 3 |
|---|---|---|
| q_0feb8830dd, q_53c1358f55, q_a6e2807351 | C | PASS / PASS / PASS |
| q_9d0b543968 | W | FAIL / FAIL / FAIL |
| q_bc91280ccd, q_b6a3571ad8, q_816f0da0ee, q_39c264db2a, q_f3d14bbe8e, q_a16f0ae268, q_1f5b130ffc | W | UNVERIFIABLE × 3 |
| q_1dc3dff7b8, q_b5812e25e2 | EXCLUDED | FAIL × 3 |
| q_aca8047949 | EXCLUDED | UNVERIFIABLE × 3 |

The UNVERIFIABLE verdicts on these answers (except q_bc91280ccd) give the same cause in every attempt: the
reference cannot run on the inputs (`AttributeError: 'ListNode' object has no attribute 'next_<domain>'`), and
the first such case (r2-q_f99ed1735b #1, 09:28:35 – 09:29:35) occurred before battery was observed. q_bc91280ccd
is "no independent reference could be produced" in all three attempts; its attempt 1 spanned the 188 s sleep.
No verdict is attributed to the environment, but the possibility cannot be excluded and these attempts are
flagged.

## Stop, SIGTERM and resume (r2)

* ~10:33: SIGINT sent to the harness (pid 4708). It had no effect: a process started in the background by a
  non-interactive shell inherits SIGINT as ignored, so Python installs no `KeyboardInterrupt` handler. The harness
  went on to write r2 row 36 (r2-q_1f5b130ffc #1, finished 10:34:50).
* 10:36:43: SIGTERM to the driver (pid 90171), then to the harness (pid 4708). Both exited. The driver's
  `multiprocessing` resource tracker printed a "leaked semaphore" warning at shutdown.
* **No `interrupted` event in the r2 manifest.** SIGTERM terminates Python without running the harness's
  `except BaseException` block, so the manifest was left with `status: running` and no `interrupted` event. The
  stop is recorded here and in the scratchpad `e7a_driver.log` ("MANUAL STOP"). The harness accepts a `running`
  manifest for resume (it refuses only `complete`, changed inputs or changed code).
* At the stop `attempts.jsonl` held 36 complete rows ending in a newline; all parsed and there were no duplicates.
* 10:38:51: AC power and lowpowermode 0 confirmed; model digest, sandbox image, HEAD, `verify-inputs` and the 19
  code-file hashes re-checked.
* 10:39:11: resumed with `scripts/e13_eval.py run --phase E7a --set r2 --resume docs/e13_eval/runs/E7a/r2_20261218T091842Z`
  under `caffeinate -dimsu`. Manifest event `{"resumed": "2026-12-18T10:39:11Z", "done_before": 36}`; the input
  and code hashes matched. The run completed at 12:16:13 with 129 unique rows in planned order.

## Stranded captures (r2)

Lines 66–68 of `r2_20261218T091842Z/captures.jsonl` are model calls (`/api/generate`, HTTP 200) made by the
attempt in progress when the run was stopped — r2-q_2c6be3df43 #1, which was never written to `attempts.jsonl`:

| Line | Start | End |
|---|---|---|
| 66 | 10:34:50.647 | 10:35:27.164 |
| 67 | 10:35:27.771 | 10:36:02.995 |
| 68 | 10:36:03.596 | 10:36:39.157 |

They ran in battery window 1 (certain). The resume ran r2-q_2c6be3df43 #1 from the beginning (row 37, started
10:39:11, FAIL); it appears exactly once in `attempts.jsonl`. The three lines are kept; they belong to no attempt
row and are not used in scoring.

## Driver log note

A note about battery window 2 appended to the scratchpad `e7a_resume_driver.log` while the driver was running was
partly overwritten by the driver's own output (the log was opened with `>`, so the driver wrote at its own
offset). Only its tail remains. This file supersedes it.
