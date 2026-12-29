"""Step 3b of the release builder: a president is an ordinary delegate of the same period (user, 2026-12-29)."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

S = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(S))
from build_release_1705_1795_rc6 import family, president_to_ordinary  # noqa: E402

NAMES = {"G1": "Bentinck tot Nijenhuis, Charles Jean", "G2": "Bentinck van Rhoon, Willem",
         "G3": "Wassenaer van Obdam, Johan Hendrik van", "G4": "Hoorn, Hendrik Nicolaasz. van",
         "G5": "Bentinck tot Hagmeule, Wolf", "G6": "Lynden, Jacob van", "G7": "Haersolte, Rutger van"}
PROV = {"G1": "Overijssel", "G2": "Holland", "G3": "Holland", "G4": "Zeeland", "G5": "Overijssel",
        "G6": "Gelderland", "G7": "Overijssel"}


def ordinary(rows):
    df = pd.DataFrame(rows, columns=["g", "date", "form"])
    return df.assign(dt=pd.to_datetime(df.date))


def run(pres, rows, forms=None, life=None, prov=PROV):
    return president_to_ordinary(pres, {d: "rc6" for d in pres}, ordinary(rows), forms or {}, NAMES, life or {},
                                 365, prov)


def test_family():
    assert family("Lynden tot de Parck, Casper Anthonius van") == "lynden"
    assert family("Heeckeren van Brantsenburg, Derk Jan van") == "heeckeren"


def test_stays_when_he_attends_in_the_period():
    out, rep = run({"1740-03-02": "G3"}, [("G3", "1740-09-01", "van wassenaer")])
    assert out == {"1740-03-02": "G3"} and rep == []


def test_dead_president_does_not_stay():
    out, rep = run({"1740-03-02": "G4"}, [("G4", "1740-03-05", "van hoorn")], life={"G4": (1687, 1739)})
    assert "1740-03-02" not in out and rep[0]["rule"] == "no_ordinary_delegate_mark_removed"


def test_family_member_of_the_weeks_province_takes_his_place():
    # Holland's week known from a staying Holland president in the same week; the form fits van Rhoon
    pres = {"1740-03-04": "G1", "1740-03-05": "G3"}
    rows = [("G2", "1740-03-20", "bentinck"), ("G3", "1740-04-01", "van wassenaer")]
    out, rep = run(pres, rows, forms={("G1", "1740-03-04"): "bentinck"})
    assert out["1740-03-04"] == "G2" and rep[0]["rule"] in {"family_form", "family"}
    assert rep[0]["week_province"] == "Holland"


def test_man_of_another_province_is_no_candidate():
    # Overijssel's week (the week's other president is Overijssel): van Rhoon (Holland) may not take Hagmeule's place;
    # Hagmeule is of the week's province, so he stays
    pres = {"1740-03-04": "G5", "1740-03-05": "G7"}
    rows = [("G2", "1740-03-20", "bentinck"), ("G7", "1740-04-01", "van haersolte")]
    out, rep = run(pres, rows, forms={("G5", "1740-03-04"): "bentinck"})
    assert out["1740-03-04"] == "G5" and rep[0]["rule"] == "province_fits_kept"


def test_no_candidate_and_wrong_province_loses_the_mark():
    pres = {"1740-03-04": "G4", "1740-03-05": "G3"}
    out, rep = run(pres, [("G3", "1740-04-01", "van wassenaer")])
    assert "1740-03-04" not in out and rep[0]["rule"] == "no_ordinary_delegate_mark_removed"


def test_week_majority_takes_alike_and_formless_days_keeps_different_ones():
    from build_release_1705_1795_rc6 import week_majority
    # one week (Sunday 6 – Saturday 12 March 1740): Wassenaer on four of seven days
    pres = {"1740-03-06": "G3", "1740-03-07": "G3", "1740-03-08": "G3", "1740-03-09": "G3", "1740-03-10": "G2", "1740-03-11": "G1",
            "1740-03-12": "G6"}
    src = {d: "rc6" for d in pres}
    forms = {"1740-03-06": "van wassenaer", "1740-03-07": "van wassenaer", "1740-03-08": "van wassenaer", "1740-03-09": "van wassenaer",
             "1740-03-10": "van wassenaar", "1740-03-12": "van lynden"}   # 03-11 has no form
    out, rep = week_majority(pres, src, forms, NAMES)
    assert out["1740-03-10"] == "G3" and out["1740-03-11"] == "G3" and out["1740-03-12"] == "G6"
    assert sorted(r["rule"] for r in rep) == ["week_form", "week_no_form"]


def test_first_in_list_restores_a_missed_president():
    from build_release_1705_1795_rc6 import first_in_list
    pres = {"1740-03-07": "G3", "1740-03-08": "G3", "1740-03-09": "G3"}
    days = list(pres) + ["1740-03-10", "1740-03-11"]
    out, rep = first_in_list(pres, {"1740-03-10": "G3", "1740-03-11": "G2"}, days, NAMES)
    assert out["1740-03-10"] == "G3" and "1740-03-11" not in out and len(rep) == 1


def test_v14_name_links_by_the_forms_of_the_period():
    from build_release_1705_1795_rc6 import link_v14_names
    rows = ordinary([("G2", "1740-01-10", "bentinck"), ("G3", "1740-02-01", "van wassenaer obdam"),
                     ("G6", "1745-01-01", "van lynden")])
    linked = link_v14_names({"1740-03-04": "Bentinck.", "1740-03-05": "Van Wassenaer- Obdam",
                             "1740-03-06": "van Lynden"}, rows)
    assert linked["1740-03-04"][0] == "G2" and linked["1740-03-05"][0] == "G3"
    assert "1740-03-06" not in linked   # van Lynden's rows are five years off


def test_v14_replaces_fills_and_keeps_the_identity_review():
    from build_release_1705_1795_rc6 import v14_presidents
    pres = {"1740-03-04": "G1", "1740-03-05": "G3", "1740-03-07": "G5"}
    src = {"1740-03-04": "rc6", "1740-03-05": "rc6", "1740-03-07": "identity_review"}
    v14 = {"1740-03-04": "Bentinck", "1740-03-05": "van Wassenaer", "1740-03-06": "Bentinck", "1740-03-07": "x"}
    linked = {"1740-03-04": ("G2", 1.0, ""), "1740-03-05": ("G3", 1.0, ""), "1740-03-06": ("G2", 1.0, ""),
              "1740-03-07": ("G2", 1.0, "")}
    out, rep, st = v14_presidents(pres, src, v14, linked, NAMES)
    assert out == {"1740-03-04": "G2", "1740-03-05": "G3", "1740-03-06": "G2", "1740-03-07": "G5"}
    assert (st["agree"], st["replaced"], st["filled"], st["identity_review_kept"]) == (1, 1, 1, 1)


def test_v14_man_of_another_province_does_not_replace_the_weeks_man():
    from build_release_1705_1795_rc6 import v14_presidents
    # Overijssel's week (v14 and the rows agree on Haersolte on 03-07); v14 reads a bare "Bentinck" on 03-08,
    # linked to van Rhoon (Holland); Hagmeule (Overijssel) stays
    pres = {"1740-03-07": "G7", "1740-03-08": "G5"}
    linked = {"1740-03-07": ("G7", 1.0, ""), "1740-03-08": ("G2", 1.0, "")}
    out, rep, st = v14_presidents(pres, {d: "rc6" for d in pres}, {d: "x" for d in pres}, linked, NAMES, PROV)
    assert out["1740-03-08"] == "G5" and st["other_province_kept"] == 1
