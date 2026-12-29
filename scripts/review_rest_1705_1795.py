# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl", "tabulate"]
# ///
"""Review sheet for the problem rows that are left after the automatic recovery: one decision per
(current person, written form), with RAA candidates (user, 2026-12-22: "clean the stray patterns and build
the sheet").

Input: ``1705_1795/audit/<DATE>/remaining_problems_rows.parquet`` (``remaining_problems_1705_1795.py``; the
written forms there are already cleaned, ``clean_form``) and the build's attendance parquet (for the days).
Only rows whose person is dead, under 18 or outside the hypothetical life; rows without any life data are
not here (nothing shows they are wrong; they need life years, not a row decision).

Per group (person + cleaned form):
  rows, cum_share   the group's rows and the running share of all problem rows (groups sorted by rows;
                    the top 100 groups hold about 90%)
  current           the person now on the rows: name, life, RAA SG terms
  vote              a second-round vote (the same form within ±2 years, ≥5 rows, ≥60%, alive and adult),
                    where there is one
  candidates        RAA persons whose surname or heerlijkheid fits the form (``add_raa_evidence.Raa``:
                    particles left out, ≥0.85) and who are alive and 18+ on the group's days (recorded life,
                    else the hypothetical life: first office −34, −44 for an SG member; last office +22),
                    with the share of the days on which they are alive and sit in the SG per the RAA (which
                    lacks many Holland and Zeeland SG terms: no SG term is a reason to look, not a verdict).
                    Best first: SG share, then alive share. Up to five, the current person left out.
  periods           a person+form is split into periods by the choice per day (a long group mixes
                    generations): the day's vote; else the only fitting candidate alive who sits in the SG
                    that day; else, when nobody sits in the SG, the only one alive in any RAA office that
                    day ("office then"); else the only fitting candidate alive that day; else none. Days without a
                    choice between two days with the same choice take it. Key = person|form|first day.
  suggestion        the period's choice, with its basis; empty = "check".
  unseen deputies   candidates who are RAA SG deputies never seen attending (``raa_unseen_1705_1795.py``) and
                    in an SG term on the group's days, with the share of the days; ``suggestion_is_unseen_deputy``
                    says whether the suggestion is one: then the RAA has him sitting and nobody else is linked
                    to him (user, 2026-12-22: mark them).
  verdict           accept (the suggestion) / other (put the id in chosen_id) / keep (the current person is
                    right; the life data are wrong) / split (the group mixes persons: note it) / unsure

Tabs: groups (the decisions), rows (every row: src_row, date, written form as in the source and cleaned),
stray_forms (rows whose form had a formula, a year or a day heading in it: the 1795 "praeside den burger"
rows are correctly identified, user), pattern_lists (persons whose pattern lists in the person table hold
such text: those lists do not drive the bake, but would mislead any matching on them), id_collisions
(``republic_add_*`` ids that name another person in uq than in the build), added_delegates (per added
delegate: rows, years, forms, SG appointments in the resolutions for the surname, those that no RAA person
explains first), merge_added (pairs of added delegates that share a written form or a surname: "evident:
same surname" or "blind: only the pattern"; verdict merge / apart / unsure, into_id). Groups whose form
has only a short surname (≤3 letters: hop, van eck) are marked "short surname, check extra": such names
Groups whose form fits several surnames (among the candidates and the current person) are marked
"confusable names a / b, check extra". Short surnames are matched on the surname only, never on heerlijkheden: exactly, or one edit away (HTR misreadings) when
the data already link that form to the person on rows that are fine. short_names lists, per 3-letter
surname that a problem form hits, every form equal to it or one edit away, with whom the build links it to.

Keeps verdict, chosen_id and note by key when rebuilt (backup first). Refuses while Excel has the file open.

Run: ``uv run --with openpyxl scripts/review_rest_1705_1795.py --date 20261222_recovered``   (build)
     ``… --date 20261222_recovered --mark KEY … --verdict accept --note "…"``   (a decision given outside the sheet)
     ``… --date 20261222_recovered --apply [--write]``   (accept -> suggestion, other -> chosen_id, into
     the worksheet's corrections.json, source ``review_rest``; backup; log 1705_1795/corrections/review_rest_<date>.csv)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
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
sys.path.insert(0, str(Path(__file__).parent))
import remaining_problems_1705_1795 as rp  # noqa: E402

WS = local_path("worksheet")
SHEET = ROOT / "review" / "review_rest_1705_1795.xlsx"
RAA = "http://127.0.0.1:5173/personen/"
VERDICTS = ["accept", "other", "keep", "split", "unsure"]
HUMAN = ["verdict", "chosen_id", "note"]
PROBLEMS = ["dead", "under_18", "hyp_outside"]
STRAY = re.compile(r"praeside|praesentibus|burger|\d|vr[yi]j?heid")


def life_str(born, died, hb, hd) -> str:
    if pd.notna(born) or pd.notna(died):
        return f"{'' if pd.isna(born) else int(born)}–{'' if pd.isna(died) else int(died)}"
    if pd.notna(hb):
        return f"hyp {int(hb)}–{'' if pd.isna(hd) else int(hd)}"
    return "?"


def short_index(raa) -> dict[str, set[int]]:
    """3-letter surname keys (Hop, van Eck, …), which ``Raa.build_index`` leaves out (it keeps ≥4). Matched
    exactly and on the surname only, not on heerlijkheden: a short key would catch every estate with it."""
    from add_raa_evidence import words
    idx: dict[str, set[int]] = {}
    for pid in raa.p.index:
        c = raa.canon.get(int(pid), int(pid))
        for k in words(raa.p.at[pid, "geslachtsnaam"]):
            if len(k) == 3:
                idx.setdefault(k, set()).add(c)
    return idx


def one_edit(a: str, b: str) -> bool:
    """Levenshtein distance exactly 1."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i + (len(a) == len(b)):] == b[i + 1:]


