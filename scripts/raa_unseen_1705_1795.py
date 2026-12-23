# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl", "tabulate"]
# ///
"""RAA deputies of the States General (1705–1795) whom the attendance lists never show: why? For the data
report and a check sheet (user, 2026-12-22: low precision of the RAA coverage = "RAA deputies we never see
attending … worth a separate check").

RAA side as in ``raa_coverage_1705_1795.py`` (``deputy_terms``: gedeputeerde, ordinaris or extraordinaris;
not the staff). "Seen" = linked on at least one attendance row without a life problem. Each unseen deputy
gets one class:

  problem_rows_only   linked to him, but only on rows with a life problem (dead / under 18 / outside the
                      hypothetical life): his RAA life data or those links need a look
  name_linked_other   his surname or heerlijkheid is in the written forms during his term (≥0.85, particles
                      left out, as ``Raa.by_name``), but those rows are linked to other persons: a likely link
                      mistake (or a namesake)
  name_absent         no written form during his term fits his name: the RAA term may be wrong, he may not
                      have sat, or the parser missed him
Per deputy also ``problem_rows_he_fits``: rows in his term with his name whose linked person has a life
problem (under 18, dead, outside the hypothetical life) while he is alive and adult then: the likeliest
fixes, especially for the under-18 rows (user, 2026-12-22); the report counts the problem rows that one or
more unseen deputies could explain. Plus flags: extraordinaris_only (all his terms in the period as extraordinaris: such deputies sat now and
then), dead_or_young_in_term (the RAA life says he cannot have sat in part of the term).

Writes ``1705_1795/audit/<DATE>/raa_unseen.md`` (counts per province and class) and
``review/raa_unseen_1705_1795.xlsx`` (one line per deputy: verdict, note, terms, the forms seen in his term
and whom they are linked to, RAA link, Goetgevonden link to the first day of the term with such a form).
Keeps verdict and note by RAA id when rebuilt (backup); refuses while Excel has the file open.

Run: ``uv run scripts/raa_unseen_1705_1795.py --date 20261222_recovered``
"""
from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
from collections import Counter, defaultdict
from difflib import get_close_matches
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
SHEET = ROOT / "review" / "raa_unseen_1705_1795.xlsx"
RAA = "http://127.0.0.1:5173/personen/"
Y0, Y1 = 1705, 1795
PROBLEMS = {"dead", "under_18", "hyp_outside"}
VERDICTS = ["link mistake", "RAA term wrong", "did not sit", "parser missed", "namesake", "unsure"]


