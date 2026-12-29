#!/usr/bin/env python3
"""Review sheet: 1610–1630 delegates whose RAA number points at a person who cannot be them.

Rows: rc2 delegates with attendance whose RAA person was born less than 15 years before the first attendance,
died before it, or held RAA office only 40+ years after the last attendance (as in
``check_join_1610_1630.py``).
Candidates: RAA persons (``abbrd.parquet``, by ``id_latest``) with the same surname (first 5 letters, folded)
who fit in time: born at least 15 years before the first attendance (or unknown), not dead before the last
attendance (or unknown), and with an RAA office that overlaps the attendance ±20 years. Ranked by a States
General office, a gedeputeerde office, the same province, then the nearest office.
Index evidence: for delegates active in 1624-07 … 1625-12, the person terms of the RGP vol. 7 index with the
same surname (SG/gedeputeerde terms first). A candidate whose first name agrees with such a term's first name
is ranked first (an identity check on a full name from the index, not name matching in text).
Groups (the sheet is sorted by them): ``index`` (one candidate confirmed by the index), ``one candidate``
(judge a sample, then decide a rule), ``several``, ``none``.

Writes ``review/raa_review_1610_1630.xlsx``. A rerun keeps the human input (verdict, right RAA, reason, note) by
``unified_id``; see ``carry_over``. Read-only towards the data.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from build_rc2_1610_1630 import ABBRD, CONS, PREPS, fold, surname  # noqa: E402

OUT = ROOT / "review" / "raa_review_1610_1630.xlsx"
INDEX = local_path("resolutions_early") / "ocr_vol7_register_resolution_links.parquet"  # the index of RGP vol. 7 (1624-07 … 1625-12)
SG = re.compile(r"gedeputeerde|gecommitteerde|S\s?,\s?G\b|S\.\s?G\.|Staten.Generaal", re.I)
WINDOW = 20
MAX_CANDS = 3


def raa_people() -> pd.DataFrame:
    ab = pd.read_parquet(ABBRD)
    ab = ab[pd.to_numeric(ab.id_latest, errors="coerce").notna()].copy()
    ab["k"] = pd.to_numeric(ab.id_latest).astype(int).astype(str)
    num = lambda s: pd.to_numeric(s, errors="coerce")  # noqa: E731

    def offices(g: pd.DataFrame) -> str:
        parts = []
        for r in g.sort_values("beginjaar").itertuples():
            yrs = f"{'' if pd.isna(r.beginjaar) else int(r.beginjaar)}–{'' if pd.isna(r.eindjaar) else int(r.eindjaar)}"
            parts.append(f"{r.functienaam} ({r.college}) {yrs}")
        return "; ".join(parts)

    return ab.groupby("k").apply(lambda g: pd.Series({
        "raa_name": g.fullname.iloc[0], "stem": fold(g.geslachtsnaam.iloc[0])[:5],
        "given": fold(str(g.voornaam.iloc[0]).split()[0] if str(g.voornaam.iloc[0]).split() else "")[:4],
        "born": num(g.geboortejaar).min(), "died": num(g.overlijdensjaar).max(),
        "begin": g.beginjaar.min(), "end": g.eindjaar.max(), "sg": bool(g.sg.any()),
        "gedeputeerde": bool(g.gedeputeerde.any()), "provinces": sorted(set(g.provincie.dropna())),
        "office_years": [(b, e) for b, e in zip(g.beginjaar, g.eindjaar)], "offices": offices(g)}),
        include_groups=False)


def index_terms() -> dict[str, list[tuple[str, str]]]:
    """surname stem → [(term, first name)] of the vol. 7 index's person terms, SG/gedeputeerde terms first."""
    if not INDEX.exists():
        return {}
    out: dict[str, list[tuple[str, str]]] = {}
    for t in sorted(pd.read_parquet(INDEX).term.dropna().unique(), key=lambda t: not SG.search(t)):
        parts = [p.strip() for p in t.split(",")]
        if len(parts) < 2 or not parts[1][:1].isupper():
            continue
        head = re.sub(r"\(.*?\)", " ", parts[0])
        ws = [w for w in re.findall(r"[A-Za-zÀ-ÿ]{2,}", head) if w.lower() not in PREPS]
        given = re.sub(r"^(dr|mr)\b,?\s*", "", parts[1], flags=re.I).split()
        if ws and given:
            out.setdefault(fold(ws[-1])[:5], []).append((t, given[0]))
    return out


