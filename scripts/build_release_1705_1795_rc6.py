#!/usr/bin/env python3
"""Build a 1705–1795 release from rc6's person ids (``docs/CHECK_1705_1795.md``: rc7 re-assigned 35,670 rows to
wrong persons; rc6, delegate-qa's bake with the approved corrections, has the right ones).

Inputs (read-only): rc6 ``attendance_long``; ``release/1705_1795/release_20260701/g_number_assignment.json``;
``release/final_release_20260701/delegates_1705_1795_20260701.json``; the president patch ops
(``president_18c_20260701.ops.parquet``) and the identity patch (``identity_g_id_patch.json``).

Steps:
0. ids that are the text of a correction record (a delegate-qa bake fault) become the record's innermost to_id.
   Then the obvious review reversals (``1705_1795/corrections/obvious_review_reversals.csv``, from
   ``check_review_reassignments_1705_1795.py``) put rows back on the code's person, by day and offsets.
   Rows whose id is in ``NO_PERSON_IDS`` are dropped: -20 marks the ZEx attendance ("prince van orange en
   nassau"), which is no delegate and gets no G number (user, 2026-12-22); ``not_a_name`` (a correction's to_id)
   marks a written form that is no name, such as text after the list (user, 2026-12-29). The ids stay in the bake
   for rebuilds.
1. **G per rc6 person** through ``g_number_assignment`` (cons_id_str → g_id). rc6 persons without a G (those rc7
   had replaced) take the G number release 1.0 gave them (``--frozen-release``, a fixed register: published
   numbers never move and are never given to another man; the build fails if one would be); only ids 1.0 had no
   number for get new ones, after 1.0's highest (``source = rc6_person``). 1.0 numbers with attendance that this
   build no longer uses go to ``retired_g_numbers.json`` with the G number now used for that man. Their delegate-table row comes
   from rc6's person columns. Men the bake has no person columns for (a correction brought them in) get name,
   life years and province from the RAA (``raa_details``); ``republic_add_*`` ids the name their source rows give
   and the province of the identical name in the worksheet's ``new_delegates.json``. The build fails on a
   delegate without a name; men without a province are counted in ``build_stats.json``.
2. **One row per (G, date)**: rc6 has persons twice on a day (a president row beside a delegate row, or two
   occurrences mapped to one person); they fold into one row (counted in the notes).
3. **Presidents**: rc6's own ``class = president`` rows first; then the president patch's two old18 recoveries
   (inline offsets, legacy identification), only on dates the rc6 track leaves without a president; then the
   identity patch's 120 reviewed ``assign_president`` operations, which win on their dates. One president per day.
   **3b. A president is an ordinary delegate of the same period** (user, 2026-12-29: "all presidents should map to
   ordinary delegates in the same periods"; ``president_to_ordinary``): a president who attends as an ordinary
   delegate within ``PRES_WINDOW`` days stays; else the one man of his family (first name word, particles left
   out) who does goes in his place: where the president row has a written form, the family member whose own
   forms it matches; else of one, him; of several, the one attending nearest the day (a tie stays and is listed);
   if none of the family does, the written form of an rc6 president row is matched against the forms of the men
   who do. Only men of the province whose week it is (weekly rotation) are candidates; a president of that
   province without a candidate stays; else the day loses its president mark. A person-day that only the moved president row made goes.
   **3c. One president per week** (``week_majority``): a day whose president differs from the man presiding on
   most of the week's days gets that man, unless the written forms are clearly different (below
   ``WEEK_FORM_MIN``); the identity review's assignments stay.
   **3d. The president in the list** (``first_in_list``): a day without president whose list opens with the
   week's man gets him as president (the parse missed the praeses marker).
   **3e. The president v14 reads** (``link_v14_names``, ``v14_presidents``): the name after PRAESIDE in v14's
   presence block (``--v14-presidents``, dates flagged ``agree``) is linked to the man whose ordinary-row forms of
   the period it matches, and that man is the day's president; the identity review's assignments stay where v14
   differs (listed); days without a linked v14 name keep steps 3–3d.
   Every change of 3b–3e is listed in ``president_remap_<DATE>.csv`` (``--report-dir``).
4. **Person fields** (name, life years, province, RAA_nr) from the delegate table per G; names with surplus
   spaces trimmed. Where that table names a man the rows do not fit, ``1705_1795/corrections/person_names.json``
   gives the man they are, with the source (user, 2026-12-29). Dates are ISO (``YYYY-MM-DD``), as in 1610–1630 (until 2026-12-23: ms since 1970). The
   delegates JSON lists only men with attendance (user, 2026-12-23).
5. **Splits** (``--splits``, before step 1): a row whose form holds two delegates run together gets the left man,
   and a copy the right man (``apply_splits``). Column ``split`` = 1 marks a person-day that exists only through
   such a copy (filter on it to count without splits).

Writes ``release/release_<DATE>_rc6/``: attendance and delegates JSON (the old release's layout),
``g_number_assignment.json`` (1.0's register + new), ``new_g_numbers.json`` (minted in this build),
``retired_g_numbers.json``, ``build_stats.json``, ``RELEASE_NOTES.md``. MANIFEST is not changed.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path, portable  # noqa: E402
RC6_DEFAULT = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.parquet"
OLD = ROOT / "release/final_release_20260701"
GNUM = ROOT / "release/1705_1795/release_20260701/g_number_assignment.json"
# marks for rows that are no person: dropped, counted per mark. -20: the ZEx attendance (user, 2026-12-22);
# not_a_name: the written form is no name, e.g. text after the list read as one (user, 2026-12-29)
NO_PERSON_IDS = frozenset({"-20", "not_a_name"})
PERSON_NAMES = ROOT / "1705_1795/corrections/person_names.json"  # name fixes per id, with source (user, 2026-12-29)
PRES_OPS = OLD / "president_18c_20260701.ops.parquet"
IDENT = OLD / "identity_g_id_patch.json"
V14_PRES = ROOT / "1705_1795/sources/v14_praeside_1705_1795.csv"   # step 3e (user, 2026-12-29)
REVERSALS = ROOT / "1705_1795/corrections/obvious_review_reversals.csv"
DATE_DEFAULT = "20261221"
PRES_WINDOW = 365         # days: "the same period" for a president's ordinary attendance (step 3b; user, 2026-12-29)
FORM_MIN, FORM_MARGIN = 0.8, 0.05
WEEK_FORM_MIN = 0.7       # step 3c: a day's form at least this alike to the week man's forms counts as his   # step 3b form match: best ratio, lead over the next man
ROTATION = ["Gelderland", "Holland", "Zeeland", "Utrecht", "Friesland", "Overijssel", "Groningen"]  # weekly chair
PARTICLES = {"van", "de", "der", "den", "tot", "ten", "ter", "du", "d", "la", "le", "thoe", "en", "het"}
FROZEN_DEFAULT = ROOT / "release/release_20261223_1705_1795"   # release 1.0 (DOI 10.5281/zenodo.25599630)


def year_or_q(v):
    n = pd.to_numeric(v, errors="coerce")
    return int(n) if pd.notna(n) else "?"


def raa_nr(cons: str):
    return int(cons) if cons.isdigit() else cons


EXTAB = local_path("raa_extab")
SG_INST = re.compile(r"^Staten-Generaal der Verenigde")


PROVINCES = {"Holland", "Zeeland", "Utrecht", "Friesland", "Overijssel", "Groningen", "Gelderland"}
PROVINCE_WORDS = [("Holland", "Holland"), ("Zeeland", "Zeeland"), ("Utrecht", "Utrecht"), ("Friesland", "Friesland"),
                  ("Overijssel", "Overijssel"), ("Groningen", "Groningen"), ("Ommelanden", "Groningen"),
                  ("Gelderland", "Gelderland"), ("Veluwe", "Gelderland"), ("Zutphen", "Gelderland"),
                  ("Nijmegen", "Gelderland")]


def province_in_name(inst_name) -> str | None:
    """The province an institution's name names (\"Gecommitteerde Raden van Holland …\"); none for the Generality
    colleges, which name none."""
    if not isinstance(inst_name, str):
        return None
    for w, p in PROVINCE_WORDS:
        if w in inst_name:
            return p
    return None


ABBRD = local_path("worksheet") / "abbrd.parquet"


def merged_ids() -> dict[str, str]:
    """Ids merged into another: the worksheet's ``remappings.json`` and the 1705–1795 RAA doubles
    (``raa_aliases/raa_doubles.csv``), chains resolved. Used only to name the successor of a retired G number."""
    m: dict[str, str] = {}
    rp = local_path("worksheet") / "remappings.json"
    if rp.exists():
        for e in json.loads(rp.read_text()):
            m[str(e["from_id"])] = str(e["to_id"])
    dp = ROOT / "raa_aliases/raa_doubles.csv"
    if dp.exists():
        d = pd.read_csv(dp, dtype=str)
        m |= dict(zip(d[d.period == "1705_1795"].alias_id, d[d.period == "1705_1795"].canonical_id))
    for k in list(m):
        seen = {k}
        while m[k] in m and m[k] not in seen:
            seen.add(m[k]); m[k] = m[m[k]]
    return m


def frisian_aliases(abbrd: Path = ABBRD) -> dict[str, str]:
    """Frisian double RAA ids: the low id -> the 20000+ id of the same person. Two numbers for one man (database
    conversion), the high record the improved one (user, 2026-12-27): an alias, not a merge of persons. Frisians
    only. Pairs from abbrd, which keeps each record's origin: ``divperioden_N`` (low id) and
    ``republiek_friezen_N`` (high id) with the same N are one regent (1,022 pairs; all with the same name and life
    years in the RAA, 2026-12-27). Low ids are still used here and there in the data (user)."""
    a = pd.read_parquet(abbrd, columns=["id_latest", "id_regent_orig"]).drop_duplicates()
    m = a.id_regent_orig.astype(str).str.extract(r"^(divperioden|republiek_friezen)_(\d+)$")
    a = a.assign(db=m[0], n=m[1]).dropna(subset=["db"])
    lo = a[a.db == "divperioden"].groupby("n").id_latest.agg(set)
    hi = a[a.db == "republiek_friezen"].groupby("n").id_latest.agg(set)
    return {str(next(iter(lo[n]))): str(next(iter(hi[n]))) for n in lo.index.intersection(hi.index)
            if len(lo[n]) == 1 and len(hi[n]) == 1}


def raa_details(ids: list[str], extab: Path = EXTAB, also: dict[str, list[str]] | None = None) -> dict[str, dict]:
    """Name, life years and province from the RAA (``extab.pkl``) for persons the bake has no person columns for:
    men a correction brought in straight from the RAA (found 2026-12-23: 85 ids, ~9,000 rows without a name).
    Life years only where the RAA has them (no hypothetical life). Province: the man's States General terms;
    otherwise the most frequent province among all his appointments; otherwise none. ``also``: further RAA ids of
    the same man (Frisian low ids) whose appointments count too; name and life years from the id itself.
    Since 2026-12-27 used for every new G number in the RAA, not only when the bake has no person columns: after a
    correction those columns still describe the row's first man (Verbrugge for Faber van Riemsdijk, Sloet tot de
    Hare for Bergsma)."""
    also = also or {}
    want = {int(i) for i in ids if str(i).isdigit()}
    extra = {int(j) for i in want for j in also.get(str(i), []) if str(j).isdigit()}
    if not want:
        return {}
    x = pd.read_pickle(extab)
    p = x["persoon"].set_index("id")
    inst = x["instelling"].set_index("id")["naam"]
    sg = set(inst[inst.str.match(SG_INST, na=False)].index)
    prov = x["provincie"].set_index("id")["naam"]
    gew = x["gewest"].set_index("id")["naam"]
    a = x["aanstelling"]
    a = a[a["persoon_id"].isin(want | extra)].copy()

    def where(t) -> str | None:
        v = gew.get(t.gewest_id) if pd.notna(t.gewest_id) else (prov.get(t.provincie_id) if pd.notna(t.provincie_id) else None)
        return v if v in PROVINCES else None   # not a later region ("Monden van de IJssel", "Noord-Brabant")

    a["pv"] = [where(t) for t in a.itertuples()]
    out = {}
    for i in sorted(want):
        if i not in p.index:
            continue
        r = p.loc[i]
        name = ", ".join(s for s in [str(r["geslachtsnaam"] or "").strip(),
                                     " ".join(str(v).strip() for v in [r["voornaam"], r["tussenvoegsel"]] if v and pd.notna(v))] if s)
        mine = a[a["persoon_id"].isin([i] + [int(j) for j in also.get(str(i), []) if str(j).isdigit()])]
        pv = mine.loc[mine["instelling_id"].isin(sg), "pv"].dropna()
        if pv.empty:
            pv = mine["pv"].dropna()
        if pv.empty:   # the RAA rarely codes the province on an appointment; the institution's name often has it
            pv = mine["instelling_id"].map(inst).map(province_in_name).dropna()
        out[str(i)] = {"delegate_name": name, "birth_year": year_or_q(r["geboortejaar"]),
                       "death_year": year_or_q(r["overlijdensjaar"]),
                       "provincie": pv.value_counts().index[0] if not pv.empty else None}
    return out


def resolve_id(v: str) -> str:
    """rc6 has some ids as the text of a correction record ("{'to_id': '13065', 'from_id': …}", sometimes nested):
    delegate-qa's bake wrote the rich correction format instead of its to_id. The innermost to_id is the person."""
    if not v.startswith("{"):
        return v
    m = re.search(r"'to_id': '([^']+)'", v)
    return m.group(1) if m else v


