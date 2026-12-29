"""Review sheet: the "verelst" rows of 1744-1751 under Dirk Huibert Verelst (RAA 16721) (2026-12-29).

In those years the admissions name Johan Louis Verelst, burgemeester of Veere (the father; worksheet added person
republic_add_171), again and again, and never Dirk Huibert. Per row: the stay it belongs to (dates at most 21 days
apart), the last admission before it that names a Verelst (date and name), and the day's neighbours in the list.

Writes ``review/verelst_rows_1705_1795_20261229.xlsx`` (refuses to overwrite): column ``decision`` with a dropdown
(republic_add_171, 16721, unsure).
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
OUT = ROOT / "review/verelst_rows_1705_1795_20261229.xlsx"
FROM, YEARS, FORM = "16721", (1744, 1751), r"^verel?s?t$"


def main() -> None:
    if OUT.exists():
        sys.exit(f"exists, refusing to overwrite: {OUT}")
    corr = json.loads((local_path("worksheet") / "corrections.json").read_text())
    B = pd.read_parquet(BAKE, columns=["src_row", "j", "m", "d", "offset", "delegate_id", "lowerpattern"])
    B["id"] = [corr.get(str(int(k)), {}).get("to_id", str(v)) for k, v in zip(B.src_row, B.delegate_id)]
    B["date"] = pd.to_datetime(dict(year=B.j, month=B.m, day=B.d))
    B = B.sort_values(["date", "offset"])
    S = B[(B.id == FROM) & B.j.between(*YEARS) & B.lowerpattern.astype(str).str.contains(FORM, regex=True)]
    A = pd.read_parquet(local_path("formulation_output") / "aanstelling_selected.parquet",
                        columns=["date", "admitted_names", "resolutions_text"])
    A["date"] = pd.to_datetime(A.date)
    A = A[A.admitted_names.astype(str).str.contains("vere?l", case=False)
          | A.resolutions_text.astype(str).str.contains("Verelst", case=False)].sort_values("date")
    rows, stay, prev = [], 0, None
    for x in S.itertuples():
        if prev is None or (x.date - prev).days > 21:
            stay += 1
        prev = x.date
        day = B[B.date == x.date]
        forms = list(day.lowerpattern.astype(str))
        i = list(day.src_row).index(x.src_row)
        before = A[A.date <= x.date].tail(1)
        adm = (f"{before.date.iloc[0]:%Y-%m-%d}: {before.admitted_names.iloc[0]}" if len(before) else "")
        rows.append({"stay": stay, "src_row": int(x.src_row), "date": x.date.date().isoformat(),
                     "written": x.lowerpattern, "decision": "", "reason": "",
                     "last_verelst_admission": adm,
                     "before": " | ".join(forms[max(0, i - 3):i]), "after": " | ".join(forms[i + 1:i + 4])})
    df = pd.DataFrame(rows)
    info = pd.DataFrame({"info": [
        f"built 2026-12-29 by scripts/verelst_rows_sheet_20261229.py from {BAKE.name}",
        f"rows 'verelst' {YEARS[0]}-{YEARS[1]} now under {FROM} (Dirk Huibert Verelst, 1717-1774): {len(df)}",
        "decision: republic_add_171 (Johan Louis Verelst, the father, burgemeester of Veere), 16721, or unsure",
        "a decision on the first row of a stay may stand for the whole stay"]})
    with pd.ExcelWriter(OUT, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="rows", index=False)
        info.to_excel(w, sheet_name="info", index=False)
    wb = load_workbook(OUT)
    ws = wb["rows"]
    letter = ws.cell(1, list(df.columns).index("decision") + 1).column_letter
    dv = DataValidation(type="list", formula1='"republic_add_171,16721,unsure"', allow_blank=True,
                        showErrorMessage=False)
    ws.add_data_validation(dv)
    dv.add(f"{letter}2:{letter}{len(df) + 1}")
    ws.freeze_panes = "A2"
    wb.save(OUT)
    print(f"{len(df)} rows in {stay} stays -> {OUT}")
    print(df.groupby("stay").agg(first=("date", "min"), last=("date", "max"), rows=("src_row", "size"),
                                 admission=("last_verelst_admission", "first")).to_string())


if __name__ == "__main__":
    main()
