# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl"]
# ///
"""The SG appointments (credentials) as an Excel sheet to search: one line per resolution with date, a
Goetgevonden link, the text, the rough names and cues; a filter on the header (Excel's "contains" searches the
text). Source: ``formulation/output/aanstelling_selected.parquet`` (read-only; the selection the RAA evidence and
the rule step c use). User, 2026-12-23: "how can i search the appointments sheet" — "do excel".

    uv run scripts/export_appointments.py            # review/appointments_sg.xlsx
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
SRC = local_path("formulation_output") / "aanstelling_selected.parquet"
OUT = ROOT / "review" / "appointments_sg.xlsx"
GOET = "https://app.goetgevonden.nl/detail/"
MAXLEN = 32000          # an Excel cell holds 32,767 characters


def link(rid: str, date: str) -> str:
    m = re.match(r"^session-(\d+)-num-(\d+)-resolution-(\d+)$", str(rid))
    return f"{GOET}urn:republic:inv-{m[1]}-date-{str(date)[:10]}-session-{m[2]}-resolution-{m[3]}" if m else ""


def main() -> int:
    if (OUT.parent / f"~${OUT.name}").exists():
        sys.exit(f"{OUT.name} is open in Excel; close it first")
    d = pd.read_parquet(SRC).sort_values(["date", "id"])
    x = pd.DataFrame({"date": d["date"].astype(str).str[:10], "year": d["year"], "open": "open",
                      "text": d["resolutions_text"].fillna("").str.slice(0, MAXLEN),
                      "names (rough)": d["rough_names"].fillna(""), "cues": d["cue_hits"].fillna(""),
                      "selection": d["selection_source"].fillna(""), "id": d["id"]})
    urls = [link(i, dt_) for i, dt_ in zip(d["id"], d["date"])]
    x.to_excel(OUT, index=False, sheet_name="appointments")
    wb = load_workbook(OUT)
    sh = wb["appointments"]
    for r, u in enumerate(urls, start=2):
        if u:
            c = sh.cell(r, 3)
            c.hyperlink = u
            c.font = Font(color="0563C1", underline="single")
    for col, w in zip("ABCDEFGH", (11, 6, 6, 120, 40, 20, 22, 36)):
        sh.column_dimensions[col].width = w
    for r in range(2, sh.max_row + 1):
        sh.cell(r, 4).alignment = Alignment(wrap_text=False, vertical="top")
    for c in sh[1]:
        c.font = Font(bold=True)
    sh.freeze_panes = "D2"
    sh.auto_filter.ref = sh.dimensions
    wb.save(OUT)
    print(f"wrote {OUT.relative_to(ROOT)}: {len(x)} appointments {x['year'].min()}–{x['year'].max()}, "
          f"links {sum(bool(u) for u in urls)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
