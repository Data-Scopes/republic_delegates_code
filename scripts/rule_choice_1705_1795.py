# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl", "tabulate"]
# ///
"""The rule for the groups left in the decide view (rows whose person cannot have sat: dead, a child,
outside the estimated life). The user, 2026-12-22: "If life doesnt fit and there is only one candidate
with SG term, or one most consistent with other rows, I'd take that one. Apart from positive appointments
there is no other way to choose anyway." And: "appointments are often close to the first mention of a
delegate."

Per group, the first step that gives exactly one person decides:

  L  lordship     the lordship (or another name word) narrows the candidates to the best-fitting ones;
                  one left decides, else a–c run among them ("for the common names you should check
                  lordships. Albarda tot Bloemersma, Lynden tot Cantes", user 2026-12-22)
  a  sg           the only candidate with an RAA SG term on the group's days (alive and 18+ on all of them),
                  and no other candidate in an RAA office then (the RAA misses SG terms)
  b  other rows   the person the same cleaned form is linked to most often on fine rows within ±2 years
                  (alive and 18+ on all the group's days; ≥ 2 rows, more than the next one)
  c  appointment  the only candidate with an SG credential from WINDOW days before the group's first day
                  up to its last day (the window comes from ``calibrate``)

Groups where no step gives one person stay open (shown in the decide view).

Commands
  calibrate         days from a person's nearest SG credential to his first row, for persons linked on
                    fine rows (the user's observation, measured)
  choose            writes review/decide_1705_1795.rule_choices.csv and prints counts per step
  categories [--write]
                    settles open groups by the user's categories (2026-12-23): the only SG-term holder, else
                    (no SG term) the only RAA office holder, else the only fitting candidate alive
  near [--family NAME ...] [--write]
                    mangled surnames: per row the only man with that surname (spelling folded) who sat then and
                    has no other row that day; two sitting: the one usually written that way (user, 2026-12-23)
  apply [--write] [--only unwarned|all]
                    passes the choices (default: only those without a name warning; the warned ones are
                    marked in the decide view, part R, for the user to glance at) to the review-the-rest sheet (verdict accept when it is the
                    suggestion, else other + chosen_id; note "rule <step>: <basis>") and applies them
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import review_rest_1705_1795 as rr  # noqa: E402
from decide_view_1705_1795 import parse_candidates  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REST = rr.ROOT / "review" / "review_rest_1705_1795.xlsx"
OUT = ROOT / "review" / "decide_1705_1795.rule_choices.csv"
WINDOW = 365          # days before the group's first day (calibrate: see the docs)
VOTE_YEARS, VOTE_MIN = 2, 2


def fine_rows(date: str) -> pd.DataFrame:
    x = pd.read_parquet(ROOT / "1705_1795/audit" / date / "remaining_problems_rows.parquet",
                        columns=["src_row", "j", "delegate_id", "form", "type"])
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{date}.parquet",
                        columns=["src_row", "m", "d"])
    x = x.merge(b, on="src_row", how="left")
    x["day"] = pd.to_datetime(dict(year=x["j"], month=x["m"], day=x["d"]), errors="coerce")
    return x


def calibrate(a) -> int:
    from add_raa_evidence import Raa, attested_days
    from link_probability_1705_1795 import appointments
    raa = Raa()
    raa.extend_by_attendance(attested_days(raa, a.date))
    raa.build_index()
    x = fine_rows(a.date)
    ok = x[(x["type"] == "ok")].copy()
    ok["pid"] = [raa.pid(i) for i in ok["delegate_id"]]
    first = ok.dropna(subset=["pid", "day"]).groupby("pid")["day"].min()
    first = first[first >= pd.Timestamp("1707-01-01")]           # not cut off by the start of the series
    app = appointments(raa, set(first.index.astype(int)), 1699, 1795, dates=True)
    gaps = []
    for pid, f in first.items():
        ds = app.get(int(pid), [])
        if ds:
            gaps.append(min(((f - d).days for d in ds), key=abs))
    g = pd.Series(gaps)
    print(f"persons first seen 1707+: {len(first)}, with a credential: {len(g)} ({len(g) / len(first):.0%})")
    for lo, hi in ((-36500, -366), (-365, -1), (0, 30), (31, 90), (91, 365), (366, 730), (731, 36500)):
        n = int(g.between(lo, hi).sum())
        print(f"  first row − credential {lo:>6}..{hi:<6} days: {n:4d} ({n / len(g):.0%})")
    print(f"  median {g.median():.0f} days; within 0..365: {g.between(0, 365).mean():.0%}")
    return 0


def name_score(raa, pid, form) -> tuple[int, list[str]]:
    """How many name words of the form (4+ letters) fit the person's surname or lordships (>= 0.8)."""
    from difflib import SequenceMatcher
    from add_raa_evidence import words
    ks = {spell(k) for k in raa.keys(pid)}
    hit = [w for w in words(form) if len(w) >= 4
           and any(spell(w)[:1] == k[:1] and SequenceMatcher(None, spell(w), k).ratio() >= 0.8 for k in ks)]
    # the same first letter: Ressen is not Essen (confusable names, user 2026-12-22)
    return len(hit), hit


