"""Turn the evident hints of add_raa_evidence.py into verdicts (in place; human verdicts and notes are kept).

    uv run --project ~/develop/dighum_template/packages/table_editor \
        python scripts/apply_evident_verdicts.py review/review_reassignments_1705_1795.xlsx

User, 2026-12-22: "if it is evident, i would just fix them with a cursory review" / "apply the evident hints
as verdicts".

rows tab: `verdict` (dropdown: the pairs tab's verdicts) where the row's hint is evident: code right, review
right, other person (the man in other_id). Hints starting with "check" are left empty.
pairs tab: `verdict` only where the pair's evident rows all say the same and at most MAX_CHECK of its rows
need a check; else empty with a note "auto: mixed". Every automatic value is marked in `note`
("auto <date>: ..."), so a cursory review can tell it from a human one. Cells that already hold a value are
never overwritten. Refuses to write while the workbook is open in Excel.
"""
from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.worksheet.datavalidation import DataValidation

VERDICTS = ["review right", "code right", "other person", "unsure"]
MAX_CHECK = 0.05
TODAY = dt.date.today().isoformat()


def verdict_of(hint) -> str | None:
    h = str(hint or "")
    for v in ("code right", "review right", "other person"):
        if h.startswith(v):
            return v
    return None


def column(ws, name: str) -> int:
    head = [c.value for c in ws[1]]
    if name in head:
        return head.index(name) + 1
    k = ws.max_column + 1
    ws.cell(row=1, column=k, value=name)
    return k


def blank(v) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("workbook", type=Path)
    a = ap.parse_args()
    path = a.workbook.resolve()
    if (path.parent / f"~${path.name}").exists():
        raise SystemExit(f"{path.name} is open in Excel (lock file): close it first")
    rows = pd.read_excel(path, sheet_name="rows")
    pairs = pd.read_excel(path, sheet_name="pairs")
    if "hint" not in rows:
        raise SystemExit("no hints: run scripts/add_raa_evidence.py first")
    rows["auto"] = rows["hint"].map(verdict_of)

    wb = load_workbook(path)
    ws = wb["rows"]
    kv = column(ws, "verdict")
    n_rows = 0
    for i, v in enumerate(rows["auto"], start=2):
        cell = ws.cell(row=i, column=kv)
        if isinstance(cell.value, float) and pd.isna(cell.value):
            cell.value = None  # an empty cell, never a NaN
        if isinstance(v, str) and blank(cell.value):
            ws.cell(row=i, column=kv, value=v)
            n_rows += 1
    dv = DataValidation(type="list", formula1='"' + ",".join(VERDICTS) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    letter = ws.cell(row=1, column=kv).column_letter
    dv.add(f"{letter}2:{letter}{ws.max_row}")

    wp = wb["pairs"]
    kpv, kpn = column(wp, "verdict"), column(wp, "note")
    counts = {"set": 0, "mixed": 0, "kept": 0}
    for i, (ci, ri) in enumerate(zip(pairs["delegate_id_code"], pairs["delegate_id_review"]), start=2):
        g = rows[(rows["delegate_id_code"] == ci) & (rows["delegate_id_review"] == ri)]
        if not len(g):
            continue
        ev = g["auto"].dropna()
        checks = 1 - len(ev) / len(g)
        kinds = ev.value_counts()
        cur_v, cur_n = wp.cell(row=i, column=kpv).value, wp.cell(row=i, column=kpn).value
        if not blank(cur_n) and f"auto {TODAY}" in str(cur_n):
            continue  # already done today
        if not blank(cur_v):
            counts["kept"] += 1
            continue
        if len(kinds) == 1 and checks <= MAX_CHECK:
            v = kinds.index[0]
            others = g.loc[g["auto"] == "other person", "other_id"].dropna().astype(int).value_counts() if "other_id" in g else pd.Series(dtype=int)
            extra = (": " + ", ".join(f"{k} ({n})" for k, n in others.head(4).items())) if v == "other person" and len(others) else ""
            wp.cell(row=i, column=kpv, value=v)
            note = f"auto {TODAY}: {v} on {len(ev)}/{len(g)} rows{extra}"
            counts["set"] += 1
        else:
            note = f"auto {TODAY}: mixed ({', '.join(f'{k} {n}' for k, n in kinds.items())}, check {len(g) - len(ev)}): see rows tab"
            counts["mixed"] += 1
        wp.cell(row=i, column=kpn, value=note if blank(cur_n) else f"{cur_n} | {note}")
    wb.save(path)
    print(f"rows: {n_rows} verdicts set ({len(rows) - n_rows} left: check or already set); "
          f"pairs: {counts['set']} set, {counts['mixed']} mixed (verdict left empty), {counts['kept']} already had a verdict")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
