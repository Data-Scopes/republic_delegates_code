"""How alike two surnames are, given the counted rules from RAA name to written form (user, 2026-12-29).

The rules come from ``scripts/spelling_rules_1705_1795.py`` (``1705_1795/name_rules/spelling_rules_YYYYMMDD.csv``).
A weighted edit distance in which, besides single letters, each rule ``raa → written`` (and its reverse) is one
step with a cost:
- a spelling habit (5+ men, 5+ rows per form: "ae ↔ aa", "ij ↔ y", "dt ↔ d", "ch ↔ gh", "ll ↔ l") costs ``HABIT``;
- an HTR one-off (5+ men, under 2.5 rows per form: "n ↔ u", "e ↔ o", "h ↔ b") costs ``CONFUSION``;
- any other insertion, deletion or substitution costs 1.
``likeness(a, b)`` = 1 − distance / longest length, on lowercased names without particles or spaces.
"""
from __future__ import annotations

import functools
import re
import unicodedata
from pathlib import Path

import pandas as pd

RULES = sorted((Path(__file__).resolve().parents[1] / "1705_1795/name_rules").glob("spelling_rules_*.csv"))
HABIT, CONFUSION = 0.15, 0.4
PART = {"van", "de", "der", "den", "ten", "ter", "het", "vanden", "vander", "vande", "du", "la", "le", "d", "a",
        "in", "t", "s", "thoe", "toe", "tot", "op", "von", "des"}


def low(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return re.sub(r"[^a-z ]", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()


def core(name) -> str:
    """'van der Does van Noordwijk' → 'doesnoordwijk' is avoided: the first non-particle word run up to a particle."""
    out = []
    for w in low(name).split():
        if w in PART:
            if out:
                break
            continue
        out.append(w)
    return "".join(out)


@functools.lru_cache(maxsize=1)
def _ops() -> dict[int, list[tuple[str, str, float]]]:
    """Rules by length of the left side: (left, right, cost), both directions; '^' anchors at the start."""
    r = pd.read_csv(RULES[-1], keep_default_na=False)
    # the same change in any context: "lv → lu", "av → au" … pooled as "v → u" (men summed: a man may count twice)
    ctx = r[(r.raa.str.len() >= 2) & (r.written.str.len() >= 1) & (r.raa.str[:1] == r.written.str[:1])
            & (r.raa.str[:1] != "^")]
    free = (ctx.assign(raa=ctx.raa.str[1:], written=ctx.written.str[1:])
            .groupby(["raa", "written"]).agg(men=("men", "sum"), pairs=("pairs", "sum"), rows=("rows", "sum"))
            .reset_index())
    free = free[(free.raa != "") & (free.written != "")]
    free["rows_per_form"] = free.rows / free.pairs
    r = pd.concat([r, free], ignore_index=True)
    r = r[r.men >= 5]
    ops: dict[int, list] = {}
    for x in r.itertuples():
        cost = HABIT if x.rows_per_form >= 5 else CONFUSION if x.rows_per_form < 2.5 else (HABIT + CONFUSION)
        for a, b in ((x.raa, x.written), (x.written, x.raa)):
            ops.setdefault(len(a), []).append((a, b, cost))
    return ops


@functools.lru_cache(maxsize=200_000)
def distance(a: str, b: str) -> float:
    ops = _ops()
    A, B = "^" + a, "^" + b
    n, m = len(A), len(B)
    INF = 1e9
    d = [[INF] * (m + 1) for _ in range(n + 1)]
    d[1][1] = 0.0
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if i == 1 and j == 1:
                continue
            best = INF
            if i > 1:
                best = min(best, d[i - 1][j] + 1)
            if j > 1:
                best = min(best, d[i][j - 1] + 1)
            if i > 1 and j > 1:
                best = min(best, d[i - 1][j - 1] + (0 if A[i - 1] == B[j - 1] else 1))
            for la, lst in ops.items():
                if la > i:
                    continue
                left = A[i - la:i]
                for x, y, c in lst:
                    if x == left and len(y) <= j and B[j - len(y):j] == y:
                        best = min(best, d[i - la][j - len(y)] + c)
            d[i][j] = best
    return d[n][m]


def likeness(a, b) -> float:
    a, b = core(a), core(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return max(0.0, 1 - distance(a, b) / max(len(a), len(b)))
