import os, json
os.environ["AWS_NO_SIGN_REQUEST"] = "YES"
from pathlib import Path
import pandas as pd, numpy as np

DATA = Path("phase3/data")
inv_df = pd.read_csv(DATA / "scene_inventory_qc.csv")

print("=== QC SUMMARY ===")
print(inv_df["qc_status"].value_counts().to_dict())

base = inv_df[(inv_df["qc_status"]=="ACCEPT_BASELINE") & (inv_df["season"]=="baseline")].copy()
base["winter_year"] = base.apply(
    lambda r: r["year"] if r["month"] >= 10 else r["year"]-1, axis=1)
bc = base.groupby("winter_year").size().rename("n").reset_index()
print("\n=== BASELINE COUNTS (Oct-Feb, ACCEPT_BASELINE) ===")
for _, r in bc.iterrows():
    print(f"  WY {int(r.winter_year)}: {int(r.n)}")

print("\n=== BY SEASON x STATUS ===")
pt = inv_df.groupby(["season","qc_status"]).size().unstack(fill_value=0)
print(pt.to_string())

mon_total  = len(inv_df[inv_df["season"]=="monsoon"])
mon_accept = len(inv_df[(inv_df["season"]=="monsoon") &
                         inv_df["qc_status"].str.startswith("ACCEPT")])
print(f"\nMonsoon ACCEPT: {mon_accept} / {mon_total} total")

accept = inv_df[inv_df["qc_status"].str.startswith("ACCEPT")].copy()
accept["date_dt"] = pd.to_datetime(accept["date"])
print("\n=== LONGEST GAP PER YEAR ===")
for yr, grp in accept.groupby("year"):
    dates = sorted(grp["date_dt"].tolist())
    if len(dates) < 2:
        print(f"  {yr}: {len(dates)} scene(s)")
        continue
    gaps = [(dates[i+1]-dates[i]).days for i in range(len(dates)-1)]
    print(f"  {yr}: max_gap={max(gaps)}d  n_accept={len(dates)}")

EVENTS = [
    ("2015-05-01","froth/fire"),("2017-02-01","fire"),
    ("2017-08-17","froth"),("2018-06-20","hyacinth 60%"),
    ("2018-09-26","froth"),("2023-10-17","fish_kill"),
]
print("\n=== EVENT REACHABILITY ===")
for ev_date, ev_type in EVENTS:
    ev_dt = pd.Timestamp(ev_date)
    before = accept[accept["date_dt"] <= ev_dt].sort_values("date_dt")
    after  = accept[accept["date_dt"] >= ev_dt].sort_values("date_dt")
    b_days = int((ev_dt - before.iloc[-1]["date_dt"]).days) if len(before) else 9999
    a_days = int((after.iloc[0]["date_dt"] - ev_dt).days)  if len(after)  else 9999
    gap = b_days + a_days
    obs = "observable" if gap<=10 else "marginal" if gap<=20 else "unobservable"
    print(f"  {ev_date} ({ev_type}): gap={gap}d ({b_days}+{a_days})  {obs}")

print(f"\nBaseline window: {base['date'].min()} to {base['date'].max()}  ({len(base)} ACCEPT_BASELINE)")
print(f"All-accept baseline: {len(accept[accept['season']=='baseline'])} scenes")

# disk estimate
chip_mb = 224*224*12*2/1024/1024
n_all   = inv_df["qc_status"].str.startswith("ACCEPT").sum()
n_base  = (inv_df["qc_status"]=="ACCEPT_BASELINE").sum()
print(f"\nDisk estimate (6 chips, deflate ~3:1):")
print(f"  ACCEPT_BASELINE ({n_base} scenes): {n_base*6*chip_mb/3/1024:.2f} GB")
print(f"  ALL ACCEPT      ({n_all}  scenes): {n_all*6*chip_mb/3/1024:.2f} GB")

# SCL stratified sample summary
rng = np.random.default_rng(42)
samples = []
for grp in [
    inv_df[inv_df["qc_status"]=="ACCEPT_BASELINE"].sample(min(10,sum(inv_df["qc_status"]=="ACCEPT_BASELINE")), random_state=42),
    inv_df[inv_df["season"]=="monsoon"].sample(min(10,sum(inv_df["season"]=="monsoon")), random_state=42),
    inv_df[inv_df["qc_status"]=="REJECT"].sample(min(10,sum(inv_df["qc_status"]=="REJECT")), random_state=42),
]:
    samples.append(grp)
sample = pd.concat(samples)
print("\n=== SCL STRATIFIED SAMPLE (30 scenes) ===")
print(f"{'date':12} {'status':18} {'obscured':9} {'veg':8} {'dark':8} {'cld_low':8} {'season':10}")
for _, r in sample.sort_values("date").iterrows():
    print(f"  {r['date']:12} {r['qc_status']:18} {r.get('scl_obscured',0):.3f}     "
          f"{r.get('scl_vegetation',0):.3f}    {r.get('scl_dark_area',0):.3f}    "
          f"{r.get('scl_cloud_low',0):.3f}    {r['season']:10}")