def spell(w: str) -> str:
    """Early modern spelling folded: ck/c -> k (not ch), y/ij -> i, ae -> a, gh -> g, th -> t, ph -> f,
    u -> n (HTR), doubled letters single ('Cantes' ~ 'Kantens', 'Lyndenhorst' ~ 'Lindenhorst'; user 2026-12-22:
    "note that spelling could be different")."""
    w = str(w).lower()
    for a, b in (("ck", "k"), ("ch", "\0"), ("c", "k"), ("\0", "ch"), ("ij", "i"), ("y", "i"), ("ae", "a"),
                 ("gh", "g"), ("th", "t"), ("ph", "f"), ("u", "n")):     # u/n: the HTR mixes them ('cautes')
        w = w.replace(a, b)
    return re.sub(r"(.)\1", r"\1", w)


def narrow_by_name(raa, form, cands: list[dict], days, cur, fits) -> tuple[list[dict], str]:
    """Candidates (the group's list and everyone else the form's words name, alive and 18+ on all the days)
    with the highest name score, when that is higher than the lowest: the words that made the difference
    ('cantes'), else the candidates unchanged and ''."""
    ids = {c["id"] for c in cands}
    extra = [c for c in raa.by_name(form) if str(c) not in ids and c != cur and fits(c, days)]
    pool = cands + [{"id": str(c), "sg": round(100 * sum(raa.in_sg(c, d) for d in days) / len(days)),
                     "terms": raa.sg_terms_text(c)} for c in extra]
    if len(pool) < 2:
        return cands, ""
    sc = {c["id"]: name_score(raa, int(c["id"]), form) for c in pool}
    top = max(v[0] for v in sc.values())
    if top == min(v[0] for v in sc.values()):
        return cands, ""
    best = [c for c in pool if sc[c["id"]][0] == top]
    common = set.intersection(*(set(sc[c["id"]][1]) for c in pool if sc[c["id"]][0] > 0)) if any(
        sc[c["id"]][0] for c in pool) else set()
    diff = sorted({w for c in best for w in sc[c["id"]][1]} - common)
    return best, " ".join(f"'{w}'" for w in diff) or "a better name fit"


