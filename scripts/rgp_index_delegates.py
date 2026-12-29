#!/usr/bin/env python3
"""States General delegates in the indexes of RGP vols. 1–7 (1610 … 1625), matched to the 1610–1630 delegates.

The indexes give each delegate a full name, titles and functions, and the months of the attendance lists he is on
("gedeputeerde ter S.G. jan.-mei, aug. 1621, …"; per the indexes' preface these months point to the attendance
lists, not necessarily the whole term). Vols. 3–7 give these months; vol. 2 names delegates without months, vol. 1
(an xls) as "gedeputeerde voor <province>" without months: there the match is the one delegate of that surname (and
province) who sat in the volume's period.

1. **Parse**: OCR line-break hyphens are joined; "—, Marten" takes the surname of the previous entry; entries with
   "gedeputeerde ter S.G." are kept, with surname, given name, description and the attended months.
2. **Match to rc2**: a delegate with the same surname stem (any non-particle word of the index head, variants in
   brackets included) whose attendance covers the index months best (share of index months attended).
3. **RAA**: persons in abbrd with that surname stem and the index's first name (first four letters, folded) who fit
   in time (``raa_review_1610_1630.fits``). The first name is an identity check on the index's full name.

The later volumes probably reused the earlier indexes, so an index quirk can repeat: agreement between volumes is
not independent evidence.

Writes ``1610_1630/index/rgp_index_delegates_vol1_7.csv`` (entries) and ``…_matches.csv`` (per rc2 delegate:
index entries, RAA by index, current RAA, verdict agree / differs / no RAA by index). Read-only towards the data.
"""
from __future__ import annotations

import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from build_rc2_1610_1630 import CONS, PREPS, fold  # noqa: E402
from raa_review_1610_1630 import fits, raa_people, years  # noqa: E402

REG = local_path("rgp_registers")  # from registers.zip (rsg_share/registers)
BOOKS = local_path("rgp_books")
VOLS = {  # volume: (index file, period of the volume)
    1: (REG / "register_1_gs135.xls", "1610-01", "1612-12"),
    2: (REG / "register_2_gs151.txt", "1613-01", "1616-12"),
    3: (REG / "register_3_gs152.txt", "1617-01", "1618-12"),
    4: (REG / "register_dl4_gs176.txt", "1619-01", "1620-12"),
    5: (REG / "register_5_gs187.txt", "1621-01", "1622-12"),
    6: (REG / "register_dl6_gs208.txt", "1623-01", "1624-06"),
    7: (BOOKS / "ocr_vol7_apparaat/register.txt", "1624-07", "1625-12"),
}
PROVINCES = ["Holland", "Zeeland", "Utrecht", "Gelderland", "Friesland", "Groningen", "Overijssel", "Stad en Lande"]
PROVRE = re.compile(r"gedeputeerde\s+(?:voor\s+|van\s+)?(" + "|".join(PROVINCES) + r")", re.I)  # vol. 1
OUT = ROOT / "1610_1630" / "index"
SGRE = re.compile(r"gedeputeerde\s*ter\s*S\s*[.,]?\s*G\b\.?", re.I)
MONTHS = {"jan": 1, "feb": 2, "maa": 3, "mrt": 3, "apr": 4, "mei": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
          "okt": 10, "oct": 10, "nov": 11, "dec": 12}
TOKEN = re.compile(r"(jan|febr?|maart|mrt|apr|april|mei|juni|juli|aug|sept?|okt|oct|nov|dec)[a-z]*\.?|(\d+)|([-—–])"
                   r"|(:)|\b([IVXL]+)\b", re.I)
DASH = re.compile(r"^[—–_\-]+\s*[,.]?\s*")
SEP = re.compile(r",|\.\s+(?=[A-ZÀ-Ý(])(?![^()]*\))")  # comma, or a period before a capital (OCR), not inside ( )
TITLES = {"mr", "dr", "jhr", "jonker", "heer", "graaf", "baron"}


