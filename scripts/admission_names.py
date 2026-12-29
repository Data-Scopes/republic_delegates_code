"""Names of the men admitted in a commission/creditive text ("gecommitteert den Heere X", "Creditif op de Heeren A, B en C").

Rules (user, 2026-12-29):
- "Heere", "Heer", "Jonkheer", "Mr.", "Mrs.", "Jr.", "Baron", "Graaf", "Wel Edele" and the like are honorifics: stripped.
- "Heere van X" after a name is a lordship: kept apart (``lordship``), not a name.
- Only when nothing else is written ("den Heere van Haarsolte tot Yrst") is the Heere-form taken, as source
  ``heere_only``; it counts only if proven (an RAA surname or lordship confirms it), which the caller checks.
- "Heeren" (plural) introduces several names: the list is split on commas and "en"; office titles
  (Burgermeester, Raadsheer, Syndicus, …) and office descriptions after a name are dropped.

``extract_admissions(text)`` returns a list of dicts: name, lordship, source (``name`` | ``heere_only``), plural,
kind (ordinary | extraordinary | ''), start (offset of the trigger).
"""
from __future__ import annotations

import re

VERB = (r"(?:genomineer[dt]\s+ende?\s+gecommitteer[dt]|(?:ge)?committee?r\w*|(?:ge)?nominee?r\w*|(?:ge)?deputee?r\w*|"
        r"voordr\w*nde|voordroegen|aangestelt|geauthoriseer\w*|(?:[Cc]|\be)redi\s?\w{0,4}\s+op|(?:alsoo|dewyl)|goed[t]?gevonden|[Cc]o\w{0,2}missie\b[^.]{0,200}?\bop)")
# the verb, at most four filler words (no punctuation), then the man: "gecommitteert hadden den Heere X"
TRIG = re.compile(
    VERB + r"(?:(?:\s+(?!den\b|de\b|der\b)[^\s,;.]+){0,4}?\s+(?P<art>den|de|der)\b|)"
    r"\s*(?:(?:Wel[- ]?Ed\S*|Edele?n?|Hoog\S*)\s+)?(?P<hon>Hee?re?n?|Jonc?kh?ee?re?n?)?\b")
PREDECESSOR = re.compile(r"(?:pla[ae]t[s]?e?|vacature|overlyden|overleeden|ontslag)\s+van\s*$", re.I)
HON = re.compile(r"^(?:(?:en|ee|de|den)\s+)?(?:Mrs?\.?|Jrs?\.?|Jonc?kh?ee?re?n?|Hee?re?n?|Baron|Barons|Graaf|Grave|"
                 r"Graef|Wel[- ]?Ed\S*|Edele?n?|Ridder|Dr\.?|Meester|Bu?r?n?rger|Burgers|Citoyen)\s+")
OFFICE = re.compile(
    r"^(?:de\s+|den\s+|der\s+|alle\s+)?(?:regeeren\w*|oud\w*|Oud\w*|Burg\w*mee?st\w*|Raa?[de]t?s?h?ee?re?n?|Raa?[de]t?(?:pension\w*)?|Raaden|"
    r"Syndic\w*|Pensionar\w*|Secretar\w*|Schep\w*|Griet\w*|Gecommitteer\w*|Gedeputeer\w*|Vroedschap\w*|Drost\w*|"
    r"Ontfang\w*|Lid|Leden|Collega\w*|President\w*|Advoca\w*|Ambtman\w*|Rentmee?st\w*|Hoofd\w*|Thesaur\w*|"
    r"Commissar\w*|Commissie|Landt?d?rost\w*|Rentm\w*|Schee?p\w*|Raedt|Raed|Ordinaris|Extraordinaris|Edelen|Steden|Steeden|Stad|Stadt|respective|beyde)\b")
