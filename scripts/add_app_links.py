"""Add Goetgevonden links to a review workbook (in place; nothing else changes).

    uv run python scripts/add_app_links.py review/review_reassignments_1705_1795.xlsx

For every tab with a date column (`date`, or `first` on the pairs tab) an `app` column is added (or
refreshed) that links to that day's sitting in the Goetgevonden app: the day's first resolution in
resolutions_flat, the index the app follows (lowest inventory, session and resolution number that day,
under the flat table's own date). Where the flat table has no sitting on that day, the nearest one within
three days is taken and marked ≈. The page shows the scan; the attendance list opens the day.

Checked 2026-12-22: 5 of 5 sampled 1705-1795 links opened (republic_attendance_1630 pilot_1700/links.py
does the same for 1695-1702). Refuses to write while the workbook is open in Excel (a ~$ lock file).
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402

FLAT = local_path("resolutions_flat")
GOET = "https://app.goetgevonden.nl/detail/"
DATE_COLS = ("date", "first")


def first_resolutions(flat: Path, y0: int, y1: int) -> dict[str, str]:
    d = pd.read_parquet(flat, columns=["id", "date", "year"])
    d = d[(d["year"] >= y0) & (d["year"] <= y1)]
    p = d["id"].str.extract(r"^session-(\d+)-num-(\d+)-resolution-(\d+)$").astype(float)
    d = d.assign(inv=p[0], num=p[1], res=p[2], day=d["date"].astype(str).str[:10])
    d = d.dropna(subset=["inv"]).sort_values(["day", "inv", "num", "res"]).drop_duplicates("day")
    return dict(zip(d["day"], d["id"]))


def app_link(date, first: dict[str, str]):
    try:
        day0 = dt.date.fromisoformat(str(date)[:10])
    except ValueError:
        return None
    for off in (0, -1, 1, -2, 2, -3, 3):
        day = (day0 + dt.timedelta(days=off)).isoformat()
        rid = first.get(day)
        if rid:
            _, inv, _, num, _, res = rid.split("-")
            return (f"{'≈' if off else ''}{day} s{num}",
                    f"{GOET}urn:republic:inv-{inv}-date-{day}-session-{num}-resolution-{res}")
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("workbook", type=Path)
    ap.add_argument("--flat", type=Path, default=FLAT, help="resolutions_flat.parquet")
    a = ap.parse_args()
    wb_path = a.workbook.resolve()
    if (wb_path.parent / f"~${wb_path.name}").exists():
        raise SystemExit(f"{wb_path.name} is open in Excel (lock file): close it first")
    if not a.flat.exists():
        raise SystemExit(f"{a.flat} not found (is the SSD mounted?)")
    wb = load_workbook(wb_path)
    years = []
    for ws in wb.worksheets:
        head = [c.value for c in ws[1]]
        for col in DATE_COLS:
            if col in head:
                j = head.index(col)
                years += [int(str(r[j])[:4]) for r in ws.iter_rows(min_row=2, values_only=True)
                          if r[j] and str(r[j])[:4].isdigit()]
                break
    if not years:
        raise SystemExit("no date column found")
    first = first_resolutions(a.flat, min(years), max(years))
    for ws in wb.worksheets:
        head = [c.value for c in ws[1]]
        col = next((c for c in DATE_COLS if c in head), None)
        if not col:
            continue
        j = head.index(col)
        k = head.index("app") + 1 if "app" in head else ws.max_column + 1
        ws.cell(row=1, column=k, value="app").font = Font(bold=True)
        ws.column_dimensions[ws.cell(row=1, column=k).column_letter].width = 22
        n = approx = 0
        for i, r in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            link = app_link(r[j], first) if r[j] else None
            cell = ws.cell(row=i, column=k, value=link[0] if link else None)
            cell.hyperlink = link[1] if link else None
            if link:
                cell.font = Font(color="0563C1", underline="single")
                n += 1
                approx += link[0].startswith("≈")
        if ws.auto_filter.ref:
            ws.auto_filter.ref = ws.dimensions
        print(f"{ws.title}: {n}/{ws.max_row - 1} rows linked ({approx} to a nearby day, ≈)")
    wb.save(wb_path)
    print(f"wrote {wb_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
