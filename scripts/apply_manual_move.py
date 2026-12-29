#!/usr/bin/env python3
"""Move rows of one man to another as a manual decision (source ``manual``).

Selects rows whose current id (bake + corrections overlay) is ``--from-id``, whose written form matches
``--form`` (regex, case-insensitive) and whose year lies in ``--years Y0-Y1``. Rows with a manual correction are
left alone and counted. Writes ``corrections.json`` (from_id kept from an existing entry) after a backup
``corrections.json.bak-before-<tag>``, and the log ``1705_1795/corrections/manual_<tag>.csv``. ``--dry-run`` only
counts.

Example (2026-12-29, user "yes, move the renssen rows to johan"):
  apply_manual_move.py --bake bake.parquet --from-id 19651 --to-id 18463 --to-name "Renssen, Johan van" \\
      --form renss --years 1716-1730 --tag renssen_20261229 --note "Reynier d. 1655; Johan SG Gelderland 1718–23"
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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bake", type=Path, required=True)
    ap.add_argument("--from-id", required=True)
    ap.add_argument("--to-id", required=True)
    ap.add_argument("--to-name", required=True)
    ap.add_argument("--form", required=True, help="regex on the written form")
    ap.add_argument("--years", required=True, help="Y0-Y1, inclusive")
    ap.add_argument("--tag", required=True, help="e.g. renssen_20261229")
    ap.add_argument("--note", required=True)
    ap.add_argument("--date", default=pd.Timestamp.today().date().isoformat())
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    y0, y1 = (int(v) for v in a.years.split("-"))
    B = pd.read_parquet(a.bake, columns=["src_row", "j", "m", "d", "delegate_id", "lowerpattern"])
    cpath = WS / "corrections.json"
    corr = json.loads(cpath.read_text())
    B["k"] = B.src_row.astype(int).astype(str)
    B["id"] = [corr.get(k, {}).get("to_id", str(d)) for k, d in zip(B.k, B.delegate_id)]
    S = B[(B.id == a.from_id) & B.j.between(y0, y1)
          & B.lowerpattern.astype(str).str.contains(a.form, case=False, regex=True)]
    log, kept = [], 0
    for x in S.itertuples():
        old = corr.get(x.k)
        if old and old.get("source") == "manual":
            kept += 1
            continue
        corr[x.k] = {"to_id": a.to_id, "from_id": (old or {}).get("from_id", str(x.delegate_id)), "name": a.to_name,
                     "updated_at": f"{a.date}T00:00:00", "source": "manual"}
        log.append({"src_row": x.k, "date": f"{x.j}-{x.m:02d}-{x.d:02d}", "written": x.lowerpattern,
                    "from_id": x.id, "to_id": a.to_id, "source": "manual",
                    "note": f"{a.note}; user {a.date}" + (f"; replaces {old.get('source')} {old.get('to_id')}"
                                                          if old else "")})
    lg = pd.DataFrame(log, columns=["src_row", "date", "written", "from_id", "to_id", "source", "note"])
    print(f"rows: {len(lg)}, manual kept: {kept}, years {lg.date.min()}..{lg.date.max()}")
    print(lg.written.value_counts().to_dict())
    if a.dry_run or lg.empty:
        return
    bak = cpath.with_name(f"corrections.json.bak-before-{a.tag}")
    if not bak.exists():
        shutil.copy2(cpath, bak)
    cpath.write_text(json.dumps(corr, ensure_ascii=False, indent=2))
    out = ROOT / f"1705_1795/corrections/manual_{a.tag}.csv"
    lg.to_csv(out, index=False)
    print(f"written {cpath} (backup {bak.name}); log {out}")


if __name__ == "__main__":
    main()
