"""Keyword retrieval over the local policy file (no vector DB needed).

How it works: the markdown file is split into sections by '## heading'.
We score each section by how many words from the query appear in its heading
(weight 5) or body (weight 1). Best section wins; 'general' is the fallback.
"""
import re
from pathlib import Path

POLICY_FILE = Path(__file__).resolve().parent.parent / "policy" / "return_policy.md"


def _sections() -> dict[str, str]:
    text = POLICY_FILE.read_text(encoding="utf-8")
    parts = re.split(r"^## ", text, flags=re.M)[1:]
    out = {}
    for p in parts:
        head, _, body = p.partition("\n")
        out[head.strip().lower()] = body.strip()
    return out


def search_return_policy(category: str | None) -> dict:
    sections = _sections()
    words = set(re.findall(r"[a-z]+", (category or "").lower()))
    best, best_score = "general", 0
    for name, body in sections.items():
        score = sum(5 for w in words if w in name) + sum(1 for w in words if w in body.lower())
        if score > best_score:
            best, best_score = name, score
    body = sections[best]
    window = re.search(r"Return window:\s*(\d+)\s*days", body)
    refundable = re.search(r"Refundable:\s*(yes|no)", body, re.I)
    return {
        "category": best,
        "return_window_days": int(window.group(1)) if window else 7,
        "refundable": (refundable.group(1).lower() == "yes") if refundable else True,
        "text": body,
    }
