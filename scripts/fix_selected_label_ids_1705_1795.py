# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow"]
# ///
"""Repair correction ids saved with a UI label in front: ``Selected: 19948`` → ``19948`` (user, 2026-12-22).

Found 2026-12-22: 323 entries in ``staged_corrections.json`` (manual, 2026-03-25, form "van castricum",
1712–1720) have the to_id ``Selected: 19948``, so the bake gave those rows an id that is no person.
19948 is Geelvinck, Lieve (1676–1743, Holland; RAA heerlijkheid "Castricum en Mijnden, …"), the lord of
Castricum; abbrd gives his offices 1708–1743. He is not in the person table (uq), so the fix also adds him.

Steps:
  1. every correction entry (four files) whose to_id, also inside a nested record, starts with a label
     ``Selected: `` gets the bare id; nothing else in the entry changes;
  2. every repaired id that the person table (uq) and ``delegate_edits.json`` lack is added to
     ``delegate_edits.json`` from abbrd (the app adds unknown persons from there), so the bake and the
     release carry his name and life years.

Backups ``<file>.bak_before_label_fix_<DATE>.json``; log ``1705_1795/corrections/label_id_fix_<DATE>.json``.
Dry run without ``--write``.

Run: ``uv run scripts/fix_selected_label_ids_1705_1795.py [--ws DIR] [--write]``
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
WS = local_path("worksheet")
FILES = ["staged_corrections", "approved_corrections", "corrections", "staged_splits"]
LABEL = re.compile(r"Selected:\s*")


def strip_label(v):
    """The entry with every to_id label removed (plain string, dict, or a record written as text)."""
    if isinstance(v, str):
        return re.sub(r"('to_id':\s*')Selected:\s*", r"\1", v) if v.startswith("{") else LABEL.sub("", v, count=1) \
            if LABEL.match(v) else v
    if isinstance(v, dict):
        out = dict(v)
        for k in ("to_id", "left_id", "right_id"):
            if k in out and out[k] is not None:
                out[k] = strip_label(out[k])
        return out
    return v


def labelled_ids(v) -> set[str]:
    return set(re.findall(r"Selected:\s*([\w]+)", json.dumps(v)))


def person_from_abbrd(abbrd: pd.DataFrame, pid: str) -> dict | None:
    r = abbrd[abbrd["id_persoon"].astype(str) == pid]
    if r.empty:
        return None
    r = r.iloc[0]
    tv = "" if pd.isna(r.get("tussenvoegsel")) else f" {r['tussenvoegsel']}"
    rec = {"cons_id_str": pid, "fullname": f"{r['geslachtsnaam']}, {r['voornaam']}{tv}",
           "voornaam": r["voornaam"], "geslachtsnaam": r["geslachtsnaam"],
           "geboortejaar": None if pd.isna(r["geboortejaar"]) else float(r["geboortejaar"]),
           "overlijdensjaar": None if pd.isna(r["overlijdensjaar"]) else float(r["overlijdensjaar"]),
           "provincie": r["provincie"],
           "minjaar": None if pd.isna(r.get("van_y")) else float(r["van_y"]),
           "maxjaar": None if pd.isna(r.get("tot_y")) else float(r["tot_y"]),
           "heerlijkheid": None if pd.isna(r.get("heerlijkheid")) else r["heerlijkheid"],
           "abbrd_status": "✅", "missing_fields": 0}
    if tv:
        rec["tussenvoegsel"] = r["tussenvoegsel"]
    return {k: v for k, v in rec.items() if v is not None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ws", type=Path, default=WS)
    ap.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    data = {n: json.loads((a.ws / f"{n}.json").read_text()) for n in FILES}
    fixed, ids = {}, set()
    for n, d in data.items():
        new = {k: strip_label(v) for k, v in d.items()}
        changed = [k for k in d if new[k] != d[k]]
        for k in changed:
            ids |= labelled_ids(d[k])
        if changed:
            fixed[n] = (new, changed)
    edits_p = a.ws / "delegate_edits.json"
    edits = json.loads(edits_p.read_text())
    uq_p = sorted(p for p in a.ws.glob("uq_delegates_baked_*.parquet") if re.fullmatch(r"uq_delegates_baked_\d{8}\.parquet", p.name))[-1]
    known = set(pd.read_parquet(uq_p, columns=["cons_id_str"])["cons_id_str"].astype(str)) | set(edits)
    abbrd = pd.read_parquet(a.ws / "abbrd.parquet")
    add = {}
    for pid in sorted(ids - known):
        rec = person_from_abbrd(abbrd, pid)
        if rec is None:
            sys.exit(f"{pid} is in neither the person table nor abbrd; nothing written")
        add[pid] = rec
    log = {"date": a.date, "entries_fixed": {n: len(c) for n, (_, c) in fixed.items()}, "ids": sorted(ids),
           "persons_added_to_delegate_edits": add}
    print(json.dumps(log, indent=1, ensure_ascii=False))
    if not a.write:
        print("dry run: nothing written (use --write)")
        return 0
    for n, (new, _) in fixed.items():
        f = a.ws / f"{n}.json"
        f.with_name(f"{n}.bak_before_label_fix_{a.date}.json").write_bytes(f.read_bytes())
        f.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n")
    if add:
        edits_p.with_name(f"delegate_edits.bak_before_label_fix_{a.date}.json").write_bytes(edits_p.read_bytes())
        edits.update(add)
        edits_p.write_text(json.dumps(edits, indent=2, ensure_ascii=False) + "\n")
    (ROOT / "1705_1795/corrections" / f"label_id_fix_{a.date}.json").write_text(json.dumps(log, indent=2, ensure_ascii=False) + "\n")
    print("written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
