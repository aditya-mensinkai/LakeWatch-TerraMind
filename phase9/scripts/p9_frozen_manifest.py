"""Rebuild phase9/frozen_manifest.json after a DELIBERATE, documented change."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase9"))
import integrity as I                                          # noqa: E402

man = I.write_manifest()
print(f"wrote {I.MANIFEST} ({len(man['entries'])} entries)")
for e in man["entries"]:
    print(f"  {(e['sha256'] or 'MISSING')[:16]}  {e['path']}")
sys.exit(0)
