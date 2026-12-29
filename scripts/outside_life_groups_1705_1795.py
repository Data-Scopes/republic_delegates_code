# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl"]
# ///
"""Review sheet for the attendance rows of release 1.1.0 that fall outside the linked man's life (2026-12-29).

The release's life check (alive and 18+ by year, life years as published) leaves 992 rows; 673 are president rows
from the president steps, the rest attendance rows (user 2026-12-29: "fix them first", before 1.1.0 is published).
This sheet takes the attendance rows of the bake (``class`` delegate) whose G number's published life excludes
their year, groups them by man × written form × period (years at most 2 apart), and per group lists the
candidates as ``unsure_groups_1705_1795.py`` does: RAA men whose name or lordship fits the form, alive and 18+ in
the group's years, with their share of days in an SG term / a GR Holland term, admissions naming their surname,
days on which they already stand elsewhere in the list, and how often the form is theirs elsewhere.

``decision`` (first line of a block): a candidate id, ``keep`` (the man is right, his published life is wrong),
``not_a_name``, or ``unsure``.

    uv run scripts/outside_life_groups_1705_1795.py [--release-dir …] [--bake …]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
import add_raa_evidence as E  # noqa: E402
import build_release_1705_1795_rc6 as BR  # noqa: E402

TODAY = dt.date.today()


def num(v):
    if isinstance(v, (int, float)) and not pd.isna(v):
        return int(v)
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release-dir", type=Path, default=ROOT / "release/release_20261229_1705_1795")
    ap.add_argument("--bake", type=Path, default=ROOT / "1705_1795/consolidated/attendance_long_1705_1795_20261229.parquet")
    ap.add_argument("--out", type=Path, default=ROOT / f"review/outside_life_groups_1705_1795_{TODAY:%Y%m%d}.xlsx")
    a = ap.parse_args()
    if a.out.exists():
        raise SystemExit(f"{a.out} exists: not overwritten")

    rel = a.release_dir
    D = json.load(open(next(rel.glob("delegates_1705_1795_*.json"))))
    dl = {x["id"]: x for x in D}
    r2g = {str(x["RAA_nr"]): x["id"] for x in D}
    c2g = {str(x["cons_id_str"]): x["g_id"] for x in json.load(open(rel / "g_number_assignment.json"))}
    alias = BR.frisian_aliases()

    B = pd.read_parquet(a.bake, columns=["src_row", "j", "m", "d", "offset", "delegate_id", "lowerpattern", "class"])
    B["id"] = B.delegate_id.astype(str)
    B["form"] = B.lowerpattern.astype(str)
    B["date"] = pd.to_datetime(dict(year=B.j, month=B.m, day=B.d))
    B = B.sort_values(["date", "offset"]).reset_index(drop=True)
    B["cons"] = B.id.map(lambda c: alias.get(c, c))
    B["g"] = B.cons.map(r2g).fillna(B.cons.map(c2g))
    B["by"] = B.g.map(lambda g: num(dl.get(g, {}).get("birth_year")))
    B["dy"] = B.g.map(lambda g: num(dl.get(g, {}).get("death_year")))
    out_life = ((B.by.notna() & (B.j < B.by + 18)) | (B.dy.notna() & (B.j > B.dy))) & B["class"].astype(str).eq("delegate")
    O = B[out_life].copy()
    ids_on_day = B.groupby("date").id.agg(set)
    form_ids = B.groupby(["form", "id"]).size()

    # groups: man × form × period (years at most 2 apart)
    groups = []
    for (cons, form), s in O.groupby(["cons", "form"]):
        s = s.sort_values("date")
        cur, last = [], None
        for x in s.itertuples():
            if last is not None and x.j - last > 2:
                groups.append((cons, form, cur)); cur = []
            cur.append(x); last = x.j
        groups.append((cons, form, cur))

    raa = E.Raa()
    raa.build_index()
    life = {int(i): (num(pd.to_numeric(r.geboortejaar, errors="coerce")), num(pd.to_numeric(r.overlijdensjaar, errors="coerce")))
            for i, r in raa.p.iterrows()}

    def terms_of(inst_ids, delegates_only):
        x = raa.a[raa.a.instelling_id.isin(inst_ids)].copy()
        if delegates_only:
            x = x[x.functie_id.map(raa.func).map(E.is_sg_delegate_function)]
        x["b"] = pd.to_numeric(x.beginjaar, errors="coerce")
        x["e"] = pd.to_numeric(x.eindjaar, errors="coerce").fillna(x.b)
        x = x.dropna(subset=["b"])
        t = defaultdict(list)
        for pid, b, e in zip(x.pid, x.b, x.e):
            t[int(pid)].append((int(b), int(e)))
        return t
    sg_terms = terms_of(raa.sg_ids, True)
    gr_ids = set(raa.inst[raa.inst.astype(str).str.startswith("Gecommitteerde Raden van Holland")].index)
    gr_terms = terms_of(gr_ids, False)

    adm = pd.read_parquet(local_path("formulation_output") / "aanstelling_selected.parquet")
    adm["date"] = pd.to_datetime(adm["date"], errors="coerce")
    adm = adm[adm.admitted_names.fillna("") != ""]

    def surname(pid):
        r = raa.person(pid)
        return "" if r is None else str(r["geslachtsnaam"] or "")

    blocks, rows_out = [], []
    for cons, form, xs in sorted(groups, key=lambda g: -len(g[2])):
        days = [x.date for x in xs]
        y0, y1 = min(d.year for d in days), max(d.year for d in days)
        g = xs[0].g
        p = dl.get(g, {})
        by, dy = num(p.get("birth_year")), num(p.get("death_year"))
        why = "dead" if dy is not None and y0 > dy else "under 18"
        cur = int(cons) if cons.isdigit() else None
        cands = set(raa.by_name(form))
        for tm, gap in ((sg_terms, 3), (gr_terms, 0)):
            for c, ts in tm.items():
                if any(b - gap <= y1 and e + gap >= y0 for b, e in ts):
                    if raa.name_fits(c, form) or raa.name_fits_rules(c, form) >= E.RULE_FIT:
                        cands.add(c)
        cands.discard(cur)
        lines = []
        for c in cands:
            b, d = life.get(c, (None, None))
            if (d is not None and d < y0) or (b is not None and b > y1 - 18):
                continue
            alive = sum(1 for x in days if raa.alive(c, x)) / len(days)
            sg = sum(1 for x in days if raa.in_sg(c, x)) / len(days)
            gr = sum(1 for x in days if any(bb <= x.year <= ee for bb, ee in gr_terms.get(c, []))) / len(days)
            elsewhere = sum(1 for x in days if str(c) in ids_on_day.get(x, set()))
            same_form = int(form_ids.get((form, str(c)), 0))
            am = adm[(adm.date >= pd.Timestamp(y0 - 6, 1, 1)) & (adm.date <= pd.Timestamp(y1, 12, 31))]
            sw = {E.fold(w) for w in re.split(r"[\s\-]+", surname(c)) if E.fold(w)}

            def names_him(cell):
                return any(sw <= {E.fold(w) for w in re.split(r"[\s\-,.]+", n)} for n in str(cell).split(" | "))
            hits = am[am.admitted_names.map(names_him)] if sw else am.iloc[0:0]
            lines.append({"candidate": c, "name": raa.label(c), "sg_terms": raa.sg_terms_text(c),
                          "fit": round(raa.name_fits_rules(c, form), 2), "alive_share": round(alive, 2),
                          "in_sg_share": round(sg, 2), "gr_holland_share": round(gr, 2),
                          "days_elsewhere_in_list": elsewhere, "same_form_rows_elsewhere": same_form,
                          "admissions": "; ".join(f"{t:%Y-%m-%d}: {n}" for t, n in
                                                  zip(hits.date, hits.admitted_names))[:300]})
        lines.sort(key=lambda r: (r["days_elsewhere_in_list"] > 0, -(r["in_sg_share"] + r["gr_holland_share"]),
                                  -r["fit"], -r["same_form_rows_elsewhere"]))
        key = f"{g}|{form}|{y0}"
        blocks.append({"key": key, "rows": len(xs), "years": f"{y0}" if y0 == y1 else f"{y0}–{y1}", "form": form,
                       "linked": f"{g} {cons} {p.get('delegate_name')} {p.get('birth_year')}-{p.get('death_year')}",
                       "why_not": why, "lines": lines})
        for x in xs:
            day = B[B.date == x.date]
            i = list(day.src_row).index(x.src_row)
            rows_out.append({"key": key, "date": x.date.date().isoformat(), "src_row": int(x.src_row),
                             "written": x.form, "linked_id": x.id,
                             "before": " | ".join(day.form.iloc[max(0, i - 3):i]),
                             "after": " | ".join(day.form.iloc[i + 1:i + 4])})

    head = ["key", "decision", "reason", "rows", "years", "form", "linked", "why_not",
            "candidate", "name", "sg_terms", "fit", "alive_share", "in_sg_share", "gr_holland_share",
            "days_elsewhere_in_list", "same_form_rows_elsewhere", "admissions"]
    out = []
    for bl in blocks:
        first = {"key": bl["key"], "decision": "", "reason": "", "rows": bl["rows"], "years": bl["years"],
                 "form": bl["form"], "linked": bl["linked"], "why_not": bl["why_not"]}
        if not bl["lines"]:
            out.append(first | {"candidate": "", "name": "(no candidate)"})
        for n, ln in enumerate(bl["lines"]):
            out.append((first if n == 0 else {"key": bl["key"]}) | ln)
    with pd.ExcelWriter(a.out, engine="openpyxl") as w:
        pd.DataFrame(out, columns=head).to_excel(w, sheet_name="groups", index=False)
        pd.DataFrame(rows_out).to_excel(w, sheet_name="rows", index=False)
        pd.DataFrame({"info": [
            f"built {TODAY:%Y-%m-%d} by scripts/outside_life_groups_1705_1795.py from {rel.name} and {a.bake.name}",
            "attendance rows (class delegate) outside the published life of their G number; president rows apart",
            "decision (first line of a block): a candidate id, keep (the man is right, his life data are wrong), "
            "not_a_name, or unsure",
            "days_elsewhere_in_list > 0: the candidate already stands elsewhere on those days"]}
        ).to_excel(w, sheet_name="info", index=False)
    wb = load_workbook(a.out)
    ws = wb["groups"]
    dv = DataValidation(type="list", formula1='"keep,not_a_name,unsure"', allow_blank=True, showErrorMessage=False)
    ws.add_data_validation(dv)
    fill = PatternFill("solid", fgColor="FFF2CC")
    for r in range(2, ws.max_row + 1):
        if ws.cell(r, 4).value is not None:
            dv.add(ws.cell(r, 2))
            for c in range(1, 9):
                ws.cell(r, c).font = Font(bold=True)
            ws.cell(r, 2).fill = fill
            ws.cell(r, 3).fill = fill
    ws.freeze_panes = "B2"
    wb.save(a.out)
    print(f"{len(blocks)} groups, {sum(b['rows'] for b in blocks)} rows -> {a.out}")
    for bl in blocks:
        top = bl["lines"][0] if bl["lines"] else None
        print(f"  {bl['rows']:3} {bl['years']:10} {bl['form'][:26]:26} | {bl['linked'][:58]:58} | {bl['why_not']:8} | "
              + (f"{top['candidate']} {top['name'][:32]} fit {top['fit']} sg {top['in_sg_share']} gr "
                 f"{top['gr_holland_share']} else {top['days_elsewhere_in_list']} sf {top['same_form_rows_elsewhere']}"
                 + (f" (+{len(bl['lines']) - 1})" if len(bl["lines"]) > 1 else "") if top else "no candidate"))


if __name__ == "__main__":
    main()
