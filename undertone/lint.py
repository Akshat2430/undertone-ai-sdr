"""Deterministic checks on a finished draft. No LLM in this file."""

from __future__ import annotations

import re

from .models import Claim, Draft

_NUMBER = re.compile(r"[$€£₹¥]?\d[\d,.]*(?:\s?%|\s?(?:million|billion|crore|lakh|bn|k|m|x)\b)?", re.IGNORECASE)
_UNITS = {"million": "m", "billion": "bn"}
_DURATION = re.compile(r"[\s-]?(?:minutes?|mins?|hours?)\b|分", re.IGNORECASE)


def _canon(token: str) -> str:
    token = re.sub(r"[$€£₹¥\s,]", "", token.lower()).rstrip(".")
    for word, short in _UNITS.items():
        token = token.replace(word, short)
    return token


def numbers_in(text: str) -> set[str]:
    found = set()
    for m in _NUMBER.finditer(text):
        # durations in an ask ("a 20-minute call") are not claims about anyone
        if _DURATION.match(text, m.end()):
            continue
        tok = _canon(m.group(0))
        # bare single digits ("1 thing", "2 options") are not claims
        if re.fullmatch(r"\d", tok):
            continue
        found.add(tok)
    return found


def _bare(num: str) -> str:
    return re.sub(r"[^\d.]", "", num)


def lint_draft(draft: Draft, claims: list[Claim], allowed_text: str, avoid_phrases: list[str]) -> list[str]:
    """Return human-readable issues. allowed_text = offer + prospect inputs."""
    issues: list[str] = []
    by_id = {c.id: c for c in claims}

    for cid in draft.claim_ids_used:
        claim = by_id.get(cid)
        if claim is None:
            issues.append(f"ERROR: draft cites unknown claim '{cid}'.")
        elif claim.tier == "excluded":
            issues.append(f"ERROR: draft uses {cid}, which failed verification ({claim.status}).")
        elif claim.tier == "background":
            issues.append(f"WARN: draft uses older claim {cid} ({claim.published}). Check the message dates it accurately.")

    message = " ".join(filter(None, [draft.subject, draft.greeting, draft.body]))
    corpus = " ".join([allowed_text] + [f"{c.statement} {c.quote}" for c in claims if c.verified])
    allowed = numbers_in(corpus)
    allowed_bare = {_bare(n) for n in allowed}
    for num in sorted(numbers_in(message)):
        if num not in allowed and _bare(num) not in allowed_bare:
            issues.append(f"WARN: number '{num}' is not in any verified claim or the offer. Check it isn't invented.")

    lowered = message.lower()
    for phrase in avoid_phrases:
        if phrase.lower() in lowered:
            issues.append(f"WARN: contains '{phrase}', which this market profile says to avoid.")

    return issues