def apply_splits(r6: pd.DataFrame, path: Path | None) -> tuple[pd.DataFrame, dict]:
    """Rows whose written form holds two delegates run together (reviewed in ``split_view_1705_1795.py``; the user,
    2026-12-22: "i opted for 2 assignments to 1 row"): the row gets the left man (the split decision is later and
    more specific than a correction on that row), and a copy of it the right man (same day, offset and form).
    ``split_part`` 0 = no split, 1 = the left half, 2 = the added right half. The old ``staged_splits.json`` is
    not used: its keys point to the wrong rows (docs/BUILD_FROM_SOURCE_1705_1795.md)."""
    r6 = r6.copy()
    r6["split_part"] = 0
    st = {"file": portable(path) if path else None, "entries": 0, "rows_split": 0, "right_rows_added": 0,
          "entries_without_row": 0, "left_changed": 0}
    if not path:
        return r6, st
    sp = json.loads(Path(path).read_text())
    st["entries"] = len(sp)
    if not sp:
        return r6, st
    assert "src_row" in r6.columns, "splits need src_row in the attendance parquet"
    left = {int(k): resolve_id(str(v["left_id"])) for k, v in sp.items() if v.get("left_id")}
    right = {int(k): resolve_id(str(v["right_id"])) for k, v in sp.items() if v.get("right_id")}
    hit = r6.src_row.isin(set(left) | set(right))
    st["entries_without_row"] = len(set(left) | set(right)) - int(r6.loc[hit, "src_row"].nunique())
    new_left = r6.loc[hit, "src_row"].map(left)
    changed = new_left.notna() & (new_left != r6.loc[hit, "cons"])
    st["left_changed"] = int(changed.sum())
    r6.loc[hit & r6.src_row.isin(set(left)), "cons"] = r6.loc[hit & r6.src_row.isin(set(left)), "src_row"].map(left)
    r6.loc[hit, "split_part"] = 1
    dup = r6[hit & r6.src_row.isin(set(right))].copy()
    dup["cons"] = dup["src_row"].map(right)
    dup["split_part"] = 2
    st["rows_split"] = int(hit.sum())
    st["right_rows_added"] = len(dup)
    return pd.concat([r6, dup], ignore_index=True), st