def short_variants(short: dict, linked: dict | None, form: str) -> dict[int, str]:
    """HTR variants of short surnames: a word of the form one edit away from a 3-letter surname key counts
    for a person with that surname only if the data already link this form to him on rows that are fine
    (``linked``: form -> {person: rows}). Returns {person: "variant of <key>, linked in n rows"}."""
    from add_raa_evidence import words
    out = {}
    if not linked:
        return out
    seen = linked.get(form, {})
    for w in words(form):
        if not 2 <= len(w) <= 4:
            continue
        for k, ps in short.items():
            if one_edit(w, k):
                for c in ps:
                    n = seen.get(str(c), 0)
                    if n:
                        out[c] = f"HTR variant of {k}, linked to him in {n} fine rows"
    return out


def by_name(raa, short: dict, form: str, linked: dict | None = None) -> set[int]:
    from add_raa_evidence import words
    return (set(raa.by_name(form)) | set().union(*[short.get(w, set()) for w in words(form) if len(w) == 3])
            | set(short_variants(short, linked, form)))


def rank_candidates(raa, form: str, days: list[pd.Timestamp], current, short: dict | None = None,
                    linked: dict | None = None) -> list[dict]:
    """RAA persons whose name fits the form and who are alive (18+) on at least one of the days."""
    cur = raa.pid(current)
    out = []
    for c in (by_name(raa, short, form, linked) if short is not None else raa.by_name(form)):
        if c == cur:
            continue
        alive = [raa.alive(c, d) for d in days]
        if not any(alive):
            continue
        sg = [raa.in_sg(c, d) for d in days]
        off = [in_office(raa, c, d) for d in days]
        out.append({"id": c, "alive": sum(bool(a) for a in alive) / len(days), "sg": sum(sg) / len(days),
                    "office": sum(off) / len(days),
                    "label": raa.label(c), "sg_terms": raa.sg_terms_text(c)})
    return sorted(out, key=lambda r: (-r["sg"], -r["alive"], r["id"]))


def suggest(vote_id, vote_txt, cands: list[dict]) -> tuple[str, str]:  # kept for the tests of the rule
    if vote_id:
        return str(vote_id), f"vote {vote_txt}"
    full = [c for c in cands if c["alive"] == 1]
    sg = [c for c in full if c["sg"] > 0]
    if len(sg) == 1:
        return str(sg[0]["id"]), "only candidate alive on every day with an SG term then"
    if len(full) == 1:
        return str(full[0]["id"]), "only candidate alive on every day (no SG term in the RAA)"
    return "", f"check: {len(full)} candidates alive on every day, {len(cands)} on some"


def confusable(raa, cands: list[dict], current, current_name, form: str = "") -> list[str]:
    """The distinct surnames among the candidates (they all fit the form) and the current person if his
    name fits the form too (van Essen / van Lynden tot Ressen; van Lynden / van Leyden: user, 2026-12-22).
    More than one: the form fits several families, so the group needs an extra look."""
    s = {main_surname(raa.p.at[c["id"], "geslachtsnaam"]) for c in cands if c["id"] in raa.p.index}
    cur = str(current_name or "").split(",")[0]
    pid = raa.pid(current) if str(current).isdigit() else None
    if cur and (not form or (pid is not None and raa.name_fits(pid, form))):
        s.add(main_surname(cur))
    s = sorted(x for x in s if x)
    out: list[str] = []        # spellings one edit apart (Nagel / Nagell, Esse / Essen) are one name
    for x in s:
        if not any(x == y or one_edit(x, y) for y in out):
            out.append(x)
    return out


def main_surname(name) -> str:
    """The first surname word without particles and without the lordship ("Essen tot Schaffelaar" -> essen)."""
    from add_raa_evidence import words
    w = words(re.split(r"\s(?:tot|van)\s", f" {str(name or '').strip()} ", maxsplit=1)[0] or str(name or ""))
    return w[0] if w else ""


_OFFICES: dict[tuple, list[tuple[pd.Timestamp, pd.Timestamp]]] = {}


def in_office(raa, pid, day: pd.Timestamp) -> bool:
    """The person holds any RAA office that day (``Raa.career``: an open end counts one year)."""
    k = (id(raa), pid)
    if k not in _OFFICES:
        c = raa.career(pid)
        _OFFICES[k] = list(zip(c["start"], c["end"])) if len(c) else []
    return any(b <= day <= e for b, e in _OFFICES[k])