def choose(a) -> int:
    from add_raa_evidence import Raa, attested_days
    from link_probability_1705_1795 import appointments
    raa = Raa()
    raa.extend_by_attendance(attested_days(raa, a.date))
    raa.build_index()
    G = pd.read_excel(REST, sheet_name="groups", dtype=str).fillna("")
    G = G[G["verdict"] == ""]
    R = pd.read_excel(REST, sheet_name="rows", dtype=str).fillna("")
    days_of = R.assign(t=pd.to_datetime(R["date"])).groupby("key")["t"].agg(lambda s: sorted(set(s))).to_dict()
    x = fine_rows(a.date)
    ok = x[(x["type"] == "ok") & (x["form"].fillna("") != "")]
    by_form = {f: g for f, g in ok.groupby("form")}
    fits = lambda c, days: all(raa.alive(c, d) is True for d in days)
    # appointments for all candidates at once
    cand_of = {g["key"]: parse_candidates(g["candidates"]) for g in G.to_dict("records")}
    pool = {int(c["id"]) for cs in cand_of.values() for c in cs}
    app = appointments(raa, pool, 1699, 1795, dates=True)
    out = []
    for g in G.to_dict("records"):
        key, days, form = g["key"], days_of[g["key"]], g["form"]
        cur = raa.pid(g["current_id"])
        cands = [c for c in cand_of[key] if fits(int(c["id"]), days)]
        rule = basis = chosen = ""
        # L: the lordship (or another name word) narrows the family: keep the best-fitting candidates
        # (user, 2026-12-22: "for the common names you should check lordships")
        cands, lord = narrow_by_name(raa, form, cands, days, cur, fits)
        if lord and len(cands) == 1:
            chosen, rule = cands[0]["id"], "L"
            basis = f"the only fitting candidate whose name or lordship has {lord}"
        sg = [c for c in cands if c["sg"] > 0]
        more_sg = int(g["n_candidates"] or 0) > 5 and all(c["sg"] > 0 for c in cand_of[key])   # cut off at 5
        # the RAA misses SG terms (Holland, Zeeland): another candidate in an RAA office then may have sat
        # as well (user, 2026-12-22: "only one in SG … that is not always the case"); then a does not decide
        office = [c for c in cands if sg and c["id"] != sg[0]["id"] and any(rr.in_office(raa, int(c["id"]), d) for d in days)]
        if not chosen and len(sg) == 1 and (not more_sg or lord) and not office:
            chosen, rule = sg[0]["id"], "a"
            basis = (f"the only candidate with an SG term in the RAA then ({sg[0]['sg']}% of the days; {sg[0]['terms']});"
                     f" no other candidate in an RAA office then")
        if not chosen and form in by_form:
            f = by_form[form]
            near = f[(f["j"] >= days[0].year - VOTE_YEARS) & (f["j"] <= days[-1].year + VOTE_YEARS)]
            cnt = Counter(p for p in (raa.pid(i) for i in near["delegate_id"]) if p and p != cur)
            top = [(p, n) for p, n in cnt.most_common() if fits(p, days)]
            if top and top[0][1] >= VOTE_MIN and (len(top) == 1 or top[0][1] > top[1][1]):
                chosen, rule = str(top[0][0]), "b"
                basis = (f"the same form nearby (±{VOTE_YEARS} years) is him on {top[0][1]} fine rows"
                         + (f", next {top[1][1]}" if len(top) > 1 else ""))
        if not chosen:
            lo, hi = days[0] - pd.Timedelta(days=WINDOW), days[-1]
            hit = {c["id"]: [d for d in app.get(int(c["id"]), []) if lo <= d <= hi] for c in cands}
            hit = {k: v for k, v in hit.items() if v}
            if len(hit) == 1:
                (cid, ds), = hit.items()
                chosen, rule = cid, "c"
                basis = f"the only candidate with an SG credential near the first row ({min(ds):%Y-%m-%d})"
        warn = bool(re.match(r"^(short surname|confusable names)", g["basis"]))
        out.append({"key": key, "rows": int(g["rows"]), "form": form, "warning": warn, "first": g["first"], "last": g["last"],
                    "current": g["current_name"], "suggestion": g["suggestion"], "rule": rule, "chosen_id": chosen,
                    "chosen": raa.label(int(chosen)) if chosen else "", "basis": basis,
                    "agrees_with_suggestion": bool(chosen) and chosen == g["suggestion"]})
    D = pd.DataFrame(out)
    D.to_csv(a.out, index=False)
    print(f"wrote {a.out}")
    s = D.groupby(D["rule"].replace("", "open")).agg(groups=("key", "size"), rows=("rows", "sum"),
                                                     same_as_suggestion=("agrees_with_suggestion", "sum"))
    print(s.to_markdown())
    w = D[(D["rule"] != "") & (D["suggestion"] != "") & ~D["agrees_with_suggestion"]]
    print(f"chosen differs from an existing suggestion: {len(w)} groups, {int(w['rows'].sum())} rows")
    return 0


def apply(a) -> int:
    if (REST.parent / f"~${REST.name}").exists():
        sys.exit("the review-the-rest sheet is open in Excel; close it first")
    D = pd.read_csv(a.out, dtype=str).fillna("")
    D = D[D["rule"] != ""]
    if a.only == "unwarned":          # the warned ones go to the decide view, pre-marked (user, 2026-12-22)
        D = D[D["warning"] != "True"]
    today = dt.date.today()
    marks = {r.key: ("accept" if r.chosen_id == r.suggestion else "other",
                     f"rule {r.rule}: {r.basis} (user rule 2026-12-22; {today:%Y-%m-%d})",
                     "" if r.chosen_id == r.suggestion else r.chosen_id) for r in D.itertuples(index=False)}
    if a.write:
        print(f"marked {rr.mark_many(REST, marks)} groups")
    else:
        print(f"would mark {len(marks)} groups")
    return rr.apply(REST, rr.WS, today.strftime("%Y%m%d"), a.write)


