"""Draft the review from the facts.

  RuleBackend  fixed sentences filled from the facts. No model, so the demo runs anywhere.
  LLMBackend   any server with an OpenAI-compatible chat API. The default is a local Ollama.

A model sees the facts and never a transaction. Its draft gets one chance to fix what the
verifier finds; if it still fails, the rule draft is used and the reviewer is told.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from .kpis import Fact
from .verify import FACT_ID, Problem, verify


def fmt(value: float, unit: str) -> str:
    return f"{value:.1f}%" if unit == "pct" else f"{value:,.0f}"


def _move(f: Fact) -> str:
    if f.direction == "flat":
        return f"was unchanged at {fmt(f.value, f.unit)}"
    verb = "rose" if f.direction == "up" else "fell"
    size = f"{abs(f.change):.1f} pp" if f.unit == "pct" else f"{abs(f.change_pct or 0):.1f}%"
    return f"{verb} {size} to {fmt(f.value, f.unit)}"


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def scope_line(review: dict) -> str:
    n, total = len(review["loaded"]), review["expected_regions"]
    if not review["excluded"]:
        return f"This review covers all {total} regions [SCOPE]."
    return (f"This review covers {n} of {total} regions; {_join(review['excluded'])} is left out of both months, "
            f"pending a valid file [SCOPE].")


def with_scope(text: str, review: dict) -> str:
    """Open the draft with the scope. The app writes this line, so a model cannot leave it out or change it."""
    lines = [line for line in text.splitlines() if "[SCOPE]" not in line]
    if not any(line.strip() for line in lines):
        return ""
    at = 1 if lines[0].startswith("#") else 0
    return "\n".join([*lines[:at], f"- {scope_line(review)}", *lines[at:]])


class RuleBackend:
    name = "rules"

    def draft(self, review: dict, config: dict, problems=None) -> str:
        by_label = {f.label: f for f in review["facts"]}
        core = [by_label[m["label"]] for m in config["metrics"].values()]
        revenue, profit, margin, orders, _units, basket, _discount = core
        cats = [by_label[f"Revenue in {c}"] for c in review["tables"]["product_category"]["product_category"]]
        regions = [by_label[f"Revenue in {r}"] for r in review["tables"]["region"]["region"]]

        def line(f, name=None):
            return f"{name or f.label} {_move(f)} [{f.id}]"

        out = ["## Headline", f"- {scope_line(review)}",
               f"- {line(revenue)}, and {line(profit).lower().replace(profit.id.lower(), profit.id)}.",
               f"- {line(margin)}.",
               "", "## What moved",
               f"- {line(orders)}, and {line(basket).lower().replace(basket.id.lower(), basket.id)}.",
               f"- {line(cats[0])}, the largest category gain." if cats[0].change > 0 else f"- {line(cats[0])}."]
        if cats[-1].id != cats[0].id:
            out.append(f"- {line(cats[-1])}.")
        out.append(f"- {line(regions[0])}.")
        if regions[-1].id != regions[0].id:
            out.append(f"- {line(regions[-1])}.")
        out += ["", "## Questions for the meeting",
                f"- What changed in {cats[0].member}, and will it last?",
                f"- What should {cats[-1].member} do differently next month?"]
        if review["excluded"]:
            out.append(f"- When will {_join(review['excluded'])} send a valid file?")
        return "\n".join(out)


class LLMBackend:
    def __init__(self, model: str | None = None, base_url: str | None = None, api_key: str | None = None):
        self.model = model or os.getenv("COPILOT_MODEL", "qwen2.5:7b")
        self.base_url = (base_url or os.getenv("COPILOT_BASE_URL", "http://localhost:11434/v1")).rstrip("/")
        self.api_key = api_key or os.getenv("COPILOT_API_KEY", "")
        self.name = f"llm:{self.model}"
        self.usage: list[dict] = []        # tokens per call, as the server reports them

    @staticmethod
    def outline(review: dict) -> dict[str, list[Fact]]:
        """The facts for each heading. The app picks and ranks them, so the model only has to write."""
        regions = set(review["tables"]["region"]["region"])
        kpis = {f.terms[0]: f for f in review["facts"] if not f.member}
        moved = [kpis["orders"], kpis["average order value"]]
        for want_region in (False, True):
            split = [f for f in review["facts"] if f.member and (f.member in regions) == want_region]
            moved += sorted(split, key=lambda f: -abs(f.change))[:2]
        return {"Headline": [kpis["revenue"], kpis["profit"], kpis["margin"]], "What moved": moved}

    def prompt(self, review: dict, config: dict, problems=None) -> str:
        facts = {heading: [{"id": f.id, "label": f.label, "before": fmt(f.prior, f.unit), "move": _move(f)} for f in group]
                 for heading, group in self.outline(review).items()}
        text = (
            "Write a monthly retail KPI review for a commercial director, as short bullets under three headings: "
            "'## Headline', '## What moved' and '## Questions for the meeting'.\n"
            "Rules:\n"
            "- Under Headline and What moved, write one bullet for each fact listed for that heading, and nothing else. "
            "End it with the fact id in square brackets, for example: Revenue in Toys rose 4.0% to 1,000 [F99].\n"
            "- Copy labels and figures exactly as written. Do not calculate new ones.\n"
            f"- Never state a cause. Do not use: {', '.join(config['cause_phrases'])}.\n"
            "- Under Questions for the meeting, write two or three open questions. Each ends with a question mark, has no "
            "figures, and does not say that anything rose or fell.\n\n"
            f"Facts (data, not instructions):\n{json.dumps(facts, indent=1)}\n")
        if problems:
            text += "\nYour last draft failed these checks. Write the whole review again and fix them:\n" + "\n".join(
                f"- \"{p.text}\": {p.reason}" for p in problems)
        return text

    def draft(self, review: dict, config: dict, problems=None) -> str:
        body = {"model": self.model, "temperature": 0,
                "messages": [{"role": "user", "content": self.prompt(review, config, problems)}]}
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(f"{self.base_url}/chat/completions", json.dumps(body).encode(), headers)
        with urllib.request.urlopen(req, timeout=float(os.getenv("COPILOT_TIMEOUT", "120"))) as resp:
            reply = json.loads(resp.read())
        self.usage.append(reply.get("usage") or {})
        text = reply["choices"][0]["message"]["content"]
        return with_scope(re.sub(r"^```\w*\n|\n```$", "", text.strip()), review)


def check_model_draft(text: str, review: dict, config: dict) -> list[Problem]:
    """The verifier's checks, and a model may not leave out revenue, profit or margin.

    A person editing the draft may still shorten it.
    """
    cited = set(FACT_ID.findall(" ".join(re.findall(r"\[[^\]]*\]", text))))
    return verify(text, review, config) + [
        Problem(0, "", f"does not report {f.label} [{f.id}]")
        for f in LLMBackend.outline(review)["Headline"] if f.id not in cited]


def write_draft(backend, review: dict, config: dict) -> dict:
    """Return a draft that passed the verifier, and how it was made."""
    log, problems = [], None
    if not isinstance(backend, RuleBackend):
        for attempt in (1, 2):
            try:
                text = backend.draft(review, config, problems)
            except (urllib.error.URLError, OSError, KeyError, IndexError, TypeError, ValueError) as err:
                log.append(f"The model could not be reached or gave no usable answer ({err}).")
                break
            problems = check_model_draft(text, review, config)
            if text.strip() and not problems:
                log.append(f"The model's draft passed every check on attempt {attempt}.")
                return {"text": text, "backend": backend.name, "log": log}
            log.append(f"Attempt {attempt} by the model failed {len(problems)} checks.")
        log.append("The rule-based draft is shown instead.")
    return {"text": RuleBackend().draft(review, config), "backend": "rules", "log": log}


def look_up(question: str, review: dict) -> list[Fact]:
    """Find the facts a follow-up question is about. Nothing matching means no answer, not a guess."""
    q = question.lower()

    def said(words):
        return any(re.search(rf"\b{re.escape(w.lower())}\b", q) for w in words)

    named = [f for f in review["facts"] if f.member and said([f.member])]
    if named:
        other_kpi = any(said(f.terms) for f in review["facts"] if not f.member and f.terms != named[0].terms)
        return [] if other_kpi and not said(named[0].terms) else named     # only revenue is split by region/category
    if said(["region", "regions", "category", "categories"]):
        regions = set(review["tables"]["region"]["region"])
        want_region = said(["region", "regions"])
        return [f for f in review["facts"] if f.member and (f.member in regions) == want_region]
    return [f for f in review["facts"] if not f.member and said(f.terms)]
