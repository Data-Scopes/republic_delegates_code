#!/usr/bin/env python3
"""Compare the rc6-based 1705–1795 release with final_release_20260701 (``docs/COMPARE_RELEASE_1705_1795.md``).

Prints: size and checks per release (life years from the delegate table), the days only in the old release and
the day/month-swap test, the president days, and how far the old release's row life years differ from the table.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "release/final_release_20260701"
NEW = ROOT / "release/release_20261221_rc6"
RC6 = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.parquet"


def load(path: Path, table: pd.DataFrame) -> pd.DataFrame:
    a = pd.read_json(path)
    a["day"] = pd.to_datetime(a.date, unit="ms") if pd.api.types.is_numeric_dtype(a.date) else pd.to_datetime(a.date)   # ms (old releases) or ISO
    y = a.day.dt.year
    b, d = (pd.to_numeric(a.id.map(table[c]), errors="coerce") for c in ("birth_year", "death_year"))
    a["bad"] = ((y - b) < 18) | (y > d)
    a["row_birth_differs"] = pd.to_numeric(a.birth_year, errors="coerce").fillna(-1) != b.fillna(-1)
    return a


def main() -> None:
    def table(p: Path) -> pd.DataFrame:
        return pd.DataFrame(json.load(open(p))).drop_duplicates("id").set_index("id")

    o = load(OLD / "attendance_1705_1795_20260701.json", table(OLD / "delegates_1705_1795_20260701.json"))
    n = load(NEW / "attendance_1705_1795_20261221.json", table(NEW / "delegates_1705_1795_20261221.json"))
    rows = {}
    for k, a in (("old", o), ("new", n)):
        p = a[a.president == 1]
        rows[k] = {"rows": len(a), "sitting days": a.day.nunique(), "Sundays": int((a.drop_duplicates("day").day.dt.dayofweek == 6).sum()),
                   "same person twice on a day": int(a.duplicated(["id", "day"]).sum()),
                   "under 18 or dead (table life years)": int(a.bad.sum()),
                   "rows whose birth year differs from the table": int(a.row_birth_differs.sum()),
                   "president rows": len(p), "days with two presidents": int((p.groupby("day").size() > 1).sum())}
    print(pd.DataFrame(rows).to_string())

    r6 = pd.read_parquet(RC6, columns=["j", "m", "d"])
    d6 = set(pd.to_datetime(dict(year=r6.j, month=r6.m, day=r6.d)))
    only = sorted(set(o.day) - d6)
    s = pd.Series(only)
    print(f"\nold-release days not in rc6: {len(only)} ({int(o.day.isin(only).sum())} rows)")
    print("  weekday:", s.dt.day_name().value_counts().to_dict())
    print(f"  day number <= 12: {(s.dt.day <= 12).mean():.3f} (all rc6 days {(pd.Series(sorted(d6)).dt.day <= 12).mean():.3f})")
    sw = {t: pd.Timestamp(year=t.year, month=t.day, day=t.month) for t in only if t.day <= 12}
    hit = {t: u for t, u in sw.items() if u in d6}
    print(f"  day/month swapped back is an rc6 day: {len(hit)} of {len(only)}")
    os_, ns = o.groupby("day").id.apply(set), n.groupby("day").id.apply(set)
    j = pd.Series([len(os_[t] & ns[u]) / len(os_[t] | ns[u]) for t, u in hit.items() if u in ns.index])
    print(f"  person overlap with the swapped-back day: median {j.median():.2f}, > 0.7 in {(j > 0.7).mean():.2f}")
    co, cn = o.groupby("day").size(), n.groupby("day").size()
    back = list(hit.values())
    print(f"  rows on the swapped-back days: old {int(co.reindex(back).fillna(0).sum())}, new {int(cn.reindex(back).fillna(0).sum())}")

    po = o[o.president == 1].drop_duplicates("day").set_index("day").id
    pn = n[n.president == 1].set_index("day").id
    jj = pd.concat([po, pn], axis=1, keys=["o", "n"], sort=True)
    print(f"\npresident days: in both {int(jj.notna().all(axis=1).sum())}, same G {int((jj.o == jj.n).sum())}, "
          f"only old {int((jj.o.notna() & jj.n.isna()).sum())}, only new {int((jj.n.notna() & jj.o.isna()).sum())}")


if __name__ == "__main__":
    main()
