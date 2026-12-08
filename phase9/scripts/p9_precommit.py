"""Pre-commit gate: frozen artifacts must match phase9/frozen_manifest.json.

Refusing the commit is the point. If a frozen file changed, the change belongs in
an amendment plus a manifest update, in that order, not in a silent edit.

Install once with:  git config core.hooksPath .githooks
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase9"))
import integrity as I                                          # noqa: E402


def main() -> int:
    v = I.verify_manifest()
    if v["ok"]:
        print(f"[pre-commit] frozen manifest OK ({v['n']} artifacts)")
        return 0
    print("[pre-commit] REFUSED: a frozen artifact changed", file=sys.stderr)
    for c in v.get("changed", []):
        print(f"  changed  {c['path']}  {c['recorded']} -> {c['current']}",
              file=sys.stderr)
    for m in v.get("missing", []):
        print(f"  missing  {m}", file=sys.stderr)
    print("\nIf this is intended, write the amendment FIRST, then update the "
          "manifest with:\n  python phase9/scripts/p9_frozen_manifest.py",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