# where the name list ends
# a full stop ends the name only after a long word: "Mr.", "Jr.", "Fred.", "Corn.", "J." are abbreviations
ABBR_DOT = r"(?<=[a-z]{5})\.\s+[A-Z]"
END = re.compile(r"\s(?:om(?:me)?|als|wegens|weegens|van\s+wee?gen|ter\s+Vergader\w*|in\s+pla[ae]t[s]?e?|met\s+en|"
                 r"neffens|nevens|beneevens|benevens|verzoeck\w*|versoeck\w*|ten\s+eynde|tot\s+[a-z])\b|;|" + ABBR_DOT +
                 r"|\s(?:WAAR|WAER)\b")
# a list ends only at hard stops: office descriptions inside it may say "weegens", "van weegen", "tot"
END_LIST = re.compile(r"\s(?:om(?:me)?|als|ter\s+Vergader\w*|in\s+pla[ae]t[s]?e?|met\s+en|neffens|nevens|beneevens|"
                      r"benevens|verzoeck\w*|versoeck\w*|ten\s+eynde|aan\s+de\s+zy\w*)\b|;|" + ABBR_DOT +
                      r"|\s(?:WAAR|WAER)\b")
PLACE = re.compile(r"\b(?:Stad|Stadt|Steden|Steeden|Sterden|Provinc\w*|Provint\w*|Ommelanden|Quartier\w*|Zeeland|"
                   r"Holland|Vriesland|Friesland|Utrecht|Gelderland\w*|Overyssel|Groningen|Landschap\w*|Admiraliteyt\w*|"
                   r"selver|zelver|Collegie|Deputatie|Reglement\w*|Ridderschap\w*|Besog?n\w*|Brieven|Credentie|Provi\w*cie|Quotes|Defensie\w*|Vergad\w*|Verga\w*inge|Sa[e]?c?ke?n|Militair\w*|Buytenland\w*|Ho:|Staa?te?n?|Staet|Sessie|Furstendo\w*|Graefschap\w*|Graafschap\w*|Generalitey\w*|Ree?c?kenk\w*|Raa?d\s+van\s+State)\b")
# lowercase words a name may hold; any other lowercase word means the segment is prose, not a name
NAME_LOWER = {"van", "vander", "vanden", "vande", "de", "der", "den", "ten", "ter", "tot", "toe", "thoe", "to", "a", "à",
              "du", "le", "la", "d", "in", "t", "en", "het", "op", "y", "von", "zu", "of"}
TOWNS = re.compile(r"^(?:Middel\w*|Zi\w*z\w*ee|Zirickzee|Goes|Tholen|Vlissingen|Vissingen|Veere|Amsterdam|Dordrecht|Haerlem|"
                   r"Haarlem|Leyden|Delft|Gouda|Rotterdam|Enckhuysen|Hoorn|Alckmaer|Edam|Medenblick|Purmerend|"
                   r"Nymegen|Arnhem|Aernhem|Zutphen|Deventer|Swol\w*|Zwol\w*|Campen|Kampen|Groningen|Leeuwaerden|"
                   r"Leeuwarden|Utrecht|Amersfoort|Harderwyck|Doesburgh|Elburgh|Hattem|Tiel|Bommel|Steenwyck)$")
NAME_START = re.compile(r"^(?:(?:van|vander|vanden|vande|de|der|den|ten|ter|du|le|la|d')\s+)*[A-Z]")
LORD = re.compile(r"\s*,?\s*(?:Hee?re?|Vryheer|Vrijheer|Baron)\s+(?:van|tot|der|de)\s+(.+)$")
KIND_X = re.compile(r"extra[- ]?ordinaris|aanwee?sen\s+alhier|geduurende\s+des", re.I)
KIND_O = re.compile(r"ordinaris", re.I)


def _clean(seg: str) -> str:
    seg = " ".join(seg.replace("\n", " ").split()).strip(" ,.")
    prev = None
    while prev != seg:
        prev = seg
        seg = HON.sub("", seg).strip()
    return seg


def _split_name_lord(seg: str) -> tuple[str, str]:
    m = LORD.search(seg)
    if m and m.start() > 0:
        return seg[:m.start()].strip(" ,"), m.group(1).strip(" ,")
    return seg, ""


