"""Deterministic checks on a finished report: is every number backed by a tool output?

A number counts as supported when it matches a number in some successful tool
result, either exactly or after rounding that result to the precision the report
used (so "about 2,600 acres" matches 2620.6). Numbers that also appear in the
question are allowed. A supported number is a citation error when its sentence
cites tool calls and none of the cited calls contains it.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

CITE = re.compile(r"\[(T\d+(?:\s*,\s*T\d+)*)\]")
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?\b|\b\d{1,2}:\d{2}\b")
NUM = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?(?![\w])")
SENT = re.compile(r"(?<=[.!?])\s+|\n+")


def numbers_in(obj: Any) -> set[float]:
    """Every number inside a tool result, including numbers written inside strings."""
    out: set[float] = set()
    if isinstance(obj, bool) or obj is None:
        return out
    if isinstance(obj, int | float):
        out.add(float(obj))
    elif isinstance(obj, str):
        for m in NUM.finditer(DATE.sub(" ", obj)):
            try:
                out.add(float(m.group().replace(",", "")))
            except ValueError:
                pass
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out |= numbers_in(str(k).replace("_", " ")) | numbers_in(v)
    elif isinstance(obj, list | tuple):
        for v in obj:
            out |= numbers_in(v)
    return out


def _decimals(token: str) -> int:
    return len(token.split(".")[1]) if "." in token else 0


def matches(token: str, pool: set[float]) -> bool:
    x = float(token.replace(",", ""))
    if x in pool:
        return True
    d = _decimals(token)
    for v in pool:
        if round(v, d) == x:
            return True
        if d == 0 and abs(x) >= 100 and v != 0:
            # rounded to two or three significant figures, for example 2,600 for 2620.6
            mag = 10 ** (int(math.log10(abs(v))) - 2)
            for scale in (mag, mag * 10):
                if scale >= 10 and round(v / scale) * scale == x:
                    return True
    return False


@dataclass
class Verdict:
    numbers: int = 0
    supported: int = 0
    unsupported: list[str] = field(default_factory=list)
    citation_errors: list[str] = field(default_factory=list)
    bad_citation_ids: list[str] = field(default_factory=list)
    flagged_sentences: list[str] = field(default_factory=list)

    @property
    def faithfulness(self) -> float:
        return 1.0 if self.numbers == 0 else self.supported / self.numbers

    @property
    def ok(self) -> bool:
        return not (self.unsupported or self.citation_errors or self.bad_citation_ids)

    def as_dict(self) -> dict:
        return {"numbers": self.numbers, "supported": self.supported,
                "faithfulness": round(self.faithfulness, 4), "unsupported": self.unsupported,
                "citation_errors": self.citation_errors, "bad_citation_ids": self.bad_citation_ids}


def normalize(text: str) -> str:
    """Fold typographic hyphens and spaces that models emit into ASCII."""
    text = re.sub("[\u2010-\u2015\u2212]", "-", text)
    # thousands written with thin or no-break spaces, for example "8\u202f907"
    text = re.sub("(?<=\\d)[\u00a0\u2007\u2009\u202f](?=\\d{3}(?!\\d))", "", text)
    return re.sub("[\u00a0\u2007\u2009\u202f]", " ", text)


def verify(report: str, audit: list[dict], question: str = "") -> Verdict:
    report, question = normalize(report), normalize(question)
    by_id = {r["call_id"]: numbers_in(r["result"]) for r in audit if r["ok"]}
    pool = set().union(*by_id.values()) if by_id else set()
    allowed = {m.group().replace(",", "") for m in NUM.finditer(DATE.sub(" ", question))}
    v = Verdict()
    for sent in SENT.split(report):
        cited = [c.strip() for g in CITE.findall(sent) for c in g.split(",")]
        v.bad_citation_ids += [c for c in cited if c not in by_id]
        body = DATE.sub(" ", CITE.sub(" ", sent))
        body = re.sub(r"\b[A-Z]{2,3}-[A-Z]{2}\.[A-Z]-\d{4}-\d+\b", " ", body)  # alert ids
        body = re.sub(r"\b[a-z]{2}\d{5,}\b|\b\d{4}-[A-Z]{4,}-\d+\b", " ", body)  # quake/fire ids
        flagged = False
        for m in NUM.finditer(body):
            tok = m.group()
            v.numbers += 1
            if tok.replace(",", "") in allowed:
                v.supported += 1
                continue
            if not matches(tok, pool):
                v.unsupported.append(tok)
                flagged = True
                continue
            v.supported += 1
            cited_pool = set().union(*(by_id[c] for c in cited if c in by_id)) if cited else None
            if cited_pool is not None and not matches(tok, cited_pool):
                v.citation_errors.append(tok)
                flagged = True
        if flagged:
            v.flagged_sentences.append(sent.strip())
    v.bad_citation_ids = sorted(set(v.bad_citation_ids))
    return v


def redact(report: str, verdict: Verdict) -> str:
    """Guardrail: drop sentences whose figures could not be traced to a tool output."""
    out = normalize(report)
    for s in verdict.flagged_sentences:
        if s:
            out = out.replace(s, "[Removed: a figure that could not be traced to a source.]")
    return out
