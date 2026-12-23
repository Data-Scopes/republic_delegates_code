#!/usr/bin/env python3
"""1610–1630 v1.0-rc3: rc2 with corrected RAA numbers (``matched_id``).

Sources of a correction, in order of precedence:
0. **decision**: ``1610_1630/corrections/raa_decisions.csv``, single cases the user decided outside the review sheet.
1. **review**: a verdict in ``review/raa_review_1610_1630.xlsx`` (cand k → that candidate's RAA; other RAA → the
   number given; no RAA person → empty; current is right / unsure / empty → no change).
2. **index**: ``1610_1630/index/rgp_index_delegates_vol1_7_matches.csv`` (``scripts/rgp_index_delegates.py``),
   verdict ``differs`` with one person by index (RAA duplicates of one person count as one; the lowest number is
   taken), and an rc2 initial that contradicts neither the index's first name nor the RAA person's.

Where a review verdict and the index disagree, the review wins and the row is listed as a conflict.
Persons, attendance rows and G numbers are unchanged; only ``matched_id`` changes (delegates, attendance_long, the
lookups). Writes rc3 files beside rc2 and ``raa_changes_1610_1630_v1.0-rc3.csv``.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_rc2_1610_1630 import CONS  # noqa: E402

OLD, NEW = "v1.0-rc2", "v1.0-rc3"
REVIEW = ROOT / "review" / "raa_review_1610_1630.xlsx"
INDEX = ROOT / "1610_1630" / "index" / "rgp_index_delegates_vol1_7_matches.csv"
DECISIONS = ROOT / "1610_1630" / "corrections" / "raa_decisions.csv"


def main() -> None:
    rv = pd.read_excel(REVIEW, sheet_name="review", dtype=str)
    human = {}
    for _, r in rv.iterrows():
        v = str(r["verdict"]) if pd.notna(r["verdict"]) else ""
        if (m := re.fullmatch(r"cand ?(\d)", v.strip())):
            human[r.unified_id] = (str(r[f"cand {m.group(1)} RAA"]).removesuffix(".0"), v)
        elif v == "other RAA":
            human[r.unified_id] = (str(r["right RAA (if other)"]).removesuffix(".0"), v)
        elif v == "no RAA person":
            human[r.unified_id] = ("", v)
    for _, r in pd.read_csv(DECISIONS, dtype=str).iterrows():
        human[r.unified_id] = (r.raa, f"decision {r.decided}")

    idx = pd.read_csv(INDEX, dtype=str)
    by_index = {}
    for _, r in idx.iterrows():
        if (r["verdict"] != "differs" or "no" in (r["initial agrees"], r["RAA initial agrees"])
                or int(r["n RAA by index"]) != 1):
            continue
        ids = sorted(int(k.split()[0]) for k in str(r["RAA by index"]).split("; "))
        by_index[r.unified_id] = (str(ids[0]), str(r["index"])[:300])

    d = pd.read_parquet(CONS / f"delegates_1610_1630_{OLD}.parquet")
    a = pd.read_parquet(CONS / f"attendance_long_1610_1630_{OLD}.parquet")
    w = pd.read_parquet(CONS / f"attendance_wide_1610_1630_{OLD}.parquet")
    cur = dict(zip(d.unified_id, d.matched_id.astype(str)))
    rows = []
    for u in sorted(set(human) | set(by_index)):
        h, i = human.get(u), by_index.get(u)
        new, source = (h[0], f"review: {h[1]}") if h else (i[0], "index")
        conflict = bool(h and i and h[0] != i[0])
        if new == cur.get(u) and not conflict:
            continue
        rows.append({"unified_id": u, "delegate": d.loc[d.unified_id == u, "NAAM"].iloc[0], "old RAA": cur.get(u),
                     "new RAA": new, "source": source, "index RAA": i[0] if i else "",
                     "conflict review vs index": conflict, "index evidence": i[1] if i else ""})
    ch = pd.DataFrame(rows)
    change = {r.unified_id: r["new RAA"] for _, r in ch.iterrows() if r["new RAA"] != r["old RAA"]}

    d["matched_id"] = [change.get(u, m) for u, m in zip(d.unified_id, d.matched_id)]
    a["matched_id"] = [change.get(u, m) for u, m in zip(a.unified_id, a.matched_id)]
    lookups = {"matched_id_to_unified": {m: g for m, g in zip(d.matched_id, d.unified_id) if isinstance(m, str) and m},
               "id_persoon_to_unified": json.loads((CONS / f"delegate_id_lookups_1610_1630_{OLD}.json").read_text())
               ["id_persoon_to_unified"]}
    d.to_parquet(CONS / f"delegates_1610_1630_{NEW}.parquet", index=False)
    a.to_parquet(CONS / f"attendance_long_1610_1630_{NEW}.parquet", index=False)
    w.to_parquet(CONS / f"attendance_wide_1610_1630_{NEW}.parquet", index=False)
    (CONS / f"delegate_id_lookups_1610_1630_{NEW}.json").write_text(
        json.dumps(lookups, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ch.to_csv(CONS / f"raa_changes_1610_1630_{NEW}.csv", index=False)
    print(f"changed {len(change)} delegates ({int(a.unified_id.isin(change).sum())} attendance rows); "
          f"by source {ch[ch['new RAA'] != ch['old RAA']].source.value_counts().to_dict()}; "
          f"conflicts {int(ch['conflict review vs index'].sum())}")
    dup = d[d.matched_id.astype(str).ne("") & d.matched_id.notna()].matched_id.value_counts()
    print("RAA numbers now used by more than one delegate:", dup[dup > 1].to_dict())


if __name__ == "__main__":
    main()
