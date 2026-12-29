#!/usr/bin/env python3
"""Rough estimate of HTR noise in the delegates' names, 1705–1795.

Per man (delegate_id with at least MIN_ROWS rows), his most frequent written form (``lowerpattern``, particles
such as "van", "de", "tot" left out) stands in for the printed spelling. Every other reading of the same man is
compared with it by Levenshtein distance:

- same: the reading equals the usual form;
- slip: a few letters differ (distance at most FAR of the usual form's length): HTR slips, plus some real
  spelling variation (y/ij, doubled vowels);
- far: more differs: mostly names run together, lordships, list segments cut wrongly, and remaining wrong
  assignments, not misread letters.

A lower bound for HTR errors overall: rows exist only where fuzzy matching found a name, so names garbled beyond
recognition are not in the data. Written for the data paper fact sheet (``docs/DATA_PAPER_FACTS.md`` §5).

Run: ``uv run --with pandas --with pyarrow --with rapidfuzz scripts/htr_name_noise_1705_1795.py [--bake PARQUET]``
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd
from rapidfuzz.distance import Levenshtein

ROOT = Path(__file__).resolve().parents[1]
BAKE = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_20261223.parquet"
MIN_ROWS = 20
FAR = 0.4
PARTICLES = re.compile(r"^((van|de|der|den|d|ten|ter|tot|la|le)\b[ ']*)+")


def norm(form) -> str:
    s = re.sub(r"\s+", " ", str(form).strip().lower())
    return PARTICLES.sub("", s).strip()


def measure(p: pd.DataFrame) -> pd.DataFrame:
    p = p.assign(f=p["lowerpattern"].map(norm))
    p = p[p.f.str.len() > 0]
    n = p.groupby("delegate_id").size()
    p = p[p.delegate_id.map(n) >= MIN_ROWS].copy()
    usual = p.groupby("delegate_id").f.agg(lambda s: s.value_counts().index[0])
    p["usual"] = p.delegate_id.map(usual)
    p["dist"] = [Levenshtein.distance(a, b) for a, b in zip(p.f, p.usual)]
    p["chars"] = p.usual.str.len()
    p["kind"] = np.where(p.dist == 0, "same", np.where(p.dist / p.chars <= FAR, "slip", "far"))
    return p


def summary(p: pd.DataFrame) -> dict:
    slip = p[p.kind != "far"]
    return {"rows": len(p), "men": p.delegate_id.nunique(),
            **{k: int((p.kind == k).sum()) for k in ("same", "slip", "far")},
            "chars": int(p.chars.sum()), "wrong_chars_in_slips": int(slip.dist.sum()),
            "cer_slips": slip.dist.sum() / slip.chars.sum(), "cer_all": p.dist.sum() / p.chars.sum()}


def variants(p: pd.DataFrame) -> None:
    """Different misread forms per man (forms that differ from his usual form), and by the man's number of rows."""
    c = p[p.kind != "same"].groupby(["delegate_id", "f", "kind"]).size().rename("n").reset_index()
    men = p.delegate_id.unique()
    rows = p.groupby("delegate_id").size()
    print(f"different misread forms: {len(c):,} (slip {(c.kind == 'slip').sum():,}, far {(c.kind == 'far').sum():,}); "
          f"seen once {(c.n == 1).sum():,}, holding {c[c.n == 1].n.sum():,} of {c.n.sum():,} misread rows")
    bins, lab = [-1, 0, 2, 5, 10, 20, 50, 10**6], ["0", "1-2", "3-5", "6-10", "11-20", "21-50", "51+"]
    per = {k: (c if k == "all" else c[c.kind == k]).groupby("delegate_id").size().reindex(men, fill_value=0)
           for k in ("all", "slip", "far")}
    print(pd.DataFrame({k: pd.cut(v, bins, labels=lab).value_counts().reindex(lab) for k, v in per.items()}))
    d = pd.DataFrame({"rows": rows, "forms": per["all"]})
    print(d.groupby(pd.cut(d.rows, [19, 100, 250, 500, 1000, 10**7]), observed=True).forms.agg(["size", "median"]))


LEN_BINS = [0, 4, 6, 8, 10, 12, 15, 20, 30, 10_000]
LEN_LABELS = ["1-4", "5-6", "7-8", "9-10", "11-12", "13-15", "16-20", "21-30", "31+"]


def lengths(raw: pd.DataFrame) -> None:
    """Name length in characters (spaces included), with and without particles, per man (usual form) and per row."""
    p = raw.assign(w=raw["lowerpattern"].map(lambda f: re.sub(r"\s+", " ", str(f).strip().lower())),
                   wo=raw["lowerpattern"].map(norm))
    p = p[p.wo.str.len() > 0]
    men = p.groupby("delegate_id").agg(w=("w", lambda s: s.value_counts().index[0]),
                                       wo=("wo", lambda s: s.value_counts().index[0]))
    for name, col in [("per man, with particles", men.w), ("per man, without", men.wo),
                      ("per row, with particles", p.w), ("per row, without", p.wo)]:
        n = col.str.len()
        c = pd.cut(n, LEN_BINS, labels=LEN_LABELS).value_counts().reindex(LEN_LABELS)
        print(f"{name:24} n={len(n):,} median {n.median():.0f} mean {n.mean():.1f} p10 {n.quantile(.1):.0f} "
              f"p90 {n.quantile(.9):.0f} max {n.max()}")
        print("   " + "  ".join(f"{k}:{v:,} ({v / len(n):.0%})" for k, v in c.items()))
    print(f"men whose usual form starts with a particle: {(men.w != men.wo).sum()} of {len(men)}; "
          f"rows: {(p.w != p.wo).sum():,} of {len(p):,}")
    print("words per usual form (without particles):", men.wo.str.split().str.len().value_counts().sort_index().to_dict())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bake", type=Path, default=BAKE)
    a = ap.parse_args()
    raw = pd.read_parquet(a.bake, columns=["delegate_id", "lowerpattern", "j"])
    p = measure(raw)
    s = summary(p)
    print(f"rows {s['rows']:,}; men with >= {MIN_ROWS} rows {s['men']:,}")
    for k in ("same", "slip", "far"):
        print(f"  {k:5} {s[k]:>9,}  {s[k] / s['rows']:.1%}")
    print(f"characters {s['chars']:,}; wrong in slips {s['wrong_chars_in_slips']:,} ({s['cer_slips']:.2%} of characters "
          f"in same+slip rows); all distance {s['cer_all']:.2%}")
    print("per decade: rows, same, slip, far, character error in same+slip rows")
    for dec, g in p.groupby((p.j // 10) * 10):
        t = summary(g)
        print(f"  {dec}s {t['rows']:>7,}  {t['same'] / t['rows']:.1%}  {t['slip'] / t['rows']:.1%}  "
              f"{t['far'] / t['rows']:.1%}  {t['cer_slips']:.2%}")
    print("misread forms")
    variants(p)
    print("name lengths")
    lengths(raw)


if __name__ == "__main__":
    main()
