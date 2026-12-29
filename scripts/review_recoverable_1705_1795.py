# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl", "tabulate"]
# ///
"""Review sheet for the automatically recoverable rows of a 1705–1795 build, and applying the verdicts.

  build   ``remaining_problems_rows.parquet`` (``remaining_problems_1705_1795.py``) → one proposal per
          (current person, written form, proposed person, method), with the evidence; workbook
          ``review/review_recoverable_1705_1795.xlsx``. An existing workbook's verdicts and notes are kept
          (matched by the proposal key) after a backup. Then Goetgevonden links (``add_app_links.py``).
  apply   accepted proposals → entries in the worksheet's ``corrections.json`` (the top layer, so they are
          not overruled), source ``review_recoverable``, ``from_id`` = the person they replace. An existing
          entry on the row is replaced and logged (its from_id is kept, so the bake's from_id check still
          holds). Dry run without ``--write``; backup first.
          ``--all``: also every proposal without a verdict, source ``review_recoverable_auto`` (user,
          2026-12-22: "fix the 10000+ to a new release"); reject and unsure are never applied. Those
          entries stay distinguishable from reviewed ones and can be withdrawn by source.

Methods (from ``remaining_problems_1705_1795.py``):
  vote      the same written form within ±2 years: ≥5 rows, ≥60% for one person alive and adult then
  cluster   withdraw an out-of-scope cluster_bulk entry: the id below it is alive and adult then
A row that both methods recover is proposed by vote. Only rows that are dead, under 18 or outside the
hypothetical life are proposed; rows without any life data are not.

Tabs:
  proposals    one line per proposal: verdict (accept / reject / unsure), note, evidence, links
  rows         every row of every proposal (src_row, date, form)
  invalid_ids  rows whose id is no person (-20, -1, ``Selected: …``): signs of invalid patterns; kept
               in the data for rebuilds (user, 2026-12-22); no verdict here

Run: ``uv run scripts/review_recoverable_1705_1795.py build --date YYYYMMDD``
     ``uv run scripts/review_recoverable_1705_1795.py apply [--all] [--write]``
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
WS = local_path("worksheet")
SHEET = ROOT / "review" / "review_recoverable_1705_1795.xlsx"
VERDICTS = ["accept", "reject", "unsure"]
RAA = "http://127.0.0.1:5173/personen/"
SOURCE_TAG = "review_recoverable"
AUTO_TAG = "review_recoverable_auto"
INVALID = ("-20", "-1", "Selected")


def life_str(r, p: str) -> str:
    b, d = r.get(f"{p}born"), r.get(f"{p}died")
    if pd.notna(b) or pd.notna(d):
        return f"{'' if pd.isna(b) else int(b)}–{'' if pd.isna(d) else int(d)}"
    hb, hd = r.get(f"{p}hyp_born"), r.get(f"{p}hyp_died")
    if pd.notna(hb):
        return f"hyp {int(hb)}–{'' if pd.isna(hd) else int(hd)}"
    return "?"


def proposals(audit: Path, ws: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    x = pd.read_parquet(audit / "remaining_problems_rows.parquet")
    date = audit.name
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{date}.parquet",
                        columns=["src_row", "m", "d"])
    x = x.merge(b, on="src_row", how="left")
    x["date"] = [f"{j:04d}-{m:02d}-{d:02d}" for j, m, d in zip(x["j"], x["m"], x["d"])]
    life = x.drop_duplicates("delegate_id").set_index("delegate_id")[["fullname", "born", "died", "hyp_born", "hyp_died"]]

    # only rows whose life shows the problem; rows without any life data (mostly the republic_add_*
    # persons added by hand) are not proposed: nothing shows they are wrong
    rec = x[(x["recover_vote"] | x["recover_cluster"]) & x["type"].isin(["dead", "under_18", "hyp_outside"])].copy()
    rec["method"] = ["vote" if v else "cluster" for v in rec["recover_vote"]]
    rec["proposed_id"] = [v if m == "vote" else c for v, c, m in zip(rec["vote_id"], rec["below_id"], rec["method"])]
    rec["share"] = rec["vote_n"].astype("Float64") / rec["vote_total"].astype("Float64")
    rec["key"] = rec["delegate_id"] + "|" + rec["form"] + "|" + rec["proposed_id"].astype(str) + "|" + rec["method"]

    # persons for the proposed ids: the person table (they may not occur in the build yet)
    sys.path.insert(0, str(Path(__file__).parent))
    from remaining_problems_1705_1795 import life_table  # noqa: E402
    lt = life_table(ws).set_index("pid")

    g = rec.groupby("key", sort=False)
    P = g.agg(method=("method", "first"), form=("form", "first"), current_id=("delegate_id", "first"),
              problem=("type", lambda s: ", ".join(sorted(set(s)))), proposed_id=("proposed_id", "first"),
              rows=("src_row", "size"), first=("date", "min"), last=("date", "max"),
              share_min=("share", "min"), share_max=("share", "max"),
              votes_min=("vote_total", "min"), votes_max=("vote_total", "max")).reset_index()
    P["current_name"] = P["current_id"].map(life["fullname"])
    P["current_life"] = [life_str(life.loc[c].add_prefix("c_").to_dict(), "c_") if c in life.index else "?"
                         for c in P["current_id"]]
    P["proposed_name"] = P["proposed_id"].map(lt["fullname"])
    P["proposed_life"] = [life_str(lt.loc[p].to_dict(), "") if p in lt.index else "?" for p in P["proposed_id"]]
    # per row: share of the form's rows (±2 years) for the proposed person, and how many rows voted
    P["vote"] = ["" if pd.isna(a) else
                 (f"{100 * a:.0f}%" if round(100 * a) == round(100 * b) else f"{100 * a:.0f}–{100 * b:.0f}%")
                 + f" of {int(lo)}" + ("" if lo == hi else f"–{int(hi)}") + " rows"
                 for a, b, lo, hi in zip(P["share_min"], P["share_max"], P["votes_min"], P["votes_max"])]
    P["raa_current"] = [(f"{RAA}{c}", "RAA") if str(c).isdigit() else "" for c in P["current_id"]]
    P["raa_proposed"] = [(f"{RAA}{p}", "RAA") if str(p).isdigit() else "" for p in P["proposed_id"]]
    P["verdict"] = ""
    P["note"] = ""
    P = P.sort_values(["rows", "key"], ascending=[False, True], kind="stable").reset_index(drop=True)
    P = P[["verdict", "note", "rows", "method", "form", "first", "last", "problem",
           "current_id", "current_name", "current_life", "raa_current",
           "proposed_id", "proposed_name", "proposed_life", "raa_proposed", "vote", "key"]]
    R = rec[["key", "src_row", "date", "form", "delegate_id", "proposed_id", "type", "vote_n", "vote_total"]] \
        .rename(columns={"delegate_id": "current_id", "type": "problem"}).sort_values(["key", "src_row"]).reset_index(drop=True)
    inv = x[x["delegate_id"].astype(str).str.startswith(INVALID)]
    I = (inv.groupby(["delegate_id", "form", "source"]).agg(rows=("src_row", "size"), first=("date", "min"),
                                                            last=("date", "max")).reset_index()
         .sort_values(["delegate_id", "rows"], ascending=[True, False]))
    I["note"] = ""
    return P, R, I


def write_sheet(path: Path, tabs: dict[str, pd.DataFrame]) -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in tabs.items():
            df.map(lambda v: v[1] if isinstance(v, tuple) else v).to_excel(xw, sheet_name=name, index=False)
    wb = load_workbook(path)
    for name, df in tabs.items():
        sh = wb[name]
        sh.freeze_panes = "A2" if name != "proposals" else "C2"
        for c in sh[1]:
            c.font = Font(bold=True)
        for j, col in enumerate(df.columns, 1):
            vals = df[col]
            if vals.map(lambda v: isinstance(v, tuple)).any():
                for i, v in enumerate(vals, 2):
                    if isinstance(v, tuple):
                        cell = sh.cell(row=i, column=j)
                        cell.hyperlink, cell.value = v
                        cell.font = Font(color="0563C1", underline="single")
            width = min(60, max(8, int(vals.astype(str).str.len().quantile(0.9)) + 2 if len(vals) else 8, len(col) + 2))
            sh.column_dimensions[sh.cell(row=1, column=j).column_letter].width = width
    sh = wb["proposals"]
    dv = DataValidation(type="list", formula1='"' + ",".join(VERDICTS) + '"', allow_blank=True)
    sh.add_data_validation(dv)
    dv.add(f"A2:A{sh.max_row}")
    for c in sh["A"][1:]:
        c.fill = PatternFill("solid", fgColor="FFF2CC")
    wb.save(path)


def build(a) -> int:
    audit = ROOT / "1705_1795/audit" / a.date
    P, R, I = proposals(audit, a.ws)
    if a.sheet.exists():
        if (a.sheet.parent / f"~${a.sheet.name}").exists():
            sys.exit(f"{a.sheet.name} is open in Excel; close it first")
        old = pd.read_excel(a.sheet, sheet_name="proposals", dtype=str).fillna("")
        keep = old[(old["verdict"] != "") | (old["note"] != "")].set_index("key")[["verdict", "note"]]
        P["verdict"] = P["key"].map(keep["verdict"]).fillna("")
        P["note"] = P["key"].map(keep["note"]).fillna("")
        lost = sorted(set(keep.index) - set(P["key"]))
        bak = a.sheet.with_name(f"{a.sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
        bak.write_bytes(a.sheet.read_bytes())
        print(f"kept {len(keep) - len(lost)} human cells; {len(lost)} whose proposal is gone; backup {bak.name}")
        if lost:
            I = pd.concat([I, pd.DataFrame({"delegate_id": "(gone proposal)", "form": lost, "note": keep.loc[lost, "verdict"] + " " + keep.loc[lost, "note"]})])
    a.sheet.parent.mkdir(parents=True, exist_ok=True)
    write_sheet(a.sheet, {"proposals": P, "rows": R, "invalid_ids": I})
    r = subprocess.run([sys.executable, str(ROOT / "scripts/add_app_links.py"), str(a.sheet)], capture_output=True, text=True)
    print(r.stdout[-500:] or r.stderr[-500:])
    print(f"{a.sheet}: {len(P)} proposals, {len(R)} rows, {len(I)} invalid-id groups")
    return 0


def apply(a) -> int:
    P = pd.read_excel(a.sheet, sheet_name="proposals", dtype=str).fillna("")
    R = pd.read_excel(a.sheet, sheet_name="rows", dtype=str).fillna("")
    v = P["verdict"].str.strip().str.lower()
    acc = P[(v == "accept") | ((v == "") & a.all)]
    tag = dict(zip(P["key"], [SOURCE_TAG if x == "accept" else AUTO_TAG for x in v]))
    rows = R[R["key"].isin(set(acc["key"]))]
    marker = json.loads((a.ws / "correction_keys.json").read_text())
    if marker.get("numbering") != "source_row":
        sys.exit("correction keys are not source rows")
    f = a.ws / "corrections.json"
    cur = json.loads(f.read_text())
    replaced = [k for k in rows["src_row"] if k in cur]
    now = f"{a.date[:4]}-{a.date[4:6]}-{a.date[6:]}T00:00:00"
    new = dict(cur)
    for r in rows.itertuples(index=False):
        k = str(int(r.src_row))
        from_id = cur[k].get("from_id", r.current_id) if isinstance(cur.get(k), dict) else r.current_id
        new[k] = {"to_id": r.proposed_id, "from_id": from_id, "name": None, "updated_at": now, "source": tag[r.key]}
    new = {k: new[k] for k in sorted(new, key=int)}
    print(f"by source {pd.Series([tag[x] for x in acc['key']]).value_counts().to_dict()}")
    print(f"accepted proposals {len(acc)}, rows {len(rows)}, replacing {len(replaced)} existing active entries")
    if not a.write:
        print("dry run: nothing written (use --write)")
        return 0
    bak = a.ws / f"corrections.bak_before_{SOURCE_TAG}_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    bak.write_bytes(f.read_bytes())
    log = ROOT / "1705_1795/corrections" / f"{SOURCE_TAG}_{a.date}.csv"
    rows.assign(replaced_entry=[json.dumps(cur.get(k)) if k in cur else "" for k in rows["src_row"]]).to_csv(log, index=False)
    f.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n")
    print(f"written {len(rows)} entries to {f}; backup {bak.name}; log {log.relative_to(ROOT)}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("build", "apply"):
        s = sub.add_parser(name)
        s.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
        s.add_argument("--ws", type=Path, default=WS)
        s.add_argument("--sheet", type=Path, default=SHEET)
        if name == "apply":
            s.add_argument("--write", action="store_true")
            s.add_argument("--all", action="store_true", help="also proposals without a verdict (source %s)" % AUTO_TAG)
    a = ap.parse_args(argv)
    return build(a) if a.cmd == "build" else apply(a)


if __name__ == "__main__":
    sys.exit(main())
