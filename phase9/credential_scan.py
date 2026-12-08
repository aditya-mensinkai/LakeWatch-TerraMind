"""Phase 9 — one canonical secrets detector, with fixtures.

P1: the detector failed twice.  First it matched its own regex text, then it
flagged the word "smtp" in a channel description.  Both were the same mistake —
matching *vocabulary* instead of *structure* — and both happened because the
pattern was written ad hoc in two places that then drifted.

This module is now the only definition.  A credential is a secret **assigned a
value**, or carried inside a URL, or a private key header.  The word "smtp" is a
protocol; an on/off flag named `enabled: false` is configuration; a SHA-256 digest
is a checksum.  None of those is a leak.

`LEAK_FIXTURES` and `CLEAN_FIXTURES` are both used by the test suite, so the
detector is tested for what it must catch AND for what it must not.
"""
from __future__ import annotations

import re
from pathlib import Path

# --- what a leak actually looks like ---------------------------------------
_ASSIGN = re.compile(
    r"""(?ix)
    \b(?:api[_-]?key|apikey|secret|client[_-]?secret|passw(?:or)?d|passwd
        |auth[_-]?token|access[_-]?token|refresh[_-]?token|private[_-]?key
        |aws_secret_access_key|bearer)\b
    \s*[:=]\s*
    ["']?[A-Za-z0-9_\-\.\+/]{8,}["']?
    """)
_URL_CREDS = re.compile(r"https?://[^\s:@/]+:[^\s@/]{3,}@[^\s/]+")
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_KNOWN_PREFIX = re.compile(
    r"\b(?:AKIA[0-9A-Z]{16}\b"            # AWS access key id
    r"|gh[pousr]_[A-Za-z0-9]{36,}\b"      # GitHub tokens
    r"|sk-[A-Za-z0-9]{20,}\b"             # OpenAI-shaped
    r"|xox[baprs]-[A-Za-z0-9-]{10,}\b)")  # Slack

PATTERNS = {
    "assigned_credential": _ASSIGN,
    "credentials_in_url": _URL_CREDS,
    "private_key_header": _PRIVATE_KEY,
    "known_token_prefix": _KNOWN_PREFIX,
}

# --- fixtures --------------------------------------------------------------
LEAK_FIXTURES = [
    'api_key = "sk-live-9f3a2b7c1d4e6f8a"',
    "API-KEY: 8f14e45fceea167a5a36dedd4bea2543",
    'password = "Tr0ub4dor&3horses"',
    "auth_token: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
    "https://lakewatch:hunter2@example.com/api/alerts",
    "-----BEGIN RSA PRIVATE KEY-----",
    "AKIAIOSFODNN7EXAMPLE",
    "aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    "ghp_8f14e45fceea167a5a36dedd4bea2543abcd",
]

CLEAN_FIXTURES = [
    '"kind": "smtp"',                       # a channel type, not a secret
    '"credentials": "NOT STORED -- read from the environment at send time"',
    "smtp sends are disabled by default",
    "record_hash: c7d4d41dae4f6544d8d2ce4138096466cf99a26e4efbba9949618a2132457d0c",
    "sha256 07799c6253935b8769159de3819dcf04ef5557458bc730983e376599e7661a19",
    "the password field is intentionally absent",
    "api_key_name is documented but no value is stored",
    "token budget: 512",
    "https://services.arcgisonline.com/arcgis/rest/services/World_Imagery",
    "enabled: false",
]


def scan_text(text: str) -> list[tuple[str, str]]:
    """Return (pattern_name, matched_snippet) for every credential-shaped hit."""
    hits: list[tuple[str, str]] = []
    for name, rx in PATTERNS.items():
        for m in rx.finditer(text):
            hits.append((name, m.group(0)[:60]))
    return hits


def scan_tree(root: Path, suffixes=(".py", ".json", ".md", ".html", ".csv",
                                    ".xml", ".yaml", ".yml", ".toml", ".cfg",
                                    ".ini", ".sh", ".ps1"),
              skip_names: set[str] | None = None) -> list[dict]:
    skip_names = skip_names or set()
    out = []
    for p in Path(root).rglob("*"):
        if not p.is_file() or p.suffix not in suffixes:
            continue
        if p.name in skip_names or ".git" in p.parts:
            continue
        try:
            body = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:                                        # noqa: BLE001
            continue
        for name, snip in scan_text(body):
            line = body[:body.find(snip)].count("\n") + 1 if snip in body else 0
            out.append({"path": str(p), "pattern": name, "line": line,
                        "snippet": snip})
    return out


def fixture_report() -> dict:
    """Detector self-check: every leak caught, no clean fixture flagged."""
    caught = {f: bool(scan_text(f)) for f in LEAK_FIXTURES}
    flagged = {f: scan_text(f) for f in CLEAN_FIXTURES}
    false_pos = {f: v for f, v in flagged.items() if v}
    return {"leaks_total": len(LEAK_FIXTURES),
            "leaks_caught": sum(caught.values()),
            "missed": [f for f, ok in caught.items() if not ok],
            "false_positives": false_pos,
            "pass": sum(caught.values()) == len(LEAK_FIXTURES) and not false_pos}