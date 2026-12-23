# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl", "tabulate"]
# ///
"""Check sheet for the precision of the person links in a 1705–1795 build: a stratified random sample to
mark by hand, and the estimate from the marks (user, 2026-12-22: "build the check sheet for the precision
sample").

Strata: the 12 patterns of ``link_probability_1705_1795.py`` (life ok × name fits × vote agree / disagree /
none), from ``1705_1795/audit/<DATE>/link_probability_rows.parquet``. Sample: 10 rows per stratum, plus 50
more from the largest (it holds about 87% of the rows, so it decides the overall figure), drawn with a
fixed seed (20261222); a stratum smaller than its share gives all its rows.

  build     ``review/precision_sample_1705_1795.xlsx``: per row the day, the written form, the linked
            person (name, life, RAA SG terms, RAA link), the day's whole list (written forms in order, the
            row marked »«) and a Goetgevonden link to the day; verdict right / wrong / unsure, correct_id,
            note. Rebuilding keeps the marks (by src_row; backup first). Refuses while Excel has it open.
  estimate  from the marks: per stratum the share right, and the weighted precision
            P = Σ N_h/N · p_h with a 95% interval (stratified normal approximation, each p_h with the
            Wilson-adjusted (r+2)/(n+4) so that strata with all right or all wrong still count).
            unsure is left out. Writes ``1705_1795/audit/<DATE>/precision_estimate.md``.

Run: ``uv run scripts/precision_sample_1705_1795.py build --date 20261222_recovered``
     ``uv run scripts/precision_sample_1705_1795.py estimate --date 20261222_recovered``
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import subprocess
import sys
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
SHEET = ROOT / "review" / "precision_sample_1705_1795.xlsx"
RAA = "http://127.0.0.1:5173/personen/"
SEED = 20261222
PER_STRATUM, EXTRA_LARGEST = 10, 50
VERDICTS = ["right", "wrong", "unsure"]
HUMAN = ["verdict", "correct_id", "note"]


def stratum(r) -> str:
    return f"life {'ok' if r.life_ok else 'no'} | name {'fits' if r.name_ok else 'no'} | vote {r.vote}"


def draw(x: pd.DataFrame) -> pd.DataFrame:
    """The stratified sample (deterministic)."""
    x = x.assign(stratum=[stratum(r) for r in x.itertuples(index=False)])
    sizes = x["stratum"].value_counts()
    largest = sizes.index[0]
    parts = []
    for s in sorted(sizes.index):
        g = x[x["stratum"] == s].sort_values("src_row")
        n = PER_STRATUM + (EXTRA_LARGEST if s == largest else 0)
        parts.append(g.sample(n=min(n, len(g)), random_state=SEED) if len(g) > n else g)
    out = pd.concat(parts)
    out["N_stratum"] = out["stratum"].map(sizes)
    return out.sort_values(["stratum", "src_row"]).reset_index(drop=True)


def build(a) -> int:
    audit = ROOT / "1705_1795/audit" / a.date
    if (a.sheet.parent / f"~${a.sheet.name}").exists():
        sys.exit(f"{a.sheet.name} is open in Excel; close it first")
    x = pd.read_parquet(audit / "link_probability_rows.parquet")
    s = draw(x)
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{a.date}.parquet",
                        columns=["src_row", "j", "m", "d", "offset", "lowerpattern", "delegate_id", "fullname",
                                 "geboortejaar", "overlijdensjaar", "provincie"])
    b["date"] = [f"{j:04d}-{m:02d}-{d:02d}" for j, m, d in zip(b["j"], b["m"], b["d"])]
    s = s.drop(columns=[c for c in ("j",) if c in s.columns]).merge(
        b[["src_row", "date", "offset", "lowerpattern", "fullname", "geboortejaar", "overlijdensjaar", "provincie"]],
        on="src_row", how="left")
    days = b[b["date"].isin(set(s["date"]))].sort_values(["date", "offset"])
    lists = {d: list(zip(g["src_row"], g["lowerpattern"].fillna(""))) for d, g in days.groupby("date")}
    from add_raa_evidence import Raa
    raa = Raa()

    def sg(pid):
        return raa.sg_terms_text(raa.pid(pid)) if str(pid).isdigit() else ""

    S = pd.DataFrame({
        "verdict": "", "correct_id": "", "note": "",
        "date": s["date"], "written": s["lowerpattern"], "person_id": s["delegate_id"], "person": s["fullname"],
        "life": [f"{'' if pd.isna(b_) else int(b_)}–{'' if pd.isna(d_) else int(d_)}"
                 for b_, d_ in zip(s["geboortejaar"], s["overlijdensjaar"])],
        "province": s["provincie"], "raa_sg_terms": [sg(p) for p in s["delegate_id"]],
        "raa": [(f"{RAA}{p}", "RAA") if str(p).isdigit() else "" for p in s["delegate_id"]],
        "day_list": [" · ".join(f"»{w}«" if r == row else w for r, w in lists.get(d, []))
                     for d, row in zip(s["date"], s["src_row"])],
        "stratum": s["stratum"], "N_stratum": s["N_stratum"], "p_model": s["p_right"].round(3),
        "src_row": s["src_row"]})
    if a.sheet.exists():
        old = pd.read_excel(a.sheet, sheet_name="sample", dtype=str).fillna("")
        keep = old[(old[HUMAN] != "").any(axis=1)].set_index("src_row")[HUMAN]
        for h in HUMAN:
            S[h] = S["src_row"].astype(str).map(keep[h]).fillna("")
        bak = a.sheet.with_name(f"{a.sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
        bak.write_bytes(a.sheet.read_bytes())
        print(f"kept {len(keep)} marked rows; backup {bak.name}")
    a.sheet.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(a.sheet, engine="openpyxl") as xw:
        S.map(lambda v: v[1] if isinstance(v, tuple) else v).to_excel(xw, sheet_name="sample", index=False)
        pd.DataFrame({"stratum": x.assign(st=[stratum(r) for r in x.itertuples(index=False)])["st"]}) \
            .value_counts().rename("N").reset_index().to_excel(xw, sheet_name="strata", index=False)
    wb = load_workbook(a.sheet)
    sh = wb["sample"]
    sh.freeze_panes = "D2"
    for c in sh[1]:
        c.font = Font(bold=True)
    head = list(S.columns)
    for i, v in enumerate(S["raa"], 2):
        if isinstance(v, tuple):
            cell = sh.cell(row=i, column=head.index("raa") + 1)
            cell.hyperlink, cell.value = v
            cell.font = Font(color="0563C1", underline="single")
    widths = {"verdict": 9, "correct_id": 11, "note": 24, "date": 11, "written": 22, "person": 30, "life": 10,
              "province": 11, "raa_sg_terms": 30, "raa": 6, "day_list": 90, "stratum": 34}
    for j, col in enumerate(head, 1):
        sh.column_dimensions[sh.cell(row=1, column=j).column_letter].width = widths.get(col, 10)
    dv = DataValidation(type="list", formula1='"' + ",".join(VERDICTS) + '"', allow_blank=True)
    sh.add_data_validation(dv)
    dv.add(f"A2:A{sh.max_row}")
    for col in "ABC":
        for c in sh[col][1:]:
            c.fill = PatternFill("solid", fgColor="FFF2CC")
    wb.save(a.sheet)
    r = subprocess.run([sys.executable, str(ROOT / "scripts/add_app_links.py"), str(a.sheet)], capture_output=True, text=True)
    print(r.stdout[-300:] or r.stderr[-300:])
    print(f"{a.sheet}: {len(S)} rows in {S['stratum'].nunique()} strata "
          f"({S['stratum'].value_counts().to_dict()})")
    return 0


def stratified(marks: pd.DataFrame, N_total: int) -> dict:
    """marks: stratum, N_stratum, right (bool). Weighted precision and 95% interval."""
    rows, P, V = [], 0.0, 0.0
    for s, g in marks.groupby("stratum"):
        n, r, N = len(g), int(g["right"].sum()), int(g["N_stratum"].iloc[0])
        p = (r + 2) / (n + 4)
        w = N / N_total
        P += w * p
        V += w * w * p * (1 - p) / (n + 4)
        rows.append({"stratum": s, "N": N, "checked": n, "right": r, "share right": round(r / n, 3) if n else None})
    half = 1.96 * math.sqrt(V)
    return {"P": P, "lo": max(0.0, P - half), "hi": min(1.0, P + half), "table": pd.DataFrame(rows)}


def estimate(a) -> int:
    audit = ROOT / "1705_1795/audit" / a.date
    S = pd.read_excel(a.sheet, sheet_name="sample", dtype=str).fillna("")
    S["N_stratum"] = S["N_stratum"].astype(int)
    m = S[S["verdict"].isin(["right", "wrong"])].assign(right=lambda d: d["verdict"] == "right")
    if m.empty:
        sys.exit("no rows marked right or wrong yet")
    N_total = int(pd.read_excel(a.sheet, sheet_name="strata")["N"].sum())
    e = stratified(m, N_total)
    unmarked = S["stratum"][~S["verdict"].isin(VERDICTS)].value_counts()
    md = [f"# Link precision, build {a.date}: hand-checked stratified sample", "",
          f"Marked {len(m)} rows right or wrong ({int((S['verdict'] == 'unsure').sum())} unsure, left out; "
          f"{int((~S['verdict'].isin(VERDICTS)).sum())} not marked yet).", "",
          f"**Precision {e['P']:.3f}** (95% interval {e['lo']:.3f}–{e['hi']:.3f}), weighted by stratum size over "
          f"{N_total:,} linked rows.", "", e["table"].to_markdown(index=False), ""]
    if len(unmarked):
        md += ["Strata with rows still unmarked: " + ", ".join(f"{k} ({v})" for k, v in unmarked.items()), ""]
    (audit / "precision_estimate.md").write_text("\n".join(md))
    print("\n".join(md))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("build", "estimate"):
        s = sub.add_parser(name)
        s.add_argument("--date", required=True)
        s.add_argument("--sheet", type=Path, default=SHEET)
    a = ap.parse_args(argv)
    return build(a) if a.cmd == "build" else estimate(a)


if __name__ == "__main__":
    sys.exit(main())
