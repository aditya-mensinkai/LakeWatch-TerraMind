# PHASE 9 HARDENING REPORT

**Status: HARDENED, with one recorded deviation and one proposed amendment.**
Written 2026-12-08. Claims are **VERIFIED / ASSUMED / UNKNOWN**.

Run to reproduce everything in this report:

```
python phase9/scripts/p9_regression_proof.py      # 5 assertions, all discriminate
python phase9/scripts/p9_tests.py                 # 26 passed, 0 failed
python phase9/scripts/p9_hardening_tests.py       # 34 passed, 0 failed
python phase8/scripts/p8_tests.py                 # 20 passed, 0 failed
python phase9/scripts/p9_precommit.py             # frozen manifest OK (12 artifacts)
```

---

## 1. Regression proof for B1-B4 and P1

There is **no pre-fix commit** for these: the whole Phase 9 output layer landed in
one commit (`f4ee637`), so `git checkout` cannot produce the buggy code. Each
pre-fix implementation is therefore **reconstructed verbatim** in
`p9_regression_proof.py`, and the *same* assertion is run against the
reconstruction and against the live code. A test that has never been seen to fail
is not known to test anything.

| issue | assertion | pre-fix | current |
|---|---|---|---|
| **B1** | a continuing alert on day 2 is not `NEW` | **FAIL** | PASS |
| **B2** | a RECOVERY summary uses increase wording, not recession | **FAIL** | PASS |
| **B3** | a `NO_ALERT` on a normally-covered lake says what is normal and when | **FAIL** | PASS |
| **B4** | a `PENDING` summary does not claim the day was normal | **FAIL** | PASS |
| **P1** | every leak caught **and** no clean fixture flagged | **FAIL** | PASS |

**VERIFIED — all five discriminate.** Output:

```
  [OK] B1: a continuing alert on day 2 is not NEW
          pre-fix FAIL  ->  current PASS
  ...
  5 assertions, 0 that do not discriminate (they must FAIL pre-fix and PASS now)
```

The pre-fix reconstructions are, in order: the date-keyed `event_key`; the
`WARNING → "The water receded and stayed receded"` template; the
`NO_ALERT → "Nothing unusual"` template with no COVERED qualifier; the same
template with no PENDING branch; and the vocabulary-matching secrets regex.

## 2. Same-class bug hunt — lifecycle (Task 2)

### 2a Multi-day simulation — 6 tests, all pass

| scenario | expected | result |
|---|---|---|
| continuing alert | NEW, ONGOING, ONGOING | PASS |
| escalation and de-escalation | NEW, UPDATED, UPDATED, UPDATED | PASS |
| resolution needs hysteresis | NEW, ONGOING, RESOLVED | PASS |
| alternating states | never resolves, notifies once | PASS |
| NO_DATA over an open event | held ONGOING, never resolved | PASS |
| a five-month gap while still firing | NEW, ONGOING | PASS |

### 2b Episode identity — **a new bug found and fixed**

**N1 — the recurrence merged two episodes.** `event_key` was `lake:rule`, so a
rule that fired, resolved, and fired again months later kept **one identity**. The
ledger could not tell episode 1 from episode 2, and `RESOLVED` would be followed
by `NEW` under the same key — an alert that appears to un-resolve itself.

**Fix:** an episode counter. Identity is now four-level, and conflating any two
levels was a bug:

```
rule_key    lake:rule             the rule, forever
episode     integer               one CONTINUOUS firing
event_key   lake:rule:E<n>        one episode — what a recipient tracks
dedup_key   lake:UTCdate:rule     one run — re-runs must not duplicate
```

Tested: a recurrence months later yields `RESOLVED` then `NEW` with
`event_key ...E1` → `...E2`, both episodes retrievable from the ledger, and a
re-run of a recorded day stays at episode 1 (`ONGOING`).

### 2c Date keys — verified in UTC

`utc_date()` is the single declaration, used by every key. Tested: 19:00 UTC
(00:30 IST next day) keys to the **UTC** date; 00:00:01 and 23:59:59 on the same
UTC date share one identity; the next UTC day does not; and the wall-clock time
of the run appears in no key (asserted against the source).

### 2d Concurrency — **a new bug found and fixed**

**N2 — two runs could fork the hash chain.** `append()` read the tail from its own
in-memory copy, so two processes could both claim the same `prev_hash`, breaking
verification permanently. (An append-mode file write is atomic for small lines,
so lines would not interleave — but the chain would fork.)

