"""Phase 7 — simulation-based power estimate for the paired comparison.

The question this answers, before any label exists: how big a difference between
two predictors can the frozen design actually detect?

Design decisions implemented here (all stated so they can be argued with):

* **Endpoint**: per-token absolute error in the open-water fraction,
  `|predicted - human|`.  The comparison is PAIRED: the same token scored by two
  predictors, so the estimand is the mean paired difference.
* **Token-level analysis, block-clustered bootstrap.**  Tokens are NOT averaged
  within a block first (with ~7 tokens per block that throws away most of the
  data and makes each block's number very noisy).  Instead every token
  contributes, and the resampling unit is the DATE BLOCK.
* **Blocks are counterfactual units.**  Nothing here redefines blocks to be
  smaller; the block count is whatever the reference imagery supports (see
  `p7_reference_ceiling.py`), and the simulation sweeps that count.
* **What is assumed**: the paired difference has a block-level random effect.
  `d_i = delta + u_block(i) + e_i`.  Nothing about delta is assumed; the noise
  structure is, and it is swept rather than fixed, because the true ICC of a
  *paired difference* is not measurable without labels and is plausibly LOWER
  than the ICC of the raw fraction (both predictors see the same token).

Outputs: phase7/data/power_simulation.json, power_curves.csv,
         power_by_block_count.csv, figures/p7_power.png
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "phase7" / "data"
FIGS = ROOT / "phase7" / "figures"
DATA.mkdir(parents=True, exist_ok=True)
FIGS.mkdir(parents=True, exist_ok=True)

SEED = 20261208
S_SIMS = 1000
B_BOOT = 400
ALPHA = 0.05

# The minimum effect of practical interest.  A 0.05 reduction in mean absolute
# error on the open-water fraction (5 percentage points) is the smallest gain
# that would justify carrying a heavier pipeline than the index rules.  ASSUMED.
MEPI = 0.05

SIGMAS = [0.08, 0.12, 0.16, 0.20]        # within-block SD of the paired diff
DELTAS = [0.02, 0.05, 0.08, 0.12]
ICC_SWEEP = [0.00, 0.10, 0.28, 0.50]     # 0.28 = measured on the raw fraction


def layout(split: str | None) -> tuple[np.ndarray, np.ndarray]:
    """Block sizes for a design, from the frozen split.  Returns (names, sizes)."""
    sa = pd.read_csv(ROOT / "phase6" / "data" / "split_assignment.csv")
    d = sa[sa.lake == "bellandur"]
    if split is not None:
        d = d[d.split == split]
    g = d.groupby("block").size()
    return g.index.to_numpy(), g.to_numpy()


def power_curve(sizes: np.ndarray, sigma: float, icc: float, delta: float,
                rng: np.random.Generator, s_sims: int = S_SIMS,
                b_boot: int = B_BOOT) -> float:
    """Power of the paired block-clustered bootstrap at this delta."""
    K, n_k = len(sizes), sizes
    n_tot = n_k.sum()
    tau2 = (icc / (1 - icc)) * sigma**2 if icc > 0 else 0.0
    block_ids = np.repeat(np.arange(K), n_k)
    rej = 0
    step = max(1, s_sims // 5)
    for s0 in range(0, s_sims, step):
        m = min(step, s_sims - s0)
        u = rng.normal(0, np.sqrt(tau2), size=(m, K))
        # draw per-token noise once, then add the block effect
        e = rng.normal(0, sigma, size=(m, n_tot))
        d = delta + u[:, block_ids] + e
        bsum = np.zeros((m, K))
        np.add.at(bsum, (np.repeat(np.arange(m), n_tot), np.tile(block_ids, m)), d.ravel())
        idx = rng.integers(0, K, size=(m, b_boot, K))
        tot = np.take_along_axis(
            bsum[:, None, :].repeat(b_boot, axis=1), idx, axis=2).sum(axis=2)
        cnt = n_k[idx].sum(axis=2)
        means = tot / cnt
        lo = np.percentile(means, 100 * ALPHA / 2, axis=1)
        hi = np.percentile(means, 100 * (1 - ALPHA / 2), axis=1)
        rej += int(((lo > 0) | (hi < 0)).sum())
    return rej / s_sims


def mde(sizes, sigma, icc, rng, target=0.80, lo=0.01, hi=0.40) -> float:
    """Smallest delta reaching `target` power, by bisection."""
    for _ in range(9):
        mid = (lo + hi) / 2
        p = power_curve(sizes, sigma, icc, mid, rng, s_sims=400, b_boot=250)
        if p < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def main() -> int:
    rng = np.random.default_rng(SEED)
    _, s_val = layout("VALIDATION")
    _, s_test = layout("TEST")
    _, s_all = layout(None)
    print("=== frozen designs (Bellandur blocks from the split manifest) ===")
    for nm, s in (("VALIDATION", s_val), ("TEST", s_test), ("pooled V+T", s_all)):
        print(f"  {nm:11s} blocks {len(s):3d}  tokens {int(s.sum()):4d}  "
              f"median tokens/block {np.median(s):.0f}")

    # measured ICC of the raw fraction within block, as a PROXY.
    # `block` lives in split_assignment.csv, not in the sample frame.
    sf = pd.read_parquet(ROOT / "phase6" / "data" / "sample_frame.parquet")
    sa = pd.read_csv(ROOT / "phase6" / "data" / "split_assignment.csv")
    sf = sf.merge(sa[["kit_id", "block"]], on="kit_id", how="left")
    bel = sf[(sf.lake == "bellandur")].copy()
    gm = bel.open_water_frac.mean()
    g = bel.groupby("block").open_water_frac
    keep = g.size()[g.size() > 1].index
    b2 = bel[bel.block.isin(keep)]
    gg = b2.groupby("block").open_water_frac
    mbar = gg.size().mean()
    msb = gg.mean().sub(gm).pow(2).mul(gg.size()).sum() / (b2.block.nunique() - 1)
    msw = gg.var(ddof=1).mul(gg.size() - 1).sum() / (len(b2) - b2.block.nunique())
    icc_raw = float(np.clip((msb - msw) / (msb + (mbar - 1) * msw), 0, 1))
    print(f"\n  PROXY: ICC of the raw open-water fraction within block = "
          f"{icc_raw:.3f}  (mean {mbar:.1f} tokens/block)")
    print(f"  ASSUMED: the ICC of a PAIRED DIFFERENCE is plausibly lower than "
          f"this, because both predictors see the same token, so the sweep "
          f"covers {ICC_SWEEP}.")

    # ---- power at the MEPI, three designs, ICC sweep --------------------
    rows = []
    print(f"\n=== power at the MEPI (delta = {MEPI} absolute MAE reduction) ===")
    print(f"{'design':12s} {'ICC':>5s} " + " ".join(f"sd={s:.2f}" for s in SIGMAS))
    for nm, sizes in (("VALIDATION", s_val), ("TEST", s_test), ("pooled", s_all)):
        for icc in ICC_SWEEP:
            ps = [power_curve(sizes, sg, icc, MEPI, rng) for sg in SIGMAS]
            print(f"{nm:12s} {icc:5.2f} " + " ".join(f"{p:7.3f}" for p in ps))
            for sg, p in zip(SIGMAS, ps):
                rows.append({"design": nm, "blocks": len(sizes),
                             "tokens": int(sizes.sum()), "icc": icc,
                             "sigma": sg, "delta": MEPI, "power": p})
    pd.DataFrame(rows).to_csv(DATA / "power_curves.csv", index=False)

    # ---- minimum detectable effect at 80% power ------------------------
    print(f"\n=== minimum detectable effect at 80% power (delta) ===")
    mrows = []
    print(f"{'design':12s} {'ICC':>5s} " + " ".join(f"sd={s:.2f}" for s in SIGMAS))
    for nm, sizes in (("VALIDATION", s_val), ("TEST", s_test), ("pooled", s_all)):
        for icc in ICC_SWEEP:
            ds = [mde(sizes, sg, icc, rng) for sg in SIGMAS]
            print(f"{nm:12s} {icc:5.2f} " + " ".join(f"{d:7.3f}" for d in ds))
            for sg, d in zip(SIGMAS, ds):
                mrows.append({"design": nm, "blocks": len(sizes), "icc": icc,
                              "sigma": sg, "mde_80pct": d})
    pd.DataFrame(mrows).to_csv(DATA / "power_mde.csv", index=False)

    # ---- what the reference-imagery ceiling implies --------------------
    print("\n=== power as a function of how many blocks reference imagery "
          "actually supports ===")
    print("  (tokens per block held at the frozen split's median of 5,")
    print("   ICC = 0.10, sigma = 0.12)")
    br = []
    ks = [3, 5, 8, 12, 19, 29, 48]
    for k in ks:
        sizes = np.full(k, 5)
        p = power_curve(sizes, 0.12, 0.10, MEPI, rng)
        d = mde(sizes, 0.12, 0.10, rng)
        br.append({"blocks": k, "tokens": int(sizes.sum()),
                   "power_at_MEPI": p, "mde_80pct": d})
        print(f"  {k:3d} blocks ({k*5:4d} tokens): power at MEPI {p:.3f}   "
              f"80%-power MDE {d:.3f}")
    pd.DataFrame(br).to_csv(DATA / "power_by_block_count.csv", index=False)

    # ---- figure ---------------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4))
    pc = pd.DataFrame(rows)
    for nm, c in (("VALIDATION", "tab:blue"), ("TEST", "tab:orange"),
                  ("pooled", "tab:green")):
        s = pc[(pc.design == nm) & (pc.icc == 0.10)].sort_values("sigma")
        axes[0].plot(s.sigma, s.power, marker="o", color=c,
                     label=f"{nm} ({int(s.blocks.iloc[0])} blocks)")
    axes[0].axhline(0.80, color="crimson", ls="--", lw=1, label="80% power")
    axes[0].set_xlabel("within-block SD of the paired difference")
    axes[0].set_ylabel("power")
    axes[0].set_title(f"Power at the MEPI ({MEPI} MAE reduction), ICC = 0.10",
                      fontsize=9)
    axes[0].legend(fontsize=8); axes[0].grid(alpha=0.25)
    bb = pd.DataFrame(br)
    axes[1].plot(bb.blocks, bb.power_at_MEPI, marker="o", color="tab:purple")
    axes[1].axhline(0.80, color="crimson", ls="--", lw=1)
    axes[1].set_xlabel("independent date blocks with reference imagery")
    axes[1].set_ylabel("power at the MEPI")
    axes[1].set_title("The block count is capped by reference imagery", fontsize=9)
    axes[1].grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(FIGS / "p7_power.png", dpi=115)
    plt.close(fig)

    (DATA / "power_simulation.json").write_text(json.dumps({
        "seed": SEED, "sims": S_SIMS, "bootstrap_reps": B_BOOT,
        "endpoint": "per-token absolute error in open-water fraction (paired)",
        "mepi": MEPI,
        "mepi_is": "ASSUMED: a 0.05 reduction in MAE is the smallest gain that "
                   "would justify a heavier pipeline than the index rules",
        "designs": {"VALIDATION": {"blocks": len(s_val), "tokens": int(s_val.sum())},
                    "TEST": {"blocks": len(s_test), "tokens": int(s_test.sum())},
                    "pooled": {"blocks": len(s_all), "tokens": int(s_all.sum())}},
        "icc_proxy_raw_fraction": icc_raw,
        "icc_assumption": "the ICC of a paired difference is plausibly lower "
                          "than the raw fraction's ICC, so it is swept 0.00-0.50",
        "power_at_mepi": rows, "mde_80pct": mrows,
        "by_block_count": br,
        "headline": (
            "power depends far more on the NUMBER OF INDEPENDENT BLOCKS than on "
            "the number of tokens; blocks are capped by reference imagery"),
    }, indent=1, default=str))
    print(f"\nsaved -> {DATA/'power_simulation.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
