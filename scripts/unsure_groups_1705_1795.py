# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl"]
# ///
"""A second look at the groups the editor marked "unsure" in the review of impossible links (2026-12-22/23).

14 groups, 483 rows (``review/review_rest_1705_1795.xlsx``, sheet groups, verdict ``unsure``): their rows stay
as built and every one still falls outside the linked man's life (check of 2026-12-29). User 2026-12-29: "build
the review sheet for the 14 groups", "give it a date".

Per group: the linked man and why he cannot be right; the candidates now possible: RAA men whose name or
lordship fits the form (``Raa.name_fits`` or the spelling-rule likeness ≥ ``RULE_FIT``), alive and 18+ in the
group's years, found by name and among the holders of an SG term (±3 years) or a term as gecommitteerde raad
of Holland. Per candidate: share of the group's days in his SG term / GR Holland term, alive share, admissions
naming his surname (``aanstelling_selected.parquet``, the 6 years before), days on which he already stands
elsewhere in the day's list (then the row is not his), and how often the same form is his elsewhere.

Sheet ``groups``: one block per group, the first line carries ``decision`` (a candidate id, ``keep``, or
``unsure``) and ``reason``. Sheet ``rows``: each row with its neighbours in the day's list (province order).

    uv run scripts/unsure_groups_1705_1795.py [--bake …attendance_long_1705_1795_20261229.parquet]
"""
from __future__ import annotations

import argparse
import re
import datetime as dt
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

TODAY = dt.date.today()


