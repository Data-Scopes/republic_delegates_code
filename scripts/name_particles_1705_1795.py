#!/usr/bin/env python3
"""Particles ("van", "de", "tot" …) in the delegates' names, 1705–1795: how often they vary, and what they did to
recognition. Rough figures for the data paper fact sheet (``docs/DATA_PAPER_FACTS.md`` §5).

1. Variation: per man (at least MIN_ROWS rows) his most frequent written form, with particles, is compared with
   every reading whose name part (particles stripped) equals his usual name part: the particle is missing, added
   or another one. Also: readings that differ from the usual form only in spacing (glued particles, hyphens).
2. Levenshtein: normalised similarity, with and without particles, for a few pairs (the pipeline accepted > 0.8).
3. Corrections: for each correction in the worksheet's ``corrections.json`` (from_id → to_id), the written form is
   compared with the RAA names of both men, with and without particles: same surname (namesakes), names that
   differ only in a particle, the particle tipping the match, the wrong man above 0.8 only thanks to the particle.

Only what the checks can see: errors that review never found, and names never linked, are not counted.

Run: ``uv run --with pandas --with pyarrow --with rapidfuzz scripts/name_particles_1705_1795.py
[--bake PARQUET] [--corrections JSON]``
"""
from __future__ import annotations

import argparse
import json
import pickle
import re
import sys
from pathlib import Path

import pandas as pd
from rapidfuzz.distance import Levenshtein

sys.path.insert(0, str(Path(__file__).resolve().parent))
from htr_name_noise_1705_1795 import BAKE, PARTICLES, measure  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
CORRECTIONS = local_path("worksheet") / "corrections.json"
EXTAB = local_path("raa_extab")
# for comparing with RAA names: glued particles count as particles too
PART2 = re.compile(r"^((van|de|der|den|d|ten|ter|tot|la|le|vander|vanden|vande)\b[ ']*)+")
PAIRS = [("van eck", "eck"), ("van essen", "essen"), ("van lynden", "lynden"),
         ("van heeckeren tot den brantzenborgh", "heeckeren tot den brantzenborgh"), ("vanessen", "van essen"),
         ("van essen", "van ressen"), ("essen", "ressen"), ("van lynden", "van leyden"), ("lynden", "leyden"),
         ("van der meer", "van der does"), ("meer", "does")]


def nz(s) -> str:
    return "" if s is None or s != s else re.sub(r"\s+", " ", str(s).strip().lower())


def lead(s: str) -> str:
    m = PARTICLES.match(s)
    return m.group(0).strip() if m else ""


def variation(raw: pd.DataFrame) -> None:
    p = measure(raw)
    p["w"] = p.lowerpattern.map(nz)
    p["uw"] = p.delegate_id.map(p.groupby("delegate_id").w.agg(lambda s: s.value_counts().index[0]))
    has = p.uw.map(lead) != ""
    print(f"men with a particle in the usual form: {has.groupby(p.delegate_id).first().sum()} of "
          f"{p.delegate_id.nunique()}; their rows {has.sum():,} of {len(p):,}")
    diff = p[p.w != p.uw]
    spacing = diff[diff.w.str.replace(" ", "") == diff.uw.str.replace(" ", "")]
    print(f"differs only in spacing: {len(spacing):,} rows")
    print(spacing[["w", "uw"]].value_counts().head(8).to_string())
    part = diff[(diff.w.str.replace(" ", "") != diff.uw.str.replace(" ", "")) & (diff.f == diff.usual)]
    t = pd.DataFrame({"read": part.w.map(lead), "usual": part.uw.map(lead)})
    kind = (t.read == "").map({True: "missing"}).fillna((t.usual == "").map({True: "added"})).fillna("other")
    print(f"name part the same, particle differs: {len(part):,} rows; " + str(kind.value_counts().to_dict()))


def similarities() -> None:
    for a, b in PAIRS:
        print(f"  {a!r:40} {b!r:36} {Levenshtein.normalized_similarity(a, b):.2f}")


def corrections(raw: pd.DataFrame, path: Path) -> None:
    c = pd.DataFrame.from_dict(json.load(open(path)), orient="index")
    c.index = c.index.astype(int)
    c = c[c.from_id.notna() & c.to_id.notna() & (c.from_id.astype(str) != c.to_id.astype(str))]
    w = raw.drop_duplicates("src_row").set_index("src_row").lowerpattern
    x = pickle.load(open(EXTAB, "rb"))["persoon"]
    name = {str(int(i)): (nz(t) + " " + nz(g)).strip()
            for i, t, g in zip(x.id, x.tussenvoegsel, x.geslachtsnaam) if i == i}
    for i, t, g in raw.drop_duplicates("cons_id_str")[["cons_id_str", "tussenvoegsel", "geslachtsnaam"]] \
            .itertuples(index=False):
        name.setdefault(str(i), (nz(t) + " " + nz(g)).strip())
    c["written"] = c.index.map(w).map(nz)
    c["fn"], c["tn"] = c.from_id.astype(str).map(name), c.to_id.astype(str).map(name)
    c = c[(c.written.str.len() > 0) & c.fn.notna() & c.tn.notna() & (c.fn != "") & (c.tn != "")]
    st = lambda s: PART2.sub("", s).strip()  # noqa: E731
    sim = Levenshtein.normalized_similarity
    print(f"corrections with a written form and both names: {len(c):,}; by source {c.source.value_counts().to_dict()}")
    same = c[c.fn.map(st) == c.tn.map(st)]
    print(f"same surname (namesakes): {len(same):,}; the two RAA names differ only in a particle: "
          f"{(same.fn != same.tn).sum():,}")
    d = c[c.fn.map(st) != c.tn.map(st)].copy()
    d["wf"] = [sim(a, b) for a, b in zip(d.written, d.fn)]
    d["wt"] = [sim(a, b) for a, b in zip(d.written, d.tn)]
    d["sf"] = [sim(st(a), st(b)) for a, b in zip(d.written, d.fn)]
    d["stt"] = [sim(st(a), st(b)) for a, b in zip(d.written, d.tn)]
    flip = d[(d.wf >= d.wt) & (d.stt > d.sf)]
    infl = d[(d.wf > 0.8) & (d.sf <= 0.8)]
    print(f"different surname in the RAA: {len(d):,}")
    print(f"  particle tipped it (with particles closer to the wrong man, without to the right): {len(flip):,}")
    print(flip[["written", "fn", "tn"]].value_counts().head(5).to_string())
    print(f"  wrong man above 0.8 only thanks to the particle: {len(infl):,}")
    print(infl[["written", "fn", "tn"]].value_counts().head(5).to_string())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bake", type=Path, default=BAKE)
    ap.add_argument("--corrections", type=Path, default=CORRECTIONS)
    a = ap.parse_args()
    raw = pd.read_parquet(a.bake, columns=["src_row", "delegate_id", "lowerpattern", "j", "cons_id_str",
                                           "tussenvoegsel", "geslachtsnaam"])
    print("1. particle variation")
    variation(raw)
    print("2. Levenshtein similarity, with and without particles")
    similarities()
    print("3. corrections against particles")
    corrections(raw, a.corrections)


if __name__ == "__main__":
    main()