def family(name) -> str:
    """First word of the surname part (before the comma), particles left out: 'Lynden tot de Parck, Casper' -> lynden."""
    words = [w for w in re.split(r"[\s,'.\-]+", str(name).split(",")[0].lower()) if w and w not in PARTICLES]
    return words[0] if words else ""


def week_province_finder(day_to_g: dict, prov_of: dict):
    """The province whose week it is (the chair goes round ``ROTATION`` by Saturday-ending week): the majority
    province of the given presidents that week, or else counted on from the nearest known week before and back
    from the nearest known week after (up to 4 weeks each) when the two agree. Returns a function date -> province
    or None."""
    votes: dict = {}
    for d, g in day_to_g.items():
        if prov_of.get(g) in ROTATION:
            votes.setdefault(pd.Period(d, "W-SAT"), []).append(prov_of[g])
    known = {k: max(set(v), key=v.count) for k, v in votes.items()}

    def week_prov(d):
        k = pd.Period(d, "W-SAT")
        if k in known:
            return known[k]
        before = next(((i, known[k - i]) for i in range(1, 5) if k - i in known), None)
        after = next(((j, known[k + j]) for j in range(1, 5) if k + j in known), None)
        if not (before and after):
            return None
        pa = ROTATION[(ROTATION.index(before[1]) + before[0]) % 7]   # counted on from the week before
        pb = ROTATION[(ROTATION.index(after[1]) - after[0]) % 7]     # counted back from the week after
        return pa if pa == pb else None
    return week_prov


