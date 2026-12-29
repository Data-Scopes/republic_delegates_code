#!/usr/bin/env python3
"""Men listed under more than one id in the 1705–1795 release: a review sheet.

Release 1.0 (2026-12-23) gives some men two G numbers: the Frisian double RAA ids (the 20000+ id is the right one,
the evidence merges under it) and other RAA duplicates. This script lists every delegate name that occurs under
more than one id, with what speaks for one man or two, and a proposal per name:

- merge: same name and same life years. Keep the RAA 20000+ id when there is one, else the id with most rows;
- check: same name, life years differ only because one side is unknown;
- separate: life years differ (namesakes).

The editor decides in the sheet (dropdowns, reason codes). Nothing is changed in the data.

``--rest`` leaves out the names that the Frisian rule settles on its own: every RAA id mapped to its 20000+ partner
(``canonical()`` in ``add_raa_evidence.py``) leaves the name with one id. That step belongs in the builder, not in a
review.

Run: ``uv run --with pandas --with openpyxl scripts/duplicate_ids_1705_1795.py [--release JSON] [--out XLSX]``
The output is a new file; an existing one is never overwritten.
"""
from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path

import sys

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
RELEASE = ROOT / "release/release_20261223_1705_1795/attendance_1705_1795_20261223.json"
OUT = ROOT / "review/duplicate_ids_1705_1795_20261227.xlsx"
EXTAB = local_path("raa_extab")
SG = "Staten-Generaal"
DECISIONS = ["merge", "separate", "unsure"]
REASONS = ["frisian double RAA id", "RAA duplicate", "same man, other evidence", "namesakes (other man)",
           "life years differ", "not enough evidence"]


def known(v) -> bool:
    return v is not None and v == v and str(v) not in ("?", "", "nan", "None")


def sg_terms(extab: Path) -> dict[str, str]:
    x = pickle.load(open(extab, "rb"))
    ap, ins = x["aanstelling"], x["instelling"]
    a = ap.merge(ins[["id", "naam"]].rename(columns={"id": "instelling_id", "naam": "inst"}), how="left")
    a = a[a.inst.fillna("").str.contains(SG)]
    out: dict[str, str] = {}
    for pid, g in a.groupby("persoon_id"):
        out[str(int(pid))] = ", ".join(f"{int(b) if b == b else '?'}–{int(e) if e == e else '?'}"
                                       for b, e in sorted(zip(g.beginjaar, g.eindjaar), key=lambda t: (t[0] != t[0], t[0])))
    return out


