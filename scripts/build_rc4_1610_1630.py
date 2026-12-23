#!/usr/bin/env python3
"""1610–1630 v1.0-rc4: rc3 with persons that were split over two G ids merged into one.

The pairs are the delegates that rc3 gives the same RAA number (``docs/INDEX_1610_1630.md``): 15 split at 1626
(1610–1625 and 1626–1630 were matched separately) and two splits inside 1610–1625. None of the pairs share an
attendance day. Left out: C.M. Schagen (G02019) / Pieter Jansz. Schagen (G02355): G02019 may hold two men.

The lower G number is kept (as for G02448 → G02334). Delegates: the merged row goes, the kept row's dates span
both. Attendance long: the merged id's rows take the kept id. Wide: the two rows are combined per date. Lookups
point at the kept id. Also: wide's ``matched_id`` is taken from the delegate table (rc3 had left rc2's values).
Writes rc4 files and ``g_merges_1610_1630_v1.0-rc4.csv``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_rc2_1610_1630 import CONS  # noqa: E402

OLD, NEW = "v1.0-rc3", "v1.0-rc4"
LEAVE = {"14966"}  # Schagen: see the docstring


def main() -> None:
    d = pd.read_parquet(CONS / f"delegates_1610_1630_{OLD}.parquet")
    a = pd.read_parquet(CONS / f"attendance_long_1610_1630_{OLD}.parquet")
    w = pd.read_parquet(CONS / f"attendance_wide_1610_1630_{OLD}.parquet")
    lk = json.loads((CONS / f"delegate_id_lookups_1610_1630_{OLD}.json").read_text())

    has = d[d.matched_id.notna() & (d.matched_id.astype(str) != "")]
    pairs = has.groupby("matched_id").unified_id.agg(sorted)
    pairs = pairs[(pairs.str.len() == 2) & ~pairs.index.isin(LEAVE)]
    assert (has.groupby("matched_id").size() <= 2).all()
    merge = {ids[1]: ids[0] for ids in pairs}
    days = a[a.presence_value > 0].groupby("unified_id").date.agg(set)
    for gone, keep in merge.items():
        assert not (days.get(gone, set()) & days.get(keep, set())), (gone, keep)

    log = []
    for raa, (keep, gone) in pairs.items():
        k, g = d[d.unified_id == keep].iloc[0], d[d.unified_id == gone].iloc[0]
        log.append({"kept": keep, "kept name": k.NAAM, "merged": gone, "merged name": g.NAAM, "RAA": raa,
                    "kept span": f"{k.min_date} … {k.max_date}", "merged span": f"{g.min_date} … {g.max_date}",
                    "merged attendance rows": int((a.unified_id == gone).sum())})
        i = d.index[d.unified_id == keep][0]
        d.at[i, "min_date"] = min(str(k.min_date), str(g.min_date))
        d.at[i, "max_date"] = max(str(k.max_date), str(g.max_date))
        if pd.isna(k.Id_persoon) and pd.notna(g.Id_persoon):
            d.at[i, "Id_persoon"] = g.Id_persoon

        wk, wg = w.index[w.unified_id == keep][0], w.index[w.unified_id == gone][0]
        dates = [c for c in w.columns if c[:2] in ("16",)]
        kv, gv = w.loc[wk, dates], w.loc[wg, dates]
        w.loc[wk, dates] = kv.where(kv.isin([1.0, 2.0]), gv)
    d = d[~d.unified_id.isin(merge)].reset_index(drop=True)
    a["unified_id"] = a.unified_id.replace(merge)
    w = w[~w.unified_id.isin(merge)].reset_index(drop=True)
    w["matched_id"] = w.unified_id.map(dict(zip(d.unified_id, d.matched_id)))
    a["matched_id"] = a.unified_id.map(dict(zip(d.unified_id, d.matched_id)))
    assert not a.duplicated(["unified_id", "date"]).any()
    assert set(a.unified_id) <= set(d.unified_id) and set(w.unified_id) == set(d.unified_id) & set(w.unified_id)

    lookups = {"matched_id_to_unified": {m: g for m, g in zip(d.matched_id, d.unified_id) if isinstance(m, str) and m},
               "id_persoon_to_unified": {p: merge.get(g, g) for p, g in lk["id_persoon_to_unified"].items()}}
    d.to_parquet(CONS / f"delegates_1610_1630_{NEW}.parquet", index=False)
    a.to_parquet(CONS / f"attendance_long_1610_1630_{NEW}.parquet", index=False)
    w.to_parquet(CONS / f"attendance_wide_1610_1630_{NEW}.parquet", index=False)
    (CONS / f"delegate_id_lookups_1610_1630_{NEW}.json").write_text(
        json.dumps(lookups, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    pd.DataFrame(log).to_csv(CONS / f"g_merges_1610_1630_{NEW}.csv", index=False)
    print(f"merged {len(merge)} ids; delegates {len(d)}; attendance rows {len(a)} "
          f"({sum(r['merged attendance rows'] for r in log)} re-keyed); wide {w.shape}")
    print(pd.DataFrame(log)[["kept", "kept name", "merged", "merged name", "RAA"]].to_string(index=False))


if __name__ == "__main__":
    main()