def _looks_like_name(seg: str) -> bool:
    toks = seg.split()
    if not toks or len(toks) > 9 or not NAME_START.match(seg) or OFFICE.match(seg) or PLACE.search(seg):
        return False
    return not TOWNS.match(seg) and not re.fullmatch(r"(?:Edele?n?|Heere?n?|Mr|Jonkheer|Burger)\.?", seg)


def _name_part(seg: str) -> str:
    """Cut a segment at its first prose word: 'Wolter Schoonenburgh gewesen Drost' → 'Wolter Schoonenburgh'.
    A lowercase 'heere' is an honorific: it and everything before it go ('Erentfesten … heere Cornelis Haubois')."""
    toks = seg.split()
    for i, w in enumerate(toks):
        if re.sub(r"[^\w]", "", w).lower() in {"heere", "heer"} and w[:1].islower():
            toks = toks[i + 1:]
            break
    keep = []
    for w in toks:
        core = re.sub(r"[^\w']", "", w)
        if core == "" or core[:1].isupper() or re.match(r"(?:d|t)'[A-Z]", core) or core.lower() in NAME_LOWER:
            keep.append(w)
        else:
            break
    while keep and re.sub(r"[^\w]", "", keep[-1]).lower() in NAME_LOWER:   # no trailing 'van', 'tot'
        keep.pop()
    return " ".join(keep).split(":")[0].strip(" ,.:")


def _strip_office_prefix(seg: str) -> str:
    """'Burgermeester de Marées' → 'de Marées'; 'Raadsheeren Folkers' → 'Folkers'; 'de Syndicus Lohman' → 'Lohman'."""
    prev = None
    while prev != seg:
        prev = seg
        m = OFFICE.match(seg)
        if m and len(seg) > m.end():
            seg = seg[m.end():].strip()
    return seg


def extract_admissions(text: str) -> list[dict]:
    t = str(text or "")
    out: list[dict] = []
    for m in TRIG.finditer(t):
        hon = m.group("hon") or ""
        if re.match(r"(?:alsoo|dewyl)", m.group(0)) and not re.search(r"vertr", t[m.end(): m.end() + 250]):
            continue  # "alsoo den Heere X … vertrock": only for a man travelling to The Hague
        pos = m.start("art") if m.group("art") else m.start("hon") if m.group("hon") else m.end()
        if PREDECESSOR.search(t[max(0, pos - 40): pos]):
            continue
        plural = bool(re.match(r"Hee?ren$|Jonc?kh?ee?ren$", hon))
        chunk = t[m.end(): m.end() + (600 if plural else 160)]
        e = (END_LIST if plural else END).search(chunk)
        body = chunk[:e.start()] if e else chunk[:(400 if plural else 90)]
        ctx = t[max(0, m.start() - 50): m.end() + len(body) + 200]
        kind = "extraordinary" if KIND_X.search(ctx) else "ordinary" if KIND_O.search(ctx) else ""
        if plural:
            parts = re.split(r",|\s+en\s+|\s+ende\s+", body)
        else:
            parts = [body.split(",")[0]]
            rest = body.split(",")[1:]
            # a lordship written after the comma: "X, Heere van Y"
            if rest and re.match(r"\s*(?:Hee?re?|Vryheer|Baron)\s+(?:van|tot)\s", rest[0]):
                parts = [parts[0] + " " + rest[0]]
        names: list[dict] = []
        for raw in parts:
            seg = _clean(raw)
            if not seg:
                continue
            # a lordship segment in a list belongs to the previous name
            lm = re.match(r"(?:Hee?re?|Vryheer|Baron)\s+(?:van|tot|der)\s+(.+)$", raw.strip())
            if lm and names and plural:
                names[-1]["lordship"] = (names[-1]["lordship"] + "; " if names[-1]["lordship"] else "") + lm.group(1).strip()
                continue
            if PLACE.search(seg):
                continue
            seg = _name_part(_strip_office_prefix(seg))
            if not _looks_like_name(seg):
                continue
            nm, lord = _split_name_lord(seg)
            names.append({"name": nm, "lordship": lord})
        if not plural:
            # singular: a name starts with a capital, or is the bare Heere-form "den Heere van X"
            names = [n for n in names if n["name"][:1].isupper()
                     or (hon and re.match(r"(?:van|vander|vanden|de|der|ten|ter)\s+[A-Z]", n["name"]))]
            if not names:
                continue
        for n in names:
            src = "name"
            if not plural and hon and re.match(r"(?:van|vander|vanden|de|der|ten|ter|tot)\b", n["name"]) is not None \
                    and not re.search(r"^[A-Z]", n["name"]):
                # "den Heere van Haarsolte tot Yrst": nothing but the Heere-form
                src = "heere_only"
            if len(n["name"]) < 3:
                continue
            out.append({**n, "source": src, "plural": plural, "kind": kind, "start": m.start()})
    # one entry per name per text
    seen, uniq = set(), []
    for d in out:
        k = d["name"].lower()
        if k not in seen:
            seen.add(k)
            uniq.append(d)
    return uniq


