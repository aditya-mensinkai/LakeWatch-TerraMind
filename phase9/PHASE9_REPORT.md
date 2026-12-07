# PHASE 9 REPORT — output layer

**Status: COMPLETE. Verdict: READY FOR THE PHASE 10 BACKTEST; NOT READY FOR A
SHADOW PERIOD UNTIL RECIPIENTS EXIST.**
Built 2026-12-08. Claims are **VERIFIED / ASSUMED / UNKNOWN**.

---

## 1. Preconditions — 13/13 blocking checks pass

`scripts/p9_preconditions.py` → `data/preconditions.json`.

| check | result |
|---|---|
| `PHASE8_REPORT.md` verdict | `READY FOR PHASE 9, NOT VALIDATED` |
| rules config version | 1.0.0 |
| rules unchanged since freezing | `c7d4d41d…` recorded **and** current |
| rules document unchanged | `c99981ca…` recorded **and** current |
| registry v3.0.0, observation table, embedding store, Phase 5 baseline, Phase 8 layer | all present |
| no credentials in `phase9/` | scan clean |

*The secrets check failed on its first run, then again once the delivery config
used the word "smtp". Both were the detector's fault, not the repository's — the
pattern matched its own vocabulary. It now looks for a credential **assigned a
value** or embedded in a URL, which is what a leaked credential actually looks
like.*

## 2. Schema

`payload_schema.json` **v1.0.0**, JSON Schema draft 2020-12, `additionalProperties:
false`. Every one of the five payloads produced validates against it, and a
payload with a required field removed is rejected by the test suite.

Every payload carries: alert id, lake, acquisition in UTC **and** local
(`Asia/Kolkata`), season, status and severity, the rules that fired with their
evidence, headline metrics **with a 95% interval**, the baseline comparison, data
age, scene id, cloud and artifact flags, confidence, affected areas, links to
geometry and quick looks, and **the versions of rules, baseline, recipe, model,
registry and schema** with the rules SHA-256.

**A payload is emitted for every run**, including `NO_ALERT` and `NO_DATA`, so a
silent day is distinguishable from a broken pipeline.

**No cause is ever stated.** `recommended_actions` are suggestions to *inspect*
and come from a table in `payloads.py` that the authority can replace. A test
asserts the words sewage, hyacinth, encroachment and pollution appear in no
payload.

**`limitations` always carries the four required statements** — uncalibrated
fractions, vegetation-like wording, 160 m resolution, probe unavailable — and a
test asserts all four.

## 3. Geometry

Per alert: token footprints as GeoJSON in **EPSG:4326 and EPSG:32643**, a
dissolved polygon per affected area, and the inflow/outlet monitor polygons with
their clear-pixel coverage.

**Validation is real, not nominal:** polygon validity, plausible area, containment
in the lake envelope, axis order, and CRS. **A ten-token round trip** maps each
flagged token back to the same chip, row and column through the registry, and
every written file is re-opened with an **independent reader** (GeoPandas) rather
than our own writer.

*The first implementation called `.is_valid` on a GeoJSON **dict** and failed
every geometry stage; caught because the stage log recorded an error instead of
the payload claiming success.*

## 4. Quick looks

Sentinel-2 true colour and false colour side by side, the flagged 160 m tokens
outlined in yellow with a dark halo (so the outline reads on both dark water and
bright vegetation, and does not rely on colour alone), a 500 m scale bar, date,
scene id, cloud fraction, a legend, a trend strip of the last six observations
with the 95% interval, and the Copernicus attribution burned into the image.

Sizes are **tens of kB** and images are ~1000 px wide — readable at phone width.

**No proprietary imagery and no hidden metadata.** Every pixel comes from a Phase
3 chip (Sentinel-2 L2A). Matplotlib silently writes a `Software` text chunk into
every PNG; the renderer now **re-encodes through PIL to strip all ancillary
chunks**, and a test re-opens the files and fails if any survive.

## 5. Lifecycle

States: `NEW`, `UPDATED`, `ONGOING`, `RESOLVED`, `SUPERSEDED`, `NO_DATA`,
`PENDING`.

