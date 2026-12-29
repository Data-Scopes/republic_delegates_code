#!/usr/bin/env python3
"""Turnover of the 1705–1795 States General delegates per year, overall and per province (read-only).

A delegate is present in a year with at least one attendance row (rows that exist only through a split,
``split`` = 1, are left out). Per year: present, newcomers (first year in the data), leavers (last year), and
the men not present the year before (newcomers plus men returning after a gap). Per province the province of the
delegate table; a man counts as present in a province's year when he has a row there. Edges: 1705 counts everyone
as new and the first years are too high (men who sat before 1705); 1795 counts everyone as leaving. Summaries use
1706–1794. Linking errors push newcomers up (a wrongly linked namesake looks new), merged men push them down.

Run: ``uv run --with pandas scripts/turnover_1705_1795.py [--release-dir DIR] [--out-dir DIR]``.
Writes ``turnover_per_year.csv`` and ``turnover_per_province_year.csv`` to ``--out-dir`` (default: none, print only).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "release/release_20261223_1705_1795"   # release 1.0 (DOI 10.5281/zenodo.25599630)
FIRST, LAST = 1706, 1794


def load(rel: Path) -> pd.DataFrame:
    a = pd.read_json(next(rel.glob("attendance_1705_1795_*.json")))
    a["y"] = pd.to_datetime(a.date).dt.year
    if "split" in a:
        a = a[a.split == 0]
    a["provincie"] = a.provincie.fillna("(none)")
    return a


def per_year(a: pd.DataFrame, first: pd.Series, last: pd.Series, by: str | None = None) -> pd.DataFrame:
    pp = a.drop_duplicates(["id", "y"] + ([by] if by else []))
    rows = []
    for key, g in pp.groupby([by, "y"] if by else ["y"]):
        k, y = key if by else (None, key[0] if isinstance(key, tuple) else key)
        s = set(g.id)
        prev = pp[(pp.y == y - 1) & ((pp[by] == k) if by else True)]
        rows.append({**({by: k} if by else {}), "year": y,
                     "present": len(s), "new": int((first[list(s)] == y).sum()),
                     "leaving": int((last[list(s)] == y).sum()),
                     "not_prev": len(s - set(prev.id)) if (pp.y == y - 1).any() else None})
    t = pd.DataFrame(rows)
    if not by:
        t.insert(1, "sitting_days", t.year.map(a.groupby("y").date.nunique()))
    return t


def pct(n, d) -> float:
    return round(100 * n / d)


def md(df: pd.DataFrame) -> str:
    out = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    out += ["| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--release-dir", type=Path, default=RELEASE)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    a = load(args.release_dir)
    first, last = a.groupby("id").y.min(), a.groupby("id").y.max()
    span = last - first + 1
    t = per_year(a, first, last)
    p = per_year(a, first, last, by="provincie")
    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        t.to_csv(args.out_dir / "turnover_per_year.csv", index=False)
        p.to_csv(args.out_dir / "turnover_per_province_year.csv", index=False)
    x = t[t.year.between(FIRST, LAST)]
    print(f"release: {args.release_dir}\n")
    print(f"{FIRST}–{LAST}, per year (median): present {x.present.median():.0f}, newcomers {x.new.median():.0f}, "
          f"newcomer rate {round(100 * (x.new / x.present).median())}%, "
          f"not present the year before {round(100 * (x.not_prev / x.present).median())}%; "
          f"span first–last year per man (median) {span.median():.0f}\n")
    x = x.assign(decade=(x.year // 10) * 10)
    d = x.groupby("decade").agg(present=("present", "mean"), new=("new", "sum"), pres=("present", "sum"),
                                not_prev=("not_prev", "sum"), days=("sitting_days", "mean")).reset_index()
    d = pd.DataFrame({"decade": d.decade.map(lambda v: f"{v}s"), "present": d.present.round().astype(int),
                      "newcomers %": [pct(n, q) for n, q in zip(d.new, d.pres)],
                      "not prev. year %": [pct(n, q) for n, q in zip(d.not_prev, d.pres)],
                      "sitting days": d.days.round().astype(int)})
    print(md(d), "\n")
    q = p[p.year.between(FIRST, LAST)]
    men = a.drop_duplicates("id").set_index("id").provincie
    tot = q.groupby("provincie")[["present", "new", "not_prev"]].sum()
    s = pd.DataFrame({"province": tot.index, "men": men.value_counts().reindex(tot.index).values,
                      "present/yr (median)": q.groupby("provincie").present.median().reindex(tot.index).values,
                      "newcomers %": [pct(n, d_) for n, d_ in zip(tot.new, tot.present)],
                      "not prev. year %": [pct(n, d_) for n, d_ in zip(tot.not_prev, tot.present)],
                      "span (median)": span.groupby(men).median().reindex(tot.index).values})
    print(md(s.sort_values("men", ascending=False)), "\n")
    q = q[q.provincie != "(none)"].assign(decade=(q.year // 10) * 10)
    for col, lab in (("new", "newcomers %"), ("not_prev", "not present the year before %")):
        g = q.groupby(["decade", "provincie"])[["present", col]].sum()
        r = (100 * g[col] / g.present).round().astype(int).unstack("provincie").reset_index()
        r["decade"] = r.decade.map(lambda v: f"{v}s")
        print(f"{lab}, per decade\n\n{md(r)}\n")


if __name__ == "__main__":
    main()
