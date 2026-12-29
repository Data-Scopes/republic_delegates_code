#!/usr/bin/env python3
"""Mark each States General admission (1705–1795) with whether the admitted man came through in the attendance.

Admissions: resolutions in the formulation project's selection (``aanstelling_selected.parquet``, track R; a
selection, so admissions it missed are not here) whose text admits a man to the assembly of Their High
Mightinesses ("gecommitteert den Heere X … sessie te nemen", "creditif op den Heere X"). The admitted names come
from the selection's ``admitted_names`` columns (written by ``write_admission_names.py`` with the rules of
``admission_names.py``: Heere is an honorific; Heeren introduces a list; ``name_proof`` says how each name is borne
out: RAA surname, attested pattern, lordship, close match, or unproven).

For each admission: the written forms in the attendance lists (bake ``lowerpattern``) within ``--days`` after the
admission that resemble the admitted surname, the ids those rows were linked to, the men the name fits, and a mark.
Candidates come by two routes, both scored with the counted spelling rules from RAA name to written form
(``name_likeness.py``, rules in ``1705_1795/name_rules/``; user 2026-12-29): the RAA surname, and the forms attested
for a man in the lists (the unique file's ``patterns``: contemporary spellings, which the RAA regularises). A
candidate needs likeness ≥ ``--min-likeness`` (0.85), the first given name (1 or 3 letters), and to be alive and 18+;
``raa_candidates`` gives the route and score per man. Marks:
- ``came through``: rows under one of those RAA men;
- ``form on another man``: the form is in the lists, but linked to someone else (e.g. Robert Hendrik van
  Hambroeck 1769, rows on Willem Hendrik van Hambroick);
- ``no form in the lists``: the name is not written (or not recognised) in the window (e.g. Lambert Joost van
  Hambroeck 1752);
- ``no RAA match``: forms may be there, but no RAA man fits the name.
Pattern comparison: for each written form, which men it is attested for (the unique file's ``patterns``: the forms
written in each man's rows, user 2026-12-29: only attested patterns count): ``none``,
``admitted man``, ``other man``, or ``several men`` (a collision: the code has to choose).

Run: ``uv run --with pandas --with pyarrow --with openpyxl scripts/admissions_attendance_1705_1795.py --bake B
[--out review/admissions_attendance_1705_1795_<date>.xlsx]``. Never overwrites.
"""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import functools
from collections import defaultdict
import pickle
import re
import unicodedata
from pathlib import Path

import pandas as pd
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from name_likeness import PART as NL_PART, likeness, low as nl_low  # noqa: E402
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
FORM = local_path("formulation_output") / "aanstelling_selected.parquet"
EXTAB = local_path("raa_extab")
WS = local_path("worksheet")   # the unique file: latest uq_delegates_baked_YYYYMMDD.parquet
PART = {"van", "de", "der", "den", "ten", "ter", "tot", "het", "vanden", "vander", "vande", "du", "la", "le", "d", "à",
        "a", "in", "t", "s", "vau", "vun", "pan"}
SG = re.compile(r"Hoogh?\s*Mog[a-z.]*\s+Vergader|Vergaderinge\s+van\s+ha[ae]r\s+Hoogh", re.I)
OTHER = re.compile(r"Reken[- ]?[Kk]amer|Raa?d[t]? van State|Admiraliteyt|Admiraliteit", re.I)
DECISIONS = ["right as marked", "move rows to admitted man", "add the man (not in RAA)", "not an SG admission",
             "unsure"]
REASONS = ["pattern collision", "pattern missing", "HTR form not recognised", "man not in RAA",
           "wrong RAA candidate", "other"]


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return re.sub(r"[^a-z ]", "", "".join(c for c in s if not unicodedata.combining(c)).replace("ij", "y"))


def surname(name: str) -> str:
    """Last name word of an admitted name or a written form, without particles and 'tot X' lordships."""
    s = fold(re.split(r"\s+(?:tot|heere\s+van|heer\s+van)\s+", fold(name))[0])
    toks = [t for t in s.split() if t not in PART and t not in {"mr", "jr", "jonkheer"}]
    return toks[-1] if toks else ""


def given(name: str) -> str:
    toks = [t for t in fold(name).split() if t not in {"mr", "jr", "jonkheer"}]
    return toks[0] if toks else ""