def ocr_word(w: str) -> str:
    """Strip punctuation; OCR digits in names: A1brecht → Albrecht, 0er → Oer, 1acob → Jacob."""
    w = w.strip(".,;:()")
    w = re.sub(r"^1(?=[a-z])", "J", re.sub(r"^0(?=[a-z])", "O", w))
    return re.sub(r"(?<=[A-Za-z])1(?=[a-z])", "l", w)


def entries(path: Path) -> list[str]:
    if path.suffix == ".xls":  # vol. 1: one row per entry, the whole entry in column "text"
        x = pd.read_excel(path, dtype=object).fillna("")
        return [str(t).strip() for t in x["text"] if str(t).strip()]
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"(\w)[-—] (\w)", r"\1\2", text)
    paras, out = [p.strip().replace("\n", " ") for p in re.split(r"\n\s*\n", text)], []
    for p in paras:
        if not p:
            continue
        if out and (out[-1].endswith(("-", "—")) or p[:1].islower()):
            out[-1] = out[-1].rstrip("-—") + ("" if out[-1].endswith(("-", "—")) else " ") + p
        else:
            out.append(p)
    return out


def months(tail: str) -> list[tuple[int, int]]:
    """'jan.-mei, aug. 1621, febr. 1622, 365, …' → [(1621,1), …]; stops at the first resolution number."""
    pending: list[int] = []
    rng = False
    got: list[tuple[int, int]] = []
    for m in TOKEN.finditer(tail):
        mon, num, dash, colon, roman = m.groups()
        if colon or roman:
            break
        if dash:
            rng = bool(pending)
            continue
        if mon:
            k = MONTHS.get(mon.lower()[:3])
            if k is None:
                continue
            if rng and pending:
                pending += list(range(pending[-1] + 1, k + 1))
            else:
                pending.append(k)
            rng = False
            continue
        if num:
            y = int(num[:4]) if len(num) > 4 and num[:2] == "16" else int(num)
            if 1580 <= y <= 1640 and pending:
                got += [(y, k) for k in pending]
                pending = []
                continue
            break
    return got


def parse() -> pd.DataFrame:
    rows = []
    for vol, (path, start, end) in VOLS.items():
        last_head = ""
        for e in entries(path):
            dash = DASH.match(e)
            parts = [p.strip() for p in SEP.split(e[dash.end():] if dash else e)]
            head = last_head if dash else parts.pop(0)
            if not dash:
                last_head = head
            m = SGRE.search(e)
            pm = PROVRE.search(e) if vol == 1 else None
            if not (m or pm):
                continue
            given = next((w for p in parts[:3] for w in [ocr_word(x) for x in p.split()[:1]]
                          if re.fullmatch(r"[A-ZÀ-Ý][a-zà-ÿ]+", w) and w.lower() not in TITLES), "")
            rows.append({"vol": vol, "head": head, "given": given, "entry": e[:400],
                         "province": pm.group(1).title() if pm else "", "start": start, "end": end,
                         "months": months(e[m.end():]) if m else []})
    df = pd.DataFrame(rows)
    df["names"] = df["head"].map(lambda h: sorted({fold(w) for w in re.findall(r"[A-Za-zÀ-ÿ]{3,}", h)
                                                    if w.lower() not in PREPS and fold(w)}))
    return df


def similar(a: str, b: str) -> bool:
    """Same surname, allowing OCR and spelling variants (Appeldoom/Apeldoorn, Kelfken/Kelffken)."""
    return a == b or (min(len(a), len(b)) >= 4 and a[0] == b[0] and SequenceMatcher(None, a, b).ratio() >= 0.85)


EQUIV = [{"jan", "johan", "johannes", "joan", "hans"}, {"dirk", "dirck", "diederik", "diderik", "theodorus"},
         {"gerrit", "gerard", "gerardus", "geurt", "gerit", "genit"}, {"evert", "everard", "everhard"},
         {"jacob", "jacobus", "jakob"}, {"willem", "wilhelm", "guillaume"}, {"frans", "francois", "franciscus"},
         {"adriaan", "adriaen", "adrianus"}, {"pieter", "petrus"}, {"rutger", "ruth"}]