def president_to_ordinary(pres_day: dict, pres_src: dict, ordinary: pd.DataFrame, pres_form: dict,
                          name_of: dict, life_of: dict | None = None,
                          window: int = PRES_WINDOW, prov_of: dict | None = None) -> tuple[dict, list[dict]]:
    """Step 3b. ``ordinary``: columns g, dt (datetime), form: one row per ordinary delegate occurrence.
    ``pres_form``: (g, date) -> written form of an rc6 president row; ``life_of``: g -> (birth, death) years
    or None (a man outside his life on the day is no candidate, nor does he stay). Returns the new date -> g map (a date
    without president is left out) and one record per president day that does not stay as it was.
    ``prov_of``: g -> province. The chair goes round the provinces by week (``ROTATION``); the province whose week
    it is comes from the presidents who stay that week (Saturday-ending weeks), or else is counted on from the
    nearest known week before and back from the nearest known week after (up to 4 weeks each), when they agree. A man of another province is no candidate (user, 2026-12-29: "check the province"); a
    president of the week's province for whom no candidate is found stays (``province_fits_kept``)."""
    from difflib import SequenceMatcher
    import numpy as np
    days = {g: np.sort(s.values) for g, s in ordinary.groupby("g").dt}
    fam_of = {g: family(name_of.get(g, "")) for g in days}
    by_fam: dict[str, list] = {}
    for g, f in fam_of.items():
        by_fam.setdefault(f, []).append(g)
    w = np.timedelta64(window, "D")

    def nearest(g, t):
        a = days.get(g)
        if a is None or not len(a):
            return None
        i = np.searchsorted(a, t)
        return min(abs(a[j] - t) for j in (i - 1, i) if 0 <= j < len(a))

    life_of = life_of or {}

    def alive(g, y):
        b, dd = life_of.get(g, (None, None))
        return not ((b is not None and y < b + 18) or (dd is not None and y > dd))

    ordi = ordinary.sort_values("dt").reset_index(drop=True)

    def form_scores(form, t, only):
        """Best likeness of ``form`` to each living man's ordinary forms within the period (``only``: these men)."""
        lo, hi = ordi.dt.searchsorted(t - w), ordi.dt.searchsorted(t + w, side="right")
        near = ordi.iloc[lo:hi]
        score: dict = {}
        for (c, fm) in set(zip(near.g, near.form)):
            if (only is not None and c not in only) or not alive(c, int(str(t)[:4])):
                continue
            score[c] = max(score.get(c, 0), SequenceMatcher(None, form, str(fm)).ratio())
        return score

    prov_of = prov_of or {}
    out, rep = {}, []
    stays = {}
    for d, g in pres_day.items():
        gap = nearest(g, np.datetime64(d))
        if gap is not None and gap <= w and alive(g, int(d[:4])):
            stays[d] = g
    week_prov = week_province_finder(stays, prov_of)

    for d, g in pres_day.items():
        t, y = np.datetime64(d), int(d[:4])
        if d in stays:
            out[d] = g
            continue
        wp = week_prov(d)
        rec = {"date": d, "source": pres_src.get(d), "from_g": g, "from_name": name_of.get(g),
               "form": pres_form.get((g, d)), "to_g": None, "to_name": None, "rule": None, "candidates": "",
               "week_province": wp, "from_province": prov_of.get(g)}
        f = family(name_of.get(g, ""))
        cand = {c: nearest(c, t) for c in by_fam.get(f, []) if c != g} if f else {}
        cand = {c: x for c, x in cand.items() if x is not None and x <= w and alive(c, y)
                and (wp is None or prov_of.get(c) == wp)}
        of_prov = {c for c, p in prov_of.items() if p == wp} if wp else None
        fam_pick = None
        if cand and rec["form"]:   # the form decides within the family (user, 2026-12-29)
            sc = form_scores(rec["form"], t, set(cand))
            top = sorted(sc.items(), key=lambda kv: -kv[1])[:2]
            if top and top[0][1] >= FORM_MIN and (len(top) == 1 or top[0][1] - top[1][1] >= FORM_MARGIN):
                fam_pick = top[0][0]
                rec["candidates"] = "|".join(f"{c}:{r:.2f}" for c, r in top)
        if fam_pick:
            rec |= {"to_g": fam_pick, "rule": "family_form"}
        elif len(cand) == 1:
            rec |= {"to_g": next(iter(cand)), "rule": "family"}
        elif len(cand) > 1:
            best = sorted(cand.items(), key=lambda kv: kv[1])
            rec["candidates"] = "|".join(c for c, _ in best)
            if best[0][1] < best[1][1]:
                rec |= {"to_g": best[0][0], "rule": "family_nearest"}
            else:
                rec |= {"to_g": g, "rule": "family_tie_kept"}
        elif rec["form"]:
            score = form_scores(rec["form"], t, of_prov)
            top = sorted(score.items(), key=lambda kv: -kv[1])[:2]
            rec["candidates"] = "|".join(f"{c}:{r:.2f}" for c, r in top)
            if top and top[0][1] >= FORM_MIN and (len(top) == 1 or top[0][1] - top[1][1] >= FORM_MARGIN):
                rec |= {"to_g": top[0][0], "rule": "form"}
        if not rec["to_g"]:
            if wp and prov_of.get(g) == wp and alive(g, y):
                rec |= {"to_g": g, "rule": "province_fits_kept"}
            else:
                rec["rule"] = "no_ordinary_delegate_mark_removed"
        if rec["to_g"]:
            out[d] = rec["to_g"]
            rec["to_name"] = name_of.get(rec["to_g"])
        rep.append(rec)
    return out, rep


def week_majority(pres_day: dict, pres_src: dict, form_by_date: dict, name_of: dict,
                  life_of: dict | None = None, min_like: float = WEEK_FORM_MIN) -> tuple[dict, list[dict]]:
    """Step 3c. A week almost always has one president (90 % of the weeks, 97 % of the president days, 2026-12-29).
    A day whose president differs from the man presiding on more than half of the week's president days (weeks
    ending Saturday) gets that man, unless the written forms are clearly different (user, 2026-12-29: "unless
    patterns are clearly different"): the day's form must be at least ``min_like`` alike to one of the week
    man's forms that week, or the day has no form. The identity review's assignments stay; the week man must be
    alive on the day. Returns the new date -> g map and one record per changed day."""
    from difflib import SequenceMatcher
    life_of = life_of or {}

    def alive(g, y):
        b, dd = life_of.get(g, (None, None))
        return not ((b is not None and y < b + 18) or (dd is not None and y > dd))

    weeks: dict = {}
    for d, g in pres_day.items():
        weeks.setdefault(pd.Period(d, "W-SAT"), []).append((d, g))
    out, rep = dict(pres_day), []
    for days in weeks.values():
        gs = [g for _, g in days]
        top = max(set(gs), key=gs.count)
        if gs.count(top) * 2 <= len(gs):
            continue
        top_forms = [form_by_date[d] for d, g in days if g == top and form_by_date.get(d)]
        for d, g in days:
            if g == top or pres_src.get(d) == "identity_review" or not alive(top, int(d[:4])):
                continue
            f = form_by_date.get(d)
            like = max((SequenceMatcher(None, f, x).ratio() for x in top_forms), default=None) if f else None
            if f and (like is None or like < min_like):
                continue
            out[d] = top
            rep.append({"date": d, "source": pres_src.get(d), "from_g": g, "from_name": name_of.get(g), "form": f,
                        "to_g": top, "to_name": name_of.get(top),
                        "rule": "week_form" if f else "week_no_form",
                        "candidates": f"{top}:{like:.2f}" if like is not None else ""})
    return out, rep


def first_in_list(pres_day: dict, first_of_day: dict, all_days, name_of: dict) -> tuple[dict, list[dict]]:
    """Step 3d. A sitting day without a president whose list opens with the man presiding on most of that week's
    president days: the parse missed the praeses marker, the first man is the president (user, 2026-12-29: "or
    the parsing was off"). ``first_of_day``: date -> G of the first ordinary row (by offset)."""
    weeks: dict = {}
    for d, g in pres_day.items():
        weeks.setdefault(pd.Period(d, "W-SAT"), []).append(g)
    top = {}
    for k, gs in weeks.items():
        m = max(set(gs), key=gs.count)
        if gs.count(m) * 2 > len(gs):
            top[k] = m
    out, rep = dict(pres_day), []
    for d in sorted(set(all_days) - set(pres_day)):
        m = top.get(pd.Period(d, "W-SAT"))
        if m and first_of_day.get(d) == m:
            out[d] = m
            rep.append({"date": d, "source": "list_order", "from_g": None, "from_name": None, "form": None,
                        "to_g": m, "to_name": name_of.get(m), "rule": "week_man_first_in_list", "candidates": ""})
    return out, rep


