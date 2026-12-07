# Phase 3 / Task 0 — offset decision and evidence

Date: 2026-12-07. Supersedes the Task 0 conclusion recorded 2026-12-03.
Recipe bumped **v2.1.0 → v2.2.0**.

Primary source: **Earth Search (Element84), collection `sentinel-2-l2a`** (see
§4 for the collection question).

---

## 1. What was recorded before, and why it was wrong

The 2026-12-03 finding was:

> "Earth Search COGs store raw uint16 = reflectance*10000 (no-offset) for ALL
> scenes regardless of processing baseline. Harmonisation rule:
> harmonised_DN = raw_uint16 always."

It was based on **one** pre-2022 / post-2022 scene pair
(`S2B_43PGQ_20220103` vs `S2B_43PGQ_20230128`), both of which happen to be
offset-free. Both scenes in that pair sit in the majority convention, so the
test could not see the minority. `scene_pipeline.py` then hardcoded
`BOA_OFFSET = 0` (line 69) and cut 1488 chips on that basis.

The rule is wrong for a minority of scenes.

## 2. Evidence chain

### 2.1 Metadata is internally inconsistent and cannot decide

| signal | pb < 04.00 | pb ≥ 04.00, flag `False` | pb ≥ 04.00, flag `True` |
|---|---|---|---|
| `earthsearch:boa_offset_applied` | `False` (250) | `False` (22) | `True` (414) |
| declared `raster:bands.offset` | `0` | `-0.1` | `-0.1` |
| **empirical verdict** | no offset (250) | **4 offset / 18 no offset** | no offset (414) |

The 22 `pb ≥ 04.00, flag=False` scenes split both ways, so the flag has no
predictive power there. The declared offset is `-0.1` for all 436
`pb ≥ 04.00` scenes, including the 4 that genuinely carry it — also useless
as a discriminator.

### 2.2 Chip histograms show an additive +1000 on four dates

B04 distributions over the identical chip `BEL_001_000` (50 176 px of urban +
lake, same ground every date):

| date | p1 | p5 | p50 | p95 | **min** | % px < 1000 |
|---|---|---|---|---|---|---|
| 2022-01-23 | 251 | 291 | 633 | 1666 | 139 | 77.3 % |
| **2022-02-02** | **1217** | **1281** | **1730** | **2848** | **1147** | **0.0 %** |
| **2022-02-12** | **1237** | **1289** | **1770** | **2997** | **1120** | **0.0 %** |
| **2022-02-27** | **1234** | **1297** | **1880** | **3240** | **1092** | **0.0 %** |
| 2022-03-04 | 251 | 322 | 959 | 2335 | 95 | 52.6 % |
| 2022-03-14 | 375 | 446 | 1090 | 2266 | 283 | 44.0 % |

p1, p5, p50 and p95 all move together by ≈ +1000 and back — the signature of
an **additive** offset, not a brightness change (which would scale the
histogram and leave the dark tail near zero). The `min` column is decisive:
a 2.24 km chip of mixed land cover with **no pixel below ~1090 DN** cannot be
surface reflectance. Shadows and water always exist.

### 2.3 Per-scene rule and the measured margin

Pooling **all** of a scene's chips (~300 000 px) removes single-bright-chip
false positives:

```
OFFSET PRESENT  iff  p1(B04) >= 1000 DN  AND  frac(B04 < 500 DN) <= 0.001
```

| verdict | scenes | min p1 | median p1 | max p1 |
|---|---|---|---|---|
| OFFSET_ABSENT | 244 | 1 | 233 | **902** |
| OFFSET_PRESENT | **4** | **1199** | 1216 | 1332 |

**Gap 297 DN**, threshold 98 DN above the highest clean scene. The clean tail
above 600 DN is genuinely bright dry-season imagery (2018-03, 2019-03,
2021-04) — all `pb < 04.00`, and therefore incapable of carrying the offset,
since `BOA_ADD_OFFSET` was introduced *with* baseline 04.00 on 2022-01-25.

