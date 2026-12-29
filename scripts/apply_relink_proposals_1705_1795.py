#!/usr/bin/env python3
"""Apply the proposals of the relink-by-rules sheet to the worksheet's corrections (user, 2026-12-29: "apply the
evident proposals like de bie and slicher and fockink" / "other proposals look good too").

Applied: every sheet row with a proposal whose score (the proposed man's rule likeness to the form) is at least
``--min-score`` (0.9). Below that a lordship or another man may be meant ("boreel" → Borssele): left on the sheet.
For each applied (man, form) pair, every bake row with that form linked to that man moves to the proposed man.

``corrections.json`` (``<worksheet>``), keyed by source row: a new entry ``{to_id, from_id, name,
updated_at, source: "relink_rules"}``; ``from_id`` is kept from an existing entry (the chain's original id), else the
row's current id. Rows that already carry a human decision (source ``manual``) are not touched (listed). Backup
first. Log: ``1705_1795/corrections/relink_rules_<date>.csv`` (one line per row, with the sheet's evidence).

Run: ``uv run --with pandas --with pyarrow --with openpyxl python scripts/apply_relink_proposals_1705_1795.py
--sheet review/relink_by_rules_1705_1795_20261229.xlsx --bake B [--dry-run]``.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_raa_evidence as E  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
WS = local_path("worksheet")
HUMAN = {"manual"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sheet", type=Path, required=True)
    ap.add_argument("--bake", type=Path, required=True)
    ap.add_argument("--min-score", type=float, default=0.9)
    ap.add_argument("--via", default=None, help="only proposals with this candidates_via (e.g. 'GR Holland')")
    ap.add_argument("--tag", default="", help="suffix for the log, backup and source (e.g. 'gr')")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    today = dt.date.today()

    d = pd.read_excel(args.sheet, sheet_name="links").dropna(subset=["proposal"])
    if args.via:
        d = d[d.get("candidates_via", pd.Series(index=d.index, dtype=str)).astype(str) == args.via]
    d["to_id"] = d.proposal.astype(str).str.extract(r"^(\d+)")[0]
    d["score"] = [float(m.group(1)) if (m := re.search(rf"(?:^|; ){t} [^;]*?\[([\d.]+)\]", str(c))) else 0.0
                  for t, c in zip(d.to_id, d.candidates)]
    vote = d["vote_same_form_±2y"].fillna("").astype(str).to_dict()
    strong = d.score >= args.min_score
    # a weaker form goes along when a strong form moves rows from the same man to the same man (HTR variants:
    # "paroé" with "parvé"; user 2026-12-29)
    pairs_ok = set(zip(d[strong].linked_id.astype(str), d[strong].to_id))
    sibling = ~strong & pd.Series([(str(a), b) in pairs_ok for a, b in zip(d.linked_id, d.to_id)], index=d.index)
    keep, held = d[strong | sibling], d[~(strong | sibling)]
    print(f"weaker forms going along with a strong one: {int(sibling.sum())}")
    print(f"proposals {len(d)}: applied {len(keep)} (score ≥ {args.min_score}), left on the sheet {len(held)}")
    for r in held.itertuples():
        print(f"  left: {r.form!r} on {r.linked_id} {r.linked_name} → {r.proposal} [{r.score:.2f}] ({r.rows} rows)")

    B = pd.read_parquet(args.bake, columns=["src_row", "delegate_id", "lowerpattern", "j", "m", "d"])
    B["id"] = B.delegate_id.astype(str)
    raa = E.Raa()
    cpath = WS / "corrections.json"
    corr = json.loads(cpath.read_text())
    log, skipped = [], []
    sfx = f"_{args.tag}" if args.tag else ""
    src = "relink_rules" + sfx
    for r in keep.itertuples():
        ids = str(r.linked_id).split(",")
        rows = B[B.id.isin(ids) & (B.lowerpattern.astype(str) == r.form)]
        p = raa.person(int(r.to_id))
        name = (f"{p['geslachtsnaam']}, {p['voornaam']}" + (f" {p['tussenvoegsel']}" if isinstance(p["tussenvoegsel"], str) else "")
                if p is not None else None)
        for x in rows.itertuples():
            k = str(int(x.src_row))
            old = corr.get(k)
            if old and old.get("source") in HUMAN:
                skipped.append((k, r.form, old.get("to_id")))
                continue
            entry = {"to_id": r.to_id, "from_id": (old or {}).get("from_id", x.id), "name": name,
                     "updated_at": f"{today}T00:00:00", "source": src}
            log.append({"src_row": k, "date": f"{int(x.j):04d}-{int(x.m):02d}-{int(x.d):02d}", "written": r.form,
                        "from_id": x.id, "to_id": r.to_id, "source": src,
                        "note": f"form does not fit {r.linked_name} (rule fit {r.rule_fit}); proposed {r.proposal} "
                                f"[{r.score:.2f}]; same form ±2y: {vote.get(r.Index, '') or 'none'}; "
                                f"user 2026-12-29: apply the proposals"})
            corr[k] = entry
    lg = pd.DataFrame(log)
    print(f"rows moved {len(lg)} ({lg.from_id.nunique() if len(lg) else 0} men → "
          f"{lg.to_id.nunique() if len(lg) else 0} men); human decisions kept {len(skipped)}")
    if args.dry_run:
        return
    bak = cpath.with_name(f"corrections.json.bak-before-relink-rules{sfx}-{today:%Y%m%d}")
    if not bak.exists():
        shutil.copy2(cpath, bak)
    cpath.write_text(json.dumps(corr, ensure_ascii=False, indent=2))
    out = ROOT / f"1705_1795/corrections/relink_rules{sfx}_{today:%Y%m%d}.csv"
    if out.exists():
        raise SystemExit(f"{out} exists: not overwritten (use another --tag)")
    lg.to_csv(out, index=False)
    print(f"written {cpath} (backup {bak.name}); log {out}")


if __name__ == "__main__":
    main()