def norm_name(s) -> str:
    """Lower case, line-break hyphens joined, punctuation to spaces: 'Van Brantsen- burg.' -> 'van brantsenburg'."""
    s = re.sub(r"(\w)-\s+(\w)", r"\1\2", str(s).lower())
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


def link_v14_names(v14_by_date: dict, ordinary: pd.DataFrame, life_of: dict | None = None,
                   window: int = PRES_WINDOW) -> dict:
    """Step 3e, linking. The name v14 reads after PRAESIDE ("van Noortwyck") goes to the man whose ordinary-row
    forms within ``window`` days it matches best (the lists use the same names and lordships), at least
    ``FORM_MIN`` alike and ``FORM_MARGIN`` ahead of the next man, alive on the day. Returns date -> (g, likeness,
    runner-up) for the linked days."""
    from difflib import SequenceMatcher
    life_of = life_of or {}
    o = ordinary.assign(year=ordinary.dt.dt.year, nf=ordinary.form.map(norm_name))
    pairs = o.drop_duplicates(["g", "year", "nf"])[["g", "year", "nf", "dt"]]
    span = max(1, round(window / 365))
    by_year = {y: g for y, g in pairs.groupby("year")}
    cache: dict = {}
    out = {}
    for d, name in v14_by_date.items():
        n, y = norm_name(name), int(d[:4])
        if not n:
            continue
        if (n, y) not in cache:
            sub = pd.concat([by_year[k] for k in range(y - span, y + span + 1) if k in by_year])
            sc: dict = {}
            for g, f in zip(sub.g, sub.nf):
                b, dd = life_of.get(g, (None, None))
                if (b is not None and y < b + 18) or (dd is not None and y > dd):
                    continue
                sm = SequenceMatcher(None, n, f)
                if sm.real_quick_ratio() < FORM_MIN or sm.quick_ratio() < FORM_MIN:
                    sc.setdefault(g, 0.0)
                    continue
                sc[g] = max(sc.get(g, 0.0), sm.ratio())
            top = sorted(sc.items(), key=lambda kv: -kv[1])[:2]
            cache[(n, y)] = top
        top = cache[(n, y)]
        if top and top[0][1] >= FORM_MIN and (len(top) == 1 or top[0][1] - top[1][1] >= FORM_MARGIN):
            out[d] = (top[0][0], round(top[0][1], 2), f"{top[1][0]}:{top[1][1]:.2f}" if len(top) > 1 else "")
    return out


