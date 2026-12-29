# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl", "tabulate"]
# ///
"""Rows written with a family name but linked to a man of another name, given to the family member the RAA puts in
the SG that day (user, 2026-12-23, on 'van haarsolte' rows linked to van Hasselt and Sabé: "follow the RAA, Willem
tot Yrst where he's the only one").

    uv run scripts/family_rule_1705_1795.py haersolte            # dry run: per year, what would move
    uv run scripts/family_rule_1705_1795.py haersolte --write    # -> corrections.json, source family_rule

A row counts when its written form holds one name word and that word fits the family name (spelling folded,
>= 0.8; 'vau', 'ven' count as 'van'), and the man on it now is not of the family (surname). Per row: the family
members alive (18+) with an RAA SG term that day (terms carried on by attendance); exactly one -> him; none or two
or more -> left as it is (listed). A log goes to 1705_1795/corrections/family_rule_<date>.csv.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from add_raa_evidence import Raa, attested_days, words  # noqa: E402
from rule_choice_1705_1795 import VAN, spell  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
WS = local_path("worksheet")
DATE = "20261222_recovered"
SOURCE = "family_rule"


def to_review(a, left: pd.DataFrame, raa, members) -> int:
    """The rows the rule leaves, one group per period, onto the review-the-rest sheet (tabs groups and rows), so
    that the decide view shows them (user, 2026-12-23: "yes, add them to the decide view"). Candidates: the family
    members alive on all the group's days with an SG term within 3 years of them. Groups already there are kept."""
    from openpyxl import load_workbook
    import review_rest_1705_1795 as rr
    sheet = rr.ROOT / "review" / "review_rest_1705_1795.xlsx"
    if (sheet.parent / f"~${sheet.name}").exists():
        sys.exit("the review-the-rest sheet is open in Excel; close it first")
    wb = load_workbook(sheet)
    gs, rs = wb["groups"], wb["rows"]
    gh, rh = [c.value for c in gs[1]], [c.value for c in rs[1]]
    have = {gs.cell(r, gh.index("key") + 1).value for r in range(2, gs.max_row + 1)}
    n_g = n_r = 0
    for per in a.to_review:
        y0, y1 = (int(x) for x in per.split("-"))
        h = left[left["j"].between(y0, y1)].sort_values("day")
        if h.empty:
            continue
        days = list(h["day"])
        cur = h["now"].mode().iloc[0]
        form = h["lowerpattern"].mode().iloc[0]
        key = f"{cur}|{form}|{days[0]:%Y-%m-%d}"
        if key in have:
            print(f"already there: {key}")
            continue
        near = lambda p: any(b_ <= days[-1] + pd.Timedelta(days=1095) and e_ >= days[0] - pd.Timedelta(days=1095)
                             for b_, e_, _ in raa.terms.get(p, []))
        cands = [p for p in members if all(raa.alive(p, d) is True for d in days) and near(p)]
        sgp = lambda p: round(100 * sum(raa.in_sg(p, d) for d in days) / len(days))
        cands.sort(key=lambda p: -sgp(p))
        ctext = " || ".join(f"{p} {raa.label(p)} [SG {sgp(p)}%, alive 100%; {raa.sg_terms_text(p)}]" for p in cands)
        why = "; ".join(sorted(set(h["why"])))[:500]
        g = {"key": key, "rows": str(len(h)), "form": form, "first": f"{days[0]:%Y-%m-%d}", "last": f"{days[-1]:%Y-%m-%d}",
             "problem": "family_rule", "current_id": cur, "current_name": raa.label(raa.pid(cur)),
             "suggestion": "", "suggestion_name": "", "candidates": ctext, "n_candidates": str(len(cands)),
             "basis": f"{a.name} written, linked to another man; family rule (RAA) left it: {why}",
             "decided_by": "family_rule"}
        r0 = gs.max_row + 1
        for k_, v in g.items():
            if k_ in gh:
                gs.cell(r0, gh.index(k_) + 1).value = v
        for r in h.itertuples(index=False):
            rv = {"key": key, "src_row": str(r.src_row), "date": f"{r.day:%Y-%m-%d}", "written": r.lowerpattern,
                  "form": r.lowerpattern, "current_id": r.now, "problem": "family_rule", "source": "family_rule"}
            rr_ = rs.max_row + 1
            for k_, v in rv.items():
                if k_ in rh:
                    rs.cell(rr_, rh.index(k_) + 1).value = v
            n_r += 1
        n_g += 1
        print(f"group {key}: {len(h)} rows; candidates: {', '.join(raa.label(p) for p in cands)}")
    if not a.write:
        print("dry run: nothing written (use --write)")
        return 0
    bak = sheet.with_name(f"{sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
    bak.write_bytes(sheet.read_bytes())
    wb.save(sheet)
    print(f"added {n_g} groups, {n_r} rows to {sheet.name}; backup {bak.name}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--by-province", action="store_true",
                    help="two or more in the SG: the one of the province of the row's neighbours in the day's list")
    ap.add_argument("--years", help="only these years, e.g. 1734-1741")
    ap.add_argument("--to-review", nargs="*", metavar="Y0-Y1",
                    help="put the rows left in these periods on the review-the-rest sheet, one group per period "
                         "(they then show in the decide view); with --write")
    a = ap.parse_args(argv)
    fam = spell(a.name)
    fits = lambda w: SequenceMatcher(None, spell(w), fam).ratio() >= 0.8
    raa = Raa()
    raa.extend_by_attendance(attested_days(raa, DATE))
    members = sorted({raa.pid(p) for p in raa.p.index
                      if any(fits(w) for w in words(raa.p.at[p, "geslachtsnaam"]) if len(w) >= 4)})
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{DATE}.parquet",
                        columns=["src_row", "j", "m", "d", "lowerpattern", "delegate_id"])
    b["day"] = pd.to_datetime(dict(year=b["j"], month=b["m"], day=b["d"]), errors="coerce")

    def one_family_word(t):
        name = [w for w in words(t) if not VAN.match(w)]
        return len(name) == 1 and len(name[0]) >= 4 and fits(name[0])

    b = b[b["lowerpattern"].fillna("").map(one_family_word) & b["day"].notna()].copy()
    if a.years:
        y0, y1 = (int(x) for x in a.years.split("-"))
        b = b[b["j"].between(y0, y1)]
    f = WS / "corrections.json"
    co = json.loads(f.read_text())
    k = b["src_row"].astype(str)
    b["now"] = [str(co[s]["to_id"]) if s in co else str(d) for s, d in zip(k, b["delegate_id"])]
    b = b[[raa.pid(n) not in members for n in b["now"]]].copy()
    if b.empty:
        print("no rows")
        return 0
    def prov(p, d):
        """The man's province that day: his SG term then, else his usual one (RAA terms)."""
        ts = raa.terms.get(p, [])
        now_ = [pv for b_, e_, pv in ts if b_ <= d <= e_ and pv]
        if now_:
            return now_[0]
        pvs = [pv for _, _, pv in ts if pv]
        return max(set(pvs), key=pvs.count) if pvs else None

    day_rows = None
    if a.by_province:
        al = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{DATE}.parquet",
                             columns=["src_row", "j", "m", "d", "offset", "delegate_id"])
        al = al[al["j"].isin(set(b["j"]))].copy()
        al["now"] = [str(co[str(s)]["to_id"]) if str(s) in co else str(d) for s, d in zip(al["src_row"], al["delegate_id"])]
        day_rows = {k_: g.sort_values("offset") for k_, g in al.groupby(["j", "m", "d"])}

    ORDER = ["Gelderland", "Holland", "Zeeland", "Utrecht", "Friesland", "Overijssel", "Groningen"]

    def neighbour_province(r, d, cands):
        """Of the candidates' provinces, the one that fits the row's place in the day's list: the provinces come in a
        fixed order (Gelderland … Groningen), so the 2 rows before it should be of that province or an earlier one,
        the 2 after of that one or a later one. The best fit wins when it fits better than every other."""
        g = day_rows.get((r.j, r.m, r.d))
        if g is None:
            return None, ""
        i = list(g["src_row"]).index(r.src_row)
        pv = lambda ns: [x for x in (prov(raa.pid(n), d) for n in ns if raa.pid(n)) if x in ORDER]
        before, after = pv(g["now"].iloc[max(0, i - 2):i]), pv(g["now"].iloc[i + 1:i + 3])
        if not before and not after:
            return None, "neighbours' provinces unknown"
        sc = {c: sum(ORDER.index(x) <= ORDER.index(c) for x in before) + sum(ORDER.index(x) >= ORDER.index(c) for x in after)
              for c in set(cands) if c in ORDER}
        txt = f"neighbours {', '.join(before) or '-'} | {', '.join(after) or '-'}"
        if not sc:
            return None, txt
        best = max(sc.values())
        top = [c for c, v in sc.items() if v == best]
        n = len(before) + len(after)
        if len(top) == 1 and best >= n - 1 and best > max([v for c, v in sc.items() if c != top[0]] or [-1]):
            return top[0], f"its place in the day's list fits {top[0]} ({txt})"
        return None, txt

    pick, why = [], []
    for r in b.itertuples(index=False):
        d = r.day
        sg = [p for p in members if raa.alive(p, d) is True and raa.in_sg(p, d)]
        if len(sg) == 1:
            pick.append(str(sg[0]))
            why.append(f"the only {a.name} with an SG term (RAA) that day")
            continue
        if len(sg) > 1 and a.by_province:
            pv, w = neighbour_province(r, d, [prov(p, d) for p in sg])
            hit = [p for p in sg if pv and prov(p, d) == pv]
            if len(hit) == 1:
                pick.append(str(hit[0]))
                why.append(f"{len(sg)} {a.name}s with an SG term; {w}: the {pv} one")
                continue
            why.append(f"{len(sg)} with an SG term: " + "; ".join(raa.label(p) for p in sg) + f"; {w}")
            pick.append("")
            continue
        pick.append("")
        why.append(f"{len(sg)} with an SG term: " + "; ".join(raa.label(p) for p in sg) if sg else "none with an SG term")
    b["to_id"], b["why"] = pick, why
    lab = lambda i: raa.label(raa.pid(i)) if i and raa.pid(i) else ""
    b["now_name"], b["to_name"] = b["now"].map(lab), b["to_id"].map(lab)
    s = b.assign(to_name=b["to_name"].replace("", "(stays)")).groupby(["j", "now_name", "to_name"]).size()
    with pd.option_context("display.width", 250, "display.max_rows", 300):
        print(s.to_string())
    left = b[b["to_id"] == ""]
    print(f"\nmove {int((b['to_id'] != '').sum())} rows; stay {len(left)} rows")
    if len(left):
        print(left.groupby(["j", "why"]).size().to_string())
    if a.to_review is not None:
        return to_review(a, b[b["to_id"] == ""], raa, members)
    if not a.write:
        print("dry run: nothing written (use --write)")
        return 0
    mv = b[b["to_id"] != ""]
    bak = WS / f"corrections.bak_before_{SOURCE}_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    bak.write_bytes(f.read_bytes())
    now = f"{dt.date.today():%Y-%m-%d}T00:00:00"
    for r in mv.itertuples(index=False):
        s_ = str(r.src_row)
        frm = co[s_].get("from_id", str(r.delegate_id)) if isinstance(co.get(s_), dict) else str(r.delegate_id)
        co[s_] = {"to_id": r.to_id, "from_id": frm, "name": None, "updated_at": now, "source": SOURCE}
    f.write_text(json.dumps({k_: co[k_] for k_ in sorted(co, key=int)}, indent=2, ensure_ascii=False) + "\n")
    log = ROOT / "1705_1795/corrections" / f"{SOURCE}_{dt.date.today():%Y%m%d}.csv"
    out = mv.assign(family=a.name, date=mv["day"].dt.strftime("%Y-%m-%d"),
                    note=f"user 2026-12-23: follow the RAA ({a.name})")[
        ["src_row", "date", "lowerpattern", "now", "now_name", "to_id", "to_name", "why", "family", "note"]]
    if log.exists():
        out = pd.concat([pd.read_csv(log, dtype=str), out.astype(str)]).drop_duplicates("src_row", keep="last")
    out.to_csv(log, index=False)
    print(f"written {len(mv)} rows; backup {bak.name}; log {log.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