**Two keys, deliberately.** `event_key` = lake + rule is the **lifecycle**
identity and is stable *across dates*; `dedup_key` = lake + date + rule is the
**per-run** identity. The first version folded the date into the lifecycle key,
which made every day a new event and made `ONGOING` and `UPDATED` unreachable —
a unit test caught it.

Behaviour verified by test:

* **re-running a day** updates the record, never duplicates it;
* a **scene reprocessed under a newer processing baseline** is the same event;
* **out-of-order arrival** does not fork an event;
* a **severity change** yields `UPDATED`; a day without the rule holds the event
  open once and resolves it on the second quiet run (**hysteresis** — one quiet
  observation is not a resolution);
* **`NO_DATA` never resolves an open event** — not seeing the lake is not evidence
  that the condition ended;
* **rate limits** (3/day, 10/week) suppress notifications and mark them
  `rate_limited` rather than silently dropping them.

Notification policy: `NEW`, severity change, `RESOLVED`, plus a weekly digest.
`ONGOING` never re-notifies.

Both the alert ledger and the feedback ledger are **append-only and
hash-chained**; a test edits a record and confirms the chain detects it.

## 6. Delivery — everything outbound is DISABLED

`delivery_config.json` v1.0.0: `file_output` and `static_html` **enabled**;
`email`, `webhook` and `dashboard` **disabled**, each marked
`requires_owner_approval: true`. **No credentials are stored in the repository**;
the config says so explicitly, and a test asserts no send path exists in the
runner (`smtplib`, `requests.post`, `urlopen` are all absent).

`run_once` defaults to `dry_run=True` and a test asserts the default.

**Recipients: UNKNOWN.** No person is named, so an alert currently has nowhere to
go. **Language: UNKNOWN** — Kannada has not been requested, and the plain-language
summary is the part worth translating first.

## 7. Human-readable summaries — and the errors the check caught

Five lines: what changed, where and how much, how sure, what is *not* claimed,
what to check. A jargon scan and a claims check run on every one.

**The first summaries were wrong in three ways, and the read-aloud review caught
all three:**

1. **A RECOVERY said "the water receded and stayed receded"** — the exact
   opposite of a recovery. Wording is now tied to the direction of the change.
2. **A `NO_ALERT` said "nothing unusual" while reporting 0% open water.** Correct
   in this regime — Bellandur is normally covered — but it reads as a
   contradiction. It now says *"the lake is normally mostly covered around this
   time of year, so this is its expected state."*
3. **A `PENDING` said "nothing unusual"** when it had decided nothing. It now
   says *"no confident call"* and *"nothing has been decided either way."*

Jargon removed and checked: MNDWI, NDVI, FAI, SCL, drift, embedding, token, core,
hysteresis, L2A, BOA, CI, p90 → plain equivalents in `summary.py:JARGON`. The
claims check confirms every number in a summary is traceable to the payload and
flags causal language.

`RECIPIENT_GUIDE.md` is the one-page "how to read this" for recipients, including
what the system cannot see.

## 8. Feedback and audit

Feedback schema v1.0.0: alert id, responder, date, verdict
(`confirmed` / `false_alarm` / `already_known` / `cannot_tell`), what was seen,
location, optional photo, notes, and a `provenance` tag
(`human_field` / `human_desk`) so field observations are never silently merged
with desk review.

**Feedback never retunes rules.** The module imports nothing from the rules
config, and a test hashes `rules_config.json` before and after a feedback run and
asserts it is unchanged. Reviews are monthly, by a named reviewer — **currently
UNKNOWN**.

**Selection bias, stated where it cannot be missed:** feedback arrives only for
alerts that were sent, so a feedback-based number is precision **on alerted
items**, never an accuracy and never a base rate. `sampling_plan()` describes how
to sample quiet periods (4 random non-alert dates per month, stratified by season,
desk-checked) to estimate the false-**negative** rate, which feedback alone can
never provide.

The immutable alert history keeps suppressed, rate-limited and pending decisions
**with their reasons**, for audit and for Phase 10.

## 9. The five illustrative samples

