# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "tabulate"]
# ///
"""Rebuild the Delegate QA bake 1705–1795 from source to result, with a per-row trace.

The Delegate QA app (``<worksheet>``) writes
``delegates_18ee_w_correcties_baked.parquet``; the ingest
(``scripts/ingest_delegate_qa_bake_1705_1795.py``) copies it into rc6 by KEY.
This script redoes the person-id part of that bake outside the app, step by
step, so every row can be traced and the result checked.

Steps (as in ``streamlit_worksheet`` at 89223b7, ``utils.py`` / ``sheet.py``):

  0. source   the occurrences (``delegates_18ee_w_correcties_20260123_marked.parquet``)
  1. load     ids as strings. The app at 89223b7 ran ``pd.to_numeric(..., errors="coerce")``,
              which turned every ``republic_add_*`` id into ``<NA>`` (a leftover from before
              ids became strings); reproduce mode does the same.
  2. remap    ``remappings.json`` (from_id → to_id for every row)
  3. filter   drop -1 / -20 placeholders and null ids
  4. layers   staged < approved < active (``corrections.json``); a later layer overwrites

Correction keys. Until 2026-12-22 the files were keyed by the app's merged row
number: the row's position after step 3 *with the legacy loader* ("app_row").
``scripts/migrate_correction_keys_1705_1795.py`` rewrites them to the source row
("source_row") and records that in ``correction_keys.json`` beside them. The
script reads that marker (no marker = app_row) and maps every key to its source
row, so keys keep pointing at the row they were saved for.

Key exceptions: ``SOURCE_ROW_SOURCES`` names entry sources whose keys were source rows
already (the Heinsius bulk reassignment); fixed mode reads them so.

Modes:
  reproduce   legacy loader, app layer order, keys read as the app read them; compare with the actual bake. FAIL
              when a row differs that a correction decided, or when more than
              ``--allow-unrecorded`` rows differ without any correction record.
  fixed       republic_add rows kept; further fixes by flag. Writes a separate
              result; never touches the bake or rc6.

Fix flags (fixed mode):
  --approved-wins    approved corrections overwrite the active ones (app: active wins)
  --apply-splits     apply the left id of ``staged_splits.json`` (the app never applies splits)
  --carry-unrecorded keep bake ids that no correction file records

Outputs in ``--out`` (default ``1705_1795/audit/``), ``<tag>`` = mode and flags:
  bake_trace_<tag>.parquet   one row per source row: id after every step, deciding layer
  bake_layers_<tag>.csv      one row per correction entry: stale / decides / overwritten / no-op
  bake_result_<tag>.parquet  (fixed) the resulting rows: KEY, lowerpattern, ids, deciding layer
  bake_report_<tag>.md       checks, counts, digest, input checksums

The digest is a sha256 over the trace in a fixed column order, sorted by source
row; equal inputs give an equal digest.

Run: ``uv run scripts/rebuild_bake_1705_1795.py [--mode reproduce|fixed] [flags]``
Tests: ``uv run --with pytest --with pandas --with pyarrow --with tabulate pytest tests/test_rebuild_bake_1705_1795.py``
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path, portable  # noqa: E402
WS = local_path("worksheet")
KEY = ["j", "m", "d", "offset", "end"]
APP_ORDER = ["staged_corrections", "approved_corrections", "corrections"]
PLACEHOLDERS = frozenset({"-1", "-20"})
NULL_IDS = frozenset({"nan", "none", "<na>", "", "nat"})
NA = "<NA>"
KEYS_MARKER = "correction_keys.json"   # written by migrate_correction_keys_1705_1795.py
# Entries written by a script that took its keys from the SOURCE file's index while the app read
# keys as merged-table positions. streamlit_worksheet/_bulk_reassign_heinsius.py: 1,228 rows of
# 13978 with the form heinsius/heynsius, meant for Heinsius 14024. The app applied them to 1,228
# other rows (van de lier, vermeulen, steenis, onderwater, …); found 2026-12-22. Fixed mode and the
# migration read these keys as source rows; reproduce mode keeps the app's reading.
SOURCE_ROW_SOURCES = frozenset({"bulk_reassign_heinsius"})
TRACE_COLS = ["src_row", *KEY, "lowerpattern", "src_id", "load_id", "remap_id", "dropped", "app_row",
              *APP_ORDER, "split_left", "result_id", "decided_by", "app_misread_key"]


# ---------------------------------------------------------------- id helpers
def resolve_id(v) -> str:
    """Plain id from an id or a correction record (as utils.resolve_delegate_id); '' for missing."""
    if isinstance(v, dict):
        v = v.get("to_id")
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return ""
    s = str(v).strip()
    while s.startswith("{"):
        m = re.search(r"'to_id':\s*'([^']+)'", s)
        if not m:
            break
        s = m.group(1).strip()
    if re.fullmatch(r"-?\d+\.0", s):
        s = s[:-2]
    return s


def legacy_load_id(v) -> str:
    """The app's loader at 89223b7: to_numeric(errors='coerce') → Int64 → str."""
    s = resolve_id(v)
    try:
        f = float(s)
    except ValueError:
        return NA
    return NA if f != f or not f.is_integer() else str(int(f))