**Fix:** an exclusive lock file (`O_CREAT|O_EXCL`), with the tail **re-read under
the lock** so `prev_hash` reflects reality. If the lock cannot be taken it
**REFUSES** with a `TimeoutError` rather than risking corruption.

**VERIFIED:** 4 threads × 8 appends = 32 records, chain verifies, 32 distinct
`record_hash` values, no thread errored; and a deliberately held lock raises.

## 3. Same-class bug hunt — wording (Task 3)

### 3a Consistency matrix — 144 combinations

Every combination of severity × state × status × confidence is generated and
checked: recession wording never appears on a RECOVERY, increase wording never on
a CRITICAL, "nothing unusual" never on a `PENDING`/low-confidence observation,
and an unqualified "normal" never on a covered lake. Every summary also passes the
jargon and claims checks.

### 3b "Normal" says what, and when

`NO_ALERT` on a covered lake now reads *"the lake is normally mostly covered
around this time of year, so this is its expected state"*. A `NO_ALERT` on an
open-water lake makes **no** normality claim at all. Both asserted.

### 3c RECOVERY at severity WARNING — could it read as bad news?

**Yes, by three routes**, all in the machine-readable fields rather than the
prose: triaging by severity puts good news above `WATCH`; a dashboard sorting by
severity cannot distinguish a recovery from a slow deterioration at the same
level; and the digest prints `status severity rule` with no direction column.

**Proposed, NOT applied:** `AMENDMENT_PROPOSAL_direction_field.md` — add a
required `direction` enum (`IMPROVING`/`DEGRADING`/`NEUTRAL`/`UNKNOWN`) to the
payload schema (1.0.0 → 1.1.0) with an exact diff and a fixed rule→direction
mapping table. Severity keeps urgency; direction carries meaning. Phase 8 rules
are untouched. **Recommend adopting before Phase 10**, while nothing has been
delivered to anyone.

### 3d Second read-aloud review — **two more unsupported statements found**

Five existing samples plus three new edge cases (CRITICAL relapse 2020-12-29;
`NO_ALERT` on open water 2018-11-10; low confidence near the covered cut
2019-04-14). Both new defects are of the same class as B2-B4:

**N3 — a `NO_ALERT` claimed a change had happened.** Line 4 read *"What changed is
the amount of open water"* on a day when nothing changed. Now: *"Nothing is
reported as changed."*

**N4 — a recommended action named a location the payload does not measure.** The
CRITICAL action said *"Inspect the lake **margin** where the open-water area
shrank"*; nothing in the pipeline observes a margin — the measurement is a
single water core. It now says *"Inspect the lake where the open-water area
shrank"*, and a test forbids margin/shore vocabulary in any default action.

**Every other statement in all eight samples is supported by its payload.**
Jargon: none found in any sample. Unsupported numbers: none. Causal language:
none.

## 4. Secrets and output hygiene (Task 4)

### 4a One canonical detector, with fixtures

**P1 root cause:** the pattern was written ad hoc **in two places that then
drifted**, and both versions matched *vocabulary* instead of *structure*.
`phase9/credential_scan.py` is now the only definition.

**VERIFIED** — 9 leaks caught, 0 of 10 clean fixtures flagged:

```
{"leaks_total": 9, "leaks_caught": 9, "missed": [], "pass": true}
false positives: {}
```

Leak fixtures: API-key assignments, `API-KEY:` headers, passwords, bearer tokens,
credentials in URLs, a private-key header, an AWS key id, an AWS secret
assignment, a GitHub token. Clean fixtures: **`"kind": "smtp"`**, the
`"credentials": "NOT STORED..."` note, SHA-256 digests, base64-shaped hashes,
"the password field is intentionally absent", a plain ArcGIS URL, `enabled:
false`.

### 4b Whole-history scan

**VERIFIED** — every added line in every commit on every branch scanned through
the canonical detector, with the five fixture-bearing modules excluded by path
(they contain intentionally fake credentials). **Zero hits.**

### 4c Output hygiene

**VERIFIED** — every rendered PNG re-opened: **zero ancillary metadata keys**
(`info_keys == []`), and no proprietary provider name (esri, google, bing, maxar,
vantor, worldview, geoeye, pleiades) appears in any JSON, GeoJSON or HTML output.

## 5. Process gap — frozen-file integrity (P2)

### 5a Manifest and gate