def unseen_deputies(raa, x: pd.DataFrame) -> dict[int, list]:
    """RAA SG deputies (``raa_coverage_1705_1795.deputy_terms``) with a term in 1705–1795 who are never linked on
    a row without a life problem (``raa_unseen_1705_1795.py``): pid -> their terms [begin, end, …]."""
    from raa_coverage_1705_1795 import deputy_terms
    good = {str(raa.pid(p)) if str(p).isdigit() else str(p)
            for p in x.loc[~x["type"].isin(PROBLEMS), "delegate_id"].astype(str).unique()}
    out = {}
    for pid, ts in deputy_terms(raa).items():
        ts = [t_ for t_ in ts if t_[1].year >= 1705 and t_[0].year <= 1795]
        if ts and str(pid) not in good:
            out[pid] = ts
    return out


def terms_text(ts: list) -> str:
    return ", ".join(f"{t_[0].year}-{t_[1].year}{' extra' if t_[3] else ''}" for t_ in ts)


def in_term_share(unseen: dict, pid, days: list) -> float:
    """Share of the days on which this unseen deputy is in one of his SG terms (0 if he is no unseen deputy)."""
    ts = unseen.get(pid)
    if not ts or not days:
        return 0.0
    return sum(any(b <= d <= e for b, e, *_ in ts) for d in days) / len(days)


def day_choice(cands: list[dict], raa, day: pd.Timestamp, vote) -> str:
    """Who the form means on one day: the vote of that day's rows; else the only candidate alive who sits
    in the SG that day; else (nobody in the SG) the only candidate alive who holds any RAA office that day
    (the RAA lacks many Holland and Zeeland SG terms: van Riemsdijk 13586, Gecommitteerde Raden 1789–1795,
    user 2026-12-22); else the only candidate alive that day; else ''."""
    if vote:
        return f"{vote}"
    alive = [c["id"] for c in cands if raa.alive(c["id"], day)]
    sg = [c for c in alive if raa.in_sg(c, day)]
    if len(sg) == 1:
        return str(sg[0])
    office = [c for c in alive if in_office(raa, c, day)]
    if not sg and len(office) == 1:
        return str(office[0])
    if len(alive) == 1:
        return str(alive[0])
    return ""


def segments(days: list[pd.Timestamp], choice: list[str]) -> tuple[list[tuple[int, int]], list[str]]:
    """Runs of days with the same choice; an empty day between two equal choices takes that choice."""
    ch = list(choice)
    for i in range(1, len(ch) - 1):
        if ch[i] == "":
            j = i
            while j < len(ch) and ch[j] == "":
                j += 1
            if j < len(ch) and i > 0 and ch[i - 1] == ch[j]:
                for k in range(i, j):
                    ch[k] = ch[j]
    out, s = [], 0
    for i in range(1, len(ch) + 1):
        if i == len(ch) or ch[i] != ch[s]:
            out.append((s, i))
            s = i
    return out, ch


