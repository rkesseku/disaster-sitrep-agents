"""Scoring for short answers and situation reports."""

from __future__ import annotations

import re

from ..agents.common import final_answer
from ..verify import NUM, normalize


def _norm_name(s: str) -> str:
    s = re.sub(r"\b(fire|complex|incident|the)\b", " ", s.lower())
    return re.sub(r"[^a-z0-9]", "", s)


def _first_number(text: str) -> float | None:
    m = NUM.search(normalize(text or ""))
    return float(m.group().replace(",", "")) if m else None


def score_atomic(report: str, gold: object, kind: str) -> bool:
    ans = final_answer(report)
    if ans is None:
        return False
    if kind == "name":
        a, g = _norm_name(ans), _norm_name(str(gold))
        return bool(a) and (a == g or g in a)
    x = _first_number(ans)
    if x is None:
        return False
    if kind == "int":
        return int(round(x)) == int(gold) and abs(x - round(x)) < 1e-9
    return abs(x - float(gold)) <= 0.05


def fact_present(report: str, fact: dict) -> bool:
    text = normalize(report or "")
    if fact["type"] == "name":
        return _norm_name(str(fact["value"])) in _norm_name(text)
    nums = [float(m.group().replace(",", "")) for m in NUM.finditer(text)]
    if fact["type"] == "int":
        v = int(fact["value"])
        if v == 0:  # a zero count may be written as a word
            return 0.0 in nums or bool(re.search(r"\b(no|zero|none)\b[^.\n]{0,60}warning", text, re.I))
        return float(v) in nums
    return any(abs(n - float(fact["value"])) <= 0.05 for n in nums)


def score_sitrep(report: str, facts: list[dict]) -> float:
    if not facts:
        return 0.0
    return sum(fact_present(report, f) for f in facts) / len(facts)