def num(v):
    v = pd.to_numeric(v, errors="coerce")
    return None if pd.isna(v) else int(v)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bake", type=Path, default=ROOT / "1705_1795/consolidated/attendance_long_1705_1795_20261229.parquet")
    ap.add_argument("--review", type=Path, default=ROOT / "review/review_rest_1705_1795.xlsx")
    ap.add_argument("--out", type=Path, default=ROOT / f"review/unsure_groups_1705_1795_{TODAY:%Y%m%d}.xlsx")
    a = ap.parse_args()
    if a.out.exists():
        raise SystemExit(f"{a.out} exists: not overwritten")

    g = pd.read_excel(a.review, sheet_name="groups")
    R = pd.read_excel(a.review, sheet_name="rows")
    G = g[g.verdict.eq("unsure")].copy()
    rows = R[R.key.isin(G.key)].copy()
    rows["k"] = rows.src_row.astype(int)

    B = pd.read_parquet(a.bake, columns=["src_row", "j", "m", "d", "offset", "delegate_id", "lowerpattern"])
    B["id"] = B.delegate_id.astype(str)
    B["form"] = B.lowerpattern.astype(str)
    B["date"] = pd.to_datetime(dict(year=B.j, month=B.m, day=B.d))
    B = B.sort_values(["date", "offset"])
    by_src = B.drop_duplicates("src_row").set_index("src_row")
    ids_on_day = B.groupby("date").id.agg(set)

    raa = E.Raa()
    raa.build_index()
    life = {int(i): (num(r.geboortejaar), num(r.overlijdensjaar)) for i, r in raa.p.iterrows()}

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
    dcol = next(c for c in adm.columns if c.lower() in ("date", "datum", "resolution_date"))
    adm["date"] = pd.to_datetime(adm[dcol], errors="coerce")
    adm = adm[adm.admitted_names.fillna("") != ""]

    def surname(pid):
        r = raa.person(pid)
        return "" if r is None else str(r["geslachtsnaam"] or "")

    form_ids = B.groupby(["form", "id"]).size()

    blocks, rows_out = [], []
    for grp in G.sort_values("rows", ascending=False).itertuples():
        rs = rows[rows.key == grp.key]
        days = [by_src.loc[k, "date"] for k in rs.k if k in by_src.index]
        y0, y1 = min(d.year for d in days), max(d.year for d in days)
        cur = num(grp.current_id)
        cb, cd = life.get(cur, (None, None)) if cur else (None, None)
        why = ("dead" if cd and y0 > cd else "under 18" if cb and y1 - cb < 18 else "outside his life")
        forms = sorted(set(by_src.loc[[k for k in rs.k if k in by_src.index], "form"]))
        # candidates: by name, and among SG / GR term holders of those years
        cands = set()
        for f in forms:
            cands |= set(raa.by_name(f))
            for tm, gap in ((sg_terms, 3), (gr_terms, 0)):
                for c, ts in tm.items():
                    if any(b - gap <= y1 and e + gap >= y0 for b, e in ts):
                        if raa.name_fits(c, f) or raa.name_fits_rules(c, f) >= E.RULE_FIT:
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
            same_form = int(sum(form_ids.get((f, str(c)), 0) for f in forms))
            am = adm[(adm.date >= pd.Timestamp(y0 - 6, 1, 1)) & (adm.date <= pd.Timestamp(y1, 12, 31))]
            sw = {E.fold(w) for w in re.split(r"[\s\-]+", surname(c)) if E.fold(w)}
            def names_him(cell):   # every word of his surname is a word of one admitted name
                return any(sw <= {E.fold(w) for w in re.split(r"[\s\-,.]+", n)} for n in str(cell).split(" | "))
            adm_hits = am[am.admitted_names.map(names_him)] if sw else am.iloc[0:0]
            fit = max(raa.name_fits_rules(c, f) for f in forms)
            lines.append({"candidate": c, "name": raa.label(c), "sg_terms": raa.sg_terms_text(c),
                          "fit": round(fit, 2), "alive_share": round(alive, 2), "in_sg_share": round(sg, 2),
                          "gr_holland_share": round(gr, 2), "days_elsewhere_in_list": elsewhere,
                          "same_form_rows_elsewhere": same_form,
                          "admissions": "; ".join(f"{t:%Y-%m-%d}: {n}" for t, n in
                                                  zip(adm_hits.date, adm_hits.admitted_names))[:300]})
        lines.sort(key=lambda r: (r["days_elsewhere_in_list"] > 0, -(r["in_sg_share"] + r["gr_holland_share"]),
                                  -r["fit"], -r["same_form_rows_elsewhere"]))
        blocks.append({"group": grp.form, "rows": int(grp.rows), "years": f"{y0}" if y0 == y1 else f"{y0}–{y1}",
                       "forms": ", ".join(forms), "linked": f"{cur} {raa.label(cur) if cur else grp.current_name}",
                       "why_not": why, "earlier_note": grp.note, "lines": lines})
        for k in rs.k:
            if k not in by_src.index:
                continue
            x = by_src.loc[k]
            day = B[B.date == x.date]
            i = list(day.src_row).index(k)
            rows_out.append({"group": grp.form, "date": x.date.date().isoformat(), "src_row": int(k),
                             "written": x.form, "linked_id": x.id,
                             "before": " | ".join(day.form.iloc[max(0, i - 3):i]),
                             "after": " | ".join(day.form.iloc[i + 1:i + 4])})

    # write
    head = ["group", "decision", "reason", "rows", "years", "forms", "linked", "why_not", "earlier_note",
            "candidate", "name", "sg_terms", "fit", "alive_share", "in_sg_share", "gr_holland_share",
            "days_elsewhere_in_list", "same_form_rows_elsewhere", "admissions"]
    out = []
    for bl in blocks:
        first = {"group": bl["group"], "decision": "", "reason": "", "rows": bl["rows"], "years": bl["years"],
                 "forms": bl["forms"], "linked": bl["linked"], "why_not": bl["why_not"],
                 "earlier_note": bl["earlier_note"]}
        if not bl["lines"]:
            out.append(first | {"candidate": "", "name": "(no candidate)"})
        for n, ln in enumerate(bl["lines"]):
            out.append((first if n == 0 else {"group": bl["group"]}) | ln)
    gdf = pd.DataFrame(out, columns=head)
    with pd.ExcelWriter(a.out, engine="openpyxl") as w:
        gdf.to_excel(w, sheet_name="groups", index=False)
        pd.DataFrame(rows_out).to_excel(w, sheet_name="rows", index=False)
        pd.DataFrame({"info": [
            f"built {TODAY:%Y-%m-%d} by scripts/unsure_groups_1705_1795.py from {a.bake.name}",
            "decision (first line of a block): a candidate id, keep (the linked man is right, the life data are wrong), or unsure",
            "days_elsewhere_in_list > 0: the candidate already stands elsewhere on those days, so these rows are not his",
            "in_sg_share / gr_holland_share: share of the group's days inside his RAA SG term (±carried) / GR Holland term"]}
        ).to_excel(w, sheet_name="info", index=False)
    wb = load_workbook(a.out)
    ws = wb["groups"]
    dv = DataValidation(type="list", formula1='"keep,unsure"', allow_blank=True, showErrorMessage=False)
    ws.add_data_validation(dv)
    fill = PatternFill("solid", fgColor="FFF2CC")
    for r in range(2, ws.max_row + 1):
        if ws.cell(r, 4).value is not None:      # first line of a block
            dv.add(ws.cell(r, 2))
            for c in range(1, 10):
                ws.cell(r, c).font = Font(bold=True)
            ws.cell(r, 2).fill = fill
            ws.cell(r, 3).fill = fill
    for col, wdt in zip("ABCDEFGHIJKLMNOPQRS", [16, 12, 22, 6, 10, 18, 34, 10, 30, 10, 36, 30, 6, 8, 8, 8, 8, 8, 60]):
        ws.column_dimensions[col].width = wdt
    ws.freeze_panes = "B2"
    wb.save(a.out)
    print(f"{len(blocks)} groups, {sum(b['rows'] for b in blocks)} rows, "
          f"{sum(len(b['lines']) for b in blocks)} candidate lines → {a.out}")
    for bl in blocks:
        top = bl["lines"][0] if bl["lines"] else None
        print(f"  {bl['group']:24} {bl['rows']:4} {bl['years']:10} linked {bl['linked'][:40]:40} "
              + (f"top: {top['candidate']} {top['name'][:38]} sg {top['in_sg_share']} gr {top['gr_holland_share']} "
                 f"elsewhere {top['days_elsewhere_in_list']}" if top else "no candidate"))


if __name__ == "__main__":
    main()
