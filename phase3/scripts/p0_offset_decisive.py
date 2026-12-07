"""Phase 3 Task 0c DECISIVE test: is the Feb-2022 step an ADDITIVE offset?

!! STATUS 2026-12-07: SUPERSEDED / NOT RUN TO COMPLETION.
   The 500x500 px remote COG reads made this too slow to finish (aborted
   after ~25 min with no output).  The question was answered instead from
   the chips already on disk, which is stronger evidence because it
   measures exactly the pixels the pipeline will consume:
     - p0_chip_offset_audit.py   (per-chip min/histogram)
     - p0_offset_perscene.py     (per-scene pooled p1, the adopted rule)
   Kept because the paired-acquisition check (discriminator 3) is still
   worth running later with a smaller window.  Do not cite this script as
   evidence until it has actually produced a log.

p0_offset_multiscene.py showed a ~+1000 DN step on 2022-02-02/12/27
(pb 04.00, earthsearch:boa_offset_applied=False) that reverses on
2022-03-04 (pb 04.00, flag=True).  A step of exactly one BOA offset is
either (a) the ESA +1000 encoding still present in the stored COG, or
(b) a genuine surface-brightness change, which would be multiplicative
and would not move the dark tail.

Three independent discriminators, all on the SAME fixed window
(500x500 px = 5 km, Bellandur envelope, native UTM 43N):

  1. Percentile shift  - an additive +1000 moves p1, p5, p50, p95 all by
     ~+1000.  A brightness change scales them and leaves p1 near zero.
  2. Dark-water floor  - deep/turbid water has low but positive DN.  If the
     stored value is R+1000, essentially NO pixel falls below ~1000.
     Count of pixels < 1000 is the cleanest single number in the test.
  3. Paired acquisition - the same physical overpass reprocessed under two
     baselines must agree after harmonisation.  We use 2021-12-19 which
     exists as both pb 03.01 (flag False) and pb 05.00 (flag True).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window
import pystac_client

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "phase3" / "data"
ES = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"

CX, CY, N = 788800.0, 1431600.0, 500          # Bellandur envelope, 5 km window
PCTS = (1, 2, 5, 25, 50, 75, 95, 99)

# scene_id -> (label, pb, flag) ; ids verified to exist in Earth Search
SCENES = [
    ("S2B_43PGQ_20220123_0_L2A", "pre-boundary clear"),
    ("S2B_43PGQ_20220202_0_L2A", "POST pb04.00 flag=False"),
    ("S2B_43PGQ_20220212_0_L2A", "POST pb04.00 flag=False"),
    ("S2B_43PGQ_20220227_0_L2A", "POST pb04.00 flag=False"),
    ("S2B_43PGQ_20220304_0_L2A", "POST pb04.00 flag=True"),
    ("S2B_43PGQ_20220309_0_L2A", "POST pb04.00 flag=True"),
    ("S2B_43PGQ_20220329_0_L2A", "POST pb04.00 flag=True"),
]


def read_win(item, key):
    with rasterio.open(item.assets[key].href) as src:
        r, c = src.index(CX, CY)
        return src.read(1, window=Window(c - N // 2, r - N // 2, N, N)).astype("float64")


def main() -> int:
    cat = pystac_client.Client.open(ES)
    print(f"# window {N}x{N} px at ({CX:.0f},{CY:.0f}) EPSG:32643  (Bellandur envelope)")
    print(f"# collection: {COLLECTION}\n")

    hdr = f"{'date':11} {'pb':6} {'flag':6} {'label':24} " + " ".join(f"p{p:<5}" for p in PCTS) + \
          f" {'<500':>6} {'<1000':>6} {'<1500':>6} {'min':>6}"
    print(hdr)
    print("-" * len(hdr))

    out = []
    for sid, label in SCENES:
        try:
            it = cat.get_item(sid, COLLECTION)
        except Exception as e:                                   # noqa: BLE001
            print(f"{sid}: FETCH FAILED {type(e).__name__}: {e}")
            continue
        p = it.properties
        pb = p.get("s2:processing_baseline")
        flag = p.get("earthsearch:boa_offset_applied")
        red = read_win(it, "red")
        red = red[red > 0]
        q = np.percentile(red, PCTS)
        n = red.size
        rec = {
            "scene_id": sid, "date": it.datetime.strftime("%Y-%m-%d"), "pb": pb,
            "boa_offset_applied": flag, "label": label,
            "percentiles": {f"p{k}": float(v) for k, v in zip(PCTS, q)},
            "frac_lt_500": float((red < 500).mean()),
            "frac_lt_1000": float((red < 1000).mean()),
            "frac_lt_1500": float((red < 1500).mean()),
            "min": float(red.min()), "n": int(n),
        }
        out.append(rec)
        print(f"{rec['date']:11} {pb:6} {str(flag):6} {label:24} " +
              " ".join(f"{v:<6.0f}" for v in q) +
              f" {rec['frac_lt_500']*100:5.1f}% {rec['frac_lt_1000']*100:5.1f}% "
              f"{rec['frac_lt_1500']*100:5.1f}% {rec['min']:6.0f}")

    # ---- discriminator summary ----
    print("\n# DISCRIMINATOR 1+2: compare flag=False Feb scenes against flag=True Mar scenes")
    g = {r["date"]: r for r in out}
    for f_date, t_date in [("2022-02-02", "2022-03-04"), ("2022-02-12", "2022-03-09"),
                           ("2022-02-27", "2022-03-29")]:
        if f_date in g and t_date in g:
            a, b = g[f_date], g[t_date]
            sh = {k: a["percentiles"][k] - b["percentiles"][k] for k in a["percentiles"]}
            print(f"\n  {f_date}(flag=False) - {t_date}(flag=True), percentile shift:")
            print("    " + "  ".join(f"{k}:{v:+.0f}" for k, v in sh.items()))
            print(f"    frac<1000 : {a['frac_lt_1000']*100:.1f}%  vs  {b['frac_lt_1000']*100:.1f}%")
            print(f"    min DN    : {a['min']:.0f}  vs  {b['min']:.0f}")

    print("\n# DISCRIMINATOR 3: same acquisition, two processing baselines (2021-12-19)")
    try:
        d1 = cat.get_item("S2B_43PGQ_20211219_0_L2A", COLLECTION)
        d2 = cat.get_item("S2A_43PGQ_20211219_0_L2A", COLLECTION)
        for it in (d1, d2):
            r = read_win(it, "red"); r = r[r > 0]
            print(f"  {it.id:28} pb={it.properties.get('s2:processing_baseline'):6} "
                  f"flag={str(it.properties.get('earthsearch:boa_offset_applied')):6} "
                  f"p50={np.median(r):7.0f}  min={r.min():6.0f}  frac<1000={(r<1000).mean()*100:5.1f}%")
    except Exception as e:                                        # noqa: BLE001
        print(f"  paired acquisition unavailable: {type(e).__name__}: {e}")

    (DATA / "offset_decisive.json").write_text(json.dumps(
        {"window": {"centre": [CX, CY], "size": N, "crs": "EPSG:32643"},
         "collection": COLLECTION, "results": out}, indent=1))
    print(f"\nsaved -> {DATA / 'offset_decisive.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