MATCHES = ROOT / "1610_1630" / "index" / "rgp_index_delegates_vol1_7_matches.csv"


def index_answers() -> dict[str, tuple[list[str], str]]:
    """unified_id → (RAA numbers of the one person the vol. 5–7 indexes name, evidence); see rgp_index_delegates.py."""
    if not MATCHES.exists():
        return {}
    m = pd.read_csv(MATCHES, dtype=str)
    m = m[m.verdict.isin(["differs", "agree"]) & (m["initial agrees"] != "no") & (m["RAA initial agrees"] != "no")
          & (m["n RAA by index"] == "1")]
    return {r.unified_id: ([k.split()[0] for k in r["RAA by index"].split("; ")], f"{r['index'][:300]} (months attended {r.coverage})")
            for _, r in m.iterrows()}


def auto_check(uid: str, current: str, row: dict, group: str, auto: dict) -> dict:
    """A machine answer beside the human verdict, never in it: the vol. 5–7 index's one person, else the vol. 7
    index match (group ``index``)."""
    if uid in auto:
        ids, ev = auto[uid]
        k = next((k for k in range(1, MAX_CANDS + 1) if str(row.get(f"cand {k} RAA")).removesuffix(".0") in ids), None)
        ans = f"cand {k}" if k else "current is right" if current in ids else f"other RAA {ids[0]}"
        return {"auto check": ans, "auto evidence": f"index vols. 5–7: {ev}"}
    if group == "index":
        return {"auto check": "cand 1", "auto evidence": "index vol. 7: first name agrees (see 'index vol. 7')"}
    return {"auto check": "", "auto evidence": ""}


def status(df: pd.DataFrame) -> list[str]:
    """acceptable: a machine answer, and the verdict (if any) agrees; conflict: the verdict differs from it;
    needs check: no machine answer, or the indexes name more than one man for the id."""
    two = set()
    if MATCHES.exists():
        m = pd.read_csv(MATCHES, dtype=str)
        two = set(m.loc[m["index names more than one man"] == "True", "unified_id"])
    out = []
    for _, r in df.iterrows():
        auto, v = str(r["auto check"] or ""), str(r["verdict"] or "")
        if auto and v and v != auto and not (auto.startswith("other RAA") and v == "other RAA"
                                             and auto.split()[-1] == str(r["right RAA (if other)"]).removesuffix(".0")):
            out.append("conflict")
        elif auto and r.unified_id not in two:
            out.append("acceptable")
        else:
            out.append("needs check")
    return out


STATUS_FILL = {"acceptable": "E2EFDA", "needs check": "FCE4D6", "conflict": "F4B6B6"}


def fits(p, first: int, last: int) -> bool:
    if pd.notna(p.born) and p.born > first - 15:
        return False
    if pd.notna(p.died) and p.died < last:
        return False
    for b, e in p.office_years:
        b = b if pd.notna(b) else e
        e = e if pd.notna(e) else b
        if pd.notna(b) and b <= last + WINDOW and e >= first - WINDOW:
            return True
    return False


def years(p) -> str:
    b = "?" if pd.isna(p.born) else int(p.born)
    d = "?" if pd.isna(p.died) else int(p.died)
    return f"{b}–{d}"


