"""Review sheet for the rows under republic_add_08 (Johan van Welderen) that are not Welderen (2026-12-29).

23 rows written "van brakel(l)" in 1771-1775 and 1 row "vanhoey" (1705) sit under Welderen's added id. Per row:
the day's neighbours in the list and, per candidate, whether he is already in that day's list under another row
(then he cannot be this row too). Candidates: the Brakells with rows in those years (16710 Philip Jacob, 17446
Jacob Derk) and, for "vanhoey", Heeckeren tot Brandsenburg as the source named it.

Writes ``review/brakel_rows_1705_1795_20261229.xlsx`` (refuses to overwrite): column ``decision`` with a dropdown
(a candidate id, keep, unsure).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.worksheet.datavalidation import DataValidation

from local_paths import local_path

ROOT = Path(__file__).resolve().parents[1]
BAKE = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_20261229.parquet"
DELEGATES = ROOT / "release/release_20261229_1705_1795/delegates_1705_1795_20261229.json"
OUT = ROOT / "review/brakel_rows_1705_1795_20261229.xlsx"
FROM = "republic_add_08"
FORMS = r"^van brakel|^vanhoey$"


def main() -> None:
    if OUT.exists():
        sys.exit(f"exists, refusing to overwrite: {OUT}")
    corr = json.loads((local_path("worksheet") / "corrections.json").read_text())
    B = pd.read_parquet(BAKE, columns=["src_row", "j", "m", "d", "offset", "delegate_id", "lowerpattern",
                                       "delegate_name"])
    B["id"] = [corr.get(str(int(k)), {}).get("to_id", str(v)) for k, v in zip(B.src_row, B.delegate_id)]
    B["date"] = pd.to_datetime(dict(year=B.j, month=B.m, day=B.d))
    B = B.sort_values(["date", "offset"])
    S = B[(B.id == FROM) & B.lowerpattern.astype(str).str.contains(FORMS, regex=True)]
    dele = {str(x["RAA_nr"]): x for x in json.load(open(DELEGATES))}

    def who(i):
        x = dele.get(i, {})
        return f"{i} {x.get('delegate_name')} {x.get('birth_year')}-{x.get('death_year')}"

    heeck = B[B.lowerpattern.astype(str).str.contains("heeckeren tot brand", regex=False)].id.value_counts()
    cands_brakel = ["16710", "17446"]
    cands_hoey = [i for i in heeck.index[:2]]
    rows = []
    for x in S.itertuples():
        day = B[B.date == x.date]
        forms = list(day.lowerpattern.astype(str))
        i = list(day.src_row).index(x.src_row)
        cands = cands_hoey if x.lowerpattern == "vanhoey" else cands_brakel
        rec = {"src_row": int(x.src_row), "date": x.date.date().isoformat(), "written": x.lowerpattern,
               "source_named": x.delegate_name, "decision": "", "reason": "",
               "before": " | ".join(forms[max(0, i - 3):i]), "after": " | ".join(forms[i + 1:i + 4])}
        for n, c in enumerate(cands, 1):
            other = day[(day.id == c) & (day.src_row != x.src_row)]
            rec[f"cand{n}"] = who(c)
            rec[f"cand{n}_in_list_that_day"] = " | ".join(other.lowerpattern.astype(str)) or "no"
        rows.append(rec)
    df = pd.DataFrame(rows)
    info = pd.DataFrame({"info": [
        f"built 2026-12-29 by scripts/brakel_rows_sheet_20261229.py from {BAKE.name}",
        f"rows now under {FROM} (Johan van Welderen) whose written form is not Welderen: {len(df)}",
        "decision: a candidate id, keep (Welderen after all), or unsure",
        "candN_in_list_that_day: the candidate's own other rows that day (if any, he is already in the list)"]})
    with pd.ExcelWriter(OUT, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="rows", index=False)
        info.to_excel(w, sheet_name="info", index=False)
    wb = load_workbook(OUT)
    ws = wb["rows"]
    col = list(df.columns).index("decision") + 1
    letter = ws.cell(1, col).column_letter
    opts = ",".join(cands_brakel + [str(c) for c in cands_hoey] + ["keep", "unsure"])
    dv = DataValidation(type="list", formula1=f'"{opts}"', allow_blank=True, showErrorMessage=False)
    ws.add_data_validation(dv)
    dv.add(f"{letter}2:{letter}{len(df) + 1}")
    ws.freeze_panes = "A2"
    wb.save(OUT)
    print(f"{len(df)} rows -> {OUT}")
    print(df.drop(columns=["decision", "reason"]).to_string())


if __name__ == "__main__":
    main()