# ---- proof against the RAA ---------------------------------------------------------------------------------------
PART = {"van", "de", "der", "den", "ten", "ter", "tot", "het", "vanden", "vander", "vande", "du", "la", "le", "d", "à",
        "a", "in", "t", "s", "toe", "thoe"}


def fold(s) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return re.sub(r"[^a-z ]", " ", "".join(c for c in s if not unicodedata.combining(c)).replace("ij", "y")).strip()


def surname(name: str) -> str:
    """Last name word without particles and 'tot X' lordships: 'Jacob vander Mandere d'Ouwerkerck' → 'ouwerkerck'
    is avoided by cutting at 'tot'/'toe' only; the last word otherwise."""
    s = re.split(r"\s+(?:tot|toe|thoe|heere\s+van|heer\s+van)\s+", fold(name))[0]
    toks = [t for t in s.split() if t not in PART and t not in {"mr", "jr", "jonkheer"}]
    return toks[-1] if toks else ""


def name_words(name: str) -> list[str]:
    """Folded name words that can carry the family name: all but the first given name and particles."""
    toks = [t for t in fold(name).split() if t not in PART and t not in {"mr", "jr", "jonkheer", "heere", "heer"}]
    return toks[1:] if len(toks) > 1 else toks


def raa_index(persoon) -> tuple[set, set]:
    """Folded RAA surname words and lordship words (from ``extab.pkl`` 'persoon')."""
    surs = set()
    for x in persoon.geslachtsnaam.dropna().astype(str):
        surs |= {w for w in fold(x).split() if len(w) > 2 and w not in PART}
    lords = set()
    for h in persoon.heerlijkheid.dropna().astype(str):
        lords |= {w for w in fold(h).split() if len(w) > 3 and w not in PART}
    return surs, lords


def pattern_index(patterns) -> set:
    """Folded words of the attested written forms (the unique file's ``patterns``, ';'-separated per man)."""
    words = set()
    for lp in patterns.dropna().astype(str):
        for form in lp.split(";"):
            words |= {w for w in fold(form).split() if len(w) > 2 and w not in PART}
    return words


def proof(name: str, lordship: str, surs: set, lords: set, pats: set | None = None) -> str:
    """How the name is borne out, strongest first: 'pattern' (a name word is written in the attendance lists for some
    man: a contemporary spelling), 'surname' (a name word is an RAA surname word; the RAA spelling is a modern
    regularisation, so it comes second), 'lordship' (an RAA heerlijkheid), 'close pattern' / 'close surname'
    (≥0.85 similar, same first letter), or ''."""
    import difflib
    pats = pats or set()
    ws = [w for w in name_words(name) if len(w) > 2]
    # a written form in the lists first: RAA spellings are a modern regularisation (user, 2026-12-29)
    if any(w in pats for w in ws):
        return "pattern"
    if any(w in surs for w in ws):
        return "surname"
    lw = {w for w in fold(lordship).split() if len(w) > 3 and w not in PART}
    if (lw | set(ws)) & lords:
        return "lordship"
    for pool, label in ((pats, "close pattern"), (surs, "close surname")):
        for w in ws:
            if len(w) > 3 and difflib.get_close_matches(w, [x for x in pool if x[:1] == w[:1]], n=1, cutoff=0.85):
                return label
    return ""
