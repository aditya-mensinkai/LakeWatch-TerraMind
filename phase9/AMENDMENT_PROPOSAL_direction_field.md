# AMENDMENT PROPOSAL — add `direction` to the payload schema

**Status: PROPOSED, NOT APPLIED.** Phase 8's rules and the frozen v1.0.0 plan files
are untouched. This changes only the Phase 9 payload schema, which is Phase 9's
own artifact and is versioned separately.

Raised by Phase 9 hardening Task 3c.

---

## 1. The problem

A **RECOVERY is good news and is emitted at severity `WARNING`.** The severity
ladder is

```
NO_ALERT  <  WATCH  <  WARNING  <  CRITICAL
```

and `WARNING` means "something is wrong" to almost every recipient and every
alerting convention. Phase 8's frozen config maps a sustained transition to a
**wetter** state to `WARNING` (rule `R-11`), and a transition to a **drier** state
to `CRITICAL` (`R-10`). Both are on one urgency scale that carries no direction.

**Could a recipient read a recovery as bad news? Yes, by three routes:**

| route | what happens |
|---|---|
| **triaging by severity** | a recovery sits above `WATCH`; someone triaging "warnings first" opens a good-news item as if it were a problem |
| **dashboards sorting by severity** | a recovery is ranked above routine observations, and above nothing else, so it is visually indistinguishable in ordering from a slow deterioration at the same level |
| **digests and summaries** | the digest prints `status  severity  rule` with no direction column; a line reading `NEW  WARNING  R-11` conveys nothing about which way the lake moved |

The *prose* summary is unambiguous — it now says "More open water appeared and
stayed" — but the machine-readable fields a downstream system routes on are not.
An operator who never reads the prose is the case this proposal is about.

## 2. Why not just change the severity

Changing `R-11` from `WARNING` to `NO_ALERT` or to a new `INFO` level would edit
frozen Phase 8 rules, and severity genuinely does carry **urgency**: a recovery
is worth someone's attention, just not alarm. Overloading one field with both
urgency and direction is the actual fault. So: keep severity, add direction.

## 3. Proposed change — payload schema 1.0.0 → 1.1.0

Add a required `direction` field to the payload and to each fired rule.

```diff
--- phase9/payload_schema.json   (version 1.0.0)
+++ phase9/payload_schema.json   (version 1.1.0)
@@ properties
   "severity": {"enum": ["NO_ALERT", "WATCH", "WARNING", "CRITICAL", "NO_DATA"]},
+  "direction": {
+   "enum": ["IMPROVING", "DEGRADING", "NEUTRAL", "UNKNOWN"],
+   "description": "Which way the lake moved. Separate from severity, which
+                   carries urgency. IMPROVING = more open water. DEGRADING =
+                   less. NEUTRAL = no change reported. UNKNOWN = not a lake
+                   observation (system health) or no data."
+  },
@@ rules_fired.items.properties
      "severity": {"enum": ["NO_ALERT", "WATCH", "WARNING", "CRITICAL",
                            "NO_DATA"]},
+     "direction": {"enum": ["IMPROVING", "DEGRADING", "NEUTRAL", "UNKNOWN"]},
@@ required
-   "severity", "acquisition", "scene", "rules_fired", "metrics",
+   "severity", "direction", "acquisition", "scene", "rules_fired", "metrics",
```

### 3.1 The mapping, stated so it cannot drift

| rule | severity (unchanged) | **direction** |
|---|---|---|
| `R-10` RELAPSE (drying) | `CRITICAL` | **`DEGRADING`** |
| `R-11` RECOVERY (wetting) | `WARNING` | **`IMPROVING`** |
| `R-12` DEVIATION (unexplained) | `WATCH` | `UNKNOWN` |
| `R-01` STATE_UPDATE | `NO_ALERT` | `NEUTRAL` |
| `R-30` NO_DATA / STALE | `NO_DATA` | `UNKNOWN` |
| `R-31` REGIME_REVIEW | `WATCH` | `UNKNOWN` |
| system health | any | `UNKNOWN` |

### 3.2 What must change with it

1. `payloads.build_payload` sets `direction` from the highest-severity fired
   rule's mapping; a payload with no rule fired is `NEUTRAL`.
2. The static HTML and any future dashboard **colour and group by `direction`,
   and sort by `severity` within each direction**, so a recovery is never
   presented as a problem.
3. The digest gains a direction column:
   `2022-10-25  NEW  WARNING  R-11  IMPROVING`.
4. `RECIPIENT_GUIDE.md` explains the two axes in one sentence.
5. A test asserts the mapping: every `R-10` payload is `DEGRADING`, every `R-11`
   payload is `IMPROVING`, and no rule's direction is inferred from its severity.

## 4. Backwards compatibility and cost

* Payloads already written under 1.0.0 remain valid **for 1.0.0**; the schema
  version is in every payload, so a reader can branch.
* `schema.version` goes to `1.1.0`; `payloads.versions()` already reports the
  schema version, so no other lineage field changes.
* No Phase 8 artifact changes. No alert re-issued. A re-run produces the same
  alert ids.
* Downstream cost: one enum field, one mapping table, one extra digest column.

## 5. Recommendation

**Adopt before Phase 10 starts**, while nothing has been delivered to anyone. It
costs one field now and is awkward to retrofit once recipients have learned to
read `WARNING` as "bad".

**Not applied in this pass**, because the payload schema is cited by
`frozen_manifest.json` and changing it invalidates that entry; it should go in
with its own version bump and its own test, alongside the recipient-facing
changes it implies.