### 2.4 The four affected scenes

| date | scene_id | pb | flag | declared offset | pooled p1 |
|---|---|---|---|---|---|
| 2022-02-02 | `S2B_43PGQ_20220202_0_L2A` | 4.00 | False | −0.1 | 1217 |
| 2022-02-12 | `S2B_43PGQ_20220212_0_L2A` | 4.00 | False | −0.1 | 1216 |
| 2022-02-17 | `S2A_43PGQ_20220217_0_L2A` | 4.00 | False | −0.1 | 1332 |
| 2022-02-27 | `S2A_43PGQ_20220227_0_L2A` | 4.00 | False | −0.1 | 1199 |

## 3. Decision (written into PREPROCESSING_RECIPE.md §3.1, recipe v2.2.0)

```
if scene carries the un-removed offset:  harmonised_DN = raw_uint16 - 1000
else:                                    harmonised_DN = raw_uint16
```

The offset is decided **per scene, empirically**, never from the date and
never from the flag alone. The flag and the declared offset are recorded for
audit on every scene but are not authoritative.

## 4. Collection question (your condition 2)

**Using `sentinel-2-l2a`** (the legacy Earth Search collection), and **not
mixed** with `sentinel-2-c1-l2a` in this baseline.

- Coverage of tile 43PGQ 2017-01 → present: **VERIFIED**. The inventory holds
  687 scenes from 2017-01-14 to 2026-11-28, all `sentinel-2-l2a`.
- The c1 collection exists and also covers 2015-06-27 → present, but its
  items **lack** `earthsearch:boa_offset_applied` entirely (checked on three
  sampled c1 items) and declare `raster:bands offset=-0.1`. Mixing the two
  would mix two different harmonisation contracts, so we do not.

## 5. Impact on the existing Phase 3 artefacts

- **24 chips are ~1000 DN too bright** — 4 scenes × (3 Bellandur + 3
  Varthur). All four scenes are in the **baseline window (Oct–Feb)** and all
  four were ACCEPTed.
- **2 chip files are corrupt** and unreadable:
  `chips/bellandur/BEL_000_000/BEL_000_000_20250412.tif`,
  `chips/bellandur/BEL_001_000/BEL_001_000_20250412.tif` (GDAL
  `ZIPDecode:Decoding error at scanline 13`). They were still written into
  `observation_table.csv`, so the table currently claims chips that cannot be
  read back.
- `scene_pipeline.py` still hardcodes `BOA_OFFSET = 0` and stamps
  `boa_offset_rule="harmonised_DN=raw_uint16"` as a constant string on every
  row, so the observation table does not record the per-scene decision.

## 6. Evidence files

| file | what it shows |
|---|---|
| `logs/task0_rerun_2026-12-07.log` | the original single-pair test re-run, output persisted |
| `logs/p0_offset_multiscene.log` | 27 scenes across the boundary; shows the Feb step |
| `logs/p0_chip_offset_audit.log` | all 1488 chips, per-chip min/histogram |
| `logs/p0_offset_perscene.log` | the adopted per-scene rule and its margin |
| `data/offset_perscene.csv` | per-scene verdicts for all 687 scenes |
| `data/chip_offset_audit.csv` | per-chip verdicts for all 1488 chips |

## 7. Open item requiring a human decision

14 `pb ≥ 04.00` scenes have `flag=False` (which naively implies "offset
present") but **empirically clean data** (p1 1–362 DN, i.e. dark pixels exist
and the radiometry is fine). They include the Jan–Mar 2025 baseline scenes.
The empirical measurement is unambiguous, so the data is usable; but the
metadata contradicts it. Under your rule ("disagreement means UNKNOWN or
REJECT, never a guess") these should be downgraded. They are currently kept
and only flagged. See the report for the options.
