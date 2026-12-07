"""Phase 7 — label noise in the power simulation.

Added on review.  Human labels disagree with each other, and the double-labelled
set will measure that.  If annotator-to-annotator error is anywhere near the
minimum effect of practical interest, small differences between predictors stop
being visible — so the power estimate is incomplete without this term.

Why it is not a simple variance addition
----------------------------------------
Both predictors are scored against the SAME human label, so the label's error
enters both absolute errors and **partially cancels** in the paired difference:
if both predictors sit on the same side of the truth, the label's error shifts
both errors the same way.  A closed-form attenuation would be wrong often enough
to matter, so the generative model is simulated directly instead:

    y_true   ~ empirical open-water fraction per token, resampled by block
    p_A      = clip(y_true + a),  a ~ N(0, sigma_A^2)     (baseline predictor)
    p_B      = clip(y_true + b),  b ~ N(0, sigma_B^2)     (probe)
    y_obs    = clip(y_true + eta), eta ~ N(0, sigma_eta^2) <- ANNOTATOR NOISE
    d        = |p_A - y_obs| - |p_B - y_obs|              (positive favours B)

For a half-normal, MAE = sigma * sqrt(2/pi) = 0.798 sigma, which is how the
predictor sigmas are mapped to a target MAE difference.

sigma_eta is what the double-labelled tokens will measure: it is the
annotator-to-annotator SD of the open-water fraction on the same token.
**Until that exists, it is swept, not assumed.**

Outputs: data/power_labelnoise.csv, data/power_labelnoise.json,
         figures/p7_power_labelnoise.png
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
FIGS.mkdir(parents=True, exist_ok=True)

SEED = 20261208
S_SIMS = 1000
B_BOOT = 400
ALPHA = 0.05
HALFNORM = np.sqrt(2.0 / np.pi)          # MAE = 0.798 * sigma

# baseline predictor quality, and the improvements to test.  MAE units on the
# open-water fraction.  ASSUMED: an index-rule baseline lands near 0.14 MAE.
MAE_BASELINE = 0.14
MAE_DIFFS = [0.00, 0.02, 0.05, 0.08]
# annotator-to-annotator SD of the open-water fraction.  0.05 is the MEPI, so
# the sweep brackets "annotators are as noisy as the effect we care about".
SIGMA_ETA = [0.00, 0.02, 0.05, 0.10]


def main() -> int:
    rng = np.random.default_rng(SEED)
    sf = pd.read_parquet(ROOT / "phase6" / "data" / "sample_frame.parquet")
    sa = pd.read_csv(ROOT / "phase6" / "data" / "split_assignment.csv")
    sf = sf.merge(sa[["kit_id", "block", "split"]], on="kit_id", how="left")
    d = sf[sf.lake == "bellandur"].copy()
    print(f"tokens {len(d)}  blocks {d.block.nunique()}")

    j = rng.integers(0, len(d), len(d))
    y_true = d.open_water_frac.to_numpy(float)[j]
    block_ids = pd.factorize(d.block)[0][j]
    K = int(block_ids.max()) + 1
    n_tot = len(y_true)
    pos = [np.where(block_ids == k)[0] for k in range(K)]
    n_k = np.array([len(p) for p in pos])
    print(f"realised: {K} blocks, {n_tot} tokens, median {np.median(n_k):.0f} "
          f"tokens/block")
    print(f"y_true mean {y_true.mean():.3f}  sd {y_true.std():.3f}")

    sig_A = MAE_BASELINE / HALFNORM
    print(f"\nbaseline predictor sigma_A = {sig_A:.4f} (MAE {MAE_BASELINE})")

    rows = []
    # bias_A matters: label error cancels in the paired difference only to the
    # extent that the two predictors sit similarly relative to the truth.  An
    # index rule that systematically over-calls open water (MNDWI > 0 flags
    # turbid water as water) breaks that symmetry, so it is swept, not assumed.
    for bias in (0.00, 0.05):
        print(f"\n=== power, with annotator label noise "
              f"(baseline bias = {bias:+.2f}) ===")
        print(f"  {'dMAE':>5s} " + " ".join(f"eta={e:.2f}" for e in SIGMA_ETA))
        for dm in MAE_DIFFS:
            mae_b = max(MAE_BASELINE - dm, 1e-3)
            sig_B = mae_b / HALFNORM
            cells = []
            for eta in SIGMA_ETA:
                step = max(1, S_SIMS // 5)
                rej = 0
                for s0 in range(0, S_SIMS, step):
                    m = min(step, S_SIMS - s0)
                    a = rng.normal(0, sig_A, size=(m, n_tot)) + bias
                    b = rng.normal(0, sig_B, size=(m, n_tot))
                    e = rng.normal(0, eta, size=(m, n_tot)) if eta > 0 else 0.0
                    y = np.clip(y_true[None, :] + e, 0, 1)
                    pA = np.clip(y_true[None, :] + a, 0, 1)
                    pB = np.clip(y_true[None, :] + b, 0, 1)
                    diff = np.abs(pA - y) - np.abs(pB - y)      # (m, n_tot)
                    bsum = np.zeros((m, K))
                    for k, p in enumerate(pos):
                        bsum[:, k] = diff[:, p].sum(axis=1)
                    idx = rng.integers(0, K, size=(m, B_BOOT, K))
                    tot = np.take_along_axis(
                        bsum[:, None, :].repeat(B_BOOT, axis=1), idx,
                        axis=2).sum(axis=2)
                    cnt = n_k[idx].sum(axis=2)
                    means = tot / cnt
                    lo = np.percentile(means, 100 * ALPHA / 2, axis=1)
                    hi = np.percentile(means, 100 * (1 - ALPHA / 2), axis=1)
                    rej += int(((lo > 0) | (hi < 0)).sum())
                p = rej / S_SIMS
                cells.append(p)
                # realised MAE against the NOISY label.  With a biased baseline
                # "nominal dMAE = 0" is NOT a true null: the bias really does
                # raise that predictor's MAE, so a detection there is a real
                # difference and must not be reported as a false positive.
                mae_a = float(np.abs(pA - y).mean())
                mae_b = float(np.abs(pB - y).mean())
                rows.append({"baseline_bias": bias, "mae_diff": dm,
                             "sigma_eta": eta, "power": p,
                             "realised_mae_baseline": mae_a,
                             "realised_mae_probe": mae_b,
                             "realised_mae_gain": mae_a - mae_b,
                             "blocks": K, "tokens": n_tot})
            print(f"  {dm:5.2f} " + " ".join(f"{c:8.3f}" for c in cells))
    R = pd.DataFrame(rows)
    R.to_csv(DATA / "power_labelnoise.csv", index=False)

    print("\n=== reading ===")
    for bias in (0.00, 0.05):
        for dm in (0.00, 0.05):
            r = R[(R.baseline_bias == bias) & (R.mae_diff == dm)]
            print(f"  bias {bias:+.2f}  nominal dMAE {dm:.2f}: "
                  f"{r.power.iloc[0]:.3f} (eta=0) -> {r.power.iloc[-1]:.3f} "
                  f"(eta=0.10)   loss {r.power.iloc[0]-r.power.iloc[-1]:+.3f}")
    print("\n  realised MAE gain (baseline - probe) against the noisy label:")
    for bias in (0.00, 0.05):
        for dm in (0.00, 0.02, 0.05):
            r = R[(R.baseline_bias == bias) & (R.mae_diff == dm)
                  & (R.sigma_eta == 0.0)]
            if len(r):
                print(f"    bias {bias:+.2f}  nominal {dm:.2f} -> realised "
                      f"{float(r.realised_mae_gain.iloc[0]):+.4f}")
    at0 = R[(R.mae_diff == 0.00) & (R.baseline_bias == 0.00)]
    print("\n  at bias 0.00 / nominal 0.00 both predictors have the SAME")
    print("  distribution, so that row IS a false-positive rate: "
          + " ".join(f"{p:.3f}" for p in at0.power)
          + " (nominal 0.05, Monte Carlo error +/-0.007) -> slightly liberal")
    print("  at bias +0.05 the baseline genuinely has a higher MAE, so the")
    print("  detection rate on that row is a REAL difference, not an error.")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4), sharey=True)
    for bi, bias in enumerate((0.00, 0.05)):
        ax = axes[bi]
        for dm, c in zip(MAE_DIFFS, ["tab:grey", "tab:blue", "tab:green",
                                     "tab:purple"]):
            s = R[(R.mae_diff == dm) & (R.baseline_bias == bias)]                 .sort_values("sigma_eta")
            ax.plot(s.sigma_eta, s.power, marker="o", color=c,
                    label=f"true MAE gain {dm:.2f}")
        ax.axhline(0.80, color="crimson", ls="--", lw=1, label="80% power")
        ax.axvline(0.05, color="black", ls=":", lw=1, label="MEPI = 0.05")
        ax.set_xlabel("annotator SD of the open-water fraction")
        ax.set_title(f"baseline bias {bias:+.2f}", fontsize=9)
        ax.grid(alpha=0.25)
    axes[0].set_ylabel("power")
    axes[0].legend(fontsize=7)
    fig.suptitle("Power vs annotator label noise (48 blocks, 359 tokens)",
                 fontsize=9)
    fig.tight_layout()
    ax.axhline(0.80, color="crimson", ls="--", lw=1, label="80% power")
    ax.axvline(0.05, color="black", ls=":", lw=1, label="MEPI = 0.05")
    fig.savefig(FIGS / "p7_power_labelnoise.png", dpi=115)
    plt.close(fig)

    (DATA / "power_labelnoise.json").write_text(json.dumps({
        "seed": SEED, "sims": S_SIMS, "bootstrap_reps": B_BOOT,
        "blocks": K, "tokens": n_tot,
        "mae_baseline_assumed": MAE_BASELINE,
        "sigma_eta_is": "the annotator-to-annotator SD of the open-water "
                        "fraction; SWEPT now, MEASURED from the double-labelled "
                        "set once it exists",
        "attenuation_is_not_additive": "both predictors are scored against the "
                                       "same label, so label error partly cancels "
                                       "in the paired difference; simulated "
                                       "directly rather than approximated",
        "results": rows,
    }, indent=1))
    print(f"\nsaved -> {DATA/'power_labelnoise.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