def groups(audit: Path, ws: Path, raa) -> dict[str, pd.DataFrame]:
    x = pd.read_parquet(audit / "remaining_problems_rows.parquet")
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{audit.name}.parquet",
                        columns=["src_row", "m", "d", "lowerpattern"])
    x = x.merge(b, on="src_row", how="left", suffixes=("", "_b"))
    x["date"] = [f"{j:04d}-{m:02d}-{d:02d}" for j, m, d in zip(x["j"], x["m"], x["d"])]
    p = x[x["type"].isin(PROBLEMS)].copy()
    short = short_index(raa)
    unseen = unseen_deputies(raa, x)
    prov = f"raa_unseen (build {audit.name}, {dt.date.today():%Y-%m-%d})"
    ok = x[(x["type"] == "ok") & (x["form"] != "")]
    linked: dict[str, dict[str, int]] = {}
    for (f, pid), n in ok.groupby(["form", "delegate_id"]).size().items():
        linked.setdefault(f, {})[str(raa.pid(pid) or pid)] = int(n)
    p["pf"] = p["delegate_id"].astype(str) + "|" + p["form"]
    p["key"] = ""
    total = len(p)
    rows = []
    # split each person+form into periods with the same choice per day (a long group mixes generations)
    seg_of, seg_choice = {}, {}
    for pf, g in p.groupby("pf", sort=False):
        cid, form = g["delegate_id"].iloc[0], g["form"].iloc[0]
        dstr = sorted(set(g["date"]))
        days = [pd.Timestamp(s) for s in dstr]
        cands = rank_candidates(raa, form, days, cid, short, linked) if form else []
        vd = g[g["recover_vote"].fillna(False).astype(bool)].groupby("date")["vote_id"].first().to_dict()
        choice = [day_choice(cands, raa, d, vd.get(s)) for d, s in zip(days, dstr)]
        segs, filled = segments(days, choice)
        for a0, a1 in segs:
            seg_choice[f"{pf}|{dstr[a0]}"] = filled[a0]
            for s in dstr[a0:a1]:
                seg_of[(pf, s)] = f"{pf}|{dstr[a0]}"
    p["key"] = [seg_of[(pf, s)] for pf, s in zip(p["pf"], p["date"])]
    for key, g in p.groupby("key", sort=False):
        cid = g["delegate_id"].iloc[0]
        form = g["form"].iloc[0]
        days = [pd.Timestamp(s) for s in sorted(set(g["date"]))]
        v = g.loc[g["recover_vote"].fillna(False).astype(bool)]
        vote_id = v["vote_id"].mode().iloc[0] if len(v) == len(g) else None   # a vote decides a whole period only
        vote_txt = ""
        if vote_id is not None:
            vote_txt = f"{int(v['vote_n'].min())}/{int(v['vote_total'].max())} rows"
        cands = rank_candidates(raa, form, days, cid, short, linked) if form else []
        sug = seg_choice[key]
        if vote_id is not None and str(vote_id) == sug:
            basis = f"vote {vote_txt}"
        elif sug:
            c = next((c for c in cands if str(c["id"]) == sug), None)
            if c is None:
                basis = "vote on some days"
            elif c["sg"] == 0 and c["office"] > 0:
                basis = (f"office then (no SG term in the RAA): the only fitting candidate in an RAA office "
                         f"({c['office']:.0%} of the days, alive {c['alive']:.0%})")
            else:
                basis = f"day by day the only fitting candidate (in the SG {c['sg']:.0%}, alive {c['alive']:.0%} of the days)"
        else:
            full = [c for c in cands if c["alive"] == 1]
            basis = f"check: {len(full)} candidates alive on every day, {len(cands)} on some"
        from add_raa_evidence import words
        short_name = bool(form) and (not [w for w in words(form) if len(w) >= 4]
                                     or bool(short_variants(short, linked, form)))
        if short_name:
            basis = "short surname, check extra: " + basis
        names = confusable(raa, cands, cid, g["fullname"].dropna().iloc[0] if g["fullname"].notna().any() else "", form)
        if len(names) > 1:
            basis = f"confusable names {' / '.join(names)}, check extra: " + basis
        r0 = g.iloc[0]
        rows.append({
            "key": key, "rows": len(g), "form": form,
            "written_as": "; ".join(g["form_raw"].value_counts().index[:2]) if g["form_cleaned"].any() else "",
            "first": g["date"].min(), "last": g["date"].max(),
            "problem": ", ".join(f"{k} {n}" for k, n in g["type"].value_counts().items()),
            "decided_by": ", ".join(f"{k} {n}" for k, n in g["source"].value_counts().head(3).items()),
            "current_id": cid, "current_name": r0["fullname"],
            "current_life": life_str(r0["born"], r0["died"], r0["hyp_born"], r0["hyp_died"]),
            "current_sg": raa.sg_terms_text(raa.pid(cid)) if str(cid).isdigit() else "",
            "raa_current": (f"{RAA}{cid}", "RAA") if str(cid).isdigit() else "",
            "suggestion": sug,
            "suggestion_name": (raa.label(int(sug)) if sug.isdigit() else sug) if sug else "",
            "basis": basis,
            "raa_suggestion": (f"{RAA}{sug}", "RAA") if sug.isdigit() else "",
            "candidates": " || ".join(f"{c['id']} {c['label']} [SG {c['sg']:.0%}, alive {c['alive']:.0%}; "
                                      f"{c['sg_terms']}]" for c in cands[:5]),
            "n_candidates": len(cands),
            "unseen_deputy_in_term": "; ".join(
                f"{c['id']} {c['label']} ({share:.0%} of the days; RAA SG deputy {terms_text(unseen[c['id']])}) [{prov}]"
                for c in cands if (share := in_term_share(unseen, c["id"], days)) > 0),
            "suggestion_is_unseen_deputy": (
                f"yes, {in_term_share(unseen, int(sug), days):.0%} of the days; RAA SG deputy "
                f"{terms_text(unseen[int(sug)])}, never seen on rows without a life problem [{prov}]"
                if sug.isdigit() and in_term_share(unseen, int(sug), days) > 0 else ""),
        })
    G = pd.DataFrame(rows).sort_values(["rows", "key"], ascending=[False, True], kind="stable").reset_index(drop=True)
    G["cum_share"] = (G["rows"].cumsum() / total).round(3)
    for h in HUMAN:
        G[h] = ""
    G = G[HUMAN + ["rows", "cum_share", "form", "written_as", "first", "last", "problem", "current_id",
                   "current_name", "current_life", "current_sg", "raa_current", "suggestion", "suggestion_name",
                   "basis", "suggestion_is_unseen_deputy", "raa_suggestion", "unseen_deputy_in_term", "candidates",
                   "n_candidates", "decided_by", "key"]]
    R = p[["key", "src_row", "date", "lowerpattern", "form", "delegate_id", "type", "source"]] \
        .rename(columns={"lowerpattern": "written", "delegate_id": "current_id", "type": "problem"}) \
        .sort_values(["key", "src_row"]).reset_index(drop=True)
    sf = x[x["form_cleaned"].fillna(False).astype(bool)]
    S = (sf.groupby(["lowerpattern", "form", "delegate_id", "fullname"], dropna=False)
         .agg(rows=("src_row", "size"), first=("date", "min"), last=("date", "max"),
              problem=("type", lambda s: ", ".join(sorted(set(s))))).reset_index()
         .rename(columns={"lowerpattern": "written", "form": "cleaned", "delegate_id": "current_id"})
         .sort_values(["first", "written"]).reset_index(drop=True))
    return {"groups": G, "rows": R, "stray_forms": S, "short_names": short_tab(x, raa, short),
            **pattern_tabs(ws, audit), **add_tabs(x, raa)}


