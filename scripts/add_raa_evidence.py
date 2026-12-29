"""Add RAA evidence to the review reassignments workbook (in place; verdict, note and every other column stay).

    uv run --project <dighum_template>/packages/table_editor \
        python scripts/add_raa_evidence.py review/review_reassignments_1705_1795.xlsx

Both persons of every moved row are RAA persons (the ids are RAA persoon ids). For each row and each person:

  in SG     the day falls in one of his RAA terms in the Staten-Generaal (dates where the RAA has them, else
            years; an open end runs to his next SG term, at most 3 years, never past his death; gaps of up
            to 3 years between two terms are closed (since 2026-12-22): ``close_terms``)
  alive     alive and at least 18 that day: recorded birth/death, else the hypothetical life (first office
            - 34, or - 44 for a gedeputeerde; last office + 22; the rule of republicgit datamangler.py)
  name      the written form matches his surname or one of his heerlijkheden (particles left out, >= 0.8)

appointed: RAA persons whose name fits and who hold an SG credential that day (credentials from the
formulation selection of SG resolutions, matched by given names or initials; a credential counts until his
next one, at most 6 years). A credential naming exactly one man decides the hint before the vote does.
pairs tab, appointments: the credentials naming the pair's surnames in its period, with the person matched.

vote: what the same written form means in the rows where the code and the review agree, within two years
of the day, counting only persons whose name fits and who are alive then: "id (k/n)". A vote of at least
5 rows and 60% decides the hint when it agrees with code, review or (if neither fits) names another man.

raa_suggests: the RAA persons whose name fits the form and who are alive (18+) that day; if any of them sits
in the SG that day, only those. hint (evident cases first, for a cursory review):
  code right / review right   that person fits name and life, the other does not (and no other person
                              sits in the SG that day while he has no SG term)
  other person                neither fits; exactly one RAA person does (raa_suggests)
  check: ...                  anything else, with the reason (the RAA lacks many Holland and Zeeland SG terms,
                              so "another man is in the SG that day" is a reason to look, not a verdict)

rows tab: code_sg, review_sg, code_alive, review_alive, code_name, review_name (yes / no).
pairs tab: compare (a link to apps/pair_compare.py on 127.0.0.1:8602: both careers and the moved days), the same as shares of the pair's rows, each person's SG terms (years, province), a family flag
(same surname; same first name too = father and son?) and raa_summary, one line to read first.

Frisians stand twice in the RAA (database conversion); both ids are read under the 20000+ id.
Refuses to write while the workbook is open in Excel (a ~$ lock file).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
EXTAB = local_path("raa_extab")
REMAP = local_path("worksheet") / "remappings.json"
SG = re.compile(r"^Staten-Generaal der Verenigde")
PARTICLES = {"van", "vande", "vander", "vanden", "de", "du", "der", "den", "des", "d", "t", "ter", "ten", "te",
             "la", "le", "tot", "toe", "in", "en", "ende", "op", "uit", "uyt", "heer", "heere", "heeren"}
OPEN_CAP = 3         # years an open end may run (to the next term, never past death). No cap was tried on
#                      2026-12-22 and is too generous: one open extraordinaris term of 1725 ran to 1786. Of the
#                      open-ended last terms, attendance runs on a median 0 years, 75% within 3.3, 10% over 14.
BRIDGE_DAYS = 3 * 365   # a gap of at most this between two terms of one man is closed (reappointment)
OLD = local_path("old_delegates") / "18thc_delegates.json"   # the attendance-list code's ids (old release rows)
RC6 = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.parquet"
KEY = ["j", "m", "d", "offset", "end"]
VOTE_YEARS, VOTE_MIN_N, VOTE_MIN_SHARE = 2, 5, 0.6
APPOINTMENTS = local_path("formulation_output") / "aanstelling_selected.parquet"  # SG resolutions on credentials/commissions
CRED_YEARS = 6  # a credential counts until his next one, at most this long (its length is not given)
TITLES = {"heere", "heer", "heeren", "den", "de", "op", "raadsheer", "raadtsheer", "raedtsheer", "burgermeester",
          "burgemeester", "commissie", "creditif", "credentiaal", "jonkheer", "jr", "mr", "baron", "graaf", "grave",
          "ridder", "gedeputeerde", "gecommitteerde", "president", "secretaris", "drossaard", "drost"}


def initials(given) -> list[str]:
    return [w[0].lower() for w in re.split(r"[\s.]+", str(given or "")) if w and w[0].isalpha()]


def credentials(raa, surnames: set[str], y0: int, y1: int) -> list[dict]:
    """SG credentials (resolutions in the formulation selection) that name one of these surnames, with the
    given names or initials written before it ("den Raadtsheer Tobias Johan van Iddekinge", "A. A. van
    Iddekinge"), matched to the one RAA person of that name whose given names or initials agree and who is
    alive and 18+ that year. Unmatched mentions are kept with person None."""
    d = pd.read_parquet(APPOINTMENTS, columns=["id", "date", "year", "resolutions_text"])
    d = d[(d["year"] >= y0) & (d["year"] <= y1)]
    out = []
    for r in d.itertuples(index=False):
        text = str(r.resolutions_text or "")
        toks = re.findall(r"[A-Za-zÀ-ÿ]+\.?", text)
        folded = [fold(t) for t in toks]
        for i, f in enumerate(folded):
            if len(f) < 4 or not any(SequenceMatcher(None, f, sn).ratio() >= 0.85 for sn in surnames):
                continue
            j, given = i - 1, []
            while j >= 0 and fold(toks[j]) in ("van", "vande", "vander", "de", "ter", "ten", "tot"):
                j -= 1
            while j >= 0 and len(given) < 4 and toks[j][0].isupper() and fold(toks[j]) not in TITLES and fold(toks[j]) not in PARTICLES:
                given.insert(0, toks[j])
                j -= 1
            date = pd.Timestamp(str(r.date)[:10])
            sn = f
            cands = [c for c in raa.by_name(sn) if fold(raa.person(c)["geslachtsnaam"]).find(sn[:5]) >= 0
                     and raa.alive(c, date) is not False]
            hit = []
            if given:
                gi = initials(" ".join(given))
                for c in cands:
                    vi = initials(raa.person(c)["voornaam"])
                    full = [fold(g) for g in given if len(g.strip(".")) > 2]
                    vn = [fold(v) for v in str(raa.person(c)["voornaam"] or "").split()]
                    by_name = full and all(any(SequenceMatcher(None, a, b).ratio() >= 0.75 for b in vn) for a in full)
                    if by_name or (not full and vi[:len(gi)] == gi):
                        hit.append(c)
            out.append({"date": date, "id": r.id, "surname": sn, "written": " ".join(given + [toks[i]]),
                        "person": hit[0] if len(hit) == 1 else None, "candidates": hit})
    return out


def form_key(form) -> str:
    return " ".join(words(form))


def agreed_votes():
    """(form, year) -> Counter of person ids, over the rows where the code and the review agree: what the same
    written form means elsewhere in the lists, unaffected by the moves under review."""
    from collections import Counter
    old = pd.DataFrame(json.loads(OLD.read_text()))[KEY + ["lowerpattern", "delegate_id"]]
    old["delegate_id"] = old["delegate_id"].astype(str)
    new = pd.read_parquet(RC6, columns=KEY + ["delegate_id"])
    new["delegate_id"] = new["delegate_id"].map(lambda v: (re.search(r"'to_id': '([^']+)'", str(v)) or [None, str(v)])[1]
                                                if str(v).startswith("{") else str(v))
    x = old.merge(new, on=KEY, suffixes=("_code", "_review")).drop_duplicates()
    x = x[x["delegate_id_code"] == x["delegate_id_review"]]
    votes: dict[str, dict[int, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for f, y, i in zip(x["lowerpattern"], x["j"], x["delegate_id_code"]):
        try:
            votes[form_key(f)][int(y)][int(float(i))] += 1
        except (TypeError, ValueError):
            continue
    return votes, len(x)


sys.path.insert(0, str(Path(__file__).resolve().parent))
from name_likeness import PART as _NL_PART, likeness as _likeness, low as _nl_low  # noqa: E402

RULE_FIT = 0.85
# SG appointments that make a man a delegate. Staff (griffier, commies, agent, advocaat-fiscaal, clerks,
# translators, convoy officials) sat in the assembly by office, or served it, and are not named in the lists
# (user, 2026-12-29: "fagel was griffier and in sg qualitate qua"). An appointment without a function counts.
SG_DELEGATE_FUNCTIONS = {"gedeputeerde", "ordinaris gedeputeerde", "extraordinaris gedeputeerde", "representant"}


def is_sg_delegate_function(name) -> bool:
    return not isinstance(name, str) or not name.strip() or name.strip() in SG_DELEGATE_FUNCTIONS


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = s.replace("ij", "y").replace("ae", "a").replace("uy", "ui").replace("gh", "g").replace("ck", "k")
    return re.sub(r"[^a-z]", "", s)


def words(s) -> list[str]:
    return [fold(w) for w in re.split(r"[\s'’,-]+", str(s or "")) if w and fold(w) and fold(w) not in PARTICLES]


def canonical(p: pd.DataFrame) -> dict[int, int]:
    """Frisian double ids: the 'diverse perioden' id -> the 20000+ 'republiek_friezen' id."""
    key = lambda r: (str(r.geslachtsnaam).strip().lower(), str(r.voornaam).strip().lower(), r.geboortejaar, r.overlijdensjaar)
    fr = defaultdict(list)
    for pid, r in p[p["republiek_friezen"] == 1].iterrows():
        fr[key(r)].append(int(pid))
    out = {int(pid): fr[key(r)][0] for pid, r in p[p["divperioden"] == 1].iterrows() if len(fr.get(key(r), [])) == 1}
    if REMAP.exists():
        for m in json.loads(REMAP.read_text(encoding="utf-8")):
            if str(m["from_id"]).isdigit() and str(m["to_id"]).isdigit():   # RAA ids only (not republic_add_*)
                out[int(m["from_id"])] = int(m["to_id"])
    doubles = Path(__file__).resolve().parents[1] / "raa_aliases/raa_doubles.csv"
    if doubles.exists():   # one man under two RAA ids (user, 2026-12-29)
        for a_, c_ in pd.read_csv(doubles, usecols=["alias_id", "canonical_id"]).itertuples(index=False):
            out[int(a_)] = int(c_)
    # follow chains to their end: a Frisian low id -> its high id -> the canonical id of a double
    for k in list(out):
        seen, v = {k}, out[k]
        while v in out and v not in seen:
            seen.add(v)
            v = out[v]
        out[k] = v
    return out


def day(y, m=None, d=None, end=False):
    if pd.isna(y):
        return None
    m = int(m) if pd.notna(m) and 1 <= int(m) <= 12 else (12 if end else 1)
    d = int(d) if pd.notna(d) and 1 <= int(d) <= 31 else (31 if end else 1)
    try:
        return pd.Timestamp(int(y), m, d)
    except ValueError:
        return pd.Timestamp(int(y), m, 28)


def attested_days(raa, date: str) -> dict:
    """pid -> sorted attendance days on fine rows of a build (``remaining_problems_rows`` type ok), only where
    the written form fits his name: the evidence ``Raa.extend_by_attendance`` uses."""
    root = ROOT / "1705_1795"
    x = pd.read_parquet(root / "audit" / date / "remaining_problems_rows.parquet",
                        columns=["src_row", "j", "delegate_id", "form", "type"])
    b = pd.read_parquet(root / "consolidated" / f"attendance_long_1705_1795_{date}.parquet", columns=["src_row", "m", "d"])
    x = x[x["type"] == "ok"].merge(b, on="src_row")
    x["day"] = pd.to_datetime(dict(year=x["j"], month=x["m"], day=x["d"]), errors="coerce")
    x["pid"] = [raa.pid(i) for i in x["delegate_id"]]
    x = x.dropna(subset=["pid", "day"])
    x["pid"] = x["pid"].astype(int)
    pairs = x[["pid", "form"]].drop_duplicates()
    fit = {(p, f) for p, f in zip(pairs["pid"], pairs["form"]) if f and raa.name_fits(p, f)}
    x = x[[(p, f) in fit for p, f in zip(x["pid"], x["form"])]]
    return {p: sorted(set(g["day"])) for p, g in x.groupby("pid")}


def close_terms(ts: list, death, open_cap=OPEN_CAP, bridge_days=BRIDGE_DAYS) -> list:
    """In place, sorted: an open end runs to the next term (at most open_cap years when given), never past
    death (recorded, else hypothetical; no death known: 22 years, the hypothetical-life rule); then a gap of at
    most bridge_days between two terms is closed. Ends before the begin are set to the begin."""
    ts.sort(key=lambda t: t[0])
    for i, t in enumerate(ts):
        if t[1] is None:
            nxt = ts[i + 1][0] - pd.Timedelta(days=1) if i + 1 < len(ts) else None
            cap = t[0] + pd.DateOffset(years=open_cap) if open_cap else None
            dth = pd.Timestamp(int(death), 12, 31) if death else t[0] + pd.DateOffset(years=22)
            t[1] = min(x for x in (nxt, cap, dth) if x is not None)
        if t[1] < t[0]:
            t[1] = t[0]
    if bridge_days:
        for i in range(len(ts) - 1):
            if 0 < (ts[i + 1][0] - ts[i][1]).days <= bridge_days:
                ts[i][1] = ts[i + 1][0] - pd.Timedelta(days=1)
    return ts


class Raa:
    def __init__(self, open_cap=OPEN_CAP, bridge_days=BRIDGE_DAYS):
        self.open_cap, self.bridge_days = open_cap, bridge_days
        x = pd.read_pickle(EXTAB)
        self.p = x["persoon"].set_index("id")
        self.canon = canonical(self.p)
        inst = x["instelling"].set_index("id")["naam"]
        sg_ids = set(inst[inst.str.match(SG, na=False)].index)
        prov = x["provincie"].set_index("id")["naam"]
        gew = x["gewest"].set_index("id")["naam"]
        a = x["aanstelling"][x["aanstelling"]["persoon_id"].notna()].copy()
        a["pid"] = a["persoon_id"].astype(int).map(lambda i: self.canon.get(i, i))
        self.a, self.inst, self.sg_ids = a, inst, sg_ids
        self.func = x["functie"].set_index("id")["naam"]
        self.prov, self.gew = prov, gew
        self.span = a.groupby("pid").agg(lo=("beginjaar", "min"), hi=("eindjaar", "max"), hi2=("beginjaar", "max"))
        self.was_sg = set(a.loc[a["instelling_id"].isin(sg_ids), "pid"])
        self.terms: dict[int, list] = defaultdict(list)
        self.open_begins: dict[int, set] = defaultdict(set)
        for t in a[a["instelling_id"].isin(sg_ids)].itertuples():
            b = day(t.beginjaar, t.beginmaand, t.begindag)
            if b is None:
                continue
            e = day(t.eindjaar, t.eindmaand, t.einddag, end=True)
            pv = gew.get(t.gewest_id) if pd.notna(t.gewest_id) else (prov.get(t.provincie_id) if pd.notna(t.provincie_id) else None)
            self.terms[t.pid].append([b, e, pv if pv and pv != "-" else None])
            if e is None:
                self.open_begins[t.pid].add(b)
        for pid, ts in self.terms.items():
            close_terms(ts, self.life(pid)[1], open_cap, bridge_days)
        self.carried: dict[int, list] = defaultdict(list)     # (begin, old end, new end) per extended term

    def extend_by_attendance(self, days_by_pid: dict, max_gap_days: int = 730) -> int:
        """Lengthen open-ended SG terms (capped at OPEN_CAP years) as far as the man's own attendance carries
        them: his days on fine rows (name fits; ``attested_days``) from the term's begin on, no gap over
        max_gap_days; never into his next term, never past his death. User, 2026-12-22: "in at least some of
        the cases i reviewed the terms were longer than you calculated" (10% of the open-ended last terms run
        on over 14 years). Returns the number of terms lengthened."""
        n = 0
        for pid, ts in self.terms.items():
            ds = days_by_pid.get(pid)
            if ds is None or not len(ds):
                continue
            death = self.life(pid)[1]
            for i, t in enumerate(ts):
                if t[0] not in self.open_begins.get(pid, ()):
                    continue
                run = [d for d in ds if d >= t[0]]
                if not run:
                    continue
                last = run[0]
                for d in run[1:]:
                    if (d - last).days > max_gap_days:
                        break
                    last = d
                bounds = [last] + ([ts[i + 1][0] - pd.Timedelta(days=1)] if i + 1 < len(ts) else []) \
                    + ([pd.Timestamp(int(death), 12, 31)] if death else [])
                new_end = min(bounds)
                if new_end > t[1]:
                    self.carried[pid].append((t[0], t[1], new_end))
                    t[1] = new_end
                    n += 1
        return n

    def pid(self, i) -> int | None:
        try:
            i = int(float(i))
        except (TypeError, ValueError):
            return None
        return self.canon.get(i, i)

    def person(self, pid):
        return self.p.loc[pid] if pid in self.p.index else None

    def life(self, pid):
        """(birth, death, hypothetical?) with the hypothetical life where the RAA has no dates."""
        r = self.person(pid)
        b = r["geboortejaar"] if r is not None and pd.notna(r["geboortejaar"]) else None
        d = r["overlijdensjaar"] if r is not None and pd.notna(r["overlijdensjaar"]) else None
        if pid in self.span.index:
            lo = self.span.at[pid, "lo"]
            hi = self.span.at[pid, "hi"] if pd.notna(self.span.at[pid, "hi"]) else self.span.at[pid, "hi2"]
        else:
            lo = hi = None
        hb = b if b else ((lo - (44 if pid in self.was_sg else 34)) if lo is not None and pd.notna(lo) else None)
        hd = d if (d and (not hb or d >= hb)) else ((hi + 22) if hi is not None and pd.notna(hi) else None)
        return hb, hd, (hb != b) or (hd != d)

    def in_sg(self, pid, date) -> bool:
        return any(b <= date <= e for b, e, _ in self.terms.get(pid, []))

    def alive(self, pid, date) -> bool | None:
        b, d, _ = self.life(pid)
        if b is None and d is None:
            return None
        return not ((b and date.year - b < 18) or (d and date.year > d))

    def keys(self, pid) -> set[str]:
        r = self.person(pid)
        if r is None:
            return set()
        ks = set(words(r["geslachtsnaam"]))
        ks |= {"".join(words(r["geslachtsnaam"]))}
        est = r["heerlijkheid"] if isinstance(r["heerlijkheid"], str) else ""
        for e in re.split(r"\s*(?:,|;| en )\s*", est):
            ks |= set(words(e))
        return {k for k in ks if len(k) >= 3}

    def name_fits(self, pid, form) -> bool:
        """The form fits the person by the folded similarity (≥0.8), or by the counted spelling rules from RAA name
        to written form (``name_likeness``, ≥0.85; user 2026-12-29). Each finds fits the other misses (aylua/Aylva
        vs bogaert/Bogaard), so either suffices."""
        ks = self.keys(pid)
        ws = words(form)
        if any(SequenceMatcher(None, w, k).ratio() >= 0.8 for w in ws + ["".join(ws)] for k in ks):
            return True
        return self.name_fits_rules(pid, form) >= RULE_FIT

    def raw_keys(self, pid) -> set[str]:
        """Like keys(), unfolded (lowercase, no accents): the spelling rules work on the letters as written."""
        r = self.person(pid)
        if r is None:
            return set()
        g = [w for w in _nl_low(r["geslachtsnaam"]).split() if w not in _NL_PART]
        ks = set(g) | {"".join(g)}
        tv = r["tussenvoegsel"] if isinstance(r.get("tussenvoegsel"), str) else ""
        ks.add("".join(_nl_low(tv + " " + str(r["geslachtsnaam"])).split()))   # particles written together: Optenoort
        est = r["heerlijkheid"] if isinstance(r["heerlijkheid"], str) else ""
        for e in re.split(r"\s*(?:,|;| en )\s*", est):
            ks |= {w for w in _nl_low(e).split() if w not in _NL_PART}
        return {k for k in ks if len(k) >= 3}

    def name_fits_rules(self, pid, form) -> float:
        """Best rule likeness between a word of the form (or the form joined) and the person's name keys."""
        ks = self.raw_keys(pid)
        allw = _nl_low(form).split()
        ws = [w for w in allw if w not in _NL_PART]
        cand = [w for w in ws + ["".join(ws), "".join(allw)] if len(w) >= 3]   # and the whole form: 'op ten noort'
        return max((_likeness(w, k) for w in cand for k in ks), default=0.0)

    def career(self, pid) -> pd.DataFrame:
        """Every RAA term of the person: start, end, institution, function, province, sg (bool)."""
        out = []
        for t in self.a[self.a["pid"] == pid].itertuples():
            b = day(t.beginjaar, t.beginmaand, t.begindag)
            if b is None:
                continue
            e = day(t.eindjaar, t.eindmaand, t.einddag, end=True) or b + pd.DateOffset(years=1)
            pv = self.gew.get(t.gewest_id) if pd.notna(t.gewest_id) else (self.prov.get(t.provincie_id) if pd.notna(t.provincie_id) else None)
            out.append({"start": b, "end": e, "open_end": pd.isna(t.eindjaar),
                        "institution": self.inst.get(t.instelling_id, "?"), "function": self.func.get(t.functie_id, ""),
                        "province": pv if pv and pv != "-" else "", "sg": t.instelling_id in self.sg_ids})
        return pd.DataFrame(out)

    def build_index(self) -> None:
        """Name key (surname words, the whole surname, estate words) -> RAA persons."""
        self.index: dict[str, set[int]] = defaultdict(set)
        for pid in self.p.index:
            for k in self.keys(self.canon.get(int(pid), int(pid))):
                if len(k) >= 4:
                    self.index[k].add(self.canon.get(int(pid), int(pid)))
        self.index_keys = sorted(self.index)
        self._cand_cache: dict[str, set[int]] = {}

    def by_name(self, form) -> set[int]:
        """RAA persons whose surname or estate matches the written form (>= 0.85; particles left out)."""
        from difflib import get_close_matches
        f = str(form or "")
        if f in self._cand_cache:
            return self._cand_cache[f]
        ws = [w for w in words(f) if len(w) >= 4]
        ws = ws + (["".join(words(f))] if len(ws) > 1 else [])
        out = set()
        for w in ws:
            for k in get_close_matches(w, self.index_keys, n=8, cutoff=0.85):
                out |= self.index[k]
        self._cand_cache[f] = out
        return out

    def suggest(self, form, date) -> tuple[list[int], str]:
        """The RAA persons the written form most likely means on that day: name fits and alive (18+); among
        those, the ones in the SG that day. Returns (ids, basis): basis 'SG' (in the SG that day), 'alive'
        (alive, no SG term that day: the RAA lacks many SG terms), or '' (none)."""
        cands = [c for c in self.by_name(form) if self.alive(c, date)]
        sg = [c for c in cands if self.in_sg(c, date)]
        if sg:
            return sorted(sg), "SG"
        return sorted(cands), ("alive" if cands else "")

    def sg_terms_text(self, pid) -> str:
        ts = self.terms.get(pid, [])
        car = {b for b, _, _ in self.carried.get(pid, [])}
        return "; ".join(f"{b.year}-{e.year}" + (f" {pv}" if pv else "") + (" (carried on by his attendance)" if b in car else "")
                         for b, e, pv in ts) or "no SG term"

    def label(self, pid) -> str:
        r = self.person(pid)
        if r is None:
            return f"{pid} (not in RAA)"
        b, d, h = self.life(pid)
        life = f"{int(b) if b else '?'}-{int(d) if d else '?'}" + (" (hyp.)" if h else "")
        return f"{r['voornaam'] or ''} {r['tussenvoegsel'] or ''} {r['geslachtsnaam']}".replace("  ", " ").strip() + f" {life}"


