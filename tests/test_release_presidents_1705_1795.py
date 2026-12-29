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
