# Install record: pystac-client into .venv

Date: 2026-12-07
Interpreter: `.venv/Scripts/python.exe` (Python 3.14.7, venv at repo root,
`include-system-site-packages = false`)
Requested by: user, Phase 3 ("Yes, install pystac-client into .venv. Run a
dry-run first, show me the resolved package list, and confirm via pip freeze
before/after that no existing package changes. Pin the version in
requirements.txt.")

## 1. Dry run (before installing)

```
python -m pip install --dry-run "pystac-client==0.9.1"
```

Resolved: **25 packages to install**, 7 transitive requirements already
satisfied, **nothing upgraded, nothing removed**.

Already satisfied (unchanged): `requests>=2.28.2`, `python-dateutil>=2.8.2`,
`tzdata`, `charset_normalizer<4,>=2`, `idna<4,>=2.5`, `urllib3<3,>=1.26`,
`certifi>=2023.5.7`.

```
Would install pystac-1.16.1 pystac-client-0.9.1 pystac-core-1.16.1
pystac-ext-classification-2.0.2 pystac-ext-datacube-2.2.2 pystac-ext-eo-1.1.2
pystac-ext-file-2.1.2 pystac-ext-grid-1.1.2 pystac-ext-item-assets-1.0.2
pystac-ext-label-1.0.3 pystac-ext-mgrs-1.0.2 pystac-ext-mlm-1.4.2
pystac-ext-pointcloud-1.0.2 pystac-ext-projection-2.0.2 pystac-ext-raster-1.1.2
pystac-ext-render-2.0.1 pystac-ext-sar-1.0.2 pystac-ext-sat-1.0.2
pystac-ext-scientific-1.0.2 pystac-ext-storage-2.0.2 pystac-ext-table-1.2.2
pystac-ext-timestamps-1.1.2 pystac-ext-version-1.2.2 pystac-ext-view-1.0.2
pystac-ext-xarray-assets-1.0.2
```

## 2. pip freeze before / after

```
pre : 184 packages   (_install_audit/freeze_pre.txt)
post: 209 packages   (_install_audit/freeze_post.txt)

ADDED (25): the pystac stack listed above
REMOVED or VERSION-CHANGED: 0
```

Every addition is pure Python; no compiled wheel was rebuilt, so no existing
binary dependency (rasterio, numpy, pyproj, shapely, geopandas) changed.

## 3. Functional check

```
pystac-client 0.9.1 | pystac 1.16.1
collections: cop-dem-glo-30, cop-dem-glo-90, landsat-c2-l2, naip,
             sentinel-1-grd, sentinel-2-c1-l2a, sentinel-2-l1c,
             sentinel-2-l2a, sentinel-2-pre-c1-l2a
```

`p0_offset_multiscene.py` ran a real search through `pystac_client.Client.open`
against `https://earth-search.aws.element84.com/v1` and returned items, so the
client works end to end.

## 4. Pin

`TerraMind-Sentinel2/requirements.txt` already carried the pin from the
earlier (reverted) attempt; re-verified present:

```
# Phase 3 additions (2026-12-03)
pystac-client==0.9.1
```

## Note on a discrepancy found

`phase3/pip_freeze_before.txt` / `pip_freeze_after.txt` (from 2026-12-03)
record the same 25-package delta, but that environment had **111** packages
and the current venv has **184** before this install — i.e. the 2026-12-03
install did not survive into the venv as it stands now (`pystac` was absent
on 2026-12-07). The install was therefore redone here and re-verified from
scratch. The 2026-12-03 files are left untouched as the historical record.