def yn(v):
    return None if v is None else ("yes" if v else "no")


def set_columns(ws, values: dict[str, list]) -> None:
    """Add or refresh columns by header; URLs become hyperlinks (the table editor shows them as links)."""
    head = [c.value for c in ws[1]]
    for name, vals in values.items():
        k = head.index(name) + 1 if name in head else ws.max_column + 1
        if name not in head:
            head.append(name)
            ws.cell(row=1, column=k, value=name).font = Font(bold=True)
            ws.column_dimensions[ws.cell(row=1, column=k).column_letter].width = 60 if name.endswith("summary") else 14
        for i, v in enumerate(vals, start=2):
            cell = ws.cell(row=i, column=k, value=v)
            if isinstance(v, str) and v.startswith("http"):
                cell.hyperlink, cell.font = v, Font(color="0563C1", underline="single")
    if ws.auto_filter.ref:
        ws.auto_filter.ref = ws.dimensions


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("workbook", type=Path)
    a = ap.parse_args()
    path = a.workbook.resolve()
    if (path.parent / f"~${path.name}").exists():
        raise SystemExit(f"{path.name} is open in Excel (lock file): close it first")
    raa = Raa()
    raa.build_index()
    votes, n_agreed = agreed_votes()
    rows0 = pd.read_excel(path, sheet_name="rows")
    sn = {w for f in rows0["lowerpattern"].dropna().unique() for w in words(f) if len(w) >= 4}
    yrs = pd.to_datetime(rows0["date"].astype(str).str[:10], errors="coerce").dt.year
    creds = credentials(raa, sn, int(yrs.min()) - CRED_YEARS, int(yrs.max()))
    by_person = defaultdict(list)
    for cr in creds:
        if cr["person"]:
            by_person[cr["person"]].append(cr["date"])
    print(f"credentials: {len(creds)} mentions of the forms' surnames, {sum(1 for c in creds if c['person'])} matched to one RAA person")

    def appointed(form, date) -> list[int]:
        """RAA persons whose name fits the form and who hold an SG credential on that day (from a credential
        until his next one, at most CRED_YEARS years)."""
        out = []
        for c in raa.by_name(form):
            ds = sorted(by_person.get(c, []))
            for k, d0 in enumerate(ds):
                d1 = min([ds[k + 1]] if k + 1 < len(ds) else [] + [d0 + pd.DateOffset(years=CRED_YEARS)])
                if d0 <= date <= max(d1, d0 + pd.DateOffset(years=CRED_YEARS)) and raa.name_fits(c, form) \
                        and raa.alive(c, date) is not False:  # a credential does not outlive its holder
                    out.append(c)
                    break
        return out
    print(f"votes from {n_agreed} rows where code and review agree")

    def vote(form, date):
        """The person the same form means in the agreed rows within VOTE_YEARS years (only persons whose name
        fits and who are alive that day): (id, k, n) or None."""
        from collections import Counter
        by_year = votes.get(form_key(form), {})
        tally = Counter()
        for y in range(date.year - VOTE_YEARS, date.year + VOTE_YEARS + 1):
            tally.update(by_year.get(y, {}))
        tally = Counter({raa.pid(i): k for i, k in tally.items()
                         if raa.alive(raa.pid(i), date) is not False and raa.name_fits(raa.pid(i), form)})
        n = sum(tally.values())
        if not n:
            return None
        w, k = tally.most_common(1)[0]
        return w, k, n
    rows = pd.read_excel(path, sheet_name="rows")
    pairs = pd.read_excel(path, sheet_name="pairs")
    dates = pd.to_datetime(rows["date"].astype(str).str[:10], errors="coerce")
    ev = {k: [] for k in ("code_sg", "review_sg", "code_alive", "review_alive", "code_name", "review_name",
                          "raa_suggests", "suggest_basis", "vote", "appointed", "hint")}
    for d, form, ci, ri in zip(dates, rows["lowerpattern"], rows["delegate_id_code"], rows["delegate_id_review"]):
        c, r = raa.pid(ci), raa.pid(ri)
        ok = pd.notna(d)
        ids, basis = raa.suggest(form, d) if ok else ([], "")
        ev["raa_suggests"].append("; ".join(str(i) for i in ids[:4]) + (f" (+{len(ids) - 4})" if len(ids) > 4 else "") or None)
        ev["suggest_basis"].append(basis or None)
        ap = appointed(form, d) if ok else []
        ev["appointed"].append("; ".join(str(i) for i in ap) or None)
        v = vote(form, d) if ok else None
        strong = v and v[2] >= VOTE_MIN_N and v[1] / v[2] >= VOTE_MIN_SHARE
        ev["vote"].append(f"{v[0]} ({v[1]}/{v[2]})" if v else None)
        cfit = ok and c is not None and raa.alive(c, d) is not False and raa.name_fits(c, form)
        rfit = ok and r is not None and raa.alive(r, d) is not False and raa.name_fits(r, form)
        others = [i for i in ids if i not in (c, r)]
        sg_other = basis == "SG" and others and not ((cfit and raa.in_sg(c, d)) or (rfit and raa.in_sg(r, d)))
        if len(ap) == 1 and ap[0] in (c, r) and not (ap[0] == c and ap[0] == r):
            hint = ("code right" if ap[0] == c else "review right") + " (appointment)"
        elif len(ap) == 1 and not cfit and not rfit:
            hint = "other person (appointment)"
        elif len(ap) == 1 and ((cfit and ap[0] != c) or (rfit and ap[0] != r)) and ap[0] not in (c, r):
            hint = f"check: credential names {raa.label(ap[0])}"
        elif strong and v[0] == c and cfit:
            hint = "code right (vote)"
        elif strong and v[0] == r and rfit:
            hint = "review right (vote)"
        elif strong and v[0] not in (c, r) and not cfit and not rfit:
            hint = "other person (vote)"
        elif strong:
            hint = f"check: the form's vote says {raa.label(v[0])} ({v[1]}/{v[2]})"
        elif cfit and not rfit:
            hint = f"check: code fits, but {raa.label(others[0])} is in the SG that day" if sg_other else "code right"
        elif rfit and not cfit:
            hint = f"check: review fits, but {raa.label(others[0])} is in the SG that day" if sg_other else "review right"
        elif cfit and rfit:
            hint = "check: code and review both fit"
        elif len(others) == 1:
            hint = "other person" + ("" if basis == "SG" else " (by name and life only)")
        elif others:
            hint = f"check: {len(others)} other RAA persons fit"
        else:
            hint = "check: no RAA person fits name and life"
        ev["hint"].append(hint)
        ev.setdefault("other_id", []).append(
            (ap[0] if len(ap) == 1 else v[0] if strong else ids[0] if len(ids) == 1 else None)
            if hint.startswith("other person") else None)
        ev["code_sg"].append(yn(raa.in_sg(c, d)) if ok and c else None)
        ev["review_sg"].append(yn(raa.in_sg(r, d)) if ok and r else None)
        ev["code_alive"].append(yn(raa.alive(c, d)) if ok and c else None)
        ev["review_alive"].append(yn(raa.alive(r, d)) if ok and r else None)
        ev["code_name"].append(yn(raa.name_fits(c, form)) if c else None)
        ev["review_name"].append(yn(raa.name_fits(r, form)) if r else None)
    rows = rows.assign(**ev, _c=[raa.pid(i) for i in rows["delegate_id_code"]], _r=[raa.pid(i) for i in rows["delegate_id_review"]])

    pv = defaultdict(list)
    for ci, ri in zip(pairs["delegate_id_code"], pairs["delegate_id_review"]):
        c, r = raa.pid(ci), raa.pid(ri)
        g = rows[(rows["_c"] == c) & (rows["_r"] == r)]
        n = len(g)
        share = lambda col: f"{int((g[col] == 'yes').sum())}/{n}" if n else None
        pc, pr = raa.person(c), raa.person(r)
        fam = None
        if pc is not None and pr is not None and fold(pc["geslachtsnaam"]) == fold(pr["geslachtsnaam"]):
            same_first = fold(str(pc["voornaam"]).split()[0] if pc["voornaam"] else "") == fold(str(pr["voornaam"]).split()[0] if pr["voornaam"] else "")
            fam = "same family" + ("; same first name: father and son?" if same_first else "")
        for col in ("code_sg", "review_sg", "code_alive", "review_alive", "code_name", "review_name"):
            pv[col].append(share(col))
        pv["compare"].append(f"http://127.0.0.1:8602/?code={ci}&review={ri}" if c and r else None)
        pv["code_sg_terms"].append(raa.sg_terms_text(c))
        pv["review_sg_terms"].append(raa.sg_terms_text(r))
        pv["family"].append(fam)
        one = g[g["raa_suggests"].notna() & ~g["raa_suggests"].astype(str).str.contains(";")]
        sug = []
        for sid, h in one.groupby("raa_suggests"):
            ys = pd.to_datetime(h["date"].astype(str).str[:10], errors="coerce").dt.year
            sug.append((len(h), f"{sid} {raa.label(raa.pid(sid))} ({int(ys.min())}-{int(ys.max())}, {len(h)})"))
        pv["raa_suggests"].append("; ".join(t for _, t in sorted(sug, reverse=True)[:4]) or None)
        vs = []
        vv = g[g["vote"].notna()].assign(vid=lambda h: h["vote"].str.extract(r"^(\d+)")[0])
        for vid, h in vv.groupby("vid"):
            ys = pd.to_datetime(h["date"].astype(str).str[:10], errors="coerce").dt.year
            vs.append((len(h), f"{vid} {raa.label(int(vid))} ({int(ys.min())}-{int(ys.max())}, {len(h)})"))
        pv["vote"].append("; ".join(t for _, t in sorted(vs, reverse=True)[:4]) or None)
        fsn = {w for f in g["lowerpattern"].dropna().unique() for w in words(f) if len(w) >= 4}
        gd = pd.to_datetime(g["date"].astype(str).str[:10], errors="coerce")
        lo_d, hi_d = (gd.min() - pd.DateOffset(years=CRED_YEARS), gd.max()) if n else (None, None)
        cs = [cr for cr in creds if cr["surname"] in fsn and lo_d is not None and lo_d <= cr["date"] <= hi_d]
        pv["appointments"].append("; ".join(
            f"{cr['date'].date()} {cr['written']}" + (f" = {cr['person']} {raa.label(cr['person'])}" if cr["person"] else
                                                     (f" = {len(cr['candidates'])} RAA persons" if cr["candidates"] else " = ?"))
            for cr in sorted(cs, key=lambda c: c["date"])[:12]) or None)
        hc = g["hint"].str.replace(r" \((?:by name and life only|vote|appointment)\)", "", regex=True).str.replace(r"^check: .*", "check", regex=True).value_counts()
        pv["hints"].append(", ".join(f"{k} {v}" for k, v in hc.items()) or None)
        pv["raa_summary"].append(
            f"code {raa.label(c)}: in SG {share('code_sg')}, alive {share('code_alive')}, name {share('code_name')} | "
            f"review {raa.label(r)}: in SG {share('review_sg')}, alive {share('review_alive')}, name {share('review_name')}"
            + (f" | {fam}" if fam else ""))

    wb = load_workbook(path)
    set_columns(wb["rows"], ev)
    set_columns(wb["pairs"], dict(pv))
    wb.save(path)
    print(f"rows: {len(rows)} with evidence; pairs: {len(pairs)}; written {path}")
    for s in pv["raa_summary"][:3]:
        print("  ", s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