def short_tab(x: pd.DataFrame, raa, short: dict) -> pd.DataFrame:
    """Per 3-letter surname that a short problem form hits (all its words ≤4 letters, particles left out:
    "hop", "van eck"): every short form in the build equal to it or one edit away (HTR misreadings), one line
    per form, with the persons the build links it to. A one-edit form is kept only when the build links it to
    someone with that surname (the evidence that it is a variant); a surname only when one of its forms has
    problem rows."""
    from add_raa_evidence import words
    fw = {f: words(f) for f in x["form"].dropna().unique() if f}
    is_short = {f: bool(ws) and all(len(w) <= 4 for w in ws) for f, ws in fw.items()}
    prob = {f for f in set(x.loc[x["type"].isin(PROBLEMS), "form"].dropna()) if is_short.get(f)}
    near = lambda w, k: w == k or one_edit(w, k)
    keys = sorted({k for k in short for f in prob for w in fw[f] if near(w, k)})
    out = []
    for k in keys:
        for f in sorted(f for f, ws in fw.items() if is_short[f] and any(near(w, k) for w in ws)):
            g = x[x["form"] == f]
            n_prob = int(g["type"].isin(PROBLEMS).sum())
            per = g.groupby("delegate_id").agg(n=("src_row", "size"), name=("fullname", "first")) \
                   .sort_values("n", ascending=False)
            to_k = [i for i, r in per.iterrows() if main_surname(str(r["name"] or "").split(",")[0]) == k]
            if k not in fw[f] and not to_k:      # a one-edit form counts only with linking evidence
                continue
            out.append({"surname": k, "raa_persons": len(short[k]), "form": f, "exact": k in fw[f],
                        "rows": len(g), "problem_rows": n_prob,
                        "linked_to_this_surname": int(per.loc[to_k, "n"].sum()) if to_k else 0,
                        "years": f"{int(g['j'].min())}–{int(g['j'].max())}",
                        "linked_to": "; ".join(f"{i} {r['name'] if isinstance(r['name'], str) else ''} ({r['n']})"
                                               for i, r in per.head(4).iterrows())})
    S = pd.DataFrame(out, columns=["surname", "raa_persons", "form", "exact", "rows", "problem_rows",
                                   "linked_to_this_surname", "years", "linked_to"])
    keep = set(S.loc[S["problem_rows"] > 0, "surname"])
    return S[S["surname"].isin(keep)].reset_index(drop=True)


def pattern_tabs(ws: Path, audit: Path) -> dict[str, pd.DataFrame]:
    per = rp.persons_table(ws)
    out = []
    for r in per.itertuples(index=False):
        for col in ("pattern", "patterns"):
            v = getattr(r, col, None)
            if not isinstance(v, str):
                continue
            bad = [e for e in v.split(";") if e.strip() and STRAY.search(rp.fold(e))]
            if bad:
                out.append({"person_id": r.cons_id_str, "name": r.fullname, "list": col, "stray": len(bad),
                            "of": len([e for e in v.split(";") if e.strip()]),
                            "cleaned": "; ".join(sorted({rp.clean_form(e) for e in bad} - {""})),
                            "examples": " | ".join(e.strip()[:80] for e in bad[:3])})
    P = pd.DataFrame(out, columns=["person_id", "name", "list", "stray", "of", "cleaned", "examples"])
    P.to_csv(audit / "person_patterns_stray.csv", index=False)
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{audit.name}.parquet",
                        columns=["delegate_id", "fullname"])
    n = b["delegate_id"].value_counts()
    bk = b.drop_duplicates("delegate_id").set_index("delegate_id")["fullname"]
    uq = per.set_index("cons_id_str")["fullname"]
    C = pd.DataFrame([{"id": i, "name_in_uq": uq[i], "name_in_build": bk[i], "rows": int(n[i])}
                      for i in bk.index if i in uq.index and isinstance(bk[i], str) and bk[i]
                      and rp.surname_words(uq[i])[:1] != rp.surname_words(bk[i])[:1]],
                     columns=["id", "name_in_uq", "name_in_build", "rows"])
    C["note"] = "the build takes the name from new_delegates.json; uq has another person under this id"
    return {"pattern_lists": P.sort_values(["stray", "person_id"], ascending=[False, True]), "id_collisions": C}