def is_null(s: str) -> bool:
    return s.lower() in NULL_IDS


# ---------------------------------------------------------------- inputs
def entries_from_json(raw: dict) -> pd.DataFrame:
    """Correction file → one row per entry (key, to_id, from_id, source, at), sorted by key."""
    rows = []
    for k, v in raw.items():
        try:
            key = int(k)
        except ValueError:
            continue
        d = v if isinstance(v, dict) else {}
        fr = d.get("from_id")
        rows.append({"key": key, "to_id": resolve_id(v),
                     "from_id": resolve_id(fr) if fr is not None else None,
                     "source": d.get("source") or ("bare_" + type(v).__name__),
                     "at": d.get("updated_at") or d.get("approved_at")})
    return pd.DataFrame(rows, columns=["key", "to_id", "from_id", "source", "at"]).sort_values(
        "key", kind="stable").reset_index(drop=True)


@dataclass(frozen=True)
class Options:
    legacy_loader: bool = False      # app at 89223b7: republic_add ids lost at load
    approved_wins: bool = False
    apply_splits: bool = False
    key_numbering: str = "app_row"   # "app_row" (legacy files) or "source_row" (migrated, see correction_keys.json)
    # entry sources whose keys were source rows even in app_row files (see SOURCE_ROW_SOURCES)
    source_row_sources: frozenset = frozenset()


