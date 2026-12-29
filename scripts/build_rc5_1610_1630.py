#!/usr/bin/env python3
"""1610–1630 v1.0-rc5: rc4 with Frisian delegates moved from their low RAA id to the 20000+ id of the same man.

Frisian double RAA ids: two numbers for one regent from the database conversion; the 20000+ record is the right
one (user, 2026-12-27; Frisians only). Pairs from abbrd (``build_release_1705_1795_rc6.frisian_aliases``) and from
``raa_aliases/raa_doubles.csv`` (period 1610_1630; user 2026-12-29: "merge the RAA doubles"; Lycklama 12502 →
21184 and Eysinga 12524 → 21206 had their rows on the low id). Only ``matched_id`` changes (delegates,
attendance long and wide, lookups); persons, attendance rows and G numbers are unchanged. Refuses if a new id is
already used by another delegate. Writes rc5 files beside rc4 and ``raa_changes_1610_1630_v1.0-rc5.csv``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_rc2_1610_1630 import CONS  # noqa: E402
from build_release_1705_1795_rc6 import frisian_aliases  # noqa: E402

OLD, NEW = "v1.0-rc4", "v1.0-rc5"
DOUBLES = ROOT / "raa_aliases/raa_doubles.csv"


def main() -> None:
    for f in ("delegates", "attendance_long", "attendance_wide"):
        if (CONS / f"{f}_1610_1630_{NEW}.parquet").exists():
            raise SystemExit(f"{f} {NEW} exists: not overwritten")
    alias = frisian_aliases()
    dbl = pd.read_csv(DOUBLES, dtype=str)
    dbl = dbl[dbl.period == "1610_1630"]
    alias |= dict(zip(dbl.alias_id, dbl.canonical_id))

    d = pd.read_parquet(CONS / f"delegates_1610_1630_{OLD}.parquet")
    a = pd.read_parquet(CONS / f"attendance_long_1610_1630_{OLD}.parquet")
    w = pd.read_parquet(CONS / f"attendance_wide_1610_1630_{OLD}.parquet")
    lk = json.loads((CONS / f"delegate_id_lookups_1610_1630_{OLD}.json").read_text())

    cur = d.matched_id.fillna("").astype(str).str.removesuffix(".0")
    change = {u: alias[m] for u, m in zip(d.unified_id, cur) if m in alias}
    used = set(cur) - {""}
    clash = {u: v for u, v in change.items() if v in used}
    if clash:
        raise SystemExit(f"new ids already used by another delegate: {clash}")

    ch = d[d.unified_id.isin(change)][["unified_id", "NAAM", "PROV", "matched_id"]].rename(
        columns={"NAAM": "delegate", "matched_id": "old RAA"})
    ch["new RAA"] = ch.unified_id.map(change)
    ch["source"] = ["raa_doubles.csv" if str(o) in set(dbl.alias_id) else "abbrd Frisian pair" for o in ch["old RAA"]]
    ch["attendance rows"] = ch.unified_id.map(a.unified_id.value_counts()).fillna(0).astype(int)

    for t in (d, a, w):
        if "matched_id" in t.columns:
            t["matched_id"] = [change.get(u, m) for u, m in zip(t.unified_id, t.matched_id)]
    lk["matched_id_to_unified"] = {m: g for m, g in zip(d.matched_id, d.unified_id) if isinstance(m, str) and m}
    d.to_parquet(CONS / f"delegates_1610_1630_{NEW}.parquet", index=False)
    a.to_parquet(CONS / f"attendance_long_1610_1630_{NEW}.parquet", index=False)
    w.to_parquet(CONS / f"attendance_wide_1610_1630_{NEW}.parquet", index=False)
    (CONS / f"delegate_id_lookups_1610_1630_{NEW}.json").write_text(
        json.dumps(lk, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ch.to_csv(CONS / f"raa_changes_1610_1630_{NEW}.csv", index=False)
    print(ch.to_string(index=False))
    print(f"changed {len(change)} delegates ({int(a.unified_id.isin(change).sum())} attendance rows)")


if __name__ == "__main__":
    main()
