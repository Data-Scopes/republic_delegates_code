# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "tabulate"]
# ///
"""Migrate the Delegate QA correction keys 1705–1795 from app row numbers to source row numbers.

Why. Until 2026-12-22 the Delegate QA app (``~/develop/streamlit_worksheet``) keyed its
corrections by the row's position in the merged table: the occurrences after its
loader had dropped placeholders (-1/-20), null ids and, through a leftover numeric
conversion, every ``republic_add_*`` id. That position ("app_row") shifts whenever the
set of dropped rows changes, so fixing the loader would move every key to another
row. The source row (the row's position in the occurrences file) does not shift.

What. For each correction file (``staged_corrections``, ``approved_corrections``,
``corrections``, ``staged_splits``) every key k becomes the source row of app row k,
except entries whose source is in ``SOURCE_ROW_SOURCES`` (rebuild script): their keys
were source rows already (the Heinsius bulk reassignment) and stay. Where such an
entry and a reviewer's entry land on the same row, the reviewer's entry stays and the
other is dropped (listed in the marker).
Entries are not changed otherwise. The files are written sorted by key, so equal input
gives byte-equal output. The numbering is recorded in ``correction_keys.json``; the
app and ``rebuild_bake_1705_1795.py`` read it.

Checks (all must hold, or nothing is written):
  1. no file is already migrated (marker absent);
  2. every key is an app row (0 ≤ k < number of app rows); no key collides after mapping;
  3. the rebuild trace with the old keys and with the new keys has the same digest,
     in reproduce mode and in fixed mode (each entry lands on the same source row).

Writes (with ``--write``; without it a dry run that only reports):
  <file>.bak_app_row_<DATE>.json   copy of each original, never overwritten
  <file>.json                      migrated
  correction_keys.json             {"numbering": "source_row", ...: provenance}

Run: ``uv run scripts/migrate_correction_keys_1705_1795.py --ws <worksheet dir> [--write]``
Close the Delegate QA app first: a running session would write old keys back.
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

FILES = [*rb.APP_ORDER, "staged_splits"]
SOURCE = "delegates_18ee_w_correcties_20260123_marked.parquet"


def app_rows(src: pd.DataFrame, remap: dict[str, str]) -> list[int]:
    """app row -> source row, as the app at 89223b7 numbered its merged table."""
    ids = [remap.get(x, x) for x in (rb.legacy_load_id(v) for v in src["delegate_id"])]
    return [i for i, x in enumerate(ids) if not (x in rb.PLACEHOLDERS or rb.is_null(x))]


def _exception(v) -> bool:
    return isinstance(v, dict) and v.get("source") in rb.SOURCE_ROW_SOURCES


def migrate_keys(raw: dict, rows: list[int], n_source: int | None = None,
                 dropped: list | None = None) -> dict:
    """{app_row: entry} -> {source_row: entry}, sorted by key. Raises on a bad or colliding key.

    Entries whose ``source`` is in ``rb.SOURCE_ROW_SOURCES`` already have source-row keys and keep
    them. When such an entry lands on the same row as an ordinary entry, the ordinary one (a
    reviewer's) wins and the exception is appended to ``dropped`` as (source_row, entry); the
    rebuild script applies the same rule (exceptions first, ordinary entries overwrite).
    """
    out: dict[int, object] = {}
    items = sorted(raw.items(), key=lambda kv: (not _exception(kv[1]), int(kv[0])))  # exceptions first
    for k, v in items:
        n = int(k)
        if isinstance(v, dict) and v.get("source") in rb.SOURCE_ROW_SOURCES:
            if n_source is not None and not 0 <= n < n_source:
                raise ValueError(f"key {k} is not a source row")
            s = n
        else:
            if not 0 <= n < len(rows):
                raise ValueError(f"key {k} is not an app row (0..{len(rows) - 1})")
            s = rows[n]
        if s in out:
            if _exception(out[s]) and not _exception(v):
                if dropped is not None:
                    dropped.append((s, out[s]))
            else:
                raise ValueError(f"keys collide on source row {s}")
        out[s] = v
    return {str(k): out[k] for k in sorted(out)}


def dumps(d: dict) -> str:
    return json.dumps(d, indent=2, ensure_ascii=False) + "\n"


def trace(src, raws: dict, remap, numbering: str, legacy: bool, source_row_sources=rb.SOURCE_ROW_SOURCES,
          misread: tuple[int, ...] = ()):
    """Rebuild trace. ``misread``: keys of exception entries no longer in the files (dropped by the
    migration), so the trace still marks the rows the app hit with them."""
    layers = {n: rb.entries_from_json(raws[n]) for n in rb.APP_ORDER}
    splits = {int(k): v for k, v in raws["staged_splits"].items()}
    t, _ = rb.rebuild(src, layers, remap, splits, rb.Options(legacy_loader=legacy, key_numbering=numbering,
                                                             source_row_sources=source_row_sources), misread)
    return t


def trace_digest(src, raws: dict, remap, numbering: str, legacy: bool, misread: tuple[int, ...] = ()) -> str:
    return rb.digest(trace(src, raws, remap, numbering, legacy, misread=misread))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ws", type=Path, default=rb.WS)
    ap.add_argument("--source", type=Path)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    a = ap.parse_args(argv)

    marker = a.ws / rb.KEYS_MARKER
    if marker.exists():
        sys.exit(f"already migrated: {marker} says {json.loads(marker.read_text()).get('numbering')}")
    src_p = a.source or a.ws / SOURCE
    src = pd.read_parquet(src_p, columns=rb.KEY + ["lowerpattern", "delegate_id"])
    remap = {str(r["from_id"]): str(r["to_id"]) for r in json.loads((a.ws / "remappings.json").read_text())
             if r.get("from_id") and r.get("to_id")}
    rows = app_rows(src, remap)

    old = {n: json.loads((a.ws / f"{n}.json").read_text()) for n in FILES}
    dropped: dict[str, list] = {n: [] for n in FILES}
    new = {n: migrate_keys(old[n], rows, len(src), dropped[n]) for n in FILES}

    # proof: with the key exceptions read as source rows, old and new keys give the same trace
    misread = tuple(sorted(r for v in dropped.values() for r, _ in v))
    proof = {}
    for mode, legacy in (("reproduce", True), ("fixed", False)):
        d_old = trace_digest(src, old, remap, "app_row", legacy)
        d_new = trace_digest(src, new, remap, "source_row", legacy, misread)
        proof[mode] = {"digest_app_row_keys": d_old, "digest_source_row_keys": d_new, "equal": d_old == d_new}
    # what the exceptions change against the app's own reading
    t_app = trace(src, old, remap, "app_row", True, frozenset())
    t_new = trace(src, new, remap, "source_row", True, misread=misread)
    ch = (t_app["result_id"].fillna("") != t_new["result_id"].fillna(""))
    proof["exceptions"] = {"sources": sorted(rb.SOURCE_ROW_SOURCES),
                           "rows_changed_vs_app_reading": int(ch.sum()),
                           "dropped_for_a_reviewer_entry_on_the_same_row": {n: len(v) for n, v in dropped.items()}}
    counts = {n: len(old[n]) for n in FILES}
    moved = {n: sum(1 for k, v in old[n].items() if not _exception(v) and rows[int(k)] != int(k)) for n in FILES}
    print(json.dumps({"app_rows": len(rows), "source_rows": len(src), "entries": counts,
                      "entries_whose_key_changes": moved, "proof": proof}, indent=1))
    if not all(p["equal"] for m, p in proof.items() if m != "exceptions"):
        sys.exit("FAIL: the new keys do not reproduce the old trace; nothing written")
    if not a.write:
        print("dry run: nothing written (use --write)")
        return 0

    for n in FILES:
        bak = a.ws / f"{n}.bak_app_row_{a.date}.json"
        if bak.exists():
            sys.exit(f"backup exists, refusing to overwrite: {bak}")
    for n in FILES:
        f = a.ws / f"{n}.json"
        (a.ws / f"{n}.bak_app_row_{a.date}.json").write_bytes(f.read_bytes())
        f.write_text(dumps(new[n]))
    marker.write_text(dumps({
        "numbering": "source_row",
        "meaning": "correction keys are row positions (0-based) in the source occurrences file",
        "source_file": src_p.name, "source_sha256": rb.sha256(src_p),
        "migrated_from": "app_row (merged-table position under the app's loader at 89223b7)",
        "migrated_on": a.date, "script": "republic_delegates_data/scripts/migrate_correction_keys_1705_1795.py",
        "entries": counts, "proof": proof,
        "dropped": {n: [{"source_row": r, "entry": e} for r, e in v] for n, v in dropped.items() if v}}))
    print(f"written; marker {marker}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