# ---------------------------------------------------------------- core
def rebuild(src: pd.DataFrame, layers: dict[str, pd.DataFrame], remap: dict[str, str],
            splits: dict[int, dict], opt: Options, misread_keys: tuple[int, ...] = ()) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Pure core: source rows + correction entries → (trace, entries). No I/O.

    ``src`` needs KEY, ``lowerpattern`` and ``delegate_id``; its row order is the source row.
    ``layers`` maps layer name → entries (``entries_from_json``), keys in the app numbering.
    """
    t = pd.DataFrame({"src_row": range(len(src))})
    for c in KEY + ["lowerpattern"]:
        t[c] = src[c].to_numpy()
    t["src_id"] = [resolve_id(v) for v in src["delegate_id"]]
    legacy = [legacy_load_id(v) for v in src["delegate_id"]]
    t["load_id"] = legacy if opt.legacy_loader else [s if s else NA for s in t["src_id"]]
    t["remap_id"] = [remap.get(x, x) for x in t["load_id"]]

    def drop_reason(load_id: str, src_id: str) -> str | None:
        if load_id in PLACEHOLDERS:
            return "placeholder"
        if is_null(load_id):
            return "republic_add id coerced to null" if src_id.startswith("republic_add_") else "null id"
        return None
    t["dropped"] = [drop_reason(r, s) for r, s in zip(t["remap_id"], t["src_id"])]
    kept = t["dropped"].isna().to_numpy()

    # the numbering the correction keys were saved in: legacy loader + remap + filter
    app_ids = [remap.get(x, x) for x in legacy]
    app_rows = [i for i, x in enumerate(app_ids) if not (x in PLACEHOLDERS or is_null(x))]  # app row -> src_row
    app_row = [None] * len(t)
    for n, r in enumerate(app_rows):
        app_row[r] = n
    t["app_row"] = pd.array(app_row, dtype="Int64")
    if opt.key_numbering == "app_row":
        key_row = lambda k: app_rows[k] if 0 <= k < len(app_rows) else None  # noqa: E731
    elif opt.key_numbering == "source_row":
        key_row = lambda k: k if 0 <= k < len(t) else None  # noqa: E731
    else:
        raise ValueError(f"unknown key numbering {opt.key_numbering!r}")

    cur = [r if k else None for r, k in zip(t["remap_id"], kept)]
    by = ["source" if k else None for k in kept]
    order = ["staged_corrections", "corrections", "approved_corrections"] if opt.approved_wins else APP_ORDER
    src_ids = t["src_id"].tolist()
    out = []
    for name in order:
        e = layers.get(name, entries_from_json({})).copy()
        # key exceptions first, so an ordinary (reviewer's) entry on the same row overwrites them
        exc = e["source"].isin(opt.source_row_sources)
        e = pd.concat([e[exc], e[~exc]], ignore_index=True)
        e["layer"] = name
        rows = [(k if 0 <= k < len(t) else None) if src_ok else key_row(k)
                for k, src_ok in zip(e["key"], e["source"].isin(opt.source_row_sources))]
        e["src_row"] = pd.array(rows, dtype="Int64")
        e["row_kept"] = pd.Series([r is not None and bool(kept[r]) for r in rows], index=e.index, dtype=bool)
        before, match, noop = [], [], []
        col = [None] * len(t)
        for r, to, fr in zip(rows, e["to_id"], e["from_id"]):
            if r is None or not kept[r]:
                before.append(None); match.append(None); noop.append(False)
                continue
            b = cur[r]
            before.append(b)
            match.append(None if fr is None else (fr == b or fr == src_ids[r]))
            noop.append(to == b)
            cur[r] = to
            by[r] = name
            col[r] = to
        e["before"], e["from_id_matches"] = before, pd.Series(match, index=e.index, dtype=object)
        e["noop"] = pd.Series(noop, index=e.index, dtype=bool)
        t[name] = col
        out.append(e)
    E = pd.concat(out, ignore_index=True)
    applied = E["row_kept"].astype(bool)
    last = E[applied].groupby("src_row")["layer"].agg("last")
    E["decides"] = applied & (E["layer"] == E["src_row"].map(last))
    E["overwritten_by_later"] = applied & ~E["decides"]

    split_left = [None] * len(t)
    for k in sorted(splits):
        r = key_row(k)
        if r is not None:
            split_left[r] = splits[k].get("left_id")
    t["split_left"] = split_left
    if opt.apply_splits:
        for r, sl in enumerate(split_left):
            if kept[r] and sl:
                cur[r], by[r] = resolve_id(sl), "staged_splits"
    # the app applies the active layer once before build_merged's placeholder filter (bake_headless), so an active
    # correction to a placeholder (-1, -20) removes the row from the bake; staged/approved ones to -20 stay as -20
    if "corrections" in t.columns:
        for r, v in enumerate(t["corrections"]):
            if v in PLACEHOLDERS and kept[r]:
                cur[r], by[r] = None, "corrections"
                t.at[r, "dropped"] = "placeholder by active correction"
    t["result_id"] = cur
    t["decided_by"] = by
    # rows the app hit when it read a source-row key (SOURCE_ROW_SOURCES) as an app row;
    # exception keys are equal in both numberings, and dropped ones come from the marker
    exc_keys = set(E.loc[E["source"].isin(SOURCE_ROW_SOURCES), "key"]) | set(misread_keys)
    hit = [False] * len(t)
    for k in exc_keys:
        if 0 <= k < len(app_rows):
            hit[app_rows[k]] = True
    t["app_misread_key"] = hit
    return t[TRACE_COLS], E


def digest(trace: pd.DataFrame) -> str:
    """sha256 of the trace in fixed column order, sorted by source row."""
    t = trace[TRACE_COLS].sort_values("src_row", kind="stable")
    csv = t.astype(str).to_csv(index=False, lineterminator="\n")
    return hashlib.sha256(csv.encode()).hexdigest()


def compare(trace: pd.DataFrame, bake: pd.DataFrame, rc6: pd.DataFrame) -> pd.DataFrame:
    """Add bake_id and rc6_id by KEY, and flag bake ids that no correction explains."""
    def ids(df, name):
        x = df[KEY].copy()
        for c in KEY:
            x[c] = pd.to_numeric(x[c], errors="coerce").astype("Int64")
        x[name] = [resolve_id(v) for v in df["delegate_id"]]
        return x
    t = trace.copy()
    for c in KEY:
        t[c] = pd.to_numeric(t[c], errors="coerce").astype("Int64")
    t = t.merge(ids(bake, "bake_id"), on=KEY, how="left").merge(ids(rc6, "rc6_id"), on=KEY, how="left")
    if len(t) != len(trace):
        raise SystemExit("KEY is not unique in bake or rc6")
    t["unrecorded"] = (t["result_id"].notna() & t["bake_id"].notna() & (t["decided_by"] == "source")
                       & (t["result_id"] != t["bake_id"]) & ~t["app_misread_key"])
    return t


# ---------------------------------------------------------------- run
def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_head(repo: Path) -> str:
    try:
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True).stdout.strip()
        return head + (" (dirty)" if dirty else "")
    except Exception:
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["reproduce", "fixed"], default="reproduce")
    ap.add_argument("--ws", type=Path, default=WS, help="Delegate QA worksheet directory")
    ap.add_argument("--source", type=Path)
    ap.add_argument("--bake", type=Path)
    ap.add_argument("--rc6", type=Path,
                    default=ROOT / "1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.parquet")
    ap.add_argument("--out", type=Path, default=ROOT / "1705_1795/audit")
    ap.add_argument("--allow-unrecorded", type=int, default=305,
                    help="reproduce: bake rows changed without any correction record (305 found 2026-12-22)")
    ap.add_argument("--approved-wins", action="store_true")
    ap.add_argument("--apply-splits", action="store_true")
    ap.add_argument("--carry-unrecorded", action="store_true")
    a = ap.parse_args(argv)
    flags = {k: getattr(a, k) for k in ("approved_wins", "apply_splits", "carry_unrecorded")}
    if a.mode == "reproduce" and any(flags.values()):
        ap.error("fix flags only apply in --mode fixed")
    marker = a.ws / KEYS_MARKER
    mk = json.loads(marker.read_text()) if marker.exists() else {}
    numbering = mk.get("numbering", "app_row")
    misread = tuple(sorted(int(d["source_row"]) for v in mk.get("dropped", {}).values() for d in v
                           if isinstance(d.get("entry"), dict) and d["entry"].get("source") in SOURCE_ROW_SOURCES))
    opt = Options(legacy_loader=a.mode == "reproduce", approved_wins=a.approved_wins,
                  apply_splits=a.apply_splits, key_numbering=numbering,
                  source_row_sources=SOURCE_ROW_SOURCES if a.mode == "fixed" else frozenset())

    files = {"source": a.source or a.ws / "delegates_18ee_w_correcties_20260123_marked.parquet",
             "bake": a.bake or a.ws / "delegates_18ee_w_correcties_baked.parquet", "rc6": a.rc6,
             "remappings": a.ws / "remappings.json", "staged_splits": a.ws / "staged_splits.json",
             **{n: a.ws / f"{n}.json" for n in APP_ORDER}}
    for name, p in files.items():
        if not p.exists():
            sys.exit(f"missing {name}: {p}")

    src = pd.read_parquet(files["source"], columns=KEY + ["lowerpattern", "delegate_id"])
    layers = {n: entries_from_json(json.loads(files[n].read_text())) for n in APP_ORDER}
    remap = {str(r["from_id"]): str(r["to_id"]) for r in json.loads(files["remappings"].read_text())
             if r.get("from_id") and r.get("to_id")}
    splits = {int(k): v for k, v in json.loads(files["staged_splits"].read_text()).items()}

    trace, E = rebuild(src, layers, remap, splits, opt, misread)
    t = compare(trace, pd.read_parquet(files["bake"], columns=KEY + ["delegate_id"]),
                pd.read_parquet(files["rc6"], columns=KEY + ["delegate_id"]))
    if a.carry_unrecorded:
        t.loc[t["unrecorded"], "result_id"] = t.loc[t["unrecorded"], "bake_id"]
        t.loc[t["unrecorded"], "decided_by"] = "bake_unrecorded"
    dg = digest(t)

    res = t["result_id"].notna()
    diff = res & t["bake_id"].notna() & (t["result_id"] != t["bake_id"])
    checks = {"source rows": len(t), "result rows": int(res.sum()), "bake rows": int(t["bake_id"].notna().sum()),
              "result rows not in bake": int((res & t["bake_id"].isna()).sum()),
              "bake rows not in result": int((~res & t["bake_id"].notna()).sum()),
              "result ≠ bake": int(diff.sum()),
              "  unrecorded (no correction file)": int((diff & t["unrecorded"]).sum()),
              "  rows the app hit by misreading a source-row key": int((diff & t["app_misread_key"]).sum()),
              "  decided by a correction": int((diff & ~t["unrecorded"] & ~t["app_misread_key"]).sum()),
              "bake ≠ rc6": int((t["bake_id"].notna() & (t["bake_id"] != t["rc6_id"])).sum())}
    ok = True
    if a.mode == "reproduce":
        ok = (checks["result rows not in bake"] == 0 and checks["bake rows not in result"] == 0
              and checks["  decided by a correction"] == 0
              and checks["  unrecorded (no correction file)"] <= a.allow_unrecorded)

    tag = a.mode if a.mode == "reproduce" else "fixed" + "".join("_" + k for k, v in flags.items() if v)
    a.out.mkdir(parents=True, exist_ok=True)
    t.to_parquet(a.out / f"bake_trace_{tag}.parquet", index=False)
    E.to_csv(a.out / f"bake_layers_{tag}.csv", index=False)
    if a.mode == "fixed":
        t.loc[res, KEY + ["lowerpattern", "src_id", "result_id", "decided_by"]].to_parquet(
            a.out / f"bake_result_{tag}.parquet", index=False)

    applied = E[E["row_kept"]]
    lay = (E.groupby(["layer", "source"], sort=False)
             .agg(entries=("key", "size"), stale_or_dropped=("row_kept", lambda s: int((~s).sum())),
                  decides=("decides", "sum"), overwritten=("overwritten_by_later", "sum"), noop=("noop", "sum"),
                  from_id_checked=("from_id_matches", lambda s: int(s.notna().sum())),
                  from_id_mismatch=("from_id_matches", lambda s: int((s == False).sum())))  # noqa: E712
             .reset_index())
    fin = applied[applied["decides"]][["src_row", "layer", "to_id"]].rename(columns={"layer": "by", "to_id": "final"})
    ow = applied[applied["overwritten_by_later"] & ~applied["noop"]].merge(fin, on="src_row")
    ow = ow[ow["to_id"] != ow["final"]].groupby(["layer", "source", "by"]).size().rename("rows").reset_index()
    drops = t["dropped"].value_counts().sort_index()
    lost = (t[t["dropped"] == "republic_add id coerced to null"]["src_id"].value_counts()
            .rename_axis("id").reset_index().sort_values(["count", "id"], ascending=[False, True]))
    unrec = (t[t["unrecorded"]].groupby(["src_id", "bake_id"]).size().rename("rows").reset_index()
             .sort_values(["rows", "src_id", "bake_id"], ascending=[False, True, True]))
    by = t.loc[res, "decided_by"].value_counts().sort_index()

    md = [f"# Bake 1705–1795: {tag}", "",
          f"Run {dt.datetime.now().isoformat(timespec='seconds')}; `scripts/rebuild_bake_1705_1795.py`; "
          f"worksheet code {git_head(a.ws)}; options {opt}; carry_unrecorded={a.carry_unrecorded}.", "",
          "## Result", "", (f"**{'PASS' if ok else 'FAIL'}**  " if a.mode == "reproduce" else "") +
          f"digest `{dg}`", "",
          "| check | rows |", "|---|---:|", *[f"| {k} | {v:,} |" for k, v in checks.items()], "",
          "Rows by deciding step: " + ", ".join(f"{k} {v:,}" for k, v in by.items()), "",
          "## Rows dropped before the corrections", "",
          "| reason | rows |", "|---|---:|", *[f"| {k} | {v:,} |" for k, v in drops.items()], "",
          ("republic_add ids lost at load: " + ", ".join(f"{r.id} {r.count:,}" for r in lost.itertuples())
           if len(lost) else "No republic_add rows lost."), "",
          "## Correction layers (in order of application; later overwrites earlier)", "",
          lay.to_markdown(index=False), "",
          "`stale_or_dropped`: key beyond the rows, or its row was dropped before the corrections. "
          "`noop`: sets the id the row already has. `from_id_mismatch`: the recorded from_id is neither the "
          "row's source id nor its id before the layer, so the key may point at another row.", "",
          "## Entries overwritten with a different id by a later layer", "",
          ow.to_markdown(index=False) if len(ow) else "none", "",
          "## Bake ids that no correction file records", "",
          unrec.head(25).to_markdown(index=False) if len(unrec) else "none", "",
          f"## Splits: {len(splits)} entries; " +
          ("left id applied (right rows not added)" if a.apply_splits else "not applied (the app never applies splits)"), "",
          "## Inputs", "", "| file | sha256 |", "|---|---|",
          *[f"| `{portable(p)}` | `{sha256(p)[:16]}` |" for p in files.values()], ""]
    (a.out / f"bake_report_{tag}.md").write_text("\n".join(md))
    print("\n".join(md[4:9 + len(checks) + 2]))
    print(f"→ {a.out / f'bake_report_{tag}.md'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