def add_tabs(x: pd.DataFrame, raa) -> dict[str, pd.DataFrame]:
    """The added delegates (republic_add_*): what the build has, appointments in the SG resolutions, and
    pairs that share a written form or a surname (merge proposals). Ids got lost along the way, so one man may
    stand under several ids; where only the pattern links them the call is blind (user, 2026-12-22)."""
    from add_raa_evidence import credentials, fold, words
    a = x[x["delegate_id"].astype(str).str.startswith("republic_add_")]
    out = []
    forms_of: dict[str, set[str]] = {}
    for pid, g in a.groupby("delegate_id"):
        fc = g["form"].value_counts()
        forms_of[pid] = {f for f, n in fc.items() if f}
        name = g["fullname"].dropna().iloc[0] if g["fullname"].notna().any() else ""
        sur = {fold(w) for w in words(str(name).split(",")[0]) if len(fold(w)) >= 3} | \
              {w for f in fc.index[:2] for w in words(f) if len(w) >= 4}
        y0, y1 = int(g["j"].min()), int(g["j"].max())
        cr = credentials(raa, sur, y0 - 3, y1) if sur else []
        free = [c for c in cr if c["person"] is None]
        out.append({"id": pid, "name": name, "rows": len(g), "first": g["date"].min(), "last": g["date"].max(),
                    "life": life_str(g["born"].iloc[0], g["died"].iloc[0], g["hyp_born"].iloc[0], g["hyp_died"].iloc[0]),
                    "forms": "; ".join(f"{f} {n}" for f, n in fc.head(4).items()),
                    "appointments": len(cr), "appointments_no_raa_person": len(free),
                    "appointment_examples": " | ".join(f"{c['date']:%Y-%m-%d} {c['written']} ({c['id']})" for c in (free or cr)[:3]),
                    "note": ""})
    A = pd.DataFrame(out).sort_values(["rows", "id"], ascending=[False, True]).reset_index(drop=True) if out else pd.DataFrame()
    pairs = []
    ids = sorted(forms_of)
    info = A.set_index("id") if len(A) else None
    for i, p1 in enumerate(ids):
        for p2 in ids[i + 1:]:
            shared = forms_of[p1] & forms_of[p2]
            s1 = surname_set(info.at[p1, "name"]) if info is not None else set()
            s2 = surname_set(info.at[p2, "name"]) if info is not None else set()
            if not shared and not (s1 & s2):
                continue
            same = bool(s1 & s2)
            y1a, y1b = int(info.at[p1, "first"][:4]), int(info.at[p1, "last"][:4])
            y2a, y2b = int(info.at[p2, "first"][:4]), int(info.at[p2, "last"][:4])
            gap = max(0, max(y1a, y2a) - min(y1b, y2b))
            kind = ("blind: only the pattern" if not same else
                    "evident: same surname, years close" if gap <= 10 else
                    f"same surname, {gap} years apart: probably different men")
            pairs.append({"verdict": "", "into_id": "", "note": "",
                          "kind": kind,
                          "id_a": p1, "name_a": info.at[p1, "name"], "years_a": f"{info.at[p1, 'first'][:4]}–{info.at[p1, 'last'][:4]}",
                          "rows_a": int(info.at[p1, "rows"]),
                          "id_b": p2, "name_b": info.at[p2, "name"], "years_b": f"{info.at[p2, 'first'][:4]}–{info.at[p2, 'last'][:4]}",
                          "rows_b": int(info.at[p2, "rows"]), "shared_forms": "; ".join(sorted(shared))})
    M = pd.DataFrame(pairs, columns=["verdict", "into_id", "note", "kind", "id_a", "name_a", "years_a", "rows_a",
                                     "id_b", "name_b", "years_b", "rows_b", "shared_forms"])
    M["key"] = M["id_a"] + "|" + M["id_b"]
    return {"added_delegates": A, "merge_added": M}


def surname_set(name) -> set[str]:
    from add_raa_evidence import fold, words
    return {fold(w) for w in words(str(name or "").split(",")[0]) if len(fold(w)) >= 3}


def write_sheet(path: Path, tabs: dict[str, pd.DataFrame]) -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in tabs.items():
            df.map(lambda v: v[1] if isinstance(v, tuple) else v).to_excel(xw, sheet_name=name, index=False)
    wb = load_workbook(path)
    for name, df in tabs.items():
        sh = wb[name]
        sh.freeze_panes = "D2" if name == "groups" else "A2"
        for c in sh[1]:
            c.font = Font(bold=True)
        for j, col in enumerate(df.columns, 1):
            vals = df[col]
            for i, v in enumerate(vals, 2):
                if isinstance(v, tuple):
                    cell = sh.cell(row=i, column=j)
                    cell.hyperlink, cell.value = v
                    cell.font = Font(color="0563C1", underline="single")
            width = min(60, max(8, int(vals.astype(str).str.len().quantile(0.9)) + 2 if len(vals) else 8, len(col) + 2))
            sh.column_dimensions[sh.cell(row=1, column=j).column_letter].width = width
    sh = wb["groups"]
    dv = DataValidation(type="list", formula1='"' + ",".join(VERDICTS) + '"', allow_blank=True)
    sh.add_data_validation(dv)
    dv.add(f"A2:A{max(2, sh.max_row)}")
    for col in "ABC":
        for c in sh[col][1:]:
            c.fill = PatternFill("solid", fgColor="FFF2CC")
    if "merge_added" in wb.sheetnames:
        sh = wb["merge_added"]
        dv = DataValidation(type="list", formula1='"merge,apart,unsure"', allow_blank=True)
        sh.add_data_validation(dv)
        dv.add(f"A2:A{max(2, sh.max_row)}")
        for col in "ABC":
            for c in sh[col][1:]:
                c.fill = PatternFill("solid", fgColor="FFF2CC")
    wb.save(path)


