#!/usr/bin/env python3
"""Export the generation pilot queue for streamlit_worksheet (Delegate QA).

Maps pilot G ids → ``cons_id_str`` (worksheet ``delegate_id``) via
``release/release_20261221_rc6/g_number_assignment.json``, attaches commission
snippets from ``1705_1795/commissions/``, writes
``generation_pilot_1705_1795.json`` in the worksheet.

Run after ``check_commissions_1705_1795.py`` when commission data change:

    uv run python scripts/export_generation_pilot_streamlit.py
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
RELEASE = ROOT / "release/release_20261221_rc6"
GNUM = RELEASE / "g_number_assignment.json"
DEL = RELEASE / "delegates_1705_1795_20261221.json"
COMM = ROOT / "1705_1795/commissions/appointments_1705_1795.csv"
OUT = local_path("worksheet") / "generation_pilot_1705_1795.json"

# Keep in sync with docs/PILOT_GENERATIONS_1705_1795.md
PILOT: list[dict] = [
    {"rank": 1, "g_id": "G007971", "commission_signal": "first commission 1776; 4,177 rows before",
     "next_step": "RAA/Gelderland list in GENERATIONS; no single candidate in unique file"},
    {"rank": 2, "g_id": "G007886", "commission_signal": "Leonard fits 1705–1730 in unique file",
     "next_step": "Split early years to Leonard (RAA 16932); gap 1731–1752"},
    {"rank": 3, "g_id": "G007734", "commission_signal": "Friesland Adrianus from 1743; 2,455 rows before first commission",
     "next_step": "High confidence: reassign 1743+ per commissions; wrong generation on this id"},
    {"rank": 4, "g_id": "G007998", "commission_signal": "Gysbert Carel 1745–1755 (RAA 17443)",
     "next_step": "Split at 1745"},
    {"rank": 5, "g_id": "G008108", "commission_signal": "many commission_names_other (Lynden)",
     "next_step": "Pick among Lynden candidates by year (GENERATIONS)"},
    {"rank": 6, "g_id": "G008174", "commission_signal": "17th-c death 1676 on id",
     "next_step": "republic_add_ / RAA gap"},
    {"rank": 7, "g_id": "G008054", "commission_signal": "before first commission; Kempenaer candidates in unique file",
     "next_step": "Year split (GENERATIONS)"},
    {"rank": 8, "g_id": "G008468", "commission_signal": "before first 1785; other Wassenaer years",
     "next_step": "Three RAA Wassenaer vs commissions"},
    {"rank": 9, "g_id": "G008226", "commission_signal": "Hendrick / Willem Hendrik in unique file",
     "next_step": "Two-way split by year"},
    {"rank": 10, "g_id": "G008771", "commission_signal": "August Leopold / Gijsbert Jan in unique file",
     "next_step": "Two-way split"},
    {"rank": 11, "g_id": "G008510", "commission_signal": "Hendrik tot Zwollingerkamp in unique file",
     "next_step": "Redirect early blocks"},
    {"rank": 12, "g_id": "G008173", "commission_signal": "Pieck line in GENERATIONS",
     "next_step": "Multi-generation Gelderland Piecks"},
    {"rank": 13, "g_id": "G008287", "commission_signal": "Gelderland Wichbolt 1727/1738; Holland Anthonius 1757",
     "next_step": "Review only — pair with G008677; no auto-reversal on slicher forms",
     "related_g_ids": ["G008677"]},
    {"rank": 14, "g_id": "G007948", "commission_signal": "first commission 1723",
     "next_step": "Namesake before first commission"},
    {"rank": 15, "g_id": "G008105", "commission_signal": "heavy commission_names_other",
     "next_step": "Commission-years drive split"},
]


def surname_key(name: str) -> str:
    s = re.sub(r"\(.*?\)", "", name).split(",")[0].strip().lower()
    return re.sub(r"[^a-z]", "", s.replace("ij", "y"))[:8]


def main() -> None:
    gnum = pd.DataFrame(json.load(open(GNUM)))
    g_to_cons = dict(zip(gnum.g_id.astype(str), gnum.cons_id_str.astype(str)))
    delg = {d["id"]: d for d in json.load(open(DEL))}
    comm = pd.read_csv(COMM) if COMM.exists() else pd.DataFrame()

    rows: list[dict] = []
    for p in PILOT:
        gid = p["g_id"]
        cons = g_to_cons.get(gid)
        dmeta = delg.get(gid, {})
        name = dmeta.get("delegate_name", "").strip()
        raa = str(dmeta.get("RAA_nr", ""))
        comm_rows: list[dict] = []
        if not comm.empty and name:
            sk = surname_key(name)
            sub = comm[comm.rough_name.str.lower().str.contains(sk[:5], na=False)]
            if raa.isdigit():
                sub = sub[(sub.raa_id == raa) | sub.raa_id.isna() | (sub.raa_id == "")]
            for r in sub.sort_values("date").head(8).itertuples():
                comm_rows.append({
                    "date": r.date, "province": r.province,
                    "rough_name": r.rough_name, "raa_id": r.raa_id,
                })
        related = []
        for rg in p.get("related_g_ids", []):
            rc = g_to_cons.get(rg)
            if rc:
                related.append({"g_id": rg, "delegate_id": rc,
                                "name": delg.get(rg, {}).get("delegate_name", "")})
        if not cons:
            print(f"warning: no cons_id for {gid}")
            continue
        rows.append({
            "rank": p["rank"],
            "g_id": gid,
            "delegate_id": cons,
            "name": name,
            "raa_nr": raa,
            "commission_signal": p["commission_signal"],
            "next_step": p["next_step"],
            "commissions": comm_rows,
            "related": related,
        })

    payload = {
        "generated": date.today().isoformat(),
        "source_release": RELEASE.name,
        "doc": "republic_delegates_data/docs/PILOT_GENERATIONS_1705_1795.md",
        "delegates": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} pilot delegates -> {OUT}")


if __name__ == "__main__":
    main()