# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "tabulate"]
# ///
"""Build the 1705–1795 exchange release from source: occurrences + Delegate QA corrections → JSON.

One run, every step checked; equal inputs give byte-equal outputs.

  1. keys      the worksheet's ``correction_keys.json`` must say ``source_row``
               (``migrate_correction_keys_1705_1795.py`` writes it)
  2. bake      the Delegate QA app's own code, headless
               (``streamlit_worksheet/bake_headless.py``) → ``attendance_long_1705_1795_<DATE>.parquet``
  3. rebuild   the independent rebuild (``rebuild_bake_1705_1795.py --mode fixed``) → trace + report,
               including the differences from the bake rc6 came from (``--reference-bake``)
  4. compare   bake and rebuild must give the same person for every source row, or the run stops
  5. release   ``build_release_1705_1795_rc6.py`` on the bake → attendance and delegates JSON
               in the previous releases' layout
  6. record    ``build_provenance.json``: inputs, code versions, outputs (sha256), the checks

Writes:
  1705_1795/consolidated/attendance_long_1705_1795_<DATE>.parquet
  1705_1795/audit/<DATE>/                  rebuild trace, layers, report
  release/release_<DATE>_1705_1795/        attendance_1705_1795_<DATE>.json, delegates_1705_1795_<DATE>.json,
                                           g_number_assignment.json, new_g_numbers.json, build_stats.json,
                                           build_provenance.json, RELEASE_NOTES.md
Refuses to overwrite an existing release folder or bake (use a new ``--date`` or remove them).

Run: ``uv run scripts/build_1705_1795_from_source.py [--ws <worksheet>] [--date YYYYMMDD]``
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path, portable  # noqa: E402
WS = local_path("worksheet")
WS_INPUTS = ["delegates_18ee_w_correcties_20260123_marked.parquet", "staged_corrections.json",
             "approved_corrections.json", "corrections.json", "staged_splits.json", "remappings.json",
             "splits_reviewed.json",
             "new_delegates.json", "delegate_edits.json", "correction_keys.json", "abbrd.parquet"]
RELEASE_INPUTS = ["release/1705_1795/release_20260701/g_number_assignment.json",
                  "release/release_20261223_1705_1795/g_number_assignment.json",
                  "release/release_20261223_1705_1795/delegates_1705_1795_20261223.json",
                  "release/final_release_20260701/delegates_1705_1795_20260701.json",
                  "release/final_release_20260701/president_18c_20260701.ops.parquet",
                  "release/final_release_20260701/identity_g_id_patch.json",
                  "1705_1795/corrections/obvious_review_reversals.csv",
                  "1705_1795/corrections/person_names.json",
                  "1705_1795/sources/v14_praeside_1705_1795.csv",
                  "1705_1795/sources/v14_praeside_1705_1795.meta.json"]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_state(repo: Path) -> dict:
    def g(*a):
        return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout
    # the repository's name only, never this machine's path; status lines are "XY path" (no strip: X may be a space)
    return {"repo": repo.name, "head": g("rev-parse", "HEAD").strip(), "branch": g("branch", "--show-current").strip(),
            "modified": sorted(line[3:] for line in g("status", "--porcelain", "--untracked-files=no").splitlines()
                               if line.strip())}


def run(cmd: list[str], cwd: Path) -> str:
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"step failed: {' '.join(cmd)}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r.stdout


def compare(bake: pd.DataFrame, trace: pd.DataFrame) -> dict:
    """Bake (app) against rebuild trace (script), per source row."""
    t = trace[trace["result_id"].notna()][["src_row", "result_id"]]
    m = bake[["src_row", "delegate_id"]].merge(t, on="src_row", how="outer", indicator=True)
    return {"rows_bake": int(len(bake)), "rows_rebuild": int(len(t)),
            "only_in_bake": int((m["_merge"] == "left_only").sum()),
            "only_in_rebuild": int((m["_merge"] == "right_only").sum()),
            "person_differs": int(((m["_merge"] == "both")
                                   & (m["delegate_id"].astype(str) != m["result_id"].astype(str))).sum())}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ws", type=Path, default=WS, help="Delegate QA worksheet (code and correction files)")
    ap.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    ap.add_argument("--release-dir", type=Path, default=None, help="default release/release_<date>_1705_1795")
    ap.add_argument("--bake-out", type=Path, default=None,
                    help="default 1705_1795/consolidated/attendance_long_1705_1795_<date>.parquet")
    ap.add_argument("--reference-bake", type=Path, default=WS / "delegates_18ee_w_correcties_baked.parquet",
                    help="the bake rc6 came from (sha256 in 1705_1795/corrections/delegate_qa_ingest_20261221.json)")
    ap.add_argument("--audit-dir", type=Path, default=None, help="default 1705_1795/audit/<date>")
    a = ap.parse_args(argv)
    rel = a.release_dir or ROOT / "release" / f"release_{a.date}_1705_1795"
    bake_p = a.bake_out or ROOT / "1705_1795/consolidated" / f"attendance_long_1705_1795_{a.date}.parquet"
    audit = a.audit_dir or ROOT / "1705_1795/audit" / a.date
    for p in (rel, bake_p):
        if p.exists():
            sys.exit(f"exists, refusing to overwrite: {p}")

    # 1. keys
    marker = a.ws / "correction_keys.json"
    if not marker.exists() or json.loads(marker.read_text()).get("numbering") != "source_row":
        sys.exit(f"{marker}: keys are not source rows; run migrate_correction_keys_1705_1795.py --write first")
    inputs = {f"worksheet/{n}": sha256(a.ws / n) for n in WS_INPUTS if (a.ws / n).exists()}
    inputs |= {n: sha256(ROOT / n) for n in RELEASE_INPUTS}
    inputs["reference_bake (rc6's)"] = sha256(a.reference_bake)
    extab = local_path("raa_extab")   # person details for men the bake has none for
    inputs["raa_convert/extab.pkl"] = sha256(extab)

    # 2. bake with the app's code
    bake_p.parent.mkdir(parents=True, exist_ok=True)
    stdout = run(["uv", "run", "python", "bake_headless.py", "--out", str(bake_p)], a.ws)
    bake_info = json.loads(stdout[stdout.index("{"):])
    if "out" in bake_info:
        bake_info["out"] = portable(bake_info["out"])

    # 3. independent rebuild
    run(["uv", "run", str(ROOT / "scripts/rebuild_bake_1705_1795.py"), "--mode", "fixed",
         "--ws", str(a.ws), "--bake", str(a.reference_bake), "--out", str(audit)], ROOT)
    trace = pd.read_parquet(audit / "bake_trace_fixed.parquet", columns=["src_row", "result_id"])

    # 4. compare
    bake = pd.read_parquet(bake_p, columns=["src_row", "delegate_id"])
    cmp = compare(bake, trace)
    if cmp["only_in_bake"] or cmp["only_in_rebuild"] or cmp["person_differs"]:
        sys.exit(f"app bake and rebuild disagree: {cmp}; release not built")

    # 5. release JSON
    run(["uv", "run", "--with", "pandas", "--with", "pyarrow", "python",
         str(ROOT / "scripts/build_release_1705_1795_rc6.py"),
         "--attendance-long", str(bake_p), "--date", a.date, "--out", str(rel), "--report-dir", str(audit)]
        + (["--splits", str(a.ws / "splits_reviewed.json")] if (a.ws / "splits_reviewed.json").exists() else []), ROOT)

    # 6. record
    def name(p: Path) -> str:
        return str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else p.name
    outputs = {name(p): sha256(p) for p in sorted(rel.iterdir())} | {name(bake_p): sha256(bake_p)}
    stats = json.loads((rel / "build_stats.json").read_text())
    prov = {"built_on": a.date, "script": "scripts/build_1705_1795_from_source.py",
            "steps": ["keys", "bake (app code, headless)", "rebuild (independent)", "compare", "release", "record"],
            "code": {"republic_delegates_data": git_state(ROOT), "streamlit_worksheet": git_state(a.ws)},
            "key_numbering": json.loads(marker.read_text()),
            "inputs_sha256": inputs, "bake": bake_info, "compare_bake_vs_rebuild": cmp,
            "outputs_sha256": outputs}
    prov["key_numbering"].pop("dropped", None)    # the full list stays in the worksheet's marker
    (rel / "build_provenance.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n")
    report = (audit / "bake_report_fixed.md").read_text()
    notes = [f"# 1705–1795 attendance, built {a.date} from source", "",
             "Built by `scripts/build_1705_1795_from_source.py` from the Delegate QA occurrences and correction",
             "files; layout as the previous releases (`attendance_1705_1795_<date>.json`, `delegates_1705_1795_<date>.json`).", "",
             "## Against rc6 (release_20261221_rc6)", "",
             f"- {bake_info['rows']:,} occurrence rows (rc6: 420,747). The 7,113 extra rows are occurrences of non-RAA",
             "  delegates (`republic_add_*`) that the Delegate QA loader dropped until 2026-12-22.",
             "- 1,228 rows that the Heinsius bulk reassignment hit by a key mix-up get their own person back",
             "  (van de Lier, Vermeulen, Steenis, Onderwater, …); the Heinsius rows themselves keep the reviewers' ids.",
             "- 305 rows that rc6's bake changed without any correction record keep rc6's id (decision 2026-12-22);",
             "  they are now approved corrections with source `rc6_bake_unrecorded`.",
             "- 323 rows with the UI label `Selected: 19948` as id are Geelvinck, Lieve (19948) (fix 2026-12-22).",
             f"- Rows with id -20 (the ZEx attendance, no delegate) are left out and get no G: "
             f"{stats.get('rows_dropped_no_person_id')} (decision 2026-12-22).",
             f"- Splits (rows whose form holds two delegates run together, reviewed in `split_view_1705_1795.py`):",
             f"  {stats.get('splits', {}).get('rows_split', 0)} rows split; {stats.get('split_person_days', 0)} person-days exist",
             "  only through a split (column `split` = 1). The old `staged_splits.json` is not used: its keys point to",
             "  the wrong rows.",
             f"- Release rows {stats.get('release_rows'):,}; new G numbers {stats.get('new_g_numbers')}.", "",
             "## Checks", "",
             f"- The app's bake and the independent rebuild agree on every source row: {cmp}.",
             "- Input and output checksums: `build_provenance.json`.", "",
             "## Rebuild report", "", report.split("## Result", 1)[-1].join(["## Result", ""])]
    (rel / "RELEASE_NOTES.md").write_text("\n".join(notes) + "\n")
    print(json.dumps({"release": str(rel), "compare": cmp, "release_rows": stats.get("release_rows"),
                      "outputs": outputs}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