`phase9/frozen_manifest.json`: **12 frozen artifacts**, each with SHA-256 and the
**commit that froze it**. `phase9/scripts/p9_precommit.py` refuses the commit if
any differs, and a `.githooks/pre-commit` hook runs it
(`git config core.hooksPath .githooks`, now set).

**VERIFIED — the gate refuses.** Appending one byte to `rules_config.json`:

```
[pre-commit] REFUSED: a frozen artifact changed
  changed  phase8/rules_config.json  c7d4d41dae4f6544 -> c4409cbd480c3130
exit 1
```

Restored, the gate passes again.

### 5b Root cause fixed

**Root cause, stated precisely:** a long job wrote to the **same path a document
cites**, and nothing pinned the cited content's hash — so a later, larger run
replaced the evidence underneath the citation, silently.

**Fix, three parts:**

1. `integrity.atomic_output(base, run_id)` — a job writes to
   `<base>/<run_id>/`, a path no document cites, so a re-run cannot overwrite
   cited evidence;
2. `write_with_marker()` writes a `.done` marker carrying the run id and hash, and
   `is_citable()` returns False if the file has no marker **or has changed since**
   — nothing can be cited from an incomplete or altered run;
3. citing documents reference outputs **by hash** via `cite()`.

**Applied to the script that actually caused P2:**
`phase7/scripts/p7_wayback_dates.py` now writes
`phase7/data/wayback_runs/<run_id>/` with a `.done` marker and a
`wayback_latest.json` pointer, and **no longer writes any fixed cited path** — a
test asserts the three legacy write statements are absent.

### 5c Other places a background job could overwrite a cited file

**Fixed:** the Wayback sweep (the one that happened).

**Pinned, not yet converted:** 11 derived evidence files a document cites
(`phase9/cited_outputs.json`) — including `phase8/data/observations.csv`,
`phase6/data/pseudolabel_summary.json`, `phase5/data/task5_absolute_baseline.csv`,
`phase9/data/samples.json`. These are legitimately regenerable, so a change is not
an error, but it must not be **silent**. `integrity.verify_cited()` reports what
moved and a test fails until the citing document is updated or the citation moves
to a run-id path.

**Remaining risk, stated rather than hidden:** the Phase 5, 6 and 8 build scripts
still write fixed paths; converting them to run-id outputs is a follow-up with the
infrastructure now in place. Until then the pinned hashes are what makes a
silent replacement impossible.

### 5d Errata consistency

**VERIFIED** — the errata's figure (29 capture dates) matches
`wayback_summary.json`; the amendment file has ≥ 2 commits, so **both versions
remain retrievable** from history; and the re-hashed sidecar
(`8ee1a144…`) records the operative version as v1.1.1 including the A10 errata.

## 6. Sample-alert integrity (Task 6)

### 6a Which period each sample comes from — **the premise did not match the artifacts**

| sample | date | regime era | period |
|---|---|---|---|
| NO_ALERT | 2021-02-02 | R3 covered | baseline-fitting |
| WATCH | 2019-02-18 | **R1 open water** | baseline-fitting |
| RECOVERY | 2022-10-25 | R3→R4 | baseline-fitting |
| NO_DATA | 2021-08-15 | monsoon | baseline-fitting (no observation) |
| PENDING | 2020-01-29 | R2/R3 | baseline-fitting |

**VERIFIED — no separate 2017-2019 control period exists in the artifacts.**
Phase 8 calibrated and replayed on the whole baseline-fitting window
(2017-10-01 … 2024-02-29), and `p8_calibrate.py` selects
`season == baseline and dt <= 2024-02-29` with no era exclusion. So the WATCH
sample sits **inside the declared calibration window**, and no reserved control
was touched — because none was reserved.

**But the era measurably shaped the thresholds, so the concern is real:**

| threshold | all 90 scenes | excluding 2017-2019 (58 scenes) | shift |
|---|---|---|---|
| open-water cut | 0.487 | **0.351** | **−0.137** |
| covered cut | 0.164 | 0.099 | −0.064 |

**−0.137 is 2.7× the hysteresis margin.** The open-water threshold is materially
driven by the open-water era's mass in the mixture — exactly the fragility Phase 8
recorded (§7.1) and for the same reason.

**Deviation recorded.A** If the intent was that 2017-2019 serve as a post-hoc
control, then Phase 8's calibration is contaminated for that purpose and the
thresholds should be re-derived excluding it — which is a **Phase 8 amendment**,
not an edit, because those rules are frozen. **Not applied.** The sample is kept,
because it is inside the declared window and replacing it would remove the only
`WATCH`/`DEVIATION` case available in the whole record (R-12 fires nowhere in
2020-2024).