CATEGORIES = {   # the user's answers, 2026-12-23 (decide view, after 57 hand choices)
    "only_sg": "the only fitting candidate with an SG term (RAA) then",
    "only_office": "nobody has an SG term then; the only fitting candidate in another RAA office then",
    "only_alive": "the only fitting candidate (alive, 18+, name fits); no SG term or office known then",
}


def categories(a) -> int:
    """Settle open groups by category, without review (user, 2026-12-23: "if there is only one delegate with a sg
    appointment at the time, i'd apply it unseen"; and yes to the only office holder and the only candidate
    alive). Candidates: the group's list plus everyone the form names (``by_name``), alive and 18+ on all days,
    not the man now on the rows. Groups with no fitting candidate stay open (user: keep in view)."""
    from add_raa_evidence import Raa, attested_days
    raa = Raa()
    raa.extend_by_attendance(attested_days(raa, a.date))
    raa.build_index()
    G = pd.read_excel(REST, sheet_name="groups", dtype=str).fillna("")
    R = pd.read_excel(REST, sheet_name="rows", dtype=str).fillna("")
    days_of = R.assign(t=pd.to_datetime(R["date"])).groupby("key")["t"].agg(lambda s: sorted(set(s))).to_dict()
    marks, count = {}, {k: [0, 0] for k in CATEGORIES}
    today = dt.date.today()
    for g in G[G["verdict"] == ""].to_dict("records"):
        days = days_of.get(g["key"], [])
        if not days:
            continue
        cur = raa.pid(g["current_id"])
        ids = {int(c["id"]) for c in parse_candidates(g["candidates"])} | set(raa.by_name(g["form"]))
        fit = sorted(c for c in ids if c != cur and all(raa.alive(c, d) is True for d in days))
        sg = [c for c in fit if any(raa.in_sg(c, d) for d in days)]
        off = [c for c in fit if any(rr.in_office(raa, c, d) for d in days)]
        cat = pid = None
        if len(sg) == 1:
            cat, pid = "only_sg", sg[0]
        elif not sg and len(off) == 1:
            cat, pid = "only_office", off[0]
        elif len(fit) == 1 and not off:
            cat, pid = "only_alive", fit[0]
        if cat is None:
            continue
        count[cat][0] += 1
        count[cat][1] += int(g["rows"])
        note = f"category {cat}: {CATEGORIES[cat]} (user 2026-12-23; {today:%Y-%m-%d})"
        marks[g["key"]] = ("accept", note, "") if str(pid) == g["suggestion"] else ("other", note, str(pid))
    for k, (n, r) in count.items():
        print(f"{k:12s} {n:4d} groups {r:5d} rows")
    if a.write:
        if (REST.parent / f"~${REST.name}").exists():
            sys.exit("the review-the-rest sheet is open in Excel; close it first")
        print(f"marked {rr.mark_many(REST, marks)} groups")
    return rr.apply(REST, rr.WS, today.strftime("%Y%m%d"), a.write)


NEAR_RATIO, NEAR_DAYS, BARE_SHARE = 0.8, 30, 0.8
VAN = re.compile(r"^[vw]{1,2}[aeo][nu]$")


