# 1705–1795: release vs appointment commissions

Generated from `aanstelling_selected.parquet` and `release_20261221_rc6`.

## Commission table

- Resolutions 1700–1796 in selection: **2577**
- Name rows (rough spans): **3547**
- Matched to RAA (any): **1500**
- Match with given+stem: **647**

### Probe families (QUALITY_1705_1795 §3)

**Slicher** (4 rows):
- 1727-11-19 Gelderland: Wigholt Slicher Antonis Zoon → RAA 20239 (stem_only)
- 1738-05-29 Gelderland: Wighbolt Slicher Anthonysz → RAA 20239 (stem_only)
- 1757-05-02 Holland: Mr. Anthonius Slicher → RAA 15032 (ambiguous)
- 1765-05-01 : Slicher → RAA 20239 (ambiguous)

**Bergsma** (11 rows):
- 1743-05-01 Friesland: Adrianus Bergsma → RAA 21783 (ambiguous)
- 1749-05-01 Friesland: Adrianus Bergsma → RAA 21783 (ambiguous)
- 1752-11-04 Friesland: Adtianus Bergsma → RAA 21783 (ambiguous)
- 1755-04-25 : Wilhelmus Bergsma → RAA 21701 (ambiguous)
- 1755-11-03 Friesland: Adrianus Bergsma → RAA 21783 (ambiguous)
- 1757-05-02 Friesland: Adrianus Bergsma → RAA 21783 (ambiguous)

**Hogendorp** (9 rows):
- 1742-05-01 : van Hogendorp → RAA 20219 (ambiguous)
- 1745-05-21 Gelderland: Gysbert Carel van Hogendorp → RAA 17443 (given+stem)
- 1747-11-21 Gelderland: Gysbert Carel van Hogendorp → RAA 17443 (given+stem)
- 1748-05-02 Gelderland: Gysbert Carel van Hogendorp → RAA 17443 (given+stem)
- 1751-12-07 Gelderland: Gysbert Carel van Hogendorp → RAA 17443 (given+stem)
- 1755-06-09 : Gysbert Carel van Hogendorp → RAA 17443 (ambiguous)

**Rouse** (4 rows):
- 1710-06-02 Overijssel: Everhard Rouse → RAA 16451 (ambiguous)
- 1747-05-15 Overijssel: Joan Rouse → RAA 16529 (given+stem)
- 1747-12-18 Overijssel: Joan Rouse → RAA 16529 (given+stem)
- 1753-04-03 Overijssel: Lucas Gysbert Rouse → RAA 16307 (given+stem)

**Wichers** (1 rows):
- 1700-07-05 : Wichers haar aangenaam was → RAA ? (none)

## Release checks

| check | rows | findings |
|---|---|---|
| before_first_commission | 41825 | 114 |
| commission_names_other | 14951 | 301 |
| reversal_no_commission | 1310 | 1310 |

### Largest `before_first_commission`

| g_id | delegate_name | rows | detail |
|---|---|---|---|
| G007971 | Heeckeren van Brantsenburg, Derk Jan van | 4177 | first commission 1776; 4177 rows before that |
| G007948 | Ham, Jan  | 3657 | first commission 1723; 3657 rows before that |
| G008204 | Reede, Godert Adriaan van | 2481 | first commission 1786; 2481 rows before that |
| G007734 | Bergsma, Petrus Adrianus  | 2455 | first commission 1765; 2455 rows before that |
| G007956 | Haren, Onno Zwier van | 2247 | first commission 1761; 2247 rows before that |
| G007686 | Ablaing, Johan Daniël d' | 2240 | first commission 1764; 2240 rows before that |
| G008468 | Wassenaer, Carel Lodewijk van | 1936 | first commission 1785; 1936 rows before that |
| G008008 | Hoorn, Constantijn Nicolaasz. van | 1851 | first commission 1726; 1851 rows before that |
| G008528 | Otters, Oswald  | 1415 | first commission 1781; 1415 rows before that |
| G007813 | Cattenburch, Willem Hendrik van | 917 | first commission 1742; 917 rows before that |
| G008187 | Quarles, Lodewijk  | 800 | first commission 1760; 800 rows before that |
| G008012 | Hop, Jacob  | 770 | first commission 1772; 770 rows before that |
| G008362 | Ubingh, Isaac  | 712 | first commission 1746; 712 rows before that |
| G008169 | Pesters, Nicolaas  | 665 | first commission 1782; 665 rows before that |
| G008236 | Santheuvel, Bartholomeus van den | 622 | first commission 1781; 622 rows before that |
