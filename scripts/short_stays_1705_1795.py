#!/usr/bin/env python3
"""Review sheet: short stays (fewer than 5 sitting days in a year) of a man who was dead or under 18 that year.

Most such short stays are linking errors: a namesake from another generation got a few rows. For each (man, year)
the sheet lists the RAA men of the same surname who were alive, 18 or over, and had a States General term in that
year (terms widened by up to 3 years on each side, the gap rule), as candidates. Nothing is applied: the editor
decides per (man, year) and the decisions are read back later.

Run: ``uv run --with pandas --with pyarrow --with openpyxl scripts/short_stays_1705_1795.py --release-dir DIR
[--out review/short_stays_impossible_1705_1795_<date>.xlsx]``. Never overwrites an existing sheet.
"""
from __future__ import annotations

import argparse
import datetime as dt
import pickle
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
EXTAB = local_path("raa_extab")
DECISIONS = ["move to candidate", "move to other man", "keep", "remove (not a delegate)", "unsure"]
REASONS = ["namesake, other generation", "HTR misreading", "two ids for one man", "life years in RAA wrong",
           "extraordinary mission", "other"]
GAP = 3


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return re.sub(r"[^a-z]", "", "".join(c for c in s if not unicodedata.combining(c)).replace("ij", "y"))


def yr(v) -> str:
    return "?" if v is None or v != v else str(int(v))


def num(v):
    n = pd.to_numeric(v, errors="coerce")
    return None if pd.isna(n) else int(n)


def sg_men(extab: Path) -> pd.DataFrame:
    """RAA men with a States General term: id, name, life years, term years (start, end)."""
    ex = pickle.load(open(extab, "rb"))
    a, i, p = ex["aanstelling"], ex["instelling"].set_index("id").naam, ex["persoon"]
    a = a[a.instelling_id.map(i).astype(str).str.startswith("Staten-Generaal")].copy()
    fn = ex["functie"].set_index("id").naam
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from add_raa_evidence import is_sg_delegate_function
    a = a[a.functie_id.map(fn).map(is_sg_delegate_function)]   # delegates, not the griffier or staff
    a["b"] = pd.to_numeric(a.beginjaar, errors="coerce")
    a["e"] = pd.to_numeric(a.eindjaar, errors="coerce").fillna(a.b)
    p = p.set_index("id")
    a = a.dropna(subset=["b", "persoon_id"])
    a["pid"] = a.persoon_id.astype(int)
    a["sur"] = a.pid.map(p.geslachtsnaam).map(fold)
    a["name"] = a.pid.map(lambda k: " ".join(str(x) for x in (p.at[k, "voornaam"], p.at[k, "tussenvoegsel"],
                                                               p.at[k, "geslachtsnaam"]) if pd.notna(x) and x))
    a["born"] = a.pid.map(p.geboortejaar).map(num)
    a["died"] = a.pid.map(p.overlijdensjaar).map(num)
    return a[["pid", "sur", "name", "born", "died", "b", "e"]]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--release-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path,
                    default=ROOT / f"review/short_stays_impossible_1705_1795_{dt.date.today():%Y%m%d}.xlsx")
    ap.add_argument("--extab", type=Path, default=EXTAB)
    args = ap.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} exists: not overwritten")
    a = pd.read_json(next(args.release_dir.glob("attendance_1705_1795_*.json")))
    a["date"] = pd.to_datetime(a.date)
    a["y"] = a.date.dt.year
    a = a[a.split == 0]
    d = pd.read_json(next(args.release_dir.glob("delegates_1705_1795_*.json")), dtype=False)
    d = d.drop_duplicates("id").set_index("id")
    g = a.groupby(["id", "y"]).agg(days=("date", "nunique"), dates=("date", lambda s: ", ".join(sorted(s.dt.strftime("%m-%d")))))
    g = g[g.days < 5].reset_index()
    g["born"], g["died"] = g.id.map(d.birth_year).map(num), g.id.map(d.death_year).map(num)
    dead = g.died.notna() & (g.y > g.died.fillna(9999))
    young = g.born.notna() & (g.y - g.born.fillna(0) < 18)
    g = g[dead | young].copy()
    g["why"] = ["dead" if dd else "under 18" for dd in dead[g.index]]
    tot = a.groupby("id").agg(career_days=("date", "nunique"), first=("y", "min"), last=("y", "max"))
    g = g.join(tot, on="id")
    g["name"], g["province"], g["RAA_nr"] = g.id.map(d.delegate_name), g.id.map(d.provincie), g.id.map(d.RAA_nr)
    sg = sg_men(args.extab)

    def cands(r) -> str:
        sur = fold(str(r["name"]).split(",")[0])
        c = sg[(sg.sur == sur) & (sg.b - GAP <= r.y) & (sg.e + GAP >= r.y)
               & ~(sg.died.notna() & (sg.died < r.y)) & ~(sg.born.notna() & (r.y - sg.born < 18))]
        c = c.drop_duplicates("pid")
        return "; ".join(f"{x.pid} {x.name} ({yr(x.born)}–{yr(x.died)})" for x in c.itertuples())

    g["candidates"] = g.apply(cands, axis=1)
    g["decision"], g["to_id"], g["reason"], g["note"] = None, None, None, None
    cols = ["y", "province", "name", "id", "RAA_nr", "born", "died", "why", "days", "dates", "career_days", "first",
            "last", "candidates", "decision", "to_id", "reason", "note"]
    g = g.sort_values(["y", "province", "name"])[cols]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    readme = wb.active
    readme.title = "readme"
    for line in [
        "Short stays (fewer than 5 sitting days in a year) of a man who was dead or under 18 in that year (1705–1795).",
        "One row per man and year. candidates: RAA men of the same surname, alive and 18+, with a States General term",
        f"in that year (terms widened by {GAP} years each side). career_days/first/last: the man's whole record.",
        "Fill in: decision (move to candidate / move to other man / keep / remove / unsure), to_id (RAA number),",
        "reason, note. Nothing is applied until the decisions are read back.",
        f"Built by scripts/short_stays_1705_1795.py from {args.release_dir}.",
    ]:
        readme.append([line])
    readme.column_dimensions["A"].width = 110
    ws = wb.create_sheet("short stays")
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
    for x in g.itertuples(index=False):
        ws.append([None if (isinstance(v, float) and v != v) else v for v in x])
    n = ws.max_row
    lists = wb.create_sheet("lists")
    for i, v in enumerate(DECISIONS, 1):
        lists.cell(i, 1, v)
    for i, v in enumerate(REASONS, 1):
        lists.cell(i, 2, v)
    for col, ref in (("decision", f"lists!$A$1:$A${len(DECISIONS)}"), ("reason", f"lists!$B$1:$B${len(REASONS)}")):
        dv = DataValidation(type="list", formula1=ref, allow_blank=True)
        letter = ws.cell(1, cols.index(col) + 1).column_letter
        dv.add(f"{letter}2:{letter}{n}")
        ws.add_data_validation(dv)
    ws.freeze_panes = "D2"
    ws.auto_filter.ref = ws.dimensions
    widths = {"name": 38, "dates": 26, "candidates": 60, "note": 40, "province": 12}
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = widths.get(c, 10)
    wb.save(args.out)
    print(f"{len(g)} man-years ({g.id.nunique()} men; dead {int((g.why == 'dead').sum())}, under 18 "
          f"{int((g.why == 'under 18').sum())}; with candidates {int((g.candidates != '').sum())}) -> {args.out}")
    print(g.groupby((g.y // 10) * 10).size().to_dict())


if __name__ == "__main__":
    main()
