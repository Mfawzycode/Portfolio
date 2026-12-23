"""Decide whether a review can be approved, and write the record that shows how it was made."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from .feeds import FeedCheck
from .verify import verify


def blockers(check: FeedCheck, decisions: dict[str, dict], text: str, review: dict, config: dict,
             reviewer: str) -> list[str]:
    """Everything that still stands between the draft and approval."""
    out = [f"{f.region}: {f.findings[0]['rule']}. Fix it, or accept the gap with a reason."
           for f in check.files if f.needs_decision and not decisions.get(f.file, {}).get("reason", "").strip()]
    problems = verify(text, review, config)
    if not text.strip():
        out.append("The review is empty.")
    if problems:
        out.append(f"{len(problems)} statement check{'s' if len(problems) != 1 else ''} failed.")
    if not reviewer.strip():
        out.append("Enter the reviewer's name.")
    return out


def approve(check: FeedCheck, decisions: dict, mappings: dict, draft: dict, text: str, review: dict,
            config: dict, reviewer: str) -> dict:
    """Return the audit record. Refuses if anything is still open, whatever the screen shows."""
    still_open = blockers(check, decisions, text, review, config, reviewer)
    if still_open:
        raise ValueError("; ".join(still_open))
    return {
        "approved_by": reviewer.strip(),
        "approved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "review_month": config["review_month"], "compared_to": config["compare_to"],
        "regions_loaded": review["loaded"], "regions_excluded": review["excluded"],
        "files": [{"file": f.file, "status": f.status, "sha256": f.sha256, "rows_received": f.rows_received,
                   "rows_loaded": f.rows_loaded, "control_gap": f.gap, "findings": f.findings} for f in check.files],
        "column_fixes_approved": mappings, "gaps_accepted": decisions,
        "drafted_by": draft["backend"], "draft_log": draft["log"], "edited_by_reviewer": text != draft["text"],
        "facts": [f.as_dict() for f in review["facts"]],
        "text_sha256": hashlib.sha256(text.encode()).hexdigest(), "text": text,
    }


def to_markdown(record: dict) -> str:
    left_out = ", ".join(record["regions_excluded"]) or "none"
    return (f"# Retail KPI review, {record['review_month']}\n\n{record['text']}\n\n---\n"
            f"Compared with {record['compared_to']}, like for like. Regions left out: {left_out}. "
            f"Approved by {record['approved_by']} at {record['approved_at']}. Synthetic data.\n")


def to_json(record: dict) -> str:
    return json.dumps(record, indent=2, ensure_ascii=False)