def main() -> None:
    raa = raa_people()
    idx = index_terms()
    auto = index_answers()
    d = pd.read_parquet(CONS / "delegates_1610_1630_v1.0-rc2.parquet")
    a = pd.read_parquet(CONS / "attendance_long_1610_1630_v1.0-rc2.parquet")
    a = a[a.presence_value > 0]
    span = a.groupby("unified_id").date.agg(["min", "max", "size"])
    d = d.join(span, on="unified_id", how="inner")
    rows = []
    for r in d.itertuples():
        first, last = int(str(r.min)[:4]), int(str(r.max)[:4])
        cur = raa.loc[str(r.matched_id)] if str(r.matched_id) in raa.index else None
        if cur is None:
            continue
        if not ((pd.notna(cur.born) and cur.born > first - 15) or (pd.notna(cur.died) and cur.died < first)
                or (pd.notna(cur.begin) and cur.begin > last + 40)):
            continue
        stem = fold(surname(r))[:5]
        cands = raa[(raa.stem == stem) & (raa.index != str(r.matched_id))]
        cands = cands[[fits(p, first, last) for p in cands.itertuples()]]

        terms = idx.get(stem, []) if str(r.max) >= "1624-07-01" and str(r.min) <= "1625-12-31" else []
        sg_given = {fold(g)[:4] for t, g in terms if SG.search(t)}

        def by_index(p) -> bool:
            return bool(p.given) and p.given in sg_given

        def rank(p):
            near = min((abs((b if pd.notna(b) else e) - first) for b, e in p.office_years
                        if pd.notna(b) or pd.notna(e)), default=999)
            return (not by_index(p), not p.sg, not p.gedeputeerde, r.PROV not in p.provinces, near)

        cands = sorted(cands.itertuples(), key=rank)
        idx_hits = [p for p in cands if by_index(p)]
        group = ("index" if len(idx_hits) == 1 else "one candidate" if len(cands) == 1
                 else "several" if cands else "none")
        row = {"group": group, "unified_id": r.unified_id, "delegate": r.NAAM, "province": r.PROV,
               "attendance": f"{str(r.min)[:10]} … {str(r.max)[:10]} ({r.size} days)",
               "current RAA": r.matched_id, "current RAA person": f"{cur.raa_name} ({years(cur)})",
               "current RAA offices": cur.offices[:200],
               "index vol. 7": " | ".join(t for t, _ in terms[:3]), "n candidates": len(cands)}
        for i in range(MAX_CANDS):
            p = cands[i] if i < len(cands) else None
            row[f"cand {i + 1} RAA"] = "" if p is None else p.Index
            row[f"cand {i + 1}"] = "" if p is None else (
                f"{p.raa_name} ({years(p)}); {'INDEX; ' if by_index(p) else ''}{'SG; ' if p.sg else ''}{'gedeputeerde; ' if p.gedeputeerde else ''}"
                f"{', '.join(p.provinces)}")
            row[f"cand {i + 1} offices"] = "" if p is None else p.offices[:250]
        row.update(auto_check(r.unified_id, str(r.matched_id), row, group, auto))
        row.update({"verdict": "", "right RAA (if other)": "", "reason": "", "note": ""})
        rows.append(row)
    order = {"index": 0, "one candidate": 1, "several": 2, "none": 3}
    df = pd.DataFrame(rows).sort_values(["group", "province", "delegate"], key=lambda s: s.map(order) if s.name == "group" else s)
    if (OUT.parent / f"~${OUT.name}").exists():
        raise SystemExit(f"{OUT.name} is open in Excel; close it first")
    df, kept, orphans = carry_over(df)
    df.insert(0, "status", status(df))
    write(df, orphans)
    print(f"{len(df)} rows: {df.group.value_counts().to_dict()} → {OUT.name}; "
          f"verdicts kept {kept}, on rows no longer in the sheet {len(orphans)}")


INPUTS = ["verdict", "right RAA (if other)", "reason", "note"]


