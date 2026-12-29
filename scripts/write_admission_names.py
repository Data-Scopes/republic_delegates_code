#!/usr/bin/env python3
"""Write the names of the admitted men back into the formulation project's admission selection.

Adds columns to ``<formulation_output>/aanstelling_selected.parquet`` (backup first, beside it), from
``admission_names.extract_admissions`` (rules there; user 2026-12-29: Heere is an honorific, taken only when nothing
else is written and only if proven; Heeren introduces several names). Several names in one text are joined with
" | " in the same order in every column:
- ``admitted_names``, ``n_admitted_names``;
- ``admitted_lordships`` ("Heere van X" after the name);
- ``admitted_name_sources``: ``name`` or ``heere_only``;
- ``admitted_raa_proof``: ``pattern`` (written for some man in the attendance lists: the unique file's attested
  ``patterns``, contemporary spellings) / ``surname`` (RAA ``extab.pkl``; a modern regularised spelling, so second) /
  ``lordship`` / ``close pattern`` / ``close surname`` / ``unproven``;
  a ``heere_only`` name without proof is dropped;
- ``admitted_plural``: the text says "de Heeren" (a list);
- ``admission_kind``: ordinary / extraordinary / '' (first trigger with a kind);
- ``admission_to_sg``: the text names the assembly of Their High Mightinesses.
The .meta.toml and .provenance.json are updated (columns, record of this step).

Run: ``uv run --with pandas --with pyarrow python scripts/write_admission_names.py [--dry-run]``.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pickle
import re
import shutil
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admission_names import extract_admissions, pattern_index, proof, raa_index  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402

FORM = local_path("formulation_output") / "aanstelling_selected.parquet"
EXTAB = local_path("raa_extab")
WS = local_path("worksheet")   # latest uq_delegates_baked_YYYYMMDD.parquet: attested patterns
SG = re.compile(r"Hoogh?\s*Mog[a-z.]*\s+Vergader|Vergaderinge\s+van\s+ha[ae]r\s+Hoogh", re.I)
NEW = ["admitted_names", "n_admitted_names", "admitted_lordships", "admitted_name_sources", "admitted_raa_proof",
       "admitted_plural", "admission_kind", "admission_to_sg"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--file", type=Path, default=FORM)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    f = pd.read_parquet(args.file)
    base = f.drop(columns=[c for c in NEW if c in f.columns])
    surs, lords = raa_index(pickle.load(open(EXTAB, "rb"))["persoon"])
    uq = sorted(p for p in WS.glob("uq_delegates_baked_*.parquet") if re.fullmatch(r"uq_delegates_baked_\d{8}\.parquet", p.name))[-1]
    pats = pattern_index(pd.read_parquet(uq, columns=["patterns"]).patterns)
    print(f"patterns from {uq.name}: {len(pats)} words")

    cols = {c: [] for c in NEW}
    for t in base.resolutions_text.astype(str):
        ns = []
        for d in extract_admissions(t):
            pr = proof(d["name"], d["lordship"], surs, lords, pats) or "unproven"
            if d["source"] == "heere_only" and pr == "unproven":
                continue
            ns.append({**d, "proof": pr})
        cols["admitted_names"].append(" | ".join(n["name"] for n in ns))
        cols["n_admitted_names"].append(len(ns))
        cols["admitted_lordships"].append(" | ".join(n["lordship"] for n in ns))
        cols["admitted_name_sources"].append(" | ".join(n["source"] for n in ns))
        cols["admitted_raa_proof"].append(" | ".join(n["proof"] for n in ns))
        cols["admitted_plural"].append(any(n["plural"] for n in ns))
        cols["admission_kind"].append(next((n["kind"] for n in ns if n["kind"]), ""))
        cols["admission_to_sg"].append(bool(SG.search(t)))
    out = base.assign(**cols)

    n = out.n_admitted_names
    pr = pd.Series([p for s in out.admitted_raa_proof for p in s.split(" | ") if p]).value_counts().to_dict()
    print(f"rows {len(out)}; with names {(n > 0).sum()}; names {n.sum()}; plural rows {out.admitted_plural.sum()}; "
          f"SG rows {out.admission_to_sg.sum()} of which without names {((n == 0) & out.admission_to_sg).sum()}")
    print("proof:", pr)
    if args.dry_run:
        return

    stamp = dt.datetime.now().strftime("%Y%m%d")
    bak = args.file.with_name(args.file.stem + f".bak-before-admitted-names-{stamp}.parquet")
    if not bak.exists():
        shutil.copy2(args.file, bak)
    out.to_parquet(args.file, index=False)

    step = {"script": str(Path(__file__).resolve()), "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "added_columns": NEW, "backup": bak.name,
            "note": "admitted names extracted from resolutions_text (republic_delegates_data scripts/admission_names.py)"}
    pj = args.file.with_suffix(".provenance.json")
    if pj.exists():
        meta = json.loads(pj.read_text())
        meta["columns"] = list(out.columns)
        meta.setdefault("later_steps", []).append(step)
        pj.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n")
    mt = args.file.with_name(args.file.stem + ".meta.toml")
    if mt.exists():
        txt = mt.read_text()
        txt = re.sub(r"columns = \[.*?\]\n", "columns = [\n" + "".join(f'    "{c}",\n' for c in out.columns) + "]\n",
                     txt, flags=re.S)
        if "added_columns_by" not in txt:
            txt += f'added_columns_by = "{step["script"]}"\nadded_columns_at = "{step["at"]}"\n'
        mt.write_text(txt)
    print(f"written {args.file} (backup {bak.name})")


if __name__ == "__main__":
    main()
