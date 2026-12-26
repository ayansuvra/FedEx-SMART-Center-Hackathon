"""Mask secrets, credentials and personal data before anything reaches the
model, a trace, a package or the UI."""
from __future__ import annotations

import math
import re

_RULES: list[tuple[str, re.Pattern]] = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)),
    ("GCP_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b")),
    ("GOOGLE_API_KEY", re.compile(r"\bAQ\.[0-9A-Za-z_\-]{30,}")),
    ("AWS_KEY", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GITHUB_TOKEN", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("SLACK_TOKEN", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")),
    ("BEARER", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}")),
    ("CONN_STRING_PASSWORD", re.compile(r"(?i)(\b[a-z][a-z0-9+]*://[^\s:/@]+:)([^\s@/]+)(@)")),
    # key = value / key: value where the key name says it is secret
    (
        "SECRET_ASSIGNMENT",
        re.compile(
            r"(?i)(\b[\w.\-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|client[_-]?secret|credential)s?\b"
            r"[\"']?\s*[:=]\s*[\"']?)([^\s\"',;}{]{4,})"
        ),
    ),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?<![\w.])\+?\d[\d \-]{8,}\d(?![\w.])")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
]

# Service-account style identities are useful evidence (who did what), so we
# keep the account name but not personal emails. Accounts ending in these
# domains are treated as machine identities and left readable.
_MACHINE_DOMAINS = (".iam.gserviceaccount.com", ".gserviceaccount.com")

_HIGH_ENTROPY = re.compile(r"\b[A-Za-z0-9+/_\-]{32,}={0,2}\b")


def _entropy(s: str) -> float:
    counts = {c: s.count(c) for c in set(s)}
    return -sum(n / len(s) * math.log2(n / len(s)) for n in counts.values())


def redact(text: str) -> tuple[str, int]:
    """Return (redacted_text, number_of_redactions)."""
    count = 0

    def sub(label: str, pattern: re.Pattern, s: str) -> str:
        nonlocal count

        def repl(m: re.Match) -> str:
            nonlocal count
            whole = m.group(0)
            if label == "EMAIL" and whole.lower().endswith(_MACHINE_DOMAINS):
                return whole
            if label == "PHONE" and (re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", whole) or re.search(r"\d{4}-\d{2}-\d{2}", whole)):
                return whole  # dates are not phone numbers
            if label == "SECRET_ASSIGNMENT" and (re.fullmatch(r"[A-Za-z_]{1,24}:?", m.group(2)) or "REDACTED" in whole):
                return whole  # a plain word ("token: expired") is evidence, not a secret
            if "REDACTED" in whole:
                return whole
            count += 1
            if label in ("SECRET_ASSIGNMENT", "CONN_STRING_PASSWORD"):
                tail = m.group(3) if label == "CONN_STRING_PASSWORD" else ""
                return f"{m.group(1)}[REDACTED:{label}]{tail}"
            return f"[REDACTED:{label}]"

        return pattern.sub(repl, s)

    for label, pattern in _RULES:
        text = sub(label, pattern, text)

    def entropy_repl(m: re.Match) -> str:
        nonlocal count
        tok = m.group(0)
        # long hex like git SHAs are evidence, not secrets
        if re.fullmatch(r"[0-9a-f]{7,64}", tok) or "REDACTED" in tok:
            return tok
        if _entropy(tok) >= 4.3 and re.search(r"\d", tok) and re.search(r"[A-Za-z]", tok):
            count += 1
            return "[REDACTED:HIGH_ENTROPY]"
        return tok

    text = _HIGH_ENTROPY.sub(entropy_repl, text)
    return text, count