### 6b Held-out and events

**VERIFIED** — all five samples are inside 2017-10-01 … 2024-02-29; none is inside
the held-out window (from 2024-10-01); none is within the 30-day buffer of any
dated Phase 0 event.

## 7. Full run (Task 7)

### 7a Suites

| suite | result |
|---|---|
| `phase8/scripts/p8_tests.py` | **20 passed, 0 failed** |
| `phase9/scripts/p9_tests.py` | **26 passed, 0 failed** |
| `phase9/scripts/p9_hardening_tests.py` | **34 passed, 0 failed** |
| `phase9/scripts/p9_regression_proof.py` | **5 assertions, all discriminate** |
| `phase9/scripts/p9_precommit.py` | **frozen manifest OK (12 artifacts)** |

**Skipped: none.** No test is skipped or xfailed anywhere in the project.

### 7b Byte-identical re-runs

**VERIFIED** — two dry runs of each of two dates (`2022-10-25`, `2019-02-18`),
each against a fresh history, produce **byte-identical payloads** once `run_id`
and `generated_utc` are removed. Same `alert_id`, same severity, same status.

## 8. New sibling bugs found in this pass

| # | bug | class | status |
|---|---|---|---|
| **N1** | a resolved-then-recurring rule merged two episodes into one identity | lifecycle keying | **fixed** — episode counter |
| **N2** | concurrent appends could fork the hash chain | shared-state integrity | **fixed** — lock + re-read under lock, or refuse |
| **N3** | a `NO_ALERT` summary claimed a change had happened | unsupported statement | **fixed** + regression test |
| **N4** | a recommended action named a location never measured ("lake margin") | unsupported statement | **fixed** + regression test |
| **N5** | `phase9/secrets.py` **shadowed the stdlib `secrets` module**, breaking any library that imports it (`ImportError: cannot import name randbits`) | module naming | **fixed** — renamed `credential_scan.py` |

**N5 is worth noting as a class:** a module named after a stdlib module is a latent
import-order bug that only fires when some dependency happens to import it. It was
found because the test run failed immediately after the file was created.

## 9. Register

| # | item | label |
|---|---|---|
| H1 | B1-B4 and P1 all fail pre-fix and pass now | **VERIFIED** (regression proof) |
| H2 | Episode identity separates a recurrence from a continuation | **VERIFIED** |
| H3 | Every key uses the UTC acquisition date | **VERIFIED** |
| H4 | Concurrent appends keep the chain valid; a held lock refuses | **VERIFIED** |
| H5 | 144 summary combinations are direction-consistent | **VERIFIED** |
| H6 | The secrets detector passes its fixtures and found nothing in history | **VERIFIED** |
| H7 | The frozen gate refuses a changed artifact | **VERIFIED** |
| H8 | Re-runs are byte-identical apart from run-time fields | **VERIFIED** |
| H9 | The 2017-2019 era shifts the open-water threshold by −0.137 | **VERIFIED** |
| H10 | Whether 2017-2019 was meant to be a reserved control | **UNKNOWN** — the owner's intent; a Phase 8 amendment is proposed, not applied |
| H11 | RECOVERY at WARNING reads as good news in machine-readable fields | **ASSUMED problematic** — proposed `direction` field, not applied |
| H12 | Phase 5/6/8 build scripts still write fixed paths | **VERIFIED** — pinned by hash, not yet converted |
| H13 | Whether an operator triages on severity alone | **UNKNOWN** — needs the review questions answered |

## 10. Verdict

> **PHASE 9 IS HARDENED.** Every known issue is proven fixed by a test that fails
> on the reconstructed pre-fix code, five further bugs of the same classes were
> found and fixed, and the process gap that allowed a cited file to be overwritten
> now has a gate that refuses the commit.

**Two things are deliberately not done, both recorded rather than silently
skipped:**

1. **The `direction` field is proposed, not applied.** It changes
   `payload_schema.json`, which is in the frozen manifest, so it needs its own
   version bump. Recommended before Phase 10.
2. **The 2017-2019 control question is escalated, not decided.** The artifacts
   show no reserved control, and the era shifts the open-water threshold by
   −0.137. That is the owner's call and requires a Phase 8 amendment.

**Before Phase 10:** adopt the `direction` amendment, answer the 2017-2019 control
question, name the recipients, and convert the remaining fixed-path build scripts
to run-id outputs.