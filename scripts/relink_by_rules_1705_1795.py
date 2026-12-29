#!/usr/bin/env python3
"""Links in the attendance whose written form does not fit the man, with better men proposed by the spelling rules.

The attendance links come from the old REPUBLIC code plus the human corrections the build replays; the build itself
does no name matching. The counted spelling rules from RAA name to written form (``name_likeness.py``; user
2026-12-29: "use the rules in the attendance linking too") enter here, as proposals for review. Nothing is applied:
a decision goes into the corrections like any other.

For each (man, written form) in a bake:
- ``fits``: ``add_raa_evidence.Raa.name_fits`` (folded similarity ≥0.8 or rule likeness ≥0.85, on the surname or
  a lordship word). Pairs that fit are left alone.
- For pairs that do not fit: candidates are RAA men with a States General term within 3 years of the rows (gap
  rule), alive and 18+ in those years, whose name fits the form; scored by rule likeness (``score``). Only when
  there is none: men with a term as gecommitteerde raad of Holland covering the rows (they attended the SG since the
  resolution of 1730-05-05, which the RAA does not record as SG service; user 2026-12-29: "only as a fallback
  candidate"); ``candidates_via`` says which.
- The worksheet's ``corrections.json`` is laid over the bake first (``--corrections``), so decisions made since
  the bake was built are not proposed again.
- ``vote``: what the other rows with the same form within 2 years are linked to (rows per id).
- ``proposal``: the best candidate when there is one within 0.05 of the best score and the vote does not point to
  someone else; else empty (look at the row).
Added delegates (``republic_add_*``) have no RAA name and are left out (counted).

Run: ``uv run --with pandas --with pyarrow --with openpyxl python scripts/relink_by_rules_1705_1795.py --bake B
[--out review/relink_by_rules_1705_1795_<date>.xlsx]``. Never overwrites.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_raa_evidence as E  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
DECISIONS = ["move to proposal", "move to other id (note)", "keep: right man", "keep: lordship or other name",
             "unsure"]
REASONS = ["HTR form", "spelling variant", "confusable names", "lordship form", "wrong RAA candidate", "other"]


def num(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bake", type=Path, required=True)
    ap.add_argument("--gap", type=int, default=3)
    ap.add_argument("--corrections", type=Path, default=local_path("worksheet") / "corrections.json",
                    help="lay these corrections over the bake (decisions since it was built)")
    ap.add_argument("--out", type=Path,
                    default=ROOT / f"review/relink_by_rules_1705_1795_{dt.date.today():%Y%m%d}.xlsx")
    args = ap.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} exists: not overwritten")

    raa = E.Raa()
    B = pd.read_parquet(args.bake, columns=["delegate_id", "lowerpattern", "j"]).dropna(subset=["lowerpattern"])
    B["id"] = B.delegate_id.astype(str)
    B["form"] = B.lowerpattern.astype(str)
    if args.corrections and args.corrections.exists():
        # decisions made after the bake was built: lay the worksheet's corrections over it (by source row)
        import json
        corr = json.loads(args.corrections.read_text())
        s_ = pd.read_parquet(args.bake, columns=["src_row"]).loc[B.index, "src_row"].astype(int).astype(str)
        new = s_.map(lambda k: corr.get(k, {}).get("to_id"))
        changed = new.notna() & (new.astype(str) != B.id)
        B.loc[changed, "id"] = new[changed].astype(str)
        print(f"corrections laid over the bake: {int(changed.sum())} rows changed id")
    added = (~B.id.str.fullmatch(r"\d+")).sum()
    N = B[B.id.str.fullmatch(r"\d+")].copy()
    N["pid"] = N.id.astype(int).map(lambda i: raa.canon.get(i, i))

    # SG terms per man (RAA), for candidates
    a = raa.a[raa.a.instelling_id.isin(raa.sg_ids)].copy()
    a = a[a.functie_id.map(raa.func).map(E.is_sg_delegate_function)]   # delegates, not the griffier or staff
    a["b"] = pd.to_numeric(a.beginjaar, errors="coerce")
    a["e"] = pd.to_numeric(a.eindjaar, errors="coerce").fillna(a.b)
    a = a.dropna(subset=["b"])
    terms = defaultdict(list)
    for pid, b, e in zip(a.pid, a.b, a.e):
        terms[int(pid)].append((int(b), int(e)))
    gr_ids = set(raa.inst[raa.inst.astype(str).str.startswith("Gecommitteerde Raden van Holland")].index)
    g = raa.a[raa.a.instelling_id.isin(gr_ids)].copy()
    g["b"] = pd.to_numeric(g.beginjaar, errors="coerce")
    g["e"] = pd.to_numeric(g.eindjaar, errors="coerce").fillna(g.b)
    g = g.dropna(subset=["b"])
    gr_terms = defaultdict(list)
    for pid, b, e in zip(g.pid, g.b, g.e):
        gr_terms[int(pid)].append((int(b), int(e)))
    life = {int(i): (num(r.geboortejaar), num(r.overlijdensjaar)) for i, r in raa.p.iterrows()}

    def name(pid):
        r = raa.person(pid)
        if r is None:
            return ""
        return " ".join(str(x) for x in (r["voornaam"], r["tussenvoegsel"], r["geslachtsnaam"]) if pd.notna(x) and x)

    import difflib
    FK = str.maketrans({"k": "c", "j": "i", "y": "i", "z": "s"})
    keys_of = {}

    def prefilter(c, form) -> bool:
        """Cheap test before the rule distance: a key and a form word share the first-letter class and are roughly
        alike (quick ratio ≥0.6)."""
        if c not in keys_of:
            keys_of[c] = raa.raw_keys(c)
        ws = [w for w in E._nl_low(form).split() if w not in E._NL_PART and len(w) >= 3]
        return any(w[:1].translate(FK) == k[:1].translate(FK) and difflib.SequenceMatcher(None, w, k).quick_ratio() >= 0.6
                   for w in ws for k in keys_of[c])

    by_form_year = N.groupby(["form", "j", "id"]).size()
    groups = N.groupby(["pid", "form"]).agg(rows=("j", "size"), y0=("j", "min"), y1=("j", "max"),
                                            ids=("id", lambda s: ",".join(sorted(set(s))))).reset_index()
    groups["fits"] = [raa.name_fits(p, f) if p in raa.p.index else None for p, f in zip(groups.pid, groups.form)]
    bad = groups[groups.fits == False].copy()  # noqa: E712
    print(f"pairs {len(groups)} (rows {groups.rows.sum()}); not fitting {len(bad)} (rows {bad.rows.sum()}); "
          f"not in RAA {groups.fits.isna().sum()}; added-delegate rows left out {added}")

    out = []
    for r in bad.itertuples():
        y0, y1 = int(r.y0), int(r.y1)
        def find(term_map, gap):
            found = []
            for c, ts in term_map.items():
                if c == r.pid or not any(b - gap <= y1 and e + gap >= y0 for b, e in ts):
                    continue
                b, d = life.get(c, (None, None))
                if (d is not None and d < y0) or (b is not None and b > y1 - 18):
                    continue
                if not prefilter(c, r.form):
                    continue
                sc = raa.name_fits_rules(c, r.form)
                if sc >= E.RULE_FIT or raa.name_fits(c, r.form):
                    found.append((max(sc, E.RULE_FIT), c))
            return found

        cands, via = find(terms, args.gap), "SG"
        if not cands:
            # fallback (user 2026-12-29): Holland's gecommitteerde raden attended the SG (resolution 1730-05-05),
            # which the RAA does not record as an SG term; their own term, no gap
            cands, via = find(gr_terms, 0), "GR Holland"
        cands.sort(reverse=True)
        vote = Counter()
        for y in range(y0 - 2, y1 + 3):
            try:
                s = by_form_year.loc[(r.form, y)]
            except KeyError:
                continue
            for i, n in s.items():
                if str(i) not in r.ids.split(","):
                    vote[str(i)] += int(n)
        top = [c for sc, c in cands if sc >= cands[0][0] - 0.05] if cands else []
        vote_top = vote.most_common(1)[0][0] if vote else None
        proposal = ""
        if len(top) == 1 and (vote_top is None or str(top[0]) == vote_top
                              or raa.canon.get(num(vote_top) or -1, num(vote_top)) == top[0]):
            proposal = f"{top[0]} {name(top[0])}"
        out.append({"form": r.form, "linked_id": r.ids, "linked_name": name(r.pid),
                    "years": f"{y0}" if y0 == y1 else f"{y0}–{y1}", "rows": int(r.rows),
                    "rule_fit": round(raa.name_fits_rules(r.pid, r.form), 2) if r.pid in raa.p.index else None,
                    "candidates": "; ".join(f"{c} {name(c)} [{sc:.2f}]" for sc, c in cands[:5]),
                    "candidates_via": via if cands else "",
                    "vote_same_form_±2y": "; ".join(f"{i} ×{n}" for i, n in vote.most_common(4)),
                    "proposal": proposal, "decision": None, "reason": None, "note": None})
    df = pd.DataFrame(out).sort_values("rows", ascending=False)
    print(f"with candidates {(df.candidates != '').sum()}; with a proposal {(df.proposal != '').sum()} "
          f"(rows {df[df.proposal != ''].rows.sum()})")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    rd = wb.active
    rd.title = "readme"
    for line in __doc__.strip().splitlines() + ["", f"Bake: {args.bake}"]:
        rd.append([line])
    rd.column_dimensions["A"].width = 120
    ws = wb.create_sheet("links")
    cols = list(df.columns)
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
    for row in df.itertuples(index=False):
        ws.append(list(row))
    for name_, opts in (("decision", DECISIONS), ("reason", REASONS)):
        col = chr(ord("A") + cols.index(name_))
        dv = DataValidation(type="list", formula1='"' + ",".join(opts) + '"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"{col}2:{col}{len(df) + 1}")
    for col, w in zip("ABCDEFGHIJKLM", (24, 12, 30, 11, 7, 8, 60, 11, 30, 34, 22, 18, 30)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(args.out)
    print(f"written {args.out}")


if __name__ == "__main__":
    main()
