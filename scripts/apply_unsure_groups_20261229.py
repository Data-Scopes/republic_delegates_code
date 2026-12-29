"""Apply the user's decisions of 2026-12-29 on review/unsure_groups_1705_1795_20261229.xlsx (source ``manual``).

The 14 groups the editor had left "unsure" were linked to a man who was dead or under 18. Decisions:

- van huffel and lambreghtsen are delegates missing from the RAA ("hitherto unknown"): the worksheet already has
  them: van huffel is the worksheet's added person republic_add_09 (Huffel tot Verburgh, Adolf Julius Borchard van,
  Overijssel, admitted 1747-05-15); lambreghtsen is republic_add_044 (Lambrechtsen, Willem Barend van, Zeeland,
  G008729 in 1.1.0), who already has 59 rows written "lambreghtsche" in 1749-1750. Not republic_add_13: the
  worksheet's added person of that id is Lambrechtsen, but the source rows under that id are Quint's (an id clash);
- the others: the probable candidate is kept (term in Gecommitteerde Raden of Holland or States General on every
  day, or the same form linked to him elsewhere, or the lordship fits);
- vanden ulepa is "van den Ulenpas" (user): Hendrick van Rouwenoort tot den Ulenpas 19832, who has the
  "vanden ulepas" rows of 1719-1720;
- de relolt (1787-06-04, last in the list) is no name but the start of "de resolutien" after the list (user):
  the mark not_a_name (dropped from the release, kept in the bake; first marked -20, changed the same day);
- r van wassenaer (two men equally possible) stays as it is.

Rows are taken by src_row from the sheet's "rows" tab. Writes ``corrections.json`` after a backup
``corrections.json.bak-before-unsure_groups_20261229`` and the log
``1705_1795/corrections/manual_unsure_groups_20261229.csv``. Existing manual entries are left alone.
``--dry-run`` only counts.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import openpyxl
import pandas as pd

from local_paths import local_path

ROOT = Path(__file__).resolve().parents[1]
SHEET = ROOT / "review/unsure_groups_1705_1795_20261229.xlsx"
TAG = "unsure_groups_20261229"
DATE = "2026-12-29"

# group (as on the sheet) -> (to_id, name, why)
DECISIONS = {
    "backer": ("20023", "Backer, Willem Dircksz.", "GR Holland term on every day"),
    "baeker": ("20023", "Backer, Willem Dircksz.", "GR Holland term on every day"),
    "vande graaf": ("14430", "Graeff, Jacob Sebastiaansz. van de", "GR Holland term on every day"),
    "van de graaf": ("14430", "Graeff, Jacob Sebastiaansz. van de", "GR Holland term on every day"),
    "vanden bergh": ("14193", "Bergh, Johan van den", "GR Holland term on every day"),
    "alberda van bloemersma": ("17565", "Alberda, Edzard Reint", "same form 389 rows linked to him"),
    "alberda van bloemersua": ("17565", "Alberda, Edzard Reint", "same form 389 rows linked to him"),
    "vande wull": ("13564", "Wall, Pieter Hendrik van de", "GR Holland term on the day"),
    "van lynden tet ressen": ("18057", "Lynden tot Ressen, Jasper Hendrik van", "lordship fits; SG term"),
    "van huffel": ("republic_add_09", "Huffel tot Verburgh, Adolf Julius Borchard van",
                   "not in the RAA: worksheet added person"),
    "vanden ulepa": ("19832", "Rouwenoort, Hendrick van", "user: van den Ulenpas; 'vanden ulepas' 1719-1720"),
    "de relolt": ("not_a_name", "no person: 'de resolutien' after the list", "user: not a name"),
    "lambreghtsen": ("republic_add_044", "Lambrechtsen, Willem Barend van",
                     "not in the RAA: same man as the 'lambreghtsche' rows of 1749-1750"),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    ws = local_path("worksheet")
    cpath = ws / "corrections.json"
    corr = json.loads(cpath.read_text())
    rows = list(openpyxl.load_workbook(SHEET, read_only=True)["rows"].iter_rows(values_only=True))
    head, body = rows[0], rows[1:]
    R = pd.DataFrame(body, columns=head)
    log, kept, left = [], 0, []
    for x in R.itertuples():
        k = str(int(x.src_row))
        if x.group not in DECISIONS:
            left.append(x.group)
            continue
        to_id, name, why = DECISIONS[x.group]
        old = corr.get(k)
        if old and old.get("source") == "manual" and old.get("to_id") == to_id \
                and old.get("updated_at") == f"{DATE}T00:00:00":   # this decision, applied by an earlier run
            log.append({"src_row": k, "date": x.date, "written": x.written, "from_id": old["from_id"],
                        "to_id": to_id, "source": "manual", "note": f"unsure group '{x.group}': {why}; user {DATE}"})
            continue
        if old and old.get("source") == "manual" and old.get("updated_at") != f"{DATE}T00:00:00":
            kept += 1   # an earlier manual decision (today's on these rows are this script's own)
            continue
        corr[k] = {"to_id": to_id, "from_id": (old or {}).get("from_id", str(x.linked_id)), "name": name,
                   "updated_at": f"{DATE}T00:00:00", "source": "manual"}
        log.append({"src_row": k, "date": x.date, "written": x.written, "from_id": str(x.linked_id),
                    "to_id": to_id, "source": "manual",
                    "note": f"unsure group '{x.group}': {why}; user {DATE}"
                            + (f"; replaces {old.get('source')} {old.get('to_id')}" if old else "")})
    lg = pd.DataFrame(log)
    print(f"rows: {len(lg)}, manual kept: {kept}, left as they are: {pd.Series(left).value_counts().to_dict()}")
    print(lg.groupby("to_id").size().to_dict())
    if a.dry_run:
        return
    bak = cpath.with_name(f"corrections.json.bak-before-{TAG}")
    if not bak.exists():
        shutil.copy2(cpath, bak)
    cpath.write_text(json.dumps(corr, ensure_ascii=False, indent=2))
    out = ROOT / f"1705_1795/corrections/manual_{TAG}.csv"
    lg.to_csv(out, index=False)
    print(f"written {cpath} (backup {bak.name}); log {out}")


if __name__ == "__main__":
    main()
