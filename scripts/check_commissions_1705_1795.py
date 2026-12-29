#!/usr/bin/env python3
"""Cross-check the 1705–1795 release against appointment commissions (formulation track R).

Reads ``<formulation_output>/aanstelling_selected.parquet`` (read-only), builds a commission
table (date, province, rough name, office, predecessor, term), matches names to RAA (given name as identity
check on a full name — not HTR matching), and flags release delegate ids where:

- attendance falls before the person's first matched commission;
- a commission in that year names another RAA person with the same surname stem in the province;
- an obvious review reversal put rows on a code person with no commission for those years.

Writes ``1705_1795/commissions/appointments_1705_1795.csv``,
``1705_1795/commissions/release_commission_checks.csv``, and ``docs/CHECK_COMMISSIONS_1705_1795.md``.
Read-only towards formulation and the release inputs.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
FORM = local_path("formulation_output") / "aanstelling_selected.parquet"
RAA = local_path("raa_abbrd")
RELEASE = ROOT / "release/release_20261221_rc6"
ATT = RELEASE / "attendance_1705_1795_20261221.json"
DEL = RELEASE / "delegates_1705_1795_20261221.json"
REVERSALS = ROOT / "1705_1795/corrections/obvious_review_reversals.csv"
OUT_DIR = ROOT / "1705_1795/commissions"
DOC = ROOT / "docs/CHECK_COMMISSIONS_1705_1795.md"

PROVINCES = [
    "Holland en Westvriesland",
    "Holland",
    "Zeeland",
    "Utrecht",
    "Gelderland",
    "Friesland",
    "Vriesland",
    "Groningen",
    "Stad en Lande",
    "Overijssel",
    "Overyssel",
]
PROV_NORM = {
    "holland en westvriesland": "Holland",
    "holland": "Holland",
    "zeeland": "Zeeland",
    "utrecht": "Utrecht",
    "gelderland": "Gelderland",
    "friesland": "Friesland",
    "vriesland": "Friesland",
    "groningen": "Groningen",
    "stad en lande": "Groningen",
    "overijssel": "Overijssel",
    "overyssel": "Overijssel",
}
PROV_RE = re.compile(
    r"(?:Staten|Staaten|Gedeputeerde\s+Staten)\s+(?:van\s+)?(?:de\s+)?(?:Provintie|Provincie)?\s*(?:van\s+)?"
    r"(" + "|".join(re.escape(p) for p in PROVINCES) + r")",
    re.I,
)
PRE = {"van", "de", "der", "den", "ten", "ter", "tot", "het", "het", "mr", "heer", "heere", "den", "zon", "zoon",
       "soon", "anthonis", "antonis", "anthonys", "anthonysz"}
OFFICE_RE = re.compile(
    r"(?i)(burgemeester|borgermeester|burgermr|raad(?:tsheer|t)?|griffier|pensionaris|grietman|vroedschap)"
)
PRED_RE = re.compile(
    r"in\s+plaets?e?\s+van\s+(?:den\s+)?(?:Heere|hee(?:re|r))\s+([^,;.]{4,80})",
    re.I,
)
TERM_RE = re.compile(r"(?i)\b(tot\s+[^\s,;.]{2,20}|ingaande\s+met\s+[^\s,;.]{2,40})")


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return s.replace("y", "ij").replace("ck", "k").replace("gh", "g")


def words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", fold(s)) if w not in PRE and len(w) >= 3]


def surname_stem(name: str) -> str:
    ws = words(name)
    if len(ws) >= 2 and ws[-1] in {"zoon", "soon"}:
        ws = ws[:-1]  # … Slicher Antonis Zoon
    if ws and re.match(r"anthon", ws[-1]):
        ws = ws[:-1]  # … Slicher Anthonysz
    return ws[-1][:5] if ws else ""


def given4(name: str) -> str:
    raw = re.sub(r"(?i)^(mr\.?|heer|heere|den|de)\s+", "", str(name).strip())
    parts = re.findall(r"[A-Za-zÀ-ÿ]{2,}", raw)
    return fold(parts[0])[:4] if parts else ""


def province_from_text(text: str) -> str:
    m = PROV_RE.search(text or "")
    if not m:
        return ""
    key = fold(m.group(1)).replace(" ", "")
    if "westvries" in key or key == "holland":
        return "Holland"
    return PROV_NORM.get(key, m.group(1))


def split_names(rough: str, holland_multi: str) -> list[str]:
    out: list[str] = []
    for chunk in (rough, holland_multi):
        if not chunk or (isinstance(chunk, float) and pd.isna(chunk)):
            continue
        for part in re.split(r";\s*", str(chunk)):
            part = re.sub(r"\s*;\s*.*$", "", part)  # drop province tails glued by extractor
            part = part.split(";")[0].strip()
            if part and len(part) >= 4:
                out.append(part)
    seen: set[str] = set()
    deduped = []
    for n in out:
        k = fold(n)
        if k not in seen:
            seen.add(k)
            deduped.append(n)
    return deduped


def refresh_names(frame: pd.DataFrame) -> pd.DataFrame:
    form_root = local_path("formulation")
    if not (form_root / "formulation/aanstelling_cues.py").exists():
        return frame
    sys.path.insert(0, str(form_root))
    from formulation.aanstelling_cues import extract_rough_names  # noqa: WPS433

    texts = frame.resolutions_text.fillna("").astype(str)
    need = frame.n_rough_names.fillna(0) == 0
    if need.any():
        extra = texts[need].map(lambda t: "; ".join(extract_rough_names(t)))
        frame = frame.copy()
        frame.loc[need, "rough_names"] = extra
    return frame


def raa_index() -> tuple[pd.DataFrame, dict[str, list[str]]]:
    ab = pd.read_parquet(RAA)
    ab = ab[pd.to_numeric(ab.id_latest, errors="coerce").notna()].copy()
    ab["k"] = pd.to_numeric(ab.id_latest).astype(int).astype(str)
    num = lambda s: pd.to_numeric(s, errors="coerce")  # noqa: E731

    people = ab.groupby("k").apply(
        lambda g: pd.Series({
            "fullname": g.fullname.iloc[0],
            "stem": fold(g.geslachtsnaam.iloc[0])[:5],
            "given4": fold(str(g.voornaam.iloc[0]).split()[0] if str(g.voornaam.iloc[0]).split() else "")[:4],
            "province": g.provincie.iloc[0],
            "born": num(g.geboortejaar).min(),
            "died": num(g.overlijdensjaar).max(),
        }),
        include_groups=False,
    )
    by_stem_prov: dict[str, list[str]] = {}
    for k, r in people.iterrows():
        p = str(r.province or "")
        key = f"{r.stem}|{fold(p)}"
        by_stem_prov.setdefault(key, []).append(str(k))
    return people, by_stem_prov


def match_raa(
    name: str,
    province: str,
    people: pd.DataFrame,
    by_stem_prov: dict[str, list[str]],
) -> tuple[str, str, str]:
    """Return (raa_id, status, note)."""
    stem5 = surname_stem(name)[:5]
    g4 = given4(name)
    if not stem5:
        return "", "none", "no surname in rough name"
    prov = province or ""
    pref = f"{stem5}|"
    ids: list[str] = []
    if prov:
        ids.extend(by_stem_prov.get(f"{stem5}|{fold(prov)}", []))
    for bk, ks in by_stem_prov.items():
        if bk.startswith(pref):
            for k in ks:
                if k not in ids:
                    ids.append(k)
    candidates: list[tuple[float, str, str, str]] = []
    for k in ids:
        r = people.loc[k]
        if prov and fold(r.province) != fold(prov):
            continue
        ratio = SequenceMatcher(None, r.stem, stem5).ratio()
        if ratio < 0.85:
            continue
        score = (2 if r.given4 == g4 else 0) + ratio
        candidates.append((score, str(k), str(r.fullname), str(r.given4)))
    if not candidates:
        return "", "none", f"no RAA for stem={stem5} prov={prov or '?'}"
    candidates.sort(reverse=True)
    best = candidates[0]
    if len(candidates) > 1 and candidates[1][0] >= best[0] - 0.05:
        ids_s = ", ".join(c[1] for c in candidates[:4])
        return best[1], "ambiguous", f"also {ids_s}"
    status = "given+stem" if best[3] == g4 else "stem_only"
    return best[1], status, best[2]


def build_commissions(
    frame: pd.DataFrame, people: pd.DataFrame, by_stem_prov: dict[str, list[str]],
) -> pd.DataFrame:
    rows: list[dict] = []
    for rec in frame.itertuples():
        text = rec.resolutions_text or ""
        prov = province_from_text(text)
        preds = "; ".join(m.group(1).strip() for m in PRED_RE.finditer(text))
        terms = "; ".join(m.group(1).strip() for m in TERM_RE.finditer(text))
        off = "; ".join(sorted(set(OFFICE_RE.findall(text))))
        for name in split_names(rec.rough_names, getattr(rec, "holland_multi_names", "")):
            raa_id, status, note = match_raa(name, prov, people, by_stem_prov)
            rows.append({
                "resolution_id": rec.id,
                "date": rec.date,
                "year": int(rec.year),
                "province": prov,
                "rough_name": name,
                "office_hint": off,
                "predecessor": preds,
                "term_hint": terms,
                "raa_id": raa_id,
                "raa_match": status,
                "raa_note": note,
            })
    return pd.DataFrame(rows)


def release_checks(comm: pd.DataFrame) -> pd.DataFrame:
    att = pd.DataFrame(json.load(open(ATT)))
    att["year"] = (pd.to_datetime(att.date, unit="ms") if pd.api.types.is_numeric_dtype(att.date) else pd.to_datetime(att.date)).dt.year   # ms (old releases) or ISO
    delg = pd.DataFrame(json.load(open(DEL))).set_index("id")
    att["raa_nr"] = att.id.map(delg.RAA_nr)
    att["delegate_name"] = att.id.map(delg.delegate_name)
    att["provincie"] = att.id.map(delg.provincie)

    first_comm = (comm[comm.raa_id != ""].groupby("raa_id")["year"].min().astype(int).to_dict())
    comm_by_year_stem: dict[tuple[int, str, str], list[tuple[str, str]]] = {}
    for r in comm.itertuples():
        if not r.raa_id:
            continue
        stem = surname_stem(r.rough_name)
        key = (int(r.year), fold(r.province), stem)
        comm_by_year_stem.setdefault(key, []).append((r.raa_id, r.rough_name))

    out: list[dict] = []
    for gid, g in att.groupby("id"):
        raa = str(g.raa_nr.iloc[0])
        if raa in ("-1", "nan", "None") or not raa.isdigit():
            continue
        ymin, ymax = int(g.year.min()), int(g.year.max())
        fc = first_comm.get(raa)
        if fc and ymin < fc:
            n = int((g.year < fc).sum())
            out.append({
                "g_id": gid, "delegate_name": g.delegate_name.iloc[0], "provincie": g.provincie.iloc[0],
                "raa_nr": raa, "check": "before_first_commission",
                "detail": f"first commission {fc}; {n} rows before that",
                "rows": n, "year_from": ymin, "year_to": ymax,
            })
        stem = fold(str(g.delegate_name.iloc[0]).split(",")[0])[:5]
        prov = str(g.provincie.iloc[0])
        for y in sorted(g.year.unique()):
            key = (int(y), fold(prov), stem)
            alts = comm_by_year_stem.get(key, [])
            others = [(rid, nm) for rid, nm in alts if rid != raa]
            if others:
                n = int((g.year == y).sum())
                names = "; ".join(f"{nm} ({rid})" for rid, nm in others[:3])
                out.append({
                    "g_id": gid, "delegate_name": g.delegate_name.iloc[0], "provincie": prov,
                    "raa_nr": raa, "check": "commission_names_other",
                    "detail": f"{y}: commission names {names}",
                    "rows": n, "year_from": int(y), "year_to": int(y),
                })

    if REVERSALS.exists():
        rev = pd.read_csv(REVERSALS, dtype={"from_id": str, "to_id": str})
        comm_years = comm[comm.raa_id != ""].groupby("raa_id")["year"].apply(set).to_dict()
        for r in rev.itertuples():
            yrs = comm_years.get(r.to_id, set())
            if int(r.j) not in yrs:
                out.append({
                    "g_id": "", "delegate_name": "", "provincie": "",
                    "raa_nr": r.to_id, "check": "reversal_no_commission",
                    "detail": f"{r.j}-{r.m:02d}-{r.d:02d} {r.lowerpattern} review->{r.to_id} (code person)",
                    "rows": 1, "year_from": int(r.j), "year_to": int(r.j),
                })
    return pd.DataFrame(out).sort_values(["check", "rows"], ascending=[True, False])


def _md_table(df: pd.DataFrame) -> str:
    df = df.reset_index(drop=True)
    out = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    for row in df.itertuples(index=False):
        out.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |")
    return "\n".join(out)


def write_doc(comm: pd.DataFrame, checks: pd.DataFrame) -> None:
    lines = [
        "# 1705–1795: release vs appointment commissions",
        "",
        f"Generated from `{FORM.name}` and `{RELEASE.name}`.",
        "",
        "## Commission table",
        "",
        f"- Resolutions 1700–1796 in selection: **{comm.resolution_id.nunique()}**",
        f"- Name rows (rough spans): **{len(comm)}**",
        f"- Matched to RAA (any): **{int((comm.raa_id != '').sum())}**",
        f"- Match with given+stem: **{int((comm.raa_match == 'given+stem').sum())}**",
        "",
        "### Probe families (QUALITY_1705_1795 §3)",
        "",
    ]
    for fam in ("Slicher", "Bergsma", "Hogendorp", "Rouse", "Wichers"):
        sub = comm[comm.rough_name.str.contains(fam, case=False, na=False)]
        if sub.empty:
            continue
        lines.append(f"**{fam}** ({len(sub)} rows):")
        for r in sub.sort_values("date").head(6).itertuples():
            lines.append(f"- {r.date} {r.province}: {r.rough_name} → RAA {r.raa_id or '?'} ({r.raa_match})")
        lines.append("")
    lines += ["## Release checks", ""]
    if checks.empty:
        lines.append("(no rows)")
    else:
        summary = checks.groupby("check").agg(rows=("rows", "sum"), findings=("check", "size")).reset_index()
        lines.append(_md_table(summary))
        lines.append("")
        lines.append("### Largest `before_first_commission`")
        lines.append("")
        top = checks[checks.check == "before_first_commission"].head(15)
        if not top.empty:
            lines.append(_md_table(top[["g_id", "delegate_name", "rows", "detail"]]))
    DOC.write_text("\n".join(lines) + "\n")


def main() -> None:
    if not FORM.exists():
        raise SystemExit(f"missing {FORM}")
    if not RAA.exists():
        raise SystemExit(f"missing {RAA}")
    raw = pd.read_parquet(FORM)
    raw = raw[(raw.year >= 1700) & (raw.year <= 1796)].copy()
    raw = refresh_names(raw)
    people, by_stem_prov = raa_index()
    comm = build_commissions(raw, people, by_stem_prov)
    checks = release_checks(comm)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    comm.sort_values(["date", "rough_name"]).to_csv(OUT_DIR / "appointments_1705_1795.csv", index=False)
    checks.to_csv(OUT_DIR / "release_commission_checks.csv", index=False)
    write_doc(comm, checks)
    print(f"commissions: {len(comm)} name rows -> {OUT_DIR / 'appointments_1705_1795.csv'}")
    print(f"release checks: {len(checks)} findings -> {OUT_DIR / 'release_commission_checks.csv'}")
    print(f"doc -> {DOC}")


if __name__ == "__main__":
    main()