def keep_human(G: pd.DataFrame, sheet: Path) -> tuple[pd.DataFrame, list[str]]:
    old = pd.read_excel(sheet, sheet_name="groups", dtype=str).fillna("")
    keep = old[(old[HUMAN] != "").any(axis=1)].set_index("key")[HUMAN]
    for h in HUMAN:
        G[h] = G["key"].map(keep[h]).fillna("")
    return G, sorted(set(keep.index) - set(G["key"]))


SOURCE_TAG = "review_rest"


def mark(sheet: Path, keys: list[str], verdict: str, note: str, chosen_id: str = "") -> int:
    """Set verdict and note of these groups in the workbook (a decision the user gave outside the sheet);
    backup first. Returns the number of groups marked."""
    wb = load_workbook(sheet)
    sh = wb["groups"]
    head = [c.value for c in sh[1]]
    ck, cv, cn = head.index("key") + 1, head.index("verdict") + 1, head.index("note") + 1
    cc = head.index("chosen_id") + 1
    n = 0
    for r in range(2, sh.max_row + 1):
        if sh.cell(r, ck).value in keys:
            sh.cell(r, cv).value, sh.cell(r, cn).value = verdict, note
            if chosen_id:
                sh.cell(r, cc).value = chosen_id
            n += 1
    bak = sheet.with_name(f"{sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
    bak.write_bytes(sheet.read_bytes())
    wb.save(sheet)
    return n


def mark_many(sheet: Path, marks: dict[str, tuple[str, str, str]]) -> int:
    """mark() for many groups at once, each with its own (verdict, note, chosen_id); one backup."""
    wb = load_workbook(sheet)
    sh = wb["groups"]
    head = [c.value for c in sh[1]]
    ck, cv, cn, cc = (head.index(h) + 1 for h in ("key", "verdict", "note", "chosen_id"))
    n = 0
    for r in range(2, sh.max_row + 1):
        k = sh.cell(r, ck).value
        if k in marks:
            v, note, cid = marks[k]
            sh.cell(r, cv).value, sh.cell(r, cn).value = v, note
            if cid:
                sh.cell(r, cc).value = cid
            n += 1
    bak = sheet.with_name(f"{sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
    bak.write_bytes(sheet.read_bytes())
    wb.save(sheet)
    return n


def mark_rows(sheet: Path, row_ids: dict[str, str]) -> int:
    """Set row_chosen_id on the rows tab (src_row -> person id), the column added when missing; one backup."""
    wb = load_workbook(sheet)
    sh = wb["rows"]
    head = [c.value for c in sh[1]]
    if "row_chosen_id" not in head:
        sh.cell(1, len(head) + 1).value = "row_chosen_id"
        head.append("row_chosen_id")
    cs, cc = head.index("src_row") + 1, head.index("row_chosen_id") + 1
    n = 0
    for r in range(2, sh.max_row + 1):
        v = sh.cell(r, cs).value
        k = str(int(float(v))) if v not in (None, "") else ""
        if k in row_ids:
            sh.cell(r, cc).value = row_ids[k]
            n += 1
    bak = sheet.with_name(f"{sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
    bak.write_bytes(sheet.read_bytes())
    wb.save(sheet)
    return n


def sheet_build(sheet: Path) -> str:
    """The build the sheet was made from (its info tab), for the provenance in the apply log."""
    try:
        return str(pd.read_excel(sheet, sheet_name="info").set_index("field").at["build", "value"])
    except (ValueError, KeyError):
        return ""


def apply(sheet: Path, ws: Path, date: str, write: bool) -> int:
    """accept -> the suggestion, other -> chosen_id, for every row of the group, into the worksheet's
    ``corrections.json`` (top layer), source ``review_rest``. An existing entry on a row is replaced and its
    from_id kept (the bake's from_id check). keep / split / unsure change nothing. Provenance (verdict, note,
    basis, the unseen-deputy marks, sheet and build) goes to the log, not into corrections.json: the app
    normalises entries to its five fields and would drop anything else on its next save."""
    G = pd.read_excel(sheet, sheet_name="groups", dtype=str).fillna("")
    R = pd.read_excel(sheet, sheet_name="rows", dtype=str).fillna("")
    v = G["verdict"].str.strip().str.lower()
    to = pd.Series([s if x == "accept" else (c.strip() if x == "other" else "")
                    for x, s, c in zip(v, G["suggestion"], G["chosen_id"])], index=G.index)
    bad = G[(v.isin(["accept", "other"])) & ~to.map(rp.is_person)]
    if len(bad):
        sys.exit(f"no valid person id for {len(bad)} groups: {list(bad['key'][:5])}")
    to_of = dict(zip(G.loc[to != "", "key"], to[to != ""]))
    rows = R[R["key"].isin(to_of)]
    # a choice per row (rows tab, row_chosen_id) overrides the group's: a group whose days hold different men
    # (the near-form step, rule_choice_1705_1795.py near)
    row_to = {}
    if "row_chosen_id" in R.columns:
        rc_ = rows[rows["row_chosen_id"].str.strip() != ""]
        bad = rc_[~rc_["row_chosen_id"].str.strip().map(rp.is_person)]
        if len(bad):
            sys.exit(f"no valid person id on {len(bad)} rows: {list(bad['src_row'][:5])}")
        row_to = dict(zip(rc_["src_row"], rc_["row_chosen_id"].str.strip()))
    if (ws / "correction_keys.json").exists() is False or \
            json.loads((ws / "correction_keys.json").read_text()).get("numbering") != "source_row":
        sys.exit("correction keys are not source rows")
    f = ws / "corrections.json"
    cur = json.loads(f.read_text())
    now = f"{date[:4]}-{date[4:6]}-{date[6:8]}T00:00:00"
    new = dict(cur)
    for r in rows.itertuples(index=False):
        k = str(int(float(r.src_row)))
        frm = cur[k].get("from_id", r.current_id) if isinstance(cur.get(k), dict) else r.current_id
        new[k] = {"to_id": row_to.get(r.src_row, to_of[r.key]), "from_id": frm, "name": None, "updated_at": now, "source": SOURCE_TAG}
    new = {k: new[k] for k in sorted(new, key=int)}
    replaced = sum(str(int(float(s))) in cur for s in rows["src_row"])
    print(f"groups {len(to_of)}, rows {len(rows)}, replacing {replaced} existing active entries")
    if not write:
        print("dry run: nothing written (use --write)")
        return 0
    bak = ws / f"corrections.bak_before_{SOURCE_TAG}_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    bak.write_bytes(f.read_bytes())
    log = ROOT / "1705_1795/corrections" / f"{SOURCE_TAG}_{date[:8]}.csv"
    info = G.set_index("key")
    prov_cols = [c for c in ("verdict", "note", "basis", "suggestion_is_unseen_deputy", "unseen_deputy_in_term")
                 if c in info.columns]
    out = rows.assign(to_id=[row_to.get(s_, to_of[k_]) for s_, k_ in zip(rows["src_row"], rows["key"])], sheet=sheet.name,
                      sheet_build=sheet_build(sheet), applied_on=date[:8])
    for c in prov_cols:
        out[c] = out["key"].map(info[c])
    if log.exists():   # earlier applies of the day: one table, columns aligned
        out = pd.concat([pd.read_csv(log, dtype=str), out.astype(str)], ignore_index=True) \
            .drop_duplicates("src_row", keep="last")         # a row applied again: its latest decision
    out.to_csv(log, index=False)
    f.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n")
    print(f"written; backup {bak.name}; log {log.relative_to(ROOT)}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True, help="build name: 20261222_recovered")
    ap.add_argument("--ws", type=Path, default=WS)
    ap.add_argument("--sheet", type=Path, default=SHEET)
    ap.add_argument("--mark", nargs="+", metavar="KEY", help="set verdict (--verdict) and --note of these groups")
    ap.add_argument("--verdict", default="accept", choices=VERDICTS)
    ap.add_argument("--note", default="")
    ap.add_argument("--chosen-id", default="", help="with --verdict other")
    ap.add_argument("--apply", action="store_true", help="accepted groups -> corrections.json (dry run without --write)")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    if (a.sheet.parent / f"~${a.sheet.name}").exists():
        sys.exit(f"{a.sheet.name} is open in Excel; close it first")
    if a.mark:
        print(f"marked {mark(a.sheet, a.mark, a.verdict, a.note, a.chosen_id)} groups {a.verdict}")
        return 0
    if a.apply:
        return apply(a.sheet, a.ws, a.date, a.write)
    from add_raa_evidence import Raa  # noqa: E402
    raa = Raa()
    raa.build_index()
    tabs = groups(ROOT / "1705_1795/audit" / a.date, a.ws, raa)
    if a.sheet.exists():
        tabs["groups"], lost = keep_human(tabs["groups"], a.sheet)
        try:
            old = pd.read_excel(a.sheet, sheet_name="merge_added", dtype=str).fillna("").set_index("key")
            for h in ("verdict", "into_id", "note"):
                tabs["merge_added"][h] = tabs["merge_added"]["key"].map(old[h]).fillna("")
        except ValueError:
            pass
        bak = a.sheet.with_name(f"{a.sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
        bak.write_bytes(a.sheet.read_bytes())
        print(f"kept human cells; {len(lost)} keys gone {lost[:5]}; backup {bak.name}")
    a.sheet.parent.mkdir(parents=True, exist_ok=True)
    tabs["info"] = pd.DataFrame({"field": ["build", "built_on", "script"],
                                 "value": [a.date, f"{dt.date.today():%Y-%m-%d}", "scripts/review_rest_1705_1795.py"]})
    write_sheet(a.sheet, tabs)
    r = subprocess.run([sys.executable, str(ROOT / "scripts/add_app_links.py"), str(a.sheet)], capture_output=True, text=True)
    print(r.stdout[-300:] or r.stderr[-300:])
    G = tabs["groups"]
    print(json.dumps({"sheet": str(a.sheet), "groups": len(G), "rows": int(G["rows"].sum()),
                      "with_suggestion": int((G["suggestion"] != "").sum()),
                      "rows_with_suggestion": int(G.loc[G["suggestion"] != "", "rows"].sum()),
                      "basis": G["basis"].str.split(":").str[0].str.replace(r"^vote .*", "vote", regex=True)
                      .value_counts().to_dict(),
                      **{k: len(v) for k, v in tabs.items() if k != "groups"}}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