def classify(seen_any: bool, name_rows: int) -> str:
    if seen_any:
        return "problem_rows_only"
    return "name_linked_other" if name_rows else "name_absent"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True)
    ap.add_argument("--sheet", type=Path, default=SHEET)
    a = ap.parse_args(argv)
    if (a.sheet.parent / f"~${a.sheet.name}").exists():
        sys.exit(f"{a.sheet.name} is open in Excel; close it first")
    audit = ROOT / "1705_1795/audit" / a.date
    from add_raa_evidence import Raa, words
    from raa_coverage_1705_1795 import deputy_terms
    raa = Raa()
    x = pd.read_parquet(audit / "remaining_problems_rows.parquet", columns=["src_row", "j", "form", "delegate_id", "type"])
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{a.date}.parquet",
                        columns=["src_row", "m", "d", "fullname"])
    x = x.merge(b, on="src_row", how="left")
    x["delegate_id"] = x["delegate_id"].astype(str)
    x["pid"] = [str(raa.pid(p)) if p.isdigit() else p for p in x["delegate_id"]]
    good = set(x.loc[~x["type"].isin(PROBLEMS), "pid"])
    anyl = set(x["pid"])
    name_of = x.drop_duplicates("pid").set_index("pid")["fullname"]

    terms = deputy_terms(raa)
    dep = {}
    for pid, ts in terms.items():
        ts = [t for t in ts if t[1].year >= Y0 and t[0].year <= Y1]
        if ts and str(pid) not in good:
            dep[pid] = ts

    # written forms per year, and which of the unseen deputies' name keys they fit
    keys = defaultdict(set)
    for pid in dep:
        for k in raa.keys(pid):
            if len(k) >= 4:
                keys[k].add(pid)
    klist = sorted(keys)
    form_hits: dict[str, set] = {}
    for f in x["form"].dropna().unique():
        ws = [w for w in words(f) if len(w) >= 4]
        ws += ["".join(words(f))] if len(ws) > 1 else []
        hit = set()
        for w in ws:
            for k in get_close_matches(w, klist, n=5, cutoff=0.85):
                hit |= keys[k]
        if hit:
            form_hits[f] = hit
    x["date"] = [f"{j:04d}-{m:02d}-{d:02d}" for j, m, d in zip(x["j"], x["m"], x["d"])]
    hx = x[x["form"].isin(form_hits)]
    by_pid = defaultdict(list)
    for r in hx.itertuples(index=False):
        for pid in form_hits[r.form]:
            by_pid[pid].append(r)

    rows = []
    fixable: dict[int, set] = defaultdict(set)    # src_row -> unseen deputies who could be the man on it
    for pid, ts in sorted(dep.items()):
        yrs = set()
        for b0, e, _, _ in ts:
            yrs |= set(range(max(Y0, b0.year), min(Y1, e.year) + 1))
        inn = [r for r in by_pid.get(pid, []) if r.j in yrs and r.pid != str(pid)]
        to = Counter((r.pid, name_of.get(r.pid, "")) for r in inn)
        fit = [r for r in inn if r.type in PROBLEMS and raa.alive(pid, pd.Timestamp(r.j, 6, 30)) is not False]
        for r in fit:
            fixable[r.src_row].add(pid)
        by_type = Counter(r.type for r in fit)
        forms = Counter(r.form for r in inn)
        life = raa.life(pid)
        bad_years = sorted(y for y in yrs if raa.alive(pid, pd.Timestamp(y, 6, 30)) is False)
        provs = sorted({t[2] for t in ts if t[2]})
        rows.append({
            "verdict": "", "note": "",
            "class": classify(str(pid) in anyl, len(inn)),
            "raa_id": pid, "name": raa.label(pid),
            "province": ", ".join(provs) or "?",
            "terms": "; ".join(f"{t[0].year}-{t[1].year}{' extra' if t[3] else ''}" for t in ts),
            "extraordinaris_only": all(t[3] for t in ts),
            "dead_or_young_in_term": f"{bad_years[0]}–{bad_years[-1]}" if bad_years else "",
            "years_in_term": len(yrs),
            "rows_with_his_name": len(inn),
            "problem_rows_he_fits": len(fit),
            "of_which_under_18": by_type.get("under_18", 0),
            "of_which_dead": by_type.get("dead", 0),
            "forms": "; ".join(f"{f} ({n})" for f, n in forms.most_common(4)),
            "linked_to": "; ".join(f"{p} {nm if isinstance(nm, str) else ''} ({n})" for (p, nm), n in to.most_common(4)),
            "raa": (f"{RAA}{pid}", "RAA"),
            "date": min((r.date for r in inn), default=f"{min(yrs)}-01-01"),
        })
    U = pd.DataFrame(rows)
    order = {"name_linked_other": 0, "problem_rows_only": 1, "name_absent": 2}
    U = U.sort_values(["problem_rows_he_fits", "class", "rows_with_his_name"],
                      key=lambda s: s.map(order) if s.name == "class" else s, ascending=[False, True, False]).reset_index(drop=True)
    ptype = x.set_index("src_row")["type"]
    fx = pd.DataFrame({"src_row": list(fixable), "n_deputies": [len(v) for v in fixable.values()]})
    fx["type"] = fx["src_row"].map(ptype)
    n_prob = x["type"].isin(PROBLEMS).groupby(x["type"]).sum()
    F = pd.DataFrame({t_: {"problem rows": int((x["type"] == t_).sum()),
                           "an unseen deputy fits": int((fx["type"] == t_).sum()),
                           "exactly one fits": int(((fx["type"] == t_) & (fx["n_deputies"] == 1)).sum())}
                      for t_ in ("under_18", "dead", "hyp_outside")}).T

    # data report
    C = pd.crosstab(U["province"], U["class"], margins=True, margins_name="all")
    E = pd.crosstab(U["province"], U["extraordinaris_only"].map({True: "extraordinaris only", False: "ordinary terms"}),
                    margins=True, margins_name="all")
    total_dep = len([p for p, ts in terms.items() if any(t[1].year >= Y0 and t[0].year <= Y1 for t in ts)])
    md = [f"# RAA deputies never seen attending, build {a.date}", "",
          f"RAA SG deputies with a term in 1705–1795: {total_dep:,}; not seen on any attendance row without a life "
          f"problem: **{len(U):,}**.", "",
          "Classes: `name_linked_other` = his name is in the lists during his term but linked to others (likely "
          "link mistakes, or namesakes); `problem_rows_only` = linked to him only on rows with a life problem; "
          "`name_absent` = no form during his term fits his name (RAA term wrong, did not sit, or parser missed).",
          "", "## Per province and class", "", C.to_markdown(), "",
          "## Ordinary or extraordinaris", "", E.to_markdown(), "",
          f"Rows in the lists with the name of an unseen deputy, linked to someone else: "
          f"{int(U['rows_with_his_name'].sum()):,} (common names count for several deputies).", "",
          "## Problem rows an unseen deputy could explain", "",
          "Rows with a life problem (the linked person is under 18, dead or outside his hypothetical life), in the "
          "term of an unseen RAA deputy whose name fits the form and who is alive and adult that year: often the "
          "father, or another member of the family, of the man linked now.", "", F.to_markdown(), "",
          f"Deputies concerned: {int((U['problem_rows_he_fits'] > 0).sum())}; the check sheet lists them first.", ""]
    (audit / "raa_unseen.md").write_text("\n".join(md))

    # check sheet
    if a.sheet.exists():
        old = pd.read_excel(a.sheet, sheet_name="unseen", dtype=str).fillna("")
        keep = old[(old[["verdict", "note"]] != "").any(axis=1)].set_index("raa_id")[["verdict", "note"]]
        for h in ("verdict", "note"):
            U[h] = U["raa_id"].astype(str).map(keep[h]).fillna("")
        bak = a.sheet.with_name(f"{a.sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
        bak.write_bytes(a.sheet.read_bytes())
    a.sheet.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(a.sheet, engine="openpyxl") as xw:
        U.map(lambda v: v[1] if isinstance(v, tuple) else v).to_excel(xw, sheet_name="unseen", index=False)
        C.to_excel(xw, sheet_name="per_province")
    wb = load_workbook(a.sheet)
    sh = wb["unseen"]
    sh.freeze_panes = "F2"
    for c in sh[1]:
        c.font = Font(bold=True)
    head = list(U.columns)
    for i, v in enumerate(U["raa"], 2):
        cell = sh.cell(row=i, column=head.index("raa") + 1)
        cell.hyperlink, cell.value = v
        cell.font = Font(color="0563C1", underline="single")
    widths = {"verdict": 14, "note": 24, "class": 18, "name": 36, "terms": 26, "forms": 34, "linked_to": 50}
    for j, col in enumerate(head, 1):
        sh.column_dimensions[sh.cell(row=1, column=j).column_letter].width = widths.get(col, 11)
    dv = DataValidation(type="list", formula1='"' + ",".join(VERDICTS) + '"', allow_blank=True)
    sh.add_data_validation(dv)
    dv.add(f"A2:A{max(2, sh.max_row)}")
    for col in "AB":
        for c in sh[col][1:]:
            c.fill = PatternFill("solid", fgColor="FFF2CC")
    wb.save(a.sheet)
    r = subprocess.run([sys.executable, str(ROOT / "scripts/add_app_links.py"), str(a.sheet)], capture_output=True, text=True)
    print(r.stdout[-200:] or r.stderr[-200:])
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
