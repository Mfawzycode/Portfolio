"""Check a draft against the facts before a person sees it as ready.

The text is split at each citation, and each piece must agree with the fact it cites:
  - every number equals one of the fact's own figures, at the precision written
  - rose/fell words match the direction of the change
  - it names the same KPI, and the same region or category
No statement may go uncited, and none may claim a cause.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .kpis import Fact

CITE = re.compile(r"\[(F\d+|SCOPE)\]")
NUMBER = re.compile(r"(?<![\w.])([+\-−]?\d[\d,]*(?:\.\d+)?)\s*(pp\b|percentage points?\b|%|K\b|M\b|million\b|thousand\b)?")
UP = re.compile(r"\b(rose|rise|risen|grew|grow|growth|increased?|up|higher|gained?|improved?|climbed|jumped|surged|soared)\b", re.I)
DOWN = re.compile(r"\b(fell|fall|fallen|dropped|drop|declined?|decreased?|down|lower|lost|shrank|slipped|plunged|sank|worsened)\b", re.I)
SCALE = {"K": 1e3, "thousand": 1e3, "M": 1e6, "million": 1e6}


@dataclass
class Problem:
    line: int
    text: str
    reason: str


def _allowed(fact: Fact, kind: str) -> list[float]:
    """The figures a sentence may quote from this fact, by how the number is written."""
    if kind == "pp":
        return [fact.change] if fact.unit == "pct" else []
    if kind == "%":
        levels = [fact.value, fact.prior] if fact.unit == "pct" else [fact.change_pct]
        return [v for v in [*levels, fact.share] if v is not None]
    return [] if fact.unit == "pct" else [fact.value, fact.prior, fact.change]


def _number_ok(raw: str, suffix: str, fact: Fact) -> bool:
    kind = "pp" if suffix.startswith(("pp", "percentage")) else "%" if suffix == "%" else "plain"
    shown = abs(float(raw.replace(",", "").replace("−", "-")))
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    half_step = 0.5 * 10 ** -decimals * (1 + 1e-6)
    return any(abs(abs(v) / SCALE.get(suffix, 1) - shown) <= half_step for v in _allowed(fact, kind))


def _names(text: str, words) -> bool:
    return any(re.search(rf"\b{re.escape(w)}\b", text, re.I) for w in words)


def _check_piece(piece: str, fact: Fact, members: set[str]) -> list[str]:
    out = []
    for raw, suffix in NUMBER.findall(piece):
        if not _number_ok(raw, suffix, fact):
            out.append(f"{raw}{suffix} is not a figure in {fact.id} ({fact.label})")
    if UP.search(piece) and fact.direction != "up":
        out.append(f"says it went up, but {fact.id} went {fact.direction}")
    if DOWN.search(piece) and fact.direction != "down":
        out.append(f"says it went down, but {fact.id} went {fact.direction}")
    if not _names(piece, fact.terms):
        out.append(f"cites {fact.id} ({fact.label}) but does not name that KPI")
    if fact.member and not _names(piece, [fact.member]):
        out.append(f"cites {fact.id} but does not name {fact.member}")
    others = [m for m in members if m != fact.member and _names(piece, [m])]
    if others:
        out.append(f"mentions {', '.join(sorted(others))}, which {fact.id} is not about")
    return out


def verify(draft: str, review: dict, config: dict) -> list[Problem]:
    """Return every problem found. An empty list means each statement is backed by a fact."""
    facts = {f.id: f for f in review["facts"]}
    members = {f.member for f in review["facts"] if f.member}
    # Month names and years are labels, not figures.
    periods = re.compile(r"\b(?:January|February|March|April|May|June|July|August|September|October|"
                         r"November|December)(?:\s+20\d\d)?\b")
    problems, cited_scope = [], False

    for n, line in enumerate(draft.splitlines(), 1):
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", line.strip().lstrip("-*• ").strip()):
            if not sentence or sentence.startswith("#"):
                continue

            def report(reason):
                problems.append(Problem(n, sentence, reason))

            clean = periods.sub("", sentence)
            for phrase in config["cause_phrases"]:
                if re.search(rf"\b{re.escape(phrase)}\b", clean, re.I):
                    report(f'claims a cause ("{phrase}"); the data only shows what moved')
            parts = CITE.split(clean)          # text, id, text, id, ..., tail
            pieces, ids, tail = parts[0:-1:2], parts[1::2], parts[-1]
            if not ids and not sentence.endswith("?"):
                report("has no citation")
                continue
            for piece, fid in zip(pieces, ids):
                if fid == "SCOPE":
                    cited_scope = True
                    counts = {str(len(review["loaded"])), str(review["expected_regions"])}
                    for raw, suffix in NUMBER.findall(piece):
                        if suffix or raw not in counts:
                            report(f"{raw}{suffix} is not part of the scope")
                    missing = [r for r in review["excluded"] if not _names(piece, [r])]
                    if missing:
                        report(f"does not say that {', '.join(missing)} is left out")
                elif fid not in facts:
                    report(f"cites {fid}, which does not exist")
                else:
                    for reason in _check_piece(piece, facts[fid], members):
                        report(reason)
            if NUMBER.search(tail) or UP.search(tail) or DOWN.search(tail):
                report("has a figure or a direction with no citation after it")

    if review["excluded"] and not cited_scope:
        problems.append(Problem(0, "", f"never says that {', '.join(review['excluded'])} is left out"))
    return problems
