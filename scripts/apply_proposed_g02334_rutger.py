#!/usr/bin/env python3
"""Apply PROPOSED_EDITS_G02334_RUTGER_HAERSOLTE.md to rc1 parquet + lookups (local only)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CONS = ROOT / "1610_1630" / "consolidated"
LONG = CONS / "attendance_long_1610_1630_v1.0-rc1.parquet"
WIDE = CONS / "attendance_wide_1610_1630_v1.0-rc1.parquet"
LOOKUPS = CONS / "delegate_id_lookups_1610_1630_v1.0-rc1.json"


def patch_lookups() -> None:
    data = json.loads(LOOKUPS.read_text(encoding="utf-8"))
    m = data.get("id_persoon_to_unified") or data
    if "208430.0" in m:
        m["208430.0"] = "G02307"
    if "189678.0" in m:
        m["189678.0"] = "G02334"
    LOOKUPS.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def patch_attendance_long() -> pd.DataFrame:
    df = pd.read_parquet(LONG)
    df = df.copy()
    # G02448 → G02334
    m48 = df["unified_id"] == "G02448"
    df.loc[m48, "unified_id"] = "G02334"
    df.loc[m48, "NAAM"] = "ID_189678"
    df.loc[m48, "PROV"] = "Friesland"
    # G02334 wrong placeholder
    m34 = (df["unified_id"] == "G02334") & (df["NAAM"].astype(str) == "ID_208430")
    df.loc[m34, "NAAM"] = "ID_189678"
    df.loc[m34, "PROV"] = "Friesland"
    df = df.drop_duplicates(subset=["date", "unified_id"], keep="last")
    assert (df["unified_id"] == "G02448").sum() == 0
    df.to_parquet(LONG, index=False)
    return df


def patch_attendance_wide() -> None:
    """Wide is delegate × day matrix; merge G02448 row into G02334 then drop orphan."""
    if not WIDE.exists():
        return
    wide = pd.read_parquet(WIDE)
    meta = {"unified_id", "NAAM", "PROV"}
    date_cols = [c for c in wide.columns if c not in meta]
    m48 = wide["unified_id"] == "G02448"
    m34 = wide["unified_id"] == "G02334"
    if m48.any() and m34.any():
        i34 = wide.index[m34][0]
        i48 = wide.index[m48][0]
        for c in date_cols:
            v48 = wide.at[i48, c]
            v34 = wide.at[i34, c]
            if int(v48 or 0) == 1 and int(v34 or 0) != 1:
                wide.at[i34, c] = 1
        wide = wide.drop(index=i48)
    wide.loc[wide["unified_id"] == "G02334", "NAAM"] = "ID_189678"
    wide.loc[wide["unified_id"] == "G02334", "PROV"] = "Friesland"
    wide.to_parquet(WIDE, index=False)


def main() -> None:
    patch_lookups()
    patch_attendance_long()
    patch_attendance_wide()
    print("Patched lookups, attendance_long, attendance_wide.")
    print("Re-run: python scripts/inventory_keep.py")


if __name__ == "__main__":
    main()