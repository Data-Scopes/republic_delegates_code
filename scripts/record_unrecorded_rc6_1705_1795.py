# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "tabulate"]
# ///
"""Record rc6's unrecorded person ids as approved corrections (decision of 2026-12-22: keep rc6's id).

rc6's bake (``delegates_18ee_w_correcties_baked.parquet``, 2026-12-21) gives 305 rows an id that no
correction file holds (probably app session state that was never saved; source ids 12399, 17446,
17494, …). The user decided to keep rc6's id for them. So that the app's bake and the rebuild both
carry it, each becomes an entry in ``approved_corrections.json``:

    "<source row>": {"to_id": <rc6 id>, "from_id": <source id>, "approved_at": "<DATE>T00:00:00",
                     "source": "rc6_bake_unrecorded"}

The rows are found with the rebuild (fixed mode, current files): rows that no correction decides and
whose result differs from rc6's bake, excluding rows the app hit by misreading a source-row key
(those are corrected, not unrecorded). Refuses when a key already has an entry or the keys are not
source rows. Backs up the file first (``approved_corrections.bak_before_rc6_unrecorded_<DATE>.json``);
writes keys sorted, so equal input gives equal output. Dry run without ``--write``.

Run: ``uv run scripts/record_unrecorded_rc6_1705_1795.py [--ws DIR] [--write]``
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import pandas as pd

_p = Path(__file__).resolve().parent / "rebuild_bake_1705_1795.py"
_spec = importlib.util.spec_from_file_location("rebuild_bake", _p)
rb = importlib.util.module_from_spec(_spec)
sys.modules["rebuild_bake"] = rb
_spec.loader.exec_module(rb)

SOURCE_TAG = "rc6_bake_unrecorded"


def unrecorded(ws: Path, bake_p: Path) -> pd.DataFrame:
    """Rows whose rc6 bake id no correction explains: src_row, src_id, bake_id."""
    marker = json.loads((ws / rb.KEYS_MARKER).read_text())
    if marker.get("numbering") != "source_row":
        sys.exit("correction keys are not source rows; migrate first")
    misread = tuple(sorted(int(d["source_row"]) for v in marker.get("dropped", {}).values() for d in v))
    src = pd.read_parquet(ws / "delegates_18ee_w_correcties_20260123_marked.parquet",
                          columns=rb.KEY + ["lowerpattern", "delegate_id"])
    layers = {n: rb.entries_from_json(json.loads((ws / f"{n}.json").read_text())) for n in rb.APP_ORDER}
    remap = {str(r["from_id"]): str(r["to_id"]) for r in json.loads((ws / "remappings.json").read_text())
             if r.get("from_id") and r.get("to_id")}
    splits = {int(k): v for k, v in json.loads((ws / "staged_splits.json").read_text()).items()}
    opt = rb.Options(key_numbering="source_row", source_row_sources=rb.SOURCE_ROW_SOURCES)
    t, _ = rb.rebuild(src, layers, remap, splits, opt, misread)
    bake = pd.read_parquet(bake_p, columns=rb.KEY + ["delegate_id"])
    c = rb.compare(t, bake, bake)
    return c.loc[c["unrecorded"], ["src_row", "src_id", "bake_id"]].sort_values("src_row").reset_index(drop=True)


def add_entries(approved: dict, rows: pd.DataFrame, date: str) -> dict:
    """approved + one entry per row; sorted by key. Raises when a key already has an entry."""
    clash = [str(r) for r in rows["src_row"] if str(r) in approved]
    if clash:
        raise ValueError(f"{len(clash)} rows already have an approved entry: {clash[:5]}")
    out = dict(approved)
    for r in rows.itertuples(index=False):
        out[str(int(r.src_row))] = {"to_id": r.bake_id, "from_id": r.src_id,
                                    "approved_at": f"{date[:4]}-{date[4:6]}-{date[6:]}T00:00:00",
                                    "source": SOURCE_TAG}
    return {k: out[k] for k in sorted(out, key=int)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ws", type=Path, default=rb.WS)
    ap.add_argument("--bake", type=Path, default=None, help="rc6's bake (default <ws>/delegates_18ee_w_correcties_baked.parquet)")
    ap.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    ap.add_argument("--expect", type=int, default=305, help="refuse unless exactly this many rows are found")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    f = a.ws / "approved_corrections.json"
    approved = json.loads(f.read_text())
    if any(isinstance(v, dict) and v.get("source") == SOURCE_TAG for v in approved.values()):
        sys.exit(f"{f.name} already holds {SOURCE_TAG} entries")
    rows = unrecorded(a.ws, a.bake or a.ws / "delegates_18ee_w_correcties_baked.parquet")
    print(rows.groupby(["src_id", "bake_id"]).size().rename("rows").sort_values(ascending=False).to_string())
    print(f"rows: {len(rows)}")
    if len(rows) != a.expect:
        sys.exit(f"found {len(rows)} rows, expected {a.expect}; nothing written")
    new = add_entries(approved, rows, a.date)
    if not a.write:
        print("dry run: nothing written (use --write)")
        return 0
    bak = a.ws / f"approved_corrections.bak_before_rc6_unrecorded_{a.date}.json"
    if bak.exists():
        sys.exit(f"backup exists: {bak}")
    bak.write_bytes(f.read_bytes())
    f.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n")
    print(f"written: {len(rows)} entries into {f}; backup {bak.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
