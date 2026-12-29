# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "tabulate", "openpyxl"]
# ///
"""How likely is a person link in a 1705–1795 build to be right? An estimate from the rows a human already
decided (user, 2026-12-22: "could you provide a probability based on earlier rows?"). Read-only.

Labelled examples: every row whose final id comes from a human correction (``manual``, ``approved_manual``
in the build's layer table) and that changed the id: the id chosen is a right link, the id it replaced a
wrong one (on the same row: same day, same written form). Assumes those decisions are right (the user:
"mostly").

Three checks on a (row, person) link:
  life   the person is alive and 18+ that year (RAA life, else the hypothetical life)
  name   the person's surname or heerlijkheid fits the written form (``add_raa_evidence.Raa.name_fits``;
         for added delegates: a surname word of ≥4 letters in the form)
  vote   what the other rows with the same cleaned form within ±2 years are linked to: the same person
         (agree), another (disagree), or no other rows (none)
→ 12 patterns. P(pattern | right) and P(pattern | wrong) come from the labelled examples (add-one).

The reviewed rows are a selection (people looked at suspect rows), so their share of wrong links is not the
base rate. The base rate π of wrong links is fitted to the whole build: the mixture
(1−π)·P(pattern|right) + π·P(pattern|wrong) that best explains the build's pattern counts (maximum
likelihood). Each row's P(right) follows by Bayes; the expected precision is their mean. Interval: 200
bootstrap resamples of examples and rows (fixed seed).

Independent test (user: "the appointments … not complete but a signal"): SG credentials read in the
resolutions (``add_raa_evidence.APPOINTMENTS``), matched to one person by surname and given names or initials
(as ``add_raa_evidence.credentials``). A link is "appointed" when that person has a credential in the same
year or up to 6 years before. Not used in the model; reported per P(right) band and for the right and wrong
links of the examples. No credential is no verdict: the selection is incomplete.

What it does not measure: names the parser missed (recall). That needs a hand-checked sample of lists.

Outcome on build 20261222_recovered: degenerate (π = 0): the reviewed rows are a selection and their rates
do not transfer; the script then says so and gives only the likelihood ratios. A base rate needs a random,
hand-checked sample.

Caveats: the vote uses the build's current links (after the human decisions), which helps the chosen ids
in the examples; the checks are treated as one pattern, not as independent evidence.

Writes ``1705_1795/audit/<DATE>/link_probability.md`` and ``link_probability_rows.parquet``.
Run: ``uv run scripts/link_probability_1705_1795.py --date 20261222_recovered``
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
sys.path.insert(0, str(Path(__file__).parent))
import remaining_problems_1705_1795 as rp  # noqa: E402

WS = local_path("worksheet")
HUMAN = {"manual", "approved_manual"}
VOTE_YEARS = 2
PATTERNS = [(l, n, v) for l in (True, False) for n in (True, False) for v in ("agree", "disagree", "none")]


def vote_table(form: pd.Series, year: pd.Series, pid: pd.Series) -> dict:
    """(form, year) -> Counter of person ids over the rows with that form in year ±2."""
    by = defaultdict(Counter)
    for f, y, p in zip(form, year, pid):
        if f:
            by[(f, int(y))][str(p)] += 1
    out = {}
    for (f, y) in list(by):
        c = Counter()
        for yy in range(y - VOTE_YEARS, y + VOTE_YEARS + 1):
            c.update(by.get((f, yy), {}))
        out[(f, y)] = c
    return out


def vote_state(votes: dict, form: str, year: int, pid: str, own: str) -> str:
    """agree / disagree / none for pid, over the other rows (the row's own current link left out)."""
    c = Counter(votes.get((form, int(year)), {}))
    c[own] -= 1
    c = +c
    if not c:
        return "none"
    top = max(c.values())
    return "agree" if c.get(pid, 0) == top else "disagree"


def fit_pi(counts: np.ndarray, p_right: np.ndarray, p_wrong: np.ndarray) -> float:
    """Maximum-likelihood share of wrong links in the mixture (grid, then refined)."""
    grid = np.linspace(0, 0.6, 601)
    ll = [(counts * np.log((1 - g) * p_right + g * p_wrong)).sum() for g in grid]
    g0 = grid[int(np.argmax(ll))]
    fine = np.linspace(max(0, g0 - 0.001), min(0.6, g0 + 0.001), 201)
    ll = [(counts * np.log((1 - g) * p_right + g * p_wrong)).sum() for g in fine]
    return float(fine[int(np.argmax(ll))])


def estimate(lab: pd.DataFrame, pop: pd.Series) -> dict:
    """lab: pattern, right (bool); pop: the build's patterns. Returns π, P(right|pattern), precision."""
    idx = {p: i for i, p in enumerate(PATTERNS)}
    cr = np.ones(len(PATTERNS)); cw = np.ones(len(PATTERNS))
    for p, r in zip(lab["pattern"], lab["right"]):
        (cr if r else cw)[idx[p]] += 1
    p_right, p_wrong = cr / cr.sum(), cw / cw.sum()
    counts = np.zeros(len(PATTERNS))
    for p, n in pop.value_counts().items():
        counts[idx[p]] = n
    pi = fit_pi(counts, p_right, p_wrong)
    post = (1 - pi) * p_right / ((1 - pi) * p_right + pi * p_wrong)
    return {"pi": pi, "post": dict(zip(PATTERNS, post)), "precision": float((counts * post).sum() / counts.sum()),
            "p_right": dict(zip(PATTERNS, p_right)), "p_wrong": dict(zip(PATTERNS, p_wrong)),
            "counts": dict(zip(PATTERNS, counts))}


def appointments(raa, persons: set, y0: int, y1: int, dates: bool = False) -> dict[int, list]:
    """Person id (RAA, canonical) -> years (dates=True: days) of an SG credential naming him, for the given persons only:
    a surname in the text (≥0.85 to one of their surname keys, tokens matched once each), given names or
    initials before it agreeing with exactly one of the persons alive then."""
    import re
    from difflib import get_close_matches, SequenceMatcher
    from add_raa_evidence import APPOINTMENTS, PARTICLES, TITLES, fold, initials, words
    key_to = defaultdict(set)
    for pid in persons:
        if pid in raa.p.index:
            for k in words(raa.p.at[pid, "geslachtsnaam"]):
                if len(k) >= 4:
                    key_to[k].add(pid)
    keys = sorted(key_to)
    d = pd.read_parquet(APPOINTMENTS, columns=["date", "year", "resolutions_text"])
    d = d[(d["year"] >= y0) & (d["year"] <= y1)]
    cache: dict[str, list[str]] = {}
    out = defaultdict(list)
    for r in d.itertuples(index=False):
        toks = re.findall(r"[A-Za-zÀ-ÿ]+\.?", str(r.resolutions_text or ""))
        fl = [fold(t) for t in toks]
        year = int(r.year)
        for i, f in enumerate(fl):
            if len(f) < 4:
                continue
            if f not in cache:
                cache[f] = get_close_matches(f, keys, n=3, cutoff=0.85)
            if not cache[f]:
                continue
            j, given = i - 1, []
            while j >= 0 and fl[j] in ("van", "vande", "vander", "de", "ter", "ten", "tot"):
                j -= 1
            while j >= 0 and len(given) < 4 and toks[j][0].isupper() and fl[j] not in TITLES and fl[j] not in PARTICLES:
                given.insert(0, toks[j])
                j -= 1
            if not given:
                continue
            day = pd.Timestamp(year, 6, 30)
            cands = {c for k in cache[f] for c in key_to[k] if raa.alive(c, day) is not False}
            gi = initials(" ".join(given))
            full = [fold(g) for g in given if len(g.strip(".")) > 2]
            hit = []
            for c in cands:
                vn = [fold(v) for v in str(raa.p.at[c, "voornaam"] or "").split()]
                by_name = full and all(any(SequenceMatcher(None, a, b).ratio() >= 0.75 for b in vn) for a in full)
                if by_name or (not full and initials(raa.p.at[c, "voornaam"])[:len(gi)] == gi):
                    hit.append(c)
            if len(hit) == 1:
                out[hit[0]].append(pd.Timestamp(str(r.date)[:10]) if dates else year)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True)
    ap.add_argument("--ws", type=Path, default=WS)
    ap.add_argument("--boot", type=int, default=200)
    a = ap.parse_args(argv)
    audit = ROOT / "1705_1795/audit" / a.date
    x = pd.read_parquet(audit / "remaining_problems_rows.parquet", columns=["src_row", "j", "form", "delegate_id", "type"])
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{a.date}.parquet",
                        columns=["src_row", "delegate_id", "fullname", "geboortejaar", "overlijdensjaar", "minjaar", "maxjaar"])
    L = rp.life_table(a.ws, b).set_index("pid")
    from add_raa_evidence import Raa
    raa = Raa()
    x["delegate_id"] = x["delegate_id"].astype(str)
    x = x[x["delegate_id"].map(rp.is_person)].reset_index(drop=True)

    name_cache: dict = {}

    def name_ok(pid: str, form: str) -> bool:
        k = (pid, form)
        if k not in name_cache:
            if pid.isdigit():
                q = raa.pid(pid)
                name_cache[k] = bool(form) and q in raa.p.index and raa.name_fits(q, form)
            else:
                ws = rp.surname_words(L.at[pid, "fullname"]) if pid in L.index else []
                name_cache[k] = bool(form) and any(w[:4] in form for w in ws)
        return name_cache[k]

    life_cache: dict = {}

    def life_ok(pid: str, year: int) -> bool:
        k = (pid, year)
        if k not in life_cache:
            life_cache[k] = rp.fits(L, pid, year)
        return life_cache[k]

    votes = vote_table(x["form"], x["j"], x["delegate_id"])

    def pattern(pid, form, year, own):
        return (life_ok(pid, int(year)), name_ok(pid, form), vote_state(votes, form, year, pid, own))

    x["pattern"] = [pattern(p, f, y, p) for p, f, y in zip(x["delegate_id"], x["form"], x["j"])]

    # labelled examples from human decisions that changed the id
    E = pd.read_csv(audit / "bake_layers_fixed.csv", dtype=str)
    E = E[(E["decides"] == "True") & E["source"].isin(HUMAN) & (E["noop"] != "True")]
    E = E[E["to_id"].astype(str) != E["before"].astype(str)]
    E["src_row"] = E["src_row"].astype(float).astype(int)
    xi = x.set_index("src_row")
    lab = []
    for r in E.itertuples(index=False):
        if r.src_row not in xi.index:
            continue
        row = xi.loc[r.src_row]
        own = row["delegate_id"]
        for pid, right in ((str(r.to_id), True), (str(r.before), False)):
            if rp.is_person(pid):
                lab.append({"src_row": r.src_row, "source": r.source, "pid": pid, "right": right,
                            "pattern": pattern(pid, row["form"], row["j"], own)})
    lab = pd.DataFrame(lab)

    est = estimate(lab, x["pattern"])
    x["p_right"] = x["pattern"].map(est["post"])

    # independent test: SG credentials
    persons = {raa.pid(p) for p in set(x["delegate_id"]) | set(lab["pid"]) if str(p).isdigit()} - {None}
    app = appointments(raa, persons, 1699, 1795)
    yrs = {p: np.array(sorted(v)) for p, v in app.items()}

    def appointed(pid, year) -> bool:
        q = raa.pid(pid) if str(pid).isdigit() else None
        v = yrs.get(q)
        return v is not None and bool(((v <= year) & (v >= year - 6)).any())

    x["appointed"] = [appointed(p, y) for p, y in zip(x["delegate_id"], x["j"])]
    lab = lab.merge(x[["src_row", "j"]], on="src_row", how="left")
    lab["appointed"] = [appointed(p, y) for p, y in zip(lab["pid"], lab["j"])]
    x["band"] = pd.cut(x["p_right"], [0, 0.5, 0.8, 0.95, 0.99, 1.0001], right=False,
                       labels=["<0.5", "0.5–0.8", "0.8–0.95", "0.95–0.99", "≥0.99"])
    A = x.groupby("band", observed=True).agg(rows=("src_row", "size"), mean_p=("p_right", "mean"),
                                             appointed=("appointed", "mean")).reset_index()
    A["mean_p"] = A["mean_p"].round(3)
    A["appointed"] = (100 * A["appointed"]).round(1).astype(str) + "%"
    AL = lab.groupby("right").agg(links=("pid", "size"), appointed=("appointed", "mean")).reset_index()
    AL["appointed"] = (100 * AL["appointed"]).round(1).astype(str) + "%"
    AL["right"] = AL["right"].map({True: "chosen by a human", False: "replaced by a human"})
    rng = np.random.default_rng(20261222)
    boots = []
    for _ in range(a.boot):
        lb = lab.iloc[rng.integers(0, len(lab), len(lab))]
        pb = x["pattern"].iloc[rng.integers(0, len(x), len(x))]
        boots.append(estimate(lb, pb)["precision"])
    lo, hi = np.percentile(boots, [2.5, 97.5])

    T = pd.DataFrame([{"life ok": p[0], "name fits": p[1], "vote": p[2], "rows": int(est["counts"][p]),
                       "P(pattern|right)": round(est["p_right"][p], 4), "P(pattern|wrong)": round(est["p_wrong"][p], 4),
                       "P(right|pattern)": round(est["post"][p], 3),
                       "expected wrong rows": int(round(est["counts"][p] * (1 - est["post"][p])))} for p in PATTERNS])
    x["decade"] = (x["j"] // 10) * 10
    D = x.groupby("decade").agg(rows=("src_row", "size"), precision=("p_right", "mean")).reset_index()
    D["expected wrong rows"] = ((1 - D["precision"]) * D["rows"]).round().astype(int)
    D["precision"] = D["precision"].round(3)
    x.drop(columns=["pattern"]).assign(life_ok=[p[0] for p in x["pattern"]], name_ok=[p[1] for p in x["pattern"]],
                                       vote=[p[2] for p in x["pattern"]]) \
        .to_parquet(audit / "link_probability_rows.parquet", index=False)
    n = len(x)
    degenerate = est["pi"] < 0.001 or est["pi"] > 0.59
    verdict = ([f"**No estimate: the fit is degenerate (π = {est['pi']:.3f}).** The reviewed rows are a selection "
                "(suspect rows; the life check fails on "
                f"{100 * (1 - sum(v for k, v in est['p_right'].items() if k[0])):.1f}% of the ids humans chose; the vote "
                "counts the links after the human decisions), so their pattern rates do not carry over to the build. "
                "The per-pattern likelihood ratios below still rank rows by risk; a base rate needs a random, "
                "hand-checked sample (stratified by pattern).", ""] if degenerate else
               [f"**Expected precision {est['precision']:.3f}** (95% interval {lo:.3f}–{hi:.3f}, {a.boot} bootstrap "
                f"resamples): about {int(round(n * (1 - est['precision']))):,} wrong rows.", ""])
    T["likelihood ratio right:wrong"] = (T["P(pattern|right)"] / T["P(pattern|wrong)"]).round(2)
    md = [f"# Link probability, build {a.date}", "",
          f"Labelled examples: {int(lab['right'].sum()):,} right and {int((~lab['right']).sum()):,} wrong links, from "
          f"{lab['src_row'].nunique():,} rows a human decided ({', '.join(sorted(HUMAN))}) where the id changed.", "",
          f"Linked rows: {n:,}. Fitted share of wrong links π = **{est['pi']:.3f}**.", "",
          *verdict,
          "Recall (names the parser missed) is not measured here.", "",
          "## Per pattern", "", T.to_markdown(index=False), "", "## Per decade", "", D.to_markdown(index=False), "",
          "## Independent test: SG credentials (not in the model; incomplete, a signal)", "",
          f"Credentials matched to one person: {sum(len(v) for v in app.values()):,} for {len(app):,} persons.", "",
          "Rows per band of P(right), and the share with a credential of the linked person in the same year or "
          "up to 6 years before:", "", A.to_markdown(index=False), "",
          "The labelled examples:", "", AL.to_markdown(index=False), ""]
    (audit / "link_probability.md").write_text("\n".join(md))
    print("\n".join(md[:9]))
    print(T.to_string(index=False))
    print(D.to_string(index=False))
    print(A.to_string(index=False))
    print(AL.to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