def gnorm(s: str) -> str:
    s = fold(s)
    for a, b in (("ph", "f"), ("th", "t"), ("c", "k"), ("z", "s"), ("y", "i"), ("ae", "a"), ("w", "v")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s)


def same_given(a: str, b: str) -> bool:
    """First names as an identity check, allowing spelling variants (Sicco/Sicke, Carel/Karel, Zweder/Sweder)."""
    fa, fb = fold(a), fold(b)
    if not fa or not fb:
        return False
    if any(fa in g and fb in g for g in EQUIV):
        return True
    na, nb = gnorm(a), gnorm(b)
    if na[:3] == nb[:3] and (na.startswith(nb) or nb.startswith(na)):
        return True
    return na[0] == nb[0] and SequenceMatcher(None, na, nb).ratio() >= 0.75


def initial_agrees(naam: str, givens) -> str:
    """rc2's initial ("R. Huygen") against the index's first names: a split or merged person shows here."""
    m = re.match(r"\s*([A-Z])\.", str(naam))
    gs = {fold(x)[:1] for x in givens if isinstance(x, str) and fold(x)}
    return "" if not m or not gs else "yes" if fold(m.group(1)) in gs else "no"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    idx = parse()
    d = pd.read_parquet(CONS / "delegates_1610_1630_v1.0-rc2.parquet")
    a = pd.read_parquet(CONS / "attendance_long_1610_1630_v1.0-rc2.parquet")
    a = a[a.presence_value > 0]
    a["ym"] = list(zip(a.date.astype(str).str[:4].astype(int), a.date.astype(str).str[5:7].astype(int)))
    attended = a.groupby("unified_id").ym.agg(set)
    span = a.groupby("unified_id").date.agg(["min", "max"])
    d = d[d.unified_id.isin(attended.index)].copy()
    d["sur"] = d.kanonieke_naam.fillna(d.NAAM).map(lambda s: fold(str(s).split(",")[0].split()[-1] if str(s).split() else ""))
    surs = d.groupby("sur").unified_id.agg(list)
    prov = dict(zip(d.unified_id, d.PROV))

    match = []
    for i, e in idx.iterrows():
        ms = set(e.months)
        best = []
        us = {u for nm in e.names for sur, lst in surs.items() if similar(nm, sur) for u in lst}
        if not ms:  # vols. 1–2: no months; the one delegate of that surname (and province) sitting in the volume's period
            period = {(y, mo) for y in range(int(e.start[:4]), int(e.end[:4]) + 1) for mo in range(1, 13)
                      if e.start <= f"{y}-{mo:02d}" <= e.end}
            us = {u for u in us if attended[u] & period and (not e.province or prov.get(u) == e.province)}
            ms = period
        for u in us:
            cov = len(ms & attended[u]) / len(ms) if ms else 0.0
            best.append((cov, u))
        best.sort(reverse=True)
        top = best[0] if best else (0.0, "")
        tie = len(best) > 1 and best[1][0] == top[0] and top[0] > 0
        ok = (top[0] >= 0.5 and not tie) if e.months else len(best) == 1
        match.append({"unified_id": top[1] if ok else "",
                      "coverage": round(top[0], 2), "tie": tie,
                      "other_rc2": "; ".join(f"{u} {c:.2f}" for c, u in best[1:4])})
    idx = pd.concat([idx, pd.DataFrame(match)], axis=1)
    idx["months"] = idx.months.map(lambda ms: " ".join(f"{y}-{m:02d}" for y, m in ms))
    idx.to_csv(OUT / "rgp_index_delegates_vol1_7.csv", index=False)

    raa = raa_people()
    raa["surw"] = raa.raa_name.map(lambda n: [fold(w) for w in str(n).split(",")[0].split()
                                              if w.lower() not in PREPS | {"tot", "genaamd", "het"} and len(fold(w)) >= 3])
    rows = []
    for u, g in idx[idx.unified_id != ""].groupby("unified_id"):
        r = d[d.unified_id == u].iloc[0]
        first, last = int(str(span.loc[u, "min"])[:4]), int(str(span.loc[u, "max"])[:4])
        names = sorted({s for ss in g.names for s in ss})
        givens = sorted({x for x in g.given if isinstance(x, str) and fold(x)})
        same = raa[raa.surw.map(lambda ws: any(similar(n, w) for n in names for w in ws))]
        same = same[pd.Series([fits(p, first, last) for p in same.itertuples()], index=same.index, dtype=bool)]
        raa_given = same.raa_name.map(lambda n: (str(n).split(",")[1].split() or [""])[0] if "," in str(n) else "")
        c = same[raa_given.map(lambda rg: any(same_given(rg, x) for x in givens)).astype(bool)]
        init = re.match(r"\s*([A-Z])\.", str(r.NAAM))
        if init and len({(p.raa_name, years(p)) for p in c.itertuples()}) > 1:
            # several index first names: rc2's initial picks (Oetgens: Frans / Anthony; "A. Oetgens" → Anthony)
            by_init = c[c.raa_name.map(lambda n: fold((str(n).split(",")[1].split() or [""])[0] if "," in str(n) else "")[:1]
                                       == fold(init.group(1)))]
            if len(by_init):
                c = by_init
        raa_init_ok = "" if not init or not len(c) else "yes" if any(
            fold((str(n).split(",")[1].split() or [""])[0] if "," in str(n) else "")[:1] == fold(init.group(1))
            for n in c.raa_name) else "no"
        cur = str(r.matched_id)
        ids = list(c.index)
        persons = {(p.raa_name, years(p)) for p in c.itertuples()}
        gs = sorted({x for x in givens})
        two_men = any(not same_given(x, y) for i, x in enumerate(gs) for y in gs[i + 1:])
        if cur in ids and len(persons) == 1:
            ids = [cur] + [k for k in ids if k != cur]
        verdict = ("agree" if cur in ids and len(persons) == 1 else "agree, also others" if cur in ids
                   else "differs" if ids else "no RAA by index")
        cur_p = raa.loc[cur] if cur in raa.index else None
        rows.append({"unified_id": u, "delegate": r.NAAM, "province": r.PROV,
                     "attendance": f"{str(span.loc[u, 'min'])[:10]} … {str(span.loc[u, 'max'])[:10]}",
                     "index": " | ".join(f"vol. {e.vol}: {e.entry[:160]}" for e in g.itertuples()),
                     "index given": ", ".join(sorted(set(g.given))), "coverage": g.coverage.max(),
                     "current RAA": cur, "current RAA person": "" if cur_p is None else f"{cur_p.raa_name} ({years(cur_p)})",
                     "RAA by index": "; ".join(f"{k} {raa.loc[k, 'raa_name']} ({years(raa.loc[k])})" for k in ids),
                     "n RAA by index": len(persons), "verdict": verdict,
                     "initial agrees": initial_agrees(r.NAAM, g.given),
                     "index names more than one man": two_men,
                     "RAA initial agrees": raa_init_ok,
                     "same surname, fits in time (other first name)": "; ".join(
                         f"{k} {p.raa_name} ({years(p)})" for k, p in same.drop(index=ids).head(4).iterrows())})
    m = pd.DataFrame(rows).sort_values(["verdict", "province", "delegate"])
    m.to_csv(OUT / "rgp_index_delegates_vol1_7_matches.csv", index=False)
    print("index entries per volume:", idx.vol.value_counts().sort_index().to_dict())
    print("entries with months:", int((idx.months != "").sum()), " matched to rc2:", int((idx.unified_id != "").sum()),
          " ties:", int(idx.tie.sum()))
    print("rc2 delegates with an index entry:", len(m), m.verdict.value_counts().to_dict())


if __name__ == "__main__":
    main()