FKEY = str.maketrans({"k": "c", "j": "i", "y": "i", "z": "s"})


def fkey(w: str) -> str:
    return w[:1].translate(FKEY)


def name_words_(name: str, skip_given: bool) -> list[str]:
    """Surname words of a name (no particles, nothing after 'tot'); without the first word if skip_given."""
    toks = [t for t in re.split(r"\s+(?:tot|toe|thoe)\s+", nl_low(name))[0].split()
            if t not in NL_PART and t not in {"mr", "jr", "jonkheer", "heere", "heer"}]
    if skip_given and len(toks) > 1:
        toks = toks[1:]
    return [t for t in toks if len(t) > 2]


GIVEN: set[str] = set()   # RAA given-name words that are never a surname word, filled in main()


def surname_words(name: str) -> list[str]:
    """Surname words of an admitted name, by position: the words after the first particle, plus the word just before
    it unless that is a given name (RAA vocabulary); without a particle the last word (the one before it if the last
    is a patronymic, -sz). Nothing after 'tot'/'toe'."""
    toks = [t for t in re.split(r"\s+(?:tot|toe|thoe)\s+", nl_low(name))[0].split()
            if t not in {"mr", "jr", "jonkheer", "heere", "heer"}]
    words = [t for t in toks if t not in NL_PART]
    first_part = next((k for k, t in enumerate(toks) if t in NL_PART and k > 0), None)
    if first_part is not None:
        out = [t for t in toks[first_part + 1:] if t not in NL_PART]
        if first_part > 1 and toks[first_part - 1] not in GIVEN:
            out = [toks[first_part - 1]] + out
    else:
        out = words[-1:] if len(words) <= 1 or not re.search(r"s[zx]$|szoon$", words[-1]) else words[-2:-1]
    return [t for t in out if len(t) > 2] or [t for t in words[-1:] if len(t) > 2]


@functools.lru_cache(maxsize=None)
def lik(a: str, b: str) -> float:
    return likeness(a, b)


