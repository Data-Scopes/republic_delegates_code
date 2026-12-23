# 1705–1795: generations under one id (notes for later)

2026-12-21. Parked; to pick up after the 1610–1630 index work. Release examined:
`release/release_20261221_rc6/` (f9b076e). Background: `docs/CHECK_1705_1795.md`, `docs/COMPARE_RELEASE_1705_1795.md`.

## The problem

62,189 of 417,299 rows (after the 2026-12-21 rebuild; the figures below are from the first build) fall before age 18 or after death (life years from the delegate table, which were
checked by hand). The life years are not the cause:

- only 4.6% of these rows are off by two years or less; the median is 26 years (a generation);
- 345 of 999 persons have such rows; 134 have only such rows, 211 partly;
- 50 persons hold two thirds of them.

So one id carries fathers, sons and grandsons, sometimes a 17th-century namesake.

| id | person (table) | rows present | impossible rows |
|---|---|---|---|
| G007971 | Heeckeren van Brantsenburg, Derk Jan van (1742–1796) | 1705–1795 | 4,164 |
| G007886 | Essenius, Samuel (1755–1811) | 1705–1795 | 3,936 |
| G008108 | Lynden tot Ressen, Jasper Hendrik van (1696–1759) | 1751–1795 | 2,600 |
| G008174 | Pieterson, Adriaan (1614–1676) | 1705–1784 | 2,516 |
| G008054 | Kempenaer, Ludovicus Timon de (1752–1812) | 1712–1795 | 1,953 |
| G008468 | Wassenaer, Carel Lodewijk van (1685–1751) | 1753–1793 | 1,939 |
| G008226 | Rouwenoort, Hendrik Adriaan Willem van (1741–1815) | 1707–1793 | 1,803 |
| G008771 | Pallandt tot Oosterveen, Elbert Anthony van (1637–1701) | 1741–1790 | 1,771 |
| G007734 | Bergsma, Petrus Adrianus (1743–1824) | 1743–1780 | 1,666 |
| G008510 | Isselmuden tot Paaslo, Hendrik van (1719–1774) | 1717–1795 | 1,397 |
| G008173 | Pieck, Willem Hendrik (1698–1762) | 1705–1784 | 874 |
| G007998 | Hogendorp, Diederik Johan François van (1754–1803) | 1742–1795 | 840 |

## Candidates in `~/gedelegeerden/delegates_1700_1795_unique_20241108.json`

1,119 persons (id, name, leefjaren, provincie, RAA_nr, category); birth year known for 69%, death year for 79%;
611 are used in the release (by RAA_nr). Candidate = same surname (first word after particles, folded) and
province, not the row's own RAA number, alive and 18+ in the row's year.

| impossible rows (grouped by person × year) | 64,504 | |
|---|---|---|
| with a same-surname, same-province person in the file | 47,081 | 73% |
| … who fits in time (unknown years count as fitting) | 40,281 | 62% |
| … who fits with both years known | 31,559 | 49% |
| … exactly one such candidate | 25,082 | 39% |

119 candidates with known years fit; 90 of them already have rows in the release. So the right person is
usually in the table; rows were given to a namesake of another generation. Examples:

- Kempenaer: rows 1712–1761 on Ludovicus Timon (b. 1752); Dancker (1668–1746, RAA 12956) and Daniël Livius
  (1713–1772, RAA 13102) fit and are used.
- Rouwenoort: Hendrick (1664–1735, 19832) and Willem Hendrik (1705–1782, 17390).
- Pallandt tot Oosterveen: August Leopold (1701–1779, 16191), Gijsbert Jan (1734–1805, 16192).
- Bergsma: Arjen (1702–1780, 13099). Isselmuden: Hendrik tot Zwollingerkamp (1682–1751, 16274).
- Essenius: Leonard (1676–1748, 16932) for 1705–1730; nothing in the file for 1731–1752.
- Several fit: Lynden (five), Wassenaer (three); these need judgement.

## Not in the file; RAA (abbrd) has them

- **Heeckeren** (Gelderland): no fitting person in the file (maybe spelled Heekeren there; not checked). RAA has
  about 15 with SG or gedeputeerde offices in the century, e.g. Jacob Dirck (1665–1749, 19834), Frans Jan
  (1694–1767, 17388), Assuerus (1699–1767, 18507), Walraven Robbert (1704–1758, 17295), Adolph Jacob Hendrik
  (1715–1765, 20413), Jacob Adolph tot Beurse (1724–1792, 17319), Jacob Derk Carel tot Kell (1730–1795, 17328),
  Evert Ludolf (1734–1804, 19897). Derk Jan van Heeckeren van Brantsenburg (19808), the current id, is Utrecht
  in RAA.
- **Pieck** (Gelderland): Karel (1662–1724, 17622), Coenraad (1682–1757, 19727), Willem Hendrik (1698–1762,
  17299), Anne Frans Willem (1736–1775, 18588), Hendrik (office 1762–1785, 19725).
- **Pieterson** (Zeeland): RAA has only Adriaan (1614–1676, 16883). The 18th-century Pieterson is not in RAA:
  a `republic_add_` person is needed.

## Proposal (not started)

`review/generation_review_1705_1795.xlsx`: one row per (person, stretch of impossible years); candidates from
the unique file first, then RAA (SG or gedeputeerde, with the time check), ranked by fit in time. Where exactly
one strict candidate exists (≈25k rows) it is a suggestion, never in the verdict column. Verdicts then split
the rows by year into the right G (rows only; no change to the persons' life years).

## Other sources to try

- Index pages of the 18th-century resolution volumes: `~/develop/republicgit/ground_truth/indices/index_pages-17xx.xlsx`
  (per year; not yet looked at).
- `~/develop/huygens_name_index/heinsiusindex.json`: not usable as a source (per the user, 2026-12-21), at most
  for a cross-check.