def near(a) -> int:
    """Mangled surnames (user, 2026-12-23: "all the mangled van wassenaars should be automatically decidable",
    "mangled iddekinge also"). Forms with one name word (4+ letters); per row (day):

      1  candidates: RAA persons whose surname (not a lordship) fits the word after spell() folding (>= NEAR_RATIO,
         or the word is the start of the surname: 'van iddeki'), alive and 18+ that day, not the man now on the row
      2  sitting: an RAA SG term that day, or fine rows within ±NEAR_DAYS days
      3  one man, one seat: not on another row of that day
      4  one left decides; two or more: the written-form pattern: the form has no lordship, so the one whose fine rows
         (±2 years) are written without one on >= BARE_SHARE, the others not ('van wassenaer' = Frederik Hendrik,
         'van wassenaer twickel' = Carel George, 1764–1771)

    A group is settled when every row is; rows with different men get a row choice (rows tab, row_chosen_id).
    --family limits the writing to forms that fit those surnames."""
    from difflib import SequenceMatcher
    from bisect import bisect_left
    from collections import defaultdict
    from add_raa_evidence import Raa, attested_days, words
    raa = Raa()
    raa.extend_by_attendance(attested_days(raa, a.date))
    raa.build_index()
    G = pd.read_excel(REST, sheet_name="groups", dtype=str).fillna("")
    G = G[G["verdict"] == ""]
    R = pd.read_excel(REST, sheet_name="rows", dtype=str).fillna("")
    R["t"] = pd.to_datetime(R["date"])
    x = fine_rows(a.date).dropna(subset=["day"])
    x["pid"] = [raa.pid(i) for i in x["delegate_id"]]
    x = x.dropna(subset=["pid"])
    ok = x[x["type"] == "ok"]
    days_by = ok.groupby("pid")["day"].apply(lambda s: sorted(set(s))).to_dict()
    on_day = x.groupby("day")["pid"].apply(set).to_dict()
    sur = defaultdict(set)
    for pid in raa.p.index:
        for k in words(raa.p.at[pid, "geslachtsnaam"]):
            sur[spell(k)].add(raa.pid(pid))

    def close(sw, k):      # spelled word ~ spelled surname: 'van wassemer'; 'van iddeki' (the start)
        r = SequenceMatcher(None, sw, k).ratio() if abs(len(k) - len(sw)) <= 4 else 0
        return r >= NEAR_RATIO or (len(sw) >= 6 and sw[:3] == k[:3] and r >= 0.7) or (len(k) > len(sw) and k.startswith(sw))

    def fitting(w):
        sw = spell(w)
        return set().union(*(ps for k, ps in sur.items() if close(sw, k)))

    def sits(p, d):
        if raa.in_sg(p, d):
            return "an SG term (RAA)"
        ds = days_by.get(p, [])
        i = bisect_left(ds, d - pd.Timedelta(days=NEAR_DAYS))
        return f"rows within {NEAR_DAYS} days" if i < len(ds) and ds[i] <= d + pd.Timedelta(days=NEAR_DAYS) else ""

    def bare_share(p, d):
        f = ok[(ok["pid"] == p) & (ok["j"].between(d.year - VOTE_YEARS, d.year + VOTE_YEARS))]
        return (f["form"].map(lambda s: len(words(s)) == 1).mean()) if len(f) else None

    fams = [spell(f) for f in (a.family or [])]
    out, rows_out = [], []
    for g in G.to_dict("records"):
        name = [w for w in words(g["form"]) if not VAN.match(w)]      # 'vau', 'ven', 'wwan': a mangled 'van'
        ws = [w for w in name if len(w) >= 4]
        if len(ws) != 1 or len(name) != 1:
            continue
        if fams and not any(close(spell(ws[0]), f) for f in fams):
            continue
        if g["form"] in (a.skip or []):
            continue
        cur = raa.pid(g["current_id"])
        cands = fitting(ws[0]) - {cur}
        picks = []
        for r in R[R["key"] == g["key"]].itertuples(index=False):
            d = r.t
            sit = {p: sits(p, d) for p in cands if raa.alive(p, d) is True}
            sit = {p: w for p, w in sit.items() if w and p not in on_day.get(d, set())}
            why = ""
            if len(sit) > 1:
                sh = {p: bare_share(p, d) for p in sit}
                bare = [p for p, v in sh.items() if v is not None and v >= BARE_SHARE]
                if len(bare) == 1 and all(v is not None and v < 1 - BARE_SHARE for p, v in sh.items() if p != bare[0]):
                    why = (f"; {len(sit)} sat then, he is the one written without a lordship "
                           f"({sh[bare[0]]:.0%} of his rows ±{VOTE_YEARS} years)")
                    sit = {bare[0]: sit[bare[0]]}
            p = next(iter(sit)) if len(sit) == 1 else None
            picks.append((str(int(float(r.src_row))), d, p, (f"{sit[p]} that day" + why) if p else ""))
        if not picks or any(p is None for _, _, p, _ in picks):
            continue
        men = Counter(p for _, _, p, _ in picks)
        main_ = men.most_common(1)[0][0]
        out.append({"key": g["key"], "form": g["form"], "rows": len(picks), "first": g["first"], "last": g["last"],
                    "current": g["current_name"], "chosen_id": str(main_), "chosen": raa.label(main_),
                    "men": len(men), "basis": picks[0][3] if len(men) == 1 else "per row",
                    "suggestion": g["suggestion"]})
        rows_out += [{"key": g["key"], "src_row": s, "date": f"{d:%Y-%m-%d}", "chosen_id": str(p),
                      "chosen": raa.label(p), "basis": b} for s, d, p, b in picks]
    D, Rw = pd.DataFrame(out), pd.DataFrame(rows_out)
    if D.empty:
        print("nothing settled")
        return 0
    print(D[["form", "rows", "first", "last", "current", "chosen", "men", "basis"]].to_markdown(index=False))
    print(f"\nsettled: {len(D)} groups, {int(D['rows'].sum())} rows")
    out_csv = ROOT / "review" / "near_form_choices_1705_1795.csv"
    Rw.to_csv(out_csv, index=False)
    print(f"per row: {out_csv.relative_to(ROOT)}")
    if not a.write:
        print("dry run: nothing written (use --write)")
        return 0
    if (REST.parent / f"~${REST.name}").exists():
        sys.exit("the review-the-rest sheet is open in Excel; close it first")
    today = dt.date.today()
    marks = {}
    for r in D.itertuples(index=False):
        note = (f"rule n (near form): {r.basis if r.men == 1 else 'per row, see near_form_choices_1705_1795.csv'}"
                f" (user 2026-12-23: mangled names decidable; {today:%Y-%m-%d})")
        marks[r.key] = ("accept", note, "") if r.chosen_id == r.suggestion and r.men == 1 else ("other", note, r.chosen_id)
    print(f"marked {rr.mark_many(REST, marks)} groups")
    multi = set(D.loc[D["men"] > 1, "key"])
    if multi:
        print(f"row choices: {rr.mark_rows(REST, dict(zip(Rw.loc[Rw['key'].isin(multi), 'src_row'], Rw.loc[Rw['key'].isin(multi), 'chosen_id'])))}")
    return rr.apply(REST, rr.WS, today.strftime("%Y%m%d"), True)


