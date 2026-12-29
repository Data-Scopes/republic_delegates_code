#!/usr/bin/env python3
"""Manual decision of 2026-12-29: the "renswoude" rows 1716–1730 belong to Frederik Adriaan van Reede (17484).

User: "yes, move them to 17484". Evidence:
- "van Renswoude" is the lordship of Frederik Adriaan van Reede (17484, 1659–1738; Utrecht SG terms 1715–16, 1722–23,
  1728–29), as of his father Frederik (15065, d. 1715). It does not fit Godert Adriaan van Reede (19809, 1674–1730,
  Gelderland), whose own form is "harrevelt" (1705–13, his RAA term 1705–14).
- In the lists "van renswoude" stands after the Zeeland names and before Utrecht/Friesland/Overijssel: the Utrecht
  place, never the Gelderland block. No day has both a renswoude and a harrevelt form.
- Two days (1720-09-18, 1725-05-18) have two renswoude rows: the president line at the head and the list itself.

Moves rows whose current id (bake + corrections overlay) is 19809 (1716–1730) or 16234 (1727) and whose written form
contains "rens", except the combined lines with "schwartzenb" (two men in one line; left for the user). Rows with
a manual correction are left alone and counted. Writes ``corrections.json`` (source ``manual``; from_id kept from an
existing entry) after a backup, and the log ``1705_1795/corrections/manual_renswoude_20261229.csv``.
``--dry-run`` only counts.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
WS = local_path("worksheet")
TODAY = "2026-12-29"
TO_ID, TO_NAME = "17484", "Reede, Frederik Adriaan van"
NOTE = ("lordship Renswoude = Frederik Adriaan van Reede (Utrecht); Utrecht place in the lists; "
        "not Godert Adriaan (own form harrevelt); user 2026-12-29")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bake", type=Path, required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    B = pd.read_parquet(args.bake, columns=["src_row", "j", "m", "d", "delegate_id", "lowerpattern"])
    cpath = WS / "corrections.json"
    corr = json.loads(cpath.read_text())
    B["k"] = B.src_row.astype(int).astype(str)
    B["id"] = [corr.get(k, {}).get("to_id", str(d)) for k, d in zip(B.k, B.delegate_id)]
    f = B.lowerpattern.astype(str).str.lower()
    sel = f.str.contains("rens") & ~f.str.contains("schwartzenb") & (
        ((B.id == "19809") & B.j.between(1716, 1730)) | ((B.id == "16234") & (B.j == 1727)))
    S = B[sel]
    log, manual_kept = [], 0
    for x in S.itertuples():
        old = corr.get(x.k)
        if old and old.get("source") == "manual":
            manual_kept += 1
            continue
        corr[x.k] = {"to_id": TO_ID, "from_id": (old or {}).get("from_id", str(x.delegate_id)), "name": TO_NAME,
                     "updated_at": f"{TODAY}T00:00:00", "source": "manual"}
        log.append({"src_row": x.k, "date": f"{x.j}-{x.m:02d}-{x.d:02d}", "written": x.lowerpattern,
                    "from_id": x.id, "to_id": TO_ID, "source": "manual",
                    "note": NOTE + (f"; replaces {old.get('source')} {old.get('to_id')}" if old else "")})
    lg = pd.DataFrame(log)
    print(lg.groupby("from_id").size().to_string(), "\nrows:", len(lg), "manual kept:", manual_kept)
    print(lg.written.value_counts().to_dict())
    if args.dry_run:
        return
    bak = cpath.with_name("corrections.json.bak-before-renswoude-20261229")
    if not bak.exists():
        shutil.copy2(cpath, bak)
    cpath.write_text(json.dumps(corr, ensure_ascii=False, indent=2))
    out = ROOT / "1705_1795/corrections/manual_renswoude_20261229.csv"
    lg.to_csv(out, index=False)
    print(f"written {cpath} (backup {bak.name}); log {out}")


if __name__ == "__main__":
    main()
