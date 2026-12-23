#!/usr/bin/env python3
"""1610–1630 v1.0-rc2: the consolidation notebook's own release-candidate outputs, in the rc1 file layout.

What was wrong in rc1 (``docs/CHECK_JOIN_1610_1630.md``): the files were packaged from two runs. The delegate
table came from ``06_consolidation_1610_1630.ipynb`` (its ``deputies_unified_registry_1610_1630_v1.0_rc1.csv``),
but the attendance and the id lookups from an earlier run of ``06_consolidate_obsolete.ipynb``, which numbered
the G ids differently (G02000 = Goes in the table, Witsen in the attendance). The earlier run also had a
31-day block of 1610 under 37 ids and about 1,000 fewer presences a year in 1611–1625.

rc2 takes all files from the one run of ``06_consolidation_1610_1630.ipynb`` (cell 90, ``VERSION =
'v1.0_rc1'``), in ``notebook-archive/notebooks/republic/from_republic_clean/1626_1630/data/consolidated``:
- delegates ← ``deputies_unified_registry_1610_1630_v1.0_rc1.csv`` (same columns as rc1);
- attendance_long ← ``attendance_long_1610_1630_unified_v1.0_rc1.csv``: rc1's columns (``presence_value`` 2 =
  presided, else 1; ``is_president``) plus ``matched_id`` and ``Id_persoon`` per row;
- attendance_wide ← ``attendance_wide_1610_1630_unified_v1.0_rc1.csv``;
- id lookups: built from the delegate table, in rc1's form.
One repair: the 82 attendance rows (and 1 wide row) of "N.N., ?" (Holland, 1626–1630) have no id in the
notebook output (it joins on ``matched_id``, which N.N. lacks); they get the id of the delegate table's single
"N.N., ?" Holland row.
Not changed: the RAA numbers (``matched_id``); several point at a namesake from another century, which needs a
review (``scripts/raa_review_1610_1630.py``).
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CONS = ROOT / "1610_1630" / "consolidated"
SRC = (Path.home() / "develop" / "notebook-archive" / "notebooks" / "republic" / "from_republic_clean" / "1626_1630"
       / "data" / "consolidated")
SOURCES = {"delegates": "deputies_unified_registry_1610_1630_v1.0_rc1.csv",
           "long": "attendance_long_1610_1630_unified_v1.0_rc1.csv",
           "wide": "attendance_wide_1610_1630_unified_v1.0_rc1.csv"}
ABBRD = Path("/Volumes/2tb disk/datasets/republic/gedelegeerden/abbrd.parquet")
NEW = "v1.0-rc2"
PREPS = {"van", "de", "der", "den", "ten", "ter", "von", "le", "la", "du", "vanden", "vander"}


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return re.sub(r"[^a-z]", "", "".join(c for c in s if not unicodedata.combining(c)).replace("ij", "y"))


def surname(row) -> str:
    """kanonieke_naam, else from NAAM: "Verwer, Thomas" → Verwer; "T. Verwer" → Verwer."""
    k = row.kanonieke_naam if isinstance(row.kanonieke_naam, str) and row.kanonieke_naam.strip() else ""
    if k:
        return k
    naam = str(row.NAAM or "")
    head = naam.split(",")[0] if "," in naam else naam
    head = re.sub(r"\(.*?\)", " ", head)
    ws = [w for w in re.findall(r"[A-Za-zÀ-ÿ]{2,}", head) if w.lower() not in PREPS]
    return ws[-1] if ws else ""


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    dep = pd.read_csv(SRC / SOURCES["delegates"], dtype=str)
    long = pd.read_csv(SRC / SOURCES["long"], dtype=str, low_memory=False)
    wide = pd.read_csv(SRC / SOURCES["wide"], low_memory=False)

    nn = dep[(dep.NAAM.str.strip() == "N.N., ?") & (dep.PROV == "Holland")]
    assert len(nn) == 1, "expected one N.N. Holland row"
    nn_id = nn.unified_id.iloc[0]
    fix_long = long.unified_id.isna() & (long.NAAM.str.strip() == "N.N., ?") & (long.PROV == "Holland")
    long.loc[fix_long, "unified_id"] = nn_id
    fix_wide = wide.unified_id.isna() & (wide.NAAM.astype(str).str.strip() == "N.N., ?")
    wide.loc[fix_wide, "unified_id"] = nn_id
    assert long.unified_id.notna().all() and wide.unified_id.notna().all()
    assert not long.duplicated(["unified_id", "date"]).any()

    dep["Id_persoon"] = pd.to_numeric(dep.Id_persoon)
    pres = long.president.astype(int)
    long_out = pd.DataFrame({"unified_id": long.unified_id, "NAAM": long.NAAM, "PROV": long.PROV, "date": long.date,
                             "presence_value": 1 + pres, "is_president": pres,
                             "matched_id": long.matched_id.str.replace(r"\.0$", "", regex=True),
                             "Id_persoon": pd.to_numeric(long.Id_persoon)})
    meta = ["unified_id", "NAAM", "PROV"]
    wide_out = wide[meta + [c for c in wide.columns if c not in meta]]

    lookups = {
        "matched_id_to_unified": {m: g for m, g in zip(dep.matched_id, dep.unified_id) if isinstance(m, str)},
        "id_persoon_to_unified": {f"{p:.1f}": g for p, g in zip(dep.Id_persoon, dep.unified_id) if p == p},
    }
    dep.to_parquet(CONS / f"delegates_1610_1630_{NEW}.parquet", index=False)
    long_out.to_parquet(CONS / f"attendance_long_1610_1630_{NEW}.parquet", index=False)
    wide_out.to_parquet(CONS / f"attendance_wide_1610_1630_{NEW}.parquet", index=False)
    (CONS / f"delegate_id_lookups_1610_1630_{NEW}.json").write_text(
        json.dumps(lookups, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"delegates {len(dep)}; attendance rows {len(long_out)} ({int(fix_long.sum())} N.N. rows given {nn_id}); "
          f"ids {long_out.unified_id.nunique()}; wide {wide_out.shape}")
    for k, f in SOURCES.items():
        print(f"source {k}: {f} sha256 {sha256(SRC / f)}")


if __name__ == "__main__":
    main()