def sim(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bake", type=Path, required=True)
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--min-likeness", type=float, default=0.85)
    ap.add_argument("--form-likeness", type=float, default=0.85, help="written forms in the window")
    ap.add_argument("--out", type=Path,
                    default=ROOT / f"review/admissions_attendance_1705_1795_{dt.date.today():%Y%m%d}.xlsx")
    args = ap.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} exists: not overwritten")

    f = pd.read_parquet(FORM, columns=["id", "date", "resolutions_text", "admitted_names", "admitted_lordships",
                                       "admitted_raa_proof", "admitted_plural", "admission_kind", "admission_to_sg"])
    f["date"] = pd.to_datetime(f.date, errors="coerce")
    f = f[f.date.dt.year.between(1705, 1795) & f.admission_to_sg].drop_duplicates("id")
    rows = []
    for r in f.itertuples():
        t = str(r.resolutions_text)
        if not re.search(r"sessie|Sessie|compareeren|compareren|creditif|Creditif|admitteren|admitteeren|resideeren|"
                         r"resideren|waar\s*te\s*nee?men|waerne", t):
            continue
        names = [x for x in str(r.admitted_names).split(" | ") if x]
        lords = (str(r.admitted_lordships).split(" | ") + [""] * len(names))[:len(names)]
        proofs = (str(r.admitted_raa_proof).split(" | ") + [""] * len(names))[:len(names)]
        for nm, lo, pr in zip(names, lords, proofs):
            rows.append({"date": r.date, "resolution_id": r.id, "admitted": nm, "lordship": lo, "name_proof": pr,
                         "plural": bool(r.admitted_plural), "kind": r.admission_kind,
                         "other_body": bool(OTHER.search(t[:600])), "text": " ".join(t.split())[:300]})
    adm = pd.DataFrame(rows).drop_duplicates(["date", "admitted"])
    adm["sur"], adm["giv"] = adm.admitted.map(surname), adm.admitted.map(given)

    B = pd.read_parquet(args.bake, columns=["j", "m", "d", "delegate_id", "lowerpattern", "provincie"])
    B["date"] = pd.to_datetime(dict(year=B.j, month=B.m, day=B.d))
    B["id"] = B.delegate_id.astype(str)
    B["form"] = B.lowerpattern.astype(str)
    B["fsur"] = B.form.map(surname)

    ex = pickle.load(open(EXTAB, "rb"))
    p = ex["persoon"]
    p = p.assign(sur=p.geslachtsnaam.map(surname), giv=p.voornaam.map(given),
                 b=pd.to_numeric(p.geboortejaar, errors="coerce"), o=pd.to_numeric(p.overlijdensjaar, errors="coerce"))
    p = p[p.sur != ""].copy()
    p["pid"] = pd.to_numeric(p.id, errors="coerce")
    p = p.dropna(subset=["pid"]).set_index(p.pid.dropna().astype(int).values)
    rows_of = B.groupby("id").j.agg(lambda s: sorted(set(s)))

    uq = sorted(p_ for p_ in WS.glob("uq_delegates_baked_*.parquet") if re.fullmatch(r"uq_delegates_baked_\d{8}\.parquet", p_.name))[-1]
    pat = pd.read_parquet(uq, columns=["cons_id_str", "patterns"])
    owners: dict[str, set] = {}
    for c, lp in zip(pat.cons_id_str.astype(str), pat.patterns.astype(str).str.lower()):
        for form in lp.split(";"):
            form = form.strip()
            if form:
                owners.setdefault(form, set()).add(c)

    GIVEN.update(w_ for v in p.voornaam.dropna().astype(str) for w_ in nl_low(v).split() if len(w_) > 2)

    # two routes to candidates, scored with the counted spelling rules (name_likeness): the RAA surname, and the
    # forms attested for a man in the lists (contemporary spellings; user 2026-12-29)
    index = {"raa": defaultdict(set), "pattern": defaultdict(set)}
    for i, g in zip(p.index, p.geslachtsnaam):
        for w_ in name_words_(g, False):
            index["raa"][w_].add(int(i))
    for form, ids in owners.items():
        for w_ in name_words_(form, False):
            index["pattern"][w_] |= {int(c) for c in ids if c.isdigit()}
    buckets = {k: defaultdict(list) for k in index}
    for k, ix in index.items():
        for w_ in ix:
            buckets[k][fkey(w_)].append(w_)

    @functools.lru_cache(maxsize=None)
    def near(word: str, route: str) -> tuple:
        out_ = []
        for w_ in buckets[route].get(fkey(word), []):
            if abs(len(w_) - len(word)) > max(3, len(word) // 2):
                continue
            if difflib.SequenceMatcher(None, word, w_).quick_ratio() < 0.6:
                continue
            sc = likeness(word, w_)
            if sc >= args.min_likeness:
                out_.append((w_, sc))
        return tuple(out_)

    out = []
    for a in adm.itertuples():
        y = a.date.year
        score: dict[int, tuple[float, str]] = {}
        for word in surname_words(a.admitted):
            for route in ("raa", "pattern"):
                for w_, sc in near(word, route):
                    for i in index[route][w_]:
                        if sc > score.get(i, (0, ""))[0]:
                            score[i] = (sc, route)
        sw = surname_words(a.admitted)
        for i in [i for i, (sc, route) in score.items() if route == "pattern" and i in p.index]:
            raa_w = name_words_(str(p.at[i, "geslachtsnaam"]), False)
            if not any(lik(x, z) >= 0.6 for x in sw for z in raa_w):
                del score[i]   # a form attested for a man whose RAA name is unlike it: likely a bad link
        cand = p.loc[[i for i in score if i in p.index]]
        n = 1 if len(a.giv) <= 2 else 3
        cand = cand[((cand.giv.str[:n] == a.giv[:n]) | (a.giv == a.sur) | (len(a.admitted.split()) == 1))
                    & ~(cand.o < y) & ~(cand.b > y - 18)]
        if len(cand):   # only the best-scoring men left (within 0.05): a cheap step in a short name is not a match
            top = max(score[int(i)][0] for i in cand.index)
            cand = cand[[score[int(i)][0] >= top - 0.05 for i in cand.index]]
        cids = {str(int(i)) for i in cand.id}
        w = B[(B.date >= a.date) & (B.date <= a.date + pd.Timedelta(days=args.days))]
        aw = surname_words(a.admitted)
        w = w[w.form.map(lambda f_: any(lik(x, z) >= args.form_likeness for x in aw
                                        for z in name_words_(f_, False)[:2]))]
        forms = w.groupby(["form", "id"]).size().sort_values(ascending=False)
        on_cand = int(w.id.isin(cids).sum())
        if not cids:
            mark = "no RAA match"
        elif on_cand:
            mark = "came through"
        elif len(w):
            mark = "form on another man"
        else:
            mark = "no form in the lists"
        yrs = sorted({y_ for i in cids for y_ in rows_of.get(i, [])})

        def whose(form: str) -> str:
            o = owners.get(form, set())
            if not o:
                return "none"
            if len(o) > 1:
                return "several men (" + ",".join(sorted(o)) + ")"
            return "admitted man" if o & cids else f"other man ({next(iter(o))})"

        out.append({"date": a.date.date().isoformat(), "admitted": a.admitted, "lordship": a.lordship,
                    "name_proof": a.name_proof, "in_list": "yes" if a.plural else "", "kind": a.kind, "mark": mark,
                    "man_has_rows_in": (f"{yrs[0]}–{yrs[-1]} ({len(yrs)} yrs)" if yrs else "never"),
                    "other_body_in_text": "yes" if a.other_body else "",
                    "raa_candidates": "; ".join(f"{int(x.id)} {x.voornaam} {x.geslachtsnaam} "
                                                f"[{score[int(x.id)][1]} {score[int(x.id)][0]:.2f}] "
                                                f"({'' if pd.isna(x.b) else int(x.b)}–{'' if pd.isna(x.o) else int(x.o)})"
                                                for x in cand.itertuples()),
                    "rows_on_candidates": on_cand, "rows_with_form": len(w),
                    "forms_and_ids": "; ".join(f"{fm} → {i} ×{n}" for (fm, i), n in forms.head(6).items()),
                    "patterns_hold_form": "; ".join(f"{fm}: {whose(fm)}" for fm in forms.index.get_level_values(0).unique()[:4]),
                    "resolution_id": a.resolution_id, "text": a.text,
                    "decision": None, "reason": None, "note": None})
    df = pd.DataFrame(out).sort_values("date")
    order = {"form on another man": 0, "no form in the lists": 1, "no RAA match": 2, "came through": 3}

    args.out.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    rd = wb.active
    rd.title = "readme"
    for line in __doc__.strip().splitlines() + ["", f"Bake: {args.bake}; window {args.days} days after admission."]:
        rd.append([line])
    rd.append([f"Patterns: {uq.name}"])
    rd.column_dimensions["A"].width = 120
    ws = wb.create_sheet("admissions")
    cols = list(df.columns)
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
    for x in df.itertuples(index=False):
        ws.append([None if (isinstance(v, float) and v != v) else v for v in x])
    lists = wb.create_sheet("lists")
    for i, v in enumerate(DECISIONS, 1):
        lists.cell(i, 1, v)
    for i, v in enumerate(REASONS, 1):
        lists.cell(i, 2, v)
    for col, ref in (("decision", f"lists!$A$1:$A${len(DECISIONS)}"), ("reason", f"lists!$B$1:$B${len(REASONS)}")):
        dv = DataValidation(type="list", formula1=ref, allow_blank=True)
        letter = ws.cell(1, cols.index(col) + 1).column_letter
        dv.add(f"{letter}2:{letter}{ws.max_row}")
        ws.add_data_validation(dv)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    widths = {"admitted": 36, "mark": 20, "raa_candidates": 50, "forms_and_ids": 50, "patterns_hold_form": 50,
              "text": 80, "resolution_id": 30, "note": 30}
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = widths.get(c, 11)
    wb.save(args.out)
    print(f"{len(df)} admissions -> {args.out}")
    print(df.mark.value_counts().to_dict())
    df["dec"] = df.date.str[:3] + "0s"
    print(df.pivot_table(index="dec", columns="mark", values="admitted", aggfunc="size").fillna(0).astype(int).to_string())
    print(df.patterns_hold_form.str.contains("several").sum(), "admissions with a colliding pattern;",
          df.patterns_hold_form.str.contains(": none").sum(), "with a form in no pattern list")


if __name__ == "__main__":
    main()