def v14_presidents(pres_day: dict, pres_src: dict, v14_by_date: dict, linked: dict,
                   name_of: dict, prov_of: dict | None = None) -> tuple[dict, list[dict], dict]:
    """Step 3e. The president v14 reads in the presence block decides the day (user, 2026-12-29: "build it on
    v14 for 1.2.0"): a linked v14 man replaces the president of steps 3–3d or fills a day without one; the
    identity review's assignments stay where v14 names another man (listed). Days v14 names no one, or whose
    name links to no man, keep steps 3–3d. Guard (user, 2026-12-29: "check the province"): where the week's
    province is known (from the days on which v14 and steps 3–3d agree) and the v14 man is of another province
    while the president of steps 3–3d is of the week's, the latter stays (listed): a bare family name such as
    "Bentinck" can link to the family's man of another province."""
    prov_of = prov_of or {}
    week_prov = week_province_finder({d: g for d, (g, _, _) in linked.items() if pres_day.get(d) == g}, prov_of)
    out, rep = dict(pres_day), []
    st = {"v14_days_with_name": len(v14_by_date), "v14_linked": len(linked), "agree": 0, "replaced": 0,
          "filled": 0, "identity_review_kept": 0, "other_province_kept": 0,
          "unlinked": len(set(v14_by_date) - set(linked))}
    for d, (g, like, runner) in linked.items():
        cur = pres_day.get(d)
        if cur == g:
            st["agree"] += 1
            continue
        rec = {"date": d, "source": "v14", "from_g": cur, "from_name": name_of.get(cur), "form": v14_by_date[d],
               "to_g": g, "to_name": name_of.get(g), "candidates": f"{g}:{like}|{runner}"}
        if cur is not None and pres_src.get(d) == "identity_review":
            st["identity_review_kept"] += 1
            rep.append(rec | {"to_g": cur, "to_name": name_of.get(cur), "rule": "v14_differs_identity_review_kept"})
            continue
        wp = week_prov(d) if cur is not None else None
        if wp and prov_of.get(g) != wp and prov_of.get(cur) == wp:
            st["other_province_kept"] += 1
            rep.append(rec | {"to_g": cur, "to_name": name_of.get(cur), "rule": "v14_other_province_kept",
                              "week_province": wp})
            continue
        out[d] = g
        st["filled" if cur is None else "replaced"] += 1
        rep.append(rec | {"rule": "v14_fills" if cur is None else "v14_replaces"})
    return out, rep, st


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--attendance-long",
        type=Path,
        default=RC6_DEFAULT,
        help="consolidated attendance parquet (default: MANIFEST rc6)",
    )
    ap.add_argument("--date", default=DATE_DEFAULT, help="release date YYYYMMDD: file names and built_on (default %(default)s)")
    ap.add_argument("--out", type=Path, default=None, help="output folder (default release/release_<date>_rc6)")
    ap.add_argument("--splits", type=Path, default=None,
                    help="reviewed splits (worksheet splits_reviewed.json from split_view_1705_1795.py): "
                         "src_row -> {left_id, right_id}; default none")
    ap.add_argument("--new-delegates", default=str(local_path("worksheet") / "new_delegates.json"),
                    help="the worksheet's added persons (province by identical name for republic_add_* ids)")
    ap.add_argument("--person-names", type=Path, default=PERSON_NAMES,
                    help="name, life and province per id where the person table names a man the rows do not fit")
    ap.add_argument("--frozen-release", type=Path, default=FROZEN_DEFAULT,
                    help="published release whose G numbers are fixed (default: release 1.0)")
    ap.add_argument("--pres-window", type=int, default=PRES_WINDOW,
                    help="days around a president day for his ordinary attendance (step 3b; default %(default)s)")
    ap.add_argument("--v14-presidents", type=Path, default=V14_PRES,
                    help="the PRAESIDE line per sitting from v14 (scripts/v14_presidents_1705_1795.py; step 3e)")
    ap.add_argument("--report-dir", type=Path, default=None,
                    help="folder for president_remap_<DATE>.csv (step 3b; default the output folder)")
    args = ap.parse_args()
    DATE = args.date
    OUT = args.out or ROOT / "release" / f"release_{DATE}_rc6"
    rc6_path = args.attendance_long
    stats: dict = {"attendance_long": str(rc6_path.relative_to(ROOT)) if rc6_path.is_relative_to(ROOT)
                   else str(rc6_path)}
    r6 = pd.read_parquet(rc6_path)
    r6["date"] = pd.to_datetime(dict(year=r6.j, month=r6.m, day=r6.d)).dt.strftime("%Y-%m-%d")
    r6["cons"] = r6.delegate_id.astype(str).map(resolve_id)
    stats["rc6_rows_with_correction_record_as_id"] = int(r6.delegate_id.astype(str).str.startswith("{").sum())
    rev = pd.read_csv(REVERSALS, dtype={"from_id": str, "to_id": str})
    key = ["j", "m", "d", "offset", "end"]
    n = len(r6)
    r6 = r6.merge(rev[key + ["from_id", "to_id"]].drop_duplicates(key + ["from_id"]), on=key, how="left")
    assert len(r6) == n, "a reversal key matches more than one rc6 row"
    hit = r6.to_id.notna() & (r6.cons == r6.from_id)
    r6.loc[hit, "cons"] = r6.loc[hit, "to_id"]
    r6 = r6.drop(columns=["from_id", "to_id"])
    stats["obvious_review_reversals_applied"] = int(hit.sum())
    r6, stats["splits"] = apply_splits(r6, args.splits)
    drop = r6.cons.isin(NO_PERSON_IDS)
    stats["rows_dropped_no_person_id"] = {c: int((r6.cons == c).sum()) for c in sorted(NO_PERSON_IDS)}
    r6 = r6[~drop].reset_index(drop=True)
    gnum = json.load(open(GNUM))
    c2g = {str(g["cons_id_str"]): g["g_id"] for g in gnum}
    persons = pd.DataFrame(json.load(open(OLD / "delegates_1705_1795_20260701.json")))

    # 0. Frisian double RAA ids: rows of the low id go to the high id (one man, two numbers). The high id keeps its
    # own G number; if it has none, it takes the low id's, and that person row gets the high id's RAA details.
    alias = frisian_aliases()
    low_in = sorted(set(r6.cons) & set(alias))
    retarget = {}
    for lo in low_in:
        hi = alias[lo]
        if hi not in c2g and lo in c2g:
            c2g[hi] = c2g[lo]
            retarget[c2g[lo]] = hi
    moved = int(r6.cons.isin(low_in).sum())
    r6["cons"] = r6.cons.map(lambda c: alias.get(c, c))
    low_of = {}
    for lo, hi in alias.items():
        low_of.setdefault(hi, []).append(lo)
    if retarget:
        det = raa_details(sorted(set(retarget.values())), also=low_of)
        for g, hi in retarget.items():
            ix = persons.index[persons.id == g]
            for k, v in (det.get(hi, {}) | {"RAA_nr": raa_nr(hi)}).items():
                persons.loc[ix, k] = v
    stats["frisian_aliases"] = {"pairs_in_raa": len(alias), "low_ids_in_rows": len(low_in),
                                "rows_moved_to_high_id": moved,
                                "g_numbers_retargeted_to_high_id": len(retarget)}

    # 1. G numbers for rc6 persons without one: release 1.0's number if it gave one, else a new one after its highest
    frozen = json.load(open(args.frozen_release / "g_number_assignment.json"))
    f_c2g = {str(g["cons_id_str"]): g["g_id"] for g in frozen}
    f_g2c = {g["g_id"]: str(g["cons_id_str"]) for g in frozen}
    missing = sorted(set(r6.cons) - set(c2g), key=lambda c: (not c.isdigit(), int(c) if c.isdigit() else 0, c))
    top = max(int(g["g_id"][1:]) for g in frozen + gnum)
    minted = 0
    new_g = []
    first = r6.drop_duplicates("cons").set_index("cons")
    # persons the bake has no person columns for (they came in through a correction): RAA details; for ids not
    # in the RAA (republic_add_*), the name the source rows give most often, no life years, no province
    empty = [c for c in missing if pd.isna(first.at[c, "fullname"])]
    raa = raa_details(missing, also=low_of)   # every new G in the RAA: the bake's person columns may be stale
    src_name = (r6[r6.cons.isin(empty)].groupby("cons")["delegate_name"]
                .agg(lambda s: s.dropna().value_counts().index[0] if s.notna().any() else None))
    nd_p = Path(args.new_delegates) if args.new_delegates else None
    nd_prov = {}
    if nd_p and nd_p.exists():   # the worksheet's added persons: province by identical name
        for d in json.loads(nd_p.read_text()):
            if d.get("fullname") and d.get("provincie"):
                nd_prov.setdefault(" ".join(str(d["fullname"]).split()), set()).add(d["provincie"])
    filled = {"from_raa": 0, "from_source_name": 0, "province_from_new_delegates": 0, "without_province": []}
    for c in missing:
        if c in f_c2g:
            g = f_c2g[c]
        else:
            minted += 1
            g = f"G{top + minted:06d}"
            new_g.append({"cons_id_str": c, "g_id": g, "source": "rc6_person"})
        c2g[c] = g
        p = first.loc[c]
        row = {"id": g, "delegate_name": p.fullname, "birth_year": year_or_q(p.birth_year),
               "death_year": year_or_q(p.death_year), "provincie": p.provincie, "RAA_nr": raa_nr(c)}
        if c in raa:
            row |= raa[c]
            filled["from_raa"] += 1
        elif c in empty and src_name.get(c):
            pv = nd_prov.get(" ".join(str(src_name[c]).split()), set())
            row |= {"delegate_name": src_name[c], "birth_year": "?", "death_year": "?",
                    "provincie": next(iter(pv)) if len(pv) == 1 else None}
            filled["from_source_name"] += 1
            filled["province_from_new_delegates"] += len(pv) == 1
        if not row["provincie"] or pd.isna(row["provincie"]):
            filled["without_province"].append(c)
        persons.loc[len(persons)] = row
    stats["new_g_person_details"] = filled
    stats["new_g_numbers"] = len(new_g)
    stats["g_numbers_from_frozen_release"] = len(missing) - len(new_g)
    stats["rows_of_new_g_persons"] = int(r6.cons.isin(missing).sum())
    r6["g"] = r6.cons.map(c2g)
    # a published number stays with its man: same id, or the Frisian high id of 1.0's low id
    used = r6.drop_duplicates("g").set_index("g").cons
    moved_g = {g: (f_g2c[g], c) for g, c in used.items() if g in f_g2c and f_g2c[g] != c and alias.get(f_g2c[g]) != c}
    assert not moved_g, f"release 1.0 G numbers on another id: {list(moved_g.items())[:5]} ({len(moved_g)})"

    # 2. one row per (G, date)
    grp = r6.groupby(["g", "date"])
    kinds = grp["class"].agg(lambda s: "+".join(sorted(s)))
    stats["rc6_rows"] = len(r6)
    stats["person_days_with_two_delegate_occurrences"] = int(kinds.str.count("delegate").gt(1).sum())
    stats["person_days_with_president_and_delegate_row"] = int((kinds.str.contains("president")
                                                                & kinds.str.contains("delegate")).sum())
    base = kinds.reset_index()[["g", "date"]]
    base["president"] = 0
    # split = 1: the person-day exists only through the right-hand half of a split row
    only_split = grp["split_part"].agg(lambda s: int((s == 2).all()))
    base["split"] = [int(only_split.get((g, d), 0)) for g, d in zip(base.g, base.date)]
    stats["split_person_days"] = int(base["split"].sum())
    if stats["splits"]["right_rows_added"]:
        stats["splits"]["right_rows_folded_into_existing_person_day"] = \
            stats["splits"]["right_rows_added"] - stats["split_person_days"]
    idx = {(g, d): i for i, (g, d) in enumerate(zip(base.g, base.date))}

    def ensure(g: str, d: str) -> int:
        if (g, d) not in idx:
            idx[(g, d)] = len(base)
            base.loc[len(base)] = {"g": g, "date": d, "president": 0, "split": 0}
            stats["inserted_rows"] = stats.get("inserted_rows", 0) + 1
        return idx[(g, d)]

    # name fixes first: ids whose person row names a man the rows do not fit get the name, life years and province
    # of the man they are (``--person-names``, each with its source); step 3b and step 4 use them
    fixes = json.load(open(args.person_names)) if args.person_names and args.person_names.exists() else []
    stats["person_names_applied"] = []
    for f in fixes:
        hit = persons.RAA_nr.astype(str) == f["cons_id_str"]
        assert hit.sum() == 1, f"person-names: {f['cons_id_str']} matches {int(hit.sum())} person rows"
        for k in ("delegate_name", "birth_year", "death_year", "provincie"):
            persons[k] = persons[k].astype(object)
            persons.loc[hit, k] = f[k]
        stats["person_names_applied"].append(f["cons_id_str"])
    persons["delegate_name"] = persons.delegate_name.map(lambda v: " ".join(v.split()) if isinstance(v, str) else v)

    # 3. presidents
    pres_day: dict[str, str] = {}
    pres_src: dict[str, str] = {}
    for g, d in r6[r6["class"] == "president"][["g", "date"]].drop_duplicates().itertuples(index=False):
        if d in pres_day and pres_day[d] != g:
            stats["rc6_days_with_two_presidents"] = stats.get("rc6_days_with_two_presidents", 0) + 1
            continue
        pres_day[d] = g
        pres_src[d] = "rc6"
    stats["president_days_rc6"] = len(pres_day)
    ops = pd.read_parquet(PRES_OPS)
    rec = ops[ops.source != "attendance_long_rc6"]
    used = skipped = 0
    for o in rec.itertuples(index=False):
        if o.date in pres_day:
            skipped += 1
            continue
        pres_day[o.date] = o.g_id
        pres_src[o.date] = "old18_recovery"
        used += 1
    stats["president_days_from_old18_recovery"] = used
    stats["old18_recovery_ops_skipped_rc6_has_president"] = skipped
    ident = json.load(open(IDENT))["apply_operations"]
    over = 0
    for o in ident:
        if o["op"] == "assign_president":
            over += pres_day.get(o["date"]) != o["g_id"]
            pres_day[o["date"]] = o["g_id"]
            pres_src[o["date"]] = "identity_review"
    stats["identity_review_assignments"] = sum(o["op"] == "assign_president" for o in ident)
    stats["identity_review_changed_president"] = over
    # 3b. a president is an ordinary delegate of the same period
    ordinary = r6[r6["class"] == "delegate"][["g", "date", "lowerpattern"]].rename(columns={"lowerpattern": "form"})
    ordinary = ordinary.assign(dt=pd.to_datetime(ordinary.date))
    pr = r6[r6["class"] == "president"]
    # the form without the trailing "paers" / "praeses" the lists add to the president
    pres_form = {(g, d): re.sub(r"[\s,.]*(paers|praeses|praes)\.?$", "", f).strip()
                 for g, d, f in zip(pr.g, pr.date, pr.lowerpattern) if isinstance(f, str)}
    name_of = dict(zip(persons.id, persons.delegate_name))
    num = lambda v: int(v) if pd.notna(pd.to_numeric(v, errors="coerce")) else None  # noqa: E731
    life_of = {g: (num(b), num(d)) for g, b, d in zip(persons.id, persons.birth_year, persons.death_year)}
    before = dict(pres_day)
    pres_day, rep = president_to_ordinary(pres_day, pres_src, ordinary, pres_form, name_of, life_of,
                                          args.pres_window, dict(zip(persons.id, persons.provincie)))
    # 3c. one president per week, unless the forms are clearly different
    form_by_date = {}
    for d, f in zip(pr.date, pr.lowerpattern):
        if isinstance(f, str) and d not in form_by_date:
            form_by_date[d] = re.sub(r"[\s,.]*(paers|praeses|praes)\.?$", "", f).strip()
    pres_day, rep_wk = week_majority(pres_day, pres_src, form_by_date, name_of, life_of)
    stats["president_week_majority"] = pd.Series([r["rule"] for r in rep_wk]).value_counts().to_dict() if rep_wk else {}
    # 3d. a day without president whose list opens with the week's man: the parse missed the praeses marker
    od = r6[r6["class"] == "delegate"].sort_values(["date", "offset"]).drop_duplicates("date")
    pres_day, rep_first = first_in_list(pres_day, dict(zip(od.date, od.g)), set(r6.date), name_of)
    stats["president_first_in_list"] = len(rep_first)
    # 3e. the president v14 reads in the presence block (PRAESIDE line) decides the day
    rep_v14 = []
    if args.v14_presidents and args.v14_presidents.exists():
        v14 = pd.read_csv(args.v14_presidents, dtype=str)
        v14 = v14[(v14.date_flag == "agree") & v14.name.notna() & v14.date.isin(set(r6.date))]
        by_date = v14.groupby("date").name.agg(lambda s: s.value_counts().index[0]
                                              if s.value_counts().iloc[0] * 2 > len(s) else None).dropna().to_dict()
        linked = link_v14_names(by_date, ordinary, life_of, args.pres_window)
        pres_day, rep_v14, stats["president_v14"] = v14_presidents(pres_day, pres_src, by_date, linked, name_of,
                                                                    dict(zip(persons.id, persons.provincie)))
        stats["president_v14"]["file"] = portable(args.v14_presidents)
        for d in linked:
            if pres_day.get(d) == linked[d][0]:
                pres_src[d] = "v14"
    rep = rep + rep_wk + rep_first + rep_v14
    rep_df = pd.DataFrame(rep, columns=["date", "source", "from_g", "from_name", "from_province", "week_province",
                                        "form", "to_g", "to_name", "rule", "candidates"])
    stats["president_to_ordinary"] = {
        "window_days": args.pres_window, "president_days_checked": len(before),
        "stay": len(before) - int((~rep_df.rule.str.startswith(("week_", "v14_"))).sum()),   # step 3b only
        "by_rule": rep_df.rule.value_counts().to_dict(),
        "by_source_and_rule": {f"{k[0]}|{k[1]}": int(v) for k, v in rep_df.groupby(["source", "rule"]).size().items()}}
    # person-days that only a president row made, whose president moved away, go
    gone = [(b, d) for d, b in before.items() if pres_day.get(d) != b and kinds.get((b, d)) == "president"]
    drop_ix = [idx[k] for k in gone if k in idx]
    base = base.drop(index=drop_ix).reset_index(drop=True)
    idx = {(g, d): i for i, (g, d) in enumerate(zip(base.g, base.date))}
    stats["president_to_ordinary"]["person_days_removed_with_moved_president_row"] = len(drop_ix)
    rdir = args.report_dir or OUT
    rdir.mkdir(parents=True, exist_ok=True)
    rep_df.to_csv(rdir / f"president_remap_{DATE}.csv", index=False)
    for d, g in pres_day.items():
        base.at[ensure(g, d), "president"] = 1
    stats["president_rows"] = int(base.president.sum())

    # 4. person fields per G (the name fixes ran before step 3b, which needs the right names)
    pt = persons.drop_duplicates("id").set_index("id")
    unknown = sorted(set(base.g) - set(pt.index))
    assert not unknown, f"G without a person row: {unknown[:5]}"
    base = base.sort_values(["date", "g"]).reset_index(drop=True)
    out = pd.DataFrame({"id": base.g, "delegate_name": base.g.map(pt.delegate_name),
                        "birth_year": base.g.map(pt.birth_year), "death_year": base.g.map(pt.death_year),
                        "provincie": base.g.map(pt.provincie), "date": base.date, "delegate": 1,
                        "president": base.president.astype(int), "RAA_nr": base.g.map(pt.RAA_nr),
                        "split": base.split.astype(int)})
    nameless = sorted(set(out.loc[out.delegate_name.isna() | (out.delegate_name.astype(str).str.strip() == ""), "id"]))
    assert not nameless, f"delegates without a name: {nameless[:10]} ({len(nameless)})"
    stats["rows_without_province"] = int(out.provincie.isna().sum())
    stats["persons_without_province"] = sorted(set(out.loc[out.provincie.isna(), "id"]))
    assert not out.duplicated(["id", "date"]).any()
    assert out[out.president == 1].groupby("date").size().max() == 1
    stats["release_rows"] = len(out)
    stats["sitting_days"] = int(base.date.nunique())
    stats["sitting_days_without_president"] = int(base.date.nunique() - len(pres_day))

    OUT.mkdir(parents=True, exist_ok=True)
    out.to_json(OUT / f"attendance_1705_1795_{DATE}.json", orient="records", indent=2)
    persons = persons.drop_duplicates("id")
    keep = persons.id.isin(set(out.id))   # only delegates with attendance (user, 2026-12-23)
    stats["delegates"] = int(keep.sum())
    stats["delegates_dropped_without_attendance"] = int((~keep).sum())
    persons = persons[keep]
    # 1.0 numbers with attendance that this build does not use: which number the man has now
    f_att = {d["id"] for d in json.load(open(next(args.frozen_release.glob("delegates_1705_1795_*.json"))))}
    retired = []
    merged = merged_ids()
    for g in sorted(f_att - set(out.id)):
        c = f_g2c.get(g)
        succ = c2g.get(alias.get(c, c)) if c else None
        succ = succ if succ in set(out.id) else None
        via_merge = False
        if succ is None and c in merged:   # the id was merged into another (remappings.json, RAA doubles)
            m = c2g.get(alias.get(merged[c], merged[c]))
            if m in set(out.id):
                succ, via_merge = m, True
        why = ("frisian_low_id" if c in alias else "frisian_high_id_uses_low_id_g" if c in low_of
               else "merged_id" if via_merge else "no_rows" if succ is None else "other")
        retired.append({"g_id": g, "cons_id_str": c, "successor_g_id": succ, "reason": why})
    stats["retired_g_numbers"] = pd.Series([r["reason"] for r in retired]).value_counts().to_dict() if retired else {}
    stats["frozen_release"] = str(args.frozen_release.relative_to(ROOT)) if args.frozen_release.is_relative_to(ROOT) \
        else str(args.frozen_release)
    persons.to_json(OUT / f"delegates_1705_1795_{DATE}.json", orient="records", indent=2, force_ascii=False)
    (OUT / "g_number_assignment.json").write_text(json.dumps(frozen + new_g, indent=2, ensure_ascii=False) + "\n")
    (OUT / "retired_g_numbers.json").write_text(json.dumps(retired, indent=2, ensure_ascii=False) + "\n")
    (OUT / "new_g_numbers.json").write_text(json.dumps(new_g, indent=2, ensure_ascii=False) + "\n")
    stats["built_on"] = DATE   # a date, not the clock: equal inputs give equal files
    (OUT / "build_stats.json").write_text(json.dumps(stats, indent=2) + "\n")
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
