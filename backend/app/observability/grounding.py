"""Deterministic numeric grounding check (Module 13).

Answers in this product must never contain fabricated metrics. This module
checks that mechanically, with no second LLM acting as judge: every number
the model states in its answer must be traceable to the data it was given
(query result rows, agent tool outputs), allowing for the ways a model
legitimately re-displays a number:

- rounding ("1,120.15" for 1120.1500001, "11.2k" for 11201.5),
- thousands separators (",", NBSP, narrow NBSP, thin space),
- percent vs ratio ("22%" for -0.22 or -22.0; sign words like "decrease"
  replace the minus sign),
- column totals and shares of a total, the two derivations an explanation
  most often makes,
- the gap between two numbers the answer itself traced: their difference
  or percent change ("0.3 million below" after "5.1 million" and "4.8
  million", typically when comparing two documents).

Not data claims, so ignored: ISO dates and times, years (1900-2100),
integers with absolute value 12 or less (list numbering, "4 sections",
months), and any number that appears in the user's question.

A number that fails is reported as *untraceable*, not proven false: the
model may have done other arithmetic. That is still worth a human look,
because the system prompt tells it to state only numbers present in the data.
"""

import math
import re
from dataclasses import dataclass, field
from typing import Any

_SEPARATORS = ",\u00a0\u202f\u2009"
_MINUS_SIGNS = "-\u2212\u2011\u2012\u2013"

# Strip these before extracting numbers: they contain digits but aren't values.
_DATE_LIKE = re.compile(
    r"\b\d{4}[-\u2011\u2012\u2013]\d{2}(?:[-\u2011\u2012\u2013]\d{2})?(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?\b"
    r"|\b\d{1,2}:\d{2}(?::\d{2})?\b"
    r"|\b[QH][1-4]\b"
)
_NUMBER = re.compile(
    rf"(?P<sign>[{_MINUS_SIGNS}])?"
    r"(?<![\w.])"
    rf"(?P<int>\d{{1,3}}(?:[{_SEPARATORS}]\d{{3}})+|\d+)"
    r"(?P<frac>\.\d+)?"
    r"(?:\s?(?P<pct>%|percent\b)|\s?(?P<mult>k|K|M|B|thousand\b|million\b|billion\b)(?![a-zA-Z]))?"
)
_MULTIPLIERS = {"k": 1e3, "K": 1e3, "thousand": 1e3, "M": 1e6, "million": 1e6, "B": 1e9, "billion": 1e9}


@dataclass(frozen=True)
class NumericClaim:
    text: str
    value: float
    decimals: int  # displayed precision, for rounding-aware matching
    is_percent: bool


@dataclass
class GroundingResult:
    claims: int
    grounded: int
    untraceable: list[str] = field(default_factory=list)

    @property
    def score(self) -> float | None:
        return None if self.claims == 0 else self.grounded / self.claims

    def as_dict(self) -> dict:
        return {
            "claims": self.claims,
            "grounded": self.grounded,
            "score": None if self.score is None else round(self.score, 4),
            "untraceable": self.untraceable[:10],
        }


def _parse(match: re.Match) -> NumericClaim:
    digits = re.sub(f"[{_SEPARATORS}]", "", match.group("int"))
    frac = match.group("frac") or ""
    value = float(digits + frac)
    if match.group("mult"):
        value *= _MULTIPLIERS[match.group("mult")]
    if match.group("sign"):
        value = -value
    return NumericClaim(
        text=match.group(0).strip(),
        value=value,
        decimals=len(frac) - 1 if frac else 0,
        is_percent=bool(match.group("pct")),
    )


def extract_numbers(text: str) -> list[NumericClaim]:
    cleaned = _DATE_LIKE.sub(" ", text or "")
    return [_parse(m) for m in _NUMBER.finditer(cleaned)]


def _is_not_a_claim(claim: NumericClaim) -> bool:
    v = abs(claim.value)
    if claim.decimals == 0 and not claim.is_percent:
        if v <= 12:
            return True
        if 1900 <= v <= 2100 and float(v).is_integer():
            return True
    return False


def collect_source_numbers(*sources: Any) -> set[float]:
    """Every number in the given data, recursively: numeric values plus
    numbers written inside strings (e.g. an agent's "detail" text)."""
    found: set[float] = set()

    def walk(obj: Any) -> None:
        if isinstance(obj, bool) or obj is None:
            return
        if isinstance(obj, (int, float)):
            if math.isfinite(obj):
                found.add(float(obj))
        elif isinstance(obj, str):
            for claim in extract_numbers(obj):
                found.add(claim.value)
        elif isinstance(obj, dict):
            for key, val in obj.items():
                walk(key)  # breakdown dicts carry values in their keys too
                walk(val)
        elif isinstance(obj, (list, tuple, set)):
            for item in obj:
                walk(item)
        else:  # numpy scalars, Decimals, Timestamps...
            try:
                as_float = float(obj)
            except (TypeError, ValueError):
                walk(str(obj))
            else:
                if math.isfinite(as_float):
                    found.add(as_float)

    for source in sources:
        walk(source)
    return found


def derived_from_rows(rows: list[dict] | None) -> set[float]:
    """Column totals, means, and each value's share of its column total."""
    derived: set[float] = set()
    if not rows:
        return derived
    columns: dict[str, list[float]] = {}
    for row in rows:
        for key, val in row.items():
            if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
                columns.setdefault(key, []).append(float(val))
    for values in columns.values():
        total = sum(values)
        derived.add(total)
        derived.add(total / len(values))
        if total:
            derived.update(v / total * 100 for v in values)
    return derived


def _matches(claim: NumericClaim, candidate: float) -> bool:
    targets = [candidate, abs(candidate)]
    if claim.is_percent:
        targets += [candidate * 100, abs(candidate) * 100]
    value = abs(claim.value) if claim.is_percent else claim.value
    half_step = 0.5 * 10 ** (-claim.decimals) if claim.decimals or not claim.is_percent else 0.5
    for target in targets:
        # Same number once rounded to the precision the model displayed...
        if abs(value - target) <= half_step + 1e-9 * max(1.0, abs(target)):
            return True
        # ...or within 0.5% (covers "11.2k" and similar compact forms).
        if target and abs(value - target) / abs(target) <= 0.005:
            return True
    return False


def check_grounding(answer: str | None, sources: list[Any], question: str = "", rows: list[dict] | None = None) -> GroundingResult:
    source_numbers = collect_source_numbers(*sources) | derived_from_rows(rows)
    question_numbers = {c.value for c in extract_numbers(question)}

    claims = [c for c in extract_numbers(answer or "") if not _is_not_a_claim(c)]
    claims = [c for c in claims if c.value not in question_numbers]
    result = GroundingResult(claims=len(claims), grounded=0)
    traced = [c for c in claims if any(_matches(c, s) for s in source_numbers)]
    gaps = _gaps({c.value for c in traced})
    for claim in claims:
        if claim in traced or any(_matches(claim, g) for g in gaps):
            result.grounded += 1
        elif claim.text not in result.untraceable:
            result.untraceable.append(claim.text)
    return result


def _gaps(values: set[float]) -> set[float]:
    """Differences and percent changes between pairs of traced numbers."""
    gaps: set[float] = set()
    ordered = sorted(values)
    for i, a in enumerate(ordered):
        for b in ordered[i + 1:]:
            gaps.add(b - a)
            gaps.update((x - y) / y * 100 for x, y in ((a, b), (b, a)) if y)
    return gaps