def carry_over(df: pd.DataFrame) -> tuple[pd.DataFrame, int, pd.DataFrame]:
    """Keep the human input of the existing sheet, by ``unified_id``.

    A verdict "cand k" is resolved to the RAA number that was candidate k in the old sheet and pointed at that
    number in the new sheet; if it is no longer a candidate, the verdict becomes "other RAA" with that number.
    Input on rows that are no longer in the sheet goes to the sheet "verdicts without a row"."""
    empty = pd.DataFrame(columns=["unified_id", "delegate", *INPUTS])
    if not OUT.exists():
        return df, 0, empty
    old = pd.read_excel(OUT, sheet_name=None, dtype=str)
    prev = pd.concat([o for name, o in old.items() if "unified_id" in o.columns], ignore_index=True)
    prev = prev[prev[INPUTS].notna().any(axis=1)].drop_duplicates("unified_id", keep="first")
    df = df.copy()
    kept = 0
    for rec in prev.to_dict("records"):
        hit = df.index[df.unified_id == rec["unified_id"]]
        if not len(hit):
            continue
        i = hit[0]
        vals = {c: ("" if pd.isna(rec.get(c)) else rec.get(c)) for c in INPUTS}
        m = re.fullmatch(r"cand (\d)", str(vals["verdict"]))
        if m:
            raa = str(rec.get(f"cand {m.group(1)} RAA") or "").removesuffix(".0")
            new_k = next((k for k in range(1, MAX_CANDS + 1) if str(df.at[i, f"cand {k} RAA"]) == raa), None)
            if new_k:
                vals["verdict"] = f"cand {new_k}"
            else:
                vals["verdict"], vals["right RAA (if other)"] = "other RAA", raa
        for c in INPUTS:
            df.at[i, c] = vals[c]
        kept += 1
    orphans = prev[~prev.unified_id.isin(df.unified_id)]
    orphans = orphans[[c for c in ["unified_id", "delegate", "current RAA", *INPUTS] if c in orphans.columns]]
    return df, kept, orphans


def write(df: pd.DataFrame, orphans: pd.DataFrame) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    OUT.parent.mkdir(exist_ok=True)
    with pd.ExcelWriter(OUT, engine="openpyxl") as xw:
        df.to_excel(xw, sheet_name="review", index=False)
        if len(orphans):
            orphans.to_excel(xw, sheet_name="verdicts without a row", index=False)
        ws = xw.sheets["review"]
        cols = list(df.columns)
        widths = {"index vol. 7": 45, "delegate": 28, "current RAA person": 30, "current RAA offices": 40, "attendance": 26,
                  "cand 1": 34, "cand 2": 30, "cand 3": 30, "cand 1 offices": 40, "cand 2 offices": 30,
                  "cand 3 offices": 30, "note": 30, "auto check": 16, "auto evidence": 50}
        for i, c in enumerate(cols, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = widths.get(c, 13)
            ws.cell(1, i).font = Font(bold=True)
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        n = len(df) + 1
        col = lambda name: ws.cell(1, cols.index(name) + 1).column_letter  # noqa: E731
        verdicts = DataValidation(type="list", allow_blank=True,
                                  formula1='"cand 1,cand 2,cand 3,other RAA,no RAA person,current is right,unsure"')
        reasons = DataValidation(type="list", allow_blank=True,
                                 formula1='"office,province,dates,name,lordship,father/son,no info"')
        ws.add_data_validation(verdicts)
        ws.add_data_validation(reasons)
        verdicts.add(f"{col('verdict')}2:{col('verdict')}{n}")
        reasons.add(f"{col('reason')}2:{col('reason')}{n}")
        fill = PatternFill("solid", fgColor="FFF2CC")
        inputs = ("verdict", "right RAA (if other)", "reason", "note")
        for r, st in enumerate(df["status"], start=2):  # row colour by status; the input columns stay yellow
            row_fill = PatternFill("solid", fgColor=STATUS_FILL.get(st, "FFFFFF"))
            for i, c in enumerate(cols, 1):
                ws.cell(r, i).fill = fill if c in inputs else row_fill
        ws.freeze_panes = "D2"
        ws.auto_filter.ref = ws.dimensions


if __name__ == "__main__":
    main()
