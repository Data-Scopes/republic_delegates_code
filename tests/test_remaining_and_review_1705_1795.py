"""Tests for remaining_problems_1705_1795.py and review_recoverable_1705_1795.py (small fixtures).

uv run --with pytest --with pandas --with pyarrow --with openpyxl --with tabulate pytest tests/test_remaining_and_review_1705_1795.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

S = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(S))


def load(name):
    spec = importlib.util.spec_from_file_location(name, S / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


rp = load("remaining_problems_1705_1795")
rv = load("review_recoverable_1705_1795")


def life():
    return pd.DataFrame({"pid": ["1", "2", "3", "4", "-1"], "fullname": ["A", "B", "C", "D", "Fremery"],
                         "born": [1700, None, None, None, 1719], "died": [1760, None, None, None, 1784],
                         "hyp_born": [None, 1680, None, None, None], "hyp_died": [None, 1760, None, None, None]}).set_index("pid")


def test_classify():
    df = pd.DataFrame({"j": [1765, 1710, 1730, 1650, 1730, 1730],
                       "born": [1700, 1700, 1700, None, None, None], "died": [1760, 1760, 1760, None, None, None],
                       "hyp_born": [None, None, None, 1680, 1680, None], "hyp_died": [None, None, None, 1760, 1760, None]})
    assert rp.classify(df).tolist() == ["dead", "under_18", "ok", "hyp_outside", "ok", "no_life"]


@pytest.mark.parametrize("pid,year,want", [("1", 1730, True), ("1", 1765, False), ("1", 1710, False),
                                           ("2", 1730, True), ("2", 1690, False), ("3", 1730, False),
                                           ("-1", 1750, False), ("Selected: 1", 1750, False), ("9", 1750, False)])
def test_fits(pid, year, want):
    assert rp.fits(life(), pid, year) is want


def test_is_person():
    assert rp.is_person("123") and rp.is_person("republic_add_08")
    assert not rp.is_person("-20") and not rp.is_person("Selected: 19948") and not rp.is_person("")


def test_surname_words():
    assert rp.surname_words("Rouse, Lucas Gijsbert") == ["rouse"]
    assert rp.surname_words("Heeckeren van Brantsenburg, Derk Jan van") == ["heeckeren", "brantsenburg"]


@pytest.mark.parametrize("r,want", [({"born": 1700, "died": 1760}, "1700–1760"),
                                    ({"born": None, "died": 1760}, "–1760"),
                                    ({"born": None, "died": None, "hyp_born": 1680, "hyp_died": None}, "hyp 1680–"),
                                    ({"born": None, "died": None, "hyp_born": None}, "?")])
def test_life_str(r, want):
    assert rv.life_str({k: (float("nan") if v is None else v) for k, v in r.items()}, "") == want


def test_apply_dry_run_and_write(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "correction_keys.json").write_text(json.dumps({"numbering": "source_row"}))
    (ws / "corrections.json").write_text(json.dumps({"7": {"to_id": "5", "source": "manual"}}))
    sheet = tmp_path / "s.xlsx"
    P = pd.DataFrame({"verdict": ["accept", "reject"], "note": ["", ""], "key": ["a", "b"]})
    R = pd.DataFrame({"key": ["a", "a", "b"], "src_row": ["7", "9", "11"], "current_id": ["5", "5", "6"],
                      "proposed_id": ["8", "8", "4"]})
    with pd.ExcelWriter(sheet) as xw:
        P.to_excel(xw, sheet_name="proposals", index=False)
        R.to_excel(xw, sheet_name="rows", index=False)
    before = (ws / "corrections.json").read_text()
    assert rv.main(["apply", "--ws", str(ws), "--sheet", str(sheet), "--date", "20990101"]) == 0
    assert (ws / "corrections.json").read_text() == before
    rv.ROOT = tmp_path
    (tmp_path / "1705_1795/corrections").mkdir(parents=True)
    assert rv.main(["apply", "--ws", str(ws), "--sheet", str(sheet), "--date", "20990101", "--write"]) == 0
    out = json.loads((ws / "corrections.json").read_text())
    assert list(out) == ["7", "9"]
    assert out["7"]["to_id"] == "8" and out["7"]["from_id"] == "5" and out["7"]["source"] == "review_recoverable"
    log = pd.read_csv(tmp_path / "1705_1795/corrections/review_recoverable_20990101.csv", dtype=str)
    assert len(log) == 2 and "manual" in log.loc[log.src_row == "7", "replaced_entry"].iloc[0]


# ------------------------------------------------------------ label ids
fx = load("fix_selected_label_ids_1705_1795")


@pytest.mark.parametrize("v,want", [
    ("Selected: 19948", "19948"), ("19948", "19948"), (13231, 13231),
    ({"to_id": "{'to_id': 'Selected: 19948', 'from_id': '14927'}", "source": "manual"},
     {"to_id": "{'to_id': '19948', 'from_id': '14927'}", "source": "manual"}),
    ({"to_id": "Selected: 5", "name": "Selected: x"}, {"to_id": "5", "name": "Selected: x"}),
])
def test_strip_label(v, want):
    assert fx.strip_label(v) == want


def test_labelled_ids():
    assert fx.labelled_ids({"to_id": "{'to_id': 'Selected: 19948'}"}) == {"19948"}


# ------------------------------------------------------------ apply --all
def _apply_fixture(tmp_path):
    import json as _j
    ws = tmp_path / "ws"; ws.mkdir()
    (ws / "correction_keys.json").write_text(_j.dumps({"numbering": "source_row"}))
    (ws / "corrections.json").write_text(_j.dumps({"2": {"to_id": "9", "from_id": "1", "source": "manual"}}))
    P = pd.DataFrame({"key": ["a", "b", "c", "d"], "verdict": ["accept", "", "reject", "unsure"]})
    R = pd.DataFrame({"key": ["a", "b", "c", "d"], "src_row": ["1", "2", "3", "4"],
                      "current_id": ["5", "9", "6", "7"], "proposed_id": ["50", "90", "60", "70"]})
    sheet = tmp_path / "s.xlsx"
    with pd.ExcelWriter(sheet) as w:
        P.to_excel(w, sheet_name="proposals", index=False)
        R.to_excel(w, sheet_name="rows", index=False)
    return ws, sheet


@pytest.mark.parametrize("all_", [False, True])
def test_apply_all(tmp_path, monkeypatch, all_):
    import json as _j
    ws, sheet = _apply_fixture(tmp_path)
    monkeypatch.setattr(rv, "ROOT", tmp_path)
    (tmp_path / "1705_1795/corrections").mkdir(parents=True)
    argv = ["apply", "--ws", str(ws), "--sheet", str(sheet), "--date", "20261222", "--write"] + (["--all"] if all_ else [])
    assert rv.main(argv) == 0
    c = _j.loads((ws / "corrections.json").read_text())
    assert c["1"]["source"] == "review_recoverable" and c["1"]["to_id"] == "50"
    assert "3" not in c and "4" not in c                      # reject / unsure never applied
    if all_:
        assert c["2"] == {"to_id": "90", "from_id": "1", "name": None, "updated_at": "2026-12-22T00:00:00",
                          "source": "review_recoverable_auto"}   # replaced entry keeps its from_id
    else:
        assert c["2"]["source"] == "manual"


# ------------------------------------------------------------ form cleaning and life sources
@pytest.mark.parametrize("raw,want", [
    ("praeside den burger huber", "huber"),
    ("Martis den 17 Maart 1795 Het eerste jaar der Bataafsche Vryheid PRAESIDE den Burger Jordens", "jordens"),
    ("veneris den 20 maart 1795 het eerste jaar der bataafsche vryheid des avonds ten zeven uuren praeside den burger jordens", "jordens"),
    ("den burger de kempenaer", "de kempenaer"),
    ("van uytterwijck tot alerdinckpraesentibus", "van uytterwijck tot alerdinck"),
    ("vegelin 1719", "vegelin"), ("1720", ""),
    ("van Heeckeren van Brantsenburg", "van heeckeren van brantsenburg"),
    ("Burgersdijk", "burgersdijk"),
])
def test_clean_form(raw, want):
    assert rp.clean_form(raw) == want


def test_life_table_edits_bake_and_sg(tmp_path):
    pd.DataFrame({"cons_id_str": ["1", "2", "3"], "fullname": ["A", "B", "C"],
                  "geboortejaar": [1700.0, None, None], "overlijdensjaar": [1760.0, None, None],
                  "minjaar": [1730.0, 1740.0, 1740.0], "maxjaar": [1750.0, 1750.0, 1750.0]}
                 ).to_parquet(tmp_path / "uq_delegates_baked_20260101.parquet")
    (tmp_path / "delegate_edits.json").write_text(json.dumps({
        "1": {"cons_id_str": "1", "overlijdensjaar": 1770.0},
        "9": {"cons_id_str": "9", "fullname": "N", "geboortejaar": 1676.0, "overlijdensjaar": 1743.0}}))
    pd.DataFrame({"id_persoon": ["2", "3"], "sg": [True, False], "gedeputeerde": [False, False]}
                 ).to_parquet(tmp_path / "abbrd.parquet")
    L = rp.life_table(tmp_path).set_index("pid")
    assert L.at["1", "died"] == 1770 and L.at["1", "born"] == 1700          # edit wins, rest kept
    assert L.at["9", "born"] == 1676                                         # edit-only id added
    assert L.at["2", "hyp_born"] == 1740 - 44 and L.at["3", "hyp_born"] == 1740 - 34
    bake = pd.DataFrame({"delegate_id": ["3"], "fullname": ["C"], "geboortejaar": [1710.0],
                         "overlijdensjaar": [1780.0], "minjaar": [1740.0], "maxjaar": [1750.0]})
    assert rp.life_table(tmp_path, bake).set_index("pid").at["3", "born"] == 1710   # build columns win


def test_life_table_bake_gap_filled(tmp_path):
    pd.DataFrame({"cons_id_str": ["5"], "fullname": ["E"], "geboortejaar": [1666.0], "overlijdensjaar": [None],
                  "minjaar": [1694.0], "maxjaar": [None]}).to_parquet(tmp_path / "uq_delegates_baked_20260101.parquet")
    bake = pd.DataFrame({"delegate_id": ["5"], "fullname": ["E2"], "geboortejaar": [None],
                         "overlijdensjaar": [None], "minjaar": [None], "maxjaar": [None]})
    L = rp.life_table(tmp_path, bake).set_index("pid")
    assert L.at["5", "fullname"] == "E2" and L.at["5", "born"] == 1666 and L.at["5", "first"] == 1694


def test_life_table_no_fill_across_persons(tmp_path):
    pd.DataFrame({"cons_id_str": ["republic_add_13"], "fullname": ["Quint, Cornelis"], "geboortejaar": [1666.0],
                  "overlijdensjaar": [None], "minjaar": [1694.0], "maxjaar": [None]}
                 ).to_parquet(tmp_path / "uq_delegates_baked_20260101.parquet")
    bake = pd.DataFrame({"delegate_id": ["republic_add_13"], "fullname": ["Lambrechtsen, Willem Barent"],
                         "geboortejaar": [None], "overlijdensjaar": [None], "minjaar": [None], "maxjaar": [None]})
    L = rp.life_table(tmp_path, bake).set_index("pid")
    assert L.at["republic_add_13", "fullname"].startswith("Lambrechtsen") and pd.isna(L.at["republic_add_13", "born"])


# ------------------------------------------------------------ review rest
rr = load("review_rest_1705_1795")


def test_segments_fill_and_split():
    days = list(range(7))
    segs, ch = rr.segments(days, ["A", "", "A", "B", "B", "", "C"])
    assert ch == ["A", "A", "A", "B", "B", "", "C"]
    assert segs == [(0, 3), (3, 5), (5, 6), (6, 7)]


class FakeRaa:
    def __init__(self, life, sg):
        self.life_, self.sg_ = life, sg

    def alive(self, c, d):
        b, e = self.life_[c]
        return b + 18 <= d <= e

    def in_sg(self, c, d):
        return d in self.sg_.get(c, ())

    def career(self, c):
        return pd.DataFrame(columns=["start", "end"])


def test_day_choice():
    raa = FakeRaa({1: (1650, 1724), 2: (1690, 1760)}, {2: {1730}})
    cands = [{"id": 1}, {"id": 2}]
    assert rr.day_choice(cands, raa, 1730, None) == "2"      # both alive, only 2 in the SG
    assert rr.day_choice(cands, raa, 1740, None) == "2"      # only 2 alive
    assert rr.day_choice(cands, raa, 1715, None) == ""       # both alive, neither in the SG
    assert rr.day_choice(cands, raa, 1715, "7") == "7"       # the day's vote first


@pytest.mark.parametrize("a,b,want", [("hop", "hep", True), ("hop", "hoop", True), ("hop", "op", True),
                                      ("hop", "hop", False), ("hop", "pho", False), ("eck", "esk", True)])
def test_one_edit(a, b, want):
    assert rr.one_edit(a, b) is want


def test_short_variants_need_linked_rows():
    short = {"hop": {1}, "eck": {2}}
    assert rr.short_variants(short, {"hep": {"1": 4}}, "hep") == {1: "HTR variant of hop, linked to him in 4 fine rows"}
    assert rr.short_variants(short, {"hep": {"9": 4}}, "hep") == {}      # form seen, but not with a Hop
    assert rr.short_variants(short, {}, "van esk") == {}


def test_confusable():
    class R:
        p = pd.DataFrame({"geslachtsnaam": ["Essen", "Lynden", "Essen", "Brink"]}, index=[1, 2, 3, 4])

        @staticmethod
        def pid(i):
            return int(i)

        @staticmethod
        def name_fits(pid, form):
            return pid in (1, 2, 3)

    c = [{"id": 1}, {"id": 2}, {"id": 3}]
    assert rr.confusable(R, c, "3", "Essen, Hendrik van", "van essen") == ["essen", "lynden"]
    assert rr.confusable(R, [{"id": 1}], "4", "Brink, Jacob ten", "van essen") == ["essen"]   # wrong current: no flag
    assert rr.confusable(R, [{"id": 1}], "republic_add_1", "Essenius, S", "van essen") == ["essen"]


@pytest.mark.parametrize("name,want", [("Essen tot Schaffelaar", "essen"), ("Lynden van Blitterswyk", "lynden"),
                                       ("van Lynden", "lynden"), ("Wassenaer Obdam", "wassenar"), ("Hop", "hop")])
def test_main_surname(name, want):
    assert rr.main_surname(name) == want


def test_confusable_one_name_per_spelling():
    class R:
        p = pd.DataFrame({"geslachtsnaam": ["Nagel", "Nagell", "Lynden", "Leyden"]}, index=[1, 2, 3, 4])
        pid = staticmethod(int)
        name_fits = staticmethod(lambda pid, form: False)
    assert rr.confusable(R, [{"id": 1}, {"id": 2}], "9", "X", "nagel") == ["nagel"]
    assert rr.confusable(R, [{"id": 3}, {"id": 4}], "9", "X", "lynden") == ["leyden", "lynden"]


def test_day_choice_office_step(monkeypatch):
    raa = FakeRaa({1: (1700, 1800), 2: (1700, 1800)}, {})
    monkeypatch.setattr(rr, "in_office", lambda raa_, c, d: c == 1 and d >= 1789)
    assert rr.day_choice([{"id": 1}, {"id": 2}], raa, 1790, None) == "1"   # only 1 in office, nobody in the SG
    assert rr.day_choice([{"id": 1}, {"id": 2}], raa, 1780, None) == ""    # nobody in office: check


def test_review_rest_mark_and_apply(tmp_path, monkeypatch):
    ws = tmp_path / "ws"; ws.mkdir()
    (ws / "correction_keys.json").write_text(json.dumps({"numbering": "source_row"}))
    (ws / "corrections.json").write_text(json.dumps({"2": {"to_id": "9", "from_id": "1", "source": "manual"}}))
    G = pd.DataFrame({"verdict": ["", "", "", ""], "chosen_id": ["", "77", "", ""], "note": "",
                      "suggestion": ["13586", "", "5", "-1"], "key": ["a", "b", "c", "d"]})
    R = pd.DataFrame({"key": ["a", "a", "b", "c"], "src_row": ["1", "2", "3", "4"], "current_id": ["1288", "9", "6", "7"]})
    sheet = tmp_path / "s.xlsx"
    with pd.ExcelWriter(sheet) as w:
        G.to_excel(w, sheet_name="groups", index=False)
        R.to_excel(w, sheet_name="rows", index=False)
    monkeypatch.setattr(rr, "ROOT", tmp_path)
    (tmp_path / "1705_1795/corrections").mkdir(parents=True)
    assert rr.mark(sheet, ["a"], "accept", "user in chat") == 1
    assert rr.mark(sheet, ["b"], "other", "") == 1
    assert rr.apply(sheet, ws, "20261222", True) == 0
    c = json.loads((ws / "corrections.json").read_text())
    assert c["1"] == {"to_id": "13586", "from_id": "1288", "name": None, "updated_at": "2026-12-22T00:00:00",
                      "source": "review_rest"}
    assert c["2"]["to_id"] == "13586" and c["2"]["from_id"] == "1"     # replaced entry keeps its from_id
    assert c["3"]["to_id"] == "77" and "4" not in c                    # other -> chosen_id; unmarked: nothing
    rr.mark(sheet, ["d"], "accept", "")
    with pytest.raises(SystemExit):                                     # -1 is no person
        rr.apply(sheet, ws, "20261222", False)


# ------------------------------------------------------------ link probability
lp = load("link_probability_1705_1795")


def test_vote_state_leaves_own_row_out():
    v = lp.vote_table(pd.Series(["a", "a", "a"]), pd.Series([1750, 1751, 1760]), pd.Series(["1", "2", "2"]))
    assert lp.vote_state(v, "a", 1750, "1", "1") == "disagree"     # other rows near: one 2
    assert lp.vote_state(v, "a", 1751, "1", "2") == "agree"        # own row (2) left out: the other is 1
    assert lp.vote_state(v, "a", 1751, "2", "2") == "disagree"
    assert lp.vote_state(v, "a", 1760, "2", "2") == "none"         # no other row within 2 years


def test_fit_pi_recovers_mixture():
    pr = np.array([0.7, 0.2, 0.1]); pw = np.array([0.1, 0.3, 0.6])
    counts = 10000 * (0.85 * pr + 0.15 * pw)
    assert abs(lp.fit_pi(counts, pr, pw) - 0.15) < 0.002


def test_estimate_precision_between_0_and_1():
    P = lp.PATTERNS
    lab = pd.DataFrame({"pattern": [P[0]] * 50 + [P[-1]] * 50, "right": [True] * 50 + [False] * 50})
    pop = pd.Series([P[0]] * 900 + [P[-1]] * 100)
    e = lp.estimate(lab, pop)
    assert 0.08 < e["pi"] < 0.12 and 0.88 < e["precision"] < 0.92


# ------------------------------------------------------------ RAA coverage
rc = load("raa_coverage_1705_1795")


def test_coverage_scores_match_across_provinces():
    att = {"1": "Holland", "2": "Holland", "3": "unknown", "republic_add_1": "Zeeland"}
    raa = {"1": "Holland", "3": "Zeeland", "4": "Zeeland"}
    s = rc.scores(att, raa, {"1", "2", "3"})
    assert s["Holland"]["recall"] == 0.5 and s["Holland"]["in RAA %"] == 100.0
    assert s["Zeeland"]["precision"] == 0.5          # 3 attends (under 'unknown'), 4 not
    assert s["all"]["recall"] == 0.5 and s["all"]["precision"] == round(2 / 3, 3)


# ------------------------------------------------------------ precision sample
ps = load("precision_sample_1705_1795")


def _rows(n_big=500, n_small=5):
    return pd.DataFrame({"src_row": range(n_big + n_small),
                         "life_ok": [True] * n_big + [False] * n_small,
                         "name_ok": True, "vote": "agree"})


def test_draw_is_stratified_and_deterministic():
    x = _rows()
    a, b = ps.draw(x), ps.draw(x)
    assert a["src_row"].tolist() == b["src_row"].tolist()
    c = a["stratum"].value_counts()
    assert c["life ok | name fits | vote agree"] == 60 and c["life no | name fits | vote agree"] == 5


def test_stratified_estimate():
    m = pd.DataFrame({"stratum": ["A"] * 60 + ["B"] * 10, "N_stratum": [900] * 60 + [100] * 10,
                      "right": [True] * 58 + [False] * 2 + [True] * 2 + [False] * 8})
    e = ps.stratified(m, 1000)
    assert abs(e["P"] - (0.9 * 60 / 64 + 0.1 * 4 / 14)) < 1e-9 and e["lo"] < e["P"] < e["hi"]


def test_unseen_classify():
    ru = load("raa_unseen_1705_1795")
    assert ru.classify(True, 0) == "problem_rows_only"
    assert ru.classify(False, 12) == "name_linked_other"
    assert ru.classify(False, 0) == "name_absent"


def test_in_term_share():
    ts = [[pd.Timestamp(1705, 1, 1), pd.Timestamp(1708, 12, 31), "Gelderland", False]]
    days = [pd.Timestamp(1706, 5, 1), pd.Timestamp(1709, 5, 1)]
    assert rr.in_term_share({7: ts}, 7, days) == 0.5
    assert rr.in_term_share({7: ts}, 8, days) == 0.0


def test_review_rest_apply_log_keeps_provenance(tmp_path, monkeypatch):
    ws = tmp_path / "ws"; ws.mkdir()
    (ws / "correction_keys.json").write_text(json.dumps({"numbering": "source_row"}))
    (ws / "corrections.json").write_text("{}")
    G = pd.DataFrame({"verdict": ["accept"], "chosen_id": [""], "note": ["user"], "suggestion": ["13586"],
                      "basis": ["office then"], "suggestion_is_unseen_deputy": ["yes [raa_unseen (build X)]"],
                      "unseen_deputy_in_term": [""], "key": ["a"]})
    R = pd.DataFrame({"key": ["a"], "src_row": ["1"], "current_id": ["1288"]})
    sheet = tmp_path / "s.xlsx"
    with pd.ExcelWriter(sheet) as w:
        G.to_excel(w, sheet_name="groups", index=False)
        R.to_excel(w, sheet_name="rows", index=False)
        pd.DataFrame({"field": ["build"], "value": ["20261222_recovered"]}).to_excel(w, sheet_name="info", index=False)
    monkeypatch.setattr(rr, "ROOT", tmp_path)
    (tmp_path / "1705_1795/corrections").mkdir(parents=True)
    rr.apply(sheet, ws, "20261222", True)
    log = pd.read_csv(tmp_path / "1705_1795/corrections/review_rest_20261222.csv", dtype=str)
    assert log.loc[0, "basis"] == "office then" and log.loc[0, "sheet_build"] == "20261222_recovered"
    assert "raa_unseen" in log.loc[0, "suggestion_is_unseen_deputy"]
    assert set(json.loads((ws / "corrections.json").read_text())["1"]) == {"to_id", "from_id", "name", "updated_at", "source"}


# ------------------------------------------------------------ decide view
dv_ = load("decide_view_1705_1795")


def test_parse_candidates_and_words():
    c = dv_.parse_candidates("13586 Isebrandus Johannes Faber van Riemsdijk 1746-1819 [SG 0%, alive 100%; no SG term] || "
                             "1433 G. van Riemsdijk 1761-1829 (hyp.) [SG 0%, alive 100%; no SG term]")
    assert [x["id"] for x in c] == ["13586", "1433"] and c[0]["born"] == 1746 and c[1]["hyp"]
    assert dv_.plain(dv_.age_text(1778, 1852, 1789, 1793)[0]) == "a child then"
    assert dv_.plain(dv_.age_text(1746, 1819, 1789, 1793)[0]) == "fits"
    assert dv_.plain(dv_.age_text(1644, 1724, 1716, 1730)[0]) == "dead then"


def test_year_colours_and_state_words():
    cols = dv_.year_colours(None, "republic_add_1", {"born": 1740.0, "died": 1790.0, "hyp_born": None, "hyp_died": None})
    assert cols[1750] == dv_.CHILD and cols[1770] == dv_.ADULT and cols[1795] == dv_.DEAD
    assert dv_.state_words(cols, {1750, 1751}) == "a child then"
    assert dv_.state_words(cols, {1795}) == "dead then"


@pytest.mark.parametrize("tag,value,want", [
    ("1", "keep", "1"), ("3", "✔ this one", "3"), ("now", "✔ this one", "keep"), ("now", "keep", "keep"),
    ("now", "1", "1"), ("2", "unsure", "unsure"), ("now", "none of these", "reject"), ("1", "", "")])
def test_choice_of(tag, value, want):
    assert dv_.choice_of(tag, value) == want