def frisian_settled(df: pd.DataFrame, extab: Path) -> set[str]:
    """Names whose ids collapse to one RAA id under the Frisian map (ids without an RAA number never count)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from add_raa_evidence import canonical
    can = canonical(pickle.load(open(extab, "rb"))["persoon"].set_index("id"))
    raa = pd.to_numeric(df.RAA_nr, errors="coerce")
    df = df.assign(canon=raa.map(lambda v: can.get(int(v), int(v)) if v == v else None))
    out = set()
    for name, g in df.groupby("name"):
        if g.canon.notna().all() and g.canon.nunique() == 1 and len(g) > 1:
            out.add(name)
    return out


def build(release: Path, extab: Path) -> pd.DataFrame:
    r = pd.DataFrame(json.load(open(release)))
    p = r.groupby(["id", "delegate_name", "RAA_nr"], dropna=False).agg(
        birth=("birth_year", "first"), death=("death_year", "first"), province=("provincie", "first"),
        rows=("date", "size"), first=("date", "min"), last=("date", "max")).reset_index()
    p = p[p.duplicated("delegate_name", keep=False)].copy()
    p["raa_num"] = pd.to_numeric(p.RAA_nr, errors="coerce")
    terms = sg_terms(extab)
    p["raa_sg_terms"] = p.RAA_nr.map(lambda v: terms.get(str(v), ""))
    days = r[r.id.isin(p.id)].groupby(["delegate_name", "date"]).id.nunique()
    twice = days[days > 1].groupby(level=0).size()
    p["days_present_twice"] = p.delegate_name.map(twice).fillna(0).astype(int)
    rows = []
    for name, g in p.groupby("delegate_name", sort=True):
        b = {str(v) for v in g.birth if known(v)}
        d = {str(v) for v in g.death if known(v)}
        all_known = all(known(v) for v in g.birth) and all(known(v) for v in g.death)
        if len(b) <= 1 and len(d) <= 1 and all_known:
            prop = "merge"
        elif len(b) <= 1 and len(d) <= 1:
            prop = "check"
        else:
            prop = "separate"
        fris = g[g.raa_num >= 20000]
        if prop != "separate":
            keep = fris.id.iloc[0] if len(fris) == 1 and (g.raa_num < 20000).any() else g.sort_values("rows").id.iloc[-1]
            why = ("frisian double RAA id" if len(fris) == 1 and (g.raa_num < 20000).any() else "RAA duplicate") \
                if prop == "merge" else ""
        else:
            keep, why = "", "life years differ"
        for _, x in g.sort_values("first").iterrows():
            rows.append({"name": name, "proposal": prop, "proposed_keep_id": keep, "proposed_reason": why,
                         "id": x.id, "RAA_nr": x.RAA_nr, "birth": x.birth, "death": x.death,
                         "province": x.province, "rows": x.rows, "first": x["first"], "last": x["last"],
                         "raa_sg_terms": x.raa_sg_terms, "days_present_twice": x.days_present_twice,
                         "decision": "", "keep_id": "", "reason": "", "note": ""})
    order = {"merge": 0, "check": 1, "separate": 2}
    out = pd.DataFrame(rows)
    return out.sort_values(["proposal", "name", "first"], key=lambda s: s.map(order) if s.name == "proposal" else s)


def write(df: pd.DataFrame, out: Path) -> None:
    if out.exists():
        raise SystemExit(f"{out} exists: not overwritten")
    out.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "duplicate ids"
    cols = list(df.columns)
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
    shade = PatternFill("solid", fgColor="EEF2F7")
    last, flip = None, False
    for _, x in df.iterrows():
        if x["name"] != last:
            flip, last = not flip, x["name"]
        ws.append([None if (isinstance(v, float) and v != v) else v for v in x.tolist()])
        if flip:
            for c in ws[ws.max_row]:
                c.fill = shade
    n = ws.max_row
    lists = wb.create_sheet("lists")
    for i, v in enumerate(DECISIONS, 1):
        lists.cell(i, 1, v)
    for i, v in enumerate(REASONS, 1):
        lists.cell(i, 2, v)
    for col, ref in (("decision", f"lists!$A$1:$A${len(DECISIONS)}"), ("reason", f"lists!$B$1:$B${len(REASONS)}")):
        dv = DataValidation(type="list", formula1=ref, allow_blank=True)
        letter = ws.cell(1, cols.index(col) + 1).column_letter
        dv.add(f"{letter}2:{letter}{n}")
        ws.add_data_validation(dv)
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    widths = {"name": 40, "raa_sg_terms": 34, "note": 40}
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = widths.get(c, 13)
    readme = wb.create_sheet("readme", 0)
    for line in [
        "Men under more than one id in release 1.0 (1705–1795). One row per id; rows of one name share a shade.",
        "proposal: merge = same name and life years; check = same name, one side's life years unknown;",
        "separate = life years differ (namesakes). proposed_keep_id: the RAA 20000+ id for Frisian double ids,",
        "else the id with most rows. days_present_twice: days on which both ids of the name are present.",
        "Fill in per name (on any one of its rows): decision (merge / separate / unsure), keep_id when merging,",
        "reason, note. Nothing is applied until the editor's decisions are read back.",
        f"Built by scripts/duplicate_ids_1705_1795.py from {RELEASE.relative_to(ROOT)}.",
    ]:
        readme.append([line])
    readme.column_dimensions["A"].width = 110
    wb.active = 1
    wb.save(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--release", type=Path, default=RELEASE)
    ap.add_argument("--extab", type=Path, default=EXTAB)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--rest", action="store_true", help="leave out the names the Frisian rule settles")
    a = ap.parse_args()
    df = build(a.release, a.extab)
    if a.rest:
        settled = frisian_settled(df, a.extab)
        print(f"settled by the Frisian rule (left out): {len(settled)} names, "
              f"{df[df.name.isin(settled)].rows.sum():,} rows")
        df = df[~df.name.isin(settled)]
    a.out = a.out or (OUT.with_name(OUT.stem + "_rest.xlsx") if a.rest else OUT)
    write(df, a.out)
    names = df.drop_duplicates("name")
    print(f"{a.out}: {names.name.size} names, {len(df)} ids; proposals {names.proposal.value_counts().to_dict()}; "
          f"rows of merge proposals {df[df.proposal == 'merge'].rows.sum():,}; "
          f"days present twice (merge) {names[names.proposal == 'merge'].days_present_twice.sum():,}")


if __name__ == "__main__":
    main()
