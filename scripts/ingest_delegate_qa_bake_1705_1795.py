#!/usr/bin/env python3
"""Ingest delegate-qa baked occurrences into consolidated ``attendance_long``.

Reads the worksheet's ``delegates_18ee_w_correcties_baked.parquet``,
diffs against the current consolidated parquet (default rc6), writes a versioned
successor and a move log with **appointment evidence** where RAA ids match
``1705_1795/commissions/appointments_1705_1795.csv``.

Typical use after Streamlit **Save baked to disk** (generation pilot or other QA):

```bash
uv run python scripts/ingest_delegate_qa_bake_1705_1795.py --write
uv run python scripts/build_release_1705_1795_rc6.py   # rc6 path is MANIFEST default after --write
uv run python scripts/check_commissions_1705_1795.py     # optional: refresh flags on new release
```

``--write`` promotes the new parquet over ``attendance_long`` in MANIFEST (backs up the prior file).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
BAKE_DEFAULT = local_path("worksheet") / "delegates_18ee_w_correcties_baked.parquet"
FROM_DEFAULT = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.parquet"
TO_DEFAULT = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.1.parquet"
COMM = ROOT / "1705_1795/commissions/appointments_1705_1795.csv"
GNUM = ROOT / "release/1705_1795/release_20260701/g_number_assignment.json"
CORR_DIR = ROOT / "1705_1795/corrections"
KEY = ["j", "m", "d", "offset", "end"]


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def resolve_id(v: str) -> str:
    """Bake sometimes stores the full correction dict as delegate_id; take innermost to_id."""
    s = str(v)
    if not s.startswith("{"):
        return s
    m = re.search(r"'to_id': '([^']+)'", s)
    return m.group(1) if m else s


def normalize_person_ids(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    out = df.copy()
    raw = out["delegate_id"].astype(str)
    n_bad = int(raw.str.startswith("{").sum())
    out["delegate_id"] = raw.map(resolve_id)
    if "cons_id_str" in out.columns:
        out["cons_id_str"] = out["cons_id_str"].astype(str).map(resolve_id)
    return out, n_bad


def cons_to_g() -> dict[str, str]:
    if not GNUM.exists():
        return {}
    gnum = json.load(open(GNUM))
    return {str(g["cons_id_str"]): str(g["g_id"]) for g in gnum}


def commission_evidence(comm: pd.DataFrame, raa_id: str, y0: int, y1: int) -> dict:
    sub = comm[comm.raa_id.astype(str) == str(raa_id)]
    if sub.empty:
        return {
            "first_commission_year": "",
            "resolution_ids": "",
            "commission_dates": "",
            "rough_names": "",
            "evidence_note": "",
        }
    first = int(sub.year.min())
    in_span = sub[(sub.year >= y0) & (sub.year <= y1)].sort_values("date")
    if in_span.empty:
        in_span = sub.sort_values("date").head(5)
    res = ";".join(list(dict.fromkeys(in_span.resolution_id.astype(str).tolist()))[:8])
    dates = ";".join(list(dict.fromkeys(in_span.date.astype(str).tolist()))[:8])
    names = "; ".join(list(dict.fromkeys(in_span.rough_name.astype(str).tolist()))[:4])
    note = f"first commission {first}"
    if first > y1:
        note = f"target first commission {first} after moved span {y0}–{y1} (namesake split)"
    elif first > y0:
        note = f"first commission {first}; moved span includes pre-commission years"
    return {
        "first_commission_year": first,
        "resolution_ids": res,
        "commission_dates": dates,
        "rough_names": names,
        "evidence_note": note,
    }


def move_log(base: pd.DataFrame, bake: pd.DataFrame, comm: pd.DataFrame, c2g: dict[str, str]) -> pd.DataFrame:
    b = bake[KEY + ["delegate_id", "fullname", "pattern"]].copy()
    b["delegate_id"] = b.delegate_id.astype(str)
    o = base[KEY + ["delegate_id"]].copy()
    o["delegate_id"] = o.delegate_id.astype(str)
    m = b.merge(o, on=KEY, suffixes=("_to", "_from"))
    chg = m[m.delegate_id_to != m.delegate_id_from]
    if chg.empty:
        return pd.DataFrame()

    rows: list[dict] = []
    for (fid, tid), g in chg.groupby(["delegate_id_from", "delegate_id_to"]):
        y0, y1 = int(g.j.min()), int(g.j.max())
        n = len(g)
        pat_top = ""
        if "pattern" in g.columns:
            modes = g["pattern"].dropna().astype(str).mode()
            pat_top = modes.iloc[0] if len(modes) else ""
        ev_to = commission_evidence(comm, tid, y0, y1)
        ev_from = commission_evidence(comm, fid, y0, y1)
        has_appt = bool(ev_to["resolution_ids"] or ev_from["first_commission_year"])
        rows.append({
            "from_id": fid,
            "to_id": tid,
            "g_id_from": c2g.get(fid, ""),
            "g_id_to": c2g.get(tid, ""),
            "rows": n,
            "year_from": y0,
            "year_to": y1,
            "pattern_hint": (str(pat_top)[:120] + "…") if len(str(pat_top)) > 120 else pat_top,
            "from_first_commission_year": ev_from["first_commission_year"],
            "to_first_commission_year": ev_to["first_commission_year"],
            "appointment_resolution_ids": ev_to["resolution_ids"],
            "appointment_dates": ev_to["commission_dates"],
            "appointment_rough_names": ev_to["rough_names"],
            "evidence": ev_to["evidence_note"] or ev_from["evidence_note"],
            "evidence_source": "appointments_1705_1795" if has_appt else "delegate_qa_manual",
        })
    return pd.DataFrame(rows).sort_values(["rows"], ascending=False)


def align_columns(base: pd.DataFrame, bake: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in base.columns if c not in bake.columns]
    if missing:
        raise SystemExit(f"bake missing columns: {missing}")
    out = bake[list(base.columns)].copy()
    if len(out) != len(base):
        raise SystemExit(f"row count mismatch: bake {len(out)} vs base {len(base)}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bake", type=Path, default=BAKE_DEFAULT)
    ap.add_argument("--from-parquet", type=Path, default=FROM_DEFAULT, dest="from_p")
    ap.add_argument(
        "--diff-base",
        type=Path,
        default=None,
        help="parquet for move log diff (default: --from-parquet; use .bak-* after a prior promote)",
    )
    ap.add_argument("--to-parquet", type=Path, default=TO_DEFAULT, dest="to_p")
    ap.add_argument("--write", action="store_true", help="promote --to-parquet over --from-parquet (backup old)")
    ap.add_argument("--rebuild-release", action="store_true", help="run build_release_1705_1795_rc6.py after --write")
    args = ap.parse_args()

    if not args.bake.is_file():
        raise SystemExit(f"bake not found: {args.bake}")
    if not args.from_p.is_file():
        raise SystemExit(f"base parquet not found: {args.from_p}")

    base = pd.read_parquet(args.from_p)
    diff_base = pd.read_parquet(args.diff_base) if args.diff_base else base
    bake_raw = pd.read_parquet(args.bake)
    bake, dict_ids = normalize_person_ids(bake_raw)
    out = align_columns(base, bake)

    dup_k = out.duplicated(KEY, keep=False)
    if dup_k.any():
        raise SystemExit(f"duplicate KEY rows in bake: {int(dup_k.sum())}")

    comm = pd.read_csv(COMM, dtype={"raa_id": str}) if COMM.exists() else pd.DataFrame()
    moves = move_log(diff_base, bake, comm, cons_to_g())
    tag = date.today().strftime("%Y%m%d")
    CORR_DIR.mkdir(parents=True, exist_ok=True)
    moves_path = CORR_DIR / f"delegate_qa_ingest_{tag}_moves.csv"
    moves.to_csv(moves_path, index=False)

    stats = {
        "date": tag,
        "bake": str(args.bake),
        "bake_sha256": sha256(args.bake),
        "from_parquet": str(args.from_p),
        "from_sha256_before": sha256(args.from_p),
        "to_parquet": str(args.to_p),
        "rows": len(out),
        "bake_delegate_id_dict_rows_resolved": dict_ids,
        "diff_base": str(args.diff_base or args.from_p),
        "rows_changed_delegate_id": int(
            (diff_base.delegate_id.astype(str).map(resolve_id) != out.delegate_id.astype(str)).sum()
        ),
        "move_pairs": len(moves),
        "moves_csv": str(moves_path.relative_to(ROOT)),
        "appointments_csv": str(COMM.relative_to(ROOT)) if COMM.exists() else None,
    }

    args.to_p.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(args.to_p, index=False)
    stats["to_sha256"] = sha256(args.to_p)

    if args.write:
        backup = args.from_p.with_suffix(f".parquet.bak-{tag}")
        shutil.copy2(args.from_p, backup)
        shutil.copy2(args.to_p, args.from_p)
        stats["promoted_to"] = str(args.from_p)
        stats["backup"] = str(backup)
        stats["from_sha256_after"] = sha256(args.from_p)

    stats_path = CORR_DIR / f"delegate_qa_ingest_{tag}.json"
    stats_path.write_text(json.dumps(stats, indent=2) + "\n")

    print(json.dumps(stats, indent=2))
    if not moves.empty:
        print(f"\nTop moves ({len(moves)} pairs):")
        print(moves.head(12).to_string(index=False))

    if args.rebuild_release:
        if not args.write:
            raise SystemExit("--rebuild-release requires --write (release build reads promoted rc6)")
        build = ROOT / "scripts/build_release_1705_1795_rc6.py"
        rc = subprocess.call([sys.executable, str(build), "--attendance-long", str(args.from_p)])
        if rc != 0:
            raise SystemExit(rc)


if __name__ == "__main__":
    main()