`data/samples.json`, `out/index.html`. **Every one is marked "ILLUSTRATIVE
REPLAY, NOT VALIDATION"** in the payload (`illustrative: true`,
`illustrative_label`), in the HTML banner, and here. All are drawn from the
baseline-fitting period; no held-out date and no dated Phase 0 event is used.

| kind | date | severity | status | confidence |
|---|---|---|---|---|
| NO_ALERT | 2021-02-02 | NO_ALERT | NO_ALERT | high |
| WATCH | 2019-02-18 | WATCH | NEW | medium |
| RECOVERY | 2022-10-25 | WARNING | NEW | high |
| NO_DATA | 2021-08-15 | NO_DATA | NO_DATA | low |
| PENDING | 2020-01-29 | NO_ALERT | PENDING | low |

**Five review questions for a lake official** are in `samples.json` and rendered
at the foot of `index.html`: what would you do with this; does the phrase match
what you would call it; what is missing before acting; which panel is confusing;
how fast and in what form would this need to reach you.

## 10. Tests — 25/25 pass

`scripts/p9_tests.py`: schema validation and rejection, the four limitation
statements, no-cause, illustrative markers, idempotence, date-keyed dedup,
out-of-order/reprocessed scenes, severity change → `UPDATED`, hysteresis
resolution, rate limiting, geometry validity + independent read + ten-token round
trip + axis order, quick-look cleanliness and phone readability, attribution
present, **no proprietary imagery anywhere in the outputs**, dry-run default, no
send path, delivery defaults, no credentials, summary jargon and claims, the
five-line rule, feedback immutability, and both ledger chains.

## 11. ASSUMED / UNKNOWN

| # | item | label |
|---|---|---|
| C1 | Schema, geometry and lifecycle behave as the tests describe | **VERIFIED** |
| C2 | Quick looks are Sentinel-2 only, with no hidden metadata | **VERIFIED** |
| C3 | Open-water fractions in the payload are calibrated | **UNKNOWN** — they are index-derived and uncalibrated (Phase 8 B11) |
| C4 | Recipients, response window, language | **UNKNOWN** — none set |
| C5 | Feedback reviewer and cadence owner | **UNKNOWN** — cadence set, person not named |
| C6 | Inflow/outlet zone geometry | **ASSUMED** — provisional token-union polygons; zones read as vegetation in every baseline season-year |
| C7 | Rate limits 3/day, 10/week | **ASSUMED** — no stakeholder value supplied |
| C8 | "About five lines" is the right length for a recipient | **ASSUMED** — needs the review questions answered |
| C9 | The 90-day transient window for `RESOLVED` | **ASSUMED** — inherited from Phase 8's replay definition |
| C10 | Licensing of any future human label derived from proprietary reference imagery | **UNRESOLVED** — carried from Phase 7; the quick looks themselves use only Sentinel-2 |

**Privacy:** the outputs contain no personal data. Scene ids, dates and lake
geometry are public satellite and OpenStreetMap/JRC-derived metadata.

## 12. Verdict

> **READY FOR THE PHASE 10 BACKTEST. NOT READY FOR A SHADOW PERIOD UNTIL
> RECIPIENTS EXIST.**

The output layer is complete, versioned, tested and safe by default. Payloads
validate, geometry is checked by an independent reader and a round trip, quick
looks carry only Sentinel-2 imagery with attribution and no hidden metadata,
lifecycle behaviour is proven on replays and out-of-order arrivals, and nothing
can leave the machine without an explicit per-run approval.

**What must happen before a shadow period:**

1. **Name the recipients** and the response window. An alert with no recipient is
   a log line, not a warning system.
2. **Approve delivery** explicitly, per channel. `email`, `webhook` and
   `dashboard` ship disabled and must stay that way until then.
3. **Answer the five review questions** with a lake official — the wording has
   already been wrong three times, and only a recipient can say whether it is
   right now.
4. **Name the feedback reviewer** and the baseline-review approver from Phase 8.
5. **Resolve the reference-imagery licensing question** before any human label
   derived from proprietary imagery is published (Phase 7 Amendment 1).

**What is safe to do now:** run Phase 10 on the held-out period using these
outputs, because nothing here is sent anywhere and the illustrative marker keeps
replay samples from being mistaken for validation.