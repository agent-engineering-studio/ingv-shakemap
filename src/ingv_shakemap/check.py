"""Check that a text quotes the facts: no number invented, none in the wrong unit.

A model, or a person, turns the facts of :mod:`ingv_shakemap.facts` into
words. The faults that matter here are three:

* **invented**: a number that is in no fact;
* **unit**: a number that is a fact, but of another unit. The classic one:
  INGV writes the acceleration in percent of g, so the 0.11 of a ``grid.xml``
  is a barely felt 0.0011 g, and "0.486 g" written as "0.486 %g" is a hundred
  times less;
* **rounded**: a number close to a fact, but not the fact rounded to the
  decimals written (``0.49`` for 0.4858 is right, ``0.48`` is not).

A number may be written with fewer decimals than the fact (``0.5`` for
0.4858) or, from 100, as a round number. An acceleration may be written in
percent of g: ``48.6 %g`` is the fact 0.4858 g. Dates, years and clock times
are not checked, nor numbers that are in the question or in a name among
the facts (``4 km NE Norcia``), nor intensities in Roman numerals. The check
knows that a number is a fact of the right unit, not that it is said of the
right thing: "Norcia felt 0.486 g" passes when 0.486 g is the value of
Amatrice. :func:`check_facts` gives the same as a JSON-ready answer.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from typing import Any, Literal

Fault = Literal["invented", "unit", "rounded"]

#: Units as they are written in a text, and as they are named in fact keys.
_UNITS = {
    "%g": "%g",
    "% g": "%g",
    "percent of g": "%g",
    "per cento di g": "%g",
    "cm/s": "cm/s",
    "cm s-1": "cm/s",
    "m/s": "m/s",
    "km": "km",
    "kilometres": "km",
    "kilometers": "km",
    "chilometri": "km",
    "g": "g",
    "%": "%",
}
_UNIT_RE = "|".join(re.escape(u) for u in sorted(_UNITS, key=len, reverse=True))
_NUMBER = re.compile(
    rf"(?<![\w.])(?P<num>[-+\u2212]?\d+(?:[.,]\d+)*)(?:\s*(?P<unit>{_UNIT_RE})(?![\w/]))?",
    re.IGNORECASE,
)
_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december|"
    "gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre"
)
_DATES = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?)?"
    r"|\b\d{1,2}:\d{2}\b|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"
    rf"|\b\d{{1,2}}\s+(?:{_MONTHS})(?:\s+\d{{4}})?\b|\b(?:19|20)\d{{2}}\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class Misquote:
    """A number of the text that is not a fact as written."""

    text: str
    unit: str | None
    fault: Fault
    #: The nearest fact, as ``path = value unit``, when there is one.
    nearest: str | None = None


def _unit_of(key: str) -> str | None:
    if key.endswith("_cm_s"):
        return "cm/s"
    if key.endswith("_m_s"):
        return "m/s"
    if key.endswith("_km"):
        return "km"
    if key.endswith("_g"):
        return "g"
    if key.endswith(("_pct", "_percent")):
        return "%"
    return None


def facts_of(facts: Any, path: str = "") -> Iterator[tuple[str, float, str | None]]:
    """Every number in ``facts``, with its path and the unit its key names."""
    if isinstance(facts, dict):
        for key, value in facts.items():
            yield from facts_of(value, f"{path}.{key}" if path else str(key))
    elif isinstance(facts, list | tuple):
        for i, value in enumerate(facts):
            yield from facts_of(value, f"{path}.{i}")
    elif isinstance(facts, bool) or facts is None:
        return
    elif isinstance(facts, int | float) and math.isfinite(facts):
        yield path, float(facts), _unit_of(path.rsplit(".", 1)[-1])


def _strings(facts: Any) -> Iterator[str]:
    if isinstance(facts, dict):
        for value in facts.values():
            yield from _strings(value)
    elif isinstance(facts, list | tuple):
        for value in facts:
            yield from _strings(value)
    elif isinstance(facts, str):
        yield facts


def parse_number(token: str) -> tuple[float, int]:
    """A number as written -> its value and its decimals. ``1,603`` is 1603; ``2,5`` is 2.5."""
    t = token.replace("\u2212", "-")  # the minus sign
    if re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", t):
        t = t.replace(",", "")
    elif re.fullmatch(r"[-+]?\d{1,3}(?:(?:\.\d{3}){2,}(?:,\d+)?|\.\d{3},\d+)", t):
        # A dot for thousands only when it cannot be a decimal point:
        # 1.234.567 or 1.603,5. "0.506" and "1.603" are decimals.
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    decimals = len(t.split(".", 1)[1]) if "." in t else 0
    return float(t), decimals


def _agrees(written: float, decimals: int, fact: float) -> bool:
    if round(fact, decimals) == written or round(abs(fact), decimals) == abs(written):
        return True
    if decimals == 0 and abs(written) >= 100:
        # A round number: 1,600 for 1,603. Only from 100: below it, "20" for
        # 15.3 would pass.
        zeros = len(str(int(abs(written)))) - len(str(int(abs(written))).rstrip("0"))
        return zeros > 0 and round(abs(fact), -zeros) == abs(written)
    return False


def _close(written: float, decimals: int, fact: float) -> bool:
    return abs(abs(fact) - abs(written)) <= 10.0 ** (-decimals) + 1e-9


def check_text(text: str, facts: Any, *, question: str = "") -> list[Misquote]:
    """The numbers of ``text`` that are not facts of their unit. Empty: faithful."""
    known = list(facts_of(facts))
    # Numbers of the question, and of the names among the facts ("4 km NE Norcia"):
    # repeating a name is not inventing a number.
    quoted = " ".join([question, *_strings(facts)])
    asked = {parse_number(m.group("num"))[0] for m in _NUMBER.finditer(_DATES.sub(" ", quoted))}
    found: list[Misquote] = []
    for m in _NUMBER.finditer(_DATES.sub(" ", text)):
        token = m.group("num")
        written, decimals = parse_number(token)
        unit = _UNITS[m.group("unit").lower()] if m.group("unit") else None
        if written in asked:
            continue
        if unit in ("%g", "g"):
            # INGV writes accelerations in percent of g: the same fact, a hundred
            # times the number. "48.6 %g" is 0.486 g; "0.486 %g" and "48.6 g" are not.
            in_g = [k for k in known if k[2] == "g"]
            as_g = (
                (round(written / 100.0, decimals + 2), decimals + 2)
                if unit == "%g"
                else (written, decimals)
            )
            swapped = (
                (written, decimals)
                if unit == "%g"
                else (round(written / 100.0, decimals + 2), decimals + 2)
            )
            if not any(_agrees(*as_g, v) for _, v, _ in in_g):
                wrong = [k for k in in_g if _agrees(*swapped, k[1])]
                if wrong:
                    path, value, _ = wrong[0]
                    found.append(Misquote(m.group(0), unit, "unit", f"{path} = {value:g} g"))
                    continue
            written, decimals, unit = *as_g, "g"
        same_unit = [
            k for k in known if unit is None or k[2] == unit or (unit == "%" and k[2] is None)
        ]
        if any(_agrees(written, decimals, v) for _, v, _ in same_unit):
            continue
        other = [k for k in known if k[2] not in (None, unit) and _agrees(written, decimals, k[1])]
        if other:
            path, value, u = other[0]
            found.append(
                Misquote(m.group(0), unit, "unit", f"{path} = {value:g} {u or ''}".strip())
            )
            continue
        near = [k for k in known if k[2] == unit and _close(written, decimals, k[1])]
        if near:
            path, value, u = near[0]
            found.append(
                Misquote(m.group(0), unit, "rounded", f"{path} = {value:g} {u or ''}".strip())
            )
            continue
        found.append(Misquote(m.group(0), unit, "invented"))
    return found


def check_facts(text: str, facts: Any, *, question: str = "") -> dict[str, Any]:
    """:func:`check_text` as a JSON-ready answer: ``{"misquotes": [...], "faithful": bool}``.

    ``facts``: what :meth:`ingv_shakemap.facts.Facts.shaking`, ``history`` or
    ``revision`` answered. Empty ``misquotes`` (``faithful`` true) means every
    number is a fact of its unit; it does not prove the number is said of the
    right place.
    """
    found = check_text(text, facts, question=question)
    return {"misquotes": [asdict(m) for m in found], "faithful": not found}


__all__ = ["Fault", "Misquote", "check_facts", "check_text", "facts_of", "parse_number"]