def plausible(a) -> int:
    """The rest, unreviewed (user, 2026-12-23: "i have no time to review the rest, so assign the most plausable. you
    can do it, mark it as unsure"). Per open group, and per group marked keep whose man was a child or dead then
    (keep used as 'leave it'): candidates are the group's list, everyone the form names (by_name) and everyone whose
    surname fits a name word of the form (spelling folded, as in near), alive and 18+ on all the days. Ranked by
    the share of the days in the SG (RAA), then the share of the days with rows of his own within NEAR_DAYS, then the
    name fit; the top one when he ranks strictly first (and has SG days or own rows). Written as accept/other with
    a note that starts "unsure:"; groups without a clear first stay as they are."""
    from bisect import bisect_left
    from difflib import SequenceMatcher
    from collections import defaultdict
    from add_raa_evidence import Raa, attested_days, words
    raa = Raa()
    raa.extend_by_attendance(attested_days(raa, a.date))
    raa.build_index()
    G = pd.read_excel(REST, sheet_name="groups", dtype=str).fillna("")
    R = pd.read_excel(REST, sheet_name="rows", dtype=str).fillna("")
    days_of = R.assign(t=pd.to_datetime(R["date"])).groupby("key")["t"].agg(lambda s_: sorted(set(s_))).to_dict()
    f = fine_rows(a.date).dropna(subset=["day"])
    f = f[f["type"] == "ok"]
    f["pid"] = [raa.pid(i) for i in f["delegate_id"]]
    days_by = f.dropna(subset=["pid"]).groupby("pid")["day"].apply(lambda s_: sorted(set(s_))).to_dict()
    sur = defaultdict(set)
    for pid in raa.p.index:
        for k in words(raa.p.at[pid, "geslachtsnaam"]):
            sur[spell(k)].add(raa.pid(pid))

    def by_surname(w):
        sw = spell(w)
        return set().union(*(ps for k, ps in sur.items()
                             if abs(len(k) - len(sw)) <= 4 and SequenceMatcher(None, sw, k).ratio() >= NEAR_RATIO))

    def own_rows(p, d):
        ds = days_by.get(p, [])
        i = bisect_left(ds, d - pd.Timedelta(days=NEAR_DAYS))
        return i < len(ds) and ds[i] <= d + pd.Timedelta(days=NEAR_DAYS)

    def impossible(pid, days):
        return pid is not None and any(raa.alive(pid, d) is False for d in days)

    todo = []
    for g in G.to_dict("records"):
        days = days_of.get(g["key"], [])
        if not days:
            continue
        if g["verdict"] == "" or (g["verdict"] == "keep" and impossible(raa.pid(g["current_id"]), days)):
            todo.append((g, days))
    today = dt.date.today()
    marks, rows_out = {}, []
    for g, days in todo:
        if g["form"] in (a.skip or []):
            continue
        cur = raa.pid(g["current_id"])
        name = [w for w in words(g["form"]) if len(w) >= 4 and not VAN.match(w)]
        if not name:
            continue
        ids = {int(c["id"]) for c in parse_candidates(g["candidates"])} | set(raa.by_name(g["form"]))
        for w in name:
            ids |= by_surname(w)
        ids = {raa.pid(i) for i in ids if raa.pid(i)}
        if cur is not None and impossible(cur, days):
            ids.discard(cur)
        fit = [p for p in ids if all(raa.alive(p, d) is True for d in days)]
        if not fit:
            continue
        def given(p):        # a given name written in the form ('hendrick van essen') that fits his
            r = raa.person(p)
            vn = [spell(w) for w in re.split(r"[\s.]+", str(r["voornaam"] if r is not None else "")) if len(w) >= 4]
            return int(any(SequenceMatcher(None, spell(w), v).ratio() >= 0.8 for w in words(g["form"]) for v in vn))
        sc = {p: (given(p), round(sum(raa.in_sg(p, d) for d in days) / len(days), 2),
                  round(sum(own_rows(p, d) for d in days) / len(days), 2),
                  name_score(raa, p, g["form"])[0]) for p in fit}
        ranked = sorted(fit, key=lambda p: sc[p], reverse=True)
        top = ranked[0]
        if (len(ranked) > 1 and sc[ranked[1]] == sc[top]) or (sc[top][1] == 0 and sc[top][2] == 0):
            continue
        nxt = f"; next {raa.label(ranked[1])} {sc[ranked[1]]}" if len(ranked) > 1 else "; no other candidate"
        why = (f"unsure: the most plausible, not reviewed: {raa.label(top)} ({'given name fits, ' if sc[top][0] else ''}"
               f"SG {sc[top][1]:.0%} of the days, own rows {sc[top][2]:.0%}, name fit {sc[top][3]}){nxt} "
               f"(user 2026-12-23; {today:%Y-%m-%d})")
        if g["verdict"] == "keep":
            why += f"; was marked keep, but {raa.label(cur)} cannot have sat then"
        marks[g["key"]] = ("accept", why, "") if str(top) == g["suggestion"] else ("other", why, str(top))
        rows_out.append({"form": g["form"], "rows": int(g["rows"]), "first": g["first"], "was": g["verdict"] or "open",
                         "now": g["current_name"], "plausible": raa.label(top), "score": sc[top], "next": nxt[2:]})
    D = pd.DataFrame(rows_out)
    left = len(todo) - len(D)
    print(D.to_markdown(index=False) if len(D) else "none")
    print(f"\nassigned {len(D)} groups ({int(D['rows'].sum()) if len(D) else 0} rows); left as they are: {left} groups")
    if not a.write:
        print("dry run: nothing written (use --write)")
        return 0
    if (REST.parent / f"~${REST.name}").exists():
        sys.exit("the review-the-rest sheet is open in Excel; close it first")
    print(f"marked {rr.mark_many(REST, marks)} groups")
    return rr.apply(REST, rr.WS, today.strftime("%Y%m%d"), True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("calibrate", "choose", "apply", "categories", "near", "plausible"):
        s = sub.add_parser(name)
        s.add_argument("--date", default="20261222_recovered")
        s.add_argument("--out", type=Path, default=OUT)
        if name == "plausible":
            s.add_argument("--write", action="store_true")
            s.add_argument("--skip", nargs="*", help="forms left open (the name fits too loosely)")
        if name == "near":
            s.add_argument("--write", action="store_true")
            s.add_argument("--family", nargs="*", help="only forms that fit these surnames (e.g. wassenaer iddekinge)")
            s.add_argument("--skip", nargs="*", help="forms left open (the user's call)")
        if name in ("apply", "categories"):
            s.add_argument("--write", action="store_true")
            s.add_argument("--only", choices=["unwarned", "all"], default="unwarned",
                           help="unwarned: the choices without a name warning (default)")
    a = ap.parse_args(argv)
    return {"calibrate": calibrate, "choose": choose, "apply": apply, "categories": categories, "near": near, "plausible": plausible